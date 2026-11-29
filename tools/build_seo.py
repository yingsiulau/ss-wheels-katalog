#!/usr/bin/env python3
"""Regenerate the SEO parts of index.html and sitemap.xml from WHEELS / PARTS.

Run after every change to the inventory (Tutti sync, price edits, ...):

    python3 tools/build_seo.py

Rewrites, between their marker comments in index.html:
  <!--SEO:LD-->      ... <!--/SEO:LD-->      JSON-LD ItemList (Product + Offer)
  <!--SEO:LIST-->    ... <!--/SEO:LIST-->    static, crawlable catalogue text
and writes sitemap.xml (homepage + image entries).
"""
import html
import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = "https://ss.wheels-felgenshop.ch"
INDEX = ROOT / "index.html"


def load(s, name):
    m = re.search(r"const %s = \[\n(.*?)\n\];" % name, s, re.S)
    return [json.loads(l.strip().rstrip(",")) for l in m.group(1).strip().split("\n")]


def images(s):
    m = re.search(r"^const IMAGES = (\{.*?\n\});$", s, re.M | re.S)
    return json.loads(m.group(1))


def chf(n):
    return "CHF " + f"{n:,}".replace(",", "'")


def condition_url(c):
    c = (c or "").lower()
    if c.startswith("neu"):
        return "https://schema.org/NewCondition"
    if "gebraucht" in c:
        return "https://schema.org/UsedCondition"
    return None


def product(it, imgs, pos):
    p = {
        "@type": "ListItem",
        "position": pos,
        "item": {
            "@type": "Product",
            "name": it["title"],
            "description": it.get("desc") or it["title"],
        },
    }
    prod = p["item"]
    if imgs.get(it["img"]):
        prod["image"] = f"{SITE}/{imgs[it['img']]}"
    if it.get("design"):
        prod["brand"] = {"@type": "Brand", "name": it["design"]}
    if it.get("price") is not None:
        offer = {
            "@type": "Offer",
            "priceCurrency": "CHF",
            "price": str(it["price"]),
            "availability": "https://schema.org/InStock",
            "url": f"{SITE}/",
            "seller": {"@id": f"{SITE}/#shop"},
        }
        cu = condition_url(it.get("condition"))
        if cu:
            offer["itemCondition"] = cu
        prod["offers"] = offer
    return p


def li(it):
    bits = []
    if it.get("diameters"):
        bits.append("/".join(str(d) for d in it["diameters"]) + " Zoll")
    if it.get("bolts"):
        bits.append("Lochkreis " + " / ".join(it["bolts"]))
    if it.get("condition"):
        bits.append(it["condition"])
    meta = ", ".join(bits)
    price = chf(it["price"]) if it.get("price") is not None else "Preis auf Anfrage"
    return f"      <li><strong>{html.escape(it['title'])}</strong>" + (
        f" – {html.escape(meta)}" if meta else ""
    ) + f" – {price}</li>"


def replace_block(s, name, body):
    pat = re.compile(r"(<!--SEO:%s-->).*?(<!--/SEO:%s-->)" % (name, name), re.S)
    if not pat.search(s):
        sys.exit(f"marker SEO:{name} not found in index.html")
    return pat.sub(lambda m: m.group(1) + "\n" + body + "\n" + m.group(2), s, count=1)


def main():
    s = INDEX.read_text(encoding="utf-8")
    wheels, parts = load(s, "WHEELS"), load(s, "PARTS")
    imgs = images(s)
    allitems = wheels + parts

    ld = {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "SS Wheels Felgenshop – Felgen Katalog",
        "numberOfItems": len(allitems),
        "itemListElement": [product(it, imgs, n + 1) for n, it in enumerate(allitems)],
    }
    ld_script = '<script type="application/ld+json">\n' + json.dumps(ld, ensure_ascii=False, indent=1) + "\n</script>"
    s = replace_block(s, "LD", ld_script)

    lst = (
        '    <h3>Felgen Katalog – alle Felgen im Überblick</h3>\n    <ul>\n'
        + "\n".join(li(it) for it in wheels)
        + "\n    </ul>\n"
        + '    <h3>Einzelteile &amp; Reifen</h3>\n    <ul>\n'
        + "\n".join(li(it) for it in parts)
        + "\n    </ul>"
    )
    s = replace_block(s, "LIST", lst)
    INDEX.write_text(s, encoding="utf-8")

    urls = []
    for it in allitems:
        src = imgs.get(it["img"])
        if src:
            urls.append(
                "    <image:image>\n"
                f"      <image:loc>{SITE}/{html.escape(src)}</image:loc>\n"
                f"      <image:title>{html.escape(it['title'])}</image:title>\n"
                "    </image:image>"
            )
    sitemap = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"\n'
        '        xmlns:image="http://www.google.com/schemas/sitemap-image/1.1">\n'
        "  <url>\n"
        f"    <loc>{SITE}/</loc>\n"
        f"    <lastmod>{date.today().isoformat()}</lastmod>\n"
        "    <changefreq>daily</changefreq>\n"
        "    <priority>1.0</priority>\n"
        + "\n".join(urls)
        + "\n  </url>\n</urlset>\n"
    )
    (ROOT / "sitemap.xml").write_text(sitemap, encoding="utf-8")
    print(f"SEO rebuilt: {len(wheels)} Felgen, {len(parts)} Einzelteile, {len(urls)} Bilder im Sitemap")


if __name__ == "__main__":
    main()
