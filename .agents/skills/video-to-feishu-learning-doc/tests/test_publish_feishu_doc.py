import unittest
from argparse import Namespace
from pathlib import Path

from scripts.publish_feishu_doc import build_publish_command


class BuildPublishCommandTests(unittest.TestCase):
    def test_create_uses_relative_markdown_path_and_parent_cwd(self) -> None:
        markdown_file = Path(__file__).parent / "fixtures" / "how-i-use-llms-learning-doc.md"
        args = Namespace(
            title="[TEST] How I use LLMs 高保真学习讲义",
            doc=None,
            mode="create",
        )

        cmd, cwd = build_publish_command("lark-cli", args, markdown_file)

        self.assertEqual(cwd, markdown_file.parent)
        self.assertEqual(cmd[-1], "@./how-i-use-llms-learning-doc.md")


if __name__ == "__main__":
    unittest.main()
