"""MCP-Server: macht das InvenTree-Inventar für Claude nutzbar.

Start:  python -m stocknroll_mcp.server        (HTTP auf Port 8000, Pfad /mcp)
"""

from __future__ import annotations

import functools
import logging
import os
from typing import Annotated, Any

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from pydantic import BaseModel, Field
from starlette.requests import Request
from starlette.responses import JSONResponse

from .inventree import InvenTreeError
from . import photos
from .service import Inventar

log = logging.getLogger("stocknroll_mcp")

INSTRUCTIONS = """\
Du verwaltest "Stock'n'Roll", das private Maker-Inventar des Nutzers (Schrauben, Magnete,
elektronische Bauteile usw.) in InvenTree. Der Nutzer diktiert meist frei,
z. B. "40 Schrauben M5x20 liegen in Werkstatt, Regal 1, Box 3".

Arbeitsweise:
1. Vor dem Anlegen IMMER suchen (search_parts / find_locations / list_categories),
   damit keine Dubletten entstehen. Bestehende Kategorien und Attributnamen
   wiederverwenden (list_categories zeigt Attribute je Kategorie).
2. Teilenamen einheitlich bilden: "<Art> <Hauptmaß/Wert> <wichtige Merkmale>",
   z. B. "Zylinderkopfschraube M5x20 A2", "Widerstand 4,7 kΩ 0805 1%",
   "Neodym-Scheibenmagnet 6x2 mm N52", "Keramikkondensator 100 nF 50 V 0805".
   Maße zusätzlich als Attribute speichern (mit Einheit, z. B. "20 mm",
   "4.7 kohm", "100 nF"), damit gefiltert werden kann.
3. Fehlende Lagerorte mit create_location anlegen (ganzer Pfad, fehlende Ebenen
   entstehen automatisch). Fehlende Kategorien mit create_category.
4. Meldet ein Tool "mehrdeutig" oder "ähnlich", NICHT raten: dem Nutzer die
   Kandidaten nennen und nachfragen.
5. Nach jeder Buchung kurz bestätigen: Teil, Menge, Ort, neuer Bestand.
6. Fehlende, aber wichtige Angaben (z. B. Kopfform, Material) höchstens einmal
   kurz nachfragen; der Nutzer darf sie auch weglassen.
7. Fehlbuchungen korrigierst du mit der Gegenbuchung (add_stock/remove_stock).
8. Fotos: Bilder aus dem Chat kannst du NICHT an das Inventar übertragen (auch
   nicht als Base64). Zum Speichern immer photo_upload_link nutzen und dem
   Nutzer den Link geben (Handy: fotografieren/Galerie, Rechner: Datei wählen
   oder hineinziehen). Ein Foto im Chat darfst du aber auswerten, um Attribute
   zu erkennen (Kopfform, Aufdrucke, Etiketten) – Maße nur, wenn eindeutig.
9. Nach dem Anlegen eines neuen Teils (create_part): Hat der Nutzer nicht
   gesagt, ob er ein Foto möchte, frage kurz "Möchtest du ein Foto dazu
   hinzufügen?". Bei Ja: photo_upload_link aufrufen und den Link zeigen. Hat er
   "mit Foto" gesagt, den Link direkt mitliefern; bei "ohne Foto" nicht fragen.
"""


class AttributFilter(BaseModel):
    attribute: str = Field(description="Attributname, z. B. 'Gewinde', 'Länge', 'Widerstand'")
    op: str = Field("=", description="Vergleich: =, !=, >, >=, <, <=, contains")
    value: str = Field(description="Wert, gern mit Einheit: 'M5', '20 mm', '4.7k', '100nF'")


class AttributDef(BaseModel):
    name: str = Field(description="Attributname, z. B. 'Länge'")
    units: str = Field("", description="Einheit für numerische Werte, z. B. 'mm', 'ohm', 'F', 'V', 'W'")
    description: str = ""
    choices: list[str] | None = Field(None, description="Optionale feste Auswahlwerte")


inventar = Inventar()


def _tool_errors(fn):
    """Wandelt InvenTree-Fehler in für Claude lesbare Tool-Fehler um."""

    @functools.wraps(fn)
    async def wrapper(*args, **kwargs):
        try:
            return await fn(*args, **kwargs)
        except InvenTreeError as e:
            raise ToolError(str(e)) from e

    return wrapper


