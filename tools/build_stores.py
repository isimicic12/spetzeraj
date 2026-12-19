"""Build app/data/stores.json: stores of the 8 chains with coordinates, for "Trgovine u blizini".

    python -X utf8 tools/build_stores.py                 # newest downloads/*.zip (or the default below)
    python -X utf8 tools/build_stores.py --zip C:/Users/me/Downloads/2026-12-13.zip

Store lists (address, city, zip; no coordinates) come from a cijene.dev daily archive
(<chain>/stores.csv). Coordinates come from OpenStreetMap through the Overpass API: one query
per chain, cached in tools/overpass_cache/<chain>.json, so reruns need no network.
(cijene.dev's own /v1/<chain>/stores/ endpoint has coordinates but needs an API key; checked once per run.)

Output: a compact JSON array of {"c": chain, "n": name|null, "a": street, "t": city, "z": zip|null,
"lat", "lon", "x": true only when there are no coordinates (shown by city only)}; null fields are left out.
Written only when at least MIN_LOCATED stores have coordinates; built to a temp file first.
"""
import sys, re, json, csv, io, time, zipfile, argparse, unicodedata, urllib.request, urllib.parse, urllib.error
from pathlib import Path

for _s in (sys.stdout, sys.stderr):  # Windows consoles: never crash on a Croatian letter
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

ROOT = Path(__file__).resolve().parent.parent
UA = "popis-za-kupovinu/1.0 (personal, non-commercial shopping list)"
DEFAULT_ZIP = Path("C:/Users/user/Downloads/2026-12-13.zip")
OVERPASS = "https://overpass-api.de/api/interpreter"
CACHE = ROOT / "tools" / "overpass_cache"
MIN_LOCATED = 800
# chain code -> regex on OSM name/brand (case-insensitive)
CHAINS = {"konzum": "konzum", "lidl": "lidl", "plodine": "plodine", "spar": "spar", "kaufland": "kaufland",
          "tommy": "tommy", "studenac": "studenac", "eurospin": "eurospin"}

def fold(s):
    s = unicodedata.normalize("NFD", (s or "").lower()).replace("đ", "d")
    return "".join(c for c in s if unicodedata.category(c) != "Mn")

STREET_NOISE = {"ulica", "ul", "trg", "cesta", "put", "obala", "setaliste", "avenija", "bb", "dr", "sv", "kralja", "bana", "brace"}
def street_key(a):
    """Folded street tokens without 'ulica', house numbers and one-letter bits, e.g. {'franje', 'tudmana'}."""
    toks = re.findall(r"[a-z]+", re.sub(r"\d+[a-z]?\b", " ", fold(a)))
    return {t for t in toks if len(t) > 1 and t not in STREET_NOISE}

def get(url, data=None, timeout=180):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()

def api_has_free_coords():
    """One cheap probe: does cijene.dev v1 give store coordinates without a key?"""
    try:
        d = json.loads(get("https://api.cijene.dev/v1/konzum/stores/", timeout=30))
        stores = d.get("stores") or []
        return bool(stores and stores[0].get("lat") is not None)
    except urllib.error.HTTPError as e:
        print(f"cijene.dev v1 stores endpoint needs an API key (HTTP {e.code}); using OpenStreetMap/Overpass instead.")
    except Exception as e:
        print(f"cijene.dev v1 API not reachable ({e}); using OpenStreetMap/Overpass instead.")
    return False

def overpass(chain, rx):
    f = CACHE / f"{chain}.json"
    if f.is_file():
        return json.loads(f.read_text(encoding="utf-8"))["elements"]
    q = (f'[out:json][timeout:170];area["ISO3166-1"="HR"]->.hr;'
         f'(nwr["shop"]["name"~"{rx}",i](area.hr);nwr["shop"]["brand"~"{rx}",i](area.hr););out center tags;')
    for attempt in (1, 2, 3):
        try:
            raw = get(OVERPASS, data=urllib.parse.urlencode({"data": q}).encode())
            break
        except urllib.error.HTTPError as e:
            if attempt == 3 or e.code not in (429, 502, 504):
                raise
            print(f"  Overpass {e.code} for {chain}, retrying in 30 s", file=sys.stderr)
            time.sleep(30)
    data = json.loads(raw)
    CACHE.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    time.sleep(5)   # Overpass fair use
    return data["elements"]

