# Einrichtung auf einem beliebigen Server (Docker)

Stock'n'Roll läuft überall, wo Docker läuft: Linux-Server, VPS, Raspberry Pi 4/5
(64 Bit), Synology/QNAP mit Container Manager, ein Rechner mit Docker Desktop.
Für Unraid gibt es eine eigene Anleitung: [SETUP-UNRAID.md](SETUP-UNRAID.md).

**Voraussetzungen**

- Docker Engine mit Compose-Plugin (`docker compose version` ≥ 2.20)
- ca. 2 GB RAM frei, 64-Bit-System (amd64 oder arm64)
- für Claude: **eine öffentlich per HTTPS erreichbare Adresse** für den
  MCP-Server. claude.ai verbindet sich aus dem Internet, ein reines
  Heimnetz-Setup reicht dafür nicht (siehe Schritt 3).

Docker installieren (Debian/Ubuntu, falls noch nicht vorhanden):

```bash
curl -fsSL https://get.docker.com | sh
```

---

## 1. Repository holen

```bash
sudo mkdir -p /opt/stock_n_roll && sudo chown $USER /opt/stock_n_roll
git clone https://github.com/derpicknicker1/Stock_n_Roll.git /opt/stock_n_roll
cd /opt/stock_n_roll
cp .env.example .env
```

## 2. `.env` anpassen

```bash
nano .env
```

Gegenüber der Vorlage ändern:

```ini
INVENTREE_DATA_DIR=/opt/stock_n_roll/data      # Daten (Datenbank, Fotos, Token)
INVENTREE_SITE_URL=https://stocknroll.example.de
# optional: weitere erlaubte Adressen, z. B. zusätzlich die LAN-Adresse
# INVENTREE_TRUSTED_ORIGINS=https://stocknroll.example.de,http://SERVER-IP:8180
INVENTREE_DB_PASSWORD=<zufällig>                # openssl rand -hex 24
INVENTREE_ADMIN_PASSWORD=<dein Passwort>
INVENTREE_ADMIN_EMAIL=<deine Mail>

MCP_PUBLIC_URL=https://stocknroll-mcp.example.de
```

Der Datenordner muss auf einem lokalen Dateisystem liegen (kein SMB/NFS –
Postgres verträgt das nicht).

`INVENTREE_SITE_URL` muss **genau** die Adresse sein, unter der du InvenTree
im Browser öffnest (inkl. `https://`), sonst schlägt die Anmeldung fehl.
Soll die Oberfläche unter mehreren Adressen erreichbar sein (z. B. Tunnel und
LAN), trage die weiteren in `INVENTREE_TRUSTED_ORIGINS` ein (kommagetrennt, mit
Schema). Ohne diese Einstellung zeigt InvenTree bei abweichender Adresse den
Fehler „INVE-E7 … does not match the SITE_URL“.

## 3. Erreichbarkeit von außen wählen

InvenTree und MCP-Server lauschen nur per HTTP auf den Ports **8180** und
**8181**. Für HTTPS sorgt ein vorgeschalteter Dienst – eine der folgenden
Varianten:

### A) Cloudflare Tunnel (kein offener Port, keine feste IP nötig)

Domain bei Cloudflare, dann im Cloudflare-Dashboard **Zero Trust → Networks →
Tunnels → Create a tunnel** (Typ Cloudflared), Token kopieren und zwei Public
Hostnames anlegen:

| Hostname | Service |
|---|---|
| `stocknroll.example.de` | `HTTP` → `stocknroll-proxy:80` |
| `stocknroll-mcp.example.de` | `HTTP` → `stocknroll-mcp:8000` |

In `.env`:

```ini
COMPOSE_PROFILES=tunnel
CLOUDFLARE_TUNNEL_TOKEN=<Token>
INVENTREE_HTTP_PORT=127.0.0.1:8180   # Ports nur lokal, Zugriff läuft über den Tunnel
MCP_HTTP_PORT=127.0.0.1:8181
```

Läuft schon ein cloudflared auf dem Server, dort stattdessen
`http://SERVER-IP:8180` und `http://SERVER-IP:8181` eintragen (wie in der
Unraid-Anleitung, Variante A).

### B) Eigener Reverse-Proxy mit Let's Encrypt

Server mit öffentlicher IP (VPS) oder Portfreigabe 80/443 am Router, DNS-Einträge
`stocknroll` und `stocknroll-mcp` zeigen auf den Server. In `.env` die Ports nur
lokal öffnen:

```ini
INVENTREE_HTTP_PORT=127.0.0.1:8180
MCP_HTTP_PORT=127.0.0.1:8181
```

