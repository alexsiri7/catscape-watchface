"""Unit tests for the workflow-command escaping in _play_api.py, preflight.py and upload_listing.py (run: python3 -m
unittest discover -s tools/play).

The Play API client is stubbed, so these run without google-api-python-client or credentials.
"""

import contextlib
import importlib.util
import io
import os
import pathlib
import sys
import tempfile
import types
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
HOSTILE = "track 'x%0A::add-mask::y' 100%\r\n::stop-commands::token\n"
ESCAPED = "track 'x%250A::add-mask::y' 100%25%0D%0A::stop-commands::token%0A"


class FakeHttpError(Exception):
    def __init__(self, status):
        super().__init__(f"HTTP {status}")
        self.resp = types.SimpleNamespace(status=status)


def load_script(name, stubs):
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules, stubs):
        spec.loader.exec_module(module)
    return module


def load_play_api():
    errors = types.ModuleType("googleapiclient.errors")
    errors.HttpError = FakeHttpError
    oauth2 = types.ModuleType("google.oauth2")
    oauth2.service_account = None
    discovery = types.ModuleType("googleapiclient.discovery")
    discovery.build = None
    return load_script("_play_api", {"google": types.ModuleType("google"), "google.oauth2": oauth2,
                                     "googleapiclient": types.ModuleType("googleapiclient"),
                                     "googleapiclient.discovery": discovery, "googleapiclient.errors": errors})