def read_stores(z, chain):
    rows = list(csv.DictReader(io.StringIO(z.read(f"{chain}/stores.csv").decode("utf-8", "replace"))))
    return [{"a": r["address"].strip(), "t": r["city"].strip(), "z": r["zipcode"].strip() or None} for r in rows if r["city"].strip()]

def osm_entry(e):
    t = e.get("tags", {})
    lat, lon = (e.get("lat"), e.get("lon")) if "lat" in e else (e.get("center", {}).get("lat"), e.get("center", {}).get("lon"))
    street = " ".join(x for x in (t.get("addr:street"), t.get("addr:housenumber")) if x)
    return {"n": t.get("name"), "a": street, "t": t.get("addr:city") or t.get("addr:place") or "", "z": t.get("addr:postcode"),
            "lat": lat, "lon": lon}

def build_chain(chain, cij, elements):
    osm = [osm_entry(e) for e in elements]
    osm = [o for o in osm if o["lat"] is not None]
    used, out = set(), []
    for s in cij:
        sk, best, score = street_key(s["a"]), None, 0
        for i, o in enumerate(osm):
            if i in used or not sk:
                continue
            same_place = (s["z"] and o["z"] == s["z"]) or (o["t"] and fold(o["t"]) == fold(s["t"]))
            if not same_place:
                continue
            ok = street_key(o["a"]) if o["a"] else set()
            sc = len(sk & ok) / len(sk | ok) if ok else 0
            if sc > score:
                best, score = i, sc
        if best is not None and score >= 0.5:
            used.add(best)
            o = osm[best]
            out.append({"c": chain, "n": o["n"], "a": s["a"], "t": s["t"], "z": s["z"] or o["z"], "lat": round(o["lat"], 5), "lon": round(o["lon"], 5)})
        else:
            out.append({"c": chain, "n": None, "a": s["a"], "t": s["t"], "z": s["z"], "lat": None, "lon": None, "x": True})
    extra = [{"c": chain, "n": o["n"], "a": o["a"], "t": o["t"], "z": o["z"], "lat": round(o["lat"], 5), "lon": round(o["lon"], 5)}
             for i, o in enumerate(osm) if i not in used]
    print(f"{chain:9s} cijene {len(cij):5d}  osm {len(osm):5d}  matched {len(used):5d}  unmatched {len(cij) - len(used):5d}")
    return out + extra

def main(argv=None):
    ap = argparse.ArgumentParser(description="Build app/data/stores.json (store coordinates) from cijene.dev + OpenStreetMap.")
    ap.add_argument("--zip", help="cijene.dev daily archive (default: newest in downloads/, else the one in Downloads)")
    ap.add_argument("--out", default=str(ROOT / "app" / "data" / "stores.json"))
    a = ap.parse_args(argv)
    zpath = Path(a.zip) if a.zip else (max((ROOT / "downloads").glob("*.zip"), default=DEFAULT_ZIP))
    if not zpath.is_file():
        sys.exit(f"Stopped: there is no archive {zpath}")
    z = zipfile.ZipFile(zpath)
    if api_has_free_coords():   # shortcut: not implemented, the endpoint needs a key today; add a reader if that changes
        print("Note: cijene.dev v1 now serves store coordinates without a key; consider reading them directly.")
    stores = []
    for chain, rx in CHAINS.items():
        stores += build_chain(chain, read_stores(z, chain), overpass(chain, rx))
    located = sum(1 for s in stores if s["lat"] is not None)
    out = Path(a.out)
    tmp = out.with_name(out.name + ".new")
    tmp.parent.mkdir(parents=True, exist_ok=True)
    stores = [{k: v for k, v in s.items() if v is not None} for s in stores]   # drop nulls: ~100 KB smaller
    tmp.write_text(json.dumps(stores, ensure_ascii=False, separators=(",", ":")), encoding="utf-8", newline="\n")
    if located < MIN_LOCATED:
        tmp.unlink()
        sys.exit(f"Stopped: only {located} stores have coordinates (need {MIN_LOCATED}). {out.name} was not changed.")
    tmp.replace(out)
    print(f"Wrote {out} ({out.stat().st_size / 1024:.0f} KB): {len(stores)} stores, {located} with coordinates.")
    return 0

if __name__ == "__main__":
    assert street_key("Ulica Dr. Franje Tuđmana 30") == {"franje", "tudmana"}
    assert street_key("Zeleno Polje 8 A") == {"zeleno", "polje"}
    sys.exit(main())