**Caddy** (holt Zertifikate automatisch), `/etc/caddy/Caddyfile`:

```caddyfile
stocknroll.example.de {
	reverse_proxy 127.0.0.1:8180
}
stocknroll-mcp.example.de {
	reverse_proxy 127.0.0.1:8181
}
```

**nginx** (Zertifikate z. B. mit `certbot --nginx`):

```nginx
server {
    server_name stocknroll.example.de;
    client_max_body_size 100m;
    location / {
        proxy_pass http://127.0.0.1:8180;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }
}
server {
    server_name stocknroll-mcp.example.de;
    client_max_body_size 300m;          # Foto-Upload (bis 10 Bilder)
    location / {
        proxy_pass http://127.0.0.1:8181;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_http_version 1.1;
        proxy_buffering off;            # MCP nutzt Streaming
        proxy_read_timeout 300s;
    }
}
```

Traefik, Nginx Proxy Manager o. Ä. funktionieren genauso: zwei Hosts auf die
Ports 8180 und 8181 weiterleiten.

### C) Nur im Heimnetz

`INVENTREE_SITE_URL=http://SERVER-IP:8180` – Weboberfläche und Android-App
funktionieren im WLAN. **Claude kann so nicht zugreifen.** Für Claude trotzdem
eine öffentliche Adresse für den MCP-Server einrichten (A oder B), oder ein
VPN wie Tailscale mit *Funnel* nutzen.

## 4. GitHub-Login für Claude

Wie in der Unraid-Anleitung, [Schritt 3](SETUP-UNRAID.md#3-github-login-für-claude-oauth-app):
OAuth-App anlegen, Callback-URL `https://stocknroll-mcp.example.de/auth/callback`,
dann in `.env`:

```ini
MCP_AUTH_MODE=github
GITHUB_CLIENT_ID=…
GITHUB_CLIENT_SECRET=…
GITHUB_ALLOWED_USERS=<dein GitHub-Benutzername>
```

## 5. Starten

```bash
docker compose pull
docker compose up -d
docker compose ps
```

Der erste Start dauert ca. 5 Minuten (Datenbank, Dateien der Weboberfläche).
Alle Container sollten `running`/`healthy` sein.

Der MCP-Server kommt als fertiges Image von GitHub (amd64 und arm64). Wer ihn
selbst bauen will: in `.env` `MCP_IMAGE=` leer lassen und
`docker compose up -d --build` verwenden.

## 6. Token, Grundgerüst, Claude, App

Ab hier identisch mit der Unraid-Anleitung:

- [6. API-Token + Grundgerüst](SETUP-UNRAID.md#6-api-token-für-den-mcp-server--grundgerüst)
- [7. Claude verbinden](SETUP-UNRAID.md#7-claude-verbinden)
- [8. Android-App](SETUP-UNRAID.md#8-android-app)
- [9. QR-Etiketten](SETUP-UNRAID.md#9-qr-etiketten-für-boxen)

## Backup

Alles Wichtige liegt in `INVENTREE_DATA_DIR` plus `.env`. Für ein konsistentes
Datenbank-Backup:

```bash
docker exec stocknroll-server invoke backup     # landet in data/data/backup
```

Oder kurz anhalten und den Ordner sichern:

```bash
docker compose stop && tar czf ~/stocknroll-$(date +%F).tgz data .env && docker compose start
```

## Update

```bash
cd /opt/stock_n_roll
git pull
docker compose pull
docker compose up -d
```

## Fehlersuche

- **Anmeldung schlägt fehl / „CSRF“-Fehler** → `INVENTREE_SITE_URL` entspricht
  nicht der Adresse im Browser, oder der Reverse-Proxy setzt
  `X-Forwarded-Proto` nicht.
- **„INVE-E7 … does not match the SITE_URL“** → Die aufgerufene Adresse ist
  weder `INVENTREE_SITE_URL` noch in `INVENTREE_TRUSTED_ORIGINS` eingetragen.
- **Fotos > 1 MB lassen sich nicht hochladen** → `client_max_body_size` im
  eigenen nginx zu klein.
- **Claude verbindet nicht** → `curl https://stocknroll-mcp.example.de/health`
  von außen testen; `MCP_PUBLIC_URL` muss exakt diese Adresse sein.
- **Raspberry Pi: Container starten nicht** → 64-Bit-OS nötig (`uname -m` →
  `aarch64`).

Weitere Punkte: [SETUP-UNRAID.md → Fehlersuche](SETUP-UNRAID.md#fehlersuche).
