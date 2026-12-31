"""Unit tests for preflight.py's checks against Play (run: python3 -m unittest discover -s tools/play).

The Play API client is stubbed, so these run without google-api-python-client or credentials.
"""

import contextlib
import io
import os
import types
import unittest
from unittest import mock

from test_workflow_commands import load_play_api, load_script


class PlayError(Exception):
    def __init__(self, status):
        super().__init__(f"HTTP {status}")
        self.resp = types.SimpleNamespace(status=status)


class FakePlay:
    def __init__(self, tracks=(), insert_error=None, list_error=None):
        self.names, self.insert_error, self.list_error = tracks, insert_error, list_error
        self.open_edits = set()

    def edits(self):
        return self
    tracks = edits

    def insert(self, **kw):
        def run():
            if self.insert_error:
                raise self.insert_error
            self.open_edits.add("edit1")
            return {"id": "edit1"}
        return types.SimpleNamespace(execute=run)

    def list(self, **kw):
        def run():
            if self.list_error:
                raise self.list_error
            return {"tracks": [{"track": t} for t in self.names]}
        return types.SimpleNamespace(execute=run)

    def delete(self, editId, **kw):
        return types.SimpleNamespace(execute=lambda: self.open_edits.remove(editId))


class Preflight(unittest.TestCase):
    def setUp(self):
        errors = types.ModuleType("googleapiclient.errors")
        errors.HttpError = Exception
        self.preflight = load_script("preflight", {
            "googleapiclient": types.ModuleType("googleapiclient"),
            "googleapiclient.errors": errors, "_play_api": load_play_api()})

    def run_main(self, play, expected):
        """Runs main(), which must raise `expected`; returns (exception, stdout)."""
        out = io.StringIO()
        env = {"PLAY_SERVICE_ACCOUNT_JSON": "{}", "GITHUB_STEP_SUMMARY": ""}
        with mock.patch.object(self.preflight, "build_service", return_value=play), \
                mock.patch.object(self.preflight, "TRACK", "wear:internal"), \
                mock.patch.dict(os.environ, env), contextlib.redirect_stdout(out), \
                self.assertRaises(expected) as raised:
            self.preflight.main()
        return raised.exception, out.getvalue()

    def test_play_refusals_are_explained_and_other_errors_propagate(self):
        for status, texts in ((404, ["was not found"]), (401, ["Play refused access", "HTTP 401"]),
                              (403, ["Play refused access", "HTTP 403"])):
            with self.subTest(status=status):
                exit_, out = self.run_main(FakePlay(insert_error=PlayError(status)), SystemExit)
                self.assertEqual(exit_.code, 1)
                self.assertTrue(out.startswith("::error title=Play upload not possible::"), out)
                for text in texts:
                    self.assertIn(text, out)
        with self.subTest(status=500):
            err = PlayError(500)
            raised, out = self.run_main(FakePlay(insert_error=err), PlayError)
            self.assertIs(raised, err)
            self.assertEqual(out, "")

    def test_a_missing_track_fails_and_names_the_available_ones(self):
        play = FakePlay(tracks=["wear:beta", "production"])
        exit_, out = self.run_main(play, SystemExit)
        self.assertEqual(exit_.code, 1)
        self.assertIn("track 'wear:internal' is not one of this app's tracks (wear:beta, production)", out)
        self.assertEqual(play.open_edits, set())

    def test_the_edit_is_deleted_when_listing_tracks_fails(self):
        play = FakePlay(list_error=PlayError(500))
        self.run_main(play, PlayError)
        self.assertEqual(play.open_edits, set())


if __name__ == "__main__":
    unittest.main()
