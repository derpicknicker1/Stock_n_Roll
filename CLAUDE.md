# Stock'n'Roll – Entwicklungsstand und Kontext

Diese Datei fasst den Stand für neue Entwicklungs-Sessions zusammen. Claude Code
lädt sie automatisch. Sprache im Projekt: **Deutsch** (Code-Kommentare, Doku,
Ausgaben der Tools, Commit-Nachrichten).

## Ziel des Projekts

Self-hosted Inventar für Maker-Material (Schrauben, Magnete, Elektronik) auf
Basis von **InvenTree**. Der Kern ist ein eigener **MCP-Server**, über den Claude
(claude.ai, Desktop- und Handy-App) per Diktat Teile anlegt, sucht und
Bestand bucht. Weitere Bausteine:

- Lagerorte als Hierarchie (Raum/Regal/Box/Fach)
- QR-Etiketten für Boxen
- Android-App (offizielle InvenTree-App)
- Fotos und Lieferanten

Repo: https://github.com/derpicknicker1/Stock_n_Roll (Branch `main`,
MIT-Lizenz). Das MCP-Image ist öffentlich unter
`ghcr.io/derpicknicker1/stocknroll-mcp` (amd64 + arm64).

**Zielsystem des Nutzers:** Unraid 7.2.3 mit Docker Compose Manager. Ein
cloudflared-Container läuft dort bereits und leitet auf `UNRAID-IP:8180`
(InvenTree) und `:8181` (MCP) weiter. Ob der Stack beim Nutzer schon läuft,
ist nicht bestätigt – bei Problemen nachfragen.

## Aufbau

```
docker-compose.yml          Stack "stock-n-roll"; alle Container mit Präfix stocknroll-
  stocknroll-db             postgres:17
  stocknroll-cache          redis:7-alpine
  stocknroll-server         inventree/inventree:stable (getestet 1.7.5, API 570)
                            command: sh /stocknroll/start-server.sh
  stocknroll-worker         invoke worker
  stocknroll-proxy          caddy:alpine, Port ${INVENTREE_HTTP_PORT:-8180}:80
  stocknroll-mcp            ${MCP_IMAGE:-stocknroll-mcp:local}, build ./mcp-server, Port 8181:8000
  cloudflared               nur mit Profil "tunnel" (COMPOSE_PROFILES=tunnel)
.env.example                Vorlage; .env ist gitignored und wird NIE committet
inventree/
  inventree.env             feste Einstellungen (DB-/Cache-Host, X-Forwarded-*, Sprache de)
  Caddyfile                 HTTP-only; trusted_proxies private_ranges; Branding-Routen;
                            /media mit forward_auth /auth/
  start-server.sh           sammelt Static-Dateien einmal je INVENTREE_COMMIT_HASH ein
                            (invoke static --no-clear!), dann exec gunicorn
  templates/favicon.html    überschreibt InvenTrees Template: eigene Icons + Dark Mode als Standard + CSS gegen reines Blau
mcp-server/
  Dockerfile                python:3.13-slim, WORKDIR /app, FASTMCP_HOME=/state/fastmcp
  requirements.txt          fastmcp==4.2.6, httpx, pyyaml, uvicorn, python-multipart
  stocknroll_mcp/
    inventree.py            asynchroner httpx-Client (get/post/patch/delete/list mit Paginierung)
    service.py              Fachlogik, Klasse Inventar (Auflösen, Dubletten, Buchungen)
    server.py               FastMCP-App, INSTRUCTIONS (Regeln 1–9), 17 Tools, Auth, /health
    photos.py               Einmal-Upload-Links /foto/{token}, Seite + /assets/*
    seed.py                 spielt seed/grundgeruest.yaml ein
    token.py                fragt Admin-Login ab und erzeugt ein API-Token
    assets/                 logo.png, favicon.ico, apple-touch-icon.png (erzeugt)
  seed/grundgeruest.yaml    Einstellungen, Darstellung, 38 Attribute, 28 Kategorien;
                            wird per Volume nach /app/seed eingebunden
  tests/e2e_szenarien.py    End-to-End-Test gegen frisches System mit Seed
branding/
  quelle/                   ORIGINAL-Logos des Nutzers (PNG, farbig + monochrom)
  tools/build_branding.py   erzeugt ALLE Bilder deterministisch mit Pillow
  png/ inventree/ favicon.ico social-preview.png uebersicht.png vorschau-anmeldung.png
docs/
  SETUP-UNRAID.md           Schritt-für-Schritt für Unraid
  SETUP-DOCKER.md           andere Server (Tunnel, Caddy/nginx, nur LAN), Backup, Update
  bilder/                   Screenshots für die README
.github/workflows/mcp-image.yml   baut + pusht das MCP-Image (qemu, amd64+arm64) bei Änderung unter mcp-server/
```

## MCP-Server

**Tools:**

- *Lesen:* `search_parts`, `get_part`, `list_categories`, `find_locations`,
  `get_location_contents`, `inventory_report`, `low_stock`, `recent_movements`
