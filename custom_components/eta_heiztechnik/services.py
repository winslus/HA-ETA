"""Services that write to the boiler. Registered only with "allow writing"."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er

from .const import CONF_ALLOW_WRITE, DEFAULT_ALLOW_WRITE, DOMAIN
from .entity import entry_key
from .variables import EtaKind, normalize_uri, uri_to_id

if TYPE_CHECKING:
    from .coordinator import EtaDataUpdateCoordinator

SERVICE_SET_VALUE = "set_value"
ATTR_CONFIG_ENTRY_ID = "config_entry_id"
ATTR_ENTITY_ID = "entity_id"
ATTR_URI = "uri"
ATTR_VALUE = "value"
ATTR_RAW = "raw"
ATTR_BEGIN = "begin"
ATTR_END = "end"

SET_VALUE_SCHEMA = vol.All(
    vol.Schema(
        {
            vol.Exclusive(ATTR_ENTITY_ID, "target"): cv.entity_id,
            vol.Exclusive(ATTR_URI, "target"): cv.string,
            vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
            vol.Required(ATTR_VALUE): vol.Any(vol.Coerce(float), cv.string),
            vol.Optional(ATTR_RAW, default=False): cv.boolean,
            vol.Optional(ATTR_BEGIN): cv.string,
            vol.Optional(ATTR_END): cv.string,
        }
    ),
    cv.has_at_least_one_key(ATTR_ENTITY_ID, ATTR_URI),
)


def _quarter_hours(value: str) -> int:
    """Accept 'HH:MM' or a number of quarter hours since midnight (0..96)."""
    try:
        if ":" in value:
            hours, minutes = value.split(":", 1)
            return int(hours) * 4 + int(minutes) // 15
        return int(value)
    except ValueError as err:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="invalid_time",
            translation_placeholders={"value": value},
        ) from err


def _writable_coordinators(hass: HomeAssistant) -> dict[str, EtaDataUpdateCoordinator]:
    return {
        entry.entry_id: entry.runtime_data.coordinator
        for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.state is ConfigEntryState.LOADED
        and entry.options.get(CONF_ALLOW_WRITE, DEFAULT_ALLOW_WRITE)
    }


def _resolve(
    hass: HomeAssistant, call: ServiceCall
) -> tuple[EtaDataUpdateCoordinator, str]:
    """Return the coordinator and variable uri a service call targets."""
    coordinators = _writable_coordinators(hass)
    if ATTR_ENTITY_ID in call.data:
        reg_entry = er.async_get(hass).async_get(call.data[ATTR_ENTITY_ID])
        if reg_entry is None or reg_entry.config_entry_id not in coordinators:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="entity_not_writable"
            )
        coordinator = coordinators[reg_entry.config_entry_id]
        prefix = f"{entry_key(coordinator)}_"
        for uri in coordinator.variables:
            if reg_entry.unique_id == prefix + uri_to_id(uri):
                return coordinator, uri
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="entity_not_writable"
        )

    entry_id = call.data.get(ATTR_CONFIG_ENTRY_ID)
    if entry_id is None and len(coordinators) == 1:
        entry_id = next(iter(coordinators))
    if entry_id not in coordinators:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="entry_not_writable"
        )
    return coordinators[entry_id], normalize_uri(call.data[ATTR_URI])


async def _async_set_value(call: ServiceCall) -> None:
    """Write a value to an ETA variable."""
    hass = call.hass
    coordinator, uri = _resolve(hass, call)
    value: Any = call.data[ATTR_VALUE]
    variable = coordinator.variables.get(uri)

    if variable is not None and not variable.writable:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="variable_read_only",
            translation_placeholders={"uri": uri},
        )

    if call.data[ATTR_RAW] or variable is None:
        raw: int | str = int(value) if isinstance(value, float) else value
    elif variable.kind is EtaKind.ENUM:
        code = variable.option_code(str(value))
        if code is None and isinstance(value, float) and int(value) in variable.options:
            code = int(value)
        if code is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_option",
                translation_placeholders={"option": str(value)},
            )
        raw = code
    else:
        try:
            number = float(value)
        except ValueError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_number",
                translation_placeholders={"value": str(value)},
            ) from err
        if (variable.min_value is not None and number < variable.min_value) or (
            variable.max_value is not None and number > variable.max_value
        ):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="out_of_range",
                translation_placeholders={
                    "value": str(number),
                    "min": str(variable.min_value),
                    "max": str(variable.max_value),
                },
            )
        raw = variable.unscale(number)

    begin = call.data.get(ATTR_BEGIN)
    end = call.data.get(ATTR_END)
    await coordinator.async_write(
        uri,
        raw,
        begin=_quarter_hours(begin) if begin is not None else None,
        end=_quarter_hours(end) if end is not None else None,
    )


@callback
def async_register_services(hass: HomeAssistant) -> None:
    """Register the write services (idempotent)."""
    if not hass.services.has_service(DOMAIN, SERVICE_SET_VALUE):
        hass.services.async_register(
            DOMAIN, SERVICE_SET_VALUE, _async_set_value, schema=SET_VALUE_SCHEMA
        )


@callback
def async_remove_services(hass: HomeAssistant) -> None:
    """Remove the write services."""
    if hass.services.has_service(DOMAIN, SERVICE_SET_VALUE):
        hass.services.async_remove(DOMAIN, SERVICE_SET_VALUE)
