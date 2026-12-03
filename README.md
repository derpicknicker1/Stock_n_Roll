<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="branding/png/logo-dunkler-hintergrund-800.png">
    <img alt="Stock'n'Roll" src="branding/png/logo-heller-hintergrund-800.png" width="520">
  </picture>
</p>

Inventarisierung von Bastelmaterial (Schrauben, Magnete, Elektronik …) mit
[InvenTree](https://inventree.org) – plus Anbindung an **Claude** per MCP, damit
Material per Diktat erfasst, gesucht und gebucht werden kann.

<p align="center">
  <img src="docs/bilder/inventree-anmeldung.png" alt="Anmeldung" width="49%">
  <img src="docs/bilder/inventree-teile.png" alt="Teileliste" width="49%">
</p>
<p align="center">
  <img src="docs/bilder/foto-upload-rechner.png" alt="Foto-Upload am Rechner" width="73%">
  <img src="docs/bilder/foto-upload-handy.png" alt="Foto-Upload am Handy" width="24%">
</p>
<p align="center"><sub>InvenTree im Stock'n'Roll-Design (Dark Mode) · Foto-Upload-Seite am Rechner und am Handy</sub></p>

```
 Handy (InvenTree-App)   Browser            Claude (Web/App)
  QR-Scan, Fotos          Verwaltung         "40 Schrauben M5x20 in Box 3"
        │                    │                    │
        └──── https://stocknroll.<domain> ──┐       │ https://stocknroll-mcp.<domain>/mcp
                                          │       │ (Login per GitHub)
                  Cloudflare Tunnel / Reverse-Proxy → SERVER:8180 / :8181
                                          │       │
   Server ┌───────────────────────────────▼───────▼──────────────┐
          │ stocknroll-proxy (Caddy) ─► stocknroll-server ◄─ stocknroll-mcp │
          │ stocknroll-worker · stocknroll-db (Postgres) · stocknroll-cache │
          └──────────────────────────────────────────────────────┘
```

## Was Claude damit kann

| Tool | Beispiel |
|---|---|
| `search_parts` | „Wo finde ich Magnete 6×2?“, „Welche M5-Schrauben habe ich?“, „Widerstände 1k–10k in 0805?“ |
| `get_location_contents` | „Was ist in Box 5?“ |
| `get_part` | „Zeig mir alles zur M5×20“ (Attribute, Orte, Lieferanten) |
| `inventory_report` | „Liste aller Elektronik als Tabelle“ |
| `low_stock` | „Was muss ich nachkaufen?“ |
| `recent_movements` | „Was habe ich diese Woche entnommen?“ |
| `create_part` / `update_part` | Teil mit Attributen anlegen/ändern (Dublettenprüfung) |
| `create_category` | Neue Kategorie inkl. Attribute (Rückfrage bei ähnlichen Namen) |
| `create_location` | „Werkstatt/Regal 2/Box 5/Fach C“ – fehlende Ebenen werden angelegt |
| `add_stock` / `remove_stock` / `move_stock` | Zugang, Entnahme, Umlagerung (kein negativer Bestand) |
| `set_supplier` | Lieferant, Bestellnummer, Link |
| `photo_upload_link` | Einmal-Link für Fotos: Handy-Kamera/Galerie oder am Rechner Datei wählen/hineinziehen |

**Fotos:** Bilder aus dem Claude-Chat lassen sich technisch nicht an den Server
übergeben. Claude fragt nach dem Anlegen eines Teils, ob ein Foto dazu soll, und
schickt dann einen Link (ca. 15 Min. gültig, einmal verwendbar). Ein Foto im
Chat wertet Claude trotzdem aus, um Attribute zu erkennen.

Attributfilter verstehen Einheiten: `Länge >= 1.5cm` findet auch `20 mm`,
`Widerstand <= 10 kohm` findet `4.7k`.

## Aufbau des Repos

| Pfad | Inhalt |
|---|---|
| `docker-compose.yml` | kompletter Stack (InvenTree, MCP-Server, optional eigener Cloudflare Tunnel) |
| `.env.example` | Vorlage für die Konfiguration → als `.env` kopieren |
| `inventree/` | Caddy- und InvenTree-Einstellungen |
| `mcp-server/` | MCP-Server (Python, FastMCP) |
| `mcp-server/seed/grundgeruest.yaml` | Kategorien & Attribute für typisches Maker-Material – erweiterbar |
| `docs/SETUP-UNRAID.md` | **Schritt-für-Schritt-Einrichtung auf Unraid** |
| `docs/SETUP-DOCKER.md` | Einrichtung auf jedem anderen Docker-Server (Linux, VPS, Pi, NAS) |

## Einrichtung

- **Unraid** → [docs/SETUP-UNRAID.md](docs/SETUP-UNRAID.md)
- **Jeder andere Server mit Docker** (Debian/Ubuntu, VPS, Raspberry Pi,
  Synology …) → [docs/SETUP-DOCKER.md](docs/SETUP-DOCKER.md)

## Entwicklung / Test

```bash
cp .env.example .env   # Werte für lokalen Test setzen, MCP_AUTH_MODE=none, MCP_IMAGE= (leer)
docker compose up -d --build
docker exec -it stocknroll-mcp python -m stocknroll_mcp.token   # Token -> .env
docker compose up -d stocknroll-mcp
docker exec stocknroll-mcp python -m stocknroll_mcp.seed
MCP_URL=http://localhost:8181/mcp python mcp-server/tests/e2e_szenarien.py
```

Getestet mit InvenTree 1.7.5.

## Lizenz

[MIT](LICENSE). InvenTree selbst steht ebenfalls unter MIT.
