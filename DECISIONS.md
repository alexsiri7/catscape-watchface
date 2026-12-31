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
- `tools/render/game_page.mjs` loads the game page in headless Chromium with the game's own test-hook flag set, so the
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
  oopo`), back stripes and white chin and paws, so she reads as the same cat. `game_page.mjs`'s `__lyra`
  draws them with the game's own `drawSprite`.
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
- CI (`build.yml`) caches Gradle through `setup-java`'s `cache: gradle` and retries each `./gradlew` call up to
  three times (`.github/scripts/retry.sh`), because downloads from services.gradle.org time out now and then (#44).
  The Release workflow has no cache or retries: it builds from scratch.
- Rendered composites in `docs/screenshots/` (active, each moment mid-play, including stretch and loaf, and ambient) were checked by eye for crisp
  pixels and layout. Since issue #5 they also include `scenes/<weather>.png` (each weather at dawn, day, dusk and
  night) and `scenes/moments_day.png` / `moments_rain.png` / `moments_rain_night.png`, composited from the real layer PNGs and frames.
- **Real Pixel Watch 5** (2026-10-23, `adb` over wireless debugging): installed, set via `DEBUG_SURFACE`,
  screencaps in `docs/screenshots/watch/`: active (24 h, a tail-flick frame), tap → thought bubble, tap → bird, and
  ambient. Pixels are crisp at 1:1, and tap and random moment selection work. The face was then switched back to
  Midnight Manor.
- No emulator job: Wear OS emulators don't boot here or on hosted CI (see Midnight Manor's DECISIONS.md).
- 2026-10-23, poses update: installed on the watch again. `docs/screenshots/watch/tap_stretch.png` (stretch moment)
  and `ambient.png` (curled-up sleep) are real-watch captures. The watch dropped off Wi-Fi before a tap landed on
  the loaf, so the loaf is checked only in the render (`docs/screenshots/moment_loaf.png`).

## Time of day and weather (issue #5)
- **Data:** WFF's own sources only, all WFF v2+: `[HOUR_0_23]`, `WEATHER.IS_AVAILABLE`, `WEATHER.IS_ERROR`,
  `WEATHER.IS_DAY`, `WEATHER.HOURS.1.IS_AVAILABLE`, `WEATHER.HOURS.1.IS_DAY`, `WEATHER.CONDITION`. No permission
  and no code; the system supplies the weather, so the face still collects and sends nothing. WFF has no
  sunrise/sunset source.
- **Weather is "available"** when `IS_AVAILABLE && !IS_ERROR`. Otherwise the face shows the time-of-day scene with no
  weather (never an error state).
- **Phases.** With weather: `IS_DAY` and the next hour's `HOURS.1.IS_DAY` give the sun's real schedule:
  day; **dusk** = day now but not in an hour (the last hour of daylight); **dawn** = night now but day in an hour
  (the hour before sunrise); night. If the hourly forecast is missing, just day/night. Without weather, the clock:
  **dawn 06:00–07:59, day 08:00–17:59, dusk 18:00–19:59, night 20:00–05:59**. Dawn and dusk are themselves the
  transition palettes between night and day, so no boundary jumps straight from the night sky to the day sky.
- **`WEATHER.CONDITION` → scene** (every enum value is mapped, as the spec recommends):

  | Value | Enum | Scene |
  | --- | --- | --- |
  | 0 | UNKNOWN_VALUE | no weather |
  | 1, 8 | CLEAR, SUNNY | clear (sun / moon and stars) |
  | 14, 15 | PARTLY_CLOUDY, WINDY | partly cloudy: a few puffs, sun/moon still visible |
  | 2 | CLOUDY | overcast deck, no sun, moon or stars |
  | 3, 13 | FOG, MIST | fog wisps, no sun, moon or stars |
  | 6, 12 | RAIN, LIGHT_RAIN | overcast + rain; Lyra in a loaf |
  | 4 | HEAVY_RAIN | overcast + heavy rain; Lyra in a loaf |
  | 9 | THUNDERSTORM | dark storm deck + heavy rain + lightning; Lyra in a loaf |
  | 7, 11 | SNOW, LIGHT_SNOW | overcast + snow |
  | 5 | HEAVY_SNOW | overcast + heavy snow |
  | 10 | SLEET | overcast + rain and snow; Lyra in a loaf |
  | anything else | | no weather |

- **Generated, checked conditions.** The scene `<Condition>` blocks in watchface.xml are generated by
  `tools/render/make_scenes.py` from that table. Which layers each weather shows, the moment sets and the layer
  boxes (in game pixels, ×6 on the face) are in `tools/render/scenes.json`, which `layout.mjs` reads too, so the
  screenshots, the animations' crops and the watch face come from one table. Whether an animation loops is set
  where `animations.mjs` renders it and written into its `meta.json`, which `make_webp.py` reads. The spec doesn't say what an expression that reads an unavailable
  source (any weather value while weather is unavailable, or `HOURS.1.IS_DAY` with no hourly forecast) does, so no
  expression mixes them: each Compare belongs to one of three groups (no weather → clock only; weather with the
  hourly forecast; weather without it), each reading only sources that are valid whenever its guard holds. The
  no-weather fallback therefore never depends on how the watch treats missing weather. `--check` (run in CI)
  evaluates every generated expression for all 13,056 combinations of hour, availability, error, day flags and
  condition value, under two models (plain evaluation, and "an expression reading an unavailable source is not
  taken"), checks that at most one branch is true and that it draws exactly the layers the table says, and that
  every resource exists. The WFF validator only checks the XSD, not expressions, so this is the only check on them.
  A layer's part can appear in up to three branches (one per group); the memory evaluator counts each resource
  once, so that costs nothing.
- **Layers (draw order):** `bg_<phase>` (flat sky bands + the game's rooftops in the phase's roof colours) →
  `sky_<phase>` (night: the game's moon and stars; day: a sun in the moon's shape and place; dawn/dusk: a low sun
  on the right horizon) → clouds (`cloud_partly_`, `cloud_deck_`, `cloud_storm_<phase>`) → idle Lyra → moments →
  rain / snow / sleet / lightning / fog → time → date. Precipitation and fog sit in front of Lyra (it falls in
  front of her) and behind the clock.
- **Nothing above the background reaches Lyra's idle box** (lo x 23–48, y 47–64), except the rain umbrella (see
  "Umbrella" below): stars stop at lo y 46, clouds at lo y 44, the low sun and the bolt are to the right of x 52. That box is one flat sky band plus roof per
  phase, so each moment set repaints exactly that (its `homePatch`) and the moments are rendered once per phase
  (`m_<set>_<moment>`), not per weather. Precipitation and fog are drawn above the moments, so they need no patch.
- **Lyra's reactions:** idle is `lyra_sleep` at night (the sleep pose, breathing), `lyra_loaf` in rain, heavy
  rain, storms and sleet by day (loaf, breathing, slow blinks), else the standing idle. Moment sets:
  - day/dawn/dusk, dry: trot, bird, mew, thought, stretch, loaf (as before);
  - day/dawn/dusk, wet: mew, thought, stretch, from and back to the loaf (no trot or bird in the rain/storm);
  - night, dry: trot, mew, stretch (she wakes up, then curls back up), and thought, which she dreams asleep. No bird;
  - night, wet (`night_wet`, since issue #8): mew, thought, stretch, from and back to sleep under the umbrella
    (no trot in the rain, as by day).
  A moment that starts from a rest pose holds that pose for 12 ticks at each end, so its first and last frames
  match the idle's first frame, as the standing moments do.
- **Moment timelines** (what Lyra and the bird do at each tick, as draw commands) are plain functions in
  `tools/render/moments.mjs`, outside the browser; `animations.mjs` only draws the commands with the game's functions.
  `node --test` in `tools/render` checks them: every moment set's first and last frames are its idle's first frame
  at her idle spot, the trot comes back to it without a jump on screen, and the bird keeps out of her idle box
  until she pounces.
- **New art** is in `tools/render/weather_art.mjs`: flat fills at 1× in the game's `lo` canvas, scaled ×6 with
  smoothing off, like the game's own sky. Clouds are flat-shaded blobs (light top edge, dark underside). Fog is a
  few flat translucent wisps (one colour each, stepped pixel ends), not a gradient. Rain is 1×3–4 game-pixel
  streaks, snow 1×1 flakes; both are seamless loops (the pattern repeats every 72 rows and each frame shifts it by
  72/frames). Dark storm decks, overcast decks and sky bands were picked so the orange clock keeps its contrast.
- **Animation cost:** rain 8 frames, snow 12, sleet 8, all cropped to the sky above the roofline; the bolt is a
  60×108 box flashing twice every ~5 s. All of it is in the `active` group, so ambient never shows it.
- **Memory:** the footprint evaluator adds up every `Condition` branch (it can't know only one is drawn), so the
  active estimate was ~83 MB of the 100 MB limit (~86 MB with the umbrella), up from ~11 MB; the real cost at any moment is one branch per
  layer. Ambient is unchanged (1.7 MB). Adding more per-phase moment sets would need the moments cropped first.
- **WebP quirk:** a fully transparent frame encoded at libwebp method 6 makes the evaluator's WebP decoder
  (TwelveMonkeys) throw `EOFException`, which fails the whole check; `make_webp.py` uses method 4 for any
  sequence with an empty frame (only the lightning).
- **Ambient** is unchanged: black, roof edges, Lyra asleep as an outline, grey time and date; no weather.

## Umbrella (issue #8)
- **When:** rain, light rain, heavy rain, thunderstorm and sleet (`WEATHER.CONDITION` 6, 12, 4, 9, 10), at every
  time of day. Snow, fog, clear/cloudy and the no-weather fallback have none. By day she loafs under it; at night
  it is propped over her while she sleeps. Ambient is unchanged (no umbrella).
- **Art:** new, in `tools/render/weather_art.mjs` (`UMBRELLA`), as a sprite in the game's `drawSprite` format
  (palette letters, 1× in `lo`, ×6): a 23×10 scalloped dome in the game's own teal (`#6cc4bc` / `#4aa39c` /
  `#2f6f6b`, which stands out against all four phase skies and Lyra's orange; red would sink into the dusk band),
  lit from the upper left, with dark ribs and rim, a `#20121e` tip and a brown (`#5a3a2a`) shaft planted in the
  roof behind her. The canopy is lo x 25–47, y 44–53: over her idle spot, below the date, and its rim points clear
  standing Lyra's ears (y 55), so every moment fits under it.
