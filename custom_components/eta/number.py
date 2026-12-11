"""Number entities for writable ETA values (only with "allow writing")."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import EtaConfigEntry
from .coordinator import EtaDataUpdateCoordinator
from .entity import EtaEntity, variables_for
from .variables import EtaVariable

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EtaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up ETA number entities."""
    coordinator = entry.runtime_data.coordinator
    if not coordinator.allow_write:
        return
    async_add_entities(
        EtaNumber(coordinator, var, name)
        for var, name in variables_for(coordinator, "number")
    )


class EtaNumber(EtaEntity, NumberEntity):
    """A writable numeric ETA value, e.g. a target temperature."""

    _attr_mode = NumberMode.BOX
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self, coordinator: EtaDataUpdateCoordinator, variable: EtaVariable, name: str
    ) -> None:
        """Initialize the number."""
        super().__init__(coordinator, variable, name)
        unit, device_class, _ = variable.ha_unit()
        self._attr_native_unit_of_measurement = unit
        # Only device classes that NumberDeviceClass also knows.
        self._attr_device_class = (
            device_class
            if device_class
            in {
                "temperature",
                "power",
                "energy",
                "pressure",
                "duration",
                "weight",
                "voltage",
                "current",
                "volume_flow_rate",
            }
            else None
        )
        self._attr_native_min_value = variable.min_value
        self._attr_native_max_value = variable.max_value
        self._attr_native_step = 10 ** -max(variable.dec_places, 0)

    @property
    def native_value(self) -> float | None:
        """Return the current value."""
        return self.variable.scale(self.raw)

    async def async_set_native_value(self, value: float) -> None:
        """Write a new value to the boiler."""
        await self.coordinator.async_write(
            self.variable.uri, self.variable.unscale(value)
        )
