"""Convert cznlib.benchmark diagnostic log snapshots into a CSV report.

Actual cznlib snapshot format (CznDebug.Emit + CznBenchmarkSnapshot.Format):
  schema=1 seq=000011 t=2.500000 mod=cznlib channel=resources event=snapshot cznlib.benchmark:benchmark_enabled=True combo_frames=180 first_cinematic_max_ms=42.50 combo_p99_ms=38.25 draw_calls=321 vram_mb=1536.0

The real cznlib code emits this snapshot only on an explicit
CznDebug.DumpResourceSnapshot() call (settings button / test hook), as one
`event=snapshot` line containing every registered provider joined by " | ".
It does NOT emit session/character/ugux/warmup/spine_batch/benchmark context
tokens, so real logs usually need explicit context from CLI options or a local
metadata JSON file (--context). The converter never guesses context from the
log file name.

Zero/missing measurements are never filled with 0 or reported as gains: the
original raw value is kept (empty when absent), valid=0, and invalid_reason
lists every cause. Non-finite numbers (nan/inf) and negative values are invalid.

Context dimensions:
  session, character, ugux (ug/ux), warmup, spine_batch, benchmark

Context sources (highest precedence first):
  1. cznlib-owned log lines (mod=cznlib / benchmark.context / cznlib.benchmark
     / CZNLIB_* environment pairs). Other-mod and unrelated lines are ignored.
  2. CLI options (--session/--character/--ugux/--warmup/--spine-batch/--benchmark)
  3. metadata JSON (--context):
       {
         "default":  {"character": "meilin", "ugux": "ug", "warmup": "on"},
         "sessions": {"s1": {"character": "meilin", "ugux": "ug"}}
       }
     A flat top-level object without "default"/"sessions" is treated as the
     default block. Session keys are matched against the resolved session id.

Rules:
  - When the log starts a new session token value, log-derived context from
    the previous session is dropped (a role is never carried across sessions).
  - If two non-empty sources disagree for a field on a row, the row is marked
    invalid with context_conflict:<field>; the higher-precedence value is kept.
  - If any of the six context fields is still empty, the row is invalid with
    missing_context:<fields> (same as the original tool).

Usage:
  python tools/cznlib/log_to_csv.py --log <input.log> --out <output.csv>
  python tools/cznlib/log_to_csv.py --log <input.log> --out <output.csv> \
      --context tmp/run_context.json
  python tools/cznlib/log_to_csv.py --log <input.log> --out <output.csv> \
      --session s1 --character meilin --ugux ug --warmup on --spine-batch on --benchmark on
"""

import argparse
import csv
import json
import math
import re
import sys
from pathlib import Path

COLUMNS = [
    "session", "character", "ugux", "warmup", "spine_batch", "benchmark",
    "seq", "t", "benchmark_enabled", "combo_frames", "first_cinematic_max_ms",
    "combo_p99_ms", "draw_calls", "vram_mb", "valid", "invalid_reason",
]

METRIC_FIELDS = [
    "benchmark_enabled", "combo_frames", "first_cinematic_max_ms",
    "combo_p99_ms", "draw_calls", "vram_mb",
]
NUMERIC_FIELDS = {
    "combo_frames": int,
    "first_cinematic_max_ms": float,
    "combo_p99_ms": float,
    "draw_calls": int,
    "vram_mb": float,
}
NON_NEGATIVE_FIELDS = {
    "combo_frames", "first_cinematic_max_ms", "combo_p99_ms", "draw_calls", "vram_mb",
}
CONTEXT_FIELDS = ["session", "character", "ugux", "warmup", "spine_batch", "benchmark"]
TOKEN_RE = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)=([^\s|]+)")
BENCHMARK_MARKER = "cznlib.benchmark:"
MOD_MARKER = "mod=cznlib"


def normalize_switch(value: str) -> str:
    lowered = value.strip().lower()
    if lowered in {"1", "true", "on", "yes"}:
        return "on"
    if lowered in {"0", "false", "off", "no"}:
        return "off"
    return ""


def normalize_ugux(value: str) -> str:
    lowered = value.strip().lower()
    return lowered if lowered in {"ug", "ux"} else ""


def normalize_context_value(field: str, value: str) -> str:
    if field in {"warmup", "spine_batch", "benchmark"}:
        return normalize_switch(value)
    if field == "ugux":
        return normalize_ugux(value)
    return value.strip()


def token_to_field(key: str) -> str:
    lower_key = key.lower()
    if lower_key == "session":
        return "session"
    if lower_key in {"character", "role", "skin", "actor"}:
        return "character"
    if lower_key in {"ugux", "cinematic", "phase", "showcase", "first_cinematic"}:
        return "ugux"
    if lower_key in {"warmup", "cznlib_warmup"}:
        return "warmup"
    if lower_key in {"spine_batch", "cznlib_spine_batch"}:
        return "spine_batch"
    if lower_key in {"benchmark", "cznlib_benchmark"}:
        return "benchmark"
    return ""


