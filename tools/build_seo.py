#!/usr/bin/env python3
"""Regenerate the SEO parts of the site from WHEELS / PARTS in index.html.

Run after every change to the inventory (Tutti sync, price edits, ...):

    python3 tools/build_seo.py

Writes:
  index.html, between marker comments:
    <!--SEO:LD-->   ... <!--/SEO:LD-->     JSON-LD ItemList (Product + Offer, url = item page)
    <!--SEO:LIST--> ... <!--/SEO:LIST-->   static, crawlable catalogue list linking every item page
    /*SEO:URLS*/    ... /*/SEO:URLS*/      ITEM_URLS map (id -> item page) for the catalogue JS
  felgen/<slug>/index.html, einzelteile/<slug>/index.html   one static page per listing
  felgen/index.html, einzelteile/index.html                 category overview pages
  404.html
  sitemap.xml   every page with its image; lastmod only moves when a page's content changes
                (kept in tools/seo_state.json)
"""
import hashlib
import html
import json
import re
import shutil
import sys
from datetime import date
from pathlib import Path

try:
    from PIL import Image
except ImportError:  # sizes are optional
    Image = None

ROOT = Path(__file__).resolve().parent.parent
SITE = "https://ss.wheels-felgenshop.ch"
INDEX = ROOT / "index.html"
STATE = ROOT / "tools" / "seo_state.json"
TODAY = date.today().isoformat()
CATS = {
    "felgen": {"dir": "felgen", "name": "Felgen", "h1": "Felgen Katalog", "one": "Felgensatz"},
    "teile": {"dir": "einzelteile", "name": "Einzelteile", "h1": "Einzelteile & Reifen", "one": "Einzelteil"},
}
SHOP = {
    "instagram": "https://www.instagram.com/ss.wheels_felgenshop/",
    "email": "ss.wheels@outlook.com",
    "tutti": "https://www.tutti.ch/de/seller?id=195497931795932194",
    "facebook": "https://www.facebook.com/marketplace/profile/100091769356071/",
}
FONTS = ('<link rel="preconnect" href="https://fonts.googleapis.com" />\n'
         '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />\n'
         '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Archivo:wght@600;700;800'
         '&family=IBM+Plex+Mono:wght@400;500&family=IBM+Plex+Sans:wght@400;500;600&display=swap" />')
esc = html.escape


# ---------------------------------------------------------------- data
def load(s, name):
    m = re.search(r"const %s = \[\n(.*?)\n\];" % name, s, re.S)
    return [json.loads(l.strip().rstrip(",")) for l in m.group(1).strip().split("\n")]


def images(s):
    m = re.search(r"^const IMAGES = (\{.*?\n\});$", s, re.M | re.S)
    return json.loads(m.group(1))


def chf(n):
    return "CHF " + f"{n:,}".replace(",", "'")


def price_txt(it):
    return chf(it["price"]) if it.get("price") is not None else "Preis auf Anfrage"


def condition_url(c):
    c = (c or "").lower()
    if c.startswith("neu"):
        return "https://schema.org/NewCondition"
    if "gebraucht" in c:
        return "https://schema.org/UsedCondition"
    return None


def slugify(t):
    t = t.lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss"), ("×", "x"), ("é", "e"), ("è", "e"),
                 ("š", "s"), ("+", " und ")):
        t = t.replace(a, b)
    t = re.sub(r"(\d),(\d)", r"\1.\2", t)
    t = re.sub(r"[^a-z0-9.]+", "-", t)
    t = re.sub(r"(?<![0-9])\.|\.(?![0-9])", "-", t)
    return re.sub(r"-{2,}", "-", t).strip("-")[:80].strip("-")


