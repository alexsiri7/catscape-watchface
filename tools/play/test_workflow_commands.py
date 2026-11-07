"""Unit tests for the workflow-command escaping in _play_api.py and preflight.py (run: python3 -m unittest discover
-s tools/play).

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


def load(name, stubs):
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
    return load("_play_api", {"google": types.ModuleType("google"), "google.oauth2": oauth2,
                              "googleapiclient": types.ModuleType("googleapiclient"),
                              "googleapiclient.discovery": discovery, "googleapiclient.errors": errors})


class WorkflowCommands(unittest.TestCase):
    def setUp(self):
        self.play_api = load_play_api()
        errors = types.ModuleType("googleapiclient.errors")
        errors.HttpError = Exception
        self.preflight = load("preflight", {"googleapiclient": types.ModuleType("googleapiclient"),
                                            "googleapiclient.errors": errors, "_play_api": self.play_api})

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
                         "::error::track 'x%250A::add-mask::y' 100%25%0D%0A::stop-commands::token%0A\n")

    def test_preflight_fail_prints_one_error_line_and_one_summary_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "summary.md"
            with mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(path)}):
                out = self.failure_output(self.preflight.fail, HOSTILE)
            self.assertEqual(out, "::error title=Play upload not possible::"
                                  "track 'x%250A::add-mask::y' 100%25%0D%0A::stop-commands::token%0A\n")
            self.assertEqual(path.read_text(), "**Play upload failed:** track 'x%0A::add-mask::y' 100% "
                                               "::stop-commands::token \n")


if __name__ == "__main__":
    unittest.main()
