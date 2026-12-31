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


def load_script(name, stubs):
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules, stubs):
        spec.loader.exec_module(module)
    return module


def load_play_api():
    errors = types.ModuleType("googleapiclient.errors")
    errors.HttpError = Exception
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
        errors.HttpError = Exception
        self.preflight = load_script("preflight", {"googleapiclient": types.ModuleType("googleapiclient"),
                                                   "googleapiclient.errors": errors, "_play_api": self.play_api})
        http = types.ModuleType("googleapiclient.http")
        http.MediaFileUpload = mock.MagicMock()
        env = {k: v for k, v in os.environ.items() if k != "LISTING_LANGUAGE"}
        with mock.patch.dict(os.environ, env, clear=True):
            self.upload_listing = load_script("upload_listing", {
                "googleapiclient": types.ModuleType("googleapiclient"), "googleapiclient.http": http,
                "_play_api": self.play_api})

    def main_output(self, module, svc):
        out = io.StringIO()
        with mock.patch.object(module, "build_service", return_value=svc), \
                mock.patch.object(module, "open_edit", return_value={"id": "edit1"}), \
                mock.patch.dict(os.environ, {"PLAY_SERVICE_ACCOUNT_JSON": "{}", "GITHUB_STEP_SUMMARY": ""}), \
                contextlib.redirect_stdout(out):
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


if __name__ == "__main__":
    unittest.main()
