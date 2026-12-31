# Catscape watch face

Pixel-art watch face for the Pixel Watch 5, starring Lyra from [Catscape](https://github.com/alexsiri7/catscape).
It is built with Watch Face Format v5 as a resource-only APK. Lyra sits on a rooftop under your real sky; she breathes,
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

## Time of day and weather

Lyra's world follows the real time of day and the watch's weather (WFF's built-in `WEATHER.*` data source; no
permission, nothing leaves the watch):

- **Time of day:** dawn, day, dusk and night, each with its own flat-banded sky and roof colours. Night has the
  game's moon and stars, day a sun in the moon's place, dawn and dusk a low sun on the horizon. With weather data
  the phase comes from `WEATHER.IS_DAY` and `WEATHER.HOURS.1.IS_DAY` (dusk = the last hour of daylight, dawn = the
  hour before sunrise); without it, from the clock: dawn 06–08, day 08–18, dusk 18–20, night 20–06.
- **Weather:** clear, partly cloudy, overcast, fog/mist, rain, heavy rain, thunderstorm, snow, heavy snow and
  sleet. When weather is unavailable (or errored, or `UNKNOWN`), the face shows the plain time-of-day scene.
- **Lyra reacts:** she sleeps at night (moments wake her up, and at night the thought bubble is a dream), and
  in rain, heavy rain, storms and sleet she shelters under a little pixel-art umbrella: loafing under it by day,
  asleep under it at night, with the rain splashing off the canopy and dripping off its edges (no trot or bird
  then). Birds roost at night.

Every phase × weather scene, rendered from the real assets: `docs/screenshots/scenes/<weather>.png` (dawn, day,
dusk, night left to right), plus `moments_day.png`, `moments_rain.png` and `moments_rain_night.png`. DECISIONS.md has the full mapping.

See DECISIONS.md for the design and implementation choices. `docs/screenshots/watch/` has captures from a real
Pixel Watch 5.

## Build

```sh
./gradlew assembleDebug        # -> watchface/build/outputs/apk/debug/watchface-debug.apk
```

You need JDK 21 and an Android SDK with `platforms;android-37.0`. CI (`.github/workflows/build.yml`) builds the debug
APK and an unsigned `bundleRelease` (so release-only Gradle dependencies are checked on every PR), checks the APK's
merged manifest has `hasCode="false"` and no `uses-permission`/`permission` entries (SEC-14), runs the WFF validator
(v5) and the memory-footprint evaluator, and uploads the debug APK as an artifact.

`./gradlew bundleRelease` works locally too, but without the signing env vars below the bundle is **unsigned**.
The release build is never signed with the debug key.

Gradle verifies every plugin and dependency checksum against `gradle/verification-metadata.xml` (SHA-256). After
bumping AGP or another Gradle dependency, regenerate it and add the macOS and Windows `aapt2` jars (Gradle only
records the host OS's jar):

```sh
./gradlew --write-verification-metadata sha256 --refresh-dependencies --rerun-tasks assembleDebug bundleRelease
```

Download the matching `aapt2-<version>-osx.jar` and `aapt2-<version>-windows.jar` from
`https://dl.google.com/android/maven2/com/android/tools/build/aapt2/<version>/`, add their `sha256sum` values beside
the `linux` entry, remove entries for old versions, and review the diff.

## Regenerating the artwork

Every bitmap is drawn by Catscape's own code (`reference/game.js`). The exceptions are the new loaf, stretch and sleep poses in `tools/render/lyra_poses.mjs`, which are drawn with the game's `drawSprite`, and the weather art (below). Don't edit the PNG/WebP files by hand.

```sh
cd tools/render && npm install && pip install -r requirements.txt
node render.mjs        # PNGs, glyphs, animation frames, docs/screenshots, Play art (uses Playwright Chromium)
python3 make_webp.py   # packs frames into lossless animated WebP (Pillow)
python3 make_store.py  # flattens the Play art into fastlane/metadata/android/en-GB/images/ (Pillow)
python3 make_scenes.py # regenerates and checks the scene <Condition> blocks in watchface.xml
npm test               # checks Lyra's moment timelines (moments.mjs) with node --test
```

Which layers each time-of-day × weather scene shows, Lyra's moment sets and the layer boxes are in
`tools/render/scenes.json`, read by `layout.mjs` and `make_scenes.py`: change a scene there and re-run `node render.mjs`,
`python3 make_webp.py`, `python3 make_store.py` and `python3 make_scenes.py`.

The time-of-day skies, clouds, sun, rain, snow, lightning, fog and Lyra's umbrella are new art in `tools/render/weather_art.mjs`
(the game has only a night sky), drawn the game's way: flat fills at 1× in its `lo` canvas, scaled ×6.

To update the art from a newer Catscape, copy `public/game.js` and `public/index.html` from origin/main into
`reference/` and re-run both commands.

## Install on the watch

1. Watch: Settings → System → About → tap Build number 7× → Developer options → enable ADB debugging and
   Wireless debugging.
2. `adb pair <ip:port>` with the pairing code, then `adb connect <ip:port>`. `adb mdns services` shows the current port.
3. `./gradlew installDebug` (or `adb install watchface-debug.apk` from the CI artifact).
4. Long-press the current face → pick Catscape, or run
   `adb shell am broadcast -a com.google.android.wearable.app.DEBUG_SURFACE --es operation set-watchface --es watchFaceId net.interstellarai.catscape`.

## Releasing to Google Play

The app is `net.interstellarai.catscape` in Play Console. Store listing material lives in
`fastlane/metadata/android/en-GB/` (title, short and full description, 512 px icon, 1024×500 feature graphic and
five square 852 px Wear OS screenshots, all rendered by `tools/render`). The privacy policy is
https://catscape.interstellarai.net/watchface/privacy/ (source text in `docs/privacy-policy.md`; the page lives in
alexsiri7/catscape).

### Signing

The Play upload key (PKCS12, alias `upload`) and the Play service account key are in Doppler config
`shared/watchfaces`: `CATSCAPE_KEYSTORE_BASE64`, `CATSCAPE_KEYSTORE_PASSWORD`, `CATSCAPE_KEY_ALIAS`,
`CATSCAPE_KEY_PASSWORD` and `PLAY_SERVICE_ACCOUNT_JSON`. The repo secret `DOPPLER_TOKEN` is a read-only service
token for that config. Gradle signs the release build only when `CATSCAPE_KEYSTORE_FILE` (a path) and the
password/alias vars are set. `CATSCAPE_VERSION_CODE` sets the versionCode (default 1).

### One-time setup (done by hand)

1. Create the app in Play Console (default language English (United Kingdom), en-GB, to match the listing folder),
   with the Wear OS form factor.
2. Opt in to Play App Signing, with the upload key above.
3. Upload the first bundle by hand (versionCode 1). Play's API only accepts uploads once the app has had one.
4. Give play-store-ci@imreli.iam.gserviceaccount.com release access to the app (Users and permissions), if
   its account-level access doesn't already cover it.
5. Fill in what the API can't: privacy policy URL, App content (data safety: no data collected or shared; ads: none;
   content rating; target audience), category, contact details.