def assign_urls(wheels, parts):
    """id -> path like /felgen/bbs-lm-design-19-zoll-5x112/"""
    out = {}
    for cat, items in (("felgen", wheels), ("teile", parts)):
        base = {}
        for it in items:
            t = it["title"]
            if cat == "felgen":
                if it.get("diameters") and "zoll" not in t.lower():
                    t += " " + "-".join(str(d) for d in it["diameters"]) + " zoll"
                for b in it.get("bolts") or []:
                    bb = b.replace("×", "x").replace(",", ".")
                    if bb not in t.lower().replace("×", "x").replace(",", "."):
                        t += " " + bb
            base[it["id"]] = slugify(t) or it["id"]
        counts = {}
        for v in base.values():
            counts[v] = counts.get(v, 0) + 1
        for it in items:
            sl = base[it["id"]]
            if counts[sl] > 1:
                sl = f"{sl}-{it['id']}"
            out[it["id"]] = f"/{CATS[cat]['dir']}/{sl}/"
    return out


def img_size(src):
    if not Image:
        return None
    try:
        with Image.open(ROOT / src) as im:
            return im.size
    except Exception:
        return None


def specs(it, cat):
    rows = []
    if cat == "felgen":
        rows += [("Design", it.get("design")), ("Zustand", it.get("condition")), ("Oberfläche", it.get("finish"))]
        d = it.get("diameters") or []
        rows.append(("Durchmesser", " / ".join(f"{x} Zoll" for x in d)))
        rows.append(("Dimension / ET", it.get("fitment")))
        rows.append(("Lochkreis", " / ".join(it.get("bolts") or [])))
        rows.append(("Nabenbohrung", f"Ø {it['bore']} mm" if it.get("bore") else ""))
        rows.append(("Passend für", ", ".join(it.get("brands") or [])))
    else:
        rows += [("Zustand", it.get("condition")), ("Passend für", ", ".join(it.get("brands") or []))]
    rows.append(("Preis", price_txt(it)))
    return [(k, v) for k, v in rows if v]


def meta_desc(it, cat):
    bits = []
    if cat == "felgen":
        if it.get("diameters"):
            bits.append("/".join(map(str, it["diameters"])) + " Zoll")
        if it.get("bolts"):
            bits.append("Lochkreis " + " / ".join(it["bolts"]))
        if it.get("fitment"):
            bits.append(it["fitment"])
    if it.get("condition"):
        bits.append(it["condition"])
    bits.append(price_txt(it))
    head = f"{it['title']}: " + ", ".join(bits) + ". "
    d = head + (it.get("desc") or "")
    if len(d) > 158:
        d = d[:155].rsplit(" ", 1)[0].rstrip(",.;:–-") + " …"
    return d


def related(it, items, n=4):
    def score(o):
        s = 0
        if it.get("design") and o.get("design") == it.get("design"):
            s += 3
        s += 2 * bool(set(o.get("diameters") or []) & set(it.get("diameters") or []))
        s += 2 * bool(set(o.get("bolts") or []) & set(it.get("bolts") or []))
        s += bool(set(o.get("brands") or []) & set(it.get("brands") or []))
        return s
    others = [o for o in items if o["id"] != it["id"]]
    return sorted(others, key=lambda o: -score(o))[:n]


