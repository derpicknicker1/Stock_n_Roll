"""Spielt das Grundgerüst (Attribute, Kategorien, Lagerort-Typen) ein.

Aufruf im Container:
    docker exec -it stocknroll-mcp python -m stocknroll_mcp.seed
Optional eigene Datei:
    docker exec -it stocknroll-mcp python -m stocknroll_mcp.seed /pfad/zur/datei.yaml
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import yaml

from .service import LOCATION_TYPES, Inventar, _norm

DEFAULT_FILE = Path(__file__).resolve().parent.parent / "seed" / "grundgeruest.yaml"


async def seed(path: Path) -> None:
    cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
    inv = Inventar()
    api = inv.api
    info = await api.server_info()
    print(f"InvenTree {info.get('version')} unter {api.url}")

    for key, value in (cfg.get("einstellungen") or {}).items():
        try:
            await api.patch(f"/api/settings/global/{key}/", {"value": value})
            print(f"  Einstellung {key} = {value}")
        except Exception as e:  # nicht kritisch
            print(f"  ! Einstellung {key} nicht gesetzt: {e}")

    if cfg.get("darstellung"):
        try:
            await api.patch("/api/user/profile/", {"theme": cfg["darstellung"]})
            print(f"  Darstellung: Akzentfarbe {cfg['darstellung'].get('primaryColor')}")
        except Exception as e:  # nicht kritisch
            print(f"  ! Darstellung nicht gesetzt: {e}")

    n_new = 0
    for a in cfg.get("attribute") or []:
        _, new = await inv.ensure_template(
            a["name"], a.get("units", ""), a.get("description", ""), a.get("choices")
        )
        n_new += new
    print(f"Attribute: {len(cfg.get('attribute') or [])} geprüft, {n_new} neu")

    for c in cfg.get("kategorien") or []:
        attrs = [{"name": n} for n in c.get("attribute") or []]
        res = await inv.create_category(c["pfad"], c.get("beschreibung", ""), attrs)
        flag = "neu" if res["neu_angelegt"] else "ok "
        extra = f" (+{', '.join(res['verknuepfte_attribute'])})" if res["verknuepfte_attribute"] else ""
        print(f"  [{flag}] {res['pfad']}{extra}")

    existing = {_norm(t["name"]) for t in await api.list("/api/stock/location-type/")}
    for name, icon in LOCATION_TYPES.items():
        if _norm(name) not in existing:
            await api.post("/api/stock/location-type/", {"name": name, "icon": icon})
            print(f"  Lagerort-Typ {name} angelegt")
    await api.close()
    print("Fertig.")


def main() -> None:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_FILE
    asyncio.run(seed(path))


if __name__ == "__main__":
    main()