def is_cznlib_owned_line(tokens: dict[str, str], line: str) -> bool:
    mod = tokens.get("mod") or tokens.get("Mod")
    if mod is not None:
        return mod.strip().lower() == "cznlib"
    if "event=benchmark.context" in line:
        return True
    if BENCHMARK_MARKER in line:
        return True
    if "CZNLIB_" in line.upper():
        return True
    return False


def apply_line_context(log_context: dict[str, str], tokens: dict[str, str], line: str) -> None:
    if not is_cznlib_owned_line(tokens, line):
        return

    incoming_session = tokens.get("session") or tokens.get("Session")
    if incoming_session:
        incoming_session = incoming_session.strip()
        previous_session = log_context.get("session", "")
        if previous_session and incoming_session != previous_session:
            # Never carry a previous session's role or context into the new one.
            for field in CONTEXT_FIELDS:
                if field != "session":
                    log_context[field] = ""
        log_context["session"] = incoming_session

    for key, value in tokens.items():
        field = token_to_field(key)
        if not field or field == "session":
            continue
        normalized = normalize_context_value(field, value)
        if normalized:
            log_context[field] = normalized

    # Also accept compact environment-style pairs such as "CZNLIB_WARMUP=0".
    for env_name, field in (
        ("CZNLIB_WARMUP", "warmup"),
        ("CZNLIB_SPINE_BATCH", "spine_batch"),
        ("CZNLIB_BENCHMARK", "benchmark"),
    ):
        match = re.search(rf"\b{env_name}\s*[=:]\s*([^\s|,;]+)", line)
        if match:
            normalized = normalize_switch(match.group(1))
            if normalized:
                log_context[field] = normalized


def load_metadata(path: Path) -> tuple[dict[str, str], dict[str, dict[str, str]]]:
    raw = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(raw, dict):
        raise ValueError("context metadata must be a JSON object")

    def parse_block(block: object, where: str) -> dict[str, str]:
        result = {field: "" for field in CONTEXT_FIELDS}
        if not isinstance(block, dict):
            raise ValueError(f"context metadata {where} must be an object")
        for key, value in block.items():
            field = token_to_field(key)
            if not field:
                raise ValueError(f"context metadata {where} has unknown key: {key}")
            if not isinstance(value, str):
                raise ValueError(f"context metadata {where}.{key} must be a string")
            normalized = normalize_context_value(field, value)
            if value.strip() and not normalized:
                raise ValueError(f"context metadata {where}.{key} has invalid value: {value}")
            result[field] = normalized
        return result

    defaults = {field: "" for field in CONTEXT_FIELDS}
    sessions: dict[str, dict[str, str]] = {}
    if "default" in raw or "sessions" in raw:
        if "default" in raw:
            defaults = parse_block(raw["default"], "default")
        sessions_raw = raw.get("sessions", {})
        if not isinstance(sessions_raw, dict):
            raise ValueError("context metadata sessions must be an object")
        for session_id, block in sessions_raw.items():
            sessions[str(session_id)] = parse_block(block, f"sessions.{session_id}")
    else:
        defaults = parse_block(raw, "default")
    return defaults, sessions


def resolve_context(
    log_context: dict[str, str],
    cli_values: dict[str, str],
    meta_defaults: dict[str, str],
    meta_sessions: dict[str, dict[str, str]],
) -> tuple[dict[str, str], list[str]]:
    resolved_session = (
        log_context.get("session")
        or cli_values.get("session")
        or meta_defaults.get("session")
        or ""
    )
    session_meta = meta_sessions.get(resolved_session, {})
    resolved: dict[str, str] = {}
    conflicts: list[str] = []
    for field in CONTEXT_FIELDS:
        candidates = [
            (log_context.get(field, ""), "log"),
            (cli_values.get(field, ""), "cli"),
            (session_meta.get(field, ""), "metadata.session"),
            (meta_defaults.get(field, ""), "metadata.default"),
        ]
        non_empty = [(value, source) for value, source in candidates if value]
        if not non_empty:
            resolved[field] = ""
            continue
        resolved[field] = non_empty[0][0]
        distinct = {value for value, _ in non_empty}
        if len(distinct) > 1:
            conflicts.append(field)
    return resolved, conflicts


