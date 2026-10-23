# Catscape watch face

Pixel-art watch face for the Pixel Watch 5, starring Lyra from [Catscape](https://github.com/alexsiri7/catscape).
It is built with Watch Face Format v5 as a resource-only APK. Lyra sits on a rooftop under the moon; she breathes,
blinks and flicks her tail. Tap the face for a random "Lyra moment" (and one plays at the top of every minute):

| Moment | What happens |
| --- | --- |
| Trot | She trots off along the rooftops and comes back round. |
| Bird | A bird lands on the roof; she wiggles, pounces, and it gets away. |
| Mew | The game's "mew" bubble and two paw swipes. |
| Thought | A game-style thought bubble: "Oopsie. Not sorry." |
| Stretch | A big play-bow stretch, with a blink. |
| Loaf | She settles into a loaf and slow-blinks at you. |

Ambient mode is black, with the grey time and date and Lyra curled up asleep as a dim outline on the roofline.

![active](docs/screenshots/active.png) ![ambient](docs/screenshots/ambient.png)

See DECISIONS.md for the design and implementation choices. `docs/screenshots/watch/` has captures from a real
Pixel Watch 5.

## Build

```sh
./gradlew assembleDebug        # -> watchface/build/outputs/apk/debug/watchface-debug.apk
```

You need JDK 21 and an Android SDK with `platforms;android-37.0`. CI (`.github/workflows/build.yml`) builds the APK,
runs the WFF validator (v5) and the memory-footprint evaluator, and uploads the debug APK as an artifact.

## Regenerating the artwork

Every bitmap is drawn by Catscape's own code (`reference/game.js`). The only exception is the new loaf, stretch and sleep poses in `tools/render/lyra_poses.mjs`, which are drawn with the game's `drawSprite`. Don't edit the PNG/WebP files by hand.

```sh
cd tools/render && npm install
node render.mjs        # PNGs, glyphs, animation frames, docs/screenshots (uses Playwright Chromium)
python3 make_webp.py   # packs frames into lossless animated WebP (Pillow)
```

To update the art from a newer Catscape, copy `public/game.js` and `public/index.html` from origin/main into
`reference/` and re-run both commands.

## Install on the watch

1. Watch: Settings → System → About → tap Build number 7× → Developer options → enable ADB debugging and
   Wireless debugging.
2. `adb pair <ip:port>` with the pairing code, then `adb connect <ip:port>`. `adb mdns services` shows the current port.
3. `./gradlew installDebug` (or `adb install watchface-debug.apk` from the CI artifact).
4. Long-press the current face → pick Catscape, or run
   `adb shell am broadcast -a com.google.android.wearable.app.DEBUG_SURFACE --es operation set-watchface --es watchFaceId net.interstellarai.catscape`.
