"""Read-only asset inventory and static reference audit for the cznlib workspace.

Scans the actual resource roots of MeiLinMod-sts2, YukiMod and cznlib without
modifying, moving or loading any game asset. Two subcommands:

  scan  - inventory resources by repo/character/skin/type, source bytes,
          largest file, cross-file identical content groups (size first, then
          SHA-256 for same-size candidates), plus exported PCK sizes and
          clearly-labelled decoded-texture estimates (not measured VRAM).
  refs  - collect res:// references from scenes/resources, atlas pages,
          .import/.uid sidecars, C# string constants/literals, warmup manifests
          and PCK directories; classify deterministic missing, runtime
          concatenation, external dependency, case ambiguity, export filter and
          suspected unused resources.

Nothing in the scanned repositories is modified. Outputs are written only to
the requested --out directory (use tmp/).

Usage (run from MeiLinMod-sts2):
  python tools/cznlib/asset_audit.py scan --out tmp/deveco-night/B
  python tools/cznlib/asset_audit.py refs --out tmp/deveco-night/B
  python tools/cznlib/asset_audit.py all --out tmp/deveco-night/B
  python tools/cznlib/asset_audit.py scan --workspace <dir> \
      --root MeiLinMod-sts2=MeiLinMod:meilin --out <dir>
  python tools/cznlib/test_asset_audit.py
"""

import argparse
import fnmatch
import hashlib
import json
import os
import re
import struct
import sys
from collections import Counter, defaultdict
from pathlib import Path

TYPE_BY_EXT = {
    ".tscn": "scene",
    ".scn": "scene",
    ".tres": "resource",
    ".res": "resource",
    ".skel": "spine_skeleton",
    ".atlas": "spine_atlas",
    ".png": "image",
    ".webp": "image",
    ".anim": "animation",
    ".cfx": "animation",
    ".particle": "animation",
    ".mp4": "video",
    ".webm": "video",
    ".ogv": "video",
    ".avi": "video",
    ".mov": "video",
    ".wav": "audio",
    ".ogg": "audio",
    ".mp3": "audio",
    ".flac": "audio",
}

SCAN_EXTENSIONS = sorted(TYPE_BY_EXT)

EXCLUDED_DIRS = {
    ".git", ".godot", ".idea", ".vs", ".codex_tmp", ".agents",
    "bin", "obj", "tmp", "tmpmods", "packages", "node_modules", "tests",
    "tools", "docs", "addons", "outputs", "logs", "skills", "__pycache__",
}

# Default roots match the three repos' exported resource namespaces.
DEFAULT_ROOTS = [
    # repo, relative root, character, skin (skin "auto" derives from path)
    ("MeiLinMod-sts2", "MeiLinMod", "meilin", "default"),
    ("YukiMod", "YukiMod", "yuki", "auto"),
    ("YukiMod", "images", "yuki", "base-override"),
    ("YukiMod", "scenes", "yuki", "base-override"),
    ("cznlib", "cznlib", "cznlib", "shared"),
]

DEFAULT_PACKAGES = {
    "MeiLinMod-sts2": ("MeiLinMod", "MeiLinMod.pck"),
    "YukiMod": ("YukiMod", "YukiMod.pck"),
    "cznlib": ("cznlib", "cznlib.pck"),
}

MOD_PREFIX_OWNER = {
    "MeiLinMod": "MeiLinMod-sts2",
    "YukiMod": "YukiMod",
    "cznlib": "cznlib",
}