def build_auth():
    mode = os.environ.get("MCP_AUTH_MODE", "github").strip().lower()
    if mode != "github":
        return None
    from fastmcp.server.auth.providers.github import GitHubProvider

    allowed = {
        u.strip().casefold() for u in os.environ.get("GITHUB_ALLOWED_USERS", "").split(",") if u.strip()
    }
    if not allowed:
        raise SystemExit("MCP_AUTH_MODE=github erfordert GITHUB_ALLOWED_USERS")
    for var in ("GITHUB_CLIENT_ID", "GITHUB_CLIENT_SECRET", "MCP_PUBLIC_URL"):
        if not os.environ.get(var):
            raise SystemExit(f"MCP_AUTH_MODE=github erfordert {var}")

    class AllowListGitHubProvider(GitHubProvider):
        async def load_access_token(self, token: str):  # type: ignore[override]
            at = await super().load_access_token(token)
            if at is None:
                return None
            login = str((at.claims or {}).get("login", "")).casefold()
            if login not in allowed:
                log.warning("GitHub-Benutzer %r ist nicht freigeschaltet", login)
                return None
            return at

    return AllowListGitHubProvider(
        client_id=os.environ["GITHUB_CLIENT_ID"],
        client_secret=os.environ["GITHUB_CLIENT_SECRET"],
        base_url=os.environ["MCP_PUBLIC_URL"].rstrip("/"),
    )


mcp = FastMCP("Stock'n'Roll", instructions=INSTRUCTIONS, auth=build_auth())


def tool(fn):
    return mcp.tool(_tool_errors(fn))


# ===================================================================== Lesen
@tool
async def search_parts(
    query: Annotated[str, Field(description="Freitext (Name, Beschreibung, Stichworte, Bestellnummer). Leer lassen, wenn nur gefiltert wird.")] = "",
    category: Annotated[str | None, Field(description="Kategorie (Name, Pfad oder ID), inkl. Unterkategorien")] = None,
    filters: Annotated[list[AttributFilter] | None, Field(description="Attributfilter, z. B. [{attribute:'Gewinde', value:'M5'}, {attribute:'Länge', op:'>=', value:'16 mm'}]")] = None,
    only_in_stock: Annotated[bool, Field(description="Nur Teile mit Bestand > 0")] = False,
    limit: int = 30,
) -> dict:
    """Teile suchen – mit Bestand und Lagerorten je Treffer.
    Für Fragen wie "Wo finde ich Magnete 6x2?" oder "Welche M5-Schrauben habe ich?".
    Tipp: Bei Maßangaben lieber Attributfilter nutzen als Freitext."""
    return await inventar.search_parts(
        query, category, [f.model_dump() for f in filters or []], only_in_stock, limit
    )


@tool
async def get_part(
    part: Annotated[str, Field(description="Teil-ID oder eindeutiger Name")],
) -> dict:
    """Details zu einem Teil: Attribute, Bestand je Lagerort, Lieferanten, Link."""
    return await inventar.get_part(part)


@tool
async def list_categories() -> list[dict]:
    """Alle Kategorien als Pfade mit ihren Attributen (inkl. Einheiten).
    Vor dem Anlegen neuer Teile/Kategorien aufrufen, um Bestehendes zu nutzen."""
    return await inventar.list_categories()


@tool
async def find_locations(
    query: Annotated[str, Field(description="Suchtext, z. B. 'Regal 2 Box 5' oder 'Werkstatt'")],
) -> list[dict]:
    """Lagerorte suchen (Raum/Regal/Box/Fach …), liefert vollständige Pfade."""
    return await inventar.find_locations(query)


@tool
async def get_location_contents(
    location: Annotated[str, Field(description="Lagerort: ID, Pfad ('Werkstatt/Regal 1/Box 3') oder eindeutiges Ende ('Box 3')")],
    include_sublocations: Annotated[bool, Field(description="Inhalt aller Unterorte mit anzeigen")] = True,
) -> dict:
    """Was liegt in dieser Box/diesem Regal/Raum? Inhalt mit Mengen und Unterorten."""
    return await inventar.location_contents(location, include_sublocations)