- *Anlegen und Pflegen:* `create_category`, `create_location`, `create_part`,
  `update_part`, `set_supplier`, `photo_upload_link`
- *Buchen:* `add_stock`, `remove_stock`, `move_stock`

**Argumentnamen sind englisch** (z. B. `photo_upload_link(part=...)`), die
Ausgaben deutsch.

**Wichtige Logik in `service.py`:**

- *Auflösung:* Kategorie, Lagerort und Teil werden über Pfad, Pfadende oder
  Teilsequenz gefunden. Mehrdeutige Treffer lösen `Mehrdeutig` aus, fehlende
  `NichtGefunden` (mit Vorschlägen). Claude soll dann nachfragen, nicht raten.
- *Attribute:* `ensure_template` warnt bei ähnlichen Attributnamen (≥ 0,85).
  Attribute sind in InvenTree „Parameter“, die Schreibweise lautet
  „Name [Einheit]“.
- *Suche:* Parameterfilter laufen über `parameter_<id>[_gt|_gte|_lt|_lte|_ne|_icontains]`.
  InvenTree rechnet Einheiten selbst um (pint), z. B. `10 kohm` oder `1.5cm`.
- *`create_part`:* mit Dublettenprüfung (`force=true` umgeht sie). Das Ergebnis
  enthält ein Feld `foto`, damit Claude nach einem Foto fragt.
- *`create_location`:* legt fehlende Ebenen an und vergibt den Lagerort-Typ
  nach dem ersten Wort (Raum, Regal, Box, Fach …).
- *Buchungen:* über `/api/stock/add|remove|transfer/`, kein negativer Bestand.
- *Historie:* über `/api/audit/`, Modell `stock.stockitem`.

**Auth (`MCP_AUTH_MODE`):**

- `github` (Standard): FastMCP-`GitHubProvider` als OAuth-Proxy. Die
  Allowlist `GITHUB_ALLOWED_USERS` wird in einem überschriebenen
  `load_access_token` geprüft.
- `secret`: geheimer Pfad `/<MCP_SECRET_PATH>/mcp`.
- `none`: nur für lokale Tests.

**Fotos:** Bilder aus dem Claude-Chat lassen sich nicht an einen MCP-Server
übergeben, auch nicht als Base64. Deshalb erzeugt `photo_upload_link` einen
Einmal-Link:

- *Link:* HMAC-signiert, Gültigkeit `MCP_PHOTO_LINK_MINUTES` (Standard 15).
  Einmalnutzung über einen Nonce-Set im Speicher. Das Geheimnis liegt in
  `/state/link_secret`, der Link nutzt `MCP_PUBLIC_URL`.
- *Upload-Seite:* gebrandet und dunkel. Kamera (`capture=environment`),
  Dateiauswahl, Drag&Drop und Einfügen funktionieren. Bilder über 1,5 MB
  verkleinert das Skript im Browser auf höchstens 2560 px.
- *Speichern:* Das erste Bild wird per PATCH multipart `image` zum Hauptbild,
  weitere werden Anhänge über `/api/attachment/` (model_type part).
  Höchstens 10 Dateien zu je 25 MB.
- *Vorlage:* `PAGE`/`HEAD` in `photos.py` sind Templates für `str.format`.
  Geschweifte Klammern in CSS/JS deshalb verdoppeln, Platzhalter sind
  `{title}`, `{name}`, `{main_checked}`, `{max_files}`.
- *Nachfrage:* Nach `create_part` fragt Claude, ob ein Foto dazu soll – außer
  der Nutzer hat schon „mit Foto“ oder „ohne Foto“ gesagt (INSTRUCTIONS
  Regel 8/9).

## Branding

- **Quelle sind immer die Original-PNGs** in `branding/quelle/`. Der Nutzer hat
  einen SVG-Nachbau ausdrücklich abgelehnt („verwende die originale“), also
  nichts vektorisieren oder nachzeichnen.
- **Farben:** Cyan `#1FD5F2`, Hintergrund `#11181E`, Karten `#18222A`,
  Linien `#2A3842`. Schrift: Inter Bold/Medium.
- **Bilder neu erzeugen:** `python branding/tools/build_branding.py` (Pillow,
  Inter unter `/usr/share/fonts/opentype/inter`). Das Ergebnis ist
  deterministisch, also danach mit `git status` prüfen.
