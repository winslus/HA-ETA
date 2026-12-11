"""Switch entities for writable ETA on/off values (only with "allow writing")."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import EtaConfigEntry
from .entity import EtaEntity, variables_for
from .variables import binary_codes

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EtaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up ETA switches."""
    coordinator = entry.runtime_data.coordinator
    if not coordinator.allow_write:
        return
    async_add_entities(
        EtaSwitch(coordinator, var, name)
        for var, name in variables_for(coordinator, "switch")
    )


class EtaSwitch(EtaEntity, SwitchEntity):
    """A writable ETA value with two states such as Ein/Aus."""

    _attr_entity_category = EntityCategory.CONFIG

    @property
    def _codes(self) -> tuple[int, int]:
        codes = binary_codes(self.variable.options)
        assert codes is not None
        return codes

    @property
    def is_on(self) -> bool | None:
        """Return True if the value is 'on'."""
        try:
            raw = int(self.raw)
        except (TypeError, ValueError):
            return None
        if raw not in self._codes:
            return None
        return raw == self._codes[0]

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Switch on."""
        await self.coordinator.async_write(self.variable.uri, self._codes[0])

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Switch off."""
        await self.coordinator.async_write(self.variable.uri, self._codes[1])
