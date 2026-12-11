"""End-to-end: real XML responses through the real API client into entities."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.eta_heiztechnik.const import CONF_ALLOW_WRITE, DOMAIN

from .conftest import BASE, ENTRY_DATA, assert_read_only, fixture, mock_device_values


async def _setup(hass: HomeAssistant, aioclient_mock, allow_write: bool):
    aioclient_mock.get(f"{BASE}/user/menu", text=fixture("menu.xml"))
    mock_device_values(aioclient_mock)
    entry = MockConfigEntry(
        domain=DOMAIN,
        data=ENTRY_DATA,
        unique_id="e2e",
        options={CONF_ALLOW_WRITE: allow_write},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    reg = er.async_get(hass)
    return {
        e.unique_id.removeprefix("e2e_"): e.entity_id
        for e in er.async_entries_for_config_entry(reg, entry.entry_id)
    }


async def test_read_only_from_xml(hass: HomeAssistant, aioclient_mock) -> None:
    ids = await _setup(hass, aioclient_mock, allow_write=False)

    temp = hass.states.get(ids["112_10021_0_11109_0"])
    assert temp.state == "65.3"
    assert temp.attributes["unit_of_measurement"] == "°C"

    assert hass.states.get(ids["112_10021_0_0_12080"]).state == "on"
    assert hass.states.get(ids["112_10101_0_0_12111"]).state == "1.2"
    # The pure menu node "Kessel" has no variable and no entity.
    assert "112_10021_0_0_12000" not in ids

    problem = hass.states.get(ids["problem"])
    assert problem.state == "on"
    assert problem.attributes["errors"][0]["msg"] == "Abgasfühler unterbrochen"
    assert_read_only(aioclient_mock)


async def test_writable_from_xml(hass: HomeAssistant, aioclient_mock) -> None:
    ids = await _setup(hass, aioclient_mock, allow_write=True)
    assert ids["112_10021_0_0_12080"].startswith("switch.")
    number = hass.states.get(ids["112_10101_0_0_12111"])
    assert number.entity_id.startswith("number.")
    assert (
        number.attributes["min"],
        number.attributes["max"],
        number.attributes["step"],
    ) == (0.2, 3.5, 0.01)
    # Setting up with writing allowed still sends no write request.
    assert_read_only(aioclient_mock)
