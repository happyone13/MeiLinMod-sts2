"""Performance matrix plan generator and snapshot CSV aggregator for cznlib.

A4 scope:
  * Plan 4 characters (meilin/yuki/lin/chizuru) x UG/UX (UG and UX each as the
    first cinematic) x warmup on/off x spine_batch on/off x 3 independent cold
    starts = 96 planned cells.
  * Aggregate CSV rows produced by log_to_csv.py (or the same columns) by
    independent run. Multiple consecutive snapshots in one run/session are one
    cold start, never multiple cold starts.
  * Keep raw values, valid run counts, missing reasons, per-group medians and
    comparability conditions. Rows from different device / quality / game build
    are never mixed into one median.
  * Missing values, non-finite numbers (nan/inf), negative values, disabled
    collection, zero combo frames and zero first cinematic are invalid.
  * combo_p99_cross_run_median_ms is the median of the per-run combo P99
    summaries. It is NOT an all-frames P99: snapshots do not carry every frame,
    so all_frames_p99_ms stays empty with an explicit reason.

The checked-in samples are only used to validate the tool; without real valid
cold-start samples no optimization conclusion may be drawn.

Usage:
  python tools/cznlib/benchmark_matrix.py plan --out-dir tmp/czn-phase2/matrix
  python tools/cznlib/benchmark_matrix.py aggregate \
      --input tmp/czn-phase2/matrix/sample_valid.csv \
      --runs tmp/czn-phase2/matrix/sample_runs.json \
      --out-dir tmp/czn-phase2/matrix
"""

import argparse
import csv
import json
import math
import statistics
import sys
from pathlib import Path

CHARACTERS = ["meilin", "yuki", "lin", "chizuru"]
UGUX_VALUES = ["ug", "ux"]
SWITCH_VALUES = ["on", "off"]
COLD_STARTS = [1, 2, 3]
SWITCH_FIELDS = ["warmup", "spine_batch"]
METRIC_FIELDS = [
    "combo_frames", "first_cinematic_max_ms", "combo_p99_ms",
    "draw_calls", "vram_mb",
]
INT_FIELDS = {"combo_frames", "draw_calls"}
CONTEXT_FIELDS = [
    "character", "ugux", "warmup", "spine_batch", "benchmark",
    "device", "quality", "game_build",
]
REQUIRED_CONTEXT = ["character", "ugux", "warmup", "spine_batch", "benchmark"]

# Capabilities checked against the docs available inside MeiLinMod-sts2 only.
# No external repository or game process was inspected for A4. "wired" means
# the entry point is explicitly recorded in M docs; "unverified" means it is
# not confirmed and the cell must be marked as such rather than assumed good.
SKIN_CAPABILITIES = {
    "meilin": {
        "sampling_entry": "MeiLinUgPresentation / MeiLinUxPresentation (CznDebug.DumpResourceSnapshot manual snapshot)",
        "sampling_status": "unverified",
        "sampling_note": "M docs confirm presentation entries and manual DumpResourceSnapshot, but do not record a MeiLin CznBenchmarkRuntime.BeginCinematic call",
        "spine_batch_entry": "cznlib CznSpineBatcher via CZNLIB_SPINE_BATCH (global switch)",
        "spine_batch_status": "condition_unverified",
        "spine_batch_note": "M docs do not record a MeiLin-specific spine batching hit condition; on/off cells are planned and must be verified in-game",
    },
    "yuki": {
        "sampling_entry": "CznBenchmarkRuntime.BeginCinematic (YukiUgPresentation / YukiUxPresentation)",
        "sampling_status": "wired",
        "sampling_note": "M runtime audit records Yuki calling CznBenchmarkRuntime.BeginCinematic for UG/UX sampling",
        "spine_batch_entry": "cznlib CznSpineBatcher via CZNLIB_SPINE_BATCH (global switch)",
        "spine_batch_status": "condition_unverified",
        "spine_batch_note": "M docs record the global switch and Yuki custom runtime, but not a per-animation hit condition",
    },
    "lin": {
        "sampling_entry": "YukiSkinRegistry custom runtime (LinCloseCombatMotion / Lin presentation)",
        "sampling_status": "unverified",
        "sampling_note": "M docs describe Lin as an independent skin runtime but do not record a CznBenchmarkRuntime.BeginCinematic call",
        "spine_batch_entry": "cznlib CznSpineBatcher via CZNLIB_SPINE_BATCH (global switch)",
        "spine_batch_status": "condition_unverified",
        "spine_batch_note": "M docs do not record a Lin-specific spine batching hit condition",
    },
    "chizuru": {
        "sampling_entry": "YukiSkinRegistry custom runtime (ChizuruAnimationCoordinator / UxTimeline)",
        "sampling_status": "unverified",
        "sampling_note": "M docs describe Chizuru as an independent skin runtime and flag synchronous loads/Task.Delay, but do not record a CznBenchmarkRuntime.BeginCinematic call",
        "spine_batch_entry": "cznlib CznSpineBatcher via CZNLIB_SPINE_BATCH (global switch)",
        "spine_batch_status": "condition_unverified",
        "spine_batch_note": "M docs do not record a Chizuru-specific spine batching hit condition",
    },
}

