"""Build the shopping app's price files (app/data) from a cijene.dev daily archive.

Normal use - downloads the newest daily archive (about 370 MB) and updates app/data:
    python tools/build_prices.py

Use an archive you already have (its file name must contain the date):
    python tools/build_prices.py --zip C:/Users/me/Downloads/2026-12-17.zip

More options: --date YYYY-MM-DD (that day's archive instead of the newest),
--out DIR (default: app/data), --force (rebuild even if app/data already has that day).
Needs Python 3.9+ and pandas:  python -m pip install -r requirements.txt

Safe to run any time: the new files are built in a separate folder and checked first,
so a failed download or a broken archive never leaves the app without prices.
Downloads are kept in downloads/ - only the newest one, older ones are deleted.

Output files:
  meta.json   - {"v": 2, "date", "chains": [[code, label, letter], ...], "brands", "counts", "bytes", "source"}
  brands.json - brand names; the list index is the brand id used in the CSV files
  base.csv    - products sold by 2+ chains, plus unbarcoded/in-store products such as fresh food
  tail.csv    - barcoded products sold by one chain only
  CSV line (tab-separated, UTF-8, LF): barcode-or-empty TAB name TAB prices TAB brand-id-or-empty
  prices like "a329c319": chain letter + median current shelf price in cents across that
  chain's stores (sale price if lower; stores marking the product unavailable are skipped).

Price data: cijene.dev - free for non-commercial use; a commercial app needs their paid plan.
"""
import sys, os, re, json, zipfile, unicodedata, shutil, time, argparse, urllib.request
from pathlib import Path

for _s in (sys.stdout, sys.stderr):  # Windows consoles: never crash on a Croatian letter
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

try:
    import pandas as pd
except ImportError:
    sys.exit("pandas is missing. Install it with:  python -m pip install -r requirements.txt")

ROOT = Path(__file__).resolve().parent.parent
LIST_URL = "https://api.cijene.dev/v0/list"
UA = "popis-za-kupovinu/1.0 (personal, non-commercial shopping list)"
MIN_BASE, MIN_TAIL = 20000, 20000   # fewer products than this means a broken archive

class BuildError(Exception):
    pass

CHAINS = [("konzum", "Konzum"), ("lidl", "Lidl"), ("plodine", "Plodine"), ("spar", "Spar/Interspar"),
          ("kaufland", "Kaufland"), ("tommy", "Tommy"), ("studenac", "Studenac"), ("eurospin", "Eurospin")]
LETTERS = "abcdefgh"
EAN_RE = re.compile(r"^\d{8}$|^\d{12,14}$")

def gtin(b):
    """Return a scannable EAN-13/EAN-8, or None (in-store codes starting with 2 are chain-specific)."""
    b = (b or "").strip()
    if not EAN_RE.match(b):
        return None
    if len(b) == 14 and b.startswith("0"):
        b = b[1:]
    if len(b) == 12:
        b = "0" + b
    if len(b) not in (8, 13) or set(b) == {"0"}:
        return None
    if b[0] == "2" or (len(b) == 13 and b[:2] in ("02", "04")):
        return None
    return b

def case_score(s):
    letters = [c for c in s if c.isalpha()]
    return sum(c.islower() for c in letters) / len(letters) if letters else 0

def fold(s):
    s = unicodedata.normalize("NFD", (s or "").lower()).replace("đ", "d")
    return "".join(c for c in s if unicodedata.category(c) != "Mn")

JUNK = [re.compile(p, re.I) for p in (r"_OC\b", r"\s*\((?:pal\s*)?\d+\)", r"\s*-\d+/\d+-", r"^B_", r"\s+N$", r"^\*+")]
NOBRAND = {"#", "no brand", "nobrand", "bez marke", "n/a", "na", "-", "ostalo", "razno", "generic"}
def tidy(name, brand=""):
    name = re.sub(r"[\t\r\n]+", " ", name or "").strip()
    for j in JUNK:
        name = j.sub("", name)
    name = re.sub(r"\s+", " ", name).strip(" ,;-")
    if case_score(name) < 0.25:
        low = name.lower()
        name = low[:1].upper() + low[1:]
    b = (brand or "").strip()
    if fold(b) in NOBRAND:
        b = ""
    if b and fold(b) not in fold(name) and len(b) <= 24:
        if case_score(b) < 0.25:
            b = b.title()
        name = f"{name} · {b}"
    return name[:90]

