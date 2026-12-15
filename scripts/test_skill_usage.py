import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from analyze_skill_usage import report


def use(key, name, **args):
    return dict(type="assistant", message=dict(content=[
        dict(type="tool_use", id=key, name=name, input=args)]))


def result(key, failed=False):
    return dict(type="user", message=dict(content=[
        dict(type="tool_result", tool_use_id=key, is_error=failed, content="private payload")]))


class Usage(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def write(self, name, rows):
        path = self.root / name
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        return path

    def test_distinct_agents_are_not_reloads(self):
        rows = [use("1", "Read", file_path=r"work\skills\unity-engine-test\SKILL.md"), result("1")]
        first = self.write("main", rows + rows + [use("2", "Skill", skill="unity-engine-test"), result("2")])
        other = self.write("qa", rows)
        summary = report([first, other])
        self.assertEqual(summary["distinct_entries"], 1)
        self.assertEqual(summary["sessions"][0]["extra_loads"], {"unity-engine-test": 1})
        self.assertEqual(summary["sessions"][1]["extra_loads"], {})
        self.assertNotIn("private", json.dumps(summary))
        with self.assertRaises(ValueError):
            report([first, first])

    def test_failed_partial_and_script_only_calls(self):
        path = self.write("main", [use("1", "Read", file_path="skills/example/SKILL.md"),
                                   result("1", True), use("2", "Skill", skill="example"),
                                   use("3", "Bash", command="private ./skills/other/scripts/file.py"),
                                   use("4", "Read", file_path="skills/example/references/page.md"),
                                   result("4")])
        with path.open("a") as stream:
            stream.write("{")
        summary = report([path])
        self.assertEqual(summary["distinct_entries"], 0)
        row = summary["sessions"][0]
        self.assertEqual(row["invalid_rows"], 1)
        self.assertEqual(row["unconfirmed_loads"], {"unknown": 1, "error": 1})
        self.assertEqual(row["script_mentions"], {"other": 1})
        self.assertNotIn("private", json.dumps(summary))
