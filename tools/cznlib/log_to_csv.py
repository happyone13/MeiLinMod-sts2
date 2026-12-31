"""Convert cznlib.benchmark diagnostic log snapshots into a CSV report.

Actual cznlib snapshot format (CznDebug.Emit + CznBenchmarkSnapshot.Format):
  schema=1 seq=000011 t=2.500000 mod=cznlib channel=resources event=snapshot \
      cznlib.benchmark:benchmark_enabled=True combo_frames=180 \
      first_cinematic_max_ms=42.50 combo_p99_ms=38.25 draw_calls=321 vram_mb=1536.0

Zero/missing measurements are never filled with 0 or reported as gains: the
original raw value is kept (empty when absent), valid=0, and invalid_reason
lists every cause.

Context dimensions come from any log line carrying key=value tokens:
  session=, character= (or role/skin/actor), ugux= (or cinematic/phase/showcase),
  warmup=, spine_batch=, benchmark= (also CZNLIB_WARMUP / CZNLIB_SPINE_BATCH /
  CZNLIB_BENCHMARK). Values persist until a later line overrides them.

Usage:
  python tools/cznlib/log_to_csv.py --log <input.log> --out <output.csv>
"""

import argparse
import csv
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
CONTEXT_FIELDS = ["session", "character", "ugux", "warmup", "spine_batch", "benchmark"]
TOKEN_RE = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)=([^\s|]+)")
BENCHMARK_MARKER = "cznlib.benchmark:"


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


def update_context(context: dict[str, str], tokens: dict[str, str], line: str) -> None:
    for key, value in tokens.items():
        lower_key = key.lower()
        if lower_key == "session":
            context["session"] = value
        elif lower_key in {"character", "role", "skin", "actor"}:
            context["character"] = value
        elif lower_key in {"ugux", "cinematic", "phase", "showcase", "first_cinematic"}:
            normalized = normalize_ugux(value)
            if normalized:
                context["ugux"] = normalized
        elif lower_key in {"warmup", "cznlib_warmup"}:
            normalized = normalize_switch(value)
            if normalized:
                context["warmup"] = normalized
        elif lower_key in {"spine_batch", "cznlib_spine_batch"}:
            normalized = normalize_switch(value)
            if normalized:
                context["spine_batch"] = normalized
        elif lower_key in {"benchmark", "cznlib_benchmark"}:
            normalized = normalize_switch(value)
            if normalized:
                context["benchmark"] = normalized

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
                context[field] = normalized


def convert_log(log_path: Path) -> list[dict[str, str]]:
    context = {field: "" for field in CONTEXT_FIELDS}
    rows: list[dict[str, str]] = []
    for raw_line in log_path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        tokens = dict(TOKEN_RE.findall(raw_line))
        update_context(context, tokens, raw_line)
        marker_index = raw_line.find(BENCHMARK_MARKER)
        if marker_index < 0:
            continue

        metrics_text = raw_line[marker_index + len(BENCHMARK_MARKER):]
        metrics = dict(TOKEN_RE.findall(metrics_text))

        row = {column: "" for column in COLUMNS}
        row["session"] = context["session"]
        row["character"] = context["character"]
        row["ugux"] = context["ugux"]
        row["warmup"] = context["warmup"]
        row["spine_batch"] = context["spine_batch"]
        row["benchmark"] = context["benchmark"]
        row["seq"] = tokens.get("seq", "")
        row["t"] = tokens.get("t", "")

        missing: list[str] = []
        invalid_numeric: list[str] = []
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
                parsed_numbers[field] = parser(raw_value)
            except ValueError:
                invalid_numeric.append(field)

        reasons: list[str] = []
        if missing:
            reasons.append("missing_fields:" + ",".join(missing))
        if invalid_numeric:
            reasons.append("invalid_numeric:" + ",".join(invalid_numeric))
        if metrics.get("benchmark_enabled") == "False":
            reasons.append("benchmark_disabled")
        combo_frames = parsed_numbers.get("combo_frames")
        if isinstance(combo_frames, int) and combo_frames == 0:
            reasons.append("zero_combo_frames")
        first_max = parsed_numbers.get("first_cinematic_max_ms")
        if isinstance(first_max, float) and first_max == 0.0:
            reasons.append("zero_first_cinematic")
        missing_context = [field for field in CONTEXT_FIELDS if not context[field]]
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
    args = parser.parse_args()

    log_path = Path(args.log)
    if not log_path.is_file():
        print(f"ERROR: log not found: {log_path}", file=sys.stderr)
        return 2
    rows = convert_log(log_path)
    write_csv(rows, Path(args.out))
    valid_count = sum(1 for row in rows if row["valid"] == "1")
    print(f"ROWS {len(rows)} VALID {valid_count} INVALID {len(rows) - valid_count}")
    print(f"CSV {Path(args.out).resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
