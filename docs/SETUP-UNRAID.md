# Einrichtung auf Unraid (7.x)

Dauer: ca. 1 Stunde. Benötigt: Unraid mit Community Applications, eine Domain
bei Cloudflare, ein GitHub-Konto.

Im Folgenden steht `example.de` für deine Domain. Vorgeschlagene Subdomains:

- `stocknroll.example.de` → InvenTree (Weboberfläche + Android-App)
- `stocknroll-mcp.example.de` → MCP-Server für Claude

---

## 1. Vorbereitung auf Unraid

1. **Apps** → Plugin **„Docker Compose Manager“** installieren.
2. **Settings → Management Access**: SSH aktivieren (für die Einrichtung).
3. Per SSH anmelden (Windows: Terminal / PowerShell):

   ```bash
   ssh root@UNRAID-IP
   ```

4. Repository holen (Pfad auf dem Cache-Pool, Postgres mag `/mnt/user` nicht):

   ```bash
   cd /mnt/cache/appdata
   git clone https://github.com/derpicknicker1/Stock_n_Roll.git stock_n_roll
   cd stock_n_roll
   cp .env.example .env
   ```

   > Ist das Repo privat, beim Klonen ein GitHub-Token als Passwort verwenden
   > (GitHub → Settings → Developer settings → Personal access tokens).

## 2. Cloudflare Tunnel: Subdomains eintragen

### Variante A – vorhandener Tunnel (Standard)

Läuft auf Unraid schon ein cloudflared-Container, dort einfach zwei
**Public Hostnames** ergänzen (Cloudflare-Dashboard → **Zero Trust → Networks →
Tunnels → dein Tunnel → Public Hostname → Add**):

| Subdomain | Domain | Service |
|---|---|---|
| `stocknroll` | `example.de` | `HTTP` → `UNRAID-IP:8180` |
| `stocknroll-mcp` | `example.de` | `HTTP` → `UNRAID-IP:8181` |

`UNRAID-IP` = lokale IP des Servers, z. B. `192.168.178.10`. In der `.env`
bleiben `COMPOSE_PROFILES` und `CLOUDFLARE_TUNNEL_TOKEN` leer.

> Hängt dein cloudflared-Container im Netzwerk `stock-n-roll_default`, gehen
> auch die Containernamen (`stocknroll-proxy:80`, `stocknroll-mcp:8000`) – nötig
> ist das nicht.

### Variante B – eigener Tunnel-Container in diesem Stack

1. **Create a tunnel** → Typ **Cloudflared** → Name `unraid-stocknroll`.
2. Beim Schritt „Install connector“ den **Token** kopieren (Zeichenkette nach
   `--token`).
3. Public Hostnames: `stocknroll` → `HTTP` `stocknroll-proxy:80`,
   `stocknroll-mcp` → `HTTP` `stocknroll-mcp:8000`.
4. In `.env`: `COMPOSE_PROFILES=tunnel` und `CLOUDFLARE_TUNNEL_TOKEN=<Token>`.

## 3. GitHub-Login für Claude (OAuth-App)

Damit nur **du** über Claude auf das Inventar zugreifen kannst:

1. GitHub → **Settings → Developer settings → OAuth Apps → New OAuth App**
   - Application name: `Stock'n'Roll MCP`
   - Homepage URL: `https://stocknroll-mcp.example.de`
   - Authorization callback URL: `https://stocknroll-mcp.example.de/auth/callback`
2. **Client ID** kopieren, **Generate a new client secret** → Secret kopieren.

## 4. `.env` ausfüllen

```bash
nano .env
```

Wichtige Werte:

```ini
INVENTREE_DATA_DIR=/mnt/cache/appdata/stock_n_roll/data
INVENTREE_SITE_URL=https://stocknroll.example.de
# optional, falls die Oberfläche zusätzlich unter der LAN-Adresse erreichbar sein soll:
# INVENTREE_TRUSTED_ORIGINS=https://stocknroll.example.de,http://UNRAID-IP:8180
INVENTREE_DB_PASSWORD=<zufällig>          # z. B. Ausgabe von: openssl rand -hex 24
INVENTREE_ADMIN_PASSWORD=<dein Passwort>
INVENTREE_ADMIN_EMAIL=<deine Mail>

MCP_PUBLIC_URL=https://stocknroll-mcp.example.de
MCP_AUTH_MODE=github
GITHUB_CLIENT_ID=<aus Schritt 3>
GITHUB_CLIENT_SECRET=<aus Schritt 3>
GITHUB_ALLOWED_USERS=<dein GitHub-Benutzername>

# nur bei Variante B (eigener Tunnel):
# COMPOSE_PROFILES=tunnel
# CLOUDFLARE_TUNNEL_TOKEN=<aus Schritt 2>
```

Speichern mit `Strg+O`, `Enter`, `Strg+X`.

> **Hinweis:** `INVENTREE_SITE_URL` muss die Adresse sein, unter der du
> InvenTree im Browser öffnest. Bei jeder anderen Adresse (z. B. der
> LAN-Adresse statt der Tunnel-Adresse) erscheint „INVE-E7 … does not match the
> SITE_URL“. Mit `INVENTREE_TRUSTED_ORIGINS` (kommagetrennt, mit `http://` bzw.
> `https://`) lassen sich weitere Adressen erlauben. Die SITE_URL gilt immer
> mit.