PLAN_COLUMNS = [
    "cell_id", "character", "ugux", "warmup", "spine_batch", "cold_start",
    "expected_session", "sampling_entry", "sampling_status", "sampling_note",
    "spine_batch_entry", "spine_batch_status", "spine_batch_note",
    "device", "quality", "game_build", "plan_status",
]

SUMMARY_COLUMNS = [
    "character", "ugux", "warmup", "spine_batch",
    "device", "quality", "game_build", "comparability_key",
    "comparability_complete",
    "planned_runs", "valid_runs", "invalid_runs", "missing_cold_starts",
    "snapshots_seen", "snapshots_ignored",
    "combo_frames_values", "combo_frames_median",
    "first_cinematic_max_ms_values", "first_cinematic_max_ms_median",
    "combo_p99_ms_values", "combo_p99_cross_run_median_ms",
    "all_frames_p99_ms", "all_frames_p99_reason",
    "draw_calls_values", "draw_calls_median",
    "vram_mb_values", "vram_mb_median",
    "missing_reasons", "capability_notes", "status",
]

ALL_FRAMES_P99_REASON = (
    "not_computable_from_snapshots: snapshots expose per-run combo_p99_ms, "
    "not every frame sample"
)


def normalize_switch(value: str) -> str:
    lowered = (value or "").strip().lower()
    if lowered in {"1", "true", "on", "yes"}:
        return "on"
    if lowered in {"0", "false", "off", "no"}:
        return "off"
    return ""


def normalize_ugux(value: str) -> str:
    lowered = (value or "").strip().lower()
    return lowered if lowered in {"ug", "ux"} else ""


def normalize_character(value: str) -> str:
    lowered = (value or "").strip().lower()
    return lowered


def cell_id(character: str, ugux: str, warmup: str, spine_batch: str, cold_start: int) -> str:
    return f"{character}|{ugux}|warmup={warmup}|spine_batch={spine_batch}|cold_start={cold_start}"


def expected_session(character: str, ugux: str, warmup: str, spine_batch: str, cold_start: int) -> str:
    return f"mtx-{character}-{ugux}-w{warmup}-b{spine_batch}-{cold_start:02d}"


def build_plan() -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for character in CHARACTERS:
        capability = SKIN_CAPABILITIES[character]
        for ugux in UGUX_VALUES:
            for warmup in SWITCH_VALUES:
                for spine_batch in SWITCH_VALUES:
                    for cold_start in COLD_STARTS:
                        plan_status = "planned"
                        if capability["sampling_status"] != "wired":
                            plan_status = "planned_sampling_unverified"
                        elif capability["spine_batch_status"] != "wired":
                            plan_status = "planned_spine_batch_unverified"
                        rows.append({
                            "cell_id": cell_id(character, ugux, warmup, spine_batch, cold_start),
                            "character": character,
                            "ugux": ugux,
                            "warmup": warmup,
                            "spine_batch": spine_batch,
                            "cold_start": str(cold_start),
                            "expected_session": expected_session(character, ugux, warmup, spine_batch, cold_start),
                            "sampling_entry": capability["sampling_entry"],
                            "sampling_status": capability["sampling_status"],
                            "sampling_note": capability["sampling_note"],
                            "spine_batch_entry": capability["spine_batch_entry"],
                            "spine_batch_status": capability["spine_batch_status"],
                            "spine_batch_note": capability["spine_batch_note"],
                            "device": "",
                            "quality": "",
                            "game_build": "",
                            "plan_status": plan_status,
                        })
    return rows