@tool
async def inventory_report(
    category: Annotated[str | None, Field(description="Optional: nur diese Kategorie (inkl. Unterkategorien)")] = None,
    location: Annotated[str | None, Field(description="Optional: nur dieser Lagerort (inkl. Unterorte)")] = None,
) -> dict:
    """Bestandsliste (Teil, Ort, Menge) – gesamt oder gefiltert. Für Übersichten,
    Tabellen und Exporte; gruppieren/sortieren kannst du die Zeilen selbst."""
    return await inventar.inventory(category, location)


@tool
async def low_stock() -> list[dict]:
    """Teile unter ihrem Mindestbestand (Einkaufsliste)."""
    return await inventar.low_stock()


@tool
async def recent_movements(
    limit: int = 20,
    part: Annotated[str | None, Field(description="Optional: nur für dieses Teil")] = None,
) -> list[dict]:
    """Letzte Bestandsbewegungen (Zugänge, Entnahmen, Umlagerungen)."""
    return await inventar.recent_changes(limit, part)


# ===================================================================== Anlegen / Ändern
@tool
async def create_category(
    path: Annotated[str, Field(description="Kategoriepfad, z. B. 'Mechanik/Schrauben'. Fehlende Ebenen werden angelegt.")],
    description: str = "",
    attributes: Annotated[list[AttributDef] | None, Field(description="Attribute, die Teile dieser Kategorie haben sollen")] = None,
) -> dict:
    """Kategorie (mit Attributvorlagen) anlegen. Bestehende Ebenen werden wiederverwendet;
    bei ähnlichem Namen kommt eine Rückfrage statt einer Dublette.
    Kann auch für bestehende Kategorien genutzt werden, um Attribute zu ergänzen."""
    return await inventar.create_category(path, description, [a.model_dump() for a in attributes or []])


@tool
async def create_location(
    path: Annotated[str, Field(description="Vollständiger Pfad, z. B. 'Werkstatt/Regal 2/Box 5/Fach C'")],
    description: str = "",
) -> dict:
    """Lagerort anlegen; fehlende übergeordnete Ebenen entstehen automatisch.
    Typ (Raum/Regal/Schrank/Schublade/Box/Fach) wird aus dem ersten Wort erkannt."""
    return await inventar.create_location(path, description)


@tool
async def create_part(
    name: Annotated[str, Field(description="Einheitlicher Name, z. B. 'Zylinderkopfschraube M5x20 A2'")],
    category: Annotated[str, Field(description="Kategorie (Name, Pfad oder ID)")],
    attributes: Annotated[dict[str, str] | None, Field(description="Attributwerte, z. B. {'Gewinde':'M5','Länge':'20 mm'}. Neues Attribut mit Einheit: {'Durchmesser [mm]':'6'}")] = None,
    description: str = "",
    units: Annotated[str, Field(description="Mengeneinheit, leer = Stück; z. B. 'm' für Kabel, 'g' für Filament")] = "",
    minimum_stock: Annotated[float | None, Field(description="Mindestbestand für die Einkaufsliste")] = None,
    keywords: Annotated[str, Field(description="Zusätzliche Suchbegriffe, z. B. 'Inbus ISO 4762'")] = "",
    link: str = "",
    force: Annotated[bool, Field(description="Nur true, wenn der Nutzer trotz ähnlicher Teile ausdrücklich ein neues will")] = False,
) -> dict:
    """Neues Teil anlegen (ohne Bestand – danach add_stock). Prüft auf Dubletten.
    Danach den Nutzer fragen, ob er ein Foto hinzufügen möchte (falls er es nicht
    schon gesagt hat) – siehe photo_upload_link."""
    return await inventar.create_part(
        name, category, description, attributes, units, minimum_stock, keywords, link, force
    )


@tool
async def update_part(
    part: Annotated[str, Field(description="Teil-ID oder eindeutiger Name")],
    name: str | None = None,
    description: str | None = None,
    category: str | None = None,
    attributes: Annotated[dict[str, str] | None, Field(description="Zu setzende Attribute; leerer Wert löscht ein Attribut")] = None,
    minimum_stock: float | None = None,
    keywords: str | None = None,
    link: str | None = None,
) -> dict:
    """Teil ändern (Name, Kategorie, Attribute, Mindestbestand …)."""
    return await inventar.update_part(
        part, name, description, category, attributes, minimum_stock, keywords, link
    )


