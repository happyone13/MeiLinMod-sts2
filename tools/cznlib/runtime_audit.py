"""Static, read-only audit for duplicated presentation code, hotspots and compat.

Produces two evidence sets for the C batch of docs/CZNLIB_DEVECO_NIGHT.md:
  hotspots  - synchronous loads, instantiations, QueueFree, reflection, per-frame
              allocations, deferred/timer waits and signal subscribe/unsubscribe
              call sites in MeiLinMod-sts2, YukiMod and cznlib production code.
  compat    - cznlib public API surface and enum values, external skin contract
              keys/callbacks, dahlia cznlib usage, version switches and package
              dependencies (with historical docs listed separately).

All counts are static occurrences, not frame timings. No game process is started
and no file is modified.

Usage (from MeiLinMod-sts2):
  python tools/cznlib/runtime_audit.py all --out tmp/deveco-night/C
  python tools/cznlib/runtime_audit.py hotspots --format json
  python tools/cznlib/runtime_audit.py compat --format json
"""

import argparse
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

SCRIPT = Path(__file__).resolve()
DEFAULT_MEILIN = SCRIPT.parents[2]
DEFAULT_WORKSPACE = DEFAULT_MEILIN.parent

EXCLUDED_DIR_PARTS = {
    ".git", ".godot", ".idea", ".vs", "bin", "obj", "tmp", "tmpmods",
    "packages", "tests", "tools", "docs", "addons", "outputs", "logs",
    "__pycache__", "asset_staging", ".codex_tmp",
}

REPO_CODE_DIRS = {
    "MeiLinMod-sts2": ["MeiLinModCode", "GodotScripts"],
    "YukiMod": ["YukiModCode"],
    "cznlib": ["cznlibCode", "cznlib/scenes"],
}
REFERENCE_CODE_DIRS = {"dahlia": ["dahliaCode"]}

HOTSPOT_PATTERNS = [
    ("sync_load", "ResourceLoader.Load", r"ResourceLoader\.Load\s*(?:<[^>]+>)?\s*\("),
    ("sync_load", "GD.Load", r"\bGD\.Load\s*(?:<[^>]+>)?\s*\("),
    ("sync_load", "LoadThreadedGet", r"ResourceLoader\.LoadThreadedGet\s*\("),
    ("instantiate", "Instantiate", r"\.Instantiate\s*(?:<[^>]+>)?\s*\("),
    ("instantiate", "new Node/Scene", r"\bnew\s+(?:Node2D|Node|CznCuePlayer|Control|Sprite2D|AudioStreamPlayer)\b"),
    ("queue_free", "QueueFree", r"\.QueueFree\s*\("),
    ("reflection", "GetMethod/Field/Property", r"\.(?:GetMethod|GetField|GetProperty|GetMember|GetTypes|GetType)\s*\("),
    ("reflection", "AccessTools/Harmony", r"\b(?:AccessTools\.|HarmonyMethod|PatchAll|PatchAllIsolated)\b"),
    ("reflection", "Activator/Assembly", r"\b(?:Activator\.CreateInstance|Assembly\.Load|AppDomain\.CurrentDomain)\b"),
    ("deferred_task", "CallDeferred", r"\.CallDeferred\s*\("),
    ("deferred_task", "CreateTimer", r"\.CreateTimer\s*\("),
    ("deferred_task", "ToSignal", r"\.ToSignal\s*\("),
    ("deferred_task", "async void", r"\basync\s+void\b"),
    ("deferred_task", "Task.Delay", r"\bTask\.Delay\s*\("),
    ("deferred_task", "CustomScaledWait", r"\bCmd\.CustomScaledWait\s*\("),
    ("signal", "Connect/Disconnect", r"\.(?:Connect|Disconnect)\s*\("),
    ("signal", "ProcessFrame subscribe", r"ProcessFrame\s*[+-]="),
    ("signal", "TreeExiting subscribe", r"TreeExiting\s*[+-]="),
    ("signal", "C# event subscribe", r"\b(?:[A-Z]\w*(?:Event|Changed|Exiting|Finished|Timeout))\s*[+-]="),
]

