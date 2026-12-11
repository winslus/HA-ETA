"""Tests for coordinator, read-only platforms, write platforms and services."""

from __future__ import annotations

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er

from custom_components.eta_heiztechnik.const import DOMAIN
from custom_components.eta_heiztechnik.entity import entity_names
from custom_components.eta_heiztechnik.variables import EtaKind, EtaVariable, binary_codes

from .fake_eta import make_entry


async def _setup(hass: HomeAssistant, allow_write: bool):
    entry = make_entry(allow_write)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _platform_ids(hass: HomeAssistant, entry) -> dict[str, str]:
    """Map unique id suffix (uri) -> entity_id."""
    reg = er.async_get(hass)
    return {
        e.unique_id.removeprefix("eta-test_"): e.entity_id
        for e in er.async_entries_for_config_entry(reg, entry.entry_id)
    }


async def test_read_only_entities(hass: HomeAssistant, fake_client) -> None:
    entry = await _setup(hass, allow_write=False)
    ids = _platform_ids(hass, entry)

    # Nothing writable is created without "allow writing".
    assert not [
        e for e in ids.values() if e.split(".")[0] in ("number", "select", "switch")
    ]
    assert not hass.services.has_service(DOMAIN, "set_value")

    temp = hass.states.get(ids["112_10021_0_0_12161"])
    assert temp.state == "71.2"
    assert temp.attributes["unit_of_measurement"] == "°C"
    assert temp.attributes["device_class"] == "temperature"
    assert temp.attributes["uri"] == "/112/10021/0/0/12161"

    # Writable setpoint is shown as a sensor in read-only mode.
    assert ids["112_10021_0_0_12001"].startswith("sensor.")
    assert hass.states.get(ids["112_10021_0_0_12001"]).state == "70.0"

    # On/off values become binary sensors.
    assert hass.states.get(ids["112_10021_0_0_12080"]).state == "on"
    assert hass.states.get(ids["120_10101_0_11125_2001"]).state == "off"

    state = hass.states.get(ids["112_10021_0_0_19400"])
    assert state.state == "Heizen"
    assert state.attributes["options"] == ["Aus", "Heizen", "Bereit"]

    weight = hass.states.get(ids["112_10021_0_0_12016"])
    assert weight.state == "4711.0"
    assert weight.attributes["device_class"] == "weight"

    # Time slots are disabled by default.
    reg = er.async_get(hass)
    assert reg.async_get(ids["120_10101_12113_0_1082"]).disabled_by is not None

    # Error state.
    assert hass.states.get(ids["problem"]).state == "on"
    assert hass.states.get(ids["active_errors"]).state == "1"
    assert (
        hass.states.get(ids["problem"]).attributes["errors"][0]["text"]
        == "Pelletsbehälter fast leer"
    )

    assert fake_client.writes == []


async def test_devices_per_module(hass: HomeAssistant, fake_client) -> None:
    from homeassistant.helpers import device_registry as dr

    entry = await _setup(hass, allow_write=False)
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert sorted(d.name for d in devices) == ["ETA", "Heizkreis", "Kessel"]


async def test_write_entities(hass: HomeAssistant, fake_client) -> None:
    entry = await _setup(hass, allow_write=True)
    ids = _platform_ids(hass, entry)

    number = ids["112_10021_0_0_12001"]
    assert number.startswith("number.")
    st = hass.states.get(number)
    assert (
        st.state,
        st.attributes["min"],
        st.attributes["max"],
        st.attributes["step"],
    ) == ("70.0", 60.0, 90.0, 1)
    await hass.services.async_call(
        "number", "set_value", {"entity_id": number, "value": 75}, blocking=True
    )
    assert fake_client.writes[-1] == ("/112/10021/0/0/12001", 750, None, None)
    assert hass.states.get(number).state == "75.0"

    switch = ids["112_10021_0_0_12080"]
    assert switch.startswith("switch.")
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": switch}, blocking=True
    )
    assert fake_client.writes[-1][1] == 1802
    assert hass.states.get(switch).state == "off"

    select = ids["120_10101_0_0_12111"]
    assert select.startswith("select.")
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": select, "option": "Nacht"},
        blocking=True,
    )
    assert fake_client.writes[-1][1] == 3
    assert hass.states.get(select).state == "Nacht"

    # Read-only values stay sensors.
    assert ids["112_10021_0_0_12161"].startswith("sensor.")
    assert ids["120_10101_0_11125_2001"].startswith("binary_sensor.")


async def test_service_set_value(hass: HomeAssistant, fake_client) -> None:
    entry = await _setup(hass, allow_write=True)
    ids = _platform_ids(hass, entry)
    assert hass.services.has_service(DOMAIN, "set_value")

    await hass.services.async_call(
        DOMAIN, "set_value", {"uri": "/112/10021/0/0/12001", "value": 80}, blocking=True
    )
    assert fake_client.writes[-1] == ("/112/10021/0/0/12001", 800, None, None)

    await hass.services.async_call(
        DOMAIN,
        "set_value",
        {"entity_id": ids["120_10101_0_0_12111"], "value": "Tag"},
        blocking=True,
    )
    assert fake_client.writes[-1][1] == 2

    await hass.services.async_call(
        DOMAIN,
        "set_value",
        {
            "uri": "/120/10101/12113/0/1082",
            "value": 21,
            "begin": "06:00",
            "end": "22:00",
        },
        blocking=True,
    )
    assert fake_client.writes[-1] == ("/120/10101/12113/0/1082", 210, 24, 88)

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "set_value",
            {"uri": "/112/10021/0/0/12001", "value": 120},
            blocking=True,
        )
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "set_value",
            {"uri": "/112/10021/0/0/12161", "value": 50},
            blocking=True,
        )
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "set_value",
            {"entity_id": ids["120_10101_0_0_12111"], "value": "Urlaub"},
            blocking=True,
        )

    # Services disappear once no entry with writing remains.
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert not hass.services.has_service(DOMAIN, "set_value")


async def test_write_blocked_without_option(hass: HomeAssistant, fake_client) -> None:
    entry = await _setup(hass, allow_write=False)
    with pytest.raises(HomeAssistantError):
        await entry.runtime_data.coordinator.async_write("/112/10021/0/0/12001", 700)
    assert fake_client.writes == []


async def test_offline_setup_retries(hass: HomeAssistant, fake_client) -> None:
    fake_client.offline = True
    entry = make_entry(False)
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY


def test_binary_codes() -> None:
    assert binary_codes({1802: "Aus", 1803: "Ein"}) == (1803, 1802)
    assert binary_codes({0: "Nein", 1: "Ja"}) == (1, 0)
    assert binary_codes({1: "Auto", 2: "Tag"}) is None
    assert binary_codes({1: "Aus", 2: "Ein", 3: "Auto"}) is None


def test_entity_names_disambiguate() -> None:
    def var(uri, path):
        return EtaVariable(
            uri, path[-1], path, "f", "Fub", EtaKind.NUMERIC, False, None, 0, 1
        )

    names = entity_names(
        [
            var("a", ["Puffer oben", "Temperatur"]),
            var("b", ["Puffer unten", "Temperatur"]),
            var("c", ["Außentemperatur"]),
        ]
    )
    assert names == {
        "a": "Puffer oben Temperatur",
        "b": "Puffer unten Temperatur",
        "c": "Außentemperatur",
    }
