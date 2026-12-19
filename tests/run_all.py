"""Run every browser test against the app in app/.

    python tests/run_all.py

Prints PASS/FAIL per check and ends with ALL PASSED or a list of failures
(exit code 0 = everything passed). Screenshots of the last run go to tests/out/.
Needs:  python -m pip install -r requirements.txt   (and, if no Chrome or Edge is
installed:  python -m playwright install chromium)
"""
import asyncio, sys, time, traceback
from helpers import start_server
import test_server, test_main, test_brands, test_change, test_pwa, test_scan, test_household, test_history

SUITES = [("household server: rules, events, push", test_server),
          ("main features", test_main),
          ("brands, standard list, super ušteda", test_brands),
          ("change an item into a product, long press", test_change),
          ("standalone: storage, backup, offline", test_pwa),
          ("live camera scanning", test_scan),
          ("household: shared list, approval, offline queue", test_household),
          ("purchase history, nearby stores", test_history)]


def main():
    url = start_server()
    failed, t0 = [], time.time()
    for name, mod in SUITES:
        print(f"\n=== {name} ===", flush=True)
        try:
            fails = asyncio.run(mod.main(url))
        except Exception as e:  # a crash (timeout, missing element) counts as a failure, the rest still runs
            traceback.print_exc()
            fails = [f"crashed: {type(e).__name__}: {str(e).splitlines()[0][:200] if str(e) else ''}"]
        failed += [f"{name}: {f}" for f in fails]
    print(f"\nTook {time.time() - t0:.0f} s.")
    print("ALL PASSED" if not failed else "FAILED:\n  " + "\n  ".join(failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
