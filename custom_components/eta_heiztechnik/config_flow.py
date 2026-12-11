"""Config Flow für die ETA-Heizung-Integration."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_HOST, CONF_PORT, CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import (
    EtaApiClient,
    EtaApiError,
    EtaConnectionError,
    EtaInvalidResponseError,
)
from .const import (
    CONF_ALLOW_WRITE,
    DEFAULT_ALLOW_WRITE,
    DEFAULT_PORT,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)

PORT_VALIDATOR = vol.All(vol.Coerce(int), vol.Range(min=1, max=65535))

STEP_USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST): str,
        vol.Required(CONF_PORT, default=DEFAULT_PORT): PORT_VALIDATOR,
    }
)


async def validate_connection(hass: HomeAssistant, host: str, port: int) -> str:
    """Prüft die Verbindung nur lesend (GET /user/api und /user/menu).

    Gibt einen Fehlerschlüssel zurück oder einen leeren String bei Erfolg.
    """
    client = EtaApiClient(async_get_clientsession(hass), host, port)
    try:
        await client.async_get_api_version()
        menu = await client.async_get_menu()
    except EtaConnectionError:
        return "cannot_connect"
    except EtaInvalidResponseError:
        return "invalid_response"
    except EtaApiError:
        return "cannot_connect"
    except Exception:
        _LOGGER.exception("Unerwarteter Fehler beim Verbindungstest")
        return "unknown"
    if not menu:
        return "empty_menu"
    return ""


class EtaConfigFlow(ConfigFlow, domain=DOMAIN):
    """Einrichtungsdialog für eine ETA-Heizung."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Erster Schritt: Host und Port abfragen und Verbindung testen."""
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            port = user_input[CONF_PORT]
            await self.async_set_unique_id(f"{host}:{port}")
            self._abort_if_unique_id_configured()

            if error := await validate_connection(self.hass, host, port):
                errors["base"] = error
            else:
                return self.async_create_entry(
                    title=f"ETA ({host})",
                    data={CONF_HOST: host, CONF_PORT: port},
                    options={
                        CONF_ALLOW_WRITE: DEFAULT_ALLOW_WRITE,
                        CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL,
                    },
                )

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                STEP_USER_SCHEMA, user_input
            ),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Host oder Port einer bestehenden Einrichtung ändern."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            port = user_input[CONF_PORT]
            await self.async_set_unique_id(f"{host}:{port}")
            if self.unique_id != entry.unique_id:
                self._abort_if_unique_id_configured()

            if error := await validate_connection(self.hass, host, port):
                errors["base"] = error
            else:
                return self.async_update_reload_and_abort(
                    entry,
                    unique_id=f"{host}:{port}",
                    title=f"ETA ({host})",
                    data_updates={CONF_HOST: host, CONF_PORT: port},
                )

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                STEP_USER_SCHEMA, user_input or dict(entry.data)
            ),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Optionsdialog bereitstellen."""
        return EtaOptionsFlow()


class EtaOptionsFlow(OptionsFlow):
    """Optionen: Schreibzugriff (Standard aus) und Abfrageintervall."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Optionen anzeigen und speichern."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)

        options = self.config_entry.options
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_ALLOW_WRITE,
                    default=options.get(CONF_ALLOW_WRITE, DEFAULT_ALLOW_WRITE),
                ): bool,
                vol.Required(
                    CONF_SCAN_INTERVAL,
                    default=options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
                ): vol.All(
                    vol.Coerce(int),
                    vol.Range(min=MIN_SCAN_INTERVAL, max=MAX_SCAN_INTERVAL),
                ),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
