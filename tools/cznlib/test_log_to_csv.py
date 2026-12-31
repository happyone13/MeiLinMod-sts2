"""Repeatable self-test for tools/cznlib/log_to_csv.py.

Runs the checked-in sample logs through the converter (output under tmp/) and
requires the generated CSV bytes to match the checked-in expected CSV files
exactly. Also covers the real cznlib snapshot format (multi-provider, no
context), metadata/CLI context entry, session switching, unrelated lines,
context conflicts, missing fields, zero samples, disabled collection and
non-finite numbers. Raw values stay visible and invalid rows stay invalid.
"""

import csv
import json
import subprocess
import sys
from pathlib import Path


def run_converter(repo: Path, log_path: Path, out_path: Path, extra: list[str] | None = None):
    tool_dir = repo / "tools" / "cznlib"
    command = [sys.executable, str(tool_dir / "log_to_csv.py"), "--log", str(log_path), "--out", str(out_path)]
    if extra:
        command.extend(extra)
    return subprocess.run(
        command, capture_output=True, text=True, encoding="utf-8", errors="replace",
    )


def read_rows(out_path: Path):
    return list(csv.DictReader(out_path.open(encoding="utf-8", newline="")))


def main() -> int:
    repo = Path(__file__).resolve().parents[2]
    tool_dir = repo / "tools" / "cznlib"
    samples = tool_dir / "samples"
    out_dir = repo / "tmp" / "cznlib_log_to_csv_selftest"
    out_dir.mkdir(parents=True, exist_ok=True)

    cases = [
        ("sample_valid.log", "sample_valid.expected.csv", []),
        ("sample_invalid.log", "sample_invalid.expected.csv", []),
        (
            "sample_real_snapshot.log",
            "sample_real_snapshot.expected.csv",
            ["--context", str(samples / "sample_real_snapshot.json")],
        ),
    ]
    for log_name, expected_name, extra in cases:
        log_path = samples / log_name
        expected_path = samples / expected_name
        out_path = out_dir / expected_name
        proc = run_converter(repo, log_path, out_path, extra)
        print(proc.stdout, end="")
        if proc.returncode != 0:
            print(f"FAIL: converter returned {proc.returncode} for {log_name}")
            print(proc.stderr)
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
    rows = read_rows(out_dir / "sample_invalid.expected.csv")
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

    valid_rows = read_rows(out_dir / "sample_valid.expected.csv")
    if not valid_rows or any(row["valid"] != "1" for row in valid_rows):
        print("FAIL: valid sample contains invalid rows")
        return 1
    if len(valid_rows) != 4:
        print(f"FAIL: expected 4 valid rows, got {len(valid_rows)}")
        return 1

    # Real snapshot format: multi-provider line parses only the benchmark provider;
    # unrelated mod line does not pollute context.
    real_rows = {row["seq"]: row for row in read_rows(out_dir / "sample_real_snapshot.expected.csv")}
    checks = [
        ("real multi-provider valid", real_rows["000050"]["valid"] == "1" and real_rows["000050"]["character"] == "meilin" and real_rows["000050"]["combo_frames"] == "180"),
        ("unrelated mod ignored", real_rows["000050"]["character"] == "meilin" and real_rows["000050"]["ugux"] == "ug"),
        ("zero-sample snapshot invalid", real_rows["000051"]["valid"] == "0" and "zero_combo_frames" in real_rows["000051"]["invalid_reason"] and real_rows["000051"]["invalid_reason"].count("zero_first_cinematic") == 1),
    ]
    failed = [name for name, ok in checks if not ok]
    if failed:
        print("FAIL: " + ", ".join(failed))
        return 1

    # Edge cases generated locally under tmp/.
    edge_dir = out_dir / "edge"
    edge_dir.mkdir(parents=True, exist_ok=True)
    snapshot = (
        "schema=1 seq={seq} t=1.000000 mod=cznlib channel=resources event=snapshot "
        "cznlib.benchmark:benchmark_enabled=True combo_frames={frames} first_cinematic_max_ms=10.00 "
        "combo_p99_ms=20.00 draw_calls=100 vram_mb=512.0\n"
    )

    # 1) No context at all on real snapshot -> missing_context for all six.
    no_context_log = edge_dir / "no_context.log"
    no_context_log.write_text(snapshot.format(seq="000100", frames="120"), encoding="utf-8")
    no_context_out = edge_dir / "no_context.csv"
    proc = run_converter(repo, no_context_log, no_context_out)
    if proc.returncode != 0:
        print("FAIL: no-context conversion failed")
        return 1
    row = read_rows(no_context_out)[0]
    checks = [
        ("no-context invalid", row["valid"] == "0" and "missing_context:session,character,ugux,warmup,spine_batch,benchmark" in row["invalid_reason"]),
    ]

    # 2) CLI context fills the real snapshot format.
    cli_out = edge_dir / "cli_context.csv"
    proc = run_converter(repo, no_context_log, cli_out, [
        "--session", "s9", "--character", "yuki", "--ugux", "ux",
        "--warmup", "off", "--spine-batch", "on", "--benchmark", "on",
    ])
    row = read_rows(cli_out)[0]
    checks.append(("cli context valid", proc.returncode == 0 and row["valid"] == "1" and row["character"] == "yuki" and row["ugux"] == "ux" and row["warmup"] == "off"))

    # 3) Conflict between CLI parameter and log context.
    conflict_log = edge_dir / "conflict.log"
    conflict_log.write_text(
        "schema=1 seq=000110 t=1.000000 mod=cznlib channel=presentation event=benchmark.context "
        "session=s10 character=meilin ugux=ug warmup=on spine_batch=on benchmark=on\n"
        + snapshot.format(seq="000111", frames="120"),
        encoding="utf-8",
    )
    conflict_out = edge_dir / "conflict.csv"
    proc = run_converter(repo, conflict_log, conflict_out, ["--character", "yuki"])
    row = read_rows(conflict_out)[0]
    checks.append((
        "cli/log conflict marked",
        proc.returncode == 0 and row["valid"] == "0"
        and "context_conflict:character" in row["invalid_reason"]
        and row["character"] == "meilin",
    ))

    # 4) Session switch must not carry the previous session's role.
    switch_log = edge_dir / "session_switch.log"
    switch_log.write_text(
        "schema=1 seq=000120 t=1.000000 mod=cznlib channel=presentation event=benchmark.context "
        "session=s11 character=meilin ugux=ug warmup=on spine_batch=on benchmark=on\n"
        + snapshot.format(seq="000121", frames="120")
        + "schema=1 seq=000130 t=2.000000 mod=cznlib channel=presentation event=benchmark.context "
          "session=s12 ugux=ux warmup=on spine_batch=on benchmark=on\n"
        + snapshot.format(seq="000131", frames="130"),
        encoding="utf-8",
    )
    switch_out = edge_dir / "session_switch.csv"
    proc = run_converter(repo, switch_log, switch_out)
    rows = {row["seq"]: row for row in read_rows(switch_out)}
    checks.append(("session s11 valid", rows["000121"]["valid"] == "1" and rows["000121"]["character"] == "meilin"))
    checks.append((
        "session switch drops old role",
        rows["000131"]["session"] == "s12" and rows["000131"]["character"] == ""
        and rows["000131"]["valid"] == "0"
        and "missing_context:character" in rows["000131"]["invalid_reason"],
    ))

    # 5) Unrelated (non-cznlib) character line does not set context.
    unrelated_log = edge_dir / "unrelated.log"
    unrelated_log.write_text(
        "schema=1 seq=000140 t=1.000000 mod=yukimod channel=presentation event=other "
        "session=s13 character=lin ugux=ux warmup=off spine_batch=off benchmark=on\n"
        + snapshot.format(seq="000141", frames="120"),
        encoding="utf-8",
    )
    unrelated_out = edge_dir / "unrelated.csv"
    proc = run_converter(repo, unrelated_log, unrelated_out)
    row = read_rows(unrelated_out)[0]
    checks.append(("unrelated line ignored", row["session"] == "" and row["character"] == "" and row["valid"] == "0"))

    # 6) Non-finite numbers and negative values stay invalid with raw text kept.
    nonfinite_log = edge_dir / "nonfinite.log"
    nonfinite_log.write_text(
        "schema=1 seq=000150 t=1.000000 mod=cznlib channel=presentation event=benchmark.context "
        "session=s14 character=chizuru ugux=ug warmup=on spine_batch=on benchmark=on\n"
        "schema=1 seq=000151 t=2.000000 mod=cznlib channel=resources event=snapshot "
        "cznlib.benchmark:benchmark_enabled=True combo_frames=120 first_cinematic_max_ms=nan "
        "combo_p99_ms=inf draw_calls=-5 vram_mb=512.0\n"
        "schema=1 seq=000152 t=3.000000 mod=cznlib channel=resources event=snapshot "
        "cznlib.benchmark:benchmark_enabled=True combo_frames=120 first_cinematic_max_ms=10.00 "
        "combo_p99_ms=20.00 draw_calls=100 vram_mb=-1.0\n",
        encoding="utf-8",
    )
    nonfinite_out = edge_dir / "nonfinite.csv"
    proc = run_converter(repo, nonfinite_log, nonfinite_out)
    rows = {row["seq"]: row for row in read_rows(nonfinite_out)}
    checks.append((
        "non-finite marked",
        rows["000151"]["valid"] == "0" and "invalid_numeric:first_cinematic_max_ms,combo_p99_ms" in rows["000151"]["invalid_reason"]
        and rows["000151"]["first_cinematic_max_ms"] == "nan" and rows["000151"]["combo_p99_ms"] == "inf",
    ))
    checks.append((
        "negative marked",
        rows["000151"]["valid"] == "0" and "negative_value:draw_calls" in rows["000151"]["invalid_reason"]
        and rows["000152"]["valid"] == "0" and "negative_value:vram_mb" in rows["000152"]["invalid_reason"],
    ))

    # 7) Metadata JSON sessions block supplies per-session role on switch.
    meta_path = edge_dir / "meta_sessions.json"
    meta_path.write_text(json.dumps({
        "default": {"warmup": "on", "spine_batch": "on", "benchmark": "on"},
        "sessions": {
            "s15": {"character": "meilin", "ugux": "ug"},
            "s16": {"character": "yuki", "ugux": "ux"},
        },
    }), encoding="utf-8")
    meta_log = edge_dir / "meta_sessions.log"
    meta_log.write_text(
        "schema=1 seq=000160 t=1.000000 mod=cznlib channel=presentation event=benchmark.context session=s15\n"
        + snapshot.format(seq="000161", frames="120")
        + "schema=1 seq=000162 t=2.000000 mod=cznlib channel=presentation event=benchmark.context session=s16\n"
        + snapshot.format(seq="000163", frames="140"),
        encoding="utf-8",
    )
    meta_out = edge_dir / "meta_sessions.csv"
    proc = run_converter(repo, meta_log, meta_out, ["--context", str(meta_path)])
    rows = {row["seq"]: row for row in read_rows(meta_out)}
    checks.append((
        "metadata per-session valid",
        proc.returncode == 0 and rows["000161"]["valid"] == "1" and rows["000161"]["character"] == "meilin"
        and rows["000163"]["valid"] == "1" and rows["000163"]["character"] == "yuki",
    ))

    # 8) Invalid metadata file gives a nonzero exit with an error message.
    bad_meta = edge_dir / "bad_meta.json"
    bad_meta.write_text("{ not json", encoding="utf-8")
    proc = run_converter(repo, no_context_log, edge_dir / "bad_meta.csv", ["--context", str(bad_meta)])
    checks.append(("bad metadata fails", proc.returncode != 0 and "ERROR" in proc.stderr))

    failed = [name for name, ok in checks if not ok]
    if failed:
        print("FAIL: " + ", ".join(failed))
        return 1

    print("CSV SELFTEST PASS valid_rows=4 invalid_rows=6 real_snapshots=2 edge_checks=" + str(len(checks)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