- **One shared layer:** `umbrella.png` (138×120, cropped to its own box) is a generated layer between the clouds
  and idle Lyra, the same resource in all four phases (0.06 MB). It is behind Lyra, so she sits in front of the
  shaft.
- **Rain stops on it:** `wx_rain`, `wx_heavyrain` and `wx_sleet` are only ever shown with the umbrella, so they are
  drawn `sheltered`: every drop is clipped at the canopy's top surface in its column (nothing falls under the
  canopy onto Lyra), a drop that has just landed splashes back up (a pixel either side, then two further out and
  higher), and water drips off the two outer rim points to the roof. No extra animation is needed, and snow is
  unchanged.
- **Moments:** the umbrella reaches into Lyra's idle box, which every moment frame repaints, so the wet moment sets
  repaint the umbrella there too (`homePatch` draws it inside the same clip, so the frames grow no bigger). This
  is the one place the umbrella is baked in. The mew and thought bubbles draw over the umbrella. Night needed its
  own wet set, `night_wet` (mew, thought, stretch: about 2.7 MB in the estimate). The first and last frames of
  every wet moment match background + umbrella + idle frame 0 pixel for pixel.
- **Checks:** besides comparing the XML with its table, `make_scenes.py --check` checks the umbrella from what the
  XML draws, against its own list of rain condition codes: the umbrella shows exactly when weather is available
  and the condition is rain-type; the sheltered rain never draws without it; under it the moments are the `_wet`
  sets (whose patch has the umbrella) and those never draw without it; and all 16 phase × rain-type scenes reach it.
