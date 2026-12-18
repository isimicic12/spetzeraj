# Popis za kupovinu

Your shopping-list app, taken out of Claude so it can become a real app on your own server.
Everything that works in the Claude version is here and the app now stands on its own: the list is saved
on the phone, there is a backup copy, and once it is on an HTTPS address it installs like an app and
works in the shop without signal. Also here: prices from 17. 12. 2026. for 8 chains, the script that
refreshes them, automatic tests, and COUNCIL.md with the decisions behind the standalone version.

## Continue in Claude Code

Double-click **Open in Claude Code.cmd** in this folder.

The first time, Claude Code starts with `start`: it reads CLAUDE.md, saves this version as a starting
point (with git), checks that the tests pass on your PC, asks you a few questions (your server, who
uses the list) and suggests a plan. It changes nothing until you say OK. After that, the same
double-click simply opens Claude Code in this folder. Model: Opus, the default (type `/model` to check).

If Claude Code isn't installed yet, the window says so; install it from
https://code.claude.com/docs/en/quickstart and double-click again.
Without the file: open a terminal in this folder, type `claude`, press Enter, then type `start`.

## What's in the folder

| Path | What it is |
| --- | --- |
| `app/` | the app (`index.html`, `sw.js`, `manifest.webmanifest`, icons, `vendor/` barcode reader) and the price files |
| `tools/build_prices.py` | refreshes the prices from cijene.dev |
| `tests/` | automatic checks: `python tests/run_all.py` |
| `android/` + `package.json` | the Android app (APK) built from `app/`: `npm run android:apk`, see `docs/ANDROID.md` |
| `server/` | the household server: the same app plus the shared-list API, one Python file, no extra packages |
| `docs/ARCHITECTURE.md` | how the app works inside |
| `COUNCIL.md` | what was decided for the standalone version, why, and what is still open |
| `CLAUDE.md` | the briefing Claude Code reads every time it starts in this folder |
| `Open in Claude Code.cmd` | opens Claude Code in this folder (double-click) |

## Good to know

- The version inside Claude keeps working as before; this folder is a separate copy. The standalone list
  starts empty: put your usual items back once with "Standardni popis" or by typing them.
- Try it on your phone today: run `python server/kucanstvo.py --bind 0.0.0.0` on the PC and open
  `http://<pc-ip>:8000` on the phone (same Wi-Fi). Installing it and using it without signal need an
  HTTPS address; that is the first open item in COUNCIL.md.
- Prices don't refresh by themselves yet; setting that up on your server is one of the first steps.
  Until then, ask Claude Code to "refresh the prices" (it downloads about 370 MB).
- The price data from cijene.dev is free for personal, non-commercial use.
