"""Exercise TAI routing, recipe-level constraints, and drift without driving an Editor."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "scripts"))
import helpers
import runner
import selector
from evaluator import evaluate, inspect_task
from selector import plan


class TaiRoutes(unittest.TestCase):
    def test_selection(self):
        base = ["tai"]
        both = ["tai", "tai-camera"]
        for file, opts, expected in [
            (r"project\GameEditor\TAI\Level.cs", {}, base),
            ("project/SceneDebugToolSet.TAI.cs", {}, base),
            ("packages/TaiSceneChecker.cs", {}, base),
            ("project/Editor/Tool.cs", dict(symbols=["TAISceneConfigManager"]), base),
            ("project/Editor/Tool.cs", dict(claims=["tai"]), base),
            ("project/Editor/Tool.cs", dict(claims=["tai-camera"]), both),
            ("project/Editor/Tool.cs", dict(required=["tai_camera"]), both),
            ("project/Editor/Tool.cs", dict(symbols=["tai_get_scene_camera_info"]), both),
            ("project/TAI/Tool.cs", dict(symbols=["SceneViewCameraInfo"]), both),
            ("project/TAI/Camera.cs", dict(claims=["tai-camera", "tai"]), both),
            ("project/TAI/Bookmarks.asset", {}, both),
            ("project/TAI/readme.md", {}, []),
            ("project/Tail/DetailCamera.cs", dict(symbols=["SceneViewCameraInfo"]), []),
            ("project/Editor/AnimatorController.cs", {}, []),
        ]:
            with self.subTest(file=file, opts=opts):
                p = runner.select(dict(mode="verify", files=[file], **opts))[1]
                self.assertNotIn("skill_steps", p)
                tai_features = [row for row in p["features"] if row["id"] in ("tai", "tai-camera")]
                self.assertEqual([row["id"] for row in tai_features], expected)
                gates = {g["id"]: g for g in p["gates"]}
                for row in tai_features:
                    self.assertTrue(Path(row["recipe"]).is_file())
                    gate = row["gates"][0]
                    self.assertIn(gate, gates)
                    tool_key = gate + "_validate"
                    self.assertIn(tool_key, gates[gate]["tools"])
                    self.assertTrue(Path(selector.TOOLS[tool_key]["entry"]).is_file())
                if file.endswith(".cs"):
                    self.assertIn("managed", gates)
                self.assertFalse(p["adapters"])
        replayed = plan(dict(mode="replay", files=["project/TAI/Camera.cs"]))
        self.assertNotIn("skill_steps", replayed)
        self.assertNotIn("features", replayed)
        self.assertNotIn("tai", {g["id"] for g in replayed["gates"]})

    def test_recipe_constraints_and_audit(self):
        tai_doc = (selector.SKILL_DIR / "features/tai.md").read_text(encoding="utf-8")
        cam_doc = (selector.SKILL_DIR / "features/tai-camera.md").read_text(encoding="utf-8")
        self.assertIn("顺序约束", tai_doc)
        self.assertIn("VH.tai", cam_doc)
        self.assertIn("tai-validate", tai_doc)
        self.assertIn("tai-camera-validate", cam_doc)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "note.md").write_text("fixture", encoding="utf-8")
            features = root / "features"
            features.mkdir()
            (root / "SKILL.md").write_text("fixture skill", encoding="utf-8")
            (features / "README.md").write_text("index", encoding="utf-8")
            (features / "tai.md").write_text("tai recipe", encoding="utf-8")
            (features / "tai-camera.md").write_text("camera recipe", encoding="utf-8")
            catalog = features / "catalog.json"
            catalog.write_text(json.dumps([
                {"id": "tai", "gates": ["tai"]},
                {"id": "tai-camera", "gates": ["tai_camera"]},
            ]), encoding="utf-8")
            spec = root / "spec.json"
            spec.write_text(json.dumps(dict(
                mode="verify", files=["project/note.md"],
                roots={"project": tmp}, environment="test",
                candidate="fixture", claims=["tai-camera"],
            )), encoding="utf-8")

            with patch.object(selector, "SKILL_DIR", root), patch.object(selector, "CATALOG_PATH", catalog):
                task = {"checks": {}}
                runner.register(task, spec, root)
                self.assertNotIn("skill_steps", inspect_task(task)["harness"])
                for key in ("VH.scope", "VH.docs", "VH.tai", "VH.tai_camera"):
                    evidence = root / (key + ".txt")
                    evidence.write_text("test receipt", encoding="utf-8")
                    helpers.verify_check(evaluate, task, key, evidence)
                    helpers.review_check(evaluate, task, key)
                self.assertTrue(inspect_task(task)["ready"])
                for watched in (features / "tai-camera.md", catalog):
                    before = watched.read_bytes()
                    watched.write_text("changed", encoding="utf-8")
                    self.assertTrue(inspect_task(task)["harness"]["hold"])
                    self.assertFalse(inspect_task(task)["ready"])
                    watched.write_bytes(before)
                    self.assertTrue(inspect_task(task)["ready"])


if __name__ == "__main__":
    unittest.main()