# ---------------------------------------------------------------- page chrome
CSS = """
:root{--bg:#eceef1;--surface:#fff;--surface-2:#f4f5f7;--border:#dcdfe4;--ink:#1a1d23;--ink-2:#59616c;--ink-3:#868e99;
--accent:#d81f26;--accent-hover:#b8161d;--hero-bg:#101318;--hero-ink:#f3f5f7;--radius:10px;
--shadow:0 1px 2px rgba(20,24,31,.06),0 8px 24px rgba(20,24,31,.06)}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#0e1013;--surface:#171a1f;--surface-2:#1e2229;
--border:#2b3039;--ink:#e9ebee;--ink-2:#9aa2ad;--ink-3:#6f7883;--accent:#f5352c;--accent-hover:#ff4b42;
--shadow:0 1px 2px rgba(0,0,0,.4),0 8px 24px rgba(0,0,0,.34)}}
:root[data-theme="dark"]{--bg:#0e1013;--surface:#171a1f;--surface-2:#1e2229;--border:#2b3039;--ink:#e9ebee;--ink-2:#9aa2ad;
--ink-3:#6f7883;--accent:#f5352c;--accent-hover:#ff4b42;--shadow:0 1px 2px rgba(0,0,0,.4),0 8px 24px rgba(0,0,0,.34)}
*{box-sizing:border-box}html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.6 "IBM Plex Sans",system-ui,-apple-system,"Segoe UI",sans-serif}
h1,h2,h3{font-family:"Archivo",system-ui,sans-serif;margin:0;text-wrap:balance}a{color:inherit}
.wrap{max-width:1120px;margin:0 auto;padding:0 16px}
.top{background:var(--hero-bg);color:var(--hero-ink)}
.top .wrap{display:flex;align-items:center;gap:12px;height:60px}
.brand{font:800 1.15rem/1 "Archivo",sans-serif;letter-spacing:.04em;text-decoration:none}
.brand b{color:var(--accent)}.brand small{font:500 .7rem "IBM Plex Mono",monospace;letter-spacing:.12em;
text-transform:uppercase;color:#9aa4b2;margin-left:8px}
.top nav{margin-left:auto;display:flex;gap:16px;font-size:.9rem}.top nav a{text-decoration:none;color:#c9d0d8}
.top nav a:hover{color:#fff}
.crumbs{font:400 .78rem "IBM Plex Mono",monospace;color:var(--ink-3);margin:18px 0 12px;overflow-wrap:anywhere}
.crumbs a{text-decoration:none}.crumbs a:hover{color:var(--accent)}
.item{display:grid;grid-template-columns:minmax(0,1.1fr) minmax(0,1fr);gap:28px;background:var(--surface);
border:1px solid var(--border);border-radius:var(--radius);box-shadow:var(--shadow);overflow:hidden}
.item .media{background:var(--hero-bg);aspect-ratio:1/1}.item .media img{width:100%;height:100%;object-fit:cover;display:block}
.item .body{padding:24px 24px 24px 0;display:flex;flex-direction:column;gap:14px;min-width:0}
.item h1{font-size:1.7rem;line-height:1.2}
.price{font:700 1.6rem "Archivo",sans-serif;color:var(--accent)}
.desc{margin:0;color:var(--ink-2)}
table{width:100%;border-collapse:collapse;font-size:.9rem}
th,td{text-align:left;padding:7px 0;border-bottom:1px solid var(--border);vertical-align:top}
th{width:38%;color:var(--ink-3);font-weight:500}
.actions{display:flex;flex-wrap:wrap;gap:8px}
.btn{display:inline-flex;align-items:center;gap:6px;padding:10px 14px;border-radius:8px;font-weight:600;
font-size:.9rem;text-decoration:none;border:1px solid var(--border);background:var(--surface-2)}
.btn:hover{border-color:var(--accent)}
.btn-primary{background:var(--accent);border-color:var(--accent);color:#fff}.btn-primary:hover{background:var(--accent-hover)}
.note{font-size:.76rem;color:var(--ink-3);margin:0}
h2.sec{font-size:1.2rem;margin:36px 0 14px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:14px;margin-bottom:12px}
.card{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);overflow:hidden;
text-decoration:none;display:flex;flex-direction:column;box-shadow:var(--shadow)}
.card:hover{border-color:var(--accent)}
.card img{width:100%;aspect-ratio:1/1;object-fit:cover;display:block;background:var(--hero-bg)}
.card .t{padding:10px 12px 12px;display:flex;flex-direction:column;gap:4px}
.card h3{font-size:.95rem;line-height:1.3}.card .m{font-size:.8rem;color:var(--ink-3)}
.card .p{font-weight:700;color:var(--accent)}
.intro{color:var(--ink-2);max-width:760px}
.page-h1{font-size:1.8rem;margin:6px 0 10px}
footer{margin-top:48px;padding:28px 0 36px;border-top:1px solid var(--border);font-size:.85rem;color:var(--ink-2)}
footer .wrap{display:flex;flex-wrap:wrap;gap:8px 22px}
@media (max-width:760px){.item{grid-template-columns:1fr;gap:0}.item .body{padding:18px 16px 20px}
.item h1{font-size:1.4rem}.top nav a.hide-s{display:none}}
"""