PER_FRAME_METHOD_RE = re.compile(r"\b(?:override\s+void\s+_Process|void\s+_Process|void\s+ProcessFrame|override\s+void\s+_PhysicsProcess)\s*\(")
ALLOC_IN_FRAME_RE = re.compile(r"\bnew\s+[A-Z]\w*|\b(?:\.Where|\.Select|\.OrderBy|\.ToArray|\.ToList|\.Any|\.First|\.FirstOrDefault)\s*\(|\$\"")

STAGE_RULES = [
    ("per-frame", re.compile(r"_Process|ProcessFrame|OnProcessFrame", re.I)),
    ("startup/menu", re.compile(r"MainFile|Entry|Initialize|Register|Lobby|Menu", re.I)),
    ("run/room", re.compile(r"BeginNewRun|EndRun|RunCache|Room|TreeExit|OnCombatEnd", re.I)),
    ("per-combat", re.compile(r"Prewarm|Preload|CombatStart|BattleReady|BattleVfx|EnsurePreloaded", re.I)),
    ("per-card", re.compile(r"CardPlay|Presentation|UgPresentation|UxPresentation|Timeline|Skill|Cinematic", re.I)),
    ("per-hit", re.compile(r"Attack|Hit|Impact|Damage|Melee|Teleport|Strike", re.I)),
    ("per-vfx", re.compile(r"Vfx|OneShot|Spawn|Cue|CznRuntime", re.I)),
]

METHOD_SIG_RE = re.compile(
    r"^\s*(?:\[[^\]]+\]\s*)*"
    r"(?:public|private|internal|protected|static|async|override|virtual|sealed|extern|partial|unsafe|new|\s)+"
    r"[\w<>\[\],.?() ]+\s+([A-Za-z_]\w*)\s*\([^;]*$"
)
CLASS_RE = re.compile(r"\b(?:class|struct|record|interface)\s+([A-Za-z_]\w*)")
PUBLIC_TYPE_RE = re.compile(
    r"^\s*public\s+(?:static\s+|sealed\s+|abstract\s+|partial\s+|readonly\s+|file\s+)*"
    r"(?:record\s+(?:struct\s+)?|class\s+|struct\s+|interface\s+|enum\s+)([A-Za-z_]\w*)"
)
PUBLIC_MEMBER_RE = re.compile(
    r"^\s*public\s+(?:static\s+|virtual\s+|override\s+|sealed\s+|abstract\s+|readonly\s+|const\s+|async\s+|new\s+|required\s+|extern\s+|partial\s+)*"
    r"(?!class\b|struct\b|record\b|interface\b|enum\b)(.+?)\s*$"
)
PUBLIC_MEMBER_DECL_RE = re.compile(
    r"^\s*public\s+(?:static\s+|virtual\s+|override\s+|sealed\s+|abstract\s+|readonly\s+|const\s+|async\s+|new\s+|required\s+|extern\s+|partial\s+)*"
    r"(.+?[A-Za-z_]\w*\s*(?:\([^;]*\)|\{[^}]*\}|=>[^;]*|;))\s*$"
)

COMPAT_TOKEN_RE = re.compile(r"\b(?:YUKIMOD_[A-Z0-9_]+|XCSKIN_[A-Z0-9_]+|CZN_DISABLE_[A-Z0-9_]+|CZNLIB_[A-Z0-9_]+|DAHLIA_DISABLE_[A-Z0-9_]+)\b")
CZNLIB_REF_RE = re.compile(r"(?<![\"\w])(?:cznlib\.[A-Za-z_][\w.]*|Czn[A-Z][A-Za-z0-9_]*|CznLib\.[A-Za-z_][\w.]*)\b")
OLD_SWITCH_RE = re.compile(
    r"Sts2TargetVersion|Sts2Path1\d\d|STS2_1\d\d|STS2_1\d\d_PATH|Sts2Path114|STS2_114|build_testthespire_1\d\d|0\.11[0-9]"
)
HISTORY_RE = re.compile(r"0\.114|0\.113|0\.108|0\.11[0-9]")

