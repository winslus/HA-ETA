"""Sensors for all readable ETA values."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import EtaConfigEntry
from .coordinator import EtaDataUpdateCoordinator
from .entity import EtaEntity, entry_key, main_device_info, variables_for
from .variables import EtaKind, EtaVariable

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EtaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up ETA sensors."""
    coordinator = entry.runtime_data.coordinator
    entities: list[SensorEntity] = [
        EtaSensor(coordinator, var, name)
        for var, name in variables_for(coordinator, "sensor")
    ]
    if coordinator.data is not None and coordinator.data.errors is not None:
        entities.append(EtaErrorCountSensor(coordinator))
    async_add_entities(entities)


class EtaSensor(EtaEntity, SensorEntity):
    """A read-only ETA value."""

    def __init__(
        self, coordinator: EtaDataUpdateCoordinator, variable: EtaVariable, name: str
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, variable, name)
        if variable.kind is EtaKind.NUMERIC:
            unit, device_class, state_class = variable.ha_unit()
            self._attr_native_unit_of_measurement = unit
            self._attr_device_class = device_class
            self._attr_state_class = state_class
            self._attr_suggested_display_precision = max(variable.dec_places, 0)
        elif variable.kind is EtaKind.ENUM:
            self._attr_device_class = SensorDeviceClass.ENUM
            self._attr_options = list(dict.fromkeys(variable.options.values()))
        if variable.writable:
            # Settings that may only be changed with "allow writing" enabled.
            self._attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def native_value(self) -> Any:
        """Return the current value."""
        kind = self.variable.kind
        if kind is EtaKind.NUMERIC:
            value = self.variable.scale(self.raw)
            return value if value is not None else self.str_value
        if kind is EtaKind.ENUM:
            text = self.enum_text()
            return text if text in (self._attr_options or []) else None
        return self.str_value


class EtaErrorCountSensor(CoordinatorEntity[EtaDataUpdateCoordinator], SensorEntity):
    """Number of currently active errors/messages on the boiler."""

    _attr_has_entity_name = True
    _attr_translation_key = "active_errors"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: EtaDataUpdateCoordinator) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry_key(coordinator)}_active_errors"
        self._attr_device_info = main_device_info(coordinator)

    @property
    def native_value(self) -> int | None:
        """Return the number of active errors."""
        errors = self.coordinator.data.errors if self.coordinator.data else None
        return None if errors is None else len(errors)