class WorkflowCommands(unittest.TestCase):
    def setUp(self):
        self.play_api = load_play_api()
        errors = types.ModuleType("googleapiclient.errors")
        errors.HttpError = FakeHttpError
        self.preflight = load_script("preflight", {"googleapiclient": types.ModuleType("googleapiclient"),
                                                   "googleapiclient.errors": errors, "_play_api": self.play_api})
        http = types.ModuleType("googleapiclient.http")
        http.MediaFileUpload = mock.MagicMock()
        env = {k: v for k, v in os.environ.items() if k != "LISTING_LANGUAGE"}
        with mock.patch.dict(os.environ, env, clear=True):
            self.upload_listing = load_script("upload_listing", {
                "googleapiclient": types.ModuleType("googleapiclient"), "googleapiclient.http": http,
                "_play_api": self.play_api})

    def main_output(self, module, svc, *, env=None, open_edit=None, expect_exit=False):
        out = io.StringIO()
        if env is None:
            env = {"PLAY_SERVICE_ACCOUNT_JSON": "{}"}
        if isinstance(open_edit, BaseException):
            open_edit_patch = mock.patch.object(module, "open_edit", side_effect=open_edit)
        else:
            open_edit_patch = mock.patch.object(module, "open_edit",
                                                return_value=open_edit if open_edit is not None else {"id": "edit1"})
        with mock.patch.object(module, "build_service", return_value=svc), open_edit_patch, \
                mock.patch.dict(os.environ, env), contextlib.redirect_stdout(out):
            if expect_exit:
                with self.assertRaises(SystemExit) as raised:
                    module.main()
                self.assertEqual(raised.exception.code, 1)
            else:
                module.main()
        return out.getvalue().splitlines()

    def failure_output(self, fail, msg):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as raised:
            fail(msg)
        self.assertEqual(raised.exception.code, 1)
        return out.getvalue()

    def test_command_text_encodes_percent_and_line_breaks(self):
        self.assertEqual(self.play_api.command_text("a%0A\r\nb"), "a%250A%0D%0Ab")
        self.assertEqual(self.play_api.command_text("plain message (HTTP 403)."), "plain message (HTTP 403).")

    def test_default_fail_prints_one_error_line(self):
        self.assertEqual(self.failure_output(self.play_api._default_fail, HOSTILE),
                         f"::error::{ESCAPED}\n")

    def test_preflight_fail_prints_one_error_line_and_one_summary_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "summary.md"
            with mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(path)}):
                out = self.failure_output(self.preflight.fail, HOSTILE)
            self.assertEqual(out, f"::error title=Play upload not possible::{ESCAPED}\n")
            self.assertEqual(path.read_text(), "**Play upload failed:** track 'x%0A::add-mask::y' 100%  "
                                               "::stop-commands::token \n")

    def test_preflight_main_escapes_play_track_names(self):
        svc = mock.MagicMock()
        svc.edits().tracks().list().execute.return_value = {"tracks": [{"track": HOSTILE}]}
        with mock.patch.object(self.preflight, "TRACK", HOSTILE):
            lines = self.main_output(self.preflight, svc)
        self.assertEqual(lines, [f"Play API OK for {self.preflight.PKG}; tracks: {ESCAPED}"])

    def test_upload_listing_main_escapes_play_default_language(self):
        svc = mock.MagicMock()
        svc.edits().details().get().execute.return_value = {"defaultLanguage": HOSTILE}
        lines = self.main_output(self.upload_listing, svc)
        self.assertEqual(lines[:2], [f"Edit edit1; app default language {ESCAPED}; uploading listing for en-GB",
                                     f"::warning::The app's default language is {ESCAPED}, not en-GB; this adds or "
                                     "updates a en-GB translation."])

    def test_preflight_main_fails_when_track_is_missing(self):
        with self.subTest("track not in this app's tracks"):
            svc = mock.MagicMock()
            svc.edits().tracks().list().execute.return_value = {"tracks": [{"track": "wear:beta"}]}
            with mock.patch.object(self.preflight, "TRACK", "wear:internal"):
                lines = self.main_output(self.preflight, svc, expect_exit=True)
            self.assertEqual(len(lines), 2)
            self.assertEqual(lines[0], f"Play API OK for {self.preflight.PKG}; tracks: wear:beta")
            self.assertTrue(lines[1].startswith(
                "::error title=Play upload not possible::track 'wear:internal' is not one of this app's "
                "tracks (wear:beta)."))

        with self.subTest("app has no tracks at all"):
            svc = mock.MagicMock()
            svc.edits().tracks().list().execute.return_value = {}
            with mock.patch.object(self.preflight, "TRACK", "wear:internal"):
                lines = self.main_output(self.preflight, svc, expect_exit=True)
            self.assertTrue(lines[0].endswith("tracks: (none)"))
            self.assertIn("tracks (none)", lines[1])

    def test_preflight_main_fails_fast_on_blank_service_account(self):
        build_service = mock.MagicMock()
        out = io.StringIO()
        with mock.patch.object(self.preflight, "build_service", build_service), \
                mock.patch.dict(os.environ, {"PLAY_SERVICE_ACCOUNT_JSON": "   "}, clear=True), \
                contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as raised:
            self.preflight.main()
        self.assertEqual(raised.exception.code, 1)
        self.assertIn("PLAY_SERVICE_ACCOUNT_JSON is empty", out.getvalue())
        build_service.assert_not_called()

    def test_preflight_main_reports_access_denied_and_reraises_other_errors(self):
        svc = mock.MagicMock()
        for status in (401, 403):
            with self.subTest(status=status):
                lines = self.main_output(self.preflight, svc, open_edit=FakeHttpError(status), expect_exit=True)
                self.assertTrue(any(f"Play refused access to {self.preflight.PKG} (HTTP {status})" in line
                                    for line in lines))

        with self.subTest(status=500):
            out = io.StringIO()
            with contextlib.redirect_stdout(out), self.assertRaises(FakeHttpError):
                self.main_output(self.preflight, svc, open_edit=FakeHttpError(500))
            self.assertEqual(out.getvalue(), "")

    def test_preflight_main_deletes_edit_even_when_check_fails(self):
        with self.subTest("the track check fails"):
            svc = mock.MagicMock()
            svc.edits().tracks().list().execute.return_value = {"tracks": []}
            self.main_output(self.preflight, svc, expect_exit=True)
            svc.edits.return_value.delete.assert_called_once_with(packageName=self.preflight.PKG, editId="edit1")
            svc.edits.return_value.delete.return_value.execute.assert_called_once()

        with self.subTest("listing the tracks raises"):
            svc = mock.MagicMock()
            svc.edits().tracks().list().execute.side_effect = RuntimeError("boom")
            with self.assertRaises(RuntimeError):
                self.main_output(self.preflight, svc)
            svc.edits.return_value.delete.assert_called_once_with(packageName=self.preflight.PKG, editId="edit1")
            svc.edits.return_value.delete.return_value.execute.assert_called_once()

    def test_open_edit_reports_404_and_reraises_other_statuses(self):
        with self.subTest(status=404):
            svc = mock.MagicMock()
            svc.edits().insert().execute.side_effect = FakeHttpError(404)
            fail = mock.MagicMock(side_effect=SystemExit(1))
            with self.assertRaises(SystemExit):
                self.play_api.open_edit(svc, "pkg", "msg", fail=fail)
            fail.assert_called_once_with("msg")

        with self.subTest(status=403):
            svc = mock.MagicMock()
            svc.edits().insert().execute.side_effect = FakeHttpError(403)
            fail = mock.MagicMock(side_effect=SystemExit(1))
            with self.assertRaises(FakeHttpError):
                self.play_api.open_edit(svc, "pkg", "msg", fail=fail)
            fail.assert_not_called()

        with self.subTest(status="success"):
            svc = mock.MagicMock()
            svc.edits().insert().execute.return_value = {"id": "e9"}
            fail = mock.MagicMock(side_effect=SystemExit(1))
            result = self.play_api.open_edit(svc, "pkg", "msg", fail=fail)
            self.assertEqual(result, {"id": "e9"})
            svc.edits().insert.assert_called_with(packageName="pkg", body={})

    def test_upload_listing_main_rejects_text_over_play_limits(self):
        valid = {"title.txt": "Title", "short_description.txt": "Short description",
                 "full_description.txt": "Full description"}
        cases = [("title.txt", "title", 30), ("short_description.txt", "shortDescription", 80),
                 ("full_description.txt", "fullDescription", 4000)]
        for file, key, limit in cases:
            with self.subTest(file=file):
                with tempfile.TemporaryDirectory() as tmp:
                    base = pathlib.Path(tmp)
                    for name, content in valid.items():
                        (base / name).write_text(content)
                    (base / file).write_text("x" * (limit + 1))
                    build_service = mock.MagicMock()
                    with mock.patch.object(self.upload_listing, "BASE", base), \
                            mock.patch.object(self.upload_listing, "build_service", build_service), \
                            self.assertRaises(SystemExit) as raised:
                        self.upload_listing.main()
                    self.assertEqual(raised.exception.code, f"{key} is {limit + 1} characters; Play allows {limit}")
                    build_service.assert_not_called()


if __name__ == "__main__":
    unittest.main()