- **Memory:** active 83.2 MB → 86.0 MB (limit 100, same evaluator and flags as CI); ambient unchanged at 1.6 MB.
- The temperature readout was left out here; the owner asked for it later (see "Temperature").

## Temperature
- **What:** the current temperature on its own line under the date, e.g. `12°`, `-3°`: `PartText` from
  `[WEATHER.TEMPERATURE]` with the date's BitmapFont (×3, cream; the grey set in ambient). The value already
  follows the watch's °C/°F setting, so there is no unit letter. Still WFF v2+ data, no permission or code.
- **When:** inside a `Condition` on `[WEATHER.IS_AVAILABLE] && ![WEATHER.IS_ERROR]`, the same "weather is
  available" test as the scenes, so without weather the line is simply empty. It sits outside the generated scene
  block, so `make_scenes.py` doesn't touch it.
- **Where:** box y 240–263, centred. The date's shadow ends at y 236 and the umbrella's apex starts at y 264, so it
  never overlaps either. Like the time and date, it draws above the moments.
- **Glyphs:** `-` and `°` added to both date glyph sets (`gd_minus`, `gd_deg`, `ad_minus`, `ad_deg`), from Press
  Start 2P like the rest. Screenshots show a sample `12°` whenever the scene has weather (and in ambient).
