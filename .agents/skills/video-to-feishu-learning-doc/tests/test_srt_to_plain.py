import unittest

from scripts.srt_to_plain import srt_to_plain_text


class SrtToPlainTextTests(unittest.TestCase):
    def test_preserves_cue_boundaries_as_newlines(self) -> None:
        source = """1
00:00:01,000 --> 00:00:03,000
Hello
world

2
00:00:04,000 --> 00:00:05,000
Next cue.
"""

        result = srt_to_plain_text(source)

        self.assertEqual(result, "Hello world\nNext cue.")


if __name__ == "__main__":
    unittest.main()