def repo_default_package(workspace: Path, repo: str):
    entry = DEFAULT_PACKAGES.get(repo)
    if not entry:
        return None
    folder, filename = entry
    candidates = [
        workspace / repo / "tmp" / "czn-115" / "package" / "mods" / folder / filename,
        workspace / "MeiLinMod-sts2" / "tmp" / "czn-115" / "package" / "mods" / folder / filename,
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def parse_root_specs(specs):
    """Parse --root repo=relpath[:character[:skin]] into root records."""
    roots = []
    for spec in specs:
        if "=" not in spec:
            raise ValueError(f"--root expects NAME=RELATIVE_PATH[:character[:skin]]: {spec}")
        label, rest = spec.split("=", 1)
        parts = rest.split(":")
        rel = parts[0]
        character = parts[1] if len(parts) > 1 and parts[1] else label
        skin = parts[2] if len(parts) > 2 and parts[2] else "auto"
        roots.append({"repo": label, "rel": rel, "character": character, "skin": skin})
    return roots


def build_roots(workspace: Path, root_specs=None):
    if root_specs:
        roots = parse_root_specs(root_specs)
        for r in roots:
            r["path"] = (workspace / r["rel"]).resolve()
        return roots
    roots = []
    for repo, rel, character, skin in DEFAULT_ROOTS:
        path = (workspace / repo / rel).resolve()
        roots.append({
            "repo": repo, "rel": rel, "character": character, "skin": skin,
            "path": path,
        })
    return roots


def derive_skin(root, file_rel: str, repo: str):
    configured = root.get("skin", "auto")
    if configured and configured != "auto":
        return configured
    parts = Path(file_rel).parts
    for i, part in enumerate(parts):
        if part.lower() == "skins" and i + 1 < len(parts):
            return parts[i + 1]
    if repo == "YukiMod":
        return "yuki"
    if repo == "cznlib":
        return "shared"
    return "default"


def iter_root_files(root):
    """Yield (absolute_path, relative_posix_path) inside one configured root."""
    base = Path(root["path"])
    if not base.exists():
        return
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = sorted(d for d in dirnames if d.lower() not in EXCLUDED_DIRS)
        for name in sorted(filenames):
            full = Path(dirpath) / name
            rel = full.relative_to(base).as_posix()
            yield full, rel


def res_path_for(root, file_rel: str):
    rel = root["rel"].replace("\\", "/").strip("/")
    if rel:
        return f"res://{rel}/{file_rel}"
    return f"res://{file_rel}"


def sha256_file(path: Path):
    h = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def image_dimensions(path: Path):
    """Best-effort PNG/WebP dimensions from headers, without decoding pixels."""
    try:
        with path.open("rb") as handle:
            head = handle.read(64)
    except OSError:
        return None
    if head[:8] == b"\x89PNG\r\n\x1a\n" and len(head) >= 24:
        width, height = struct.unpack(">II", head[16:24])
        return width, height
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP" and len(head) >= 30:
        fourcc = head[12:16]
        if fourcc == b"VP8X":
            width = 1 + int.from_bytes(head[24:27], "little")
            height = 1 + int.from_bytes(head[27:30], "little")
            return width, height
        if fourcc == b"VP8 " and len(head) >= 30:
            width = struct.unpack("<H", head[26:28])[0] & 0x3FFF
            height = struct.unpack("<H", head[28:30])[0] & 0x3FFF
            return width, height
        if fourcc == b"VP8L" and len(head) >= 25:
            bits = int.from_bytes(head[21:25], "little")
            width = (bits & 0x3FFF) + 1
            height = ((bits >> 14) & 0x3FFF) + 1
            return width, height
    return None


def parse_pck(path: Path):
    """Parse Godot 4 PCK directory (v2/v3); returns path->size and raw names."""
    data = Path(path).read_bytes()
    if len(data) < 112 or data[:4] != b"GDPC":
        raise ValueError(f"Not a Godot 4 PCK: {path}")
    pack_version = struct.unpack_from("<I", data, 4)[0]
    flags = struct.unpack_from("<I", data, 20)[0]
    file_base = struct.unpack_from("<Q", data, 24)[0]
    if pack_version >= 3:
        dir_offset = struct.unpack_from("<Q", data, 32)[0]
    else:
        dir_offset = file_base
    if dir_offset <= 0 or dir_offset >= len(data):
        raise ValueError(f"Invalid PCK directory offset {dir_offset}: {path}")
    off = dir_offset
    count = struct.unpack_from("<I", data, off)[0]
    off += 4
    entries = {}
    for _ in range(count):
        name_len = struct.unpack_from("<I", data, off)[0]
        off += 4
        raw_name = data[off:off + name_len]
        off += name_len
        name = raw_name.split(b"\x00", 1)[0].decode("utf-8", "replace").replace("\\", "/")
        file_offset, size = struct.unpack_from("<QQ", data, off)
        off += 16
        off += 16  # md5
        entry_flags = struct.unpack_from("<I", data, off)[0]
        off += 4
        if name:
            entries[name] = {
                "size": size, "offset": file_offset, "flags": entry_flags,
                "pack_version": pack_version, "pack_flags": flags,
            }
    return {"path": str(path), "bytes": len(data), "entries": entries,
            "pack_version": pack_version, "pack_flags": flags}


def package_has_path(pck_entries, res_path: str):
    rel = res_path[len("res://"):] if res_path.startswith("res://") else res_path
    if rel in pck_entries:
        return True
    return (rel + ".import") in pck_entries or (rel + ".remap") in pck_entries


def scan_assets(roots, packages):
    groups = defaultdict(lambda: {
        "count": 0, "source_bytes": 0, "largest": None, "largest_bytes": 0,
        "largest_files": [], "texture_estimate_bytes": 0, "dimension_unknown": 0,
    })
    files = []
    failures = []
    size_buckets = defaultdict(list)
    ext_counts = Counter()

    for root in roots:
        base = Path(root["path"])
        if not base.exists():
            failures.append({"stage": "scan", "root": root["rel"], "error": "root_missing"})
            continue
        for full, rel in iter_root_files(root):
            suffix = full.suffix.lower()
            kind = TYPE_BY_EXT.get(suffix)
            if kind is None:
                continue
            try:
                size = full.stat().st_size
            except OSError as exc:
                failures.append({"stage": "scan", "path": str(full), "error": type(exc).__name__})
                continue
            skin = derive_skin(root, rel, root["repo"])
            res_path = res_path_for(root, rel)
            record = {
                "repo": root["repo"], "character": root["character"], "skin": skin,
                "type": kind, "ext": suffix, "bytes": size, "res_path": res_path,
                "path": rel,
            }
            if kind == "image":
                dims = image_dimensions(full)
                if dims:
                    est = dims[0] * dims[1] * 4
                    record["width"], record["height"] = dims
                    record["decoded_rgba_estimate_bytes"] = est
                else:
                    record["decoded_rgba_estimate_bytes"] = None
                    record["dimension_unknown"] = True
            files.append(record)
            ext_counts[suffix] += 1
            key = (root["repo"], root["character"], skin, kind)
            g = groups[key]
            g["count"] += 1
            g["source_bytes"] += size
            g["largest_files"].append({"res_path": res_path, "bytes": size})
            g["largest_files"].sort(key=lambda item: (-item["bytes"], item["res_path"]))
            del g["largest_files"][5:]
            if size > g["largest_bytes"]:
                g["largest_bytes"] = size
                g["largest"] = {"res_path": res_path, "bytes": size}
            if kind == "image":
                est = record.get("decoded_rgba_estimate_bytes")
                if est is None:
                    g["dimension_unknown"] += 1
                else:
                    g["texture_estimate_bytes"] += est
            size_buckets[size].append(record)

    # Size first, then hash only same-size candidate groups.
    hash_candidates = 0
    hashed_bytes = 0
    duplicate_groups = []
    for size, bucket in size_buckets.items():
        if len(bucket) < 2:
            continue
        by_hash = defaultdict(list)
        for rec in bucket:
            full = None
            for root in roots:
                if root["repo"] == rec["repo"] and rec["res_path"].startswith(
                        "res://" + root["rel"].replace("\\", "/").strip("/") + "/"):
                    candidate = Path(root["path"]) / rec["path"]
                    if candidate.is_file():
                        full = candidate
                        break
            if full is None:
                continue
            try:
                digest = sha256_file(full)
            except OSError as exc:
                failures.append({"stage": "hash", "res_path": rec["res_path"],
                                 "error": type(exc).__name__})
                continue
            hash_candidates += 1
            hashed_bytes += size
            by_hash[digest].append(rec)
        for digest, items in by_hash.items():
            if len(items) < 2:
                continue
            duplicate_groups.append({
                "sha256": digest, "bytes_each": size, "count": len(items),
                "wasted_bytes": size * (len(items) - 1),
                "files": sorted(
                    ({"repo": r["repo"], "character": r["character"], "skin": r["skin"],
                      "type": r["type"], "res_path": r["res_path"]} for r in items),
                    key=lambda r: r["res_path"]),
            })
    duplicate_groups.sort(key=lambda g: (-g["wasted_bytes"], -g["bytes_each"], g["sha256"]))

    group_rows = []
    for key in sorted(groups):
        g = dict(groups[key])
        repo, character, skin, kind = key
        group_rows.append({
            "repo": repo, "character": character, "skin": skin, "type": kind,
            **g,
        })

    package_rows = []
    for repo, pck in sorted(packages.items()):
        if not pck:
            package_rows.append({"repo": repo, "path": None, "exists": False})
            continue
        try:
            parsed = parse_pck(pck)
            package_rows.append({
                "repo": repo, "path": str(pck), "exists": True,
                "bytes": parsed["bytes"], "entry_count": len(parsed["entries"]),
                "pack_version": parsed["pack_version"], "pack_flags": parsed["pack_flags"],
                "entry_bytes": sum(e["size"] for e in parsed["entries"].values()),
            })
        except Exception as exc:
            failures.append({"stage": "pck", "repo": repo, "path": str(pck),
                             "error": f"{type(exc).__name__}: {exc}"})
            package_rows.append({"repo": repo, "path": str(pck), "exists": True,
                                 "error": type(exc).__name__})

    source_total = sum(f["bytes"] for f in files)
    texture_estimate_total = sum(
        f.get("decoded_rgba_estimate_bytes") or 0 for f in files if f["type"] == "image")
    summary = {
        "file_count": len(files),
        "source_bytes_total": source_total,
        "ext_counts": dict(sorted(ext_counts.items())),
        "type_counts": dict(sorted(Counter(f["type"] for f in files).items())),
        "hash_candidate_files": hash_candidates,
        "hash_candidate_bytes": hashed_bytes,
        "duplicate_group_count": len(duplicate_groups),
        "duplicate_file_count": sum(g["count"] for g in duplicate_groups),
        "duplicate_wasted_bytes": sum(g["wasted_bytes"] for g in duplicate_groups),
        "texture_decoded_rgba_estimate_bytes": texture_estimate_total,
        "texture_estimate_dimension_unknown": sum(
            1 for f in files if f.get("dimension_unknown")),
        "note": (
            "source_bytes_total is uncompressed source size; PCK bytes are exported "
            "pack size; decoded_rgba_estimate_bytes is width*height*4 from PNG/WebP "
            "headers and is NOT measured runtime VRAM (import compression/format may differ)."
        ),
    }
    return {
        "roots": [{"repo": r["repo"], "rel": r["rel"], "character": r["character"],
                   "skin": r["skin"], "path": str(r["path"])} for r in roots],
        "excluded_dirs": sorted(EXCLUDED_DIRS),
        "extensions": TYPE_BY_EXT,
        "summary": summary,
        "groups": group_rows,
        "duplicates": duplicate_groups,
        "packages": package_rows,
        "failures": failures,
    }


def render_scan_markdown(report):
    lines = ["# Asset scan", "",
             f"- files: {report['summary']['file_count']}",
             f"- source bytes: {report['summary']['source_bytes_total']}",
             f"- duplicate groups: {report['summary']['duplicate_group_count']} "
             f"(files {report['summary']['duplicate_file_count']}, "
             f"wasted {report['summary']['duplicate_wasted_bytes']} bytes)",
             f"- estimated decoded RGBA texture bytes: "
             f"{report['summary']['texture_decoded_rgba_estimate_bytes']} "
             f"(dimension unknown: {report['summary']['texture_estimate_dimension_unknown']})",
             "", "## Exported packages", "",
             "| repo | pck bytes | entries | entry bytes | path |",
             "|---|---:|---:|---:|---|"]
    for p in report["packages"]:
        if p.get("exists") and "bytes" in p:
            lines.append(f"| {p['repo']} | {p['bytes']} | {p['entry_count']} | "
                         f"{p['entry_bytes']} | {p['path']} |")
        else:
            lines.append(f"| {p['repo']} | n/a | n/a | n/a | {p.get('path') or 'missing'} |")
    lines += ["", "## Groups by repo / character / skin / type", "",
              "| repo | character | skin | type | count | source bytes | "
              "largest file | estimated decoded texture bytes |",
              "|---|---|---|---|---:|---:|---|---:|"]
    for g in report["groups"]:
        largest = g["largest"]
        largest_text = f"{largest['res_path']} ({largest['bytes']})" if largest else "-"
        lines.append(
            f"| {g['repo']} | {g['character']} | {g['skin']} | {g['type']} | "
            f"{g['count']} | {g['source_bytes']} | {largest_text} | "
            f"{g['texture_estimate_bytes'] or '-'} |")
    lines += ["", "## Identical content groups (size grouped, then SHA-256)", "",
              "| sha256 | bytes each | count | wasted bytes | files |",
              "|---|---:|---:|---:|---|"]
    for d in report["duplicates"]:
        files = "<br>".join(f"{f['res_path']}" for f in d["files"])
        lines.append(f"| `{d['sha256'][:16]}…` | {d['bytes_each']} | {d['count']} | "
                     f"{d['wasted_bytes']} | {files} |")
    if not report["duplicates"]:
        lines.append("| - | - | - | - | no duplicate content groups |")
    lines += ["", "## Failures", ""]
    if report["failures"]:
        for f in report["failures"]:
            lines.append(f"- `{f}`")
    else:
        lines.append("- none")
    lines.append("")
    lines.append("Note: " + report["summary"]["note"])
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Reference auditor
# ---------------------------------------------------------------------------

TEXT_REF_EXTS = {".tscn", ".scn", ".tres", ".res", ".gd", ".gdshader", ".shader", ".json", ".cfg"}
RES_LITERAL_RE = re.compile(r"res://[A-Za-z0-9_./%+@!,;=~\-]+")
UID_LITERAL_RE = re.compile(r"uid://[A-Za-z0-9_]+")
CS_STRING_RE = re.compile(r'(?P<interp>\$?)"(?P<body>(?:\\.|[^"\\])*)"')
CS_SYMBOL_RE = re.compile(
    r"(?:public|private|internal|protected|static|readonly|const|\s)*"
    r"\bstring\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*([^;]+);")
CS_CLASS_RE = re.compile(r"\b(?:class|struct|record)\s+([A-Za-z_][A-Za-z0-9_]*)")


def normalize_res(path_text: str):
    path_text = path_text.strip()
    path_text = path_text.rstrip(".,;)]}\"'")
    path_text = path_text.replace("\\", "/")
    if path_text.startswith("res://"):
        return "res://" + path_text[len("res://"):].lstrip("/")
    return path_text


def unescape_cs(text: str):
    return (text.replace("\\n", "\n").replace("\\t", "\t")
            .replace("\\r", "\r").replace('\\"', '"').replace("\\\\", "\\"))


class SymbolResolver:
    """Lightweight C# constant resolver for string field/const initializers."""

    def __init__(self):
        self.records = []

    def add_file(self, repo, path, text):
        ns_match = re.search(r"\bnamespace\s+([A-Za-z0-9_.]+)\s*[;{]", text)
        namespace = ns_match.group(1) if ns_match else ""
        class_positions = [(m.start(), m.group(1)) for m in CS_CLASS_RE.finditer(text)]
        for match in CS_SYMBOL_RE.finditer(text):
            name, expr = match.group(1), match.group(2).strip()
            class_name = ""
            for pos, cname in class_positions:
                if pos <= match.start():
                    class_name = cname
                else:
                    break
            self.records.append({
                "repo": repo, "file": path, "name": name, "expr": expr,
                "namespace": namespace, "class": class_name, "line": text.count("\n", 0, match.start()) + 1,
            })

    def resolve_symbol(self, name, current_namespace, current_class, depth=0):
        if depth > 8:
            return None
        name = name.strip()
        if not name:
            return None
        parts = name.split(".")
        sym = parts[-1]
        owner = parts[-2] if len(parts) >= 2 else None
        candidates = []
        for rec in self.records:
            if rec["name"] != sym:
                continue
            if owner and rec["class"] and rec["class"] != owner:
                continue
            # Prefer enclosing namespace prefix (lin.Characters sees lin.Entry).
            ns = rec["namespace"]
            ns_match = (not ns) or current_namespace == ns or current_namespace.startswith(ns + ".")
            same_class = current_class and rec["class"] == current_class
            candidates.append((0 if same_class else 1 if ns_match else 2, rec))
        if not candidates:
            return None
        candidates.sort(key=lambda item: item[0])
        best_rank = candidates[0][0]
        best = [rec for rank, rec in candidates if rank == best_rank]
        if len(best) > 1:
            uniq = {rec["expr"] for rec in best}
            if len(uniq) != 1:
                return None
        rec = best[0]
        return self.resolve_expr(rec["expr"], rec["namespace"], rec["class"], depth + 1)

    def resolve_expr(self, expr, namespace="", class_name="", depth=0):
        if depth > 8:
            return None
        expr = expr.strip()
        if expr.startswith("$"):
            body = expr[2:-1] if expr.startswith('$"') and expr.endswith('"') else None
            if body is None:
                return None
            value, dynamic, _, _ = resolve_interpolated(body, self, namespace, class_name, depth + 1)
            return None if dynamic else value
        if expr.startswith('"') and expr.endswith('"') and len(expr) >= 2:
            # Only accept simple literal (no trailing operators).
            body = expr[1:-1]
            if '"' in body.replace('\\"', ""):
                return None
            return unescape_cs(body)
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.]*", expr):
            return self.resolve_symbol(expr, namespace, class_name, depth + 1)
        parts = split_concat(expr)
        if parts is not None and len(parts) > 1:
            resolved = []
            for part in parts:
                if part.startswith('"') and part.endswith('"'):
                    resolved.append(unescape_cs(part[1:-1]))
                else:
                    val = self.resolve_expr(part, namespace, class_name, depth + 1)
                    if val is None:
                        return None
                    resolved.append(val)
            return "".join(resolved)
        return None


