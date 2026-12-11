"""Binary sensors for ETA on/off values and the boiler's error state."""

from __future__ import annotations

import dataclasses
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import EtaConfigEntry
from .coordinator import EtaDataUpdateCoordinator
from .entity import EtaEntity, entry_key, main_device_info, variables_for
from .variables import binary_codes

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EtaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up ETA binary sensors."""
    coordinator = entry.runtime_data.coordinator
    entities: list[BinarySensorEntity] = [
        EtaBinarySensor(coordinator, var, name)
        for var, name in variables_for(coordinator, "binary_sensor")
    ]
    if coordinator.data is not None and coordinator.data.errors is not None:
        entities.append(EtaProblemBinarySensor(coordinator))
    async_add_entities(entities)


class EtaBinarySensor(EtaEntity, BinarySensorEntity):
    """An ETA value with exactly two states such as Ein/Aus."""

    @property
    def is_on(self) -> bool | None:
        """Return True if the value is the 'on' option."""
        codes = binary_codes(self.variable.options)
        try:
            raw = int(self.raw)
        except (TypeError, ValueError):
            return None
        if codes is None or raw not in codes:
            return None
        return raw == codes[0]


def _error_as_dict(error: Any) -> dict[str, Any]:
    if dataclasses.is_dataclass(error) and not isinstance(error, type):
        return dataclasses.asdict(error)
    if isinstance(error, dict):
        return dict(error)
    return {"text": str(error)}


class EtaProblemBinarySensor(
    CoordinatorEntity[EtaDataUpdateCoordinator], BinarySensorEntity
):
    """On while the boiler reports at least one error or warning."""

    _attr_has_entity_name = True
    _attr_translation_key = "problem"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, coordinator: EtaDataUpdateCoordinator) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry_key(coordinator)}_problem"
        self._attr_device_info = main_device_info(coordinator)

    @property
    def _errors(self) -> list[Any] | None:
        return self.coordinator.data.errors if self.coordinator.data else None

    @property
    def available(self) -> bool:
        """Return True if the error list could be read."""
        return super().available and self._errors is not None

    @property
    def is_on(self) -> bool | None:
        """Return True if errors are active."""
        errors = self._errors
        return None if errors is None else bool(errors)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the active errors."""
        return {"errors": [_error_as_dict(e) for e in self._errors or []]}