def page(title, desc, path, body, ld, og_image=None, robots="index, follow, max-image-preview:large"):
    url = SITE + path
    og = og_image or f"{SITE}/og-image.png"
    lds = "\n".join('<script type="application/ld+json">\n' + json.dumps(x, ensure_ascii=False, indent=1)
                    + "\n</script>" for x in ld)
    return f"""<!DOCTYPE html>
<html lang="de-CH">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}" />
<meta name="robots" content="{robots}" />
<link rel="canonical" href="{url}" />
<link rel="icon" type="image/png" href="/apple-touch-icon.png" />
<link rel="apple-touch-icon" href="/apple-touch-icon.png" />
<meta property="og:type" content="website" />
<meta property="og:site_name" content="SS Wheels Felgenshop" />
<meta property="og:locale" content="de_CH" />
<meta property="og:title" content="{esc(title)}" />
<meta property="og:description" content="{esc(desc)}" />
<meta property="og:url" content="{url}" />
<meta property="og:image" content="{og}" />
<meta name="twitter:card" content="summary_large_image" />
{FONTS}
<style>{CSS}</style>
{lds}
</head>
<body>
<header class="top"><div class="wrap">
  <a class="brand" href="/">SS<b>·</b>WHEELS<small>Felgenshop</small></a>
  <nav><a href="/felgen/">Felgen</a><a href="/einzelteile/">Einzelteile</a><a class="hide-s" href="/">Katalog</a></nav>
</div></header>
<main class="wrap">
{body}
</main>
<footer><div class="wrap">
  <strong>SS Wheels Felgenshop</strong><span>Felgen &amp; Einzelteile · Schweiz</span>
  <a href="{SHOP['instagram']}" rel="noopener">Instagram @ss.wheels_felgenshop</a>
  <a href="{SHOP['tutti']}" rel="noopener">Tutti.ch</a>
  <a href="mailto:{SHOP['email']}">{SHOP['email']}</a>
</div></footer>
</body>
</html>
"""


def card(it, urls, imgs, cat):
    src = imgs.get(it["img"])
    meta = []
    if cat == "felgen":
        if it.get("diameters"):
            meta.append("/".join(map(str, it["diameters"])) + " Zoll")
        if it.get("bolts"):
            meta.append(" / ".join(it["bolts"]))
    if it.get("condition"):
        meta.append(it["condition"])
    img = (f'<img src="/{esc(src)}" alt="{esc(it["title"])}" loading="lazy" width="400" height="400" />'
           if src else "")
    return (f'<a class="card" href="{urls[it["id"]]}">{img}<span class="t"><h3>{esc(it["title"])}</h3>'
            f'<span class="m">{esc(" · ".join(meta))}</span><span class="p">{esc(price_txt(it))}</span></span></a>')