## 5. Starten

```bash
docker compose pull
docker compose up -d
```

Der erste Start dauert ca. 5 Minuten: Die Datenbank wird eingerichtet und die
Dateien der Weboberfläche werden eingesammelt (das passiert automatisch auch
nach jedem InvenTree-Update einmal). Status:

```bash
docker compose ps
```

Alle Container sollten `running`/`healthy` sein. Lokal erreichbar unter
`http://UNRAID-IP:8180`, von außen unter `https://stocknroll.example.de`.

## 6. API-Token für den MCP-Server + Grundgerüst

```bash
docker exec -it stocknroll-mcp python -m stocknroll_mcp.token
```

Admin-Benutzer und Passwort eingeben, die ausgegebene Zeile
`INVENTREE_API_TOKEN=…` in `.env` eintragen, dann:

```bash
docker compose up -d stocknroll-mcp
docker exec stocknroll-mcp python -m stocknroll_mcp.seed
```

Das legt Kategorien (Schrauben, Muttern, Magnete, Widerstände, Kondensatoren,
ICs …), passende Attribute mit Einheiten und Lagerort-Typen (Raum, Regal, Box,
Fach …) an. Kann jederzeit erneut ausgeführt werden, z. B. nach Erweiterung von
`mcp-server/seed/grundgeruest.yaml` (die Datei wird direkt aus dem Repo-Ordner gelesen).

## 7. Claude verbinden

1. claude.ai → **Einstellungen → Connectors → Custom Connector hinzufügen**
2. Name: `Stock'n'Roll`, URL: `https://stocknroll-mcp.example.de/mcp`
3. Verbinden → GitHub-Login → zustimmen.
4. Im Chat den Connector aktivieren und z. B. sagen:
   *„Lege den Lagerort Werkstatt / Regal 1 / Box 1 an und buche 50 Schrauben M3×10 Zylinderkopf Edelstahl ein.“*

Der Connector steht danach auch in der Claude-App auf dem Handy zur Verfügung.

**Fotos:** Nach dem Anlegen eines Teils fragt Claude, ob ein Foto dazu soll, und
schickt einen Link. Am Handy öffnet der Link Kamera/Galerie, am Rechner kann
man Dateien auswählen oder hineinziehen. Der Link nutzt `MCP_PUBLIC_URL` und ist
15 Minuten gültig (änderbar mit `MCP_PHOTO_LINK_MINUTES` in `.env`).

## 8. Android-App

1. **InvenTree** aus dem Play Store installieren.
2. Server: `https://stocknroll.example.de`, mit deinem Benutzer anmelden.
3. Damit: Lagerort-QR-Codes scannen (zeigt Inhalt), Bestand buchen, Fotos von
   Teilen aufnehmen.

Die Weboberfläche ist für Rechner/Tablet gedacht; auf dem Handy zeigt sie nur
einen Hinweis auf die App.

## Branding

Logo (Navigation), Startbild der Anmeldeseite, Favicons und der Name
„Stock'n'Roll“ sind bereits eingebunden (Dateien in `branding/inventree/`,
erzeugt von `branding/tools/build_branding.py`).

- **Dark Mode ist Standard** (über `inventree/templates/favicon.html`). Wer im
  Browser einmal auf hell umschaltet (Sonne/Mond-Symbol), behält das.
- **Akzentfarbe Cyan** setzt der Seed-Befehl aus Schritt 6 für den Benutzer des
  API-Tokens. Weitere Benutzer: oben rechts Benutzername → **Einstellungen →
  Darstellung → Primärfarbe** → *Cyan*. Die Anmeldeseite selbst bleibt blau,
  weil die Farbe erst nach dem Login aus dem Profil geladen wird.
- Die Foto-Upload-Seite des MCP-Servers nutzt dasselbe Logo und Farbschema.

## 9. QR-Etiketten für Boxen

In der Weboberfläche einen Lagerort öffnen (oder mehrere in der Liste
markieren) → **Drucken → Etikett drucken** → PDF. Die QR-Codes enthalten die
InvenTree-Kennung des Lagerorts und werden von der InvenTree-App erkannt.

## 10. Backup

Das Plugin **„Appdata Backup“** sichert `/mnt/cache/appdata/stock_n_roll`
mit. Zusätzlich kann InvenTree selbst sichern:

```bash
docker exec stocknroll-server invoke backup
```

## Update

```bash
cd /mnt/cache/appdata/stock_n_roll
git pull
docker compose pull
docker compose up -d
```

## Fehlersuche

```bash
docker compose logs -f stocknroll-mcp      # MCP-Server
docker compose logs -f stocknroll-server   # InvenTree
curl http://localhost:8181/health         # MCP-Server ↔ InvenTree
```

- **Claude meldet „Zugriff verweigert“** → API-Token in `.env` fehlt/abgelaufen (Schritt 6).
- **GitHub-Login klappt, aber keine Tools** → `GITHUB_ALLOWED_USERS` prüfen (Benutzername, nicht Mail).
- **Port 8180/8181 belegt** → in `.env` `INVENTREE_HTTP_PORT` / `MCP_HTTP_PORT` ändern.
