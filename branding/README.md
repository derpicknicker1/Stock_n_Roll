# Stock'n'Roll – Logo & Icons

Grundlage sind die beiden Original-Bildzeichen in `quelle/` (transparente PNGs,
unverändert übernommen). Daraus erzeugt `tools/build_branding.py` alle
Varianten: zugeschnitten, skaliert (mit vormultipliziertem Alpha, keine Säume)
und mit Schriftzug (Inter Bold / Medium) kombiniert. Kein Vektor-Nachbau.

Farben: Cyan `#1FD5F2` (aus dem Logo entnommen), Icon-Hintergrund `#11181E`.

| Datei (`png/`) | Verwendung |
|---|---|
| `logo-dunkler-hintergrund(.png / -800.png)` | Logo quer, weiße Schrift – für dunkle Flächen |
| `logo-heller-hintergrund(…)` | Logo quer, dunkle Schrift – für helle Flächen |
| `logo-schwarz(…)` / `logo-weiss(…)` | einfarbig (Druck, Etiketten, Gravur) |
| `mark-farbig.png`, `mark-schwarz.png`, `mark-weiss.png` | Bildzeichen allein (+ `-256`-Varianten) |
| `app-icon-1024/512/192.png` | App-Icon, abgerundet |
| `app-icon-maskable-512/192.png` | Android „maskable“ (vollflächig, Motiv im Schutzbereich) |
| `apple-touch-icon.png` | iOS-Homescreen (180 px, iOS rundet selbst ab) |
| `app-icon-monochrom-1024.png` | App-Icon mit weißem Strich-Logo |
| `favicon-16…256.png`, `../favicon.ico` | Favicon mit dunklem Grund (bei 16 px noch erkennbar) |
| `favicon-transparent-32/64/256.png` | Favicon ohne Hintergrund |

Alle PNGs haben echte Transparenz (außer App-Icon-Flächen, die bewusst gefüllt sind).

Neu erzeugen, z. B. nach Austausch der Originale in `quelle/`:

```bash
pip install pillow
python branding/tools/build_branding.py
```

## In InvenTree

`build_branding.py` erzeugt zusätzlich `inventree/`:

| Datei | Wirkung |
|---|---|
| `inventree/logo.png` | Logo oben links in der Navigation (`INVENTREE_CUSTOM_LOGO`) |
| `inventree/splash.jpg` | Hintergrund der Anmeldeseite (`INVENTREE_CUSTOM_SPLASH`) |
| `inventree/favicon/*` | ersetzt InvenTrees Favicons/Homescreen-Icons (über Caddy) |

Eingebunden in `docker-compose.yml` (Server + Caddy) und `inventree/Caddyfile`.
`inventree/templates/favicon.html` verweist auf die Icons und stellt den Dark Mode
als Standard ein.

## Foto-Upload-Seite

`build_branding.py` legt außerdem `mcp-server/stocknroll_mcp/assets/` an
(`logo.png`, `favicon.ico`, `apple-touch-icon.png`). Der MCP-Server liefert diese
Dateien unter `/assets/…` für die Upload-Seite aus.
Der Instanzname „Stock'n'Roll“ wird vom Grundgerüst (`seed`) gesetzt.
Nach Änderungen: `python branding/tools/build_branding.py`, dann
`docker compose restart stocknroll-server stocknroll-proxy`.
