"""DataUpdateCoordinator for the ETA integration.

On first refresh the coordinator walks ``/user/menu`` and reads
``/user/varinfo`` for every object once. That discovery tells us which
variables exist on this particular boiler, so the integration adapts to any
ETA model. Afterwards each update only reads the values (``/user/var``).

Reading uses plain GET requests only. Nothing is written to the boiler unless
a user explicitly changes a writable entity or calls a service, and only when
"allow writing" is enabled in the options.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.const import CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import EtaApiError, EtaConnectionError
from .const import CONF_ALLOW_WRITE, DEFAULT_ALLOW_WRITE, DEFAULT_SCAN_INTERVAL, DOMAIN
from .variables import EtaVariable, build_variable, normalize_uri

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry

_LOGGER = logging.getLogger(__name__)

# Be gentle with the ETAtouch web server: it is a small embedded device.
MAX_PARALLEL_REQUESTS = 4


@dataclass(slots=True)
class EtaData:
    """Result of one coordinator update."""

    values: dict[str, Any] = field(default_factory=dict)
    errors: list[Any] | None = None


class EtaDataUpdateCoordinator(DataUpdateCoordinator[EtaData]):
    """Discovers ETA variables and polls their values."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: Any) -> None:
        """Initialize the coordinator."""
        interval = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=interval),
        )
        self.client = client
        self.variables: dict[str, EtaVariable] = {}
        self.fubs: dict[str, str] = {}
        self._semaphore = asyncio.Semaphore(MAX_PARALLEL_REQUESTS)

    @property
    def allow_write(self) -> bool:
        """Return True if the user allowed writing to the boiler."""
        return bool(
            self.config_entry.options.get(CONF_ALLOW_WRITE, DEFAULT_ALLOW_WRITE)
        )

    async def _async_setup(self) -> None:
        """Discover all variables of this boiler once."""
        try:
            menu = await self.client.async_get_menu()
        except EtaApiError as err:
            raise UpdateFailed(f"Menü konnte nicht gelesen werden: {err}") from err

        # (uri, path within fub, fub uri, fub name), deduplicated by uri
        found: dict[str, tuple[list[str], str, str]] = {}

        def walk(node: Any, path: list[str], fub_uri: str, fub_name: str) -> None:
            uri = normalize_uri(node.uri)
            if uri and uri not in found:
                found[uri] = ([*path, node.name], fub_uri, fub_name)
            for child in node.children or ():
                walk(child, [*path, node.name], fub_uri, fub_name)

        for fub in menu:
            fub_uri = normalize_uri(fub.uri)
            self.fubs[fub_uri] = fub.name
            for child in fub.children or ():
                walk(child, [], fub_uri, fub.name)

        async def load(uri: str) -> EtaVariable | None:
            path, fub_uri, fub_name = found[uri]
            async with self._semaphore:
                try:
                    info = await self.client.async_get_var_info(f"/{uri}")
                except EtaConnectionError:
                    raise
                except EtaApiError as err:
                    # Pure menu nodes have no variable behind them.
                    _LOGGER.debug("Keine Variable unter %s: %s", uri, err)
                    return None
            if info is None:
                return None
            var = build_variable(info, path, fub_uri, fub_name)
            var.uri = uri
            return var

        try:
            results = await asyncio.gather(*(load(uri) for uri in found))
        except EtaApiError as err:
            raise UpdateFailed(
                f"Variablen konnten nicht gelesen werden: {err}"
            ) from err

        self.variables = {var.uri: var for var in results if var is not None}
        _LOGGER.debug(
            "%d ETA-Variablen in %d Modulen gefunden",
            len(self.variables),
            len(self.fubs),
        )

    async def _async_update_data(self) -> EtaData:
        """Read the current value of every discovered variable."""
        previous = self.data.values if self.data else {}
        failures = 0
        connection_error: Exception | None = None

        async def read(uri: str) -> tuple[str, Any]:
            nonlocal failures, connection_error
            async with self._semaphore:
                try:
                    return uri, await self.client.async_get_var(f"/{uri}")
                except EtaConnectionError as err:
                    connection_error = err
                except EtaApiError as err:
                    _LOGGER.debug("Wert %s nicht lesbar: %s", uri, err)
                failures += 1
                return uri, previous.get(uri)

        results = await asyncio.gather(*(read(uri) for uri in self.variables))
        if self.variables and failures == len(self.variables):
            raise UpdateFailed(f"Heizung nicht erreichbar: {connection_error}")

        errors = None
        if hasattr(self.client, "async_get_errors"):
            try:
                errors = list(await self.client.async_get_errors())
            except EtaApiError as err:
                _LOGGER.debug("Fehlerliste nicht lesbar: %s", err)

        return EtaData(values=dict(results), errors=errors)

    async def async_write(
        self,
        uri: str,
        raw_value: int | str,
        begin: int | None = None,
        end: int | None = None,
    ) -> None:
        """Write a raw value and refresh it. Only if writing is allowed."""
        if not self.allow_write:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="write_not_allowed"
            )
        uri = normalize_uri(uri)
        try:
            await self.client.async_set_var(f"/{uri}", raw_value, begin=begin, end=end)
            new_value = await self.client.async_get_var(f"/{uri}")
        except (EtaApiError, ValueError) as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="write_failed",
                translation_placeholders={"uri": uri, "error": str(err)},
            ) from err
        if self.data is not None:
            values = {**self.data.values, uri: new_value}
            self.async_set_updated_data(EtaData(values=values, errors=self.data.errors))