- **Renderer:** `game_page.mjs` takes an optional `CHROME_PATH` for hosts where Playwright's own Chromium can't be
  downloaded. Re-rendering with a different Chromium changed the anti-aliased text in the thought-bubble frames and
  the store icon/feature graphic by a few pixels; those were left at their previous renders.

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
- **Play track:** `wear:internal`, status `completed` (rolled out to internal testers); other tracks get a
  `draft` to promote in Play Console. The app
  has the Wear OS form factor enabled in Play Console, so its releases go to the Wear form-factor tracks
  (`wear:internal`, `wear:beta`, `wear:production`), not the standard ones; the manual versionCode 1 is on
  `wear:internal`. The track is a workflow input, and the preflight lists the app's real tracks.
- **Release on merge:** every push to `main` that touches what ends up in the AAB (`watchface/`, the Gradle build
  files and wrapper, the Release workflow) runs the Release workflow and rolls out on `wear:internal`, so a merge
  reaches testers without a manual step; docs-, tools- and test-only merges don't cut a release. beta and
  production stay manual dispatches or promotions in Play Console. The `release` concurrency group queues runs from
  quick successive merges instead of racing them, and each run's versionCode (run number + 100) is higher.
- **Job isolation and dependency verification (SEC-04):** the Release workflow runs as three jobs — `bundle` (builds
  and signs the AAB, checks its signature and manifest, hands it over as `unvalidated-aab-<run>` with its SHA-256),
  `validate` (no secrets; builds the third-party `google/watchface` tools and runs the WFF validator and memory check),
  and `publish` (verifies the AAB's SHA-256 against `bundle`'s output, uploads the release artifact and optionally
  uploads to Play). Separating `validate` onto its own runner keeps unverified third-party build code away from secrets; checking
  the SHA-256 in `publish` ensures `validate` cannot tamper with the handoff artifact. Jobs with secrets run only this
  repo's code, SHA-pinned actions, Gradle dependencies verified by SHA-256 (`gradle/verification-metadata.xml`), and
  hash-locked wheels for the Play client (`tools/play/requirements.txt`, installed with `--require-hashes
  --only-binary=:all:` before secrets are fetched).
- **Who can release:** a tag push or a manual run must be started (and re-run) by the repository owner, checked as
  the first step of each job that holds secrets (`bundle` and `publish`), so a non-owner cannot re-run `publish`
  either (SEC-09). A tag-protection ruleset isn't available on this private repo's plan, and an
  `environment:` would make the factory's deploy check expect a deployment for every commit on main. Merges to main
  need no gate: review already happened.
- **Store art:** square (unmasked) screenshots from the same compositor as `docs/screenshots`, scaled ×2
  nearest-neighbour to 852 px; the icon (×16) and feature graphic (×4) are the game's sky, rooftops, Lyra and bird
  drawn by its own code, with the face's Press Start 2P glyphs. Play wants 24-bit PNGs, so `make_store.py`
  flattens the canvas RGBA output to RGB.
- **Privacy:** no code, no permissions, no network (CI fails if the built APK's or bundle's merged manifest has a
  permission or lacks `hasCode="false"`), so the policy says nothing is collected. It's hosted on the public
  Catscape site because this repo is private.
