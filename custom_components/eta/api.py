"""Minimaler async-Client für die ETAtouch REST-API."""

from __future__ import annotations

import asyncio
import xml.etree.ElementTree as ET

import aiohttp

from .const import (
    API_PATH_API_VERSION,
    API_PATH_MENU,
    API_PATH_VAR,
    REQUEST_TIMEOUT,
)


class EtaApiError(Exception):
    """Allgemeiner Fehler der ETA-API."""


class EtaConnectionError(EtaApiError):
    """Die Heizung ist nicht erreichbar."""


class EtaWriteNotAllowedError(EtaApiError):
    """Schreibzugriff ist in den Optionen deaktiviert."""


class EtaApiClient:
    """Spricht die REST-Schnittstelle der ETA-Heizung an (http://host:8080)."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        host: str,
        port: int,
        allow_write: bool = False,
    ) -> None:
        self._session = session
        self._base_url = f"http://{host}:{port}"
        self.allow_write = allow_write

    async def _request(
        self, method: str, path: str, data: dict[str, str] | None = None
    ) -> ET.Element:
        url = f"{self._base_url}{path}"
        try:
            async with asyncio.timeout(REQUEST_TIMEOUT):
                async with self._session.request(method, url, data=data) as resp:
                    resp.raise_for_status()
                    text = await resp.text()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise EtaConnectionError(f"Fehler bei {method} {url}: {err}") from err
        try:
            return ET.fromstring(text)
        except ET.ParseError as err:
            raise EtaApiError(f"Ungültige XML-Antwort von {url}") from err

    async def async_get_api_version(self) -> str | None:
        """Liefert die API-Version (ältere Firmware kennt /user/api nicht)."""
        try:
            root = await self._request("GET", API_PATH_API_VERSION)
        except EtaApiError:
            return None
        for elem in root.iter():
            if elem.tag.endswith("api"):
                return elem.attrib.get("version")
        return None

    async def async_get_menu(self) -> ET.Element:
        """Liefert den Menübaum mit allen verfügbaren Objekten (URIs)."""
        return await self._request("GET", API_PATH_MENU)

    async def async_get_var(self, uri: str) -> ET.Element:
        """Liest einen einzelnen Wert, z. B. uri='/112/10021/0/0/12000'."""
        return await self._request("GET", f"{API_PATH_VAR}{uri}")

    async def async_set_var(self, uri: str, value: str | int) -> ET.Element:
        """Schreibt einen Wert. Nur erlaubt, wenn Schreibzugriff aktiviert ist."""
        if not self.allow_write:
            raise EtaWriteNotAllowedError(
                "Schreibzugriff ist in den Integrationsoptionen deaktiviert"
            )
        return await self._request(
            "POST", f"{API_PATH_VAR}{uri}", data={"value": str(value)}
        )
