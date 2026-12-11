"""Base entities for the ETA integration."""

from __future__ import annotations

from typing import Any

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import EtaDataUpdateCoordinator
from .variables import EtaKind, EtaVariable, uri_to_id


def entry_key(coordinator: EtaDataUpdateCoordinator) -> str:
    """Return a stable identifier for the config entry."""
    entry = coordinator.config_entry
    return entry.unique_id or entry.entry_id


def main_device_info(coordinator: EtaDataUpdateCoordinator) -> DeviceInfo:
    """Return the device that represents the whole boiler."""
    return DeviceInfo(
        identifiers={(DOMAIN, entry_key(coordinator))},
        manufacturer="ETA Heiztechnik",
        name=coordinator.config_entry.title or "ETA",
    )


class EtaEntity(CoordinatorEntity[EtaDataUpdateCoordinator]):
    """An entity backed by one ETA variable.

    Every ETA module ("Fub", e.g. Kessel, Puffer, Heizkreis, Warmwasser) becomes
    its own device below the main boiler device.
    """

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: EtaDataUpdateCoordinator, variable: EtaVariable, name: str
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self.variable = variable
        key = entry_key(coordinator)
        self._attr_unique_id = f"{key}_{uri_to_id(variable.uri)}"
        self._attr_name = name
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{key}_{uri_to_id(variable.fub_uri)}")},
            manufacturer="ETA Heiztechnik",
            name=variable.fub_name,
            via_device=(DOMAIN, key),
        )
        if variable.kind is EtaKind.TIMESLOT:
            self._attr_entity_registry_enabled_default = False

    @property
    def eta_value(self) -> Any | None:
        """Return the raw EtaValue object of this variable."""
        data = self.coordinator.data
        return data.values.get(self.variable.uri) if data else None

    @property
    def available(self) -> bool:
        """Return True if the value could be read."""
        return super().available and self.eta_value is not None

    @property
    def raw(self) -> Any | None:
        """Return the raw value as delivered by the API."""
        value = self.eta_value
        return getattr(value, "raw", None) if value is not None else None

    @property
    def str_value(self) -> str | None:
        """Return the formatted text value as delivered by the API."""
        value = self.eta_value
        return getattr(value, "str_value", None) if value is not None else None

    def enum_text(self) -> str | None:
        """Return the option text of the current enum value."""
        try:
            code = int(self.raw)
        except (TypeError, ValueError):
            return self.str_value
        return self.variable.options.get(code, self.str_value)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose the ETA uri so it can be used in services."""
        return {
            "uri": f"/{self.variable.uri}",
            "path": " > ".join([self.variable.fub_name, *self.variable.path]),
        }


def entity_names(variables: list[EtaVariable]) -> dict[str, str]:
    """Return a unique, readable name per variable within its module.

    The leaf name is used where it is unique within the module; otherwise the
    parent names are prepended until the names differ.
    """
    names: dict[str, str] = {}
    by_fub: dict[str, list[EtaVariable]] = {}
    for var in variables:
        by_fub.setdefault(var.fub_uri, []).append(var)

    for group in by_fub.values():
        depth = {var.uri: 1 for var in group}
        for _ in range(8):
            current = {var.uri: " ".join(var.path[-depth[var.uri] :]) for var in group}
            counts: dict[str, int] = {}
            for name in current.values():
                counts[name] = counts.get(name, 0) + 1
            clashes = [
                var
                for var in group
                if counts[current[var.uri]] > 1 and depth[var.uri] < len(var.path)
            ]
            if not clashes:
                break
            for var in clashes:
                depth[var.uri] += 1
        final = {
            var.uri: " ".join(var.path[-depth[var.uri] :]) or var.name for var in group
        }
        values = list(final.values())
        for var in group:
            name = final[var.uri]
            if values.count(name) > 1:
                name = f"{name} ({var.uri.rsplit('/', 1)[-1]})"
            names[var.uri] = name
    return names


def platform_for(variable: EtaVariable, allow_write: bool) -> str:
    """Return the platform an ETA variable is exposed on.

    Writable variables become controls (number/select/switch) only if writing
    is allowed in the options; otherwise they are read-only sensors.
    """
    if allow_write and variable.writable:
        if variable.kind is EtaKind.NUMERIC and None not in (
            variable.min_value,
            variable.max_value,
        ):
            return "number"
        if variable.kind is EtaKind.ENUM:
            return "switch" if variable.is_binary else "select"
    if variable.is_binary:
        return "binary_sensor"
    return "sensor"


def variables_for(
    coordinator: EtaDataUpdateCoordinator, platform: str
) -> list[tuple[EtaVariable, str]]:
    """Return (variable, entity name) for all variables of one platform."""
    names = entity_names(list(coordinator.variables.values()))
    allow_write = coordinator.allow_write
    return [
        (var, names[var.uri])
        for var in coordinator.variables.values()
        if platform_for(var, allow_write) == platform
    ]