- **InvenTree:**
  - `INVENTREE_CUSTOM_LOGO=branding/logo.png` und
    `INVENTREE_CUSTOM_SPLASH=branding/splash.jpg`. Der Ordner
    `branding/inventree` wird nach `data/static/branding` eingebunden. Das
    Splash-Bild sucht InvenTree nur in den statischen Dateien.
  - Favicons liefert Caddy über `/static/img/favicon/*` und `/favicon.ico` aus.
  - **Dark Mode:** `favicon.html` setzt localStorage `scheme` (der Schlüssel
    von InvenTree!) und `mantine-color-scheme-value` auf `dark`, sofern noch
    nichts gespeichert ist.
  - **Akzentfarbe:** Der Seed setzt sie per PATCH `/api/user/profile/`
    `{"theme": {...primaryColor: cyan}}`, aber nur für den Token-Benutzer.
    Die Anmeldeseite bleibt blau, weil InvenTree die Farbe erst nach dem
    Login lädt.
  - **Reines Blau überschreiben:** Manche InvenTree-Icons tragen `stroke="blue"`
    bzw. `fill="blue"` als SVG-Attribut (z. B. das Hierarchie-Icon neben der
    Kategorie), Links ohne eigene Farbe erscheinen im Browser-Blau. Beides ist
    auf dunklem Grund kaum lesbar. `favicon.html` enthält dafür ein `<style>`:
    `[stroke="blue"]`/`[fill="blue"]` werden Cyan, `:where(a:link, a:visited)`
    nimmt die Akzentfarbe (Spezifität 0, damit Mantines eigene Link-Farben
    bleiben). CSS schlägt Präsentationsattribute. Nach Änderungen den Server
    neu starten (`docker compose restart stocknroll-server`), im Browser
    `Strg+F5`.
- Die InvenTree-Weboberfläche ist auf Handys gesperrt („Mobile viewport“), dort
  die App verwenden.

## Konventionen und Regeln

- **Sprache:** Deutsch für Ausgaben, Doku und Commit-Nachrichten.
- **Geheimnisse:** `.env`, Tokens und Passwörter nie committen. Das Repo ist
  dafür ausgelegt, öffentlich zu sein.
- **Pull Requests:** keine ohne ausdrücklichen Wunsch des Nutzers. Bisher wurde
  direkt auf `main` committet und gepusht, das war so gewollt.
- **Anleitungen aktuell halten:** Bei Änderungen am Stack immer beide
  Anleitungen anpassen: `docs/SETUP-UNRAID.md` und `docs/SETUP-DOCKER.md`.
- **Start-Befehle:** Die Doku verwendet `docker compose pull` und
  `docker compose up -d`. `--build` nur, wenn `MCP_IMAGE` leer ist, sonst
  überschreibt ein lokaler Build das gezogene Image unter gleichem Namen.
- **Static-Dateien:** `--clear` bei `invoke static` vermeiden, es löscht das
  eingebundene Branding.
- **Rechte:** Unraid nutzt UID 99/GID 100, die Container laufen trotzdem als
  root, das funktioniert.

## Lokal testen (Ablauf, der funktioniert hat)

Lokale `.env`: `INVENTREE_DATA_DIR=./data`,
`INVENTREE_SITE_URL=http://localhost:8180`,
`MCP_PUBLIC_URL=http://localhost:8181`, `MCP_AUTH_MODE=none`, `MCP_IMAGE=`
(leer = lokales Image `stocknroll-mcp:local`).

1. **Frisch starten:** `docker compose down; rm -rf ./data; docker compose up -d`.
   Der erste Start dauert ca. 4–5 Minuten, bis `stocknroll-server` „healthy“
   ist.
2. **Token ohne Abfrage holen:** `curl -u admin:<pw>
   "http://localhost:8180/api/user/token/?name=claude-mcp"`. Das Token als
   `INVENTREE_API_TOKEN=…` an die `.env` anhängen, dann
   `docker compose up -d stocknroll-mcp`.
3. **Seed:** `docker exec stocknroll-mcp python -m stocknroll_mcp.seed`.
4. **e2e-Test vom Host** (nicht im Container, dort zeigt der Foto-Link auf
   localhost:8181): `MCP_URL=http://localhost:8181/mcp python
   mcp-server/tests/e2e_szenarien.py`. Erwartet ein **frisches** System nach
   dem Seed. Letzter Stand: „ERGEBNIS: alles OK“.
5. **Screenshots** mit Playwright (vorinstalliert). Beim Login die Selektoren
   `[aria-label=login-username]` und `[aria-label=login-password]` verwenden.

Stolpersteine der Cloud-Testumgebung (nicht auf dem Server des Nutzers):

- *Docker Hub:* kann 429 liefern.
- *pip-Zertifikat:* pip vertraut der Proxy-CA nicht. Den Build daher in einem
  Kopie-Ordner mit `ca-bundle.crt`, `PIP_CERT` und `--network host` ausführen;
  das Repo-Dockerfile bleibt unverändert.
- *ghcr.io:* Downloads der Bilddaten sind blockiert.
- *dockerd:* muss nach einem Container-Neustart evtl. manuell gestartet werden.

## Offene Punkte / Ideen

- Der Nutzer hat die Installation auf Unraid noch nicht zurückgemeldet. Erste
  echte Tests über Cloudflare Tunnel stehen aus (Login und CSRF hinter HTTPS,
  GitHub-OAuth, Foto-Link von außen).
- Die Akzentfarbe gilt nur für den Token-Benutzer. Weitere Benutzer stellen sie
  selbst ein (Doku vorhanden).
- Mögliche Erweiterungen: Etikettenvorlage mit Logo für QR-Codes,
  Bestellvorschläge aus `low_stock`, Lieferanten-Import (z. B. Reichelt/LCSC),
  automatische Backups.