def item_page(it, cat, items, urls, imgs):
    c = CATS[cat]
    path = urls[it["id"]]
    src = imgs.get(it["img"])
    img_url = f"{SITE}/{src}" if src else None
    size = img_size(src) if src else None
    wh = f' width="{size[0]}" height="{size[1]}"' if size else ""
    rows = "".join(f"<tr><th>{esc(k)}</th><td>{esc(str(v))}</td></tr>" for k, v in specs(it, cat))
    subj = f"Anfrage: {it['title']}"
    mail = (f"mailto:{SHOP['email']}?subject={esc(quote(subj))}"
            f"&amp;body={esc(quote('Hallo SS Wheels, ich interessiere mich für: ' + it['title'] + ' (' + SITE + path + ')'))}")
    tutti = (f'<a class="btn" href="{esc(it["tuttiLink"])}" rel="noopener">Auf Tutti ansehen</a>'
             if it.get("tuttiLink") else "")
    ig = f'<a class="btn" href="{esc(it["link"])}" rel="noopener">Auf Instagram ansehen</a>' if it.get("link") else ""
    fb = f'<a class="btn" href="{esc(it["fbLink"])}" rel="noopener">Auf Facebook ansehen</a>' if it.get("fbLink") else ""
    rel = related(it, items)
    note = ("Passform, Lochkreis und Verfügbarkeit bitte vor dem Kauf bestätigen."
            if cat == "felgen" else "Zustand und Kompatibilität bitte vor dem Kauf bestätigen.")
    body = f"""<nav class="crumbs" aria-label="Brotkrumen"><a href="/">Katalog</a> › <a href="/{c['dir']}/">{c['name']}</a> › {esc(it['title'])}</nav>
<article class="item">
  <div class="media">{f'<img src="/{esc(src)}" alt="{esc(it["title"])}"{wh} />' if src else ''}</div>
  <div class="body">
    <h1>{esc(it['title'])}</h1>
    <div class="price">{esc(price_txt(it))}</div>
    <p class="desc">{esc(it.get('desc') or '')}</p>
    <table><tbody>{rows}</tbody></table>
    <div class="actions">
      <a class="btn btn-primary" href="{SHOP['instagram']}" rel="noopener">Anfragen via Instagram</a>
      <a class="btn" href="{mail}">Per E-Mail anfragen</a>
      {tutti}{ig}{fb}
      <a class="btn" href="/#{it['id']}">Im Katalog öffnen</a>
    </div>
    <p class="note">{note} Artikel-Nr. {esc(it['id'])}.</p>
  </div>
</article>
{f'<h2 class="sec">Ähnliche {c["name"]}</h2><div class="grid">' + ''.join(card(o, urls, imgs, cat) for o in rel) + '</div>' if rel else ''}
<p><a class="btn" href="/{c['dir']}/">Alle {c['name']} ansehen</a></p>"""

    prod = {"@context": "https://schema.org", "@type": "Product", "name": it["title"],
            "description": it.get("desc") or it["title"], "sku": it["id"], "url": SITE + path}
    if img_url:
        prod["image"] = img_url
    if it.get("design"):
        prod["brand"] = {"@type": "Brand", "name": it["design"]}
    if it.get("price") is not None:
        offer = {"@type": "Offer", "priceCurrency": "CHF", "price": str(it["price"]),
                 "availability": "https://schema.org/InStock", "url": SITE + path,
                 "seller": {"@type": "AutoPartsStore", "name": "SS Wheels Felgenshop", "url": SITE + "/"}}
        cu = condition_url(it.get("condition"))
        if cu:
            offer["itemCondition"] = cu
        prod["offers"] = offer
    crumbs = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "Katalog", "item": SITE + "/"},
        {"@type": "ListItem", "position": 2, "name": c["name"], "item": f"{SITE}/{c['dir']}/"},
        {"@type": "ListItem", "position": 3, "name": it["title"], "item": SITE + path}]}
    title = f"{it['title']} – {price_txt(it)} | SS Wheels"
    return page(title, meta_desc(it, cat), path, body, [prod, crumbs], og_image=img_url)


def cat_page(cat, items, urls, imgs):
    c = CATS[cat]
    path = f"/{c['dir']}/"
    if cat == "felgen":
        dias = sorted({d for it in items for d in it.get("diameters") or []})
        intro = (f"{len(items)} Felgensätze von SS Wheels Felgenshop in der Schweiz, "
                 f"von {dias[0]} bis {dias[-1]} Zoll: Nachbau-Felgen im Design von BBS, BMW Styling, AMG und mehr, "
                 "dazu Original-Felgen und Kompletträder. Viele Sätze sind neu und mit CH-Gutachten erhältlich. "
                 "Jede Felge hat eine eigene Seite mit Dimension, Einpresstiefe (ET), Lochkreis und Preis.")
        title = "Felgen kaufen Schweiz – Felgen Katalog | SS Wheels Felgenshop"
    else:
        intro = (f"{len(items)} Einzelteile, Reifen und Zubehör von SS Wheels Felgenshop in der Schweiz – "
                 "mit Zustand, Kompatibilität und Preis auf einer eigenen Seite pro Artikel.")
        title = "Einzelteile, Reifen & Zubehör | SS Wheels Felgenshop"
    body = (f'<nav class="crumbs" aria-label="Brotkrumen"><a href="/">Katalog</a> › {c["name"]}</nav>'
            f'<h1 class="page-h1">{esc(c["h1"])}</h1><p class="intro">{esc(intro)}</p>'
            f'<div class="grid">' + "".join(card(it, urls, imgs, cat) for it in items) + "</div>"
            f'<p><a class="btn" href="/">Zum Katalog mit Filtern (Zoll, Lochkreis, Marke)</a></p>')
    ld = [{"@context": "https://schema.org", "@type": "CollectionPage", "name": c["h1"], "url": SITE + path,
           "mainEntity": {"@type": "ItemList", "numberOfItems": len(items), "itemListElement": [
               {"@type": "ListItem", "position": n + 1, "url": SITE + urls[it["id"]], "name": it["title"]}
               for n, it in enumerate(items)]}}]
    return page(title, intro[:158], path, body, ld)


