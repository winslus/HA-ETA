"""Die ETA-Heizung-Integration."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import CONF_HOST, CONF_PORT, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import EtaApiClient
from .const import CONF_ALLOW_WRITE, DEFAULT_ALLOW_WRITE, DOMAIN
from .coordinator import EtaDataUpdateCoordinator
from .entity import main_device_info
from .services import async_register_services, async_remove_services

READ_PLATFORMS: list[Platform] = [Platform.SENSOR, Platform.BINARY_SENSOR]
# Only set up when "allow writing" is enabled in the options.
WRITE_PLATFORMS: list[Platform] = [Platform.NUMBER, Platform.SELECT, Platform.SWITCH]


@dataclass(slots=True)
class EtaRuntimeData:
    """Laufzeitdaten eines Config-Eintrags."""

    client: EtaApiClient
    coordinator: EtaDataUpdateCoordinator


type EtaConfigEntry = ConfigEntry[EtaRuntimeData]


def _allow_write(entry: ConfigEntry) -> bool:
    return bool(entry.options.get(CONF_ALLOW_WRITE, DEFAULT_ALLOW_WRITE))


def _platforms(entry: ConfigEntry) -> list[Platform]:
    return READ_PLATFORMS + (WRITE_PLATFORMS if _allow_write(entry) else [])


async def async_setup_entry(hass: HomeAssistant, entry: EtaConfigEntry) -> bool:
    """Richtet die Integration für einen Config-Eintrag ein."""
    client = EtaApiClient(
        async_get_clientsession(hass),
        entry.data[CONF_HOST],
        entry.data[CONF_PORT],
        allow_write=_allow_write(entry),
    )
    coordinator = EtaDataUpdateCoordinator(hass, entry, client)
    # Discovers all variables of this boiler, raises ConfigEntryNotReady if offline.
    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = EtaRuntimeData(client=client, coordinator=coordinator)
    # The boiler itself; every ETA module (Kessel, Puffer, ...) hangs below it.
    dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, **main_device_info(coordinator)
    )
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    await hass.config_entries.async_forward_entry_setups(entry, _platforms(entry))
    if _allow_write(entry):
        async_register_services(hass)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: EtaConfigEntry) -> bool:
    """Entlädt einen Config-Eintrag."""
    unloaded = await hass.config_entries.async_unload_platforms(
        entry, _platforms(entry)
    )
    if unloaded and not any(
        other.entry_id != entry.entry_id
        and other.state is ConfigEntryState.LOADED
        and _allow_write(other)
        for other in hass.config_entries.async_entries(DOMAIN)
    ):
        async_remove_services(hass)
    return unloaded


async def _async_update_listener(hass: HomeAssistant, entry: EtaConfigEntry) -> None:
    """Lädt die Integration neu, wenn sich die Optionen ändern."""
    await hass.config_entries.async_reload(entry.entry_id)
