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
RELEASE = {
    "7569571": (143979, "7567102", "2551", "8e4acde354bdf5a91c7e88c0d154b08aebf1cd4e"),
    "7574334": (144043, "7574205", "2568", "681c6e0c31e888b48cf3ef6fc7b13e67e4bc7eb5"),
    "7586136": (144216, "7585402", "2597", "929f145cb5d01549fd431cf59ca9e41645e7d3fe"),
}


class WindowsPackages(unittest.TestCase):
    def test_release_upload_history(self):
        ids = [str(case[0]) for case in RELEASE.values()]
        process = subprocess.run([sys.executable, "-P", "-B", "-X", "utf8", TRACE, "--app-id", *ids],
                                 capture_output=True, encoding="utf-8", timeout=600)
        results = json.loads(process.stdout)
        self.assertEqual([str(r["app_id"]) for r in results], ids)
        for row, (cl, (_, upload, number, revision)) in zip(results, RELEASE.items()):
            with self.subTest(app_id=row["app_id"]):
                self.assertIn(row["status"], ("verified", "p4_only"), row.get("error"))
                self.assertEqual((row["platform_cl"], row["upload_cl"]), (cl, upload))
                self.assertEqual([h["stream"] for h in row["file_history"]],
                                 ["//UnityBuild/T3-release", "//UnityBuild/T3-shiwan", "//UnityBuild/T3-shiwan-test"])
                self.assertEqual(row["engine_build"]["build_id"], number)
                self.assertEqual(row["git_revision"], revision)
        self.assertEqual(process.returncode, 0)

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
