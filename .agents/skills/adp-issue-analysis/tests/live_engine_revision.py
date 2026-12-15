"""Explicit, read-only intranet regression. Excluded from offline discovery."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

TRACE = Path(__file__).resolve().parents[1] / "scripts/trace_engine_revision.py"
# ADP App ID -> (stream CL, Windows CL, Windows build, SHA, evidence)
CASES = {
    138255: ("7055686", "7055665", "1303", "f886271fdcb188f5229a1a87c3dc06b6a90a8610", "p4_only"),
    144334: ("7605100", "7604773", "2649", "0fbd188026f71804684b0cce8836dcaa8ddaac7c", "verified"),
    144329: ("7601767", "7601767", "2642", "ce657a539a41211c2c4ba0d21a267be2b27e8922", "verified"),
}


class WindowsPackages(unittest.TestCase):
    def test_trace(self):
        process = subprocess.run([sys.executable, "-P", "-B", "-X", "utf8", TRACE, "--app-id", *map(str, CASES)],
                                 capture_output=True, encoding="utf-8", timeout=600)
        results = json.loads(process.stdout)
        self.assertEqual([r["app_id"] for r in results], list(CASES))
        for row in results:
            with self.subTest(app_id=row["app_id"]):
                anchor, cl, number, revision, status = CASES[row["app_id"]]
                self.assertEqual(row["status"], status, row.get("error"))
                self.assertEqual(row["unity_cl"], anchor)
                self.assertEqual(row["platform_cl"], cl)
                self.assertEqual(row["editor_cls"], [cl])
                self.assertEqual(set(row["player_cls"].values()), {cl})
                self.assertEqual(row["engine_build"], dict(job_path="/jne/unity_build/windows_2022", build_id=number))
                self.assertEqual(row["git_revision"], revision)
                if anchor != cl:
                    head, previous = row["stream_history"]
                    self.assertEqual((head["job"], previous["job"]), ("mac_2022", "windows_2022"))
                    self.assertEqual(previous["cl"], cl)
                    self.assertTrue(head["same_revision"])
        self.assertEqual(process.returncode, 0)


if __name__ == "__main__":
    unittest.main()
