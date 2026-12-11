"""Die ETA-Heizung-Integration."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import EtaApiClient, EtaApiError
from .const import CONF_ALLOW_WRITE, DEFAULT_ALLOW_WRITE

# Plattformen (sensor, number, select, switch, ...) folgen in späteren Schritten.
PLATFORMS: list[Platform] = []


@dataclass
class EtaRuntimeData:
    """Laufzeitdaten eines Config-Eintrags."""

    client: EtaApiClient
    # Wird vom Coordinator-Schritt gesetzt (EtaDataUpdateCoordinator).
    coordinator: Any | None = None


type EtaConfigEntry = ConfigEntry[EtaRuntimeData]


async def async_setup_entry(hass: HomeAssistant, entry: EtaConfigEntry) -> bool:
    """Richtet die Integration für einen Config-Eintrag ein."""
    client = EtaApiClient(
        async_get_clientsession(hass),
        entry.data[CONF_HOST],
        entry.data[CONF_PORT],
        allow_write=entry.options.get(CONF_ALLOW_WRITE, DEFAULT_ALLOW_WRITE),
    )
    try:
        await client.async_get_menu()
    except EtaApiError as err:
        raise ConfigEntryNotReady(str(err)) from err

    entry.runtime_data = EtaRuntimeData(client=client)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: EtaConfigEntry) -> bool:
    """Entlädt einen Config-Eintrag."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_update_listener(hass: HomeAssistant, entry: EtaConfigEntry) -> None:
    """Lädt die Integration neu, wenn sich die Optionen ändern."""
    await hass.config_entries.async_reload(entry.entry_id)
