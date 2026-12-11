"""Async-Client für die ETAtouch REST-API.

Grundlage ist die offizielle Beschreibung "ETAtouch RESTful Webservices"
(Version 1.2). Unterstützt werden:

* ``GET  /user/api``            API-Version
* ``GET  /user/menu``           Menübaum (Funktionsblöcke und Objekte)
* ``GET  /user/var/<uri>``      aktueller Wert einer Variablen
* ``GET  /user/varinfo/<uri>``  Metadaten (schreibbar, Grenzen, Textwerte)
* ``GET  /user/errors``         aktive Störmeldungen
* ``POST /user/var/<uri>``      Wert schreiben (nur mit ``allow_write=True``)

Die Varset-Endpunkte (``/user/vars``) werden bewusst nicht verwendet: Ein
Varset anzulegen ist ein PUT auf das Gerät. Im Nur-Lese-Betrieb darf die
Integration nichts auf die Heizung schreiben, auch keine Varsets.
"""

from __future__ import annotations

import asyncio
import re
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from dataclasses import dataclass, field

import aiohttp

from .const import (
    API_PATH_API_VERSION,
    API_PATH_ERRORS,
    API_PATH_MENU,
    API_PATH_VAR,
    API_PATH_VARINFO,
    REQUEST_TIMEOUT,
)

# Eine ETA-URI besteht aus Zahlen-Segmenten, z. B. "/112/10021/0/0/12000".
_URI_RE = re.compile(r"^(/\d+)+$")
# Zeitfenster werden in 15-Minuten-Schritten seit Mitternacht angegeben.
_TIMESLOT_MIN = 0
_TIMESLOT_MAX = 96


class EtaApiError(Exception):
    """Allgemeiner Fehler der ETA-API."""


class EtaConnectionError(EtaApiError):
    """Die Heizung ist nicht erreichbar."""


class EtaInvalidResponseError(EtaApiError):
    """Die Antwort ist kein gültiges ETA-XML (z. B. falsches Gerät)."""


class EtaWriteNotAllowedError(EtaApiError):
    """Schreibzugriff ist in den Optionen deaktiviert."""


@dataclass(slots=True)
class EtaMenuNode:
    """Ein Knoten im Menübaum: Funktionsblock (fub) oder Objekt."""

    name: str
    uri: str
    children: list[EtaMenuNode] = field(default_factory=list)

    def walk(
        self, path: tuple[str, ...] = ()
    ) -> Iterator[tuple[EtaMenuNode, tuple[str, ...]]]:
        """Liefert diesen Knoten und alle Unterknoten samt Namenspfad."""
        own_path = (*path, self.name)
        yield self, own_path
        for child in self.children:
            yield from child.walk(own_path)


@dataclass(slots=True)
class EtaValue:
    """Ein gelesener Wert (Antwort von ``GET /user/var``)."""

    uri: str
    raw: int | str
    str_value: str
    unit: str
    dec_places: int
    scale_factor: int
    adv_text_offset: int

    @property
    def scaled_value(self) -> float | None:
        """Rohwert geteilt durch den Skalierungsfaktor, gerundet.

        ``None``, wenn der Rohwert nicht numerisch ist.
        """
        if not isinstance(self.raw, int):
            return None
        value = self.raw / (self.scale_factor or 1)
        return round(value, self.dec_places)


@dataclass(slots=True)
class EtaVarInfo:
    """Metadaten einer Variablen (Antwort von ``GET /user/varinfo``)."""

    uri: str
    name: str
    full_name: str
    unit: str
    dec_places: int
    scale_factor: int
    adv_text_offset: int
    is_writable: bool
    type: str
    min: int | None = None
    max: int | None = None
    default: int | None = None
    # Rohwert -> Anzeigetext, z. B. {1802: "Aus", 1803: "Ein"}
    valid_values: dict[int, str] = field(default_factory=dict)

    @property
    def is_text(self) -> bool:
        """True, wenn die Variable eine Auswahl aus Texten ist."""
        return self.type.upper() == "TEXT" or bool(self.valid_values)


@dataclass(slots=True)
class EtaErrorEntry:
    """Eine aktive Störmeldung (Antwort von ``GET /user/errors``)."""

    fub_uri: str
    fub_name: str
    msg: str
    priority: str
    time: str
    text: str


def _local(tag: str) -> str:
    """Entfernt den XML-Namespace aus einem Tag."""
    return tag.rsplit("}", 1)[-1]


def _children(elem: ET.Element, name: str) -> list[ET.Element]:
    return [child for child in elem if _local(child.tag) == name]


def _find(elem: ET.Element, name: str) -> ET.Element | None:
    for node in elem.iter():
        if _local(node.tag) == name:
            return node
    return None