def not_found():
    body = ('<h1 class="page-h1" style="margin-top:32px">Seite nicht gefunden</h1>'
            '<p class="intro">Dieses Inserat ist nicht mehr verfügbar oder die Adresse ist falsch. '
            'Der aktuelle Bestand ist im Katalog.</p>'
            '<p class="actions"><a class="btn btn-primary" href="/">Zum Katalog</a>'
            '<a class="btn" href="/felgen/">Alle Felgen</a><a class="btn" href="/einzelteile/">Alle Einzelteile</a></p>')
    return page("Seite nicht gefunden | SS Wheels Felgenshop", "Seite nicht gefunden.", "/404.html", body, [],
                robots="noindex, follow")


def quote(s):
    from urllib.parse import quote as q
    return q(s, safe="")


# ---------------------------------------------------------------- index.html blocks
def ld_product(it, imgs, pos, url):
    prod = {"@type": "Product", "name": it["title"], "description": it.get("desc") or it["title"], "url": url}
    if imgs.get(it["img"]):
        prod["image"] = f"{SITE}/{imgs[it['img']]}"
    if it.get("design"):
        prod["brand"] = {"@type": "Brand", "name": it["design"]}
    if it.get("price") is not None:
        offer = {"@type": "Offer", "priceCurrency": "CHF", "price": str(it["price"]),
                 "availability": "https://schema.org/InStock", "url": url, "seller": {"@id": f"{SITE}/#shop"}}
        cu = condition_url(it.get("condition"))
        if cu:
            offer["itemCondition"] = cu
        prod["offers"] = offer
    return {"@type": "ListItem", "position": pos, "item": prod}


def li(it, url):
    bits = []
    if it.get("diameters"):
        bits.append("/".join(str(d) for d in it["diameters"]) + " Zoll")
    if it.get("bolts"):
        bits.append("Lochkreis " + " / ".join(it["bolts"]))
    if it.get("condition"):
        bits.append(it["condition"])
    meta = ", ".join(bits)
    return (f'      <li><a href="{url}"><strong>{esc(it["title"])}</strong></a>'
            + (f" – {esc(meta)}" if meta else "") + f" – {price_txt(it)}</li>")


def replace_block(s, name, body, js=False):
    o, c = (r"/\*SEO:%s\*/", r"/\*/SEO:%s\*/") if js else (r"<!--SEO:%s-->", r"<!--/SEO:%s-->")
    pat = re.compile("(" + o % name + ").*?(" + c % name + ")", re.S)
    if not pat.search(s):
        sys.exit(f"marker SEO:{name} not found in index.html")
    return pat.sub(lambda m: m.group(1) + ("" if js else "\n") + body + ("" if js else "\n") + m.group(2), s, count=1)


