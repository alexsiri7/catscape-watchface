"""Unit tests for make_store.py (run: python3 -m unittest discover -s tools/render)."""

import contextlib
import io
import pathlib
import tempfile
import unittest
from unittest import mock

from PIL import Image

import make_store


def write_png(path: pathlib.Path, size: tuple[int, int], color: tuple[int, ...], mode: str = "RGBA") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new(mode, size, color).save(path)


class MakeStore(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = pathlib.Path(tmp.name)
        self.src = root / "out" / "store"
        self.dst = root / "images"
        self.shots = self.dst / "wearScreenshots"

        write_png(self.src / "icon.png", (512, 512), (10, 20, 30, 255))
        write_png(self.src / "feature_graphic.png", (1024, 500), (40, 50, 60, 255))

        self.existing = {}
        for i, color in ((1, (1, 2, 3)), (2, (4, 5, 6)), (3, (7, 8, 9))):
            p = self.shots / f"{i}.png"
            write_png(p, (384, 384), color, mode="RGB")
            self.existing[p.name] = p.read_bytes()

    def run_main(self) -> None:
        with mock.patch.object(make_store, "ROOT", self.dst.parent), \
                mock.patch.object(make_store, "SRC", self.src), \
                mock.patch.object(make_store, "DST", self.dst), \
                contextlib.redirect_stdout(io.StringIO()):
            make_store.main()

    def snapshot_shots(self) -> dict[str, bytes]:
        return {p.name: p.read_bytes() for p in sorted(self.shots.glob("*.png"))}

    def test_no_wear_screenshots_exits_nonzero_and_leaves_existing_untouched(self):
        with self.assertRaises(SystemExit) as raised:
            self.run_main()
        self.assertIsInstance(raised.exception.code, str)
        self.assertEqual(self.snapshot_shots(), self.existing)

    def test_invalid_wear_screenshot_exits_nonzero_and_leaves_existing_untouched(self):
        cases = (
            ("non_square", (400, 384), (10, 20, 30, 255)),
            ("too_small", (383, 383), (10, 20, 30, 255)),
            ("transparent", (384, 384), (10, 20, 30, 254)),
        )
        for name, size, color in cases:
            with self.subTest(case=name):
                for p in self.src.glob("wear_*.png"):
                    p.unlink()
                write_png(self.src / "wear_1_ok.png", (384, 384), (90, 91, 92, 255))
                write_png(self.src / "wear_2_bad.png", size, color)
                with self.assertRaises(SystemExit) as raised:
                    self.run_main()
                self.assertIsInstance(raised.exception.code, str)
                self.assertEqual(self.snapshot_shots(), self.existing)

    def test_valid_wear_screenshots_replace_folder_numbered_from_one(self):
        write_png(self.src / "wear_1_first.png", (384, 384), (11, 22, 33, 255))
        write_png(self.src / "wear_2_second.png", (426, 426), (44, 55, 66, 255))
        self.run_main()

        with Image.open(self.dst / "icon.png") as icon, Image.open(self.dst / "featureGraphic.png") as feature:
            self.assertEqual((icon.mode, icon.size), ("RGB", (512, 512)))
            self.assertEqual((feature.mode, feature.size), ("RGB", (1024, 500)))

        names = sorted(p.name for p in self.shots.glob("*.png"))
        self.assertEqual(names, ["1.png", "2.png"])
        with Image.open(self.shots / "1.png") as first, Image.open(self.shots / "2.png") as second:
            self.assertEqual((first.mode, first.size, first.getpixel((0, 0))), ("RGB", (384, 384), (11, 22, 33)))
            self.assertEqual((second.mode, second.size, second.getpixel((0, 0))), ("RGB", (426, 426), (44, 55, 66)))


if __name__ == "__main__":
    unittest.main()