def split_concat(expr):
    """Split a simple a + b expression at top-level '+' characters."""
    parts = []
    current = []
    quote = False
    escape = False
    depth = 0
    for ch in expr:
        if escape:
            current.append(ch)
            escape = False
            continue
        if ch == "\\" and quote:
            current.append(ch)
            escape = True
            continue
        if ch == '"':
            quote = not quote
            current.append(ch)
            continue
        if not quote and ch in "([{":
            depth += 1
        elif not quote and ch in ")]}":
            depth -= 1
        if not quote and depth == 0 and ch == "+":
            part = "".join(current).strip()
            if not part:
                return None
            parts.append(part)
            current = []
            continue
        current.append(ch)
    if quote or depth != 0:
        return None
    last = "".join(current).strip()
    if last:
        parts.append(last)
    return parts


def iter_cs_files(root):
    base = Path(root["path"])
    if not base.exists():
        return
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = sorted(d for d in dirnames if d.lower() not in EXCLUDED_DIRS)
        for name in sorted(filenames):
            if name.endswith(".cs"):
                full = Path(dirpath) / name
                yield full, full.relative_to(base).as_posix()


def resolve_interpolated(text, resolver, namespace, class_name, depth=0):
    """Resolve a C# interpolated body.

    Returns (value_or_None, dynamic, unresolved, resolved_prefix). The prefix
    keeps all literal and resolvable segments before the first unresolved one,
    which lets a runtime-concatenated res:// prefix be recorded without guessing
    the dynamic tail.
    """
    unresolved = []
    parts = []
    prefix_parts = []
    dynamic = False
    pos = 0
    for match in re.finditer(r"\{([^{}]+)\}", text):
        literal = text[pos:match.start()]
        parts.append(literal)
        if not dynamic:
            prefix_parts.append(literal)
        token = match.group(1).strip()
        val = resolver.resolve_symbol(token, namespace, class_name, depth + 1) if token else None
        if val is None:
            dynamic = True
            unresolved.append(token or match.group(0))
            parts.append("{" + token + "}")
        else:
            parts.append(val)
            if not dynamic:
                prefix_parts.append(val)
        pos = match.end()
    tail = text[pos:]
    parts.append(tail)
    if not dynamic:
        prefix_parts.append(tail)
    value = "".join(parts)
    prefix = "".join(prefix_parts)
    if dynamic:
        return None, True, unresolved, prefix
    return value, False, unresolved, prefix