# ---------------------------------------------------------------- main
def main():
    s = INDEX.read_text(encoding="utf-8")
    wheels, parts = load(s, "WHEELS"), load(s, "PARTS")
    imgs = images(s)
    urls = assign_urls(wheels, parts)
    allitems = wheels + parts
    abs_url = {k: SITE + v for k, v in urls.items()}

    ld = {"@context": "https://schema.org", "@type": "ItemList", "name": "SS Wheels Felgenshop – Felgen Katalog",
          "numberOfItems": len(allitems),
          "itemListElement": [ld_product(it, imgs, n + 1, abs_url[it["id"]]) for n, it in enumerate(allitems)]}
    s = replace_block(s, "LD", '<script type="application/ld+json">\n'
                      + json.dumps(ld, ensure_ascii=False, indent=1) + "\n</script>")
    lst = ('    <h3><a href="/felgen/">Felgen Katalog – alle Felgen im Überblick</a></h3>\n    <ul>\n'
           + "\n".join(li(it, abs_url[it["id"]]) for it in wheels)
           + '\n    </ul>\n    <h3><a href="/einzelteile/">Einzelteile &amp; Reifen</a></h3>\n    <ul>\n'
           + "\n".join(li(it, abs_url[it["id"]]) for it in parts) + "\n    </ul>")
    s = replace_block(s, "LIST", lst)
    if "/*SEO:URLS*/" not in s:
        s = s.replace("const SHOP = {", "/*SEO:URLS*//*/SEO:URLS*/\n\nconst SHOP = {", 1)
    s = replace_block(s, "URLS", "const ITEM_URLS = " + json.dumps(abs_url, ensure_ascii=False) + ";", js=True)
    INDEX.write_text(s, encoding="utf-8")

    # static pages: wipe the generated folders and write them fresh
    pages = {}
    for cat, items in (("felgen", wheels), ("teile", parts)):
        d = ROOT / CATS[cat]["dir"]
        if d.exists():
            shutil.rmtree(d)
        pages[f"/{CATS[cat]['dir']}/"] = (cat_page(cat, items, urls, imgs), None)
        for it in items:
            src = imgs.get(it["img"])
            pages[urls[it["id"]]] = (item_page(it, cat, items, urls, imgs),
                                     (f"{SITE}/{src}", it["title"]) if src else None)
    for path, (doc, _) in pages.items():
        f = ROOT / path.strip("/") / "index.html"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(doc, encoding="utf-8")
    (ROOT / "404.html").write_text(not_found(), encoding="utf-8")

    # sitemap with stable lastmod
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    home_key = re.search(r"<!--SEO:LIST-->.*?<!--/SEO:LIST-->", s, re.S).group(0)
    entries = [("/", hashlib.sha1(home_key.encode()).hexdigest(), "1.0", None)]
    for path, (doc, img) in pages.items():
        entries.append((path, hashlib.sha1(doc.encode()).hexdigest(),
                        "0.8" if path.count("/") == 2 else "0.6", img))
    new_state, xml = {}, []
    for path, h, prio, img in entries:
        old = state.get(path)
        lm = old["d"] if old and old["h"] == h else TODAY
        new_state[path] = {"h": h, "d": lm}
        imgxml = ""
        if path == "/":
            imgxml = "".join(f"\n    <image:image><image:loc>{SITE}/{esc(imgs[it['img']])}</image:loc></image:image>"
                             for it in allitems if imgs.get(it["img"]))
        elif img:
            imgxml = (f"\n    <image:image><image:loc>{esc(img[0])}</image:loc>"
                      f"<image:title>{esc(img[1])}</image:title></image:image>")
        xml.append(f"  <url>\n    <loc>{SITE}{path}</loc>\n    <lastmod>{lm}</lastmod>\n"
                   f"    <priority>{prio}</priority>{imgxml}\n  </url>")
    STATE.write_text(json.dumps(new_state, ensure_ascii=False, indent=0, sort_keys=True) + "\n")
    (ROOT / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"\n'
        '        xmlns:image="http://www.google.com/schemas/sitemap-image/1.1">\n'
        + "\n".join(xml) + "\n</urlset>\n", encoding="utf-8")
    print(f"SEO rebuilt: {len(wheels)} Felgen, {len(parts)} Einzelteile, {len(entries)} URLs im Sitemap")


if __name__ == "__main__":
    main()
