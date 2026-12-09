#!/usr/bin/env python3
"""Build the Claude-Artifact page from index.html.

The artifact is published from files: index.html (this script's output) plus the
site's img/*.jpg, referenced by relative path, so nothing is inlined any more.
Head content of the real site (SEO meta, JSON-LD, canonical, favicon) is dropped;
only <title>, Google Fonts links, <style> and the <body> are kept, wrapped in a
complete document as the artifact server requires (DOCTYPE + claude:search meta).

    python3 tools/make_artifact.py /path/to/outdir
        -> outdir/index.html, and prints the list of img files to publish
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
outdir = Path(sys.argv[1])
outdir.mkdir(parents=True, exist_ok=True)

s = (ROOT / "index.html").read_text(encoding="utf-8")
imgs = json.loads(re.search(r"^const IMAGES = (\{.*?\n\});$", s, re.M | re.S).group(1))

fonts = "\n".join(re.findall(r"<link[^>]+fonts\.googleapis\.com[^>]*>", s))
style = re.search(r"<style>.*?</style>", s, re.S).group(0)
body = re.search(r"<body[^>]*>(.*)</body>", s, re.S).group(1)

SEARCH = (
    "Katalog des SS Wheels Felgenshop in der Schweiz: Felgen und Einzelteile mit Preisen und Fotos. "
    "Man filtert nach Zoll, Lochkreis, Marke und Zustand und öffnet ein Inserat für Details. "
    "Dunkles Showroom-Design im Stil von Tutti.ch, mit Hell/Dunkel-Umschalter. "
    "Auch bekannt als Felgen Katalog oder Felgenshop-Übersicht."
)
doc = f"""<!DOCTYPE html>
<html lang="de-CH">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>SS Wheels Katalog</title>
<meta name="claude:search" content="{SEARCH}" />
{fonts}
{style}
</head>
<body>
{body}
</body>
</html>
"""
(outdir / "index.html").write_text(doc, encoding="utf-8")
print(f"{outdir / 'index.html'}: {len(doc) / 1e3:.0f} KB, {len(imgs)} images")
print(json.dumps([{"as": v, "path": str(ROOT / v)} for v in imgs.values()]))
