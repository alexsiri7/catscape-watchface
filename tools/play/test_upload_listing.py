"""Unit tests for the LISTING_LANGUAGE check in upload_listing.py (run: python3 -m unittest discover -s tools/play).

The Play API client is stubbed, so these run without google-api-python-client or credentials.
"""

import importlib.util
import os
import pathlib
import sys
import types
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
METADATA = HERE.parents[1] / "fastlane" / "metadata" / "android"


def load(language):
    """Imports upload_listing.py with LISTING_LANGUAGE set (None: unset) and returns the module."""
    http = types.ModuleType("googleapiclient.http")
    http.MediaFileUpload = object
    play_api = types.ModuleType("_play_api")
    play_api.build_service = play_api.command_text = play_api.open_edit = None
    stubs = {"googleapiclient": types.ModuleType("googleapiclient"), "googleapiclient.http": http,
             "_play_api": play_api}
    env = {k: v for k, v in os.environ.items() if k != "LISTING_LANGUAGE"}
    if language is not None:
        env["LISTING_LANGUAGE"] = language
    spec = importlib.util.spec_from_file_location("upload_listing", HERE / "upload_listing.py")
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules, stubs), mock.patch.dict(os.environ, env, clear=True):
        spec.loader.exec_module(module)
    return module


class ListingLanguage(unittest.TestCase):
    def test_default_and_language_codes_resolve_inside_metadata(self):
        for language, folder in ((None, "en-GB"), ("", "en-GB"), ("en-GB", "en-GB"), ("fr", "fr"),
                                 ("zh-Hans", "zh-Hans"), ("es-419", "es-419")):
            with self.subTest(language=language):
                self.assertEqual(load(language).BASE, METADATA / folder)

    def test_paths_and_non_codes_are_rejected_before_any_path_is_built(self):
        for language in ("../../../../tmp/x", "..", "/tmp", "en-GB/../..", "en-GB/x", "en-G.B", "en-GB\n",
                         "en_GB", "EN-GB"):
            with self.subTest(language=language):
                with self.assertRaises(SystemExit) as raised:
                    load(language)
                self.assertIn("is not a language code", str(raised.exception.code))


if __name__ == "__main__":
    unittest.main()
