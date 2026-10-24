# Decisions

The structure follows alexsiri7/midnight-manor: resource-only WFF v5 APK, the same Gradle/AGP setup, a CI validator
and memory check, and art rendered from source. The differences are below.

## Target device and format
- **Pixel Watch 5 (`godric_lte`), 426×426, SDK 37**, as adb reports on the real watch. `<WatchFace width="426" height="426">`,
  so one WFF unit is one screen pixel and **no bitmap is ever resampled**. This matters for pixel art: any scaling
  would filter it and blur it. On a different-size screen WFF would scale the whole face, so it is only pixel-exact
  on this watch.
- WFF v5, `minSdk = targetSdk = compileSdk = 37`, package `net.interstellarai.catscape`. Midnight Manor confirmed
  this combination works on this watch.

## Source of the art
- `reference/game.js` and `reference/index.html` are verbatim copies of alexsiri7/catscape `public/` at
  **dba466188210036bf285f9724c03e330a472fb2f** (origin/main, 2026-10-23).
- `tools/render/render.mjs` loads the game page in headless Chromium with the game's own test-hook flag set, so the
  IIFE defines everything and returns before starting its loop. game.js is served with two harness-only edits:
  `const cvs` becomes `let cvs` (so the thought bubble can be laid out against a narrower virtual screen), and one
  line before the test hook exposes the drawing functions on `window.__G`.
- Everything is drawn by the game's own code: `drawSprite` with `CAT`/`CAT_TOP`/`CAT_PAL`, `BIRD1-3`/`BIRD_PAL`,
  `drawNightSky`, `drawRooftops`/`roofYAt`, `drawCat` (meow bubble and paw), and `drawThought` (thought bubble). It is
  drawn at 1× into the game's 320×192 `lo` canvas and scaled up with `imageSmoothingEnabled = false`, exactly as the
  game's `render()` does. The game's text (the "mew" bubble and the thought bubble) is drawn at full resolution,
  also as in the game.
- Fonts: the game's own **Press Start 2P** and **VT323** (OFL, `licenses/`), bundled in `tools/render/fonts/` for
  rendering only. The APK contains no TTF.

## Layout (426 px)
- **Digital.** At ×6 a hand would be a staircase, and the game's UI is all Press Start 2P, so a chunky digital clock
  fits best.
- **Scene scale ×6 everywhere.** The window is 71×71 game pixels and 426 = 71 × 6 exactly. Lyra, the bird, the
  chimney and the moon keep their in-game proportions, and Lyra is 96×54 px.
- The scene is the game's win screen ("Lyra iz out."): `drawNightSky` (bands, stars, moon) translated so the moon
  sits at the top centre, and `drawRooftops(50)` with the chimneyed roof under Lyra at the bottom.