DESCRIPTOR_KEYS = [
    "display_name", "get_display_name", "visuals_path", "merchant_anim_path",
    "rest_site_anim_path", "character_select_bg_path", "icon_path",
    "icon_texture_path", "map_marker_path", "uses_custom_combat_runtime",
    "uses_custom_audio", "create_animator", "play_ug_async", "play_ux_async",
    "on_select_bg_hidden", "on_activated", "on_preload_combat",
]


def is_excluded(path: Path) -> bool:
    return any(part in EXCLUDED_DIR_PARTS for part in path.parts)


def iter_files(root: Path, suffixes: tuple[str, ...], include_excluded: bool = False):
    if not root.exists():
        return
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in suffixes:
            continue
        rel_parts = path.relative_to(root).parts
        if not include_excluded and any(part in EXCLUDED_DIR_PARTS for part in rel_parts):
            continue
        yield path


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        return path.read_text(encoding="utf-8", errors="replace")


def enclosing_symbol(lines, index):
    method = ""
    cls = ""
    for i in range(index, max(-1, index - 120), -1):
        text = lines[i].rstrip()
        if not method:
            m = re.search(r"([A-Za-z_]\w*)\s*\([^;]*\)\s*(?::\s*[\w<>\[\],.? ]+)?\s*(?:\{|=>|$)", text)
            if m and not text.lstrip().startswith(("if", "for", "while", "foreach", "switch", "catch", "using", "return", "//")):
                method = m.group(1)
        if not cls:
            c = CLASS_RE.search(text)
            if c:
                cls = c.group(1)
        if method and cls:
            break
    return cls, method


def classify_stage(file_rel: str, symbol: str, snippet: str) -> str:
    haystack = f"{file_rel} {symbol} {snippet}"
    for stage, pattern in STAGE_RULES:
        if pattern.search(haystack):
            return stage
    return "other"


def scan_hotspots(workspace: Path):
    results = {}
    for repo, dirs in REPO_CODE_DIRS.items():
        repo_root = workspace / repo
        entries = []
        by_category = Counter()
        by_label = Counter()
        by_stage = Counter()
        by_file = Counter()
        for sub in dirs:
            for path in iter_files(repo_root / sub, (".cs",), include_excluded=False):
                rel = path.relative_to(repo_root).as_posix()
                text = read_text(path)
                lines = text.splitlines()
                for idx, line in enumerate(lines, start=1):
                    stripped = line.strip()
                    if not stripped or stripped.startswith(("//", "///", "*")):
                        continue
                    for category, label, pattern in HOTSPOT_PATTERNS:
                        if re.search(pattern, line):
                            cls, method = enclosing_symbol(lines, idx - 1)
                            symbol = f"{cls}.{method}" if cls and method else (method or cls)
                            stage = classify_stage(rel, symbol, stripped)
                            entries.append({
                                "file": rel,
                                "line": idx,
                                "category": category,
                                "label": label,
                                "stage": stage,
                                "symbol": symbol,
                                "snippet": stripped[:200],
                            })
                            by_category[category] += 1
                            by_label[f"{category}:{label}"] += 1
                            by_stage[stage] += 1
                            by_file[rel] += 1
                # Per-frame allocation heuristic inside _Process/ProcessFrame bodies.
                for idx, line in enumerate(lines):
                    if not PER_FRAME_METHOD_RE.search(line):
                        continue
                    depth = 0
                    started = False
                    for j in range(idx, min(len(lines), idx + 160)):
                        body_line = lines[j]
                        depth += body_line.count("{") - body_line.count("}")
                        started = started or "{" in body_line
                        if j > idx and ALLOC_IN_FRAME_RE.search(body_line):
                            stripped = body_line.strip()
                            if stripped.startswith(("//", "///")):
                                continue
                            cls, method = enclosing_symbol(lines, j)
                            symbol = f"{cls}.{method}" if cls and method else (method or cls)
                            entries.append({
                                "file": rel,
                                "line": j + 1,
                                "category": "per_frame_alloc",
                                "label": "allocation/LINQ in per-frame body",
                                "stage": "per-frame",
                                "symbol": symbol,
                                "snippet": stripped[:200],
                            })
                            by_category["per_frame_alloc"] += 1
                            by_label["per_frame_alloc:allocation/LINQ in per-frame body"] += 1
                            by_stage["per-frame"] += 1
                            by_file[rel] += 1
                        if started and depth <= 0 and j > idx:
                            break
        results[repo] = {
            "total": len(entries),
            "by_category": dict(sorted(by_category.items())),
            "by_label": dict(sorted(by_label.items())),
            "by_stage": dict(sorted(by_stage.items())),
            "top_files": by_file.most_common(25),
            "entries": entries,
        }
    return results


