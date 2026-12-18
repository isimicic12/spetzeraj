# Popis za kupovinu

Your shopping-list app, taken out of Claude so it can become a real app on your own server.
Everything that works in the Claude version is here: the app, prices from 17. 12. 2026. for 8 chains,
the script that refreshes the prices, and automatic tests that check everything still works.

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
| `app/` | the app (`index.html`) and the price files |
| `tools/build_prices.py` | refreshes the prices from cijene.dev |
| `tests/` | automatic checks: `python tests/run_all.py` |
| `docs/ARCHITECTURE.md` | how the app works inside |
| `CLAUDE.md` | the briefing Claude Code reads every time it starts in this folder |
| `Open in Claude Code.cmd` | opens Claude Code in this folder (double-click) |

## Good to know

- The version inside Claude keeps working as before; this folder is a separate copy.
- Prices don't refresh by themselves yet; setting that up on your server is one of the first steps.
  Until then, ask Claude Code to "refresh the prices" (it downloads about 370 MB).
- The price data from cijene.dev is free for personal, non-commercial use.