# ---- brands: the chains fill the brand field very differently, so clean it, pick the
# best chain's value for each barcode, unify spellings, and fill gaps from product names
BRAND_PRIO = ["kaufland", "konzum", "lidl", "eurospin", "spar", "plodine", "tommy", "studenac"]
JUNKB = {"", "#", "-", "no brand", "nobrand", "amiga no brand", "n/a", "na", "ostalo", "razno", "generic", "bez marke",
         "x", "0", "nn", "nird", "karneval nird", "uvoz", "unos", "domace", "hrvatska", "italija", "kina"}
COMPANYISH = re.compile(r"(\bs\.?\s?p\.?\s?a\b|\bs\.?\s?r\.?\s?l\b|\bd\.?\s?o\.?\s?o\b|\bs\.?\s?a\.?\s?s\b|\bgmbh\b|\bltd\b|\binc\b|"
                        r"\bkft\b|\bgroup\b|international|commerce|distribucij|\bimport\b|\buvoz\b|\bunos\b|talent show|\bd\.?\s?d\.?$|"
                        r"\bs\.?\s?l\.?$|\bs\.?\s?a\.?$|\bsp\.?\s?z\b|regulated|\bukupno\b|fashion|moda\b)", re.I)
STOPB = {"mlijeko", "sir", "kruh", "home", "classic", "natur", "bio", "premium", "gold", "extra", "original", "fresh", "light",
         "mini", "maxi", "family", "kids", "baby", "deluxe", "delux", "best", "choice", "basic", "eco", "plus", "super", "dobro",
         "domaci", "nasa", "moja", "nase", "kraljica", "cokolada", "jogurt", "maslac", "voda", "sok", "kava", "caj", "salama",
         "sunka", "pivo", "vino", "ulje", "secer", "brasno", "riza", "tjestenina", "keksi", "classic", "alpsko", "bianco",
         "rosso", "nero", "red", "blue", "green", "white", "black", "bijeli", "crni", "zeleni", "plavi", "crveni", "art"}
bkey = lambda b: re.sub(r"[^a-z0-9]", "", fold(b))

def raw_brand(b, chain):
    b = re.sub(r"[®™`´\"#*]", "", b or "")
    b = re.sub(r"\s+", " ", b).strip(" ,.-'")
    if not b or fold(b) in JUNKB:
        return ""
    if chain == "studenac":
        if "robna marka" in fold(b):
            return "Studenac"
        b = re.split(r"\s*-\s*|\s+(?=(?:ukupno|uht|regulated|milk)\b)", b, flags=re.I)[0]
    elif chain == "plodine" and "-" in b:
        parts = [x.strip() for x in b.split("-") if x.strip()]
        good = [x for x in parts if not COMPANYISH.search(x) and fold(x) not in JUNKB]
        b = good[-1] if good else ""
    if not b or COMPANYISH.search(b):
        return ""
    b = b.strip(" ,.-")
    if len(bkey(b)) < 2 or fold(b) in JUNKB:
        return ""
    return b

def nice_brand(b):
    if case_score(b) >= 0.25:
        return b
    return " ".join(w[:1].upper() + w[1:].lower() if not re.fullmatch(r"[A-Z]{1,2}", w) else w for w in b.split(" "))

def weighed(unit, qty):
    u = (unit or "").strip().lower()
    q = (qty or "").strip().lower().replace(",", ".")
    return u == "kg" and q in ("", "1", "1.0", "1.00", "1 kg", "1.00 kg")

def build(zpath, outdir, date):
    """Build into outdir.new, check the result, then move the files into outdir (meta.json last)."""
    tmp = Path(str(outdir) + ".new")
    shutil.rmtree(tmp, ignore_errors=True)
    try:
        return _build(zpath, Path(outdir), tmp, date)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

