"""Self-tests for runtime_audit.py using a small temporary workspace.

Covers hotspot categories/per-frame detection/exclusions, cznlib public type,
member and enum extraction, external descriptor keys, compatibility token and
switch scanning, and unresolved external symbol checks.

Run from MeiLinMod-sts2:
  python tools/cznlib/test_runtime_audit.py
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import runtime_audit  # noqa: E402


def write(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def build_workspace(root: Path):
    write(root / "cznlib" / "cznlibCode" / "Runtime" / "Demo.cs", """
using Godot;

namespace cznlib.Runtime;

public enum DemoKind { None, First, Second }

public static class CznDemo
{
    public static bool Enabled { get; set; }
    public static int Count(int value) =>
        value > 0 ? value : 0;
    private static void Helper() { }
    public static void NeverGone() { }
}
""")
    write(root / "cznlib" / "cznlibCode" / "Warmup" / "Old.cs", """
namespace cznlib.Warmup;
public enum WarmupStage { Menu, Essential }
""")
    write(root / "YukiMod" / "YukiModCode" / "Mechanics" / "Skins" / "YukiSkinRegistry.cs", """
public static class Registry
{
    public const string ExternalSkinsDomainKey = "YUKIMOD_EXTERNAL_SKINS_V1";
    private static void Read(System.Collections.Generic.Dictionary<string, object?> d)
    {
        var a = d["display_name"];
        var b = d["visuals_path"];
        var c = cznlib.Runtime.CznDemo.Enabled;
    }
}
""")
    write(root / "YukiMod" / "YukiModCode" / "Vfx" / "Fx.cs", """
using Godot;
public partial class Fx : Node
{
    public override void _Process(double delta)
    {
        var sprite = new Sprite2D();
        var list = System.Linq.Enumerable.ToArray(new int[0]);
        node.QueueFree();
    }
    private async void Run()
    {
        await tree.ToSignal(tree, SceneTree.SignalName.ProcessFrame);
        node.CallDeferred("play");
        ResourceLoader.Load<PackedScene>("res://x.tscn");
        callable.Connect("done", Callable.From(Stop));
    }
}
""")
    write(root / "YukiMod" / "YukiModCode" / "obj" / "Generated.cs", """
public class Ignored { void M() { node.QueueFree(); } }
""")
    write(root / "dahlia" / "dahliaCode" / "Entry.cs", """
using cznlib.Runtime;
public static class Entry
{
    public static void Go()
    {
        CznDemo.Count(1);
        var local = LayoutTrack;
        CznMissing.Go();
    }
    private static int LayoutTrack => 1;
}
""")
    write(root / "dahlia" / "dahliaCode" / "Local.cs", """
public static class Layout
{
    public const string TrackName = "CznTrack";
}
""")
    write(root / "YukiMod" / "YukiMod.csproj", "<Project><PropertyGroup><Sts2TargetVersion>115</Sts2TargetVersion></PropertyGroup></Project>")
    write(root / "YukiMod" / "YukiMod.json", json.dumps({"id": "YukiMod", "min_game_version": "v0.115.0"}))
    write(root / "dahlia" / "dahlia.json", json.dumps({"id": "dahlia", "min_game_version": "v0.115.0"}))
    write(root / "YukiMod" / "docs" / "yuki-0.114-compatibility-audit.zh-CN.md", "# 0.114 audit")
    write(root / "YukiMod" / "tests" / "Check.cs", "class T { const string X = \"Sts2Path114\"; }")


class RuntimeAuditTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        build_workspace(self.root)
        self.hotspots = runtime_audit.scan_hotspots(self.root)
        self.compat = runtime_audit.scan_compat(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_hotspots_categories_and_exclusions(self):
        yuki = self.hotspots["YukiMod"]
        categories = yuki["by_category"]
        self.assertGreaterEqual(categories.get("sync_load", 0), 1)
        self.assertGreaterEqual(categories.get("queue_free", 0), 1)
        self.assertGreaterEqual(categories.get("deferred_task", 0), 2)
        self.assertGreaterEqual(categories.get("signal", 0), 1)
        self.assertGreaterEqual(categories.get("per_frame_alloc", 0), 2)
        self.assertFalse(any("obj/" in e["file"] for e in yuki["entries"]))
        self.assertTrue(any(e["stage"] == "per-frame" for e in yuki["entries"]))

    def test_public_api_and_enums(self):
        types = self.compat["cznlib_public_types"]
        self.assertIn("CznDemo", types)
        self.assertIn("Enabled", types["CznDemo"]["members"])
        self.assertIn("Count", types["CznDemo"]["members"])
        self.assertNotIn("Helper", types["CznDemo"]["members"])
        self.assertEqual(["None", "First", "Second"], self.compat["cznlib_enums"]["DemoKind"])
        self.assertEqual(["Menu", "Essential"], self.compat["cznlib_enums"]["WarmupStage"])

    def test_descriptor_keys_and_tokens(self):
        self.assertIn("display_name", self.compat["yuki_descriptor_keys_present"])
        self.assertIn("visuals_path", self.compat["yuki_descriptor_keys_present"])
        self.assertIn("on_preload_combat", self.compat["yuki_descriptor_keys_missing"])
        self.assertIn("YUKIMOD_EXTERNAL_SKINS_V1", self.compat["compat_tokens"])

    def test_unresolved_external_refs(self):
        unresolved = self.compat["unresolved_cznlib_refs"]
        self.assertEqual([], unresolved["YukiMod"])
        symbols = [item["symbol"] for item in unresolved["dahlia"]]
        self.assertIn("CznMissing", symbols)
        self.assertTrue(all("CznTrack" not in s for s in symbols))
        self.assertFalse(any(s.startswith("CznDemo") for s in symbols))

    def test_version_switches_and_history_separated(self):
        switches = self.compat["version_switches"]
        self.assertTrue(any(s["file"] == "YukiMod.csproj" for s in switches))
        self.assertFalse(any("tests/" in s["file"] for s in switches))
        self.assertIn("YukiMod/docs/yuki-0.114-compatibility-audit.zh-CN.md", self.compat["historical_docs"])

    def test_cli_writes_outputs(self):
        out = self.root / "out"
        code = runtime_audit.main(["all", "--workspace", str(self.root), "--out", str(out)])
        self.assertEqual(0, code)
        for name in ("hotspots.json", "compat.json", "runtime_audit_data.md"):
            self.assertTrue((out / name).exists(), name)


if __name__ == "__main__":
    unittest.main()
