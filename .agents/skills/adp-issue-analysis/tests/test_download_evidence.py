"""Offline, no workflow credentials or network."""
import contextlib
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/download_evidence.py"
SPEC = importlib.util.spec_from_file_location("download_evidence", SCRIPT)
dl = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(dl)


def response(data, status=200):
    body = io.BytesIO(data)
    body.status = status
    return body


class Evidence(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.args = ["--app-id", "41", "--output-dir", str(self.folder), "--file-name", "BuildSVT.log"]
        self.files = [dict(id=3, fullName="BuildSVT.log", size=3),
                      dict(id=4, fullName="a.manifest", size=2)]
        self.detail = dict(id=41, projectKey="t3", files=self.files)
        self.link = dict(url="https://objects.example/path?secret=signature")
        self.enterContext(patch.object(dl.adp, "token", return_value="test-secret"))
        self.api = self.enterContext(patch.object(dl.adp, "get_payload"))
        self.http = self.enterContext(patch.object(dl, "HTTPSConnection"))
        self.enterContext(patch("socket.create_connection", side_effect=AssertionError("no network")))

    def run_cli(self, *args, code=1):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(dl.main(self.args + list(args)), code)
        for token in ("secret", "signature", "objects.example"):
            self.assertNotIn(token, out.getvalue())
        return json.loads(out.getvalue())

    def test_batch_uses_exact_ids_and_no_api_headers_on_object_request(self):
        self.api.side_effect = [self.detail, self.link, self.link]
        self.http.return_value.getresponse.side_effect = [response(b"abc"), response(b"de")]
        result = self.run_cli("--file-name", "a.manifest", code=0)
        base = dl.adp.APPS + "/41"
        self.assertEqual([c.args[0] for c in self.api.call_args_list],
                         [base, base + "/file-objects/3/url", base + "/file-objects/4/url"])
        for call in self.http.return_value.request.call_args_list:
            self.assertEqual(call.args, ("GET", "/path?secret=signature"))
            self.assertFalse(call.kwargs)
        for item, data in zip(result["files"], (b"abc", b"de"), strict=True):
            self.assertEqual(Path(item["path"]).read_bytes(), data)
            self.assertEqual(item["sha256"], hashlib.sha256(data).hexdigest())
        self.assertEqual(self.http.return_value.close.call_count, 2)

    def test_preflight_rejects_deleted_or_occupied_target_before_link_request(self):
        self.api.return_value = self.detail
        self.files[1]["isDeleted"] = True
        self.assertEqual(self.run_cli("--file-name", "a.manifest")["status"], "not_found")
        self.files[1]["isDeleted"] = False
        (self.folder / "a.manifest").write_bytes(b"old")
        self.assertEqual(self.run_cli("--file-name", "a.manifest")["status"], "conflict")
        self.assertEqual((self.folder / "a.manifest").read_bytes(), b"old")
        self.assertEqual(self.api.call_count, 2)
        self.http.assert_not_called()

    def test_duplicate_names_require_file_id(self):
        self.files.append(dict(self.files[0], id=5))
        self.api.side_effect = [self.detail, self.detail, self.detail, self.link]
        self.assertEqual(self.run_cli()["status"], "ambiguous")
        self.assertEqual(self.run_cli("--file-id", "4")["status"], "not_found")
        self.http.return_value.getresponse.return_value = response(b"abc")
        self.assertEqual(self.run_cli("--file-id", "5", code=0)["files"][0]["id"], 5)

    def test_invalid_inputs_do_not_request_metadata(self):
        for name in ("../path.log", "CON.txt", "C:bad.log", "client.zip", "client.apk",
                     "file.exe", "foo.json:bar.log", "BUILDSVT.LOG"):
            with self.subTest(name=name), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                dl.main(self.args + ["--file-name", name])
        self.api.assert_not_called()

    def test_wrong_app_or_project(self):
        for detail in [dict(self.detail, id=12), dict(self.detail, projectKey="other"),
                       dict(self.detail, projectKey=None)]:
            self.api.return_value = detail
            self.run_cli()
        self.assertEqual(self.api.call_count, 3)
        self.http.assert_not_called()

    def test_bad_links_and_redirects(self):
        for url in ("http://objects.example/path", "https://someone@objects.example/path", "not-a-url"):
            self.api.side_effect = [self.detail, dict(url=url)]
            self.assertEqual(self.run_cli()["status"], "tool_error")
        self.http.assert_not_called()
        for code, expected in ((302, "tool_error"), (403, "permission_denied")):
            self.api.side_effect = [self.detail, self.link]
            self.http.return_value.getresponse.return_value = response(b"", code)
            self.assertEqual(self.run_cli()["status"], expected)
        self.assertEqual(self.http.return_value.request.call_count, 2)
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_partial_failure_preserves_only_complete_files(self):
        self.api.side_effect = [self.detail, self.link, self.link]
        self.http.return_value.getresponse.side_effect = [response(b"abc"), response(b"x")]
        result = self.run_cli("--file-name", "a.manifest")
        self.assertFalse(result["ok"])
        self.assertEqual([f["id"] for f in result["files"]], [3])
        self.assertEqual(list(self.folder.iterdir()), [self.folder / "BuildSVT.log"])

    def test_overlong_and_interrupted_download_cleanup(self):
        for fail in (False, True):
            self.api.side_effect = [self.detail, self.link]
            stream = response(b"abcd")
            if fail:
                stream.read = lambda n: (_ for _ in ()).throw(OSError("secret"))
            self.http.return_value.getresponse.return_value = stream
            self.assertEqual(self.run_cli()["status"], "tool_error")
            self.assertEqual(list(self.folder.iterdir()), [])