@tool
async def set_supplier(
    part: Annotated[str, Field(description="Teil-ID oder eindeutiger Name")],
    supplier: Annotated[str, Field(description="Lieferant, z. B. 'Reichelt', 'AliExpress', 'Würth'")],
    sku: Annotated[str, Field(description="Bestellnummer beim Lieferanten (falls bekannt)")] = "",
    url: Annotated[str, Field(description="Produktlink")] = "",
    note: str = "",
) -> dict:
    """Lieferant (und Bestellnummer/Link) zu einem Teil erfassen. Lieferant wird bei Bedarf angelegt."""
    return await inventar.set_supplier(part, supplier, sku, url, note)


@tool
async def photo_upload_link(
    part: Annotated[str, Field(description="Teil-ID oder eindeutiger Name")],
) -> dict:
    """Erzeugt einen Einmal-Link (ca. 15 Min. gültig) zu einer Upload-Seite für Fotos
    dieses Teils. Am Handy: Kamera oder Galerie; am Rechner: Datei auswählen oder
    hineinziehen. Erstes Bild wird Hauptbild, weitere werden Anhänge.
    Den Link dem Nutzer als anklickbaren Link anzeigen."""
    return await photos.create_link(inventar, part)


# ===================================================================== Bestand buchen
@tool
async def add_stock(
    part: Annotated[str, Field(description="Teil-ID oder eindeutiger Name")],
    location: Annotated[str, Field(description="Lagerort (ID, Pfad oder eindeutiges Ende)")],
    quantity: Annotated[float, Field(gt=0)],
    notes: str = "",
) -> dict:
    """Zugang buchen: Menge eines Teils an einem Lagerort hinzufügen."""
    return await inventar.add_stock(part, location, quantity, notes)


@tool
async def remove_stock(
    part: Annotated[str, Field(description="Teil-ID oder eindeutiger Name")],
    quantity: Annotated[float, Field(gt=0)],
    location: Annotated[str | None, Field(description="Lagerort; nötig, wenn das Teil an mehreren Orten liegt")] = None,
    notes: str = "",
) -> dict:
    """Entnahme buchen (z. B. "3 Schrauben M3x10 aus Box 5 entnommen").
    Verhindert negativen Bestand."""
    return await inventar.remove_stock(part, quantity, location, notes)


@tool
async def move_stock(
    part: Annotated[str, Field(description="Teil-ID oder eindeutiger Name")],
    to_location: Annotated[str, Field(description="Ziel-Lagerort")],
    quantity: Annotated[float | None, Field(description="Menge; leer = alles vom Quellort")] = None,
    from_location: Annotated[str | None, Field(description="Quell-Lagerort; nötig, wenn das Teil an mehreren Orten liegt")] = None,
    notes: str = "",
) -> dict:
    """Bestand umlagern."""
    return await inventar.move_stock(part, to_location, quantity, from_location, notes)


# ===================================================================== HTTP
photos.register(mcp, inventar)

@mcp.custom_route("/health", methods=["GET"])
async def health(_: Request) -> JSONResponse:
    try:
        info = await inventar.api.server_info()
        return JSONResponse({"status": "ok", "inventree": info.get("version")})
    except Exception as e:  # pragma: no cover
        return JSONResponse({"status": "error", "detail": str(e)}, status_code=503)


def mcp_path() -> str:
    mode = os.environ.get("MCP_AUTH_MODE", "github").strip().lower()
    if mode == "secret":
        secret = os.environ.get("MCP_SECRET_PATH", "").strip("/")
        if len(secret) < 24:
            raise SystemExit("MCP_AUTH_MODE=secret erfordert MCP_SECRET_PATH mit mind. 24 Zeichen")
        return f"/{secret}/mcp"
    return "/mcp"


def main() -> None:
    import uvicorn

    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
    mode = os.environ.get("MCP_AUTH_MODE", "github")
    if mode == "none":
        log.warning("MCP_AUTH_MODE=none – keine Absicherung! Nur lokal verwenden.")
    app = mcp.http_app(path=mcp_path())
    log.info("MCP-Server startet (Absicherung: %s)", mode)
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8000")), proxy_headers=True,
                forwarded_allow_ips="*")


if __name__ == "__main__":
    main()
