"""Self-tests for asset_audit.py using small temporary workspaces.

Covers: excluded development directories, size-then-hash duplicate grouping,
PNG dimension estimate, Godot 4 PCK directory parsing, deterministic missing
references, .import stale source, case ambiguity, runtime concatenation,
external dependency, normal cross-pack dependency, warmup manifest assets,
unreferenced candidates and CLI output files.

Run from MeiLinMod-sts2:
  python tools/cznlib/test_asset_audit.py
"""

import json
import shutil
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import asset_audit  # noqa: E402


def make_png_header(width, height):
    # Real PNG signature + IHDR chunk header is enough for header-only dims.
    return (b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" +
            struct.pack(">II", width, height) + b"\x08\x06\x00\x00\x00" + b"\x00" * 32)


def make_pck(path: Path, files: dict):
    """Write a minimal Godot 4 PCK v3 with one directory entry per file."""
    header_size = 112
    data_blobs = []
    offsets = {}
    cursor = header_size
    for name, content in files.items():
        offsets[name] = (cursor, len(content))
        data_blobs.append(content)
        cursor += len(content)
    dir_offset = cursor
    dir_blob = bytearray()
    dir_blob += struct.pack("<I", len(files))
    for name, content in files.items():
        off, size = offsets[name]
        encoded = name.encode("utf-8")
        padded_len = ((len(encoded) + 1 + 3) // 4) * 4
        raw = encoded + b"\x00" * (padded_len - len(encoded))
        dir_blob += struct.pack("<I", padded_len)
        dir_blob += raw
        dir_blob += struct.pack("<QQ", off, size)
        dir_blob += b"\x00" * 16
        dir_blob += struct.pack("<I", 0)
    header = bytearray(header_size)
    header[0:4] = b"GDPC"
    struct.pack_into("<I", header, 4, 3)
    struct.pack_into("<I", header, 8, 4)
    struct.pack_into("<I", header, 12, 5)
    struct.pack_into("<I", header, 16, 1)
    struct.pack_into("<I", header, 20, 2)
    struct.pack_into("<Q", header, 24, header_size)
    struct.pack_into("<Q", header, 32, dir_offset)
    path.write_bytes(bytes(header) + b"".join(data_blobs) + bytes(dir_blob))


class AssetAuditTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="czn_asset_audit_"))
        self.ws = self.root

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def write(self, rel, content):
        path = self.ws / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")
        return path

    def build_fixture(self):
        # cznlib source resources
        self.write("cznlib/cznlib/img/dup_a.png", make_png_header(4, 4))
        self.write("cznlib/cznlib/img/dup_b.png", make_png_header(4, 4))
        self.write("cznlib/cznlib/img/same_size_a.bin.png",
                   make_png_header(2, 2) + b"A")
        self.write("cznlib/cznlib/img/same_size_b.bin.png",
                   make_png_header(2, 2) + b"B")
        self.write("cznlib/cznlib/img/ok.png",
                   make_png_header(8, 8))
        self.write("cznlib/cznlib/img/case.png",
                   make_png_header(8, 8) + b"case")
        self.write("cznlib/cznlib/img/unused.png",
                   make_png_header(16, 16) + b"unused")
        self.write("cznlib/cznlib/atlas/test.atlas", "page.png\nsize: 4, 4\n")
        self.write("cznlib/cznlib/atlas/page.png", make_png_header(4, 4) + b"page")
        # Excluded development artifacts
        self.write("cznlib/.godot/ignored.png", make_png_header(1, 1))
        self.write("cznlib/tmp/ignored.png", make_png_header(1, 1))
        self.write("cznlib/cznlib/img/ok.png.import",
                   '[remap]\n\nimporter="texture"\ntype="CompressedTexture2D"\n'
                   'uid="uid://ok"\npath="res://.godot/imported/ok.ctex"\n\n'
                   '[deps]\n\nsource_file="res://cznlib/img/ok.png"\n'
                   'dest_files=["res://.godot/imported/ok.ctex"]\n')
        self.write("cznlib/cznlib/img/ui.png.uid", "uid://uid_ok\n")
        self.write("cznlib/cznlib/img/stale.png.import",
                   '[remap]\n\n[deps]\n\nsource_file="res://cznlib/img/stale.png"\n')
        self.write("cznlib/cznlib/img/ui.png", make_png_header(2, 2) + b"uid")
        # Scene references: normal, missing, case mismatch, external, cross-pack, uid.
        self.write("cznlib/cznlib/scenes/a.tscn",
                   '[gd_scene load_steps=2]\n'
                   '[ext_resource type="Texture2D" uid="uid://uid_ok" path="res://cznlib/img/ui.png" id="1"]\n'
                   'path="res://cznlib/img/ok.png"\n'
                   'path="res://cznlib/img/missing.png"\n'
                   'path="res://cznlib/img/Case.PNG"\n'
                   'path="res://base/thing.tscn"\n'
                   'path="res://YukiMod/mod/img/b.png"\n')
        self.write("cznlib/cznlib/data/warmup.json",
                   json.dumps({
                       "schema": 1, "modId": "cznlib",
                       "assets": [
                           {"id": "img/ok.png", "path": "res://cznlib/img/ok.png",
                            "kind": "Texture2D", "stage": "Common", "feature": "t"},
                           {"id": "img/gone.png", "path": "res://cznlib/img/gone.png",
                            "kind": "Texture2D", "stage": "Common", "feature": "t"},
                       ],
                   }))
        # C# constants, interpolation, runtime concatenation, deterministic missing.
        self.write("cznlib/cznlib/code.cs",
                   'namespace cznlib;\n'
                   'public static class Paths {\n'
                   '    public const string ResPath = "res://cznlib";\n'
                   '    private const string SceneDir = ResPath + "/img/dyn/";\n'
                   '    public const string ScenePath = $"{ResPath}/img/ok.png";\n'
                   '    public const string MissingPath = "res://cznlib/img/cs_missing.png";\n'
                   '    public static string Dynamic(string name) => $"{SceneDir}{name}.png";\n'
                   '    public static string MissingMessage() => "Missing scene res://cznlib/img/log_only.tscn";\n'
                   '}\n')
        # Cross-pack target in YukiMod.
        self.write("YukiMod/YukiMod/mod/img/b.png", make_png_header(3, 3) + b"b")
        make_pck(self.ws / "cznlib.pck", {
            "cznlib/img/ok.png.import": b"import",
            "cznlib/img/ui.png.import": b"import",
            "cznlib/scenes/a.tscn": b"scene",
            "cznlib/atlas/test.atlas": b"atlas",
        })

    def test_scan_groups_and_duplicates(self):
        self.build_fixture()
        roots = [
            {"repo": "cznlib", "rel": "cznlib", "character": "cznlib",
             "skin": "shared", "path": (self.ws / "cznlib" / "cznlib").resolve()},
        ]
        report = asset_audit.scan_assets(roots, {})
        paths = {
            f["path"] for f in report["groups"] for f in []
        }
        all_files = set()
        # Reconstruct scanned set from duplicate groups + summary sanity.
        self.assertEqual(report["summary"]["file_count"], 11)
        self.assertNotIn("ignored.png", json.dumps(report["groups"]))
        dups = [g for g in report["duplicates"]
                if any(f["res_path"].endswith("dup_a.png") for f in g["files"])]
        self.assertEqual(len(dups), 1)
        self.assertEqual(dups[0]["count"], 2)
        self.assertEqual(dups[0]["wasted_bytes"], len(make_png_header(4, 4)))
        same_size_group = [g for g in report["duplicates"]
                           if any(f["res_path"].endswith("same_size_a.bin.png") for f in g["files"])]
        self.assertEqual(same_size_group, [])
        self.assertFalse(Path(report["roots"][0]["path"]).name != "cznlib")
        image_group = [g for g in report["groups"] if g["type"] == "image"][0]
        self.assertEqual(image_group["dimension_unknown"], 0)
        self.assertGreater(image_group["texture_estimate_bytes"], 0)
        self.assertIn("NOT measured runtime VRAM", report["summary"]["note"])

    def test_pck_parser(self):
        pck = self.ws / "sample.pck"
        make_pck(pck, {"cznlib/img/a.png.import": b"abc", "cznlib/scenes/a.tscn": b"12345"})
        parsed = asset_audit.parse_pck(pck)
        self.assertEqual(set(parsed["entries"]), {"cznlib/img/a.png.import", "cznlib/scenes/a.tscn"})
        self.assertEqual(parsed["entries"]["cznlib/scenes/a.tscn"]["size"], 5)
        self.assertTrue(asset_audit.package_has_path(parsed["entries"], "res://cznlib/img/a.png"))
        self.assertFalse(asset_audit.package_has_path(parsed["entries"], "res://cznlib/img/b.png"))

    def test_references_classification(self):
        self.build_fixture()
        roots = [
            {"repo": "cznlib", "rel": "cznlib", "character": "cznlib",
             "skin": "shared", "path": (self.ws / "cznlib" / "cznlib").resolve()},
            {"repo": "YukiMod", "rel": "YukiMod", "character": "yuki",
             "skin": "auto", "path": (self.ws / "YukiMod" / "YukiMod").resolve()},
        ]
        packages = {"cznlib": self.ws / "cznlib.pck", "YukiMod": None}
        report = asset_audit.collect_refs(roots, packages, self.ws)

        missing_res = {r["res"]: r for r in report["missing"]}
        self.assertIn("res://cznlib/img/missing.png", missing_res)
        self.assertIn("res://cznlib/img/cs_missing.png", missing_res)
        self.assertIn("res://cznlib/img/stale.png", missing_res)
        self.assertEqual(missing_res["res://cznlib/img/stale.png"]["classification"],
                         "missing_import_source")

        case = {r["res"]: r for r in report["case_ambiguity"]}
        self.assertIn("res://cznlib/img/Case.PNG", case)
        self.assertIn("res://cznlib/img/case.png", case["res://cznlib/img/Case.PNG"]["case_candidates"])

        cross = {(r["repo"], r["res"]) for r in report["cross_pack_dependencies"]}
        self.assertIn(("cznlib", "res://YukiMod/mod/img/b.png"), cross)

        ext = {r["res"] for r in report["external_dependencies"]}
        self.assertIn("res://base/thing.tscn", ext)

        prefixes = {r.get("prefix") for r in report["runtime_concat"]}
        self.assertIn("res://cznlib/img/dyn/", prefixes)

        self.assertGreaterEqual(report["summary"]["uid_file_count"], 1)
        self.assertGreaterEqual(report["sidecars"]["import_file_count"], 2)
        warmup = report["warmup_manifests"][0]
        assets = {a["path"]: a for a in warmup["asset_paths"]}
        self.assertTrue(assets["res://cznlib/img/ok.png"]["exists"])
        self.assertFalse(assets["res://cznlib/img/gone.png"]["exists"])

        unreferenced = {r["res_path"] for r in report["suspected_unreferenced"]}
        self.assertIn("res://cznlib/img/unused.png", unreferenced)
        self.assertNotIn("res://cznlib/img/ok.png", unreferenced)

        not_in_pck = {r["res_path"] for r in report["not_in_exported_pck"]}
        self.assertIn("res://cznlib/img/unused.png", not_in_pck)
        self.assertNotIn("res://cznlib/img/ok.png", not_in_pck)

        resolved_uid = [r for r in report["references"] if r["classification"] == "uid_resolved"]
        self.assertIn("res://cznlib/img/ui.png", {p for r in resolved_uid for p in r["resolved_paths"]})

    def test_cli_writes_outputs(self):
        self.build_fixture()
        out = self.ws / "out"
        code = asset_audit.main([
            "all", "--workspace", str(self.ws), "--out", str(out),
            "--root", "cznlib=cznlib:cznlib:shared",
            "--root", "YukiMod=YukiMod:yuki:auto",
            "--package", f"cznlib={self.ws / 'cznlib.pck'}",
        ])
        self.assertEqual(code, 0)
        for name in ("asset_scan.json", "asset_scan.md", "asset_refs.json", "asset_refs.md"):
            self.assertTrue((out / name).is_file(), name)
        scan = json.loads((out / "asset_scan.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(scan["summary"]["file_count"], 10)


if __name__ == "__main__":
    unittest.main(verbosity=2)
