#!/usr/bin/env python3
"""Sync the catalogue in index.html with the SS Wheels seller profile on Tutti.ch.

Tutti is the source of truth: prices follow Tutti, listings that are gone on
Tutti are removed, new Tutti listings are added.

    python3 tools/tutti_sync.py            # dry run: print the report, change nothing
    python3 tools/tutti_sync.py --apply    # write index.html / img/ and rebuild SEO + sitemap

Safety: a listing counts as gone only on HTTP 404 (twice in a row); any other
error (403, 429, 5xx, timeouts) is reported and the listing is left untouched.
With --apply the run aborts without changes if it looks like Tutti is blocking
us or the profile could not be read completely.

New listings are created heuristically (title, Zoll, Lochkreis, ET, Nabe, Marke,
Zustand, Beschreibung). They are fine to publish, but a human/Claude pass may
polish title, design and description - see .claude/skills/shop-sync/SKILL.md.
"""
import html
import io
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INDEX = ROOT / "index.html"
IMG = ROOT / "img"
SELLER_ID = "195497931795932194"
BASE = "https://www.tutti.ch"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
PAUSE = 0.8  # seconds between requests, Tutti answers 429 on bursts

APPLY = "--apply" in sys.argv


# ---------------------------------------------------------------- http
def get(url, binary=False, referer=None, tries=3):
    """Return (status, body). Retries 429/5xx/timeouts; 404 is returned as is."""
    last = (0, b"" if binary else "")
    for attempt in range(tries):
        req = urllib.request.Request(url, headers={
            "User-Agent": UA, "Accept-Language": "de-CH,de;q=0.9",
            **({"Referer": referer} if referer else {})})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                data = r.read()
                return r.status, (data if binary else data.decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return 404, b"" if binary else ""
            last = (e.code, b"" if binary else "")
        except Exception:
            last = (0, b"" if binary else "")
        time.sleep(2 * (attempt + 1))
    return last


def next_data(page_html):
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', page_html, re.S)
    return json.loads(m.group(1)) if m else None


def fetch_listing(lid):
    """-> ('ok', listing) | ('gone', None) | ('error', reason)"""
    time.sleep(PAUSE)
    status, page = get(f"{BASE}/de/vi/{lid}")
    if status == 404:
        time.sleep(PAUSE)
        status, page = get(f"{BASE}/de/vi/{lid}")  # confirm
        if status == 404:
            return "gone", None
    if status != 200:
        return "error", f"HTTP {status}"
    d = next_data(page)
    try:
        q = next(q for q in d["props"]["pageProps"]["dehydratedState"]["queries"]
                 if q["queryKey"][0] == "GetListingDetails")
        return "ok", {**q["state"]["data"]["listing"], "_buildId": d["buildId"], "_id": str(lid)}
    except Exception:
        return "error", "no listing data in page"


def seller_ids(build_id):
    ids, seen = [], set()
    for q in ["", "&o=2&sp=3", "&o=3&sp=3", "&o=4&sp=3"]:
        time.sleep(PAUSE)
        status, body = get(f"{BASE}/_next/data/{build_id}/de/seller.json?id={SELLER_ID}&lang=de{q}")
        if status != 200:
            if not q:
                return None
            break
        try:
            ls = json.loads(body)["pageProps"].get("listings") or []
        except Exception:
            break
        if not ls:
            break
        for l in ls:
            i = str(l.get("listingID") or l.get("id"))
            if i not in seen:
                seen.add(i)
                ids.append(i)
    return ids


# ---------------------------------------------------------------- index.html model
def load_block(s, name):
    m = re.search(r"const %s = \[\n(.*?)\n\];" % name, s, re.S)
    return m, [json.loads(l.strip().rstrip(",")) for l in m.group(1).strip().split("\n")]


def images_block(text):
    m = re.search(r"^const IMAGES = (\{.*?\n\});$", text, re.M | re.S)
    return m, json.loads(m.group(1))


def dump_images(d):
    lines = [f"  {json.dumps(k)}: {json.dumps(v)}" for k, v in d.items()]
    return "const IMAGES = {\n" + ",\n".join(lines) + "\n};"


def entry_line(d):
    return "  " + json.dumps(d, ensure_ascii=False) + ","


def tutti_id(it):
    m = re.search(r"/vi/(\d+)", it.get("tuttiLink", ""))
    return m.group(1) if m else None


def price_of(listing):
    digits = re.sub(r"[^\d]", "", listing.get("formattedPrice") or "")
    return int(digits) if digits else None


# ---------------------------------------------------------------- heuristics for new listings
BRANDS = [("BMW", r"\bBMW\b|\bAlpina\b|\bM[- ]?Technik\b|\bStyling\s*\d"), ("Mercedes-Benz", r"Mercedes|\bAMG\b"),
          ("Audi", r"\bAudi\b"), ("VW", r"\bVW\b|Volkswagen"), ("Seat", r"\bSeat\b|\bCupra\b"),
          ("Skoda", r"[SŠ]koda"), ("Porsche", r"Porsche"), ("Opel", r"\bOpel\b"), ("Ford", r"\bFord\b"),
          ("Honda", r"\bHonda\b"), ("Subaru", r"Subaru"), ("Toyota", r"Toyota"), ("Nissan", r"Nissan")]
DESIGNS = ["AC Schnitzer", "Alpina", "BBS", "OZ", "HAXER", "AXE", "Breyton", "Hartge", "Carline", "Work",
           "Rotiform", "Vossen", "Concaver", "YKW", "AZEV", "FFC", "FCC", "Iron Forged", "SS Wheels"]
FINISHES = [(r"vollchrom", "Vollchrom"), (r"silber poliert", "Silber poliert"),
            (r"(schwarz gl[äa]nzend|gl[äa]nzend schwarz)", "Schwarz glänzend"),
            (r"seidenglanz schwarz", "Seidenglanz schwarz"), (r"(matt ?schwarz|schwarz matt)", "Schwarz matt"),
            (r"anthrazit", "Anthrazit"), (r"bronze", "Bronze"), (r"gold", "Gold")]
BORES = r"\b(56\.1|57\.1|63\.4|64\.1|65\.1|66\.6|67\.1|71\.6|72\.6|73\.1|74\.1|78\.1)\b"
PCD = r"\b([3-6])\s*[x×]\s*(98|100|105|108|110|112|114[.,]3|115|118|120|127|130)\b"
FIT = r"(\d{1,2}(?:[.,]5)?)\s*J?\s*[x×]\s*(\d{2})\"?\s*ET\s*(\d{1,2})"
WHEEL_WORDS = r"\b(Felgen?|Räder|Sommerräder|Winterräder|Alufelgen|Wheels?|Kompletträder)\b"


def uniq(seq):
    out = []
    for x in seq:
        if x not in out:
            out.append(x)
    return out


def build_entry(listing, is_wheel, new_id):
    title = re.sub(r"\s+", " ", listing["localization"]["title"]).strip()
    body = listing["localization"].get("body") or ""
    text = title + "\n" + body
    props = {p.get("label"): (p.get("text") or p.get("value")) for p in (listing.get("properties") or [])}
    cond = props.get("Zustand") or ("Neu" if re.match(r"\s*neu", body, re.I) else "")
    brands = [n for n, rx in BRANDS if re.search(rx, text, re.I if n != "VW" else 0)]
    flat = re.sub(r"\s+", " ", body).strip()
    desc = flat if len(flat) <= 420 else flat[:420].rsplit(" ", 1)[0] + " …"
    e = {"id": new_id, "img": "tutti_" + listing["_id"], "title": title}
    if is_wheel:
        dia = [int(d) for d in uniq(re.findall(r"\b(1[4-9]|2[0-4])\s*(?:Zoll|\"|″)", text))]
        fits = [f"{a.replace(',', '.')}x{d} ET{et}" for a, d, et in re.findall(FIT, text)]
        if not dia:
            dia = sorted({int(d) for a, d, et in re.findall(FIT, text)})
        design = next((d for d in DESIGNS if re.search(r"\b" + re.escape(d) + r"\b", title, re.I)), "")
        sty = re.search(r"Styling\s*(\d+)", title, re.I)
        if sty:
            design = f"BMW Styling {sty.group(1)}"
        if not design:
            design = re.split(r"\s+(?:Design|Felgen?|Räder|\d)", title)[0].strip()
        finish = next((f for rx, f in FINISHES if re.search(rx, text, re.I)), "")
        bolts = [f"{a}×{b.replace('.', ',')}" for a, b in uniq(re.findall(PCD, text))]
        e.update({"design": design, "finish": finish, "diameters": dia,
                  "fitment": " / ".join(uniq(fits)[:2]),
                  "bolts": bolts, "bore": " / ".join(uniq(re.findall(BORES, text))[:2]),
                  "brands": brands, "date": "", "price": price_of(listing), "condition": cond,
                  "tuttiLink": f"{BASE}/de/vi/{listing['_id']}", "link": "", "fbLink": "", "desc": desc})
    else:
        e.update({"brands": brands[:2], "price": price_of(listing), "condition": cond,
                  "tuttiLink": f"{BASE}/de/vi/{listing['_id']}", "date": "", "desc": desc})
    return e


def save_image(listing, key):
    imgs = listing.get("images") or []
    if not imgs:
        return False
    time.sleep(PAUSE)
    status, data = get(imgs[0]["rendition"]["src"], binary=True, referer=BASE + "/")
    if status != 200 or not data:
        return False
    from PIL import Image
    im = Image.open(io.BytesIO(data)).convert("RGB")
    im.thumbnail((768, 768))
    IMG.mkdir(exist_ok=True)
    im.save(IMG / f"{key}.jpg", "JPEG", quality=80, optimize=True)
    return True


# ---------------------------------------------------------------- main
def probe():
    """Fail fast if Tutti blocks us (e.g. datacenter IPs) instead of crawling for minutes."""
    status, page = get(f"{BASE}/de/vi/83191947", tries=2)
    print(f"Tutti erreichbar? HTTP {status}", flush=True)
    if status not in (200, 404) or (status == 200 and not next_data(page)):
        print("ABBRUCH: Tutti liefert keine brauchbare Antwort (blockiert oder offline). Nichts geändert.")
        sys.exit(1)


def main():
    probe()
    s = INDEX.read_text(encoding="utf-8")
    wm, wheels = load_block(s, "WHEELS")
    pm, parts = load_block(s, "PARTS")
    site = {tutti_id(it): ("WHEELS", it) for it in wheels if tutti_id(it)}
    site.update({tutti_id(it): ("PARTS", it) for it in parts if tutti_id(it)})
    total = len(site)

    changed, gone, errors, build_id = [], [], [], None
    live = {}
    for n, (lid, (_, it)) in enumerate(site.items(), 1):
        if n % 10 == 0:
            print(f"  … {n}/{total} geprüft", flush=True)
        kind, val = fetch_listing(lid)
        if kind == "ok":
            live[lid] = val
            build_id = val["_buildId"]
            p = price_of(val)
            if p is not None and p != it.get("price"):
                changed.append((lid, it, p))
        elif kind == "gone":
            gone.append((lid, it))
        else:
            errors.append((lid, it["title"], val))

    feed = seller_ids(build_id) if build_id else None
    new_ids = [i for i in (feed or []) if i not in site]
    added = []
    for lid in new_ids:
        kind, val = fetch_listing(lid)
        if kind == "ok":
            added.append(val)
        else:
            errors.append((lid, "(neu)", val or kind))

    # -------- report
    print(f"Seite: {total} Inserate | Tutti-Profil: {len(feed) if feed is not None else '?'} Inserate")
    print(f"Preis geändert: {len(changed)}")
    for lid, it, p in changed:
        print(f"  {it['id']} {it['title']}: CHF {it.get('price')} -> {p}")
    print(f"Nicht mehr auf Tutti: {len(gone)}")
    for lid, it in gone:
        print(f"  {it['id']} {it['title']} ({lid})")
    print(f"Neu auf Tutti: {len(added)}")
    for l in added:
        print(f"  {l['_id']} {l['localization']['title']} – {l.get('formattedPrice')}")
    if errors:
        print(f"Übersprungen (Fehler): {len(errors)}")
        for e in errors:
            print("  ", *e)

    # -------- safety checks (always evaluated, abort only matters for --apply)
    problems = []
    if feed is None:
        problems.append("Verkäuferprofil konnte nicht gelesen werden")
    elif len(feed) < 0.5 * total:
        problems.append(f"Profil liefert nur {len(feed)} Inserate (Seite hat {total})")
    if len(errors) > max(3, total * 0.1):
        problems.append(f"zu viele Abruf-Fehler ({len(errors)})")
    if len(gone) > max(8, total * 0.25):
        problems.append(f"ungewöhnlich viele entfernte Inserate ({len(gone)})")
    if problems:
        print("\nABBRUCH:", "; ".join(problems))
        sys.exit(1)

    if not (changed or gone or added):
        print("\nNichts zu tun – Shop stimmt mit Tutti überein.")
        return
    if not APPLY:
        print("\n(Probelauf – mit --apply werden die Änderungen geschrieben.)")
        return

    # -------- apply
    def replace_line(old, new):
        nonlocal s
        a, b = entry_line(old), (entry_line(new) if new else "")
        assert s.count(a + "\n") == 1, f"line for {old['id']} not found"
        s = s.replace(a + "\n", (b + "\n") if b else "", 1)

    gone_imgs = []
    for lid, it, p in changed:
        new = dict(it)
        new["price"] = p
        replace_line(it, new)
    for lid, it in gone:
        replace_line(it, None)
        gone_imgs.append(it["img"])

    next_w = max([int(i["id"][1:]) for i in wheels] + [0])
    next_p = max([int(i["id"][1:]) for i in parts] + [0])
    new_w, new_p, new_imgs = [], [], {}
    for l in reversed(added):  # oldest first, so newest ends up on top
        title = l["localization"]["title"]
        body = l["localization"].get("body") or ""
        is_wheel = bool(re.search(WHEEL_WORDS, title, re.I)) and bool(
            re.search(r"(Zoll|\"|″)|ET\s*\d", title + " " + body))
        # e.g. "HAXER 19 Zoll HX036 5x120", "BBS LM Style 19 Zoll 5x112": size + bolt pattern in the title
        if not is_wheel and re.search(r"\b(1[4-9]|2[0-3])\s*(Zoll|\"|″)", title, re.I) and re.search(r"\b[45]\s*[x×]\s*1\d{2}", title):
            is_wheel = not re.search(r"Reifen|Pneu|Lenkrad|Fahrwerk|Auspuff|Diffusor", title, re.I)
        key = f"tutti_{l['_id']}"
        if not save_image(l, key):
            print(f"  Bild für {l['_id']} nicht ladbar – Inserat wird ohne Bild übersprungen")
            continue
        if is_wheel:
            next_w += 1
            new_w.insert(0, entry_line(build_entry(l, True, f"w{next_w}") | {"img": key}))
        else:
            next_p += 1
            new_p.insert(0, entry_line(build_entry(l, False, f"p{next_p}") | {"img": key}))
        new_imgs = {key: f"img/{key}.jpg", **new_imgs}
    if new_w:
        s = s.replace("const WHEELS = [\n", "const WHEELS = [\n" + "\n".join(new_w) + "\n", 1)
    if new_p:
        s = s.replace("const PARTS = [\n", "const PARTS = [\n" + "\n".join(new_p) + "\n", 1)
    m, imgs = images_block(s)
    still_used = {it["img"] for it in load_block(s, "WHEELS")[1] + load_block(s, "PARTS")[1]}
    for k in gone_imgs:
        if k not in still_used:  # never drop an image another listing still shows
            imgs.pop(k, None)
            if (IMG / f"{k}.jpg").exists():
                (IMG / f"{k}.jpg").unlink()
    s = s[: m.start()] + dump_images({**new_imgs, **imgs}) + s[m.end():]
    INDEX.write_text(s, encoding="utf-8")

    import subprocess
    subprocess.run([sys.executable, str(ROOT / "tools" / "build_seo.py")], check=True)
    print("\nÄnderungen geschrieben.")


if __name__ == "__main__":
    main()
