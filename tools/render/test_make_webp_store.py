"""Unit tests for the Play listing art flattening and WebP packing in make_store.py / make_webp.py
(run: python3 -m unittest discover -s tools/render).
"""
import contextlib
import io
import json
import pathlib
import tempfile
import unittest
from unittest import mock

import make_store
import make_webp
from PIL import Image


def rgba(size, color=(0, 0, 0, 255)):
    return Image.new("RGBA", size, color)


class Flatten(unittest.TestCase):
    def test_flatten_rejects_transparency_and_wrong_size_and_writes_rgb(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            dst = root / "fastlane" / "metadata" / "android" / "en-GB" / "images"
            src = root / "src"
            src.mkdir()
            out = io.StringIO()
            with mock.patch.object(make_store, "DST", dst), mock.patch.object(make_store, "SRC", src), \
                    contextlib.redirect_stdout(out):
                with self.subTest("opaque image is flattened to RGB"):
                    img = rgba((4, 4))
                    img.putpixel((1, 1), (255, 0, 0, 255))
                    img.save(src / "opaque.png")
                    make_store.flatten(src / "opaque.png", dst / "icon.png")
                    saved = Image.open(dst / "icon.png")
                    self.assertEqual(saved.mode, "RGB")
                    self.assertEqual(saved.size, (4, 4))
                    self.assertEqual(saved.getpixel((1, 1)), (255, 0, 0))

                with self.subTest("transparent pixel is rejected"):
                    img = rgba((4, 4))
                    img.putpixel((1, 1), (255, 0, 0, 255))
                    img.putpixel((0, 0), (0, 0, 0, 0))
                    img.save(src / "transparent.png")
                    with self.assertRaises(SystemExit) as raised:
                        make_store.flatten(src / "transparent.png", dst / "icon2.png")
                    self.assertIn("has transparent pixels", str(raised.exception))
                    self.assertFalse((dst / "icon2.png").exists())

                with self.subTest("wrong size is rejected"):
                    img = rgba((4, 4))
                    img.save(src / "small.png")
                    with self.assertRaises(SystemExit) as raised:
                        make_store.flatten(src / "small.png", dst / "icon3.png", size=(512, 512))
                    self.assertIn("expected (512, 512)", str(raised.exception))

                with self.subTest("main rejects a non-square or too-small Wear screenshot"):
                    rgba(make_store.EXPECT["icon.png"]).save(src / "icon.png")
                    rgba(make_store.EXPECT["featureGraphic.png"]).save(src / "feature_graphic.png")
                    rgba((400, 300)).save(src / "wear_1.png")
                    with self.assertRaises(SystemExit) as raised:
                        make_store.main()
                    self.assertIn("must be square and at least 384 px", str(raised.exception))

                    rgba((200, 200)).save(src / "wear_1.png")
                    with self.assertRaises(SystemExit) as raised:
                        make_store.main()
                    self.assertIn("must be square and at least 384 px", str(raised.exception))


def make_frame_dir(frames_root, name, second_transparent=False):
    # Frames must differ from each other: libwebp dedups identical consecutive frames, collapsing n_frames.
    d = frames_root / name
    d.mkdir(parents=True)
    positions = ((2, 2, (10, 20, 30, 255)), (5, 5, (40, 50, 60, 255)))
    for i, (transparent, (x, y, color)) in enumerate(zip((False, second_transparent), positions)):
        img = rgba((8, 8), (0, 0, 0, 0))
        if not transparent:
            img.putpixel((x, y), color)
        img.save(d / f"{i:02d}.png")
    (d / "meta.json").write_text(json.dumps({"durations": [120, 80]}))
    return d


class MakeWebp(unittest.TestCase):
    def test_main_packs_loop_durations_and_falls_back_to_lossy_over_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            frames = pathlib.Path(tmp) / "frames"
            res = pathlib.Path(tmp) / "res"
            frames.mkdir()
            res.mkdir()

            with mock.patch.object(make_webp, "FRAMES", frames), mock.patch.object(make_webp, "RES", res):
                with self.subTest("loop-forever directory packs losslessly"):
                    make_frame_dir(frames, "lyra_idle")
                    out_buf = io.StringIO()
                    with contextlib.redirect_stdout(out_buf):
                        make_webp.main()
                    out = res / "lyra_idle.webp"
                    self.assertTrue(out.exists())
                    img = Image.open(out)
                    self.assertEqual(img.n_frames, 2)
                    self.assertEqual(img.info["loop"], 0)
                    lines = out_buf.getvalue().splitlines()
                    self.assertTrue(any("2 frames, 200 ms" in line and "(lossless)" in line for line in lines))
                    self.assertIn(b"VP8L", out.read_bytes())

                with self.subTest("non-loop-forever directory loops once"):
                    make_frame_dir(frames, "m_day_mew")
                    with contextlib.redirect_stdout(io.StringIO()):
                        make_webp.main()
                    img = Image.open(res / "m_day_mew.webp")
                    self.assertEqual(img.info["loop"], 1)

                with self.subTest("a fully transparent frame still packs and decodes"):
                    make_frame_dir(frames, "wx_bolt", second_transparent=True)
                    with contextlib.redirect_stdout(io.StringIO()):
                        make_webp.main()
                    out = res / "wx_bolt.webp"
                    self.assertTrue(out.exists())
                    self.assertEqual(Image.open(out).n_frames, 2)

                with self.subTest("falls back to lossy when the lossless file is over budget"):
                    with mock.patch.object(make_webp, "BUDGET", 1):
                        out_buf = io.StringIO()
                        with contextlib.redirect_stdout(out_buf):
                            make_webp.main()
                    out = res / "lyra_idle.webp"
                    data = out.read_bytes()
                    self.assertIn("(lossy q88)", out_buf.getvalue())
                    self.assertIn(b"VP8 ", data)
                    self.assertNotIn(b"VP8L", data)


if __name__ == "__main__":
    unittest.main()
