# Stock'n'Roll – Logo & Icons

Alle Grafiken sind als **Vektor (SVG)** nachgebaut und als **PNG mit
Transparenz** exportiert. Farben: Cyan `#22D3EE`, Hell-Cyan `#5EEBFF`,
Türkis `#2EE6C5`, Dunkel `#171C20`. Schrift: Inter Bold / Medium (als Pfade
eingebettet – keine Schriftinstallation nötig).

| Datei | Verwendung |
|---|---|
| `svg/logo-dark.svg`, `png/logo-dark.png` | Logo quer, für **dunkle** Hintergründe (Leuchteffekt) |
| `svg/logo-light.svg`, `png/logo-light.png` | Logo quer, für **helle** Hintergründe |
| `svg/logo-black.svg` / `logo-white.svg` | einfarbig (Druck, Etiketten, Gravur) |
| `svg/mark-neon.svg` | Bildzeichen mit Leuchteffekt (dunkle Hintergründe) |
| `svg/mark-flat.svg` | Bildzeichen ohne Leuchten (helle Hintergründe) |
| `svg/mark-black.svg` / `mark-white.svg` | Bildzeichen einfarbig |
| `png/app-icon-1024/512/192.png` | App-Icon (abgerundet) |
| `png/app-icon-maskable-512/192.png` | Android „maskable“ Icon (vollflächig, mit Schutzrand) |
| `png/apple-touch-icon.png` | iOS-Homescreen (180 px) |
| `favicon.ico`, `svg/favicon.svg`, `png/favicon-*.png` | Favicon (vereinfacht: Karton + Barcode, kräftige Linien) |
| `original-freigestellt/` | die ursprünglichen Entwürfe, freigestellt (nur wo sauber möglich) |

Die PNG-Größen lassen sich jederzeit neu erzeugen:

```bash
python branding/tools/generate_svgs.py          # SVGs neu bauen (fonttools nötig)
node branding/tools/export_png.js jobs.json     # SVG -> PNG (Playwright)
```
