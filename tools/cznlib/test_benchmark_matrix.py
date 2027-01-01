"""Repeatable self-test for tools/cznlib/benchmark_matrix.py.

Covers the 96-cell plan, independent-run grouping (consecutive snapshots in one
run are not extra cold starts), missing/non-finite/negative invalid handling,
device/quality/build comparability separation, cross-session/run conflict
protection and the combo P99 cross-run median vs all-frames P99 distinction.
Only synthetic rows and the checked-in converter samples are used.
"""

import csv
import json
import subprocess
import sys
from pathlib import Path

TOOL_DIR = Path(__file__).resolve().parent
REPO = TOOL_DIR.parents[1]
sys.path.insert(0, str(TOOL_DIR))

import benchmark_matrix as bm  # noqa: E402


def base_row(**overrides):
    row = {
        "session": "s1",
        "run_id": "r1",
        "character": "yuki",
        "ugux": "ug",
        "warmup": "on",
        "spine_batch": "on",
        "benchmark": "on",
        "seq": "000001",
        "t": "1.0",
        "benchmark_enabled": "True",
        "combo_frames": "180",
        "first_cinematic_max_ms": "42.50",
        "combo_p99_ms": "38.25",
        "draw_calls": "321",
        "vram_mb": "1536.0",
        "valid": "1",
        "invalid_reason": "",
        "device": "device-A",
        "quality": "high",
        "game_build": "0.115.0",
    }
    row.update(overrides)
    return row


def find_group(rows, **conditions):
    matches = []
    for row in rows:
        if all(row.get(key) == value for key, value in conditions.items()):
            matches.append(row)
    return matches


def check(name, condition):
    if not condition:
        raise AssertionError(name)
    print(f"PASS {name}")


