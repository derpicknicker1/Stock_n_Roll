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
