"""Repeatable self-test for tools/cznlib/log_to_csv.py.

Runs both sample logs through the converter (output under tmp/) and requires
the generated CSV bytes to match the checked-in expected CSV files exactly.
Also asserts zero-frame/missing-field rows stay invalid with raw values kept.
"""

import csv
import subprocess
import sys
from pathlib import Path


def main() -> int:
    repo = Path(__file__).resolve().parents[2]
    tool_dir = repo / "tools" / "cznlib"
    samples = tool_dir / "samples"
    out_dir = repo / "tmp" / "cznlib_log_to_csv_selftest"
    out_dir.mkdir(parents=True, exist_ok=True)

    cases = [
        ("sample_valid.log", "sample_valid.expected.csv"),
        ("sample_invalid.log", "sample_invalid.expected.csv"),
    ]
    for log_name, expected_name in cases:
        log_path = samples / log_name
        expected_path = samples / expected_name
        out_path = out_dir / expected_name
        proc = subprocess.run(
            [sys.executable, str(tool_dir / "log_to_csv.py"), "--log", str(log_path), "--out", str(out_path)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        print(proc.stdout, end="")
        if proc.returncode != 0:
            print(f"FAIL: converter returned {proc.returncode} for {log_name}")
            return 1
        actual = out_path.read_text(encoding="utf-8").replace("\r\n", "\n")
        expected = expected_path.read_text(encoding="utf-8").replace("\r\n", "\n")
        if actual != expected:
            print(f"FAIL: CSV mismatch for {log_name}")
            print("--- expected ---")
            print(expected)
            print("--- actual ---")
            print(actual)
            return 1
        print(f"MATCH {log_name} rows={len(actual.strip().splitlines()) - 1}")

    # Semantic spot checks for the invalid sample.
    rows = list(csv.DictReader((out_dir / "sample_invalid.expected.csv").open(encoding="utf-8", newline="")))
    by_seq = {row["seq"]: row for row in rows}
    checks = [
        ("missing context marked", by_seq["000031"]["valid"] == "0" and "missing_context:character" in by_seq["000031"]["invalid_reason"]),
        ("zero frames marked", by_seq["000041"]["valid"] == "0" and "zero_combo_frames" in by_seq["000041"]["invalid_reason"] and by_seq["000041"]["combo_frames"] == "0"),
        ("missing fields empty not zero", by_seq["000042"]["valid"] == "0" and by_seq["000042"]["draw_calls"] == "" and by_seq["000042"]["vram_mb"] == "" and "missing_fields:draw_calls,vram_mb" in by_seq["000042"]["invalid_reason"]),
        ("disabled marked", by_seq["000043"]["valid"] == "0" and "benchmark_disabled" in by_seq["000043"]["invalid_reason"]),
        ("zero first cinematic marked", by_seq["000044"]["valid"] == "0" and "zero_first_cinematic" in by_seq["000044"]["invalid_reason"]),
        ("missing p99 empty", by_seq["000046"]["valid"] == "0" and by_seq["000046"]["combo_p99_ms"] == "" and "missing_fields:combo_p99_ms" in by_seq["000046"]["invalid_reason"]),
    ]
    failed = [name for name, ok in checks if not ok]
    if failed:
        print("FAIL: " + ", ".join(failed))
        return 1

    valid_rows = list(csv.DictReader((out_dir / "sample_valid.expected.csv").open(encoding="utf-8", newline="")))
    if not valid_rows or any(row["valid"] != "1" for row in valid_rows):
        print("FAIL: valid sample contains invalid rows")
        return 1
    if len(valid_rows) != 4:
        print(f"FAIL: expected 4 valid rows, got {len(valid_rows)}")
        return 1

    print("CSV SELFTEST PASS valid_rows=4 invalid_rows=6")
    return 0


if __name__ == "__main__":
    sys.exit(main())
