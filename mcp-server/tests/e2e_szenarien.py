"""End-to-End-Test gegen einen laufenden MCP-Server – NUR auf einem Testsystem!

    MCP_URL=http://localhost:8181/mcp python tests/e2e_szenarien.py

Erwartet ein frisches InvenTree mit eingespieltem Grundgerüst (seed).
Legt Testdaten an (Schrauben, Magnete, Widerstände) und prüft Suche,
Buchungen und die Rückfragen bei Mehrdeutigkeit/Dubletten.
"""

import asyncio
import json
import os

import httpx
from fastmcp import Client
from fastmcp.exceptions import ToolError

URL = os.environ.get("MCP_URL", "http://localhost:8181/mcp")
fehler = 0


async def ok(c, tool, **args):
    r = await c.call_tool(tool, args)
    data = r.data if r.data is not None else r.structured_content
    print(f"✔ {tool}: {json.dumps(data, ensure_ascii=False)[:160]}")
    return data


async def abgelehnt(c, tool, erwartet, **args):
    global fehler
    try:
        await c.call_tool(tool, args)
    except ToolError as e:
        if erwartet.lower() in str(e).lower():
            print(f"✔ {tool} abgelehnt: {str(e)[:120]}")
            return
        print(f"✘ {tool}: falsche Meldung: {e}")
    else:
        print(f"✘ {tool}: hätte abgelehnt werden müssen")
    fehler += 1


def _test_png(w=8, h=8) -> bytes:
    """Gültiges kleines PNG ohne Zusatzbibliotheken."""
    import struct
    import zlib

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + b"\xc8\x50\x20" * w for _ in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def pruefe(bedingung, text):
    global fehler
    if not bedingung:
        fehler += 1
    print(("✔ " if bedingung else "✘ ") + text)


async def main():
    async with Client(URL) as c:
        # --- Erfassen
        await ok(c, "create_location", path="Werkstatt/Regal 1/Box 3")
        await ok(c, "create_location", path="Werkstatt/Regal 1/Box 4")
        await ok(c, "create_location", path="Werkstatt/Regal 2/Box 5/Fach B")
        await ok(c, "create_part", name="Zylinderkopfschraube M5x20 A2", category="Schrauben",
                 attributes={"Gewinde": "M5", "Länge": "20", "Kopfform": "Zylinderkopf", "Material": "Edelstahl A2"})
        await ok(c, "add_stock", part="Zylinderkopfschraube M5x20 A2", location="Regal 1/Box 3", quantity=40)
        await ok(c, "remove_stock", part="Zylinderkopfschraube M5x20 A2", quantity=3)
        r = await ok(c, "move_stock", part="Zylinderkopfschraube M5x20 A2", to_location="Box 4", quantity=10)
        pruefe(r["bestand_gesamt"] == 37 and r["bestand_am_ort"] == 10, "Bestand nach Entnahme/Umlagerung 37 (10 in Box 4)")
        await ok(c, "set_supplier", part="M5x20", supplier="Würth", sku="0084 5 20")

        await ok(c, "create_part", name="Neodym-Scheibenmagnet 6x2 mm N52", category="Magnete",
                 attributes={"Form": "Scheibe", "Durchmesser": "6", "Höhe": "2", "Magnetgüte": "N52"})
        await ok(c, "add_stock", part="Neodym-Scheibenmagnet 6x2 mm N52", location="Box 5/Fach B", quantity=38)
        for v in ["1k", "4.7k", "100k"]:
            await ok(c, "create_part", name=f"Widerstand {v}Ω 0805 1%", category="Widerstände",
                     attributes={"Widerstand": v + "ohm", "Bauform": "0805", "Toleranz": "1"})
            await ok(c, "add_stock", part=f"Widerstand {v}Ω 0805 1%", location="Werkstatt/Regal 2/Box 5", quantity=100)

        # --- Fragen
        r = await ok(c, "search_parts", filters=[{"attribute": "Durchmesser", "value": "6mm"},
                                                 {"attribute": "Höhe", "value": "2 mm"}])
        pruefe(r["anzahl"] == 1 and r["treffer"][0]["lagerorte"][0]["ort"].endswith("Fach B"), "Magnet 6x2 in Fach B gefunden")
        r = await ok(c, "search_parts", filters=[{"attribute": "Gewinde", "value": "M5"}], only_in_stock=True)
        pruefe(r["anzahl"] == 1 and len(r["treffer"][0]["lagerorte"]) == 2, "M5-Schrauben an 2 Orten")
        r = await ok(c, "search_parts", filters=[{"attribute": "Länge", "op": ">=", "value": "1.5cm"}])
        pruefe(r["anzahl"] == 1, "Einheitenumrechnung: Länge >= 1.5cm findet 20 mm")
        r = await ok(c, "search_parts", category="Widerstände", filters=[
            {"attribute": "Widerstand", "op": ">=", "value": "1k"},
            {"attribute": "Widerstand", "op": "<=", "value": "10 kohm"}])
        pruefe(sorted(t["name"] for t in r["treffer"]) == ["Widerstand 1kΩ 0805 1%", "Widerstand 4.7kΩ 0805 1%"],
               "Widerstände 1k–10k: genau 1k und 4.7k")
        r = await ok(c, "get_location_contents", location="Box 5")
        pruefe(len(r["inhalt"]) == 4, "Box 5 enthält 4 Positionen (inkl. Fach B)")
        r = await ok(c, "get_part", part="M5x20")
        pruefe(r["lieferanten"][0]["lieferant"] == "Würth", "Lieferant Würth erfasst")
        await ok(c, "inventory_report", category="Elektronik")
        await ok(c, "recent_movements", limit=3)

        # --- Foto-Link
        r = await ok(c, "photo_upload_link", part="Neodym-Scheibenmagnet 6x2 mm N52")
        png = _test_png()
        async with httpx.AsyncClient() as h:
            g = await h.get(r["link"])
            pruefe(g.status_code == 200, "Upload-Seite erreichbar")
            u = await h.post(r["link"], files=[("files", ("m.png", png, "image/png"))], data={"main": "1"})
            pruefe(u.status_code == 200, f"Foto hochgeladen: {u.text[:80]}")
            u2 = await h.post(r["link"], files=[("files", ("m.png", png, "image/png"))], data={"main": "1"})
            pruefe(u2.status_code == 403, "Link nur einmal verwendbar")
        d = await ok(c, "get_part", part="Neodym-Scheibenmagnet 6x2 mm N52")
        pruefe(bool(d["bild"]), "Hauptbild am Teil gesetzt")

        # --- Rückfragen statt Raten
        await abgelehnt(c, "remove_stock", "mehreren Orten", part="Zylinderkopfschraube M5x20 A2", quantity=3)
        await abgelehnt(c, "remove_stock", "Nicht genug", part="Zylinderkopfschraube M5x20 A2", quantity=999, location="Box 3")
        await abgelehnt(c, "create_part", "existiert bereits", name="Zylinderkopfschraube M5x20 A2", category="Schrauben")
        await abgelehnt(c, "create_category", "ähnlich", path="Mechanik/Schraube")
        await abgelehnt(c, "add_stock", "nicht gefunden", part="M5x20", location="Keller/Regal 9", quantity=1)
        await abgelehnt(c, "get_part", "mehrdeutig", part="Widerstand")

    print("\nERGEBNIS:", "alles OK" if fehler == 0 else f"{fehler} Fehler")
    raise SystemExit(1 if fehler else 0)


asyncio.run(main())