def extract_cs_refs(root, text, resolver):
    namespace_match = re.search(r"\bnamespace\s+([A-Za-z0-9_.]+)\s*[;{]", text)
    namespace = namespace_match.group(1) if namespace_match else ""
    class_positions = [(m.start(), m.group(1)) for m in CS_CLASS_RE.finditer(text)]
    refs = []
    for match in CS_STRING_RE.finditer(text):
        interp = bool(match.group("interp"))
        raw_body = match.group("body")
        line = text.count("\n", 0, match.start()) + 1
        class_name = ""
        for pos, cname in class_positions:
            if pos <= match.start():
                class_name = cname
            else:
                break
        if interp:
            value, dynamic, unresolved, prefix_value = resolve_interpolated(
                raw_body, resolver, namespace, class_name)
            if dynamic:
                if prefix_value and prefix_value.startswith("res://"):
                    refs.append({
                        "raw": match.group(0), "res": None, "kind": "dynamic_runtime_concat",
                        "prefix": normalize_res(prefix_value),
                        "dynamic_parts": unresolved, "line": line,
                    })
                continue
            if not value or not value.startswith("res://"):
                continue
            refs.append({"raw": match.group(0), "res": normalize_res(value),
                         "kind": "deterministic", "line": line})
        else:
            value = unescape_cs(raw_body)
            if value.startswith("res://"):
                refs.append({"raw": match.group(0), "res": normalize_res(value),
                             "kind": "deterministic", "line": line})
    # Simple binary concatenation: Symbol + "literal" or "literal" + Symbol.
    for match in re.finditer(r'([A-Za-z_][A-Za-z0-9_.]*)\s*\+\s*"([^"]*)"', text):
        base = resolver.resolve_symbol(match.group(1), namespace, class_name)
        if base and base.startswith("res://"):
            refs.append({
                "raw": match.group(0), "res": normalize_res(base + unescape_cs(match.group(2))),
                "kind": "deterministic", "line": text.count("\n", 0, match.start()) + 1})
    for match in re.finditer(r'"([^"]*)"\s*\+\s*([A-Za-z_][A-Za-z0-9_.]*)', text):
        base = resolver.resolve_symbol(match.group(2), namespace, class_name)
        combined = unescape_cs(match.group(1)) + base if base else ""
        if combined.startswith("res://"):
            refs.append({
                "raw": match.group(0), "res": normalize_res(combined),
                "kind": "deterministic", "line": text.count("\n", 0, match.start()) + 1})
    return refs


