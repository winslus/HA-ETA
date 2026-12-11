"""Tests für Config Flow und Options Flow."""

from __future__ import annotations

from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_PORT, CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.eta_heiztechnik.const import CONF_ALLOW_WRITE, DOMAIN

from .conftest import (
    BASE,
    ENTRY_DATA,
    HOST,
    PORT,
    assert_read_only,
    fixture,
    mock_device_values,
)


def _mock_device(aioclient_mock) -> None:
    aioclient_mock.get(f"{BASE}/user/api", text=fixture("api.xml"))
    aioclient_mock.get(f"{BASE}/user/menu", text=fixture("menu.xml"))
    # Für den Coordinator: Variablen-Erkennung und Werte (nur GET).
    mock_device_values(aioclient_mock)


async def test_user_flow_success(hass: HomeAssistant, aioclient_mock) -> None:
    _mock_device(aioclient_mock)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: f" {HOST} ", CONF_PORT: PORT}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == f"ETA ({HOST})"
    assert result["data"] == ENTRY_DATA
    # Schreiben ist nach der Einrichtung standardmäßig aus.
    assert result["options"][CONF_ALLOW_WRITE] is False
    assert_read_only(aioclient_mock)


async def test_user_flow_cannot_connect(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.get(f"{BASE}/user/api", exc=TimeoutError)
    aioclient_mock.get(f"{BASE}/user/menu", exc=TimeoutError)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}, data=ENTRY_DATA
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


async def test_user_flow_not_eta(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.get(f"{BASE}/user/api", status=404, text="nope")
    aioclient_mock.get(f"{BASE}/user/menu", text="<html>Router</html")
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}, data=ENTRY_DATA
    )
    assert result["errors"] == {"base": "invalid_response"}


async def test_user_flow_already_configured(
    hass: HomeAssistant, aioclient_mock
) -> None:
    MockConfigEntry(
        domain=DOMAIN, data=ENTRY_DATA, unique_id=f"{HOST}:{PORT}"
    ).add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}, data=ENTRY_DATA
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert aioclient_mock.call_count == 0


async def test_options_flow_toggle_write(hass: HomeAssistant, aioclient_mock) -> None:
    _mock_device(aioclient_mock)
    entry = MockConfigEntry(
        domain=DOMAIN,
        data=ENTRY_DATA,
        unique_id=f"{HOST}:{PORT}",
        options={CONF_ALLOW_WRITE: False},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.client.allow_write is False

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_ALLOW_WRITE: True, CONF_SCAN_INTERVAL: 30}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    assert entry.options == {CONF_ALLOW_WRITE: True, CONF_SCAN_INTERVAL: 30}
    # Nach dem Neuladen nutzt der Client die neue Option.
    assert entry.runtime_data.client.allow_write is True
    assert_read_only(aioclient_mock)


async def test_reconfigure(hass: HomeAssistant, aioclient_mock) -> None:
    new_host = "192.0.2.20"
    aioclient_mock.get(f"{BASE}/user/menu", text=fixture("menu.xml"))
    aioclient_mock.get(f"http://{new_host}:{PORT}/user/api", text=fixture("api.xml"))
    aioclient_mock.get(f"http://{new_host}:{PORT}/user/menu", text=fixture("menu.xml"))
    entry = MockConfigEntry(domain=DOMAIN, data=ENTRY_DATA, unique_id=f"{HOST}:{PORT}")
    entry.add_to_hass(hass)

    result = await entry.start_reconfigure_flow(hass)
    assert result["step_id"] == "reconfigure"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: new_host, CONF_PORT: PORT}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_HOST] == new_host
    assert entry.unique_id == f"{new_host}:{PORT}"


async def test_setup_not_ready(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.get(f"{BASE}/user/menu", exc=TimeoutError)
    entry = MockConfigEntry(domain=DOMAIN, data=ENTRY_DATA, unique_id=f"{HOST}:{PORT}")
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is config_entries.ConfigEntryState.SETUP_RETRY