def _int(value: str | None, default: int = 0) -> int:
    try:
        return int(value) if value not in (None, "") else default
    except ValueError:
        return default


def _opt_int(value: str | None) -> int | None:
    try:
        return int(value) if value not in (None, "") else None
    except ValueError:
        return None


def normalize_uri(uri: str) -> str:
    """Bringt eine URI auf die Form ``/112/10021/0/0/12000``.

    Akzeptiert auch Varianten mit Präfix ``/user/var`` bzw. ``/user/varinfo``
    oder ohne führenden Schrägstrich, wie sie die API selbst zurückgibt.
    """
    uri = uri.strip()
    for prefix in (API_PATH_VARINFO, API_PATH_VAR):
        if uri.startswith(prefix + "/"):
            uri = uri[len(prefix) :]
            break
    if not uri.startswith("/"):
        uri = "/" + uri
    uri = uri.rstrip("/")
    if not _URI_RE.match(uri):
        raise ValueError(f"Ungültige ETA-URI: {uri!r}")
    return uri


def to_raw(value: float, scale_factor: int) -> int:
    """Rechnet einen Anzeigewert in den Rohwert für ``POST /user/var`` um."""
    return round(value * (scale_factor or 1))


def parse_menu(root: ET.Element) -> list[EtaMenuNode]:
    """Wandelt die Antwort von ``/user/menu`` in eine Knotenliste."""
    menu = _find(root, "menu")
    if menu is None:
        raise EtaInvalidResponseError("Antwort enthält kein <menu>-Element")

    def build(elem: ET.Element) -> EtaMenuNode:
        return EtaMenuNode(
            name=elem.attrib.get("name", ""),
            uri=elem.attrib.get("uri", ""),
            children=[build(child) for child in _children(elem, "object")],
        )

    return [build(fub) for fub in _children(menu, "fub")]


def parse_value(elem: ET.Element) -> EtaValue:
    """Wandelt ein ``<value>``- oder ``<variable>``-Element in einen EtaValue."""
    text = (elem.text or "").strip()
    raw: int | str
    try:
        raw = int(text)
    except ValueError:
        raw = text
    return EtaValue(
        uri=normalize_uri(elem.attrib.get("uri", "")),
        raw=raw,
        str_value=elem.attrib.get("strValue", ""),
        unit=elem.attrib.get("unit", ""),
        dec_places=_int(elem.attrib.get("decPlaces")),
        scale_factor=_int(elem.attrib.get("scaleFactor"), 1) or 1,
        adv_text_offset=_int(elem.attrib.get("advTextOffset")),
    )


def parse_var_info(root: ET.Element, uri: str) -> EtaVarInfo:
    """Wandelt die Antwort von ``/user/varinfo`` in ein EtaVarInfo."""
    var = _find(root, "variable")
    if var is None:
        raise EtaInvalidResponseError("Antwort enthält kein <variable>-Element")
    type_elem = _find(var, "type")
    info = EtaVarInfo(
        uri=uri,
        name=var.attrib.get("name", ""),
        full_name=var.attrib.get("fullName", ""),
        unit=var.attrib.get("unit", ""),
        dec_places=_int(var.attrib.get("decPlaces")),
        scale_factor=_int(var.attrib.get("scaleFactor"), 1) or 1,
        adv_text_offset=_int(var.attrib.get("advTextOffset")),
        is_writable=var.attrib.get("isWritable", "0") == "1",
        type=(type_elem.text or "").strip() if type_elem is not None else "",
    )
    valid = _find(var, "validValues")
    if valid is not None:
        for child in valid:
            tag = _local(child.tag)
            raw = _opt_int((child.text or "").strip())
            if tag == "value" and raw is not None:
                info.valid_values[raw] = child.attrib.get("strValue", str(raw))
            elif tag == "min":
                info.min = raw
            elif tag == "max":
                info.max = raw
            elif tag in ("def", "default"):
                info.default = raw
    return info


def parse_errors(root: ET.Element) -> list[EtaErrorEntry]:
    """Wandelt die Antwort von ``/user/errors`` in eine Liste."""
    entries: list[EtaErrorEntry] = []
    for fub in root.iter():
        if _local(fub.tag) != "fub":
            continue
        for err in _children(fub, "error"):
            entries.append(
                EtaErrorEntry(
                    fub_uri=fub.attrib.get("uri", ""),
                    fub_name=fub.attrib.get("name", ""),
                    msg=err.attrib.get("msg", ""),
                    priority=err.attrib.get("priority", ""),
                    time=err.attrib.get("time", ""),
                    text=(err.text or "").strip(),
                )
            )
    return entries