def parse_import_file(text):
    info = {}
    for key in ("importer", "type", "uid", "path", "source_file"):
        m = re.search(rf'^{key}\s*=\s*"([^"]*)"', text, re.M)
        if m:
            info[key] = m.group(1)
    m = re.search(r'dest_files\s*=\s*\[([^\]]*)\]', text)
    if m:
        info["dest_files"] = re.findall(r'"([^"]*)"', m.group(1))
    return info


def collect_refs(roots, packages, workspace):
    source_index = {}       # res_path -> repo (source files)
    case_index = defaultdict(set)
    uid_map = defaultdict(list)  # uid -> res paths (source/import)
    pck_entries_by_repo = {}
    pck_case_index = defaultdict(set)
    refs = []
    sidecars = {"import_files": 0, "import_issues": [], "remap_entries": [],
                "uid_files": 0, "uid_duplicates": []}
    warmup_manifests = []
    failures = []

    for repo, pck in packages.items():
        if pck:
            try:
                parsed = parse_pck(pck)
                pck_entries_by_repo[repo] = parsed["entries"]
                for name in parsed["entries"]:
                    pck_case_index[name.lower()].add(name)
                    if name.endswith(".remap"):
                        sidecars["remap_entries"].append({"repo": repo, "path": name,
                                                          "bytes": parsed["entries"][name]["size"]})
            except Exception as exc:
                failures.append({"stage": "pck", "repo": repo, "path": str(pck),
                                 "error": f"{type(exc).__name__}: {exc}"})

    # Source index across all roots plus repo-root files (C#/GDScript scripts
    # live outside the resource namespace roots but are still res:// targets).
    for root in roots:
        base = Path(root["path"])
        if not base.exists():
            continue
        for full, rel in iter_root_files(root):
            res = res_path_for(root, rel)
            source_index[res] = root["repo"]
            case_index[res.lower()].add(res)
    for repo in sorted({r["repo"] for r in roots}):
        repo_dir = workspace / repo
        if not repo_dir.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(repo_dir):
            dirnames[:] = sorted(d for d in dirnames if d.lower() not in EXCLUDED_DIRS)
            for name in sorted(filenames):
                full = Path(dirpath) / name
                rel = full.relative_to(repo_dir).as_posix()
                res = "res://" + rel
                if res not in source_index:
                    source_index[res] = repo
                    case_index[res.lower()].add(res)

    # UID map from .uid files.
    for root in roots:
        base = Path(root["path"])
        if not base.exists():
            continue
        for full, rel in iter_root_files(root):
            if full.name.endswith(".uid"):
                try:
                    uid = full.read_text(encoding="utf-8-sig").strip()
                except OSError:
                    continue
                if not uid.startswith("uid://"):
                    continue
                target_rel = rel[:-len(".uid")]
                target = res_path_for(root, target_rel)
                sidecars["uid_files"] += 1
                uid_map[uid].append(target)

    def add_ref(repo, file_rel, ref):
        rec = {"repo": repo, "file": file_rel, **ref}
        refs.append(rec)

    for root in roots:
        base = Path(root["path"])
        if not base.exists():
            continue
        for full, rel in iter_root_files(root):
            suffix = full.suffix.lower()
            res = res_path_for(root, rel)
            try:
                if suffix in TEXT_REF_EXTS or suffix in {".atlas", ".import"}:
                    if full.stat().st_size <= 8 * 1024 * 1024:
                        text = full.read_text(encoding="utf-8-sig", errors="replace")
                    else:
                        text = None
                else:
                    text = None
            except OSError as exc:
                failures.append({"stage": "read", "path": str(full), "error": type(exc).__name__})
                continue
            if suffix == ".atlas" and text is not None:
                atlas_dir = res.rsplit("/", 1)[0]
                for line in text.splitlines():
                    stripped = line.strip()
                    if stripped.lower().endswith((".png", ".webp", ".jpg", ".jpeg")):
                        target = normalize_res(f"{atlas_dir}/{stripped}")
                        add_ref(root["repo"], rel, {"res": target, "kind": "atlas_page",
                                                     "line": text.count("\n", 0, text.find(line)) + 1,
                                                     "raw": stripped})
                    elif stripped and not stripped.startswith(("size:", "format:", "filter:", "repeat:")):
                        # Region names are normal; stop after first page is not required.
                        continue
                continue
            if suffix == ".import":
                sidecars["import_files"] += 1
                info = parse_import_file(text or "")
                target = info.get("source_file")
                if info.get("uid"):
                    uid = info["uid"]
                    # .import uid maps to the resource path without .import suffix.
                    owner_res = res[:-len(".import")]
                    uid_map[uid].append(owner_res)
                if target:
                    add_ref(root["repo"], rel, {
                        "res": normalize_res(target), "kind": "import_source",
                        "line": 1, "raw": target})
                else:
                    sidecars["import_issues"].append({"repo": root["repo"], "file": rel,
                                                      "issue": "missing_source_file"})
                if info.get("dest_files"):
                    for dest in info["dest_files"]:
                        # Export-only internal path; record its presence in PCK as evidence.
                        if dest.startswith("res://.godot/"):
                            continue
                continue
            if text is None:
                continue
            if suffix in {".tscn", ".scn", ".tres", ".res", ".gd", ".gdshader", ".shader", ".cfg"}:
                for m in RES_LITERAL_RE.finditer(text):
                    add_ref(root["repo"], rel, {
                        "res": normalize_res(m.group(0)), "kind": "text_literal",
                        "line": text.count("\n", 0, m.start()) + 1, "raw": m.group(0)})
                for m in UID_LITERAL_RE.finditer(text):
                    add_ref(root["repo"], rel, {
                        "uid": m.group(0), "kind": "uid_literal",
                        "line": text.count("\n", 0, m.start()) + 1, "raw": m.group(0)})
            if suffix == ".json":
                # Warmup manifests and other JSON configs may hold res:// literals.
                for m in RES_LITERAL_RE.finditer(text):
                    add_ref(root["repo"], rel, {
                        "res": normalize_res(m.group(0)), "kind": "json_literal",
                        "line": text.count("\n", 0, m.start()) + 1, "raw": m.group(0)})
                if "warmup" in full.name.lower() or '"assets"' in text[:2000]:
                    try:
                        data = json.loads(text)
                    except json.JSONDecodeError:
                        data = None
                    assets = data.get("assets") if isinstance(data, dict) else None
                    if isinstance(assets, list):
                        warmup_manifests.append({
                            "repo": root["repo"], "file": rel, "asset_count": len(assets),
                            "schema": data.get("schema"), "mod_id": data.get("modId"),
                            "asset_paths": [
                                {"id": a.get("id"), "path": a.get("path"),
                                 "kind": a.get("kind"), "stage": a.get("stage"),
                                 "feature": a.get("feature")}
                                for a in assets if isinstance(a, dict)],
                        })
                        for a in assets:
                            if isinstance(a, dict) and isinstance(a.get("path"), str):
                                add_ref(root["repo"], rel, {
                                    "res": normalize_res(a["path"]), "kind": "warmup_manifest",
                                    "line": None, "raw": a.get("id") or a["path"],
                                    "stage": a.get("stage"), "feature": a.get("feature")})
                continue
            if suffix == ".cs":
                continue

    # C# scan separately so symbol resolver sees all files first.
    resolver = SymbolResolver()
    cs_files = []
    for root in roots:
        for full, rel in iter_cs_files(root):
            try:
                text = full.read_text(encoding="utf-8-sig", errors="replace")
            except OSError as exc:
                failures.append({"stage": "read", "path": str(full), "error": type(exc).__name__})
                continue
            cs_files.append((root, full, rel, text))
            resolver.add_file(root["repo"], f"{root['repo']}/{rel}", text)
    for root, full, rel, text in cs_files:
        for ref in extract_cs_refs(root, text, resolver):
            add_ref(root["repo"], rel, {**ref, "kind": "csharp_" + ref["kind"]})

    # Also scan .cs outside resource roots (code dirs), because C# references live there.
    for repo in ["MeiLinMod-sts2", "YukiMod", "cznlib"]:
        repo_dir = workspace / repo
        if not repo_dir.is_dir():
            continue
        code_dirs = {
            "MeiLinMod-sts2": ["MeiLinModCode", "GodotScripts"],
            "YukiMod": ["YukiModCode"],
            "cznlib": ["cznlibCode"],
        }[repo]
        for code_dir in code_dirs:
            base = repo_dir / code_dir
            if not base.is_dir():
                continue
            for dirpath, dirnames, filenames in os.walk(base):
                dirnames[:] = sorted(d for d in dirnames if d.lower() not in EXCLUDED_DIRS)
                for name in sorted(filenames):
                    if not name.endswith(".cs"):
                        continue
                    full = Path(dirpath) / name
                    rel = full.relative_to(repo_dir).as_posix()
                    try:
                        text = full.read_text(encoding="utf-8-sig", errors="replace")
                    except OSError as exc:
                        failures.append({"stage": "read", "path": str(full),
                                         "error": type(exc).__name__})
                        continue
                    resolver.add_file(repo, f"{repo}/{rel}", text)
                    cs_files.append(({"repo": repo}, full, rel, text))
    # Re-run C# refs now that all symbols are loaded (first pass results are
    # replaced to avoid duplicate resolver-phase misses).
    refs = [r for r in refs if not r["kind"].startswith("csharp_")]
    for root, full, rel, text in cs_files:
        for ref in extract_cs_refs(root, text, resolver):
            add_ref(root["repo"], rel, {**ref, "kind": "csharp_" + ref["kind"]})

    # Analyze deterministic references.
    referenced_source_paths = set()
    classified = []
    for ref in refs:
        if ref["kind"].startswith("csharp_dynamic"):
            classified.append({**ref, "classification": "runtime_concat_candidate"})
            continue
        if "uid" in ref and "res" not in ref:
            uid = ref["uid"]
            targets = sorted(set(uid_map.get(uid, [])))
            if targets:
                for t in targets:
                    referenced_source_paths.add(t)
                classified.append({**ref, "classification": "uid_resolved",
                                   "resolved_paths": targets})
            else:
                pck_hits = []
                for repo_name, entries in pck_entries_by_repo.items():
                    for name in entries:
                        if name.endswith(".import") and uid in (""):
                            break
                classification = "unknown_uid_candidate"
                classified.append({**ref, "classification": classification})
            continue
        res = ref.get("res")
        if not res:
            continue
        ref_kind = ref["kind"]
        if ref_kind == "import_source":
            # An import sidecar's source_file describes its own resource.
            referenced_source_paths.add(res)
            cls = "found_source" if res in source_index else "missing_import_source"
            if cls == "missing_import_source" and res.lower() in case_index:
                cls = "case_ambiguity"
            classified.append({**ref, "classification": cls,
                               "case_candidates": sorted(case_index.get(res.lower(), [])) if cls == "case_ambiguity" else []})
            continue
        # Implicit sources: resource branches mark referenced source resources.
        if res.startswith("res://.godot/"):
            classified.append({**ref, "classification": "export_internal_build_artifact"})
            continue
        owner_mod = res[len("res://"):].split("/", 1)[0] if res.startswith("res://") else ""
        owner_repo = MOD_PREFIX_OWNER.get(owner_mod)
        found_in_source = res in source_index
        found_repos = []
        if found_in_source:
            found_repos.append(source_index[res])
        if not found_in_source:
            for repo_name, entries in pck_entries_by_repo.items():
                if package_has_path(entries, res):
                    found_repos.append(repo_name)
        case_candidates = sorted(
            set(case_index.get(res.lower(), set())) |
            {f"res://{name}" for name in pck_case_index.get(res.lower().removeprefix("res://"), set())}
        ) if res.lower() in case_index or res.lower().removeprefix("res://") in pck_case_index else []
        exported = None
        own_entries = pck_entries_by_repo.get(ref["repo"])
        if own_entries is not None and found_in_source and source_index.get(res) == ref["repo"]:
            exported = package_has_path(own_entries, res)
        if found_in_source or found_repos:
            if owner_repo and owner_repo != ref["repo"] and owner_repo in found_repos:
                cls = "cross_pack_dependency"
            elif found_in_source:
                cls = "found_source"
            else:
                cls = "found_pck_only"
            referenced_source_paths.add(res)
            classified.append({
                **ref, "classification": cls, "owner_repo": owner_repo,
                "found_repos": sorted(set(found_repos)), "exported_in_own_pck": exported,
                "export_filter_candidate": exported is False,
            })
        elif case_candidates:
            classified.append({**ref, "classification": "case_ambiguity",
                               "case_candidates": case_candidates})
        elif res.endswith("/") or any(p.startswith(res + "/") for p in source_index) or any(
                name.startswith(res[len("res://"):] + "/")
                for entries in pck_entries_by_repo.values() for name in entries):
            classified.append({**ref, "classification": "directory_prefix",
                               "owner_repo": owner_repo})
        elif ref_kind.startswith("csharp_") and any(p.startswith(res) for p in source_index):
            classified.append({**ref, "classification": "runtime_prefix_candidate",
                               "owner_repo": owner_repo})
        elif ref_kind == "import_source":
            classified.append({**ref, "classification": "missing_import_source",
                               "owner_repo": owner_repo})
        elif owner_repo:
            classified.append({**ref, "classification": "missing", "owner_repo": owner_repo})
        else:
            classified.append({**ref, "classification": "external_dependency"})

    # Warmup manifests asset existence check.
    for manifest in warmup_manifests:
        for asset in manifest["asset_paths"]:
            p = asset["path"]
            if isinstance(p, str):
                owner_mod = p[len("res://"):].split("/", 1)[0] if p.startswith("res://") else ""
                owner_repo = MOD_PREFIX_OWNER.get(owner_mod)
                exists = p in source_index or any(
                    package_has_path(e, p) for e in pck_entries_by_repo.values())
                asset["exists"] = exists
                asset["owner_repo"] = owner_repo
                if not exists:
                    fixture = {"stage": "warmup_manifest", "manifest": manifest["file"],
                               "asset": p}
                    failures.append(fixture)

    # Suspected unreferenced source resources (scanned asset types only).
    unreferenced = []
    for res, repo in sorted(source_index.items()):
        suffix = Path(res).suffix.lower()
        if suffix not in TYPE_BY_EXT:
            continue
        if res in referenced_source_paths:
            continue
        unreferenced.append({"res_path": res, "repo": repo, "type": TYPE_BY_EXT[suffix]})

    # Export candidates: source resources missing from their own PCK.
    not_in_pck = []
    for res, repo in sorted(source_index.items()):
        suffix = Path(res).suffix.lower()
        if suffix not in TYPE_BY_EXT:
            continue
        entries = pck_entries_by_repo.get(repo)
        if entries is None:
            continue
        if not package_has_path(entries, res):
            not_in_pck.append({"res_path": res, "repo": repo, "type": TYPE_BY_EXT[suffix]})

    classification_counts = Counter(r["classification"] for r in classified)
    missing = [r for r in classified
               if r["classification"] in ("missing", "missing_import_source")]
    case_ambiguity = [r for r in classified if r["classification"] == "case_ambiguity"]
    dynamic = [r for r in classified if r["classification"] == "runtime_concat_candidate"]
    external = [r for r in classified if r["classification"] == "external_dependency"]
    cross_pack = [r for r in classified if r["classification"] == "cross_pack_dependency"]
    export_filter = [r for r in classified if r.get("export_filter_candidate")]

    # Import source existence summary.
    for issue in sidecars["import_issues"]:
        pass

    return {
        "summary": {
            "reference_count": len(classified),
            "classification_counts": dict(sorted(classification_counts.items())),
            "source_file_count": len(source_index),
            "missing_count": len(missing),
            "case_ambiguity_count": len(case_ambiguity),
            "runtime_concat_candidate_count": len(dynamic),
            "external_dependency_count": len(external),
            "cross_pack_dependency_count": len(cross_pack),
            "export_filter_candidate_count": len(export_filter),
            "suspected_unreferenced_count": len(unreferenced),
            "not_in_pck_count": len(not_in_pck),
            "import_file_count": sidecars["import_files"],
            "remap_entry_count": len(sidecars["remap_entries"]),
            "uid_file_count": sidecars["uid_files"],
            "warmup_manifest_count": len(warmup_manifests),
        },
        "sidecars": {
            "import_file_count": sidecars["import_files"],
            "import_issues": sidecars["import_issues"],
            "remap_entries": sidecars["remap_entries"],
            "uid_file_count": sidecars["uid_files"],
            "uid_duplicates": sidecars["uid_duplicates"],
        },
        "warmup_manifests": warmup_manifests,
        "missing": missing,
        "case_ambiguity": case_ambiguity,
        "runtime_concat": dynamic,
        "external_dependencies": external,
        "cross_pack_dependencies": cross_pack,
        "export_filter_candidates": export_filter,
        "suspected_unreferenced": unreferenced,
        "not_in_exported_pck": not_in_pck,
        "references": classified,
        "failures": failures,
    }