def main() -> int:
    out_dir = REPO / "tmp" / "czn-phase2" / "matrix" / "selftest"
    out_dir.mkdir(parents=True, exist_ok=True)

    try:
        # 1. Plan: exactly 96 unique cells across 4 characters, UG/UX, both switches, 3 cold starts.
        plan = bm.build_plan()
        check("plan has 96 cells", len(plan) == 96)
        check("plan cell ids unique", len({row["cell_id"] for row in plan}) == 96)
        check("plan expected sessions unique", len({row["expected_session"] for row in plan}) == 96)
        check("plan characters", {row["character"] for row in plan} == {"meilin", "yuki", "lin", "chizuru"})
        check("plan ugux values", {row["ugux"] for row in plan} == {"ug", "ux"})
        check("plan switches", {(row["warmup"], row["spine_batch"]) for row in plan}
              == {(w, b) for w in ("on", "off") for b in ("on", "off")})
        check("plan cold starts", {row["cold_start"] for row in plan} == {"1", "2", "3"})
        check("plan yuki sampling wired", all(row["sampling_status"] == "wired" for row in plan if row["character"] == "yuki"))
        check("all cinematic dispatch paths wired", all(row["sampling_status"] == "wired" for row in plan))
        check("plan spine batch condition unverified marked",
              all(row["spine_batch_status"] == "condition_unverified" for row in plan))
        check("plan status marks unverified", all(row["plan_status"] != "planned" for row in plan))

        # CLI plan writes deterministic CSV/JSON.
        proc = subprocess.run(
            [sys.executable, str(TOOL_DIR / "benchmark_matrix.py"), "plan", "--out-dir", str(out_dir)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        check("plan CLI exit 0", proc.returncode == 0 and "PLAN_CELLS 96" in proc.stdout)
        first_bytes = (out_dir / "plan.csv").read_bytes()
        proc = subprocess.run(
            [sys.executable, str(TOOL_DIR / "benchmark_matrix.py"), "plan", "--out-dir", str(out_dir)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        check("plan rerun deterministic", proc.returncode == 0 and (out_dir / "plan.csv").read_bytes() == first_bytes)
        with (out_dir / "plan.csv").open(encoding="utf-8", newline="") as handle:
            csv_plan = list(csv.DictReader(handle))
        check("plan CSV has 96 rows", len(csv_plan) == 96)

        # 2. Consecutive snapshots in one run are one cold start; first valid snapshot is kept.
        rows = [
            base_row(seq="1", first_cinematic_max_ms="10", combo_p99_ms="30"),
            base_row(seq="2", first_cinematic_max_ms="99", combo_p99_ms="99"),
        ]
        summary, meta = bm.aggregate_rows(rows)
        group = find_group(summary, character="yuki", ugux="ug", warmup="on", spine_batch="on", device="device-A")
        check("single run group emitted", len(group) == 1)
        check("consecutive snapshots count once", group[0]["valid_runs"] == "1"
              and group[0]["snapshots_seen"] == "2" and group[0]["snapshots_ignored"] == "1")
        check("first valid snapshot kept", group[0]["first_cinematic_max_ms_values"] == "10"
              and group[0]["combo_p99_ms_values"] == "30")
        check("missing cold starts reported", "missing_cold_starts:2" in group[0]["missing_reasons"])
        check("all 32 planned condition groups present", len(summary) == 32 or len(summary) >= 32)
        check("meta planned cells 96", meta["planned_cells"] == 96)

        # 3. Group median across 3 independent runs; combo P99 distinction.
        rows = [
            base_row(run_id="r1", session="s1", combo_p99_ms="30", first_cinematic_max_ms="10", combo_frames="100", draw_calls="300", vram_mb="1000"),
            base_row(run_id="r2", session="s2", combo_p99_ms="40", first_cinematic_max_ms="20", combo_frames="120", draw_calls="310", vram_mb="1010"),
            base_row(run_id="r3", session="s3", combo_p99_ms="50", first_cinematic_max_ms="30", combo_frames="140", draw_calls="320", vram_mb="1020"),
        ]
        summary, _ = bm.aggregate_rows(rows)
        group = find_group(summary, character="yuki", ugux="ug", warmup="on", spine_batch="on", device="device-A")[0]
        check("three independent runs valid", group["valid_runs"] == "3" and group["snapshots_seen"] == "3")
        check("combo p99 cross-run median is 40", group["combo_p99_cross_run_median_ms"] == "40"
              and group["combo_p99_ms_values"] == "30;40;50")
        check("first cinematic median is 20", group["first_cinematic_max_ms_median"] == "20")
        check("reverse input order same median", bm.aggregate_rows(list(reversed(rows)))[0]
              and find_group(bm.aggregate_rows(list(reversed(rows)))[0], character="yuki", ugux="ug", warmup="on", spine_batch="on", device="device-A")[0]["combo_p99_cross_run_median_ms"] == "40")
        check("all frames p99 stays empty", group["all_frames_p99_ms"] == ""
              and "not_computable_from_snapshots" in group["all_frames_p99_reason"])
        check("valid group status ok", group["status"] == "ok" and group["missing_reasons"] == "")

        # 4. Missing, non-finite, negative, zero, disabled and wrong context are invalid.
        invalid_cases = [
            ("missing draw_calls", base_row(run_id="i1", draw_calls=""), "missing_fields:draw_calls"),
            ("nan p99", base_row(run_id="i2", combo_p99_ms="nan"), "invalid_numeric:combo_p99_ms"),
            ("inf vram", base_row(run_id="i3", vram_mb="inf"), "invalid_numeric:vram_mb"),
            ("negative first cinematic", base_row(run_id="i4", first_cinematic_max_ms="-1"), "negative_value:first_cinematic_max_ms"),
            ("zero combo frames", base_row(run_id="i5", combo_frames="0"), "zero_combo_frames"),
            ("zero first cinematic", base_row(run_id="i6", first_cinematic_max_ms="0"), "zero_first_cinematic"),
            ("benchmark disabled", base_row(run_id="i7", benchmark_enabled="False"), "benchmark_disabled"),
            ("benchmark context off", base_row(run_id="i8", benchmark="off"), "benchmark_context_disabled"),
            ("unknown character", base_row(run_id="i9", character="dahlia"), "unknown_character:dahlia"),
            ("missing character", base_row(run_id="i10", character=""), "missing_context:character"),
            ("missing ugux", base_row(run_id="i11", ugux=""), "missing_context:ugux"),
            ("input invalid flag", base_row(run_id="i12", valid="0", invalid_reason="missing_context:x"), "missing_context:x"),
        ]
        for _, row, expected_reason in invalid_cases:
            parsed = bm.parse_row(row, None)
            check(f"invalid case {expected_reason}", (not parsed["valid"]) and expected_reason in parsed["reasons"])
        summary, _ = bm.aggregate_rows([row for _, row, _ in invalid_cases])
        group = find_group(summary, character="yuki", ugux="ug", warmup="on", spine_batch="on", device="device-A")[0]
        # i8 benchmark=off is a separate switch group; the rest are invalid in the on/on group.
        check("all invalid rows not counted valid", group["valid_runs"] == "0" and int(group["invalid_runs"]) >= 1)
        check("invalid reasons exposed", "missing_fields:draw_calls" in group["missing_reasons"]
              and "invalid_numeric:combo_p99_ms" in group["missing_reasons"]
              and "negative_value:first_cinematic_max_ms" in group["missing_reasons"])

        # 5. Different device / quality / game build are never merged.
        rows = [
            base_row(run_id="qa", session="qa", quality="high", combo_p99_ms="30"),
            base_row(run_id="qb", session="qb", quality="low", combo_p99_ms="90"),
            base_row(run_id="qc", session="qc", device="device-B", combo_p99_ms="60"),
            base_row(run_id="qd", session="qd", game_build="0.116.0", combo_p99_ms="70"),
        ]
        summary, _ = bm.aggregate_rows(rows)
        groups = find_group(summary, character="yuki", ugux="ug", warmup="on", spine_batch="on")
        check("four comparability groups kept separate", len(groups) == 4)
        check("each comparability group has one run", all(g["valid_runs"] == "1" for g in groups))
        check("combo p99 not mixed across quality", sorted(g["combo_p99_cross_run_median_ms"] for g in groups) == ["30", "60", "70", "90"])
        check("comparability keys differ", len({g["comparability_key"] for g in groups}) == 4)

        rows = [base_row(run_id="u1", session="u1", device="", quality="", game_build="")]
        summary, _ = bm.aggregate_rows(rows)
        group = find_group(summary, character="yuki", ugux="ug", warmup="on", spine_batch="on")[0]
        check("incomplete comparability flagged", group["comparability_complete"] == "0"
              and "comparability_incomplete" in group["missing_reasons"]
              and group["status"] in {"partial", "valid_data_comparability_incomplete"})

        # 6. Cross-session / cross-run context is never inherited or mixed.
        rows = [
            base_row(run_id="good", session="s-good", character="yuki"),
            base_row(run_id="", session="", character="", ugux=""),
        ]
        summary, _ = bm.aggregate_rows(rows)
        check("missing context not inherited", any("missing_context:character" in row["missing_reasons"] for row in summary))
        rows = [
            base_row(run_id="same-run", session="s1", character="yuki"),
            base_row(run_id="same-run", session="s2", character="lin"),
        ]
        summary, _ = bm.aggregate_rows(rows)
        check("run context conflict rejected", all(row["valid_runs"] == "0" for row in summary if int(row["snapshots_seen"]) > 0)
              and any("run_context_conflict" in row["missing_reasons"] for row in summary))

        summary, _ = bm.aggregate_rows([base_row(run_id="run1"), base_row(run_id="run2")])
        check("one session cannot produce multiple cold starts", all(row["valid_runs"] == "0" for row in summary)
              and any("session_run_conflict" in row["missing_reasons"] for row in summary))
        parsed = bm.parse_row(base_row(), {"character": "lin", "warmup": "true"})
        check("metadata cannot override conflicting snapshot", parsed["reasons"] == ["metadata_conflict:character"])

        # 7. CLI aggregate on a real converter sample (sample_real_snapshot.log + metadata).
        samples = TOOL_DIR / "samples"
        conv_out = out_dir / "sample_real_snapshot.csv"
        proc = subprocess.run(
            [sys.executable, str(TOOL_DIR / "log_to_csv.py"),
             "--log", str(samples / "sample_real_snapshot.log"),
             "--out", str(conv_out),
             "--context", str(samples / "sample_real_snapshot.json")],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        check("converter sample runs", proc.returncode == 0)
        runs_meta_path = out_dir / "sample_runs.json"
        runs_meta_path.write_text(json.dumps({
            "runs": {
                "s-real": {
                    "run_id": "sample-real-01",
                    "device": "sample-device",
                    "quality": "sample-quality",
                    "game_build": "sample-build",
                    "cold_start": 1,
                }
            }
        }), encoding="utf-8")
        agg_out = out_dir / "cli_aggregate"
        proc = subprocess.run(
            [sys.executable, str(TOOL_DIR / "benchmark_matrix.py"), "aggregate",
             "--input", str(conv_out), "--runs", str(runs_meta_path), "--out-dir", str(agg_out)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        check("aggregate CLI exit 0", proc.returncode == 0 and (agg_out / "summary.csv").is_file())
        with (agg_out / "summary.csv").open(encoding="utf-8", newline="") as handle:
            cli_summary = list(csv.DictReader(handle))
        group = find_group(cli_summary, character="meilin", ugux="ug", warmup="on", spine_batch="on",
                           device="sample-device", quality="sample-quality", game_build="sample-build")
        check("CLI sample group present", len(group) == 1)
        check("CLI sample repeated snapshots one run", group[0]["valid_runs"] == "1"
              and group[0]["snapshots_seen"] == "2" and group[0]["snapshots_ignored"] == "1")
        check("CLI sample second snapshot did not become cold start 2", group[0]["missing_cold_starts"] == "2")
        check("CLI sample batch hit remains unverified", "spine_batch_status:condition_unverified" in group[0]["capability_notes"])
        check("CLI sample combo p99 vs all frames distinct",
              group[0]["combo_p99_cross_run_median_ms"] == "38.25" and group[0]["all_frames_p99_ms"] == "")
        summary_md = (agg_out / "summary.md").read_text(encoding="utf-8")
        check("markdown caveat present", "samples only validate the tool" in summary_md)

        # 8. Error exits for bad input metadata.
        bad_meta = out_dir / "bad_runs.json"
        bad_meta.write_text("{not json", encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, str(TOOL_DIR / "benchmark_matrix.py"), "aggregate",
             "--input", str(conv_out), "--runs", str(bad_meta), "--out-dir", str(out_dir / "bad")],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        check("bad metadata exits 2", proc.returncode == 2)
        proc = subprocess.run(
            [sys.executable, str(TOOL_DIR / "benchmark_matrix.py"), "aggregate",
             "--input", str(out_dir / "missing.csv"), "--out-dir", str(out_dir / "bad")],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        check("missing input exits 2", proc.returncode == 2)
    except AssertionError as error:
        print(f"FAIL: {error}")
        return 1

    print("SELFTEST PASS benchmark_matrix")
    return 0


if __name__ == "__main__":
    sys.exit(main())
