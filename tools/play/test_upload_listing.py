"""Unit tests for the LISTING_LANGUAGE check and the upload in upload_listing.py (run: python3 -m unittest discover -s tools/play).

The Play API client is stubbed, so these run without google-api-python-client or credentials.
"""

import contextlib
import io
import os
import pathlib
import tempfile
import types
import unittest
from unittest import mock

from test_workflow_commands import load_script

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
    with mock.patch.dict(os.environ, env, clear=True):
        return load_script("upload_listing", stubs)


class Request:
    def __init__(self, run):
        self.execute = run


class FakePlay:
    """An edit on a listing that already has one image of each kind; commit() records what would go live."""
    def __init__(self, fail_upload=None):
        self.images_now = {k: ["old.png"] for k in ("icon", "featureGraphic", "wearScreenshots")}
        self.listing, self.committed, self.fail_upload = None, None, fail_upload
        self.edit_opened = False

    def edits(self):
        return self
    details = listings = images = edits

    def get(self, **kw):
        return Request(lambda: {"defaultLanguage": "en-GB"})

    def update(self, body, **kw):
        return Request(lambda: setattr(self, "listing", body))

    def deleteall(self, imageType, **kw):
        return Request(lambda: self.images_now.update({imageType: []}))

    def upload(self, imageType, media_body, **kw):
        def run():
            name = pathlib.Path(media_body).name
            if name == self.fail_upload:
                raise OSError("upload failed")
            self.images_now[imageType].append(name)
        return Request(run)

    def commit(self, **kw):
        return Request(lambda: setattr(self, "committed", (self.listing, self.images_now)))


class ListingUpload(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = pathlib.Path(tmp.name)
        shots = self.base / "images" / "wearScreenshots"
        shots.mkdir(parents=True)
        for p in (self.base / "images" / "icon.png", self.base / "images" / "featureGraphic.png",
                  shots / "1.png", shots / "2.png", shots / "10.png"):
            p.write_bytes(b"png")
        self.write(title="Title\n", short_description="Short\n", full_description="Full\n")

    def write(self, **texts):
        for name, value in texts.items():
            (self.base / f"{name}.txt").write_text(value)

    def upload(self, play):
        module = load("en-GB")
        module.BASE, module.IMAGES = self.base, self.base / "images"
        module.build_service = lambda raw: play

        def open_edit(svc, pkg, message):
            play.edit_opened = True
            return {"id": "edit1"}

        module.open_edit = open_edit
        module.command_text = str
        module.MediaFileUpload = lambda path, mimetype: path
        with mock.patch.dict(os.environ, {"PLAY_SERVICE_ACCOUNT_JSON": "{}"}), \
                contextlib.redirect_stdout(io.StringIO()):
            module.main()

    def test_text_over_plays_limit_stops_before_anything_changes(self):
        for name, key, limit in (("title", "title", 30), ("short_description", "shortDescription", 80),
                                 ("full_description", "fullDescription", 4000)):
            with self.subTest(key=key):
                self.write(title="Title\n", short_description="Short\n", full_description="Full\n")
                self.write(**{name: "x" * (limit + 1)})
                play = FakePlay()
                with self.assertRaises(SystemExit) as raised:
                    self.upload(play)
                self.assertEqual(raised.exception.code, f"{key} is {limit + 1} characters; Play allows {limit}")
                self.assertIsNone(play.listing)
                self.assertIsNone(play.committed)
                self.assertEqual(play.images_now,
                                 {k: ["old.png"] for k in ("icon", "featureGraphic", "wearScreenshots")})

                self.write(**{name: "x" * limit})
                play = FakePlay()
                self.upload(play)
                self.assertIsNotNone(play.committed)

    def test_the_listing_is_replaced_with_screenshots_in_numeric_order(self):
        play = FakePlay()
        self.upload(play)
        listing, images = play.committed
        self.assertEqual(listing, {"language": "en-GB", "title": "Title", "shortDescription": "Short",
                                   "fullDescription": "Full"})
        self.assertEqual(images, {"icon": ["icon.png"], "featureGraphic": ["featureGraphic.png"],
                                  "wearScreenshots": ["1.png", "2.png", "10.png"]})

    def test_a_failed_image_upload_commits_nothing(self):
        play = FakePlay(fail_upload="2.png")
        with self.assertRaises(OSError):
            self.upload(play)
        self.assertIsNone(play.committed)

    def test_missing_screenshots_stop_before_opening_an_edit(self):
        shots_dir = self.base / "images" / "wearScreenshots"
        for case, remove_dir in (("empty", False), ("missing", True)):
            with self.subTest(case=case):
                for p in shots_dir.glob("*.png"):
                    p.unlink()
                if remove_dir:
                    shots_dir.rmdir()
                play = FakePlay()
                with self.assertRaises(SystemExit) as raised:
                    self.upload(play)
                self.assertIsInstance(raised.exception.code, str)
                self.assertIn("wearScreenshots", raised.exception.code)
                self.assertFalse(play.edit_opened)
                self.assertIsNone(play.listing)
                self.assertIsNone(play.committed)
                self.assertEqual(play.images_now,
                                 {k: ["old.png"] for k in ("icon", "featureGraphic", "wearScreenshots")})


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