- **Time:** `DigitalClock` / `TimeText format="hh:mm" hourFormat="SYNC_TO_DEVICE"` (the watch's 12/24 h setting).
  The font is a **WFF BitmapFont**: Press Start 2P glyphs rasterised at their native 8 px grid (alpha thresholded,
  no anti-aliasing), with the game's text shadow (60 % black, one font pixel down-right) baked in, then scaled ×7
  (56 px). Colour is the CATSCAPE title orange `#f0a040`. A TTF `Font` would have been anti-aliased.
- **Date:** `PartText` with BitmapFont ×3 (24 px), `UPPER("%s %s %s", DAY_OF_WEEK_S, DAY, MONTH_S)`, e.g.
  `FRI 23 OCT`, in the game's text cream `#f1e7da`. Every glyph is 8k wide, so the centred text always lands on whole
  pixels. Glyphs cover A–Z, 0–9, space and colon only, so a non-English locale with accented day/month names would
  show gaps.
- BitmapFont `size` equals the glyph height, so glyphs are drawn 1:1.

## Lyra idle (`lyra_idle.webp`, ~9 s loop, 156×108 px box)
- **Blink:** the game's own blink (`{k:'o'}` override, 100 ms, i.e. its 6 frames).
- **Breathing:** the game's `CAT_TOP` drawn one game pixel lower over the legs for 0.7 s, three times per loop. The game
  has no breathing animation; this is the smallest possible step at ×6.
- **Tail flick:** two **derived** tail variants of `CAT_TOP` (the tip pixel moved one game pixel). The game has no
  tail animation. These are the only pixels in the face that the game doesn't draw itself.

## Lyra moments (tap + every minute)
- **Battery.** The once-a-minute moment can't run in ambient or wake the display. It lives in the `active` group,
  which a `Variant mode="AMBIENT"` sets to alpha 0. WFF doesn't run animations in ambient, and a watch face has no
  way to wake the screen. So it only plays while the face is already interactive, for at most 4 s a minute.
- One full-dial `PartAnimatedImage` (the tap target) with `AnimatedImages changeDirection="RANDOM"`, `play="TAP
  ON_NEXT_MINUTE"`, played once, hidden before and after. This is the same mechanism as Midnight Manor, and it was
  confirmed on the real watch (see below).
- Frames are 15 fps (every 4th game tick), lossless animated WebP, 1–21 KiB each.
- **Every moment frame repaints the background over Lyra's idle box**, and every moment starts and ends on the idle
  pose at the idle spot (checked pixel-for-pixel by script). So the idle layer, which keeps running underneath,
  never shows through, and nothing pops at the start or end. (If the idle loop is mid-breath or mid-flick when you
  tap, there is a one-frame change to the neutral pose.)
- **Trot (2.9 s):** `CAT.run1/run2`, following the roofline with `drawWin`'s easing. She runs off right past the
  bezel and hops back up onto the roof from the left.
- **Bird (4.0 s):** the bird flies in (`BIRD2/3`), perches (`BIRD1`, with `birdPos`'s little hops), Lyra wiggles
  then pounces (`CAT.jump`), the bird leaves on the game's sill-escape path, and she trots back.
- **Mew (2.0 s):** `drawCat` with `meowT` (the white "mew" bubble) and two `pawT` swipes.
- **Thought (3.0 s):** `drawThought` (cloud bubble, shrinking trail to her head, fade in/out) with one of her in-game
  lines, "Oopsie. Not sorry." The bubble sits over the moon. Moments draw below the time and date, so the trail
  passes behind the digits and the time is never covered.
- **Stretch (2.4 s)** and **Loaf (3.0 s, with two slow blinks):** new poses (see "New pose art" below), drawn
  with the game's `drawSprite`. Each starts and ends on the idle pose like the others.

## New pose art (not from the game)
- Catscape has no loaf, stretch or sleeping sprite for Lyra, so the owner asked for new art. It lives on its own in
  `tools/render/lyra_poses.mjs`: three 16×9 sprite strings in the game's exact format (the same grid as `CAT`,
  `CAT_PAL` letters, feet on the bottom row, facing right). They reuse her real head pixels (`o..o / oooo / okok /
  oopo`), back stripes and white chin and paws, so she reads as the same cat. `render.mjs` draws them with the
  game's own `drawSprite`.
  - `loaf`: legs tucked, head low on the body, tail wrapped along the bottom.
  - `stretch`: a play bow, with the rear and tail up and the head down between forward-stretched paws.
  - `sleep`: curled up in a ball, ears up, eyes shut, tail round the front. It is used for ambient only.

## Ambient
- Black. The only scene pixels are the roofs' 1 px top edges in the game's own roof highlight `#1c1c34`
  (`drawRooftops` with every other fill suppressed), and Lyra **asleep**,
  curled up asleep (the new `sleep` pose), drawn as a dim brown outline (`#7a5a34`, boundary pixels only).
  Only about 6.8 % of the pixels inside the circle are lit.
- The time and date use separate grey glyph sets (`#8a8a8a` / `#6a6a6a`, no shadow) rather than relying on
  BitmapFont `color` tinting. No animation.

## Verification
- Local and CI: build, the WFF v5 validator (PASSED), the memory-footprint evaluator (PASS, active limit 100 MB,
  ambient 10 MB).
- Rendered composites in `docs/screenshots/` (active, each moment mid-play, including stretch and loaf, and ambient) were checked by eye for crisp
  pixels and layout.
- **Real Pixel Watch 5** (2026-10-23, `adb` over wireless debugging): installed, set via `DEBUG_SURFACE`,
  screencaps in `docs/screenshots/watch/`: active (24 h, a tail-flick frame), tap → thought bubble, tap → bird, and
  ambient. Pixels are crisp at 1:1, and tap and random moment selection work. The face was then switched back to
  Midnight Manor.
- No emulator job: Wear OS emulators don't boot here or on hosted CI (see Midnight Manor's DECISIONS.md).
- 2026-10-23, poses update: installed on the watch again. `docs/screenshots/watch/tap_stretch.png` (stretch moment)
  and `ambient.png` (curled-up sleep) are real-watch captures. The watch dropped off Wi-Fi before a tap landed on
  the loaf, so the loaf is checked only in the render (`docs/screenshots/moment_loaf.png`).

## Play release
- **Signing:** a `release` signingConfig built from env vars (`CATSCAPE_KEYSTORE_FILE`, passwords, alias), used
  only when they are set; otherwise the release build is unsigned. It used to fall back to the debug key, which
  produced a debug-signed bundle, and Play rejects a bundle that also carries an upload signature ("multiple
  certificate chains"). The Release workflow checks for exactly one signature block, by the upload key's alias,
  with the keystore's certificate fingerprint.
- **versionCode:** run number + 100 in CI (versionCode 1 was the manual first upload); 1 locally.
- **Validation of the bundle:** the WFF validator takes only XML, so CI extracts `res/raw/watchface.xml` from the
  AAB (raw resources are stored as is), confirms it matches the source and validates it. The memory-footprint
  tool reads the AAB directly.
- **Play track:** `wear:internal`, status `draft` (Play accepts only drafts for an unpublished app). The app
  has the Wear OS form factor enabled in Play Console, so its releases go to the Wear form-factor tracks
  (`wear:internal`, `wear:beta`, `wear:production`), not the standard ones; the manual versionCode 1 is on
  `wear:internal`. The track is a workflow input, and the preflight lists the app's real tracks.
- **Store art:** square (unmasked) screenshots from the same compositor as `docs/screenshots`, scaled ×2
  nearest-neighbour to 852 px; the icon (×16) and feature graphic (×4) are the game's sky, rooftops, Lyra and bird
  drawn by its own code, with the face's Press Start 2P glyphs. Play wants 24-bit PNGs, so `make_store.py`
  flattens the canvas RGBA output to RGB.
- **Privacy:** no code, no permissions, no network (checked in the merged release manifest), so the policy says
  nothing is collected. It's hosted on the public Catscape site because this repo is private.
