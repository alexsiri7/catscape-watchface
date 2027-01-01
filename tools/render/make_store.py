#!/usr/bin/env python3
"""Copies the Play listing art written by render.mjs (out/store/) into fastlane/metadata/android/en-GB/images/.

Play wants listing images as 24-bit PNG without alpha, and a canvas always encodes RGBA, so every image is
flattened onto black (they are all fully opaque already, so no pixel changes).

Usage: python3 make_store.py   (after node render.mjs)
"""
import pathlib

from PIL import Image

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent.parent
SRC = HERE / "out" / "store"
DST = ROOT / "fastlane" / "metadata" / "android" / "en-GB" / "images"

EXPECT = {"icon.png": (512, 512), "featureGraphic.png": (1024, 500)}
MIN_WEAR_PX = 384


def flatten(src: pathlib.Path, size=None, *, min_square=None) -> Image.Image:
    with Image.open(src) as opened:
        img = opened.convert("RGBA")
    if min_square is not None:
        w, h = img.size
        if w != h or w < min_square:
            raise SystemExit(f"{src.name} is {w}x{h}; Wear screenshots must be square and at least {min_square} px")
    if img.getextrema()[3][0] != 255:
        raise SystemExit(f"{src.name} has transparent pixels")
    if size and img.size != size:
        raise SystemExit(f"{src.name} is {img.size}, expected {size}")
    out = Image.new("RGB", img.size, (0, 0, 0))
    out.paste(img, mask=img.getchannel("A"))
    return out


def save(img: Image.Image, dst: pathlib.Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    img.save(dst, optimize=True)
    label = dst.relative_to(ROOT) if dst.is_relative_to(ROOT) else dst
    print(f"{label}: {img.size[0]}x{img.size[1]} RGB")


def main():
    icon = flatten(SRC / "icon.png", EXPECT["icon.png"])
    feature = flatten(SRC / "feature_graphic.png", EXPECT["featureGraphic.png"])
    wear_files = sorted(SRC.glob("wear_*.png"))
    if not wear_files:
        raise SystemExit(f"No Wear screenshots found matching {SRC / 'wear_*.png'}")
    wear_shots = [flatten(f, min_square=MIN_WEAR_PX) for f in wear_files]

    save(icon, DST / "icon.png")
    save(feature, DST / "featureGraphic.png")
    shots = DST / "wearScreenshots"
    for old in shots.glob("*.png"):
        old.unlink()
    for i, img in enumerate(wear_shots, 1):
        save(img, shots / f"{i}.png")


if __name__ == "__main__":
    main()