### Every release (CI)

Every push to `main` that touches what ends up in the AAB (`watchface/`, the Gradle build files and wrapper, or the
Release workflow itself) runs **Actions → Release** (`.github/workflows/release.yml`) and rolls the build out on
`wear:internal`; docs-only merges don't. Run it by hand, or push a `v*` tag, for anything else. It runs three jobs
so unverified third-party build code never shares a runner with secrets:

1. **`bundle`:** fetches the upload key from Doppler and builds `bundleRelease` with versionCode = run number + 100
   (always above the manual versionCode 1);
2. checks the signature: `jarsigner -verify`, exactly one signature block (`META-INF/UPLOAD.SF`/`.RSA`, as Play
   rejects bundles signed by more than one certificate chain), and the certificate's SHA-256 equals the keystore's;
3. checks the bundle's merged manifest has `hasCode="false"` and no `uses-permission`/`permission` entries (SEC-14),
   records the AAB's SHA-256, and hands it off as `unvalidated-aab-<run>`;
4. **`validate` (no secrets):** builds the WFF validator and memory-footprint tools from `google/watchface`, extracts
   `base/res/raw/watchface.xml` from `unvalidated-aab-<run>`, checks it is identical to the source and runs the WFF v5
   validator on it (the validator only takes XML), then runs the memory-footprint evaluator on the AAB itself
   (it reads bundles directly; it is the check Play runs);
5. **`publish`:** downloads `unvalidated-aab-<run>`, checks its SHA-256 matches `bundle`'s output, and uploads the
   signed AAB as the `catscape-watchface-release-aab-<run>` artifact;
6. installs the hash-locked Play API client (`tools/play/requirements.txt`), fetches the Play credentials from
   Doppler, runs the preflight (`tools/play/preflight.py`, which checks the API accepts edits for the app and that
   the track exists, and says plainly when the app is missing or the service account has no access), and uploads the
   AAB to Play on the `wear:internal` track, rolling it out to internal testers (`completed`; other tracks get a
   **draft**, and the repository variable `PLAY_RELEASE_STATUS` — `completed` or `draft` — overrides both)
   (Wear OS form-factor tracks: the app has the Wear OS form factor).

Manual runs upload by default; untick "Upload to Google Play" to only build the signed AAB, and pick the "Play track"
(`wear:internal`, `wear:beta` or `wear:production`). Tag pushes upload unless the repository
variable `PLAY_UPLOAD_ON_TAG` is `false`; the repository variable `PLAY_TRACK` overrides their track. Pushes to
`main` always upload to `wear:internal`. Promote
drafts in Play Console. Only the repository owner can start a release by hand or by tag: when anyone else pushes a
`v*` tag, runs the workflow by hand or re-runs such a run (including a single job), it fails before fetching secrets.
Pushes to `main` (merged PRs) are unaffected.

**Actions → Setup store listing** (`.github/workflows/setup-store-listing.yml`) pushes the listing text, icon,
feature graphic and Wear OS screenshots from `fastlane/metadata/android/en-GB/` through the API (it replaces the
existing images). Re-run it after re-rendering the art. Only the repository owner can run it, and only from `main`.

Both Play workflows install `tools/play/requirements.txt` with `--require-hashes --only-binary=:all:` before fetching
secrets. After changing a pin in `tools/play/requirements.in`, regenerate the lock from `tools/play/`:

```sh
uv pip compile --generate-hashes --universal --python-version 3.12 requirements.in -o requirements.txt
```
