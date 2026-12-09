#!/usr/bin/env python3
"""Build the Claude-Artifact fragment from index.html.

The Artifact viewer can't load the site's image files, so img/*.jpg are inlined
back into the IMAGES map as data: URIs. Head content (meta, JSON-LD, favicon) is
dropped; only <title>, Google Fonts links, <style> and the <body> content are kept.

    python3 tools/make_artifact.py /path/to/artifact_fragment.html
"""
import base64
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
out = Path(sys.argv[1])

s = (ROOT / "index.html").read_text(encoding="utf-8")
m = re.search(r"^const IMAGES = (\{.*?\n\});$", s, re.M | re.S)
imgs = json.loads(m.group(1))
inlined = {
    k: "data:image/jpeg;base64," + base64.b64encode((ROOT / v).read_bytes()).decode()
    for k, v in imgs.items()
}
s = s[: m.start()] + "const IMAGES = " + json.dumps(inlined, ensure_ascii=False) + ";" + s[m.end():]

fonts = re.findall(r"<link[^>]+fonts\.googleapis\.com[^>]*>", s)
style = re.search(r"<style>.*?</style>", s, re.S).group(0)
body = re.search(r"<body[^>]*>(.*)</body>", s, re.S).group(1)
out.write_text("<title>SS Wheels Katalog</title>\n" + "\n".join(fonts) + "\n" + style + "\n" + body, encoding="utf-8")
print(f"{out}: {out.stat().st_size / 1e6:.1f} MB")
