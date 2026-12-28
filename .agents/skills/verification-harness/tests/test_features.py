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
import recovery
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
                         {"render-route", "scene-loading", "streaming-lod", "silk-layers"})
        self.assertTrue(all(Path(f["recipe"]).is_file() for f in plan["features"]))
        self.assertFalse(plan["adapters"])
        self.assertTrue({"native", "lod", "render", "stream", "assets"} <= {g["id"] for g in plan["gates"]})
        spec["qa_scope"] = self.qa
        p2 = runner.select(spec)[1]
        self.assertEqual(p2["adapters"], {"qa_scope": "offline"})
        self.assertIn("qa-scope", {f["id"] for f in p2["features"]})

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
        gate_tools = {t for meta in selector.GATES.values() for t in meta["tools"]}
        gate_diags = {t for meta in selector.GATES.values() for t in meta["diagnostics"]}
        option_tools = {opt["tool"] for opt in oq.OPTIONS.values()}
        referenced = gate_tools | gate_diags | option_tools
        self.assertEqual(set(selector.TOOLS), referenced)
        for tid, info in selector.TOOLS.items():
            self.assertIn(info["role"], {"test", "diagnostic", "delivery"}, tid)
        for gid, meta in selector.GATES.items():
            expected_role = "delivery" if gid == "delivery" else "test"
            for tid in meta["tools"]:
                self.assertEqual(selector.TOOLS[tid]["role"], expected_role, f"{gid}.tools -> {tid}")
            for tid in meta["diagnostics"]:
                self.assertEqual(selector.TOOLS[tid]["role"], "diagnostic", f"{gid}.diagnostics -> {tid}")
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

    def test_precision_matching_eliminates_false_positives(self):
        # Editor C# under GameEditor/ must not trigger playmode.
        p = selector.plan(dict(files=["project/client/Assets/Scripts/GameEditor/Tools/MyTool.cs"]))
        ids = {g["id"] for g in p["gates"]}
        self.assertTrue({"managed", "editmode"} <= ids)
        self.assertNotIn("playmode", ids)

        # Ordinary Inspector C# must not trigger VT preview or playmode.
        p = selector.plan(dict(files=["project/client/Assets/Scripts/Editor/FooInspector.cs"]))
        ids = {g["id"] for g in p["gates"]}
        self.assertNotIn("preview", ids)
        self.assertNotIn("playmode", ids)

        # .cs.meta and manifest.json must not trigger assets.
        p_meta = selector.plan(dict(files=["project/client/Assets/Scripts/Foo.cs.meta"]))
        self.assertNotIn("assets", {g["id"] for g in p_meta["gates"]})
        self.assertIn("managed", {g["id"] for g in p_meta["gates"]})
        p_manifest = selector.plan(dict(files=["project/client/Packages/manifest.json"]))
        self.assertNotIn("assets", {g["id"] for g in p_manifest["gates"]})
        self.assertIn("package", {g["id"] for g in p_manifest["gates"]})

        # PlayMode test file triggers playmode, not editmode.
        p_pm = selector.plan(dict(files=["project/client/Assets/Tests/PlayMode/CombatPlayModeTests.cs"]))
        ids_pm = {g["id"] for g in p_pm["gates"]}
        self.assertIn("playmode", ids_pm)
        self.assertNotIn("editmode", ids_pm)

        # Shader change keeps shader.tools strictly test-only (no rdc/shader-variant-analyzer) and no noisy qa-scope.
        p_sh = selector.plan(dict(files=["project/client/Assets/Shaders/Test.shader"]))
        gates_sh = {g["id"]: g for g in p_sh["gates"]}
        self.assertEqual(gates_sh["shader"]["tools"], ["qa"])
        self.assertNotIn("diagnostics", gates_sh["shader"])
        self.assertNotIn("qa-scope", {f["id"] for f in p_sh["features"]})

        # VKRenderPass matches vulkan-readback without false-firing vulkan-validation.
        p_vk = selector.plan(dict(files=["engine/Runtime/GfxDevice/vulkan/VKRenderPass.cpp"]))
        fids = {f["id"] for f in p_vk["features"]}
        self.assertIn("vulkan-readback", fids)
        self.assertNotIn("vulkan-validation", fids)

    def test_bug_repro_domain_skills_and_failure_diagnostics(self):
        cases = [
            (dict(files=["project/note.md"], claims=["bug"]), "bug_repro", "qa_test_bug"),
            (dict(files=["project/note.md"], claims=["flicker"]), "flicker", "flicker"),
            (dict(files=["project/Assets/Cutscene/Intro.playable"]), "timeline", "timeline_repro"),
            (dict(files=["engine/PlatformDependent/AndroidPlayer/Main.cpp"]), "device", "android_workflow"),
            (dict(files=["engine/PlatformDependent/WinPlayer/WinMain.cpp"]), "player", "win_dlls"),
            (dict(files=["project/code/LuaScripts/client/combat/skill_frame.lua"]), "combat", "combat_test"),
            (dict(files=["project/code/LuaScripts/share/monster/monster_ai.lua"]), "monster", "monster_test"),
            (dict(files=["project/code/LuaScripts/share/influence/influence_data.lua"]), "influence", "influence_test"),
            (dict(files=["project/tools/flowchart/baymax/boss.json"]), "baymax", "baymax_test"),
        ]
        for spec, expected_gate, expected_tool in cases:
            with self.subTest(gate=expected_gate):
                p = selector.plan(spec)
                gates = {g["id"]: g for g in p["gates"]}
                self.assertIn(expected_gate, gates)
                self.assertIn(expected_tool, gates[expected_gate]["tools"])
                for tid in gates[expected_gate]["tools"]:
                    self.assertEqual(selector.TOOLS[tid]["role"], "test")

        # Explicit diagnostic claim surfaces diagnostics cleanly without pretending they are test runners.
        p_crash = selector.plan(dict(files=["project/note.md"], claims=["crash"]))
        inc = {g["id"]: g for g in p_crash["gates"]}["incident"]
        self.assertEqual(inc["tools"], [])
        self.assertEqual(inc["diagnostics"], ["gpm", "dump", "adp"])

        # Failure attaches diagnostic hints to error record on demand.
        err = recovery.failure("render", {"state": "pending"}, self.root, ValueError("white screen"))
        self.assertEqual([d["id"] for d in err["diagnostics"]], ["rdc", "snapshot"])

    def test_format_plan_collapses_why_and_scopes_tool_entries(self):
        spec = dict(files=[f"project/client/Assets/Scripts/Mod{i}/F{i}.cs" for i in range(10)], claims=["bug"])
        raw = selector.plan(spec)
        compact = selector.format_plan(raw)
        managed = {g["id"]: g for g in compact["gates"]}["managed"]
        self.assertEqual(len(managed["why"]), 4)
        self.assertEqual(managed["why"][-1], "+7 more")
        used = {t for g in raw["gates"] for t in (*g["tools"], *g.get("diagnostics", ()))}
        self.assertEqual(set(compact["tool_entries"]), used)
        self.assertLess(len(compact["tool_entries"]), len(selector.TOOLS))
        full = selector.format_plan(raw, full=True)
        self.assertEqual(len({g["id"]: g for g in full["gates"]}["managed"]["why"]), 10)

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