class EtaApiClient:
    """Spricht die REST-Schnittstelle der ETA-Heizung an (http://host:8080)."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        host: str,
        port: int,
        allow_write: bool = False,
        timeout: float = REQUEST_TIMEOUT,
    ) -> None:
        self._session = session
        self._base_url = f"http://{host}:{port}"
        self._timeout = timeout
        self.allow_write = allow_write

    @property
    def base_url(self) -> str:
        """Basis-URL der Heizung."""
        return self._base_url

    async def _request(
        self, method: str, path: str, data: dict[str, str] | None = None
    ) -> ET.Element:
        url = f"{self._base_url}{path}"
        try:
            async with asyncio.timeout(self._timeout):
                async with self._session.request(method, url, data=data) as resp:
                    status = resp.status
                    text = await resp.text()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise EtaConnectionError(f"Fehler bei {method} {url}: {err}") from err

        try:
            root = ET.fromstring(text)
        except ET.ParseError as err:
            if status >= 400:
                raise EtaApiError(f"HTTP {status} bei {method} {url}") from err
            raise EtaInvalidResponseError(f"Ungültige XML-Antwort von {url}") from err

        # Die ETA-API meldet Fehler als <error>-Element, teils mit HTTP 200.
        error = root if _local(root.tag) == "error" else None
        if error is None:
            error = next(iter(_children(root, "error")), None)
        if error is not None:
            message = (error.text or "").strip() or f"HTTP {status}"
            raise EtaApiError(f"{method} {url}: {message}")
        if status >= 400:
            raise EtaApiError(f"HTTP {status} bei {method} {url}")
        return root

    async def async_get_api_version(self) -> str | None:
        """Liefert die API-Version (ältere Firmware kennt /user/api nicht)."""
        try:
            root = await self._request("GET", API_PATH_API_VERSION)
        except EtaConnectionError:
            raise
        except EtaApiError:
            return None
        api = _find(root, "api")
        return api.attrib.get("version") if api is not None else None

    async def async_get_menu(self) -> list[EtaMenuNode]:
        """Liefert den Menübaum mit allen verfügbaren Objekten (URIs)."""
        return parse_menu(await self._request("GET", API_PATH_MENU))

    async def async_get_var(self, uri: str) -> EtaValue:
        """Liest einen einzelnen Wert, z. B. uri='/112/10021/0/0/12000'."""
        uri = normalize_uri(uri)
        root = await self._request("GET", f"{API_PATH_VAR}{uri}")
        value = _find(root, "value")
        if value is None:
            raise EtaInvalidResponseError(f"Kein <value> für {uri}")
        result = parse_value(value)
        result.uri = uri
        return result

    async def async_get_var_info(self, uri: str) -> EtaVarInfo:
        """Liest die Metadaten einer Variablen (schreibbar, Grenzen, Texte)."""
        uri = normalize_uri(uri)
        root = await self._request("GET", f"{API_PATH_VARINFO}{uri}")
        return parse_var_info(root, uri)

    async def async_get_errors(self) -> list[EtaErrorEntry]:
        """Liest alle aktiven Störmeldungen."""
        return parse_errors(await self._request("GET", API_PATH_ERRORS))

    async def async_set_var(
        self,
        uri: str,
        value: int | str,
        begin: int | None = None,
        end: int | None = None,
    ) -> None:
        """Schreibt einen Rohwert. Nur erlaubt, wenn Schreibzugriff aktiv ist.

        ``value`` ist der unskalierte Rohwert (siehe :func:`to_raw`), bei
        Textvariablen der Rohwert aus ``EtaVarInfo.valid_values``.
        ``begin``/``end`` sind für Zeitfenster nötig (15-Minuten-Schritte
        seit Mitternacht, 0 bis 96).
        """
        if not self.allow_write:
            raise EtaWriteNotAllowedError(
                "Schreibzugriff ist in den Integrationsoptionen deaktiviert"
            )
        uri = normalize_uri(uri)
        data = {"value": str(value)}
        if (begin is None) != (end is None):
            raise ValueError("begin und end müssen gemeinsam angegeben werden")
        if begin is not None and end is not None:
            for slot in (begin, end):
                if not _TIMESLOT_MIN <= slot <= _TIMESLOT_MAX:
                    raise ValueError(f"Zeitfenster außerhalb 0..96: {slot}")
            data["begin"] = str(begin)
            data["end"] = str(end)

        root = await self._request("POST", f"{API_PATH_VAR}{uri}", data=data)
        if _find(root, "success") is None:
            raise EtaApiError(f"Schreiben von {uri} nicht bestätigt")
