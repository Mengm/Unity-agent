"""Offline incident routing and JNFS evidence checks. No Bot or issue access."""
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest


SKILLS = Path(__file__).resolve().parents[1] / ".agents/skills"


class Investigation(unittest.TestCase):
    def test_evidence_reuse_keeps_independent_verification(self):
        reference = "unity-squad-core/references/evidence-reuse.md"
        guide = (SKILLS / reference).read_text(encoding="utf-8")
        for term in ("同版同文件", "仅在原查询范围内成立", "在途动作", "独立评审查原件",
                     "独立测试重新执行必测", "新角色可独立首次读取", "上下文压缩"):
            self.assertIn(term, guide)
        for path in ("unity-squad/SKILL.md", "unity-squad-core/references/investigation.md"):
            self.assertIn("evidence-reuse.md", (SKILLS / path).read_text(encoding="utf-8"))

    def test_complex_investigations_have_an_owner_and_independent_review(self):
        squad = (SKILLS / "unity-squad/SKILL.md").read_text(encoding="utf-8")
        guide = (SKILLS / "unity-squad-core/references/investigation.md").read_text(encoding="utf-8")
        for phrase in ("选一名主责", "SendMessage", "续派原调查员", "独立复核另派评审"):
            self.assertIn(phrase, squad)
        for phrase in ("## 调查交接", "授权和禁止项", "事故关联程度", "回查关键原件"):
            self.assertIn(phrase, guide)
        for role in ("architect", "rendering_investigator", "crash_engineer", "performance_engineer"):
            source = SKILLS.parent / f"agents/unity_{role}.md"
            self.assertIn("主责调查", source.read_text(encoding="utf-8"))

    def test_investigation_continues_across_paths_and_questions(self):
        guide = (SKILLS / "unity-squad-core/references/investigation.md").read_text(encoding="utf-8")
        self.assertNotRegex(guide, "最多 4 轮主查|2 轮复核|30 分钟软预算后不再追加")
        for term in ("每 30 分钟检查", "改查其他假设", "新证据改变判断", "工程外受控对照",
                     "目标版本存在具体缺陷", "事故关联未确认", "全部有效路径耗尽"):
            self.assertIn(term, guide)
        squad = (SKILLS / "unity-squad/SKILL.md").read_text(encoding="utf-8")
        for term in ("答复后继续原任务", "直接执行下一项", "在途任务", "不扩大授权", "最多三版候选"):
            self.assertIn(term, squad)

    def test_standalone_evidence_does_not_require_package_skills(self):
        guide = (SKILLS / "unity-squad-core/references/investigation.md").read_text(encoding="utf-8")
        routes = "\n".join(line for line in guide.splitlines() if line.startswith("|"))
        self.assertIn("download_evidence.py", routes)
        self.assertIn("trace_engine_revision.py", routes)
        for skill in ("download-run-pc-zip", "download-install-apk", "unity-build-packaging"):
            self.assertNotIn(skill, routes)
        for path in ("unity-squad/SKILL.md", "unity-bugfix-squad/SKILL.md",
                     "unity-squad/references/orca-host.md"):
            self.assertNotIn("issue-detail", (SKILLS / path).read_text(encoding="utf-8"))
        cli = (SKILLS / "jnpm-cli/SKILL.md").read_text(encoding="utf-8")
        for field in ("project.id", "type.id", "state.id", "assignee.id", "revertTimes",
                      "getIssueComments", "ops[].insert"):
            self.assertIn(field, cli)

    def test_shared_evidence_routes(self):
        guide = SKILLS / "unity-squad-core/references/investigation.md"
        for squad in ("bugfix", "crash", "performance", "engine"):
            source = SKILLS / f"unity-{squad}-squad/SKILL.md"
            self.assertIn("../unity-squad-core/references/investigation.md", source.read_text(encoding="utf-8"))
        text = guide.read_text(encoding="utf-8")
        for skill in ("jnpm-cli", "gpm-crash-analysis", "adp-issue-analysis", "download-run-pc-zip",
                      "download-install-apk", "alfred-issue-analysis", "unity-build-packaging",
                      "find-local-skill"):
            target = f"../../{skill}/SKILL.md"
            self.assertIn(f"]({target})", text)
            self.assertTrue((guide.parent / target).is_file())
        for role in ("unity-squad", "unity-plan-review"):
            policy = (SKILLS / role / "SKILL.md").read_text(encoding="utf-8")
            for term in ("investigation.md", "假设", "证据", "授权", "预算"):
                self.assertIn(term, policy)

    def test_specialist_evidence_stays_in_domain_skill(self):
        for path in ("unity-squad-core/references/investigation.md", "unity-squad/SKILL.md",
                     "unity-plan-review/SKILL.md", "unity-squad/references/orca-host.md",
                     "alfred-issue-analysis/SKILL.md"):
            with self.subTest(path=path):
                policy = (SKILLS / path).read_text(encoding="utf-8")
                self.assertNotRegex(policy, r"(?i)buildsvt|granite|texturestack|\b(?:svt|gtp|gts)\b")
        root = SKILLS / "jnfs-package-inspect"
        self.assertIn("](references/virtual-texturing.md)", (root / "SKILL.md").read_text(encoding="utf-8"))
        guide = (root / "references/virtual-texturing.md").read_text(encoding="utf-8")
        for term in ("BuildSVT.log", "TextureStack", "GTS", "GTP", "InternalPath", "jnfs_verified"):
            self.assertIn(term, guide)

    def test_granite_manifest_is_not_proof_of_data(self):
        # Two distinct synthetic resources, one index mapping, no .data file.
        # Repeated request offsets cannot identify either resource.
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            paths = ["Assets/A.gtp", "Assets/B.gtp"]
            manifest = root / "manifest.json"
            entries = [dict(AssetPath=path, InternalPath=f"svt/{i}.gtp", Hash=f"{i:032x}",
                            PackageTag="base", FileSize=16000000) for i, path in enumerate(paths, 1)]
            manifest.write_text(json.dumps(entries), encoding="utf-8")
            index = root / "base.idx"
            index.write_bytes(struct.pack(">IIQ16s", 1, 0, 17, bytes.fromhex(entries[0]["Hash"])))
            script = SKILLS / "jnfs-package-inspect/scripts/jnfs_inspect.py"
            output = subprocess.run([sys.executable, "-B", "-X", "utf8", script, "lookup", manifest,
                                     "--game-data", root, "--asset-path", paths[0], "--asset-path", paths[1],
                                     "--json"], check=True, capture_output=True, encoding="utf-8", timeout=15)
            first, second = json.loads(output.stdout)
            self.assertEqual(first["special_bucket"], "svt")
            self.assertEqual(first["jnfs_package"], "base.idx")
            self.assertTrue(first["jnfs_verified"])
            self.assertTrue(second["in_package"])
            self.assertFalse(second["jnfs_verified"])
            self.assertEqual(set(root.iterdir()), {manifest, index})


if __name__ == "__main__":
    unittest.main()
