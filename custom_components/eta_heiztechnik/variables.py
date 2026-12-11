"""Classification of ETA variables into Home Assistant entity types.

The ETA REST API (``/user/menu``, ``/user/varinfo``, ``/user/var``) describes
every variable generically. This module turns that description into what Home
Assistant needs: which platform an entity belongs to, its unit, device class,
options and how to convert between raw API values and displayed values.

The logic only relies on what every ETAtouch controller reports, so it works
for all ETA boilers (PU, PE, SH, ePE, HACK, TWIN, ...) without per-model
tables.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
from homeassistant.const import (
    PERCENTAGE,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfMass,
    UnitOfPower,
    UnitOfPressure,
    UnitOfTemperature,
    UnitOfTime,
    UnitOfVolumeFlowRate,
)


class EtaKind(StrEnum):
    """What kind of value an ETA variable holds."""

    NUMERIC = "numeric"
    ENUM = "enum"
    TEXT = "text"
    TIMESLOT = "timeslot"


ON_TEXTS = {"ein", "an", "on", "ja", "yes", "true", "aktiv", "active", "offen", "open"}
OFF_TEXTS = {
    "aus",
    "off",
    "nein",
    "no",
    "false",
    "inaktiv",
    "inactive",
    "geschlossen",
    "closed",
}

# ETA unit string -> (HA unit, device class, state class)
_UNIT_MAP: dict[str, tuple[str | None, Any, Any]] = {
    "°C": (
        UnitOfTemperature.CELSIUS,
        SensorDeviceClass.TEMPERATURE,
        SensorStateClass.MEASUREMENT,
    ),
    "K": (UnitOfTemperature.KELVIN, None, SensorStateClass.MEASUREMENT),
    "%": (PERCENTAGE, None, SensorStateClass.MEASUREMENT),
    "W": (UnitOfPower.WATT, SensorDeviceClass.POWER, SensorStateClass.MEASUREMENT),
    "kW": (
        UnitOfPower.KILO_WATT,
        SensorDeviceClass.POWER,
        SensorStateClass.MEASUREMENT,
    ),
    "kWh": (
        UnitOfEnergy.KILO_WATT_HOUR,
        SensorDeviceClass.ENERGY,
        SensorStateClass.TOTAL_INCREASING,
    ),
    "MWh": (
        UnitOfEnergy.MEGA_WATT_HOUR,
        SensorDeviceClass.ENERGY,
        SensorStateClass.TOTAL_INCREASING,
    ),
    "kg": (
        UnitOfMass.KILOGRAMS,
        SensorDeviceClass.WEIGHT,
        SensorStateClass.MEASUREMENT,
    ),
    "bar": (
        UnitOfPressure.BAR,
        SensorDeviceClass.PRESSURE,
        SensorStateClass.MEASUREMENT,
    ),
    "mbar": (
        UnitOfPressure.MBAR,
        SensorDeviceClass.PRESSURE,
        SensorStateClass.MEASUREMENT,
    ),
    "Pa": (UnitOfPressure.PA, SensorDeviceClass.PRESSURE, SensorStateClass.MEASUREMENT),
    "s": (UnitOfTime.SECONDS, SensorDeviceClass.DURATION, SensorStateClass.MEASUREMENT),
    "min": (
        UnitOfTime.MINUTES,
        SensorDeviceClass.DURATION,
        SensorStateClass.MEASUREMENT,
    ),
    "h": (UnitOfTime.HOURS, SensorDeviceClass.DURATION, SensorStateClass.MEASUREMENT),
    "d": (UnitOfTime.DAYS, SensorDeviceClass.DURATION, SensorStateClass.MEASUREMENT),
    "V": (
        UnitOfElectricPotential.VOLT,
        SensorDeviceClass.VOLTAGE,
        SensorStateClass.MEASUREMENT,
    ),
    "A": (
        UnitOfElectricCurrent.AMPERE,
        SensorDeviceClass.CURRENT,
        SensorStateClass.MEASUREMENT,
    ),
    "m³/h": (
        UnitOfVolumeFlowRate.CUBIC_METERS_PER_HOUR,
        SensorDeviceClass.VOLUME_FLOW_RATE,
        SensorStateClass.MEASUREMENT,
    ),
    "l/min": (
        UnitOfVolumeFlowRate.LITERS_PER_MINUTE,
        SensorDeviceClass.VOLUME_FLOW_RATE,
        SensorStateClass.MEASUREMENT,
    ),
}


@dataclass(slots=True)
class EtaVariable:
    """One discovered ETA variable and everything HA needs to show it."""

    uri: str
    name: str
    path: list[str]
    fub_uri: str
    fub_name: str
    kind: EtaKind
    writable: bool
    unit: str | None
    dec_places: int
    scale_factor: float
    min_value: float | None = None
    max_value: float | None = None
    options: dict[int, str] = field(default_factory=dict)

    @property
    def is_binary(self) -> bool:
        """Return True if this enum has exactly one on- and one off-value."""
        return self.kind is EtaKind.ENUM and binary_codes(self.options) is not None

    def ha_unit(self) -> tuple[str | None, Any, Any]:
        """Return (unit, device class, state class) for Home Assistant."""
        if self.unit in _UNIT_MAP:
            return _UNIT_MAP[self.unit]
        return (self.unit or None, None, SensorStateClass.MEASUREMENT)

    def scale(self, raw: Any) -> float | None:
        """Convert a raw API value into the displayed number."""
        try:
            value = float(raw) / (self.scale_factor or 1)
        except (TypeError, ValueError):
            return None
        # Keep the full resolution; dec_places is used as display precision.
        return round(value, 6)

    def unscale(self, value: float) -> int:
        """Convert a displayed number into the raw integer the API expects."""
        return int(round(float(value) * (self.scale_factor or 1)))

    def option_code(self, text: str) -> int | None:
        """Return the raw code of an enum option text."""
        for code, option in self.options.items():
            if option == text:
                return code
        return None


def binary_codes(options: dict[int, str]) -> tuple[int, int] | None:
    """Return (on_code, off_code) if the options look like on/off."""
    if len(options) != 2:
        return None
    on = [c for c, t in options.items() if t.strip().lower() in ON_TEXTS]
    off = [c for c, t in options.items() if t.strip().lower() in OFF_TEXTS]
    if len(on) == 1 and len(off) == 1:
        return on[0], off[0]
    return None


def _as_float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def classify(info: Any) -> EtaKind:
    """Decide the kind of a variable from its varinfo."""
    var_type = str(getattr(info, "type", "") or "").upper()
    if var_type.startswith("TIMESLOT"):
        return EtaKind.TIMESLOT
    if getattr(info, "valid_values", None):
        return EtaKind.ENUM
    if var_type == "TEXT":
        return EtaKind.TEXT
    return EtaKind.NUMERIC


def build_variable(
    info: Any, path: list[str], fub_uri: str, fub_name: str
) -> EtaVariable:
    """Create an EtaVariable from a varinfo object and its menu position."""
    kind = classify(info)
    scale_factor = _as_float(getattr(info, "scale_factor", 1)) or 1.0
    dec_places = int(_as_float(getattr(info, "dec_places", 0)) or 0)
    var = EtaVariable(
        uri=info.uri,
        name=path[-1] if path else (getattr(info, "name", None) or info.uri),
        path=path,
        fub_uri=fub_uri,
        fub_name=fub_name,
        kind=kind,
        writable=bool(getattr(info, "is_writable", False)),
        unit=(getattr(info, "unit", None) or None),
        dec_places=dec_places,
        scale_factor=scale_factor,
        options=dict(getattr(info, "valid_values", None) or {}),
    )
    raw_min = _as_float(getattr(info, "min", None))
    raw_max = _as_float(getattr(info, "max", None))
    if raw_min is not None:
        var.min_value = var.scale(raw_min)
    if raw_max is not None:
        var.max_value = var.scale(raw_max)
    return var


def normalize_uri(uri: str) -> str:
    """Return the variable uri without ``/user/var`` prefix and leading slash."""
    uri = uri.strip()
    for prefix in ("/user/varinfo", "/user/var"):
        if uri.startswith(prefix):
            uri = uri[len(prefix) :]
    return uri.strip("/")


def uri_to_id(uri: str) -> str:
    """Return a uri as a unique id fragment, e.g. 112_10021_0_0_12000."""
    return normalize_uri(uri).replace("/", "_")
