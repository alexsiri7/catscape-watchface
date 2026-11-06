#!/usr/bin/env python3
"""Copies the Play listing art written by render.mjs (out/store/) into fastlane/metadata/android/en-GB/images/.

Play wants listing images as 24-bit PNG without alpha, and a canvas always encodes RGBA, so every image is
flattened onto black (they are all fully opaque already, so no pixel changes).

Usage: python3 make_store.py   (after node render.mjs)
"""
import pathlib

from PIL import Image

HERE = pathlib.Path(__file__).resolve().parent
SRC = HERE / "out" / "store"
DST = HERE.parent.parent / "fastlane" / "metadata" / "android" / "en-GB" / "images"

EXPECT = {"icon.png": (512, 512), "featureGraphic.png": (1024, 500)}


def flatten(src: pathlib.Path, dst: pathlib.Path, size=None) -> None:
    img = Image.open(src).convert("RGBA")
    if img.getextrema()[3][0] != 255:
        raise SystemExit(f"{src.name} has transparent pixels")
    if size and img.size != size:
        raise SystemExit(f"{src.name} is {img.size}, expected {size}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    out = Image.new("RGB", img.size, (0, 0, 0))
    out.paste(img, mask=img.getchannel("A"))
    out.save(dst, optimize=True)
    print(f"{dst.relative_to(DST.parent.parent.parent.parent.parent)}: {out.size[0]}x{out.size[1]} RGB")


def main():
    flatten(SRC / "icon.png", DST / "icon.png", EXPECT["icon.png"])
    flatten(SRC / "feature_graphic.png", DST / "featureGraphic.png", EXPECT["featureGraphic.png"])
    shots = DST / "wearScreenshots"
    for old in shots.glob("*.png"):
        old.unlink()
    for i, f in enumerate(sorted(SRC.glob("wear_*.png")), 1):
        w, h = Image.open(f).size
        if w != h or w < 384:
            raise SystemExit(f"{f.name} is {w}x{h}; Wear screenshots must be square and at least 384 px")
        flatten(f, shots / f"{i}.png")


if __name__ == "__main__":
    main()