def strip_comment(line: str) -> str:
    idx = line.find("//")
    return line if idx < 0 else line[:idx]


MODIFIER_WORDS = {
    "static", "virtual", "override", "sealed", "abstract", "readonly", "const",
    "async", "new", "required", "extern", "partial", "unsafe", "file",
}


def extract_member_names(line: str):
    s = strip_comment(line).strip()
    if not s.startswith("public "):
        return []
    rest = s[7:].strip()
    while True:
        m = re.match(r"([A-Za-z_]\w*)\s+", rest)
        if m and m.group(1) in MODIFIER_WORDS:
            rest = rest[m.end():]
        else:
            break
    if re.match(r"(?:class|struct|interface|enum|record)\b", rest):
        return []
    cleaned = rest
    while "<" in cleaned:
        updated = re.sub(r"<[^<>]*>", "", cleaned)
        if updated == cleaned:
            break
        cleaned = updated
    if "(" in cleaned:
        head = cleaned.split("(", 1)[0]
        ids = re.findall(r"[A-Za-z_]\w*", head)
        if ids:
            return [ids[-1]]
    for sep in ("{", "=>", "=", ";"):
        if sep in cleaned:
            head = cleaned.split(sep, 1)[0]
            break
    else:
        head = cleaned
    ids = re.findall(r"[A-Za-z_]\w*", head)
    return [ids[-1]] if ids else []


def scan_public_api(cznlib_root: Path):
    api = {}
    enums = {}
    code_roots = [cznlib_root / "cznlibCode", cznlib_root / "cznlib" / "scenes"]
    for root in code_roots:
        for path in iter_files(root, (".cs",), include_excluded=False):
            rel = path.relative_to(cznlib_root).as_posix()
            lines = read_text(path).splitlines()
            current_type = None
            in_enum = False
            for raw in lines:
                line = strip_comment(raw).rstrip()
                t = PUBLIC_TYPE_RE.match(line)
                if t:
                    current_type = t.group(1)
                    kind = line.strip().split()[1] if len(line.strip().split()) > 1 else ""
                    api.setdefault(current_type, {"kind": kind, "files": [], "members": []})
                    if rel not in api[current_type]["files"]:
                        api[current_type]["files"].append(rel)
                    in_enum = re.search(r"\benum\b", line) is not None
                    if in_enum:
                        enums.setdefault(current_type, [])
                        if "{" in line:
                            rest = line.split("{", 1)[1]
                            if "}" in rest:
                                for name in re.findall(r"([A-Za-z_]\w*)\s*(?:=\s*[^,}]+)?", rest.split("}", 1)[0]):
                                    if name not in enums[current_type]:
                                        enums[current_type].append(name)
                                current_type = None
                                in_enum = False
                            else:
                                for name in re.findall(r"([A-Za-z_]\w*)\s*(?:=\s*[^,}]+)?", rest):
                                    if name not in enums[current_type]:
                                        enums[current_type].append(name)
                    continue
                if current_type and in_enum:
                    if "}" in line:
                        for name in re.findall(r"([A-Za-z_]\w*)\s*(?:=\s*[^,}]+)?", line.split("}", 1)[0]):
                            if name not in enums[current_type]:
                                enums[current_type].append(name)
                        in_enum = False
                        current_type = None
                        continue
                    for name in re.findall(r"([A-Za-z_]\w*)\s*(?:=\s*[^,}]+)?", line):
                        if name not in enums[current_type]:
                            enums[current_type].append(name)
                    continue
                if current_type:
                    if line == "}":
                        current_type = None
                        continue
                    for member in extract_member_names(line):
                        if member not in api[current_type]["members"]:
                            api[current_type]["members"].append(member)
    return api, enums


