"""Select entities for writable ETA choice values (only with "allow writing")."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import EtaConfigEntry
from .const import DOMAIN
from .coordinator import EtaDataUpdateCoordinator
from .entity import EtaEntity, variables_for
from .variables import EtaVariable

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EtaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up ETA select entities."""
    coordinator = entry.runtime_data.coordinator
    if not coordinator.allow_write:
        return
    async_add_entities(
        EtaSelect(coordinator, var, name)
        for var, name in variables_for(coordinator, "select")
    )


class EtaSelect(EtaEntity, SelectEntity):
    """A writable ETA value with a fixed list of options, e.g. an operating mode."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self, coordinator: EtaDataUpdateCoordinator, variable: EtaVariable, name: str
    ) -> None:
        """Initialize the select."""
        super().__init__(coordinator, variable, name)
        self._attr_options = list(dict.fromkeys(variable.options.values()))

    @property
    def current_option(self) -> str | None:
        """Return the selected option."""
        text = self.enum_text()
        return text if text in self._attr_options else None

    async def async_select_option(self, option: str) -> None:
        """Write the selected option to the boiler."""
        code = self.variable.option_code(option)
        if code is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_option",
                translation_placeholders={"option": option},
            )
        await self.coordinator.async_write(self.variable.uri, code)
