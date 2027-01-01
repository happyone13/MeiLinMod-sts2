"""Static, read-only warmup/prewarm call-site inventory.

Collects request entry points and gate/cache/retry/reset signals from C# in
MeiLinMod-sts2, YukiMod and cznlib so the B3 warmup audit can be re-run without
loading the game. This is static evidence only; it does not measure runtime
duplicate loads.

Usage (from MeiLinMod-sts2):
  python tools/cznlib/warmup_audit.py --out tmp/deveco-night/B
"""

import argparse
import json
import os
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

EXCLUDED_DIRS = {
    ".git", ".godot", ".idea", ".vs", ".codex_tmp", ".agents", "bin", "obj",
    "tmp", "tmpmods", "packages", "node_modules", "tests", "tools", "docs",
    "addons", "outputs", "logs", "skills", "__pycache__",
}

CODE_DIRS = {
    "MeiLinMod-sts2": ["MeiLinModCode", "GodotScripts"],
    "YukiMod": ["YukiModCode"],
    "cznlib": ["cznlibCode"],
}

KEY_FILES = {
    "CznWarmup.cs": "cznlib shared warmup coordinator/queue owner",
    "WarmupQueue.cs": "cznlib shared warmup queue/state owner",
    "WarmupHost.cs": "cznlib frame driver and window gate",
    "WarmupGate.cs": "cznlib blocked/combat-quiet/idle window rules",
    "WarmupActivity.cs": "cznlib save/load/combat activity counter",
    "CznRuntime.cs": "cznlib scene cache and VFX pool",
    "CznScenePrewarmer.cs": "cznlib shared budgeted threaded scene and texture requests",
    "MeiLinBattleVfxPrewarmer.cs": "MeiLinMod per-combat deep prewarm",
    "YukiBattleVfxPrewarmer.cs": "YukiMod per-combat deep prewarm (non-custom-runtime skin)",
    "MeiLinModEntry.cs": "MeiLinMod character-effects preload entry",
    "MainFile.cs": "YukiMod character-effects preload entry",
    "MeiLinUxPresentation.cs": "MeiLinMod UX opening/presentation preload",
    "MeiLinUgPresentation.cs": "MeiLinMod UG presentation preload",
    "YukiUxPresentation.cs": "YukiMod UX opening/presentation preload",
    "YukiUgPresentation.cs": "YukiMod UG presentation preload",
    "LinPresentationWarmup.cs": "Lin skin map/cinematic warmup",
    "LinMapWarmupPatch.cs": "Lin skin map generation gate",
    "VfxPreloader.cs": "Chizuru skin run-scope VFX preloader",
    "ChizuruSkin.cs": "Chizuru skin preload/release entry",
    "ChizuruMainFile.cs": "Chizuru skin lifecycle hooks",
    "CznSelectCardWarmup.cs": "cznlib character-select card/skin warmup",
}

SITE_RE = re.compile(
    r"(?P<call>EnqueueRange\s*\(|EnqueueResource\s*\(|Enqueue\s*\(|"
    r"PrefetchOpening\s*\(|PreloadCharacterEffects\s*\(|NotifyPreloadCombat\s*\(|"
    r"EnsurePreloaded\s*\(|WarmLobby\s*\(|SchedulePreloadAll\s*\(|"
    r"CznWarmup\.(?:Register|RegisterCatalog|Request|Load|RefreshMenu)\s*\(|"
    r"LoadThreadedRequest\s*\(|QueueAsyncUnpack\s*\(|"
    r"ResourceLoader\.Load\s*(?:<[^>]+>)?\s*\(|"
    r"RunAsync\s*\(|WaitForMap\s*\(|BeginNewRun\s*\(|EndRun\s*\(|ClearCache\s*\(|"
    r"CancelAndResetPrefix\s*\(|ReleaseRunCaches\s*\(|Reset\s*\()")

METHOD_RE = re.compile(
    r"^\s*(?:\[[^\]]+\]\s*)*"
    r"(?:public|private|internal|protected|static|async|override|virtual|sealed|extern|partial|\s)+"
    r"[\w<>\[\],.?]+\s+([A-Za-z_][A-Za-z0-9_]*)\s*\([^;]*\)\s*(?::\s*[\w<>\[\],.? ]+)?\s*(?:\{|=>)?")

CLASS_RE = re.compile(r"\b(?:class|struct|record)\s+([A-Za-z_][A-Za-z0-9_]*)")

GATE_TOKENS = [
    "CznWarmup.Enabled", "UseCombatEffects", "CombatEffectsEnabled",
    "UltimateCinematicsEnabled", "ActiveUsesCustomCombatRuntime",
    "CZN_DISABLE_WARMUP", "CZNLIB_WARMUP", "OnPreloadCombat",
    "_characterEffectsPreloaded", "generation", "_generation",
]

