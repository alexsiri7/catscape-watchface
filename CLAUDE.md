# CLAUDE.md

Catscape watch face: a pixel-art Wear OS watch face for the Pixel Watch 5, starring Lyra from
[Catscape](https://github.com/alexsiri7/catscape). Read `README.md` (build, art pipeline, install, release) and
`DECISIONS.md` (why everything is the way it is) before changing anything. This file lists the rules; those two
files hold the detail, so don't repeat it here.

## What it is

- A **Watch Face Format v5, resource-only APK**: `android:hasCode="false"`, no Kotlin/Java, no permissions, no
  network. The whole face is `watchface/src/main/res/raw/watchface.xml` plus bitmaps in `res/drawable-nodpi/`.
- Package / applicationId `net.interstellarai.catscape`. `minSdk = targetSdk = compileSdk = 37` (Wear OS 7, needed
  for WFF v5). Don't lower or raise these without the owner.
- The face is 426×426, one WFF unit per screen pixel, so **no bitmap is ever resampled**. Keep every position and
  size on whole pixels, and keep scene art at the game's ×6 scale (see DECISIONS.md "Layout").

## Rules

- **Art comes from the game's own code.** Bitmaps are rendered from `reference/game.js` (a verbatim copy of
  Catscape's `public/game.js`) by `tools/render/` at ×6 with nearest-neighbour scaling; new poses live in
  `tools/render/lyra_poses.mjs` in the game's sprite format. Never hand-edit PNG/WebP files: change the renderer and
  re-run `node render.mjs`, `python3 make_webp.py` and, for Play art, `python3 make_store.py` (README
  "Regenerating the artwork"), and commit the regenerated outputs with the code that made them.
- **Ambient mode** stays mostly black (see DECISIONS.md "Ambient": about 7 % lit pixels, no animation, grey glyph
  sets). Anything animated belongs in the `active` group that ambient hides.
- **CI must pass** (`.github/workflows/build.yml`): `assembleDebug`, the **WFF v5 validator** (must print
  `PASSED`) and the **memory-footprint evaluator** (ambient limit 10 MB, active limit 100 MB, the check Play runs).
  Locally: JDK 21 and Android SDK `platforms;android-37.0` + `build-tools;37.0.0` (`./gradlew assembleDebug`). If
  your environment lacks them, push and let CI run the build and both checks; don't skip or weaken a check to get
  green.
- **UI changes need rendered previews on the PR.** Any change to what the face shows (layout, art, time/date,
  moments, ambient) re-renders `docs/screenshots/` (active, the affected moments, ambient) and puts those images in
  the PR description (link them from the PR branch, e.g.
  `https://github.com/alexsiri7/catscape-watchface/blob/<branch>/docs/screenshots/active.png?raw=true`). Look at
  them yourself for crisp pixels and correct layout before asking for review; a green CI says nothing about looks.
  Real-watch captures (`docs/screenshots/watch/`) are the owner's job.
- **No secret, Doppler or signing changes.** Don't touch the signing config in `watchface/build.gradle.kts`, the
  `CATSCAPE_*` / `PLAY_*` variables, the `DOPPLER_TOKEN` secret, Doppler `shared/watchfaces`, or the keystore
  handling and signature checks in `release.yml`. Never print or commit a secret.
- **Stay code-free and permission-free.** No `<uses-permission>`, no `hasCode="true"`, no companion app, no network.
  The privacy policy (`docs/privacy-policy.md`) and Play's data-safety form say nothing is collected; a feature that
  would change that needs the owner first.

## Releasing (owner-run; don't trigger it)

- `.github/workflows/release.yml` (**Actions → Release**, a `v*` tag push, or **any push to main touching what ends
  up in the AAB**: `watchface/`, the Gradle files, the workflow itself) builds a **signed AAB** with the Play upload
  key from Doppler, versionCode = **run number + 100**, checks the signature, re-runs the WFF validator and the
  memory check on the bundle, and uploads it to Play on a **Wear OS form-factor track** (`wear:internal` by
  default, rolled out as **completed**; `wear:beta`, `wear:production` as a **draft**). So merging such a PR ships
  an internal-track release. Don't push `v*` tags, and don't add an `environment:` to the workflow: GitHub
  deployments would make the factory's deploy check expect one for every commit on main.
- Store listing (title, descriptions, icon, feature graphic, Wear screenshots) is in
  `fastlane/metadata/android/en-GB/`, pushed by **Actions → Setup store listing** (manual).

## Factory (Archon)

This repo is worked on by the Archon factory (issue pickup, PR review, PR maintenance). Every factory PR
(an `archon/*` branch or the factory app as author), and any other PR closing an issue that only automated screening
vetted (`archon:auto-approved` without an approver's `archon:approved`), must pass the `unsafe-change` check
(`.github/unsafe-change.yml`). A screened label stays in force unless an approver removes it, and on a PR the check
judges a `hold` label only lifts when an approver removes it (otherwise the check fails and puts `hold` back,
including if the label was deleted from the repo); that lift is temporary, so a later push, other PR event, or
recheck sweep restores `hold` while the PR still fails. It holds changes to CI and workflows, Gradle files
(including the signing config and the wrapper), `AndroidManifest.xml`, `tools/play/`, `fastlane/`,
`docs/privacy-policy.md`, `CLAUDE.md`, new dependencies, and added lines matching `code_patterns` for the owner:
processes, environment variables, network, dynamic code, and paths outside the checkout or into `.git`/tool config;
in XML, only eval calls and dunders. Other watch face XML, drawables, `tools/render/` changes and docs pass. Add the
`hold` label to park a PR.
