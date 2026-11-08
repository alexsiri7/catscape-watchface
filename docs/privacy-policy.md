# Privacy policy: Catscape watch face

Published at https://catscape.interstellarai.net/watchface/privacy/ (alexsiri7/catscape,
`public/watchface/privacy/index.html`). This copy is the source text; keep the two in step.

The Catscape watch face (package `net.interstellarai.catscape`) collects nothing. It does not collect, store,
share or send any personal or device data.

- It contains no code: it is a Watch Face Format resource package (`android:hasCode="false"`) that the watch's
  own system renders.
- It requests no permissions: the merged release manifest has no `<uses-permission>` entries.
- It has no network access (no `INTERNET` permission), no analytics, no advertising and no crash reporting.
- The time and date it shows come from the watch and never leave it.
- The weather it draws (sky, clouds, rain, snow) and the current temperature it shows under the date come from
  the watch's own weather data, which Wear OS provides to every watch face. The face only reads it to choose which
  picture to show and to display the temperature; it does not store or send it.
- Tapping the face plays an animation on the watch. Taps are not recorded.

If you install it from Google Play, Google handles the download under its own privacy policy; the developer
only sees Play's aggregate, anonymous statistics such as install counts.

Play Console data safety answers: no data collected, no data shared.
