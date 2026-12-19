---
name: shop-sync
description: Gleicht den SS-Wheels-Shop (index.html) mit dem Tutti-Profil ab - Preise, entfernte und neue Inserate - und veröffentlicht Website und Artifact. Verwenden, wenn der Nutzer "Shop/Store/Inserate aktualisieren" sagt.
---

# Shop mit Tutti abgleichen

**Regel: Tutti ist massgebend.** Die Website wird an Tutti angepasst, nie umgekehrt. Tutti selbst wird nicht verändert.

Der Abgleich läuft über `tools/tutti_sync.py` (nur Python + Pillow, kein Browser nötig). Es muss auf dem Mac
des Nutzers laufen: **Tutti blockiert Rechenzentrums-IPs (GitHub Actions bekommt HTTP 403)** - ein GitHub-Workflow
wurde deshalb am 2026-12-09 verworfen. Dieser Skill ist für den manuellen oder per Zeitplan gestarteten Lauf und
für das Nachpolieren neu angelegter Inserate.

## Ablauf

1. `git pull`.
2. Probelauf: `python3 tools/tutti_sync.py` – zeigt geänderte Preise, entfernte und neue Inserate, ändert nichts.
   - "Nichts zu tun" -> dem Nutzer kurz melden und aufhören.
   - "ABBRUCH: ..." -> Tutti blockiert evtl. oder das Profil war unvollständig. Nichts anwenden; per Browser
     (`mcp__Claude_Browser__*`, in-page `fetch` der Seite `https://www.tutti.ch/de/vi/<id>` -> `__NEXT_DATA__`)
     gegenprüfen. Ein 404 zählt nur als "weg", wenn er sich wiederholt; 403/429 heisst nur "gesperrt".
3. `python3 tools/tutti_sync.py --apply` schreibt `index.html`, `img/` und baut SEO + `sitemap.xml` neu.
4. **Neue Inserate prüfen und polieren** (IDs, die der Lauf neu vergeben hat, z. B. `w64`, `p10`):
   - Kategorie stimmt (Felgen -> `WHEELS`, alles andere -> `PARTS`; Lenkräder sind Einzelteile).
   - Titel kurz und sauber, `design`, `finish`, `fitment` (VA/HA), `bolts` (`5×120`), `bore`, `brands`, `condition`.
   - `desc` knapp und nur mit Fakten aus dem Tutti-Text, nichts erfinden.
   - Danach `python3 tools/build_seo.py` erneut ausführen.
     `build_seo.py` erzeugt auch die Einzelseiten (`felgen/<slug>/`, `einzelteile/<slug>/`), die Kategorieseiten,
     `404.html` und `sitemap.xml` (lastmod nur bei Änderung, Stand in `tools/seo_state.json`). Diese Ordner
     werden bei jedem Lauf komplett neu geschrieben – nie von Hand bearbeiten, alles mitcommitten.
5. Lokal prüfen: `python3 -m http.server 8765`, Seite öffnen, Anzahl Karten (Felgen + Einzelteile), keine kaputten
   Bilder (`img.complete && naturalWidth===0`), keine Konsolenfehler. Server wieder beenden.
6. Commit (Attribution-Zeile aus der Session-Anweisung anhängen) und `git push`, dann auf GitHub Pages warten:
   `gh api repos/yingsiulau/ss-wheels-katalog/pages/builds/latest --jq '.status+" "+.commit'` bis `built <sha>`
   (hängt der Build, `gh api -X POST repos/yingsiulau/ss-wheels-katalog/pages/builds`). Live prüfen mit curl.
7. Artifact aktualisieren: `python3 tools/make_artifact.py <scratchpad>/artifact_site` erzeugt `index.html`
   und gibt die Dateiliste (`img/*.jpg`) aus; mit `publish_files` auf Slug
   `7eed002b-38b1-4f2f-90b2-8fe1d60ef2c4` veröffentlichen (`base_version` via `get_artifact`;
   `mode: replace`, damit entfernte Bilder verschwinden). Firebase-Funktionen laufen im Artifact nicht (CSP) – bekannt.
8. Dem Nutzer auf Deutsch berichten: Preise geändert / entfernt / neu (mit Preis), Link
   https://ss.wheels-felgenshop.ch und Hinweis, dass das Bild pro Inserat nur das erste Tutti-Foto ist.

## Hinweise
- Bilder liegen als Dateien in `img/<key>.jpg`, `const IMAGES` ist eine mehrzeilige Map `"key": "img/key.jpg"`.
  Nie Base64 in `index.html` einbetten (Seite war 12,6 MB, Google indexierte sie nicht).
- Tutti blockiert Rechenzentren (403): `tools/tutti_sync.py` nie in CI/Cloud laufen lassen, nur lokal.