def local_declared_names(repo_root: Path, dirs):
    names = set()
    for sub in dirs:
        for path in iter_files(repo_root / sub, (".cs",), include_excluded=False):
            for raw in read_text(path).splitlines():
                line = strip_comment(raw)
                m = re.search(r"\b(?:class|struct|record|interface|enum)\s+([A-Za-z_]\w*)", line)
                if m:
                    names.add(m.group(1))
                if re.match(r"^\s*(?:public|private|internal|protected|static|const|readonly)\b", line):
                    for member in extract_member_names(line.replace("private", "public", 1).replace("internal", "public", 1).replace("protected", "public", 1)):
                        names.add(member)
                    m2 = re.search(r"\b(?:static|readonly|const)\s+[\w<>\[\],.?]+\s+([A-Za-z_]\w*)\s*[({=;]", line)
                    if m2:
                        names.add(m2.group(1))
                m3 = re.search(r"^\s*(?:private|public|internal|protected)\s+(?:static\s+|async\s+|sealed\s+|override\s+|virtual\s+)*[\w<>\[\],.?]+\s+([A-Za-z_]\w*)\s*\(", line)
                if m3:
                    names.add(m3.group(1))
    return names


def scan_compat(workspace: Path):
    czn_root = workspace / "cznlib"
    api, enums = scan_public_api(czn_root)

    yuki_root = workspace / "YukiMod"
    compat_tokens = defaultdict(list)
    czn_refs = defaultdict(lambda: defaultdict(list))
    for repo in ("YukiMod", "cznlib", "dahlia"):
        repo_root = workspace / repo
        code_dirs = REPO_CODE_DIRS.get(repo) or REFERENCE_CODE_DIRS.get(repo) or []
        for sub in code_dirs:
            for path in iter_files(repo_root / sub, (".cs",), include_excluded=False):
                rel = path.relative_to(repo_root).as_posix()
                for idx, line in enumerate(read_text(path).splitlines(), start=1):
                    for token in COMPAT_TOKEN_RE.findall(line):
                        compat_tokens[token].append(f"{repo}/{rel}:{idx}")
                    stripped_line = line.lstrip()
                    if stripped_line.startswith(("using ", "//", "///", "*")):
                        continue
                    for ref in CZNLIB_REF_RE.findall(line):
                        czn_refs[repo].setdefault(ref.rstrip("."), []).append(f"{rel}:{idx}")

    # External descriptor contract actually read by YukiSkinRegistry.
    registry = yuki_root / "YukiModCode" / "Mechanics" / "Skins" / "YukiSkinRegistry.cs"
    registry_text = read_text(registry) if registry.exists() else ""
    descriptor_keys_present = [k for k in DESCRIPTOR_KEYS if f'"{k}"' in registry_text]
    descriptor_keys_missing = [k for k in DESCRIPTOR_KEYS if k not in descriptor_keys_present]

    # Version switches: current build/entry files vs historical docs listed separately.
    switches = []
    history_docs = []
    for repo in ("MeiLinMod-sts2", "YukiMod", "cznlib", "dahlia"):
        repo_root = workspace / repo
        for path in sorted(repo_root.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(repo_root).as_posix()
            rel_parts = Path(rel).parts
            if any(part in {".git", ".godot", "bin", "obj", "tmp", "tmpmods", "packages", "node_modules", "__pycache__", "tests"} for part in rel_parts):
                continue
            if path.suffix.lower() in (".md", ".txt") and HISTORY_RE.search(rel):
                history_docs.append(f"{repo}/{rel}")
                continue
            suffix = path.suffix.lower()
            allowed_json = rel in ("YukiMod.json", "MeiLinMod.json", "cznlib.json", "dahlia.json")
            if suffix not in (".csproj", ".props", ".ps1", ".cs") and not (allowed_json and suffix == ".json"):
                continue
            text = read_text(path)
            for idx, line in enumerate(text.splitlines(), start=1):
                if OLD_SWITCH_RE.search(line):
                    switches.append({"repo": repo, "file": rel, "line": idx, "text": line.strip()[:200]})

    # Manifests and csproj dependency evidence.
    manifests = {}
    for repo, nm in (("YukiMod", "YukiMod.json"), ("MeiLinMod-sts2", "MeiLinMod.json"), ("cznlib", "cznlib.json"), ("dahlia", "dahlia.json")):
        p = workspace / repo / nm
        if p.exists():
            try:
                manifests[f"{repo}/{nm}"] = json.loads(read_text(p))
            except json.JSONDecodeError as exc:
                manifests[f"{repo}/{nm}"] = {"error": str(exc)}
    project_refs = {}
    for repo, nm in (("YukiMod", "YukiMod.csproj"), ("MeiLinMod-sts2", "MeiLinMod.csproj"), ("cznlib", "cznlib.csproj"), ("dahlia", "dahlia.csproj")):
        p = workspace / repo / nm
        if not p.exists():
            continue
        text = read_text(p)
        project_refs[f"{repo}/{nm}"] = {
            "project_refs": re.findall(r'<ProjectReference\s+Include="([^"]+)"', text),
            "package_refs": re.findall(r'<PackageReference\s+Include="([^"]+)"\s+Version="([^"]+)"', text),
            "compile_switches": [l.strip() for l in text.splitlines() if "DefineConstants" in l or "Sts2TargetVersion" in l],
        }

    # Resolve external cznlib symbol references against the parsed public surface.
    public_names = set(api)
    member_names = set()
    for info in api.values():
        for member in info["members"]:
            member_names.update(re.findall(r"[A-Za-z_]\w*", member))
    for values in enums.values():
        member_names.update(values)
    unresolved_refs = {}
    for repo, refs in czn_refs.items():
        if repo == "cznlib":
            continue
        dirs = REPO_CODE_DIRS.get(repo) or REFERENCE_CODE_DIRS.get(repo) or []
        local_names = local_declared_names(workspace / repo, dirs)
        missing = []
        for ref in sorted(refs):
            segments = ref.split(".")
            known = any(seg in public_names or seg in member_names or seg in local_names for seg in segments)
            if not known:
                missing.append({"symbol": ref, "sites": sorted(set(refs[ref]))[:5]})
        unresolved_refs[repo] = missing

    # Skin preference key evidence (used by cznlib and exposed in tests/dahlia).
    pref_evidence = []
    for path in iter_files(czn_root / "cznlibCode", (".cs",), include_excluded=False):
        rel = path.relative_to(czn_root).as_posix()
        for idx, line in enumerate(read_text(path).splitlines(), start=1):
            if re.search(r'appearances|SelectedModByCharacter|SelectedSkinByProvider|SelectedBackgroundBySkin|MapLegacyDahliaIndex', line):
                pref_evidence.append(f"{rel}:{idx}: {line.strip()[:180]}")

    return {
        "cznlib_public_types": {k: {"kind": v["kind"], "files": v["files"], "members": v["members"]} for k, v in sorted(api.items())},
        "cznlib_enums": dict(sorted(enums.items())),
        "compat_tokens": {k: sorted(set(v)) for k, v in sorted(compat_tokens.items())},
        "cznlib_refs_by_repo": {k: {r: sorted(set(v)) for r, v in sorted(refs.items())} for k, refs in czn_refs.items()},
        "unresolved_cznlib_refs": unresolved_refs,
        "yuki_descriptor_keys_present": descriptor_keys_present,
        "yuki_descriptor_keys_missing": descriptor_keys_missing,
        "version_switches": switches,
        "historical_docs": sorted(set(history_docs)),
        "manifests": manifests,
        "project_refs": project_refs,
        "skin_preference_evidence": pref_evidence,
    }


def write_markdown(out_dir: Path, hotspots, compat):
    out_dir.mkdir(parents=True, exist_ok=True)
    md = ["# C batch static runtime audit data", ""]
    md.append("Static occurrences only; not frame timings. Generated by tools/cznlib/runtime_audit.py.")
    md.append("")
    md.append("## Hotspots by repo/category")
    md.append("")
    md.append("| repo | total | " + " | ".join(sorted({k for r in hotspots.values() for k in r["by_category"]})) + " |")
    categories = sorted({k for r in hotspots.values() for k in r["by_category"]})
    md.append("|---|" + "---:|" * (len(categories) + 1))
    for repo, data in hotspots.items():
        md.append(f"| {repo} | {data['total']} | " + " | ".join(str(data["by_category"].get(c, 0)) for c in categories) + " |")
    md.append("")
    md.append("## Hotspots by stage")
    md.append("")
    stages = sorted({k for r in hotspots.values() for k in r["by_stage"]})
    md.append("| repo | " + " | ".join(stages) + " |")
    md.append("|---|" + "---:|" * len(stages))
    for repo, data in hotspots.items():
        md.append(f"| {repo} | " + " | ".join(str(data["by_stage"].get(s, 0)) for s in stages) + " |")
    md.append("")
    md.append("## Top hotspot files")
    md.append("")
    for repo, data in hotspots.items():
        md.append(f"### {repo}")
        md.append("")
        md.append("| count | file |")
        md.append("|---:|---|")
        for rel, count in data["top_files"]:
            md.append(f"| {count} | `{rel}` |")
        md.append("")
    md.append("## cznlib public types")
    md.append("")
    for name, info in compat["cznlib_public_types"].items():
        md.append(f"- `{name}` ({info['kind']}): {len(info['members'])} public members; {', '.join(info['files'])}")
    md.append("")
    md.append("## cznlib enums")
    md.append("")
    for name, values in compat["cznlib_enums"].items():
        md.append(f"- `{name}`: {', '.join(values) if values else '(no parsed members)'}")
    md.append("")
    md.append("## External skin contract keys")
    md.append("")
    md.append(f"- present: {', '.join(compat['yuki_descriptor_keys_present'])}")
    md.append(f"- missing: {', '.join(compat['yuki_descriptor_keys_missing']) or '(none)'}")
    md.append("")
    md.append("## Compatibility tokens")
    md.append("")
    for token, sites in compat["compat_tokens"].items():
        md.append(f"- `{token}`: {len(sites)} sites (first: {sites[0]})")
    md.append("")
    md.append("## unresolved external cznlib symbol references")
    md.append("")
    for repo, missing in compat["unresolved_cznlib_refs"].items():
        md.append(f"### {repo}")
        md.append("")
        for item in missing:
            md.append(f"- `{item['symbol']}`: {', '.join(item['sites'])}")
        if not missing:
            md.append("- (none)")
        md.append("")
    md.append("## version switches in current build/code files")
    md.append("")
    for sw in compat["version_switches"]:
        md.append(f"- {sw['repo']}/{sw['file']}:{sw['line']}: `{sw['text']}`")
    md.append("")
    md.append("## historical docs (listed separately)")
    md.append("")
    for doc in compat["historical_docs"]:
        md.append(f"- {doc}")
    md.append("")
    (out_dir / "runtime_audit_data.md").write_text("\n".join(md), encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Read-only cznlib runtime/API audit")
    parser.add_argument("command", choices=["hotspots", "compat", "all"])
    parser.add_argument("--workspace", default=str(DEFAULT_WORKSPACE))
    parser.add_argument("--out", default=None)
    parser.add_argument("--format", choices=["json", "md"], default="json")
    args = parser.parse_args(argv)
    workspace = Path(args.workspace).resolve()

    hotspots = scan_hotspots(workspace) if args.command in ("hotspots", "all") else None
    compat = scan_compat(workspace) if args.command in ("compat", "all") else None

    if args.out:
        out_dir = Path(args.out)
        if not out_dir.is_absolute():
            out_dir = (DEFAULT_MEILIN / out_dir).resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
        if hotspots is not None:
            (out_dir / "hotspots.json").write_text(json.dumps(hotspots, ensure_ascii=False, indent=2), encoding="utf-8")
        if compat is not None:
            (out_dir / "compat.json").write_text(json.dumps(compat, ensure_ascii=False, indent=2), encoding="utf-8")
        if hotspots is not None and compat is not None:
            write_markdown(out_dir, hotspots, compat)
        return 0

    if args.format == "md" and hotspots is not None and compat is not None:
        print("\n".join(len(json.dumps(hotspots)) and ["see --out for markdown"]))
        return 0
    payload = hotspots if hotspots is not None else compat
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
