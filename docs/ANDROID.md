# The Android app

The Android app is the same `app/` folder packed into an APK by Capacitor (https://capacitorjs.com).
The web page, the barcode reader and the price files are all inside the APK, so the app needs no server:
the list, prices and photo scanning work with no signal. The service worker is not used inside the app
(`window.Capacitor` is set), the files are built in instead.

| Path | What it is |
| --- | --- |
| `capacitor.config.json` | app id `hr.popis.kupovina`, name, `webDir: app` |
| `package.json`, `node_modules/` | Capacitor CLI and Android platform (`npm install` restores them) |
| `android/` | the generated Android project (Gradle). Only `AndroidManifest.xml` (camera and vibrate permissions) and the launcher icons were changed by hand |
| `android/local.properties` | where the Android SDK is on this PC (not in git) |

## What the PC needs (installed on 18. 12. 2026.)

- Node (any recent), Microsoft OpenJDK 21 (`winget install Microsoft.OpenJDK.21`),
  Android SDK command-line tools in `C:\Users\user\Android\Sdk` with `platform-tools`,
  `platforms/android-37` and `build-tools/37.0.0`.
- User environment variables `JAVA_HOME` and `ANDROID_HOME` point at those two folders.
  Open a new terminal after changing them.

## Build the APK

```powershell
npm run android:apk
```

That runs `cap sync android` (copies `app/` into the Android project) and Gradle's `assembleDebug`.
The result: `android\app\build\outputs\apk\debug\app-debug.apk` (about 14 MB, most of it prices).
The first build downloads Gradle and the Android libraries (a few hundred MB) and takes several minutes;
later builds take under a minute.

After changing anything in `app/` or refreshing the prices, build again and install the new APK over the
old one: the list stays (it is in the app's own storage), the prices are the ones built in.

## Install it on the phone

Any of these:

1. Copy `app-debug.apk` to the phone (USB, Drive, or serve it with `python -m http.server` and the
   tunnel) and open it from the Files app. Android asks once to allow installing from that source.
2. With USB debugging on: `C:\Users\user\Android\Sdk\platform-tools\adb.exe install -r android\app\build\outputs\apk\debug\app-debug.apk`

A debug APK is fine for your own phones. The Play Store needs a signed release build and a 25 USD
developer account; not planned.

## Camera

"Skeniraj barkod" uses the live camera through the WebView (`getUserMedia`); Capacitor asks for the
camera permission the first time. Scanning keeps running for the next product; "Slikaj umjesto toga"
takes a photo instead. No barcode plugin is needed: the vendored ZXing reads the video frames.

## Household (kućanstvo) and the server address

The shared list lives on the household server (`python server/kucanstvo.py` on the PC, later the Pi). The
web version is served by that server and knows where it is; the Android app does not, so "Napravi novo
kućanstvo" shows an "Adresa poslužitelja" field (today the dev tunnel address, e.g.
`https://popis-kupovina-8000.euw.devtunnels.ms`), and joining with the full invite link fills it in by itself.
The address is remembered. When the server moves (a new tunnel address), every member opens Kućanstvo →
"Poslužitelj" → "Promijeni adresu" and types the new one: membership and list stay, only the address changes.

Three Capacitor plugins are in: `@capacitor/app` (back button), `@capacitor/share` (the Android share sheet for "Podijeli pozivnicu"; the
WebView has no Web Share API) and `@capacitor/app-launcher` (opens the ntfy link in the ntfy app instead of
inside the WebView). The web version uses the browser's own share and `window.open`; "Kopiraj pozivnicu"
is the fallback that always works.

Push notifications come through the free ntfy app (Trgovina Play): "Uključi obavijesti" in the Kućanstvo
dialog shows the three steps. Tapping a notification opens this app (`popis://` scheme, see the manifest).

## Edge to edge, system bars, splash

The page draws under the status and navigation bars (`viewport-fit=cover` in index.html; Capacitor's
SystemBars plugin then reports the real `env(safe-area-inset-*)` values, which the header, the scan dock,
the toast and the camera dialog already use for their spacing). The bars are transparent; their icon
colour follows the phone's light or dark theme (`style: DEFAULT`), as does the app. The window background
and the launch screen are the app's cream (`res/values/colors.xml`, `styles.xml`); the splash pictures for
Android 11 and older come from `python tools/make_icons.py android`. On a WebView older than Chromium
140 Capacitor pads the page instead, so the bars show the cream window background there.

## Known limits (see COUNCIL.md for the rest)

- Price files: the app first asks the household server it knows (`kupovina.kuc.url`, set when a household is
  made or joined) for `/data/*`, which the server refreshes every night; the files built into the APK are the
  fallback, so a phone without a household, or offline, uses the prices from build time.
- The Android back button (`@capacitor/app`, `goBack()` in index.html) closes the topmost dialog or the
  camera first, then returns from a list to the home screen, and leaves the app only from the home screen.
- The list is in the WebView's localStorage. Android keeps it across updates; clearing the app's data or
  uninstalling deletes it, so use "Spremi kopiju popisa" in settings now and then.
- Icons: `python tools/make_icons.py android` redraws the launcher icons from the same tick.
