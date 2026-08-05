import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import assetdb


def write(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class AssetDatabaseCliTests(unittest.TestCase):
    def test_swap_nibbles_matches_unity_guid_encoding(self):
        meta_guid = "22618ec154bb2634ebbcd1e5ed28af15"
        lmdb_guid = "2216e81c45bb6243becb1d5ede82fa51"

        self.assertEqual(assetdb.swap_nibbles(meta_guid), lmdb_guid)
        self.assertEqual(assetdb.swap_nibbles(lmdb_guid), meta_guid)

    def test_scan_and_search_meta_entries(self):
        with tempfile.TemporaryDirectory() as td:
            project = Path(td)
            write(project / "Assets/Textures/Rock.png", "png")
            write(project / "Assets/Textures/Rock.png.meta", "fileFormatVersion: 2\nguid: aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\n")
            write(project / "Assets/Materials/M_Rock.mat", "%YAML 1.1\n")
            write(project / "Assets/Materials/M_Rock.mat.meta", "fileFormatVersion: 2\nguid: bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb\n")
            write(project / "Packages/com.acme/package.json", "{}")
            write(project / "Packages/com.acme/package.json.meta", "guid: cccccccccccccccccccccccccccccccc\n")

            entries = assetdb.scan_meta_entries(project)
            self.assertEqual(len(entries), 3)
            by_guid = {entry.guid: entry.path for entry in entries}
            self.assertEqual(by_guid["aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"], "Assets/Textures/Rock.png")
            self.assertEqual(by_guid["bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"], "Assets/Materials/M_Rock.mat")

            hits = assetdb.search_entries(entries, query="rock", asset_type="mat", folder="Assets/Materials", limit=10)
            self.assertEqual([hit.path for hit in hits], ["Assets/Materials/M_Rock.mat"])

    def test_doctor_reports_duplicates_orphans_and_missing_meta(self):
        with tempfile.TemporaryDirectory() as td:
            project = Path(td)
            write(project / "Assets/A.asset", "%YAML 1.1\n")
            write(project / "Assets/A.asset.meta", "guid: dddddddddddddddddddddddddddddddd\n")
            write(project / "Assets/B.asset", "%YAML 1.1\n")
            write(project / "Assets/B.asset.meta", "guid: dddddddddddddddddddddddddddddddd\n")
            write(project / "Assets/MissingSource.asset.meta", "guid: eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee\n")
            write(project / "Assets/NoMeta.asset", "%YAML 1.1\n")

            report = assetdb.doctor_project(project)
            self.assertEqual(report["summary"]["duplicate_guid_count"], 1)
            self.assertEqual(report["duplicates"][0]["guid"], "dddddddddddddddddddddddddddddddd")
            self.assertIn("Assets/MissingSource.asset.meta", report["orphan_meta_files"])
            self.assertIn("Assets/NoMeta.asset", report["missing_meta_assets"])

    def test_current_revision_dump_parser(self):
        with tempfile.TemporaryDirectory() as td:
            dump = Path(td) / "CurrentRevisions.hexdump"
            lmdb_guid = "2216e81c45bb6243becb1d5ede82fa51"
            artifact_id = "0123456789abcdeffedcba9876543210"
            write(dump, "K 00\nV " + lmdb_guid + ("ab" * 32) + artifact_id + "\n")

            self.assertEqual(assetdb.current_artifact_id_from_dump(dump, lmdb_guid), artifact_id)
            self.assertIsNone(assetdb.current_artifact_id_from_dump(dump, "00" * 16))

    def test_cli_search_json(self):
        with tempfile.TemporaryDirectory() as td:
            project = Path(td)
            write(project / "Assets/Textures/Rock.png", "png")
            write(project / "Assets/Textures/Rock.png.meta", "guid: aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\n")

            completed = subprocess.run(
                [sys.executable, str(ROOT / "assetdb.py"), "--json", "search", str(project), "rock"],
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=True,
            )
            payload = json.loads(completed.stdout)
            self.assertEqual(payload["results"][0]["path"], "Assets/Textures/Rock.png")
            self.assertEqual(payload["results"][0]["guid"], "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa")


if __name__ == "__main__":
    unittest.main()