def convert_log(
    log_path: Path,
    cli_values: dict[str, str] | None = None,
    meta_defaults: dict[str, str] | None = None,
    meta_sessions: dict[str, dict[str, str]] | None = None,
) -> list[dict[str, str]]:
    cli_values = cli_values or {field: "" for field in CONTEXT_FIELDS}
    meta_defaults = meta_defaults or {field: "" for field in CONTEXT_FIELDS}
    meta_sessions = meta_sessions or {}
    log_context = {field: "" for field in CONTEXT_FIELDS}
    rows: list[dict[str, str]] = []
    for raw_line in log_path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        tokens = dict(TOKEN_RE.findall(raw_line))
        apply_line_context(log_context, tokens, raw_line)
        marker_index = raw_line.find(BENCHMARK_MARKER)
        if marker_index < 0:
            continue

        metrics_text = raw_line[marker_index + len(BENCHMARK_MARKER):]
        provider_end = metrics_text.find(" | ")
        if provider_end >= 0:
            metrics_text = metrics_text[:provider_end]
        metrics = dict(TOKEN_RE.findall(metrics_text))

        resolved, conflicts = resolve_context(log_context, cli_values, meta_defaults, meta_sessions)

        row = {column: "" for column in COLUMNS}
        for field in CONTEXT_FIELDS:
            row[field] = resolved[field]
        row["seq"] = tokens.get("seq", "")
        row["t"] = tokens.get("t", "")

        missing: list[str] = []
        invalid_numeric: list[str] = []
        negative_values: list[str] = []
        parsed_numbers: dict[str, float | int] = {}
        for field in METRIC_FIELDS:
            raw_value = metrics.get(field)
            if raw_value is None or raw_value == "":
                missing.append(field)
                row[field] = ""
                continue
            row[field] = raw_value
            if field == "benchmark_enabled":
                if raw_value not in {"True", "False"}:
                    invalid_numeric.append(field)
                continue
            parser = NUMERIC_FIELDS[field]
            try:
                parsed = parser(raw_value)
            except ValueError:
                invalid_numeric.append(field)
                continue
            if isinstance(parsed, float) and not math.isfinite(parsed):
                invalid_numeric.append(field)
                continue
            if field in NON_NEGATIVE_FIELDS and parsed < 0:
                negative_values.append(field)
                continue
            parsed_numbers[field] = parsed

        reasons: list[str] = []
        if missing:
            reasons.append("missing_fields:" + ",".join(missing))
        if invalid_numeric:
            reasons.append("invalid_numeric:" + ",".join(invalid_numeric))
        if negative_values:
            reasons.append("negative_value:" + ",".join(negative_values))
        if metrics.get("benchmark_enabled") == "False":
            reasons.append("benchmark_disabled")
        combo_frames = parsed_numbers.get("combo_frames")
        if isinstance(combo_frames, int) and combo_frames == 0:
            reasons.append("zero_combo_frames")
        first_max = parsed_numbers.get("first_cinematic_max_ms")
        if isinstance(first_max, float) and first_max == 0.0:
            reasons.append("zero_first_cinematic")
        if conflicts:
            reasons.append("context_conflict:" + ",".join(conflicts))
        missing_context = [field for field in CONTEXT_FIELDS if not resolved[field]]
        if missing_context:
            reasons.append("missing_context:" + ",".join(missing_context))

        row["valid"] = "1" if not reasons else "0"
        row["invalid_reason"] = ";".join(reasons)
        rows.append(row)
    return rows


def write_csv(rows: list[dict[str, str]], out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", required=True, help="Input log file")
    parser.add_argument("--out", required=True, help="Output CSV path (write under tmp/)")
    parser.add_argument("--context", help="Optional local JSON metadata file with default/sessions context")
    parser.add_argument("--session", default="")
    parser.add_argument("--character", default="")
    parser.add_argument("--ugux", default="")
    parser.add_argument("--warmup", default="")
    parser.add_argument("--spine-batch", dest="spine_batch", default="")
    parser.add_argument("--benchmark", default="")
    args = parser.parse_args()

    log_path = Path(args.log)
    if not log_path.is_file():
        print(f"ERROR: log not found: {log_path}", file=sys.stderr)
        return 2

    cli_values = {field: "" for field in CONTEXT_FIELDS}
    for field, raw in (
        ("session", args.session),
        ("character", args.character),
        ("ugux", args.ugux),
        ("warmup", args.warmup),
        ("spine_batch", args.spine_batch),
        ("benchmark", args.benchmark),
    ):
        if raw.strip():
            normalized = normalize_context_value(field, raw)
            if not normalized:
                print(f"ERROR: invalid --{field.replace('_', '-')} value: {raw}", file=sys.stderr)
                return 2
            cli_values[field] = normalized

    meta_defaults = {field: "" for field in CONTEXT_FIELDS}
    meta_sessions: dict[str, dict[str, str]] = {}
    if args.context:
        context_path = Path(args.context)
        if not context_path.is_file():
            print(f"ERROR: context metadata not found: {context_path}", file=sys.stderr)
            return 2
        try:
            meta_defaults, meta_sessions = load_metadata(context_path)
        except (ValueError, json.JSONDecodeError) as error:
            print(f"ERROR: invalid context metadata: {error}", file=sys.stderr)
            return 2

    rows = convert_log(log_path, cli_values, meta_defaults, meta_sessions)
    write_csv(rows, Path(args.out))
    valid_count = sum(1 for row in rows if row["valid"] == "1")
    print(f"ROWS {len(rows)} VALID {valid_count} INVALID {len(rows) - valid_count}")
    print(f"CSV {Path(args.out).resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
