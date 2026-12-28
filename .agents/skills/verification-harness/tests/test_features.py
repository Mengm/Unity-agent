"""Exercise feature selection, CLI assertions, catalog integrity and evidence invalidation."""
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "scripts"))
import runner
import selector
from adapters import offline_queries as oq
from adapters.native_gate import save
from evaluator import inspect_task


class T3Features(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.qa = dict(scene=19211, block="四维", total=70)
        self.silk = dict(scene="Test", layer="Layer", id=-12, hits=1)
        self.cfg = dict(mode="verify", files=["project/note.md"], environment="fixture",
                        candidate="test", roots={"project": str(self.root)}, qa_scope=self.qa)
        self.plan = dict(scope="scene_ids", scene_count=1, requested_scene_ids=[19211],
                         scene_ids=[19211], waypoint_count=70,
                         scenes=[dict(scene_id=19211, waypoint_count=70, route_group=19211)])

    def test_selection_is_additive(self):
        spec = dict(mode="verify", files=["project/StreamingLOD.cs", "project/A.shader",
                                          "engine/AsyncUnload.cpp", "project/Silk/BlockV2~/block.bin"])
        plan = runner.select(spec)[1]
        self.assertEqual({f["id"] for f in plan["features"]},
                         {"qa-scope", "render-route", "scene-loading", "streaming-lod", "silk-layers"})
        self.assertTrue(all(Path(f["recipe"]).is_file() for f in plan["features"]))
        self.assertFalse(plan["adapters"])
        self.assertTrue({"native", "lod", "render", "stream", "assets"} <= {g["id"] for g in plan["gates"]})
        spec["qa_scope"] = self.qa
        self.assertEqual(runner.select(spec)[1]["adapters"], {"qa_scope": "offline"})

    def test_history_routes_are_hints_only(self):
        cases = {
            "engine/Editor/PreviewTextureManager.cs": "inspector-vt",
            "engine/ASTCPreviewService.cpp": "astc-bc7",
            "engine/Runtime/Vulkan/VKRenderPass.cpp": "vulkan-readback",
            r"engine\Runtime\Vulkan\VKQuery.cpp": "vulkan-validation",
            "packages/Tests/Editor/VGStreamingRequestTests.cs": "vg-streaming",
            "packages/StreamingAssetECSLoaderV2.cs": "silk-dispose",
            "engine/PlatformDependent/WinPlayer/WinMain.cpp": "winplayer-close",
            "engine/SerializationCache.cpp": "serialization-reload",
            "engine/ResidencyManager.cpp": "svt-residency",
            "engine/ArchiveReadFile.cpp": "archive-open",
        }
        for source, expected in cases.items():
            with self.subTest(source=source):
                plan = runner.select(dict(mode="verify", files=[source]))[1]
                found = {row["id"]: row for row in plan["features"]}
                self.assertIn(expected, found)
                row = found[expected]
                self.assertTrue(Path(row["recipe"]).is_file())
                self.assertTrue(set(row["gates"]) <= {g["id"] for g in plan["gates"]})
                self.assertFalse(plan["adapters"])
        plain = runner.select(dict(mode="verify", files=["engine/Editor/Importer.cpp"]))[1]
        self.assertFalse(plain["features"])
        self.assertEqual({g["id"] for g in plain["gates"]}, {"scope", "compile", "native"})

    def test_invalid_requests(self):
        base = dict(mode="verify", files=["project/note.md"], environment="fixture",
                    candidate="test", roots={"project": str(self.root)})
        for extra in ({"qa_scope": dict(self.qa, total=True)},
                      {"silk_layers": dict(self.silk, scene="../outside")},
                      {"silk_layers": dict(self.silk, hits=0)},
                      {"t3": {"qa_scope": self.qa}}):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                runner.select(dict(base, **extra))
        with self.assertRaisesRegex(ValueError, "verify mode"):
            runner.select(dict(self.cfg, mode="replay"))

    def test_qa_rejects_wrong_scope(self):
        for change in (dict(scene_ids=[1]), dict(waypoint_count=71), dict(scene_count=2)):
            payload = dict(self.plan, **change)
            replies = [(0, json.dumps(p), "") for p in (payload, dict(payload, scope="四维"))]
            with patch.object(oq, "invoke", side_effect=replies), patch.object(oq, "project", return_value=self.root), \
                    patch.object(oq, "tool", return_value="test"), self.assertRaises(ValueError):
                oq.run(self.cfg, "qa_scope", self.root)
        self.assertTrue((self.root / "block.json").is_file())

    def test_silk_requires_consistent_headers(self):
        folder = self.root / "Test"
        cfg = dict(self.cfg, silk_layers=self.silk)
        listing = "场景: Test\n动态图层共 1 个：\n  0   -12  Layer  \n"
        body = ("场景: Test\n图层: layerId=-12 name=Layer\n"
                "  Asset#0: Type=ECS SOL=Level1 LoadDist=30 CLCD=0 Center=(1,2,3)\n"
                "共命中 1 个 StreamingAssetHeader。")
        with patch.object(oq, "project", return_value=self.root), patch.object(oq, "scene_folder", return_value=folder):
            for text, second in ((body, body), (body, body.replace("30", "31")),
                                 ("[!] parse failed", body), (body.replace("Asset#", "X"),) * 2):
                with patch.object(oq, "invoke", side_effect=[(0, s, "") for s in (listing, text, second)]):
                    if text == second == body:
                        self.assertEqual(len(oq.run(cfg, "silk_layers", self.root)[1]), 3)
                    else:
                        with self.assertRaises(ValueError):
                            oq.run(cfg, "silk_layers", self.root)

    def test_receipt_and_map_drift(self):
        (self.root / "note.md").write_text("test")
        spec = self.root / "spec.json"
        save(spec, self.cfg)
        task = {"checks": {}}
        features = self.root / "features"
        features.mkdir()
        recipe = features / "qa-scope.md"
        catalog = features / "catalog.json"
        for path in (recipe, features / "README.md", self.root / "SKILL.md"):
            path.write_text("one")
        catalog.write_text(json.dumps([{"id": "qa-scope", "gates": ["qa_scope", "render"]}]), encoding="utf-8")
        for rel in ("client/Assets/Plugins/JNClient/x86_64/luajit~/luajit.exe",
                    "code/LuaScripts/client/qa/auto_map_running/waypoints/scene_waypoints.lua",
                    "code/LuaScripts/client/data/scene_data.lua"):
            file = self.root / rel
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(b"fixture")
        replies = [(0, json.dumps(p), "") for p in (self.plan, dict(self.plan, scope="四维"))]
        with patch.object(selector, "SKILL_DIR", self.root), \
                patch.object(selector, "CATALOG_PATH", catalog), \
                patch.object(oq, "project", return_value=self.root), \
                patch.object(oq, "tool", return_value=spec), patch.object(oq, "invoke", side_effect=replies):
            runner.register(task, spec, self.root)
            runner.execute(task, self.root, None)
            self.assertTrue(task["harness"]["last"]["ok"])
            self.assertFalse(inspect_task(task)["ready"])
            self.assertTrue(task["checks"]["VH.qa_scope"]["automatic"])
            (Path(task["harness"]["last"]["attempt"]) / "qa_scope/block.json").write_text("changed")
            self.assertEqual(inspect_task(task)["checks"]["VH.qa_scope"]["state"], "stale")
            recipe.write_text("two")
            self.assertIn("qa-scope.md", runner.status(task)["hold"])

    def test_catalog_tools_and_claims_consistency(self):
        gate_tools = {t for ids, _ in selector.GATES.values() for t in ids.split()}
        option_tools = {opt["tool"] for opt in oq.OPTIONS.values()}
        referenced = gate_tools | option_tools
        self.assertEqual(set(selector.TOOLS), referenced)
        for cue, targets in selector.CLAIMS.items():
            for gate in targets.split():
                self.assertIn(gate, selector.GATES, f"claim {cue} -> {gate}")

        catalog = selector.load_catalog()
        catalog_ids = [row["id"] for row in catalog]
        self.assertEqual(len(catalog_ids), len(set(catalog_ids)))
        features_dir = selector.SKILL_DIR / "features"
        md_ids = {p.stem for p in features_dir.glob("*.md") if p.name != "README.md"}
        self.assertEqual(set(catalog_ids), md_ids)
        readme = (features_dir / "README.md").read_text(encoding="utf-8")
        linked = set(re.findall(r"\]\(([\w-]+)\.md\)", readme))
        self.assertEqual(linked, md_ids)

    def test_learning_not_in_unconditional_watched_files(self):
        (self.root / "note.md").write_text("test")
        cfg = dict(mode="verify", files=["project/note.md"], environment="fixture",
                   candidate="test", roots={"project": str(self.root)})
        spec, selection = runner.select(cfg)
        watched = runner.bound_files(cfg, spec, selection)
        self.assertFalse(any(p.endswith("learning.py") for p in watched))
        self.assertFalse(any(p.endswith("offline_queries.py") for p in watched))


if __name__ == "__main__":
    unittest.main()
