"""Fachlogik des Stock'n'Roll-Inventars auf Basis der InvenTree-API.

Alle Funktionen geben einfache dicts/lists zurück, damit sie sowohl vom
MCP-Server als auch von Tests und Skripten genutzt werden können.
Mehrdeutigkeiten werden nie geraten, sondern als `Mehrdeutig`-Fehler mit
Kandidatenliste gemeldet, damit Claude beim Nutzer nachfragen kann.
"""

from __future__ import annotations

import asyncio
import os
import re
from difflib import SequenceMatcher
from typing import Any

from .inventree import InvenTree, InvenTreeError

PATH_SPLIT = re.compile(r"\s*(?:/|>|→|»|\\|,)\s*")

# Lagerort-Typen, die beim Anlegen anhand des Namens erkannt werden
LOCATION_TYPES = {
    "Raum": "ti:home:outline",
    "Schrank": "ti:box-multiple:outline",
    "Regal": "ti:stack-2:outline",
    "Schublade": "ti:layout-navbar:outline",
    "Box": "ti:box:outline",
    "Fach": "ti:grid-dots:outline",
}

FILTER_OPS = {
    "=": "", "==": "", "eq": "",
    ">": "gt", "gt": "gt",
    ">=": "gte", "gte": "gte",
    "<": "lt", "lt": "lt",
    "<=": "lte", "lte": "lte",
    "!=": "ne", "ne": "ne",
    "contains": "icontains", "enthält": "icontains", "icontains": "icontains",
}


class Mehrdeutig(InvenTreeError):
    """Mehrere Treffer – Nutzer muss präzisieren."""


class NichtGefunden(InvenTreeError):
    """Kein Treffer."""


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", str(s)).strip().casefold()


def _split_path(path: str) -> list[str]:
    return [p for p in PATH_SPLIT.split(path.strip()) if p]


def _similar(a: str, b: str) -> float:
    return SequenceMatcher(None, _norm(a), _norm(b)).ratio()


def _num(x: Any) -> float | int:
    try:
        f = float(x)
    except (TypeError, ValueError):
        return 0
    return int(f) if f.is_integer() else f


