"""Schlanker, asynchroner Client für die InvenTree-REST-API (getestet mit 1.7.x)."""

from __future__ import annotations

import os
from typing import Any

import httpx


class InvenTreeError(Exception):
    """Fehler, der so formuliert ist, dass Claude ihn dem Nutzer erklären kann."""


class InvenTree:
    def __init__(self, url: str | None = None, token: str | None = None, timeout: float = 30):
        self.url = (url or os.environ.get("INVENTREE_URL", "http://stocknroll-server:8000")).rstrip("/")
        self.token = token if token is not None else os.environ.get("INVENTREE_API_TOKEN", "")
        headers = {"Accept": "application/json"}
        if self.token:
            headers["Authorization"] = f"Token {self.token}"
        self.client = httpx.AsyncClient(base_url=self.url, headers=headers, timeout=timeout)

    async def close(self) -> None:
        await self.client.aclose()

    # ------------------------------------------------------------------ basics
    async def request(self, method: str, path: str, **kw: Any) -> Any:
        if not path.startswith("/api/"):
            path = "/api/" + path.lstrip("/")
        try:
            r = await self.client.request(method, path, **kw)
        except httpx.HTTPError as e:
            raise InvenTreeError(f"InvenTree nicht erreichbar ({self.url}): {e}") from e
        if r.status_code == 401 or r.status_code == 403:
            raise InvenTreeError(
                "InvenTree verweigert den Zugriff – ist INVENTREE_API_TOKEN gesetzt und gültig?"
            )
        if r.status_code >= 400:
            try:
                detail = r.json()
            except ValueError:
                detail = r.text[:500]
            raise InvenTreeError(f"InvenTree-Fehler {r.status_code} bei {method} {path}: {detail}")
        if r.status_code == 204 or not r.content:
            return None
        return r.json()

    async def get(self, path: str, **params: Any) -> Any:
        params = {k: v for k, v in params.items() if v is not None}
        return await self.request("GET", path, params=params)

    async def post(self, path: str, data: dict) -> Any:
        return await self.request("POST", path, json=data)

    async def patch(self, path: str, data: dict) -> Any:
        return await self.request("PATCH", path, json=data)

    async def delete(self, path: str) -> Any:
        return await self.request("DELETE", path)

    async def list(self, path: str, limit: int = 1000, **params: Any) -> list[dict]:
        """Holt eine Liste (mit Paginierung) bis maximal `limit` Einträge."""
        out: list[dict] = []
        offset = 0
        page = min(limit, 250)
        while len(out) < limit:
            data = await self.get(path, limit=page, offset=offset, **params)
            if isinstance(data, list):  # nicht paginierte Endpunkte
                return data[:limit]
            results = data.get("results", [])
            out.extend(results)
            if not data.get("next") or not results:
                break
            offset += len(results)
        return out[:limit]

    # ------------------------------------------------------------------ helpers
    async def server_info(self) -> dict:
        return await self.get("/api/")