def write_csv(rows: list[dict[str, object]], columns: list[str], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def load_runs_metadata(path: Path | None) -> dict[str, dict[str, str]]:
    if path is None:
        return {}
    raw = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(raw, dict):
        raise ValueError("runs metadata must be a JSON object")
    runs = raw.get("runs", raw)
    if not isinstance(runs, dict):
        raise ValueError("runs metadata 'runs' must be an object")
    normalized: dict[str, dict[str, str]] = {}
    for run_id, block in runs.items():
        if not isinstance(block, dict):
            raise ValueError(f"runs metadata for {run_id} must be an object")
        fields: dict[str, str] = {}
        for key, value in block.items():
            if key not in {"run_id", "device", "quality", "game_build", "cold_start",
                           "character", "ugux", "warmup", "spine_batch", "benchmark", "session"}:
                continue
            fields[str(key)] = "" if value is None else str(value)
        normalized[str(run_id)] = fields
    return normalized


def parse_metric(field: str, raw: str) -> tuple[bool, float | int | None, str]:
    if raw is None or raw.strip() == "":
        return False, None, f"missing_fields:{field}"
    text = raw.strip()
    parser = int if field in INT_FIELDS else float
    try:
        value = parser(text)
    except ValueError:
        return False, None, f"invalid_numeric:{field}"
    if isinstance(value, float) and not math.isfinite(value):
        return False, None, f"invalid_numeric:{field}"
    if value < 0:
        return False, None, f"negative_value:{field}"
    if field == "combo_frames" and value == 0:
        return False, None, "zero_combo_frames"
    if field == "first_cinematic_max_ms" and value == 0.0:
        return False, None, "zero_first_cinematic"
    return True, value, ""


def fmt_number(value: float | int | None) -> str:
    if value is None:
        return ""
    if isinstance(value, int):
        return str(value)
    if float(value).is_integer():
        return str(int(value))
    return f"{value:.4f}".rstrip("0").rstrip(".")


def join_reasons(reasons: list[str]) -> str:
    unique: list[str] = []
    for reason in reasons:
        if reason and reason not in unique:
            unique.append(reason)
    return ";".join(unique)


def parse_row(raw: dict[str, str], fallback: dict[str, str] | None) -> dict[str, object]:
    """Validate a single snapshot row without inheriting anything from other rows."""
    fallback = fallback or {}
    reasons: list[str] = []

    def field(name: str) -> str:
        value = raw.get(name)
        if value is not None and str(value).strip() != "":
            return str(value).strip()
        value = fallback.get(name, "")
        return str(value).strip() if value is not None else ""

    character = normalize_character(field("character"))
    if not character:
        reasons.append("missing_context:character")
    elif character not in CHARACTERS:
        reasons.append(f"unknown_character:{character}")

    ugux_raw = field("ugux")
    ugux = normalize_ugux(ugux_raw)
    if not ugux:
        reasons.append("missing_context:ugux" if not ugux_raw else f"invalid_context:ugux:{ugux_raw}")

    switches: dict[str, str] = {}
    for name in SWITCH_FIELDS:
        raw_value = field(name)
        normalized = normalize_switch(raw_value)
        if not normalized:
            reasons.append(f"missing_context:{name}" if not raw_value else f"invalid_context:{name}:{raw_value}")
        switches[name] = normalized

    benchmark_raw = field("benchmark")
    benchmark = normalize_switch(benchmark_raw)
    if not benchmark:
        reasons.append("missing_context:benchmark" if not benchmark_raw else f"invalid_context:benchmark:{benchmark_raw}")
    elif benchmark != "on":
        reasons.append("benchmark_context_disabled")

    enabled_raw = (raw.get("benchmark_enabled") or "").strip()
    if enabled_raw != "True":
        reasons.append("benchmark_disabled" if enabled_raw == "False" else "missing_fields:benchmark_enabled")

    session = (raw.get("session") or "").strip()
    run_id = (raw.get("run_id") or "").strip() or fallback.get("run_id", "") or session
    if not run_id:
        reasons.append("missing_context:session")

    device = field("device")
    quality = field("quality")
    game_build = field("game_build")
    cold_start_raw = field("cold_start")
    cold_start = ""
    if cold_start_raw:
        try:
            cold_start_value = int(cold_start_raw)
            if cold_start_value < 1:
                raise ValueError
            cold_start = str(cold_start_value)
        except ValueError:
            reasons.append(f"invalid_context:cold_start:{cold_start_raw}")

    input_valid = raw.get("valid")
    input_reason = (raw.get("invalid_reason") or "").strip()
    if input_valid is not None and str(input_valid).strip() == "0":
        reasons.append(input_reason or "input_invalid")

    metrics: dict[str, float | int] = {}
    raw_metrics: dict[str, str] = {}
    for name in METRIC_FIELDS:
        raw_value = raw.get(name, "")
        raw_text = "" if raw_value is None else str(raw_value).strip()
        raw_metrics[name] = raw_text
        ok, value, reason = parse_metric(name, raw_text)
        if not ok:
            reasons.append(reason)
        elif value is not None:
            metrics[name] = value

    reasons = [r for r in reasons if r]
    return {
        "session": session,
        "run_id": run_id,
        "character": character,
        "ugux": ugux,
        "warmup": switches["warmup"],
        "spine_batch": switches["spine_batch"],
        "benchmark": benchmark,
        "device": device,
        "quality": quality,
        "game_build": game_build,
        "cold_start": cold_start,
        "metrics": metrics,
        "raw_metrics": raw_metrics,
        "reasons": reasons,
        "valid": not reasons,
    }


def comparability_key(parsed: dict[str, object]) -> str:
    return (
        f"device={parsed['device']}|quality={parsed['quality']}|"
        f"game_build={parsed['game_build']}"
    )


def comparability_complete(parsed: dict[str, object]) -> bool:
    return all(bool(parsed.get(name)) for name in ("device", "quality", "game_build"))


def capability_notes_for(character: str) -> list[str]:
    capability = SKIN_CAPABILITIES.get(character)
    if not capability:
        return [f"unknown_character:{character}"]
    notes: list[str] = []
    if capability["sampling_status"] != "wired":
        notes.append(f"sampling_status:{capability['sampling_status']}")
    if capability["spine_batch_status"] != "wired":
        notes.append(f"spine_batch_status:{capability['spine_batch_status']}")
    return notes


def load_input_rows(paths: list[Path]) -> list[tuple[dict[str, str], dict[str, str] | None]]:
    loaded: list[tuple[dict[str, str], dict[str, str] | None]] = []
    for path in paths:
        with path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            for raw in reader:
                row = {(k or "").strip(): ("" if v is None else v) for k, v in raw.items()}
                loaded.append((row, None))
    return loaded


def aggregate_rows(
    raw_rows: list[dict[str, str]],
    runs_meta: dict[str, dict[str, str]] | None = None,
) -> tuple[list[dict[str, str]], dict[str, object]]:
    runs_meta = runs_meta or {}

    def meta_for(raw: dict[str, str]) -> dict[str, str] | None:
        session = (raw.get("session") or "").strip()
        run_id = (raw.get("run_id") or "").strip()
        return runs_meta.get(run_id) or runs_meta.get(session)

    parsed_rows: list[tuple[dict[str, str], dict[str, object]]] = []
    for raw in raw_rows:
        parsed = parse_row(raw, meta_for(raw))
        parsed_rows.append((raw, parsed))

    # A run id may not appear under two different context/switch signatures.
    signatures: dict[str, set[tuple[str, ...]]] = {}
    for _, parsed in parsed_rows:
        if not parsed["run_id"]:
            continue
        signature = (
            str(parsed["character"]), str(parsed["ugux"]), str(parsed["warmup"]),
            str(parsed["spine_batch"]), str(parsed["device"]), str(parsed["quality"]),
            str(parsed["game_build"]),
        )
        signatures.setdefault(str(parsed["run_id"]), set()).add(signature)
    conflicts = {run_id for run_id, sigs in signatures.items() if len(sigs) > 1}
    for _, parsed in parsed_rows:
        if parsed["run_id"] in conflicts:
            parsed["reasons"].append("run_context_conflict")
            parsed["valid"] = False

    # group_key -> run_id -> list of parsed rows in input order
    condition_groups: dict[tuple[str, ...], dict[str, list[dict[str, object]]]] = {}

    def condition_of(parsed: dict[str, object]) -> tuple[str, str, str, str]:
        return (
            str(parsed["character"]), str(parsed["ugux"]),
            str(parsed["warmup"]), str(parsed["spine_batch"]),
        )

    for _, parsed in parsed_rows:
        condition = condition_of(parsed)
        context_key = (
            str(parsed["device"]), str(parsed["quality"]), str(parsed["game_build"]),
        )
        run_key = str(parsed["run_id"]) or f"__missing_run__{len(condition_groups)}"
        group_key = condition + context_key
        condition_groups.setdefault(group_key, {}).setdefault(run_key, []).append(parsed)

    summary_rows: list[dict[str, str]] = []
    # Keep a deterministic baseline: all 32 planned condition groups appear.
    planned_conditions: list[tuple[str, str, str, str]] = []
    for character in CHARACTERS:
        for ugux in UGUX_VALUES:
            for warmup in SWITCH_VALUES:
                for spine_batch in SWITCH_VALUES:
                    planned_conditions.append((character, ugux, warmup, spine_batch))

    def summarize(
        condition: tuple[str, str, str, str],
        context_key: tuple[str, str, str],
        runs: dict[str, list[dict[str, object]]],
    ) -> dict[str, str]:
        character, ugux, warmup, spine_batch = condition
        device, quality, game_build = context_key
        valid_runs = 0
        invalid_runs = 0
        snapshots_seen = 0
        snapshots_ignored = 0
        reasons: list[str] = []
        values: dict[str, list[float | int]] = {name: [] for name in METRIC_FIELDS}
        raw_values: dict[str, list[str]] = {name: [] for name in METRIC_FIELDS}

        for run_rows in runs.values():
            snapshots_seen += len(run_rows)
            representative: dict[str, object] | None = None
            for row in run_rows:
                if row["valid"]:
                    representative = row
                    break
            if representative is None:
                invalid_runs += 1
                if not run_rows:
                    reasons.append("empty_run")
                for row in run_rows:
                    for reason in row["reasons"]:
                        reasons.append(reason)
                continue
            snapshots_ignored += len(run_rows) - 1
            valid_runs += 1
            metrics = representative["metrics"]
            raw_metrics = representative["raw_metrics"]
            for name in METRIC_FIELDS:
                value = metrics.get(name)
                if isinstance(value, (int, float)):
                    values[name].append(value)
                    raw_values[name].append(str(raw_metrics.get(name, fmt_number(value))))

        planned_runs = len(COLD_STARTS)
        missing_cold_starts = max(0, planned_runs - valid_runs)
        if missing_cold_starts > 0:
            reasons.append(f"missing_cold_starts:{missing_cold_starts}")

        medians: dict[str, float | int | None] = {}
        for name in METRIC_FIELDS:
            medians[name] = statistics.median(values[name]) if values[name] else None

        complete = all(bool(value) for value in (device, quality, game_build))
        if not complete:
            reasons.append("comparability_incomplete")

        if valid_runs == 0:
            status = "no_valid_data"
        elif valid_runs < planned_runs:
            status = "partial"
        elif not complete:
            status = "valid_data_comparability_incomplete"
        else:
            status = "ok"

        result: dict[str, str] = {
            "character": character,
            "ugux": ugux,
            "warmup": warmup,
            "spine_batch": spine_batch,
            "device": device,
            "quality": quality,
            "game_build": game_build,
            "comparability_key": f"device={device}|quality={quality}|game_build={game_build}",
            "comparability_complete": "1" if complete else "0",
            "planned_runs": str(planned_runs),
            "valid_runs": str(valid_runs),
            "invalid_runs": str(invalid_runs),
            "missing_cold_starts": str(missing_cold_starts),
            "snapshots_seen": str(snapshots_seen),
            "snapshots_ignored": str(snapshots_ignored),
            "combo_frames_values": ";".join(raw_values["combo_frames"]),
            "combo_frames_median": fmt_number(medians["combo_frames"]),
            "first_cinematic_max_ms_values": ";".join(raw_values["first_cinematic_max_ms"]),
            "first_cinematic_max_ms_median": fmt_number(medians["first_cinematic_max_ms"]),
            "combo_p99_ms_values": ";".join(raw_values["combo_p99_ms"]),
            "combo_p99_cross_run_median_ms": fmt_number(medians["combo_p99_ms"]),
            "all_frames_p99_ms": "",
            "all_frames_p99_reason": ALL_FRAMES_P99_REASON,
            "draw_calls_values": ";".join(raw_values["draw_calls"]),
            "draw_calls_median": fmt_number(medians["draw_calls"]),
            "vram_mb_values": ";".join(raw_values["vram_mb"]),
            "vram_mb_median": fmt_number(medians["vram_mb"]),
            "missing_reasons": join_reasons(reasons),
            "capability_notes": join_reasons(capability_notes_for(character)),
            "status": status,
        }
        return result

    emitted_conditions: set[tuple[str, str, str, str]] = set()
    for group_key, runs in sorted(condition_groups.items()):
        condition = group_key[:4]
        context_key = group_key[4:]
        emitted_conditions.add(condition)
        summary_rows.append(summarize(condition, context_key, runs))

    for condition in planned_conditions:
        if condition in emitted_conditions:
            continue
        character, ugux, warmup, spine_batch = condition
        capability = SKIN_CAPABILITIES[character]
        reasons = [f"missing_cold_starts:{len(COLD_STARTS)}", "comparability_incomplete", "no_samples"]
        if capability["sampling_status"] != "wired":
            reasons.append(f"sampling_unverified:{capability['sampling_status']}")
        summary_rows.append({
            "character": character,
            "ugux": ugux,
            "warmup": warmup,
            "spine_batch": spine_batch,
            "device": "",
            "quality": "",
            "game_build": "",
            "comparability_key": "device=|quality=|game_build=",
            "comparability_complete": "0",
            "planned_runs": str(len(COLD_STARTS)),
            "valid_runs": "0",
            "invalid_runs": "0",
            "missing_cold_starts": str(len(COLD_STARTS)),
            "snapshots_seen": "0",
            "snapshots_ignored": "0",
            "combo_frames_values": "",
            "combo_frames_median": "",
            "first_cinematic_max_ms_values": "",
            "first_cinematic_max_ms_median": "",
            "combo_p99_ms_values": "",
            "combo_p99_cross_run_median_ms": "",
            "all_frames_p99_ms": "",
            "all_frames_p99_reason": ALL_FRAMES_P99_REASON,
            "draw_calls_values": "",
            "draw_calls_median": "",
            "vram_mb_values": "",
            "vram_mb_median": "",
            "missing_reasons": join_reasons(reasons),
            "capability_notes": join_reasons(capability_notes_for(character)),
            "status": "no_valid_data",
        })

    order = {condition: index for index, condition in enumerate(planned_conditions)}
    summary_rows.sort(
        key=lambda row: (
            order.get((row["character"], row["ugux"], row["warmup"], row["spine_batch"]), 999),
            row["device"], row["quality"], row["game_build"],
        )
    )

    meta = {
        "characters": CHARACTERS,
        "ugux_values": UGUX_VALUES,
        "switch_values": SWITCH_VALUES,
        "cold_starts": COLD_STARTS,
        "planned_cells": len(CHARACTERS) * len(UGUX_VALUES) * len(SWITCH_VALUES)
        * len(SWITCH_VALUES) * len(COLD_STARTS),
        "planned_condition_groups": len(planned_conditions),
        "input_rows": len(raw_rows),
        "summary_rows": len(summary_rows),
        "capabilities": SKIN_CAPABILITIES,
        "metrics": {
            "combo_p99_cross_run_median_ms": "median across valid independent runs of each run's combo_p99_ms summary",
            "all_frames_p99_ms": ALL_FRAMES_P99_REASON,
        },
        "caveat": "Samples only validate the tool; without real valid cold-start samples no optimization conclusion may be drawn.",
    }
    return summary_rows, meta


def render_markdown(summary_rows: list[dict[str, str]], meta: dict[str, object]) -> str:
    lines = [
        "# cznlib performance matrix summary",
        "",
        f"Planned cells: {meta['planned_cells']} (4 characters x UG/UX x warmup on/off x spine_batch on/off x 3 independent cold starts).",
        "",
        "Caveat: samples only validate the tool; without real valid cold-start samples no optimization conclusion may be drawn.",
        "",
        "`combo_p99_cross_run_median_ms` is the median of per-run combo P99 summaries, not an all-frames P99. "
        "`all_frames_p99_ms` is left empty because snapshots do not carry every frame.",
        "",
        "Comparisons are only valid within the same `device`, `quality` and `game_build`; "
        "rows with incomplete comparability are flagged and never merged with complete rows.",
        "",
        "## Capabilities",
        "",
        "| character | sampling_status | sampling_entry | spine_batch_status | spine_batch_note |",
        "| --- | --- | --- | --- | --- |",
    ]
    for character, capability in meta["capabilities"].items():
        lines.append(
            f"| {character} | {capability['sampling_status']} | {capability['sampling_entry']} | "
            f"{capability['spine_batch_status']} | {capability['spine_batch_note']} |"
        )
    lines.extend([
        "",
        "## Groups",
        "",
        "| character | ugux | warmup | spine_batch | device | quality | build | valid | status | combo_p99_cross_run_median_ms | all_frames_p99_ms | missing_reasons |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ])
    for row in summary_rows:
        lines.append(
            "| {character} | {ugux} | {warmup} | {spine_batch} | {device} | {quality} | {game_build} | "
            "{valid_runs}/{planned_runs} | {status} | {combo_p99_cross_run_median_ms} | {all_frames_p99_ms} | {missing_reasons} |".format(**row)
        )
    lines.append("")
    return "\n".join(lines)


def write_outputs(out_dir: Path, rows: list[dict[str, str]], columns: list[str], stem: str) -> None:
    write_csv(rows, columns, out_dir / f"{stem}.csv")
    (out_dir / f"{stem}.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def command_plan(out_dir: Path) -> int:
    rows = build_plan()
    out_dir.mkdir(parents=True, exist_ok=True)
    write_outputs(out_dir, rows, PLAN_COLUMNS, "plan")
    print(f"PLAN_CELLS {len(rows)} OUT {out_dir / 'plan.csv'}")
    return 0


def command_aggregate(inputs: list[Path], runs_path: Path | None, out_dir: Path) -> int:
    for path in inputs:
        if not path.is_file():
            print(f"ERROR: input CSV not found: {path}", file=sys.stderr)
            return 2
    runs_meta: dict[str, dict[str, str]] = {}
    if runs_path:
        if not runs_path.is_file():
            print(f"ERROR: runs metadata not found: {runs_path}", file=sys.stderr)
            return 2
        try:
            runs_meta = load_runs_metadata(runs_path)
        except (ValueError, json.JSONDecodeError) as error:
            print(f"ERROR: invalid runs metadata: {error}", file=sys.stderr)
            return 2

    loaded = load_input_rows(inputs)
    summary_rows, meta = aggregate_rows([raw for raw, _ in loaded], runs_meta)
    out_dir.mkdir(parents=True, exist_ok=True)
    write_outputs(out_dir, summary_rows, SUMMARY_COLUMNS, "summary")
    (out_dir / "summary.md").write_text(render_markdown(summary_rows, meta), encoding="utf-8")
    meta_path = out_dir / "aggregate_meta.json"
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    valid_groups = sum(1 for row in summary_rows if int(row["valid_runs"]) > 0)
    print(f"ROWS {len(summary_rows)} GROUPS_WITH_VALID_DATA {valid_groups} OUT {out_dir / 'summary.csv'}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    plan_parser = subparsers.add_parser("plan", help="Generate the 96-cell matrix plan template")
    plan_parser.add_argument("--out-dir", required=True, help="Output directory under tmp/")

    agg_parser = subparsers.add_parser("aggregate", help="Aggregate snapshot CSV rows by independent run")
    agg_parser.add_argument("--input", action="append", required=True, help="Input CSV (repeatable)")
    agg_parser.add_argument("--runs", help="Optional JSON mapping session/run id to device/quality/game_build/run_id/cold_start")
    agg_parser.add_argument("--out-dir", required=True, help="Output directory under tmp/")

    args = parser.parse_args()
    if args.command == "plan":
        return command_plan(Path(args.out_dir))
    if args.command == "aggregate":
        return command_aggregate([Path(item) for item in args.input], Path(args.runs) if args.runs else None, Path(args.out_dir))
    return 2


if __name__ == "__main__":
    sys.exit(main())