def _build(zpath, outdir, tmp, date):
    z = zipfile.ZipFile(zpath)
    have = set(z.namelist())
    missing = [code for code, _ in CHAINS if f"{code}/products.csv" not in have or f"{code}/prices.csv" not in have]
    if missing:
        raise BuildError("the archive has no data for " + ", ".join(missing))
    merged, names, local, bcand = {}, {}, [], {}
    for ci, (code, label) in enumerate(CHAINS):
        L = LETTERS[ci]
        prod = pd.read_csv(z.open(f"{code}/products.csv"), dtype=str, keep_default_na=False,
                           usecols=["product_id", "barcode", "name", "brand", "unit", "quantity"])
        rb_cache = {}
        pr = pd.read_csv(z.open(f"{code}/prices.csv"), dtype=str, keep_default_na=False,
                         usecols=lambda c: c in ("product_id", "price", "special_price", "available"))
        if "available" in pr.columns:
            pr = pr[pr["available"] != "0"]
        p = pd.to_numeric(pr["price"].str.replace(",", "."), errors="coerce")
        sp = pd.to_numeric(pr["special_price"].str.replace(",", "."), errors="coerce")
        eff = sp.where((sp > 0) & (p.isna() | (sp <= p)), p)
        pr = pd.DataFrame({"product_id": pr["product_id"], "eff": eff})
        pr = pr[(pr["eff"] > 0) & (pr["eff"] < 3000)]
        med = pr.groupby("product_id")["eff"].median()
        prod = prod[prod["product_id"].isin(med.index)]
        seen_local = set()
        for pid, bc, name, brand, unit, qty in prod.itertuples(index=False):
            cents = int(round(float(med[pid]) * 100))
            rb = rb_cache.get(brand)
            if rb is None:
                rb = rb_cache[brand] = raw_brand(brand, code)
            nm = tidy(name, rb)
            if weighed(unit, qty) and "kg" not in fold(nm).split():
                nm += " (kg)"
            e = gtin(bc)
            if e:
                if rb:
                    bcand.setdefault(e, {}).setdefault(code, rb)
                d = merged.setdefault(e, {})
                if L not in d or cents < d[L]:
                    d[L] = cents
                names.setdefault(e, []).append((case_score(name) >= 0.25, len(nm), nm))
            else:
                k = fold(nm)
                if k in seen_local:
                    continue
                seen_local.add(k)
                local.append(("", nm, f"{L}{cents}", rb))
        print(f"{code:10s} done", file=sys.stderr)
    base, tail = list(local), []
    for e, d in merged.items():
        nm = sorted(names[e], key=lambda t: (not t[0], -t[1]))[0][2]
        bc_ = bcand.get(e, {})
        rb = next((bc_[c] for c in BRAND_PRIO if bc_.get(c)), "")
        row = (e, nm, "".join(f"{k}{d[k]}" for k in sorted(d)), rb)
        (base if len(d) >= 2 else tail).append(row)
    # unify spellings: one display name per key, preferring properly cased originals
    from collections import Counter, defaultdict
    disp, count = defaultdict(Counter), Counter()
    for r in base + tail:
        if r[3]:
            k = bkey(r[3]); count[k] += 1
            disp[k][nice_brand(r[3])] += 3 if case_score(r[3]) >= 0.25 else 1
    vocab = {k for k, n in count.items() if n >= 4 and len(k) >= 3 and k not in STOPB}
    maxn = 3
    def infer(name):
        w = re.findall(r"[a-z0-9]+", fold(name))
        for size in range(maxn, 0, -1):
            for i in range(len(w) - size + 1):
                k = "".join(w[i:i + size])
                if k in vocab:
                    return k
        return ""
    keyed = []
    for r in base + tail:
        k = bkey(r[3]) if r[3] else infer(r[1])
        keyed.append(k)
        if k:
            count[k] += 0
    order = [k for k, _ in Counter(k for k in keyed if k).most_common()]
    bid = {k: i for i, k in enumerate(order)}
    brands = [disp[k].most_common(1)[0][0] if disp[k] else k for k in order]
    out_rows = [(r[0], r[1], r[2], str(bid[k]) if k else "") for r, k in zip(base + tail, keyed)]
    base, tail = out_rows[:len(base)], out_rows[len(base):]
    base.sort(key=lambda r: (-len(re.findall("[a-h]", r[2])), r[1]))
    tail.sort(key=lambda r: r[0])
    if len(base) < MIN_BASE or len(tail) < MIN_TAIL:
        raise BuildError(f"only {len(base)} + {len(tail)} products came out of the archive, which looks broken")
    tmp.mkdir(parents=True)
    for fn, rows in (("base.csv", base), ("tail.csv", tail)):
        with open(tmp / fn, "w", encoding="utf-8", newline="\n") as f:
            for r in rows:
                f.write("\t".join(r) + "\n")
    with open(tmp / "brands.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump(brands, f, ensure_ascii=False, separators=(",", ":"))
    meta = {"v": 2, "date": date, "chains": [[c, l, LETTERS[i]] for i, (c, l) in enumerate(CHAINS)], "brands": len(brands),
            "counts": {"base": len(base), "tail": len(tail)},
            "bytes": {fn: (tmp / fn).stat().st_size for fn in ("base.csv", "tail.csv", "brands.json")},
            "source": "cijene.dev"}
    with open(tmp / "meta.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump(meta, f, ensure_ascii=False)
    outdir.mkdir(parents=True, exist_ok=True)
    for fn in ("base.csv", "tail.csv", "brands.json", "meta.json"):   # meta.json last: it announces the new data
        os.replace(tmp / fn, outdir / fn)
    return meta

# ---- getting the archive

def hr_date(d):
    y, m, dd = d.split("-")
    return f"{int(dd)}. {int(m)}. {y}."

def archives():
    """cijene.dev's list of daily archives, newest first."""
    req = urllib.request.Request(LIST_URL, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = json.load(r)
    arch = [a for a in data.get("archives", []) if a.get("url") and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(a.get("date", "")))]
    if not arch:
        raise BuildError("cijene.dev returned an empty list of archives")
    return sorted(arch, key=lambda a: a["date"], reverse=True)

def download(url, dest, size=None):
    """Download to dest (via dest.part, so a broken download never looks finished). Three attempts."""
    if dest.exists() and (not size or dest.stat().st_size == size) and zipfile.is_zipfile(dest):
        print(f"Using the archive downloaded earlier: {dest}")
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    for attempt in (1, 2, 3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=120) as r, open(part, "wb") as f:
                total = int(size or r.headers.get("Content-Length") or 0)
                got, shown = 0, -1
                while True:
                    chunk = r.read(1 << 20)
                    if not chunk:
                        break
                    f.write(chunk)
                    got += len(chunk)
                    if total and got * 20 // total != shown:
                        shown = got * 20 // total
                        print(f"  downloading {dest.name}: {got * 100 // total}% of {total / 1e6:.0f} MB", flush=True)
            if total and got != total:
                raise BuildError(f"the download stopped early ({got:,} of {total:,} bytes)")
            if not zipfile.is_zipfile(part):
                raise BuildError("the downloaded file is not a ZIP archive")
            os.replace(part, dest)
            return dest
        except Exception as e:
            print(f"  download attempt {attempt} of 3 failed: {e}", file=sys.stderr)
            if attempt == 3:
                part.unlink(missing_ok=True)
                raise BuildError(f"could not download {url} ({e})")
            time.sleep(15 * attempt)

def main(argv=None):
    ap = argparse.ArgumentParser(description="Update the shopping app's prices (app/data) from cijene.dev.")
    ap.add_argument("--zip", help="use this archive instead of downloading one (the file name must contain its date, like 2026-12-17.zip)")
    ap.add_argument("--date", help="YYYY-MM-DD: download that day's archive instead of the newest (with --zip: the archive's date)")
    ap.add_argument("--out", default=str(ROOT / "app" / "data"), help="where the price files go (default: app/data)")
    ap.add_argument("--downloads", default=str(ROOT / "downloads"), help="where downloaded archives are kept (default: downloads/)")
    ap.add_argument("--force", action="store_true", help="rebuild even if the price files are already from that day")
    a = ap.parse_args(argv)
    if a.date and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", a.date):
        ap.error("--date must look like 2026-12-17")
    out = Path(a.out).expanduser().resolve()
    try:
        have = json.loads((out / "meta.json").read_text(encoding="utf-8")).get("date")
    except Exception:
        have = None
    t0 = time.time()
    try:
        if a.zip:
            zpath = Path(a.zip).expanduser().resolve()
            if not zpath.is_file():
                raise BuildError(f"there is no file {zpath}")
            m = re.search(r"\d{4}-\d{2}-\d{2}", zpath.name)
            date = a.date or (m.group(0) if m else None)
            if not date:
                raise BuildError("can't tell which day this archive is from: rename it like 2026-12-17.zip, or add --date 2026-12-17")
        else:
            arch = archives()
            pick = next((x for x in arch if x["date"] == a.date), None) if a.date else arch[0]
            if not pick:
                raise BuildError(f"cijene.dev has no archive for {a.date} (the newest is {arch[0]['date']})")
            date = pick["date"]
            if date == have and not a.force:
                print(f"Already up to date: the app has the newest prices ({hr_date(date)}). Add --force to rebuild anyway.")
                return 0
            zpath = download(pick["url"], Path(a.downloads).expanduser().resolve() / f"{date}.zip", pick.get("size"))
        print(f"Building price files from {zpath.name} (about a minute)...", flush=True)
        meta = build(zpath, out, date)
        if not a.zip:   # keep only the newest download
            for old in zpath.parent.glob("*.zip"):
                if old != zpath:
                    old.unlink(missing_ok=True)
        print(f"Done in {time.time() - t0:.0f} s. Prices from {hr_date(date)} are in {out} "
              f"({meta['counts']['base']:,} + {meta['counts']['tail']:,} products, {meta['brands']:,} brands).")
        return 0
    except KeyboardInterrupt:
        print("\nStopped. The app's price files were not changed.", file=sys.stderr)
        return 130
    except Exception as e:
        print(f"Stopped: {e}. The app's price files were not changed.", file=sys.stderr)
        return 1

if __name__ == "__main__":
    sys.exit(main())