STATE_TOKENS = [
    "Reset(", "EndRun", "BeginNewRun", "RefreshMenu", "ReleaseRunCaches",
    "ClearCache", "CancelAndResetPrefix", "TreeExiting", "GenerateMap",
    "_preloaded", "_scheduled", "_characterEffectsPreloaded", "Completed",
    "Failed", "Known", "_items.TryGetValue", "PreloadManager.Cache",
    "Native(", "TimeoutMs", "CombatStepCooldownMs", "TryTakeLoadedImmediate",
    "SeedScene", "SeedTexture", "SeedScene", "IsCompletedOrFailed",
]


def iter_cs(workspace: Path, repo: str):
    base = workspace / repo
    if repo == "YukiMod" and (base / "MainFile.cs").is_file():
        yield base / "MainFile.cs", "MainFile.cs"
    for code_dir in CODE_DIRS.get(repo, []):
        root = base / code_dir
        if not root.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if d.lower() not in EXCLUDED_DIRS)
            for name in sorted(filenames):
                if name.endswith(".cs"):
                    full = Path(dirpath) / name
                    yield full, full.relative_to(base).as_posix()


def analyze_file(repo, path, text):
    lines = text.splitlines()
    class_name = ""
    method_name = ""
    sites = []
    for i, line in enumerate(lines, 1):
        cm = CLASS_RE.search(line)
        if cm:
            class_name = cm.group(1)
        stripped = line.strip()
        if "(" in stripped and not stripped.startswith(("//", "/*", "*")):
            mm = METHOD_RE.match(line)
            if mm and not stripped.startswith(("if", "for", "while", "switch", "catch", "using")):
                method_name = mm.group(1)
        if stripped.startswith("//") or stripped.startswith("*"):
            continue
        for match in SITE_RE.finditer(line):
            sites.append({
                "repo": repo, "file": path, "line": i,
                "class": class_name, "method": method_name,
                "call": match.group("call").strip(),
                "text": stripped[:240],
            })
    signals = {
        "gates": sorted({tok for tok in GATE_TOKENS if tok in text}),
        "state": sorted({tok for tok in STATE_TOKENS if tok in text}),
        "has_timeout": "TimeoutMs" in text or "deadline" in text or "GateTimeoutSeconds" in text,
        "has_retry_or_clear": any(tok in text for tok in (
            "Reset(", "ClearCache", "CancelAndResetPrefix", "Failed.Remove", "Failed.Clear",
            "_preloaded = false", "_scheduled = false")),
        "has_try_catch": "catch" in text,
    }
    return sites, signals


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", default=str(Path(__file__).resolve().parents[3]))
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    workspace = Path(args.workspace).resolve()

    all_sites = []
    key_signals = {}
    for repo in CODE_DIRS:
        for full, rel in iter_cs(workspace, repo):
            try:
                text = full.read_text(encoding="utf-8-sig", errors="replace")
            except OSError:
                continue
            sites, signals = analyze_file(repo, rel, text)
            all_sites.extend(sites)
            if full.name in KEY_FILES:
                key_signals[f"{repo}/{rel}"] = {
                    "role": KEY_FILES[full.name], **signals,
                    "site_count": len(sites),
                }

    counts = Counter((s["repo"], s["file"]) for s in all_sites)
    report = {
        "workspace": str(workspace),
        "key_files": key_signals,
        "site_count": len(all_sites),
        "site_counts_by_file": [
            {"repo": repo, "file": file, "sites": n}
            for (repo, file), n in sorted(counts.items())
        ],
        "sites": all_sites,
        "note": ("Static call-site scan only. Presence of a request call does not "
                 "prove a duplicate runtime load; combine with warmup.acquire/request/"
                 "demand/cache.load diagnostics and unique path sets."),
    }
    out_dir = Path(args.out)
    if not out_dir.is_absolute():
        out_dir = Path.cwd() / out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "warmup_sites.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    md = ["# Warmup static call-site inventory", "",
          f"- sites: {len(all_sites)}; key files: {len(key_signals)}", "",
          "## Key files and static signals", "",
          "| file | role | gates | timeout | retry/clear | sites |",
          "|---|---|---|---|---|---:|"]
    for file, info in sorted(key_signals.items()):
        md.append(f"| {file} | {info['role']} | {', '.join(info['gates']) or '-'} | "
                  f"{info['has_timeout']} | {info['has_retry_or_clear']} | {info['site_count']} |")
    md += ["", "## Request sites", "",
           "| repo | file:line | class.method | call | line text |",
           "|---|---|---|---|---|"]
    for s in all_sites:
        md.append(f"| {s['repo']} | {s['file']}:{s['line']} | "
                  f"{s['class']}.{s['method']} | `{s['call']}` | `{s['text'][:120].replace('|', '\\|')}` |")
    md += ["", report["note"], ""]
    (out_dir / "warmup_sites.md").write_text("\n".join(md), encoding="utf-8")
    print(f"warmup: sites={len(all_sites)} key_files={len(key_signals)} -> {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
