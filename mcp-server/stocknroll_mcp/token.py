"""Erzeugt einen InvenTree-API-Token für den MCP-Server.

    docker exec -it stocknroll-mcp python -m stocknroll_mcp.token

Fragt Benutzername/Passwort ab und gibt die Zeile für die .env-Datei aus.
"""

from __future__ import annotations

import getpass
import os
import sys

import httpx


def main() -> None:
    url = os.environ.get("INVENTREE_URL", "http://stocknroll-server:8000").rstrip("/")
    user = input("InvenTree-Benutzer [admin]: ").strip() or "admin"
    pw = getpass.getpass("Passwort: ")
    r = httpx.get(f"{url}/api/user/token/", params={"name": "claude-mcp"}, auth=(user, pw), timeout=30)
    if r.status_code != 200:
        print(f"Fehler {r.status_code}: {r.text[:300]}", file=sys.stderr)
        sys.exit(1)
    data = r.json()
    print("\nIn die .env-Datei eintragen:\n")
    print(f"INVENTREE_API_TOKEN={data['token']}")
    if data.get("expiry"):
        print(f"\n(Gültig bis {data['expiry']} – danach neu erzeugen.)")


if __name__ == "__main__":
    main()
