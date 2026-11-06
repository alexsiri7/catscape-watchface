#!/usr/bin/env python3
"""Packs the frames written by render.mjs into animated WebPs in res/drawable-nodpi.

Usage: python3 make_webp.py   (after node render.mjs)
"""
import json
import pathlib

from PIL import Image

HERE = pathlib.Path(__file__).resolve().parent
FRAMES = HERE / "out" / "frames"
RES = HERE.parent.parent / "watchface" / "src" / "main" / "res" / "drawable-nodpi"

# Idle Lyra loops forever; moments play once per trigger (the AnimationController also says so).
LOOP_FOREVER = {"lyra_idle", "lyra_sleep", "lyra_loaf"} | {f"wx_{k}" for k in ("rain", "heavyrain", "snow", "heavysnow", "sleet", "bolt")}
# Lossless keeps the pixel art exact and is still small for these mostly-transparent frames;
# fall back to high-quality lossy only if a sequence would exceed the ~1 MB budget.
BUDGET = 1_000_000

def main():
    for d in sorted(p for p in FRAMES.iterdir() if p.is_dir()):
        meta = json.loads((d / "meta.json").read_text())
        imgs = [Image.open(f).convert("RGBA") for f in sorted(d.glob("*.png"))]
        out = RES / f"{d.name}.webp"
        opts = dict(save_all=True, append_images=imgs[1:], duration=meta["durations"],
                    loop=0 if d.name in LOOP_FOREVER else 1, minimize_size=True, method=6)
        # A fully transparent frame (the lightning's dark gaps) encoded at method 6 is something the
        # memory-footprint evaluator's WebP decoder (TwelveMonkeys) can't read (EOFException), so such
        # sequences use method 4. They are tiny either way.
        if any(im.getextrema()[3][1] == 0 for im in imgs):
            opts.update(method=4)
        imgs[0].save(out, lossless=True, quality=100, **opts)
        mode = "lossless"
        if out.stat().st_size > BUDGET:
            imgs[0].save(out, lossless=False, quality=88, alpha_quality=90, **opts)
            mode = "lossy q88"
        print(f"{out.name}: {len(imgs)} frames, {sum(meta['durations'])} ms, {out.stat().st_size/1024:.0f} KiB ({mode})")


if __name__ == "__main__":
    main()