def render_refs_markdown(report):
    s = report["summary"]
    lines = ["# Reference audit", "",
             f"- references analyzed: {s['reference_count']}",
             f"- deterministic missing: {s['missing_count']}",
             f"- case ambiguity candidates: {s['case_ambiguity_count']}",
             f"- runtime concatenation candidates: {s['runtime_concat_candidate_count']}",
             f"- external dependency candidates: {s['external_dependency_count']}",
             f"- cross-pack dependencies: {s['cross_pack_dependency_count']}",
             f"- export-filter candidates: {s['export_filter_candidate_count']}",
             f"- suspected unreferenced source resources: {s['suspected_unreferenced_count']}",
             f"- source resources absent from own PCK: {s['not_in_pck_count']}",
             f"- .import files: {s['import_file_count']}; .remap entries: {s['remap_entry_count']}; "
             f".uid files: {s['uid_file_count']}; warmup manifests: {s['warmup_manifest_count']}",
             "", "## Classifications", ""]
    for k, v in sorted(s["classification_counts"].items()):
        lines.append(f"- {k}: {v}")
    lines += ["", "## Deterministic missing", "",
              "| repo | file:line | classification | reference | raw |", "|---|---|---|---|---|"]
    for r in report["missing"]:
        lines.append(f"| {r['repo']} | {r['file']}:{r.get('line')} | {r['classification']} | "
                     f"`{r['res']}` | `{r['raw']}` |")
    if not report["missing"]:
        lines.append("| - | - | none | - |")
    lines += ["", "## Case ambiguity candidates", "",
              "| repo | file:line | reference | candidates |", "|---|---|---|---|"]
    for r in report["case_ambiguity"]:
        lines.append(f"| {r['repo']} | {r['file']}:{r.get('line')} | `{r['res']}` | "
                     f"{', '.join(r.get('case_candidates', []))} |")
    if not report["case_ambiguity"]:
        lines.append("| - | - | none | - |")
    lines += ["", "## Runtime concatenation candidates", "",
              "| repo | file:line | prefix | unresolved | raw |", "|---|---|---|---|---|"]
    for r in report["runtime_concat"]:
        lines.append(f"| {r['repo']} | {r['file']}:{r.get('line')} | `{r.get('prefix')}` | "
                     f"{', '.join(r.get('dynamic_parts', []))} | `{r['raw']}` |")
    if not report["runtime_concat"]:
        lines.append("| - | - | - | - | none |")
    lines += ["", "## Cross-pack dependencies", "",
              "| from repo | file:line | path | owner |", "|---|---|---|---|"]
    for r in report["cross_pack_dependencies"]:
        lines.append(f"| {r['repo']} | {r['file']}:{r.get('line')} | `{r['res']}` | {r.get('owner_repo')} |")
    if not report["cross_pack_dependencies"]:
        lines.append("| - | - | none | - |")
    lines += ["", "## External dependency candidates (not in 3 repos/PCKs)", "",
              "| repo | file:line | path |", "|---|---|---|"]
    for r in report["external_dependencies"][:200]:
        lines.append(f"| {r['repo']} | {r['file']}:{r.get('line')} | `{r['res']}` |")
    if not report["external_dependencies"]:
        lines.append("| - | - | none |")
    lines += ["", "## Warmup manifests", ""]
    for m in report["warmup_manifests"]:
        missing_assets = [a for a in m["asset_paths"] if a.get("exists") is False]
        lines.append(f"- {m['repo']}/{m['file']}: {m['asset_count']} assets, "
                     f"schema={m.get('schema')}, mod_id={m.get('mod_id')}, "
                     f"missing={len(missing_assets)}")
    lines += ["", "## Suspected unreferenced source resources", "",
              "| repo | type | res:// path |", "|---|---|---|"]
    for r in report["suspected_unreferenced"][:200]:
        lines.append(f"| {r['repo']} | {r['type']} | `{r['res_path']}` |")
    if not report["suspected_unreferenced"]:
        lines.append("| - | - | none |")
    lines += ["", "## Source resources absent from own exported PCK", "",
              "| repo | type | res:// path |", "|---|---|---|"]
    for r in report["not_in_exported_pck"][:200]:
        lines.append(f"| {r['repo']} | {r['type']} | `{r['res_path']}` |")
    if not report["not_in_exported_pck"]:
        lines.append("| - | - | none |")
    lines += ["", "## Failures", ""]
    if report["failures"]:
        for f in report["failures"]:
            lines.append(f"- `{f}`")
    else:
        lines.append("- none")
    lines.append("")
    return "\n".join(lines) + "\n"