class Inventar:
    def __init__(self, api: InvenTree | None = None, public_url: str | None = None):
        self.api = api or InvenTree()
        self.public_url = (public_url or os.environ.get("INVENTREE_PUBLIC_URL", "")).rstrip("/")
        self._templates: dict[str, dict] | None = None

    # ================================================================ Links
    def _link(self, kind: str, pk: int) -> str | None:
        if not self.public_url:
            return None
        return f"{self.public_url}/web/{kind}/{pk}/"

    # ================================================================ Vorlagen
    async def templates(self, refresh: bool = False) -> dict[str, dict]:
        if self._templates is None or refresh:
            items = await self.api.list("/api/parameter/template/")
            self._templates = {_norm(t["name"]): t for t in items}
        return self._templates

    async def ensure_template(
        self, name: str, units: str = "", description: str = "", choices: list[str] | None = None
    ) -> tuple[dict, bool]:
        """Gibt (Vorlage, neu_angelegt) zurück."""
        tpls = await self.templates()
        t = tpls.get(_norm(name))
        if t:
            return t, False
        # ähnliche Vorlage? -> nicht stillschweigend doppelt anlegen
        close = [v["name"] for k, v in tpls.items() if _similar(k, name) >= 0.85]
        if close:
            raise Mehrdeutig(
                f"Attribut '{name}' existiert nicht, aber ähnliche Attribute: {close}. "
                "Bitte eines davon verwenden oder den Nutzer fragen."
            )
        data = {"name": name.strip(), "units": units or "", "description": description or ""}
        if choices:
            data["choices"] = ", ".join(choices)
        t = await self.api.post("/api/parameter/template/", data)
        tpls[_norm(t["name"])] = t
        return t, True

    # ================================================================ Kategorien
    async def categories(self) -> list[dict]:
        return await self.api.list("/api/part/category/")

    async def resolve_category(self, ref: str | int) -> dict:
        if isinstance(ref, int) or str(ref).isdigit():
            return await self.api.get(f"/api/part/category/{int(ref)}/")
        cats = await self.categories()
        want = _split_path(str(ref))
        wantn = [_norm(x) for x in want]
        exact = [c for c in cats if [_norm(x) for x in _split_path(c["pathstring"])] == wantn]
        if len(exact) == 1:
            return exact[0]
        suffix = [
            c for c in cats
            if [_norm(x) for x in _split_path(c["pathstring"])][-len(wantn):] == wantn
        ]
        if len(suffix) == 1:
            return suffix[0]
        if len(suffix) > 1:
            raise Mehrdeutig(
                f"Kategorie '{ref}' ist mehrdeutig: {[c['pathstring'] for c in suffix]}"
            )
        sugg = sorted(cats, key=lambda c: -_similar(c["name"], want[-1]))[:5]
        raise NichtGefunden(
            f"Kategorie '{ref}' nicht gefunden. Ähnlich: {[c['pathstring'] for c in sugg]}"
        )

    async def category_templates(self, category_pk: int) -> list[dict]:
        rows = await self.api.list("/api/part/category/parameters/", category=category_pk)
        return rows

    async def list_categories(self) -> list[dict]:
        cats, links = await asyncio.gather(
            self.categories(), self.api.list("/api/part/category/parameters/")
        )
        by_cat: dict[int, list[str]] = {}
        for link in links:
            td = link.get("template_detail") or {}
            label = td.get("name", "?") + (f" [{td['units']}]" if td.get("units") else "")
            by_cat.setdefault(link["category"], []).append(label)
        out = []
        for c in sorted(cats, key=lambda c: c["pathstring"].casefold()):
            out.append({
                "id": c["pk"],
                "pfad": c["pathstring"],
                "beschreibung": c.get("description") or "",
                "attribute": by_cat.get(c["pk"], []),
                "anzahl_teile": c.get("part_count"),
            })
        return out

    async def create_category(
        self, path: str, description: str = "", attributes: list[dict] | None = None
    ) -> dict:
        """Legt fehlende Ebenen eines Kategoriepfads an und verknüpft Attribute."""
        parts = _split_path(path)
        if not parts:
            raise InvenTreeError("Leerer Kategoriepfad")
        cats = await self.categories()
        parent = None
        created = []
        for i, name in enumerate(parts):
            match = [
                c for c in cats
                if _norm(c["name"]) == _norm(name) and c.get("parent") == (parent["pk"] if parent else None)
            ]
            if match:
                parent = match[0]
                continue
            # ähnlich benannte Geschwister? -> Rückfrage statt Dublette
            siblings = [
                c for c in cats
                if c.get("parent") == (parent["pk"] if parent else None) and _similar(c["name"], name) >= 0.8
            ]
            if siblings:
                raise Mehrdeutig(
                    f"Kategorie '{name}' existiert nicht, aber ähnlich: "
                    f"{[c['pathstring'] for c in siblings]}. Bitte bestehende verwenden oder nachfragen."
                )
            data = {"name": name, "description": description if i == len(parts) - 1 else ""}
            if parent:
                data["parent"] = parent["pk"]
            parent = await self.api.post("/api/part/category/", data)
            cats.append(parent)
            created.append(parent["pathstring"])
        linked = await self.add_category_attributes(parent["pk"], attributes or [])
        return {
            "id": parent["pk"],
            "pfad": parent["pathstring"],
            "neu_angelegt": created,
            **linked,
        }

    async def add_category_attributes(self, category_pk: int, attributes: list[dict]) -> dict:
        existing = {link["template"] for link in await self.category_templates(category_pk)}
        new_templates, linked = [], []
        for a in attributes:
            if isinstance(a, str):
                a = {"name": a}
            t, is_new = await self.ensure_template(
                a["name"], a.get("units", ""), a.get("description", ""), a.get("choices")
            )
            if is_new:
                new_templates.append(t["name"])
            if t["pk"] not in existing:
                await self.api.post(
                    "/api/part/category/parameters/",
                    {"category": category_pk, "template": t["pk"], "default_value": a.get("default", "") or ""},
                )
                existing.add(t["pk"])
                linked.append(t["name"])
        return {"neue_attribute": new_templates, "verknuepfte_attribute": linked}

    # ================================================================ Lagerorte
    async def locations(self) -> list[dict]:
        return await self.api.list("/api/stock/location/", limit=5000)

    async def resolve_location(self, ref: str | int) -> dict:
        if isinstance(ref, int) or str(ref).isdigit():
            return await self.api.get(f"/api/stock/location/{int(ref)}/")
        locs = await self.locations()
        want = [_norm(x) for x in _split_path(str(ref))]
        if not want:
            raise NichtGefunden("Kein Lagerort angegeben")
        exact = [l for l in locs if [_norm(x) for x in _split_path(l["pathstring"])] == want]
        if len(exact) == 1:
            return exact[0]
        # Pfad-Ende passt (z. B. "Box 5" oder "Regal 2/Box 5")
        suffix = [l for l in locs if [_norm(x) for x in _split_path(l["pathstring"])][-len(want):] == want]
        if len(suffix) == 1:
            return suffix[0]
        if len(suffix) > 1:
            raise Mehrdeutig(f"Lagerort '{ref}' ist mehrdeutig: {[l['pathstring'] for l in suffix]}")
        # Teilsequenz (z. B. "Werkstatt/Box 5" ohne Regal)
        def subseq(path: list[str]) -> bool:
            it = iter(path)
            return all(any(w == p for p in it) for w in want) and path[-1] == want[-1]
        sub = [l for l in locs if subseq([_norm(x) for x in _split_path(l["pathstring"])])]
        if len(sub) == 1:
            return sub[0]
        if len(sub) > 1:
            raise Mehrdeutig(f"Lagerort '{ref}' ist mehrdeutig: {[l['pathstring'] for l in sub]}")
        sugg = sorted(locs, key=lambda l: -_similar(l["name"], want[-1]))[:5]
        raise NichtGefunden(
            f"Lagerort '{ref}' nicht gefunden. Ähnlich: {[l['pathstring'] for l in sugg]}. "
            "Ggf. mit create_location anlegen."
        )

    async def find_locations(self, query: str) -> list[dict]:
        locs = await self.locations()
        q = _norm(query)
        words = q.split()
        hits = [l for l in locs if all(w in _norm(l["pathstring"]) for w in words)]
        if not hits:
            hits = sorted(locs, key=lambda l: -_similar(l["pathstring"], query))[:5]
        return [self._loc_summary(l) for l in hits[:30]]

    def _loc_summary(self, l: dict) -> dict:
        return {
            "id": l["pk"],
            "pfad": l["pathstring"],
            "beschreibung": l.get("description") or "",
            "artikel": l.get("items"),
            "unterorte": l.get("sublocations"),
            "link": self._link("stock/location", l["pk"]),
        }

    async def _location_types(self) -> dict[str, int]:
        types = await self.api.list("/api/stock/location-type/")
        return {_norm(t["name"]): t["pk"] for t in types}

    async def create_location(self, path: str, description: str = "") -> dict:
        parts = _split_path(path)
        if not parts:
            raise InvenTreeError("Leerer Lagerort-Pfad")
        locs = await self.locations()
        types = await self._location_types()
        parent = None
        created = []
        for i, name in enumerate(parts):
            pk = parent["pk"] if parent else None
            match = [l for l in locs if _norm(l["name"]) == _norm(name) and l.get("parent") == pk]
            if match:
                parent = match[0]
                continue
            data: dict[str, Any] = {"name": name}
            if i == len(parts) - 1 and description:
                data["description"] = description
            if pk:
                data["parent"] = pk
            first_word = _norm(name).split(" ")[0]
            if first_word in types:
                data["location_type"] = types[first_word]
            parent = await self.api.post("/api/stock/location/", data)
            locs.append(parent)
            created.append(parent["pathstring"])
        return {**self._loc_summary(parent), "neu_angelegt": created}

    # ================================================================ Teile
    async def resolve_part(self, ref: str | int) -> dict:
        if isinstance(ref, int) or str(ref).isdigit():
            return await self.api.get(f"/api/part/{int(ref)}/", category_detail=True)
        name = str(ref)
        hits = await self.api.list("/api/part/", limit=50, search=name, active=True, category_detail=True)
        exact = [p for p in hits if _norm(p["name"]) == _norm(name) or _norm(p["full_name"]) == _norm(name)]
        if len(exact) == 1:
            return exact[0]
        if len(hits) == 1:
            return hits[0]
        if not hits:
            raise NichtGefunden(f"Kein Teil zu '{name}' gefunden. Ggf. mit create_part anlegen.")
        raise Mehrdeutig(
            f"'{name}' ist mehrdeutig, bitte per ID wählen: "
            + "; ".join(f"#{p['pk']} {p['full_name']} (Bestand {_num(p.get('in_stock'))})" for p in hits[:15])
        )

    async def part_parameters(self, part_pk: int) -> dict[str, str]:
        rows = await self.api.list("/api/parameter/", model_type="part.part", model_id=part_pk)
        out = {}
        for r in rows:
            td = r.get("template_detail") or {}
            if r.get("data") not in (None, ""):
                out[td.get("name", str(r["template"]))] = r["data"] + (
                    f" {td['units']}" if td.get("units") and not re.search(r"[a-zA-ZΩµ%]", r["data"]) else ""
                )
        return out

    async def set_part_parameters(
        self, part_pk: int, attributes: dict[str, Any], category_pk: int | None = None
    ) -> dict:
        """Setzt Attributwerte. Fehlende Attribut-Vorlagen werden angelegt
        (und mit der Kategorie verknüpft), ähnliche Namen führen zur Rückfrage."""
        existing = {r["template"]: r for r in await self.api.list(
            "/api/parameter/", model_type="part.part", model_id=part_pk)}
        new_templates = []
        for name, value in attributes.items():
            units = ""
            m = re.match(r"^(.*?)\s*\[(.+)\]\s*$", name)  # "Länge [mm]"
            if m:
                name, units = m.group(1), m.group(2)
            t, is_new = await self.ensure_template(name, units)
            if is_new:
                new_templates.append(t["name"])
                if category_pk:
                    await self.api.post("/api/part/category/parameters/",
                                        {"category": category_pk, "template": t["pk"], "default_value": ""})
            value = "" if value is None else str(value).strip()
            row = existing.get(t["pk"])
            if row and not value:
                await self.api.delete(f"/api/parameter/{row['pk']}/")
            elif row:
                if row.get("data") != value:
                    await self.api.patch(f"/api/parameter/{row['pk']}/", {"data": value})
            elif value:
                await self.api.post("/api/parameter/", {
                    "template": t["pk"], "model_type": "part.part", "model_id": part_pk, "data": value,
                })
        return {"neue_attribute": new_templates}

    async def create_part(
        self,
        name: str,
        category: str | int,
        description: str = "",
        attributes: dict[str, Any] | None = None,
        units: str = "",
        minimum_stock: float | None = None,
        keywords: str = "",
        link: str = "",
        force: bool = False,
    ) -> dict:
        cat = await self.resolve_category(category)
        if not force:
            similar = await self.api.list("/api/part/", limit=10, search=name, active=True)
            exact = [p for p in similar if _norm(p["name"]) == _norm(name)]
            if exact:
                raise Mehrdeutig(
                    f"Teil existiert bereits: #{exact[0]['pk']} {exact[0]['full_name']}. "
                    "Bestehendes verwenden (oder force=true, wenn wirklich ein neues Teil gemeint ist)."
                )
            close = [p for p in similar if _similar(p["name"], name) >= 0.85]
            if close:
                raise Mehrdeutig(
                    "Sehr ähnliche Teile vorhanden: "
                    + "; ".join(f"#{p['pk']} {p['full_name']}" for p in close)
                    + ". Bestehendes verwenden oder mit force=true trotzdem neu anlegen."
                )
        data: dict[str, Any] = {
            "name": name.strip(),
            "description": description or "",
            "category": cat["pk"],
            "component": True,
            "purchaseable": True,
            "active": True,
            "keywords": keywords or "",
            "units": units or "",
            "copy_category_parameters": False,
        }
        if minimum_stock is not None:
            data["minimum_stock"] = minimum_stock
        if link:
            data["link"] = link
        part = await self.api.post("/api/part/", data)
        res = await self.set_part_parameters(part["pk"], attributes or {}, cat["pk"])
        return {
            "id": part["pk"],
            "name": part["full_name"],
            "kategorie": cat["pathstring"],
            "attribute": await self.part_parameters(part["pk"]),
            "link": self._link("part", part["pk"]),
            "foto": "noch keins – Nutzer fragen, ob er eins hinzufügen möchte (photo_upload_link)",
            **res,
        }

    async def update_part(
        self,
        part: str | int,
        name: str | None = None,
        description: str | None = None,
        category: str | int | None = None,
        attributes: dict[str, Any] | None = None,
        minimum_stock: float | None = None,
        keywords: str | None = None,
        link: str | None = None,
    ) -> dict:
        p = await self.resolve_part(part)
        data: dict[str, Any] = {}
        if name is not None:
            data["name"] = name
        if description is not None:
            data["description"] = description
        if keywords is not None:
            data["keywords"] = keywords
        if link is not None:
            data["link"] = link
        if minimum_stock is not None:
            data["minimum_stock"] = minimum_stock
        if category is not None:
            data["category"] = (await self.resolve_category(category))["pk"]
        if data:
            p = await self.api.patch(f"/api/part/{p['pk']}/", data)
        res = {}
        if attributes:
            res = await self.set_part_parameters(p["pk"], attributes, p.get("category"))
        return {**(await self.get_part(p["pk"])), **res}

    async def _stock_items(self, part_pk: int, location_pk: int | None = None, cascade: bool = False) -> list[dict]:
        params: dict[str, Any] = {"part": part_pk, "in_stock": True, "location_detail": True}
        if location_pk is not None:
            params["location"] = location_pk
            params["cascade"] = cascade
        return await self.api.list("/api/stock/", **params)

    def _stock_by_location(self, items: list[dict]) -> list[dict]:
        agg: dict[Any, dict] = {}
        for s in items:
            ld = s.get("location_detail") or {}
            key = s.get("location")
            row = agg.setdefault(key, {
                "ort_id": key,
                "ort": ld.get("pathstring") or "(kein Lagerort)",
                "menge": 0,
            })
            row["menge"] = _num(row["menge"] + float(s["quantity"]))
        return sorted(agg.values(), key=lambda r: r["ort"])

    async def get_part(self, part: str | int) -> dict:
        p = await self.resolve_part(part)
        params, items, suppliers = await asyncio.gather(
            self.part_parameters(p["pk"]),
            self._stock_items(p["pk"]),
            self.api.list("/api/company/part/", part=p["pk"], supplier_detail=True),
        )
        cat = p.get("category_detail") or {}
        return {
            "id": p["pk"],
            "name": p["full_name"],
            "beschreibung": p.get("description") or "",
            "kategorie": cat.get("pathstring") or p.get("category_name"),
            "einheit": p.get("units") or "Stück",
            "attribute": params,
            "bestand_gesamt": _num(p.get("in_stock") or p.get("total_in_stock")),
            "mindestbestand": _num(p.get("minimum_stock")),
            "lagerorte": self._stock_by_location(items),
            "lieferanten": [
                {
                    "lieferant": (s.get("supplier_detail") or {}).get("name"),
                    "bestellnummer": s.get("SKU"),
                    "link": s.get("link"),
                    "notiz": s.get("note") or "",
                }
                for s in suppliers
            ],
            "stichworte": p.get("keywords") or "",
            "link": self._link("part", p["pk"]),
            "bild": (self.public_url + p["image"]) if p.get("image") and self.public_url else None,
        }

    async def search_parts(
        self,
        query: str = "",
        category: str | int | None = None,
        filters: list[dict] | None = None,
        only_in_stock: bool = False,
        limit: int = 30,
    ) -> dict:
        params: dict[str, Any] = {"active": True, "parameters": True, "category_detail": True}
        if query:
            params["search"] = query
        if category is not None:
            cat = await self.resolve_category(category)
            params["category"] = cat["pk"]
            params["cascade"] = True
        if only_in_stock:
            params["has_stock"] = True
        for f in filters or []:
            t = (await self.templates()).get(_norm(f["attribute"]))
            if not t:
                raise NichtGefunden(
                    f"Attribut '{f['attribute']}' unbekannt. Vorhanden: "
                    f"{sorted(v['name'] for v in (await self.templates()).values())}"
                )
            op = FILTER_OPS.get(str(f.get("op", "=")).strip().lower())
            if op is None:
                raise InvenTreeError(f"Unbekannter Operator '{f.get('op')}'. Erlaubt: =, >, >=, <, <=, !=, contains")
            key = f"parameter_{t['pk']}" + (f"_{op}" if op else "")
            params[key] = str(f["value"])
        parts = await self.api.list("/api/part/", limit=limit, **params)
        stock = await asyncio.gather(*(self._stock_items(p["pk"]) for p in parts))
        rows = []
        for p, items in zip(parts, stock):
            attrs = {}
            for r in p.get("parameters") or []:
                td = r.get("template_detail") or {}
                if r.get("data") not in (None, ""):
                    attrs[td.get("name", "?")] = r["data"] + (
                        f" {td['units']}" if td.get("units") and not re.search(r"[a-zA-ZΩµ%]", r["data"]) else ""
                    )
            rows.append({
                "id": p["pk"],
                "name": p["full_name"],
                "kategorie": (p.get("category_detail") or {}).get("pathstring") or p.get("category_name"),
                "attribute": attrs,
                "bestand": _num(p.get("in_stock")),
                "lagerorte": self._stock_by_location(items),
            })
        return {"anzahl": len(rows), "treffer": rows, "hinweis": None if len(rows) < limit else "Limit erreicht – ggf. Suche eingrenzen"}

    # ================================================================ Bestand
    async def location_contents(self, location: str | int, include_sublocations: bool = True) -> dict:
        loc = await self.resolve_location(location)
        items, subs = await asyncio.gather(
            self.api.list("/api/stock/", limit=5000, location=loc["pk"], cascade=include_sublocations,
                          in_stock=True, part_detail=True, location_detail=True),
            self.api.list("/api/stock/location/", parent=loc["pk"]),
        )
        agg: dict[tuple, dict] = {}
        for s in items:
            pd = s.get("part_detail") or {}
            ld = s.get("location_detail") or {}
            key = (s["part"], s.get("location"))
            row = agg.setdefault(key, {
                "teil_id": s["part"],
                "teil": pd.get("full_name") or pd.get("name"),
                "menge": 0,
                "einheit": pd.get("units") or "Stück",
                "ort": ld.get("pathstring"),
            })
            row["menge"] = _num(row["menge"] + float(s["quantity"]))
        return {
            **self._loc_summary(loc),
            "unterorte": [{"id": l["pk"], "name": l["name"]} for l in subs],
            "inhalt": sorted(agg.values(), key=lambda r: (r["ort"] or "", (r["teil"] or "").casefold())),
        }

    async def _pick_part_location(self, part: str | int, location: str | int | None):
        p = await self.resolve_part(part)
        loc = await self.resolve_location(location) if location not in (None, "") else None
        return p, loc

    async def add_stock(
        self, part: str | int, location: str | int, quantity: float, notes: str = ""
    ) -> dict:
        if quantity <= 0:
            raise InvenTreeError("Menge muss größer als 0 sein")
        p, loc = await self._pick_part_location(part, location)
        if loc is None:
            raise InvenTreeError("Lagerort fehlt")
        items = await self._stock_items(p["pk"], loc["pk"], cascade=False)
        note = notes or "Zugang (Claude)"
        if items:
            await self.api.post("/api/stock/add/", {"items": [{"pk": items[0]["pk"], "quantity": quantity}], "notes": note})
        else:
            await self.api.post("/api/stock/", {
                "part": p["pk"], "location": loc["pk"], "quantity": quantity, "notes": note,
            })
        return await self._stock_result(p, loc, f"+{_num(quantity)}")

    async def remove_stock(
        self, part: str | int, quantity: float, location: str | int | None = None, notes: str = ""
    ) -> dict:
        if quantity <= 0:
            raise InvenTreeError("Menge muss größer als 0 sein")
        p, loc = await self._pick_part_location(part, location)
        items = await self._stock_items(p["pk"], loc["pk"] if loc else None, cascade=True)
        if not items:
            where = f" in {loc['pathstring']}" if loc else ""
            raise NichtGefunden(f"Kein Bestand von '{p['full_name']}'{where}.")
        locs = {s.get("location") for s in items}
        if loc is None and len(locs) > 1:
            raise Mehrdeutig(
                f"'{p['full_name']}' liegt an mehreren Orten – bitte Ort angeben: "
                + "; ".join(f"{r['ort']}: {r['menge']}" for r in self._stock_by_location(items))
            )
        if loc is not None and len(locs) > 1:
            # Ort ist übergeordnet (z. B. Regal) und Teil liegt in mehreren Unterorten
            exact = [s for s in items if s.get("location") == loc["pk"]]
            if not exact:
                raise Mehrdeutig(
                    f"'{p['full_name']}' liegt in mehreren Unterorten von {loc['pathstring']}: "
                    + "; ".join(f"{r['ort']}: {r['menge']}" for r in self._stock_by_location(items))
                )
            items = exact
        total = sum(float(s["quantity"]) for s in items)
        if quantity > total + 1e-9:
            raise InvenTreeError(
                f"Nicht genug Bestand: angefragt {_num(quantity)}, vorhanden {_num(total)} "
                f"in {self._stock_by_location(items)[0]['ort']}."
            )
        rest = quantity
        payload = []
        for s in sorted(items, key=lambda s: float(s["quantity"])):
            take = min(rest, float(s["quantity"]))
            if take > 0:
                payload.append({"pk": s["pk"], "quantity": take})
                rest -= take
        await self.api.post("/api/stock/remove/", {"items": payload, "notes": notes or "Entnahme (Claude)"})
        used_loc = loc or await self.resolve_location(items[0]["location"])
        return await self._stock_result(p, used_loc, f"-{_num(quantity)}")

    async def move_stock(
        self,
        part: str | int,
        to_location: str | int,
        quantity: float | None = None,
        from_location: str | int | None = None,
        notes: str = "",
    ) -> dict:
        p, src = await self._pick_part_location(part, from_location)
        dst = await self.resolve_location(to_location)
        items = await self._stock_items(p["pk"], src["pk"] if src else None, cascade=False if src else True)
        items = [s for s in items if s.get("location") != dst["pk"]]
        if not items:
            raise NichtGefunden(f"Kein Bestand von '{p['full_name']}' zum Umlagern gefunden.")
        if len({s.get('location') for s in items}) > 1:
            raise Mehrdeutig(
                f"'{p['full_name']}' liegt an mehreren Orten – bitte Quellort angeben: "
                + "; ".join(f"{r['ort']}: {r['menge']}" for r in self._stock_by_location(items))
            )
        src = src or await self.resolve_location(items[0]["location"])
        total = sum(float(s["quantity"]) for s in items)
        qty = total if quantity is None else quantity
        if qty <= 0 or qty > total + 1e-9:
            raise InvenTreeError(f"Ungültige Menge {_num(qty)} (vorhanden {_num(total)} in {src['pathstring']})")
        note = notes or f"Umgelagert von {src['pathstring']} nach {dst['pathstring']} (Claude)"
        dst_items = await self._stock_items(p["pk"], dst["pk"], cascade=False)
        if dst_items:
            # am Ziel existiert schon Bestand -> zusammenführen statt zweiten Posten anlegen
            await self.remove_stock(p["pk"], qty, src["pk"], note)
            await self.api.post("/api/stock/add/", {"items": [{"pk": dst_items[0]["pk"], "quantity": qty}], "notes": note})
        else:
            rest, payload = qty, []
            for s in items:
                take = min(rest, float(s["quantity"]))
                if take > 0:
                    payload.append({"pk": s["pk"], "quantity": take})
                    rest -= take
            await self.api.post("/api/stock/transfer/", {"items": payload, "location": dst["pk"], "notes": note})
        res = await self._stock_result(p, dst, f"{_num(qty)} umgelagert")
        res["von"] = src["pathstring"]
        return res

    async def _stock_result(self, p: dict, loc: dict, aktion: str) -> dict:
        at_loc, all_items = await asyncio.gather(
            self._stock_items(p["pk"], loc["pk"], cascade=False), self._stock_items(p["pk"])
        )
        return {
            "aktion": aktion,
            "teil": p["full_name"],
            "teil_id": p["pk"],
            "ort": loc["pathstring"],
            "bestand_am_ort": _num(sum(float(s["quantity"]) for s in at_loc)),
            "bestand_gesamt": _num(sum(float(s["quantity"]) for s in all_items)),
        }

    async def low_stock(self) -> list[dict]:
        parts = await self.api.list("/api/part/", low_stock=True, active=True)
        return [
            {"id": p["pk"], "name": p["full_name"], "bestand": _num(p.get("in_stock")),
             "mindestbestand": _num(p.get("minimum_stock"))}
            for p in parts
        ]

    async def inventory(
        self, category: str | int | None = None, location: str | int | None = None, limit: int = 2000
    ) -> dict:
        params: dict[str, Any] = {"in_stock": True, "part_detail": True, "location_detail": True}
        title = []
        if category is not None:
            cat = await self.resolve_category(category)
            params["category"] = cat["pk"]
            title.append(f"Kategorie {cat['pathstring']}")
        if location is not None:
            loc = await self.resolve_location(location)
            params["location"] = loc["pk"]
            params["cascade"] = True
            title.append(f"Ort {loc['pathstring']}")
        items = await self.api.list("/api/stock/", limit=limit, **params)
        agg: dict[tuple, dict] = {}
        for s in items:
            pd = s.get("part_detail") or {}
            key = (s["part"], s.get("location"))
            row = agg.setdefault(key, {
                "teil_id": s["part"],
                "teil": pd.get("full_name"),
                "ort": (s.get("location_detail") or {}).get("pathstring"),
                "menge": 0,
            })
            row["menge"] = _num(row["menge"] + float(s["quantity"]))
        rows = sorted(agg.values(), key=lambda r: ((r["teil"] or "").casefold(), r["ort"] or ""))
        return {"filter": ", ".join(title) or "gesamtes Inventar", "positionen": len(rows), "zeilen": rows}

    # ================================================================ Lieferanten
    async def set_supplier(
        self,
        part: str | int,
        supplier: str,
        sku: str = "",
        url: str = "",
        note: str = "",
        supplier_website: str = "",
    ) -> dict:
        p = await self.resolve_part(part)
        companies = await self.api.list("/api/company/", is_supplier=True, limit=2000)
        match = [c for c in companies if _norm(c["name"]) == _norm(supplier)]
        created = False
        if match:
            comp = match[0]
        else:
            close = [c["name"] for c in companies if _similar(c["name"], supplier) >= 0.8]
            if close:
                raise Mehrdeutig(f"Lieferant '{supplier}' unbekannt, aber ähnlich: {close}")
            comp = await self.api.post("/api/company/", {
                "name": supplier.strip(), "is_supplier": True, "is_customer": False,
                "is_manufacturer": False, "website": supplier_website or "",
            })
            created = True
        sku = sku.strip() or f"{p['pk']}-{_norm(supplier)[:10]}"
        existing = await self.api.list("/api/company/part/", part=p["pk"], supplier=comp["pk"])
        same = [s for s in existing if s.get("SKU") == sku]
        data = {"part": p["pk"], "supplier": comp["pk"], "SKU": sku, "link": url or "", "note": note or ""}
        if same:
            await self.api.patch(f"/api/company/part/{same[0]['pk']}/", data)
        else:
            await self.api.post("/api/company/part/", data)
        return {"teil": p["full_name"], "lieferant": comp["name"], "lieferant_neu": created,
                "bestellnummer": sku, "link": url or None}

    # ================================================================ Historie
    async def recent_changes(self, limit: int = 20, part: str | int | None = None) -> list[dict]:
        """Letzte Bestandsbewegungen (Zugang, Entnahme, Umlagerung, Korrektur)."""
        params: dict[str, Any] = {"model_type": "stock.stockitem", "ordering": "-timestamp"}
        if part is not None:
            p = await self.resolve_part(part)
            params["search"] = p["name"]
        rows = await self.api.list("/api/audit/", limit=limit, **params)
        out = []
        for r in rows:
            ch = r.get("changes") or {}
            row = {
                "zeit": r.get("timestamp"),
                "ereignis": r.get("event_label") or r.get("action_label"),
                "posten": r.get("object_repr"),
                "notiz": r.get("notes") or "",
                "benutzer": r.get("actor_username"),
            }
            if "quantity" in ch and isinstance(ch["quantity"], list):
                old, new = ch["quantity"]
                row["menge"] = f"{_num(old)} -> {_num(new)}"
            out.append(row)
        return out