def resolve_packages(workspace: Path, specs):
    packages = {}
    if specs:
        for spec in specs:
            if "=" not in spec:
                raise ValueError(f"--package expects REPO=PATH: {spec}")
            repo, p = spec.split("=", 1)
            path = Path(p)
            if not path.is_absolute():
                path = workspace / path
            packages[repo] = path if path.is_file() else None
        return packages
    for repo in ["MeiLinMod-sts2", "YukiMod", "cznlib"]:
        packages[repo] = repo_default_package(workspace, repo)
    return packages


def write_outputs(report_scan, report_refs, out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    if report_scan is not None:
        (out_dir / "asset_scan.json").write_text(
            json.dumps(report_scan, ensure_ascii=False, indent=2), encoding="utf-8")
        (out_dir / "asset_scan.md").write_text(
            render_scan_markdown(report_scan), encoding="utf-8")
    if report_refs is not None:
        (out_dir / "asset_refs.json").write_text(
            json.dumps(report_refs, ensure_ascii=False, indent=2), encoding="utf-8")
        (out_dir / "asset_refs.md").write_text(
            render_refs_markdown(report_refs), encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["scan", "refs", "all"])
    parser.add_argument("--workspace", default=str(Path(__file__).resolve().parents[3]))
    parser.add_argument("--out", required=True)
    parser.add_argument("--root", action="append", default=None,
                        help="NAME=RELATIVE_PATH[:character[:skin]] (repeatable)")
    parser.add_argument("--package", action="append", default=None,
                        help="REPO=PATH to exported PCK (repeatable)")
    args = parser.parse_args(argv)

    workspace = Path(args.workspace).resolve()
    roots = build_roots(workspace, args.root)
    packages = resolve_packages(workspace, args.package)
    out_dir = Path(args.out)
    if not out_dir.is_absolute():
        out_dir = Path.cwd() / out_dir

    scan_report = None
    refs_report = None
    if args.command in ("scan", "all"):
        scan_report = scan_assets(roots, packages)
    if args.command in ("refs", "all"):
        refs_report = collect_refs(roots, packages, workspace)
    write_outputs(scan_report, refs_report, out_dir)

    if scan_report is not None:
        s = scan_report["summary"]
        print(f"scan: files={s['file_count']} bytes={s['source_bytes_total']} "
              f"duplicates={s['duplicate_group_count']} "
              f"failures={len(scan_report['failures'])} -> {out_dir}")
    if refs_report is not None:
        s = refs_report["summary"]
        print(f"refs: refs={s['reference_count']} missing={s['missing_count']} "
              f"case={s['case_ambiguity_count']} dynamic={s['runtime_concat_candidate_count']} "
              f"external={s['external_dependency_count']} cross_pack={s['cross_pack_dependency_count']} "
              f"unreferenced={s['suspected_unreferenced_count']} "
              f"not_in_pck={s['not_in_pck_count']} -> {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
