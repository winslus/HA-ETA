"""Tests für den ETA-API-Client."""

from __future__ import annotations

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.eta_heiztechnik.api import (
    EtaApiClient,
    EtaApiError,
    EtaConnectionError,
    EtaInvalidResponseError,
    EtaWriteNotAllowedError,
    normalize_uri,
    to_raw,
)

from .conftest import BASE, HOST, PORT, assert_read_only, fixture


def _client(hass: HomeAssistant, allow_write: bool = False) -> EtaApiClient:
    return EtaApiClient(async_get_clientsession(hass), HOST, PORT, allow_write)


async def test_get_menu(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.get(f"{BASE}/user/menu", text=fixture("menu.xml"))
    menu = await _client(hass).async_get_menu()

    assert [fub.name for fub in menu] == ["Kessel", "HK1"]
    kessel = menu[0]
    assert kessel.uri == "/112/10021"
    assert [c.name for c in kessel.children] == ["Ein/Aus Taste", "Kessel"]
    nested = kessel.children[1].children[0]
    assert nested.uri == "/112/10021/0/11109/0"

    paths = {node.uri: path for node, path in kessel.walk()}
    assert paths["/112/10021/0/11109/0"] == ("Kessel", "Kessel", "Kesseltemperatur")
    assert_read_only(aioclient_mock)


async def test_get_var_numeric(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.get(
        f"{BASE}/user/var/112/10021/0/11109/0", text=fixture("var_temp.xml")
    )
    value = await _client(hass).async_get_var("/112/10021/0/11109/0")
    assert value.uri == "/112/10021/0/11109/0"
    assert value.raw == 653
    assert value.scaled_value == 65.3
    assert value.unit == "°C"
    assert value.str_value == "65,3"


async def test_get_var_text(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.get(
        f"{BASE}/user/var/112/10021/0/0/12080", text=fixture("var_text.xml")
    )
    value = await _client(hass).async_get_var("/user/var/112/10021/0/0/12080")
    assert value.raw == 1803
    assert value.str_value == "Ein"
    assert value.adv_text_offset == 1802


async def test_get_var_info_text(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.get(
        f"{BASE}/user/varinfo/112/10021/0/0/12080", text=fixture("varinfo_text.xml")
    )
    info = await _client(hass).async_get_var_info("/112/10021/0/0/12080")
    assert info.name == "Ein/Aus Taste"
    assert info.full_name == "Kessel > Ein/Aus Taste"
    assert info.is_writable
    assert info.is_text
    assert info.valid_values == {1802: "Aus", 1803: "Ein"}


async def test_get_var_info_number(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.get(
        f"{BASE}/user/varinfo/112/10101/0/0/12111",
        text=fixture("varinfo_number.xml"),
    )
    info = await _client(hass).async_get_var_info("/112/10101/0/0/12111")
    assert not info.is_text
    assert (info.min, info.max, info.default) == (20, 350, 120)
    assert info.scale_factor == 100


async def test_get_errors(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.get(f"{BASE}/user/errors", text=fixture("errors.xml"))
    errors = await _client(hass).async_get_errors()
    assert len(errors) == 1
    err = errors[0]
    assert err.fub_name == "Kessel"
    assert err.msg == "Abgasfühler unterbrochen"
    assert err.priority == "Error"
    assert err.text == "Fühler prüfen"


async def test_api_version(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.get(f"{BASE}/user/api", text=fixture("api.xml"))
    assert await _client(hass).async_get_api_version() == "1.2"


async def test_api_version_old_firmware(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.get(f"{BASE}/user/api", status=404, text="Not found")
    assert await _client(hass).async_get_api_version() is None


async def test_error_element_raises(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.get(f"{BASE}/user/var/1/2/3", status=400, text=fixture("error.xml"))
    with pytest.raises(EtaApiError, match="Invalid URI"):
        await _client(hass).async_get_var("/1/2/3")


async def test_invalid_xml(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.get(f"{BASE}/user/menu", text="<html>kein ETA</html")
    with pytest.raises(EtaInvalidResponseError):
        await _client(hass).async_get_menu()


async def test_connection_error(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.get(f"{BASE}/user/menu", exc=TimeoutError)
    with pytest.raises(EtaConnectionError):
        await _client(hass).async_get_menu()


async def test_write_blocked_by_default(hass: HomeAssistant, aioclient_mock) -> None:
    client = _client(hass)
    with pytest.raises(EtaWriteNotAllowedError):
        await client.async_set_var("/112/10021/0/0/12080", 1802)
    assert aioclient_mock.call_count == 0


async def test_write_allowed(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.post(
        f"{BASE}/user/var/112/10021/0/0/12080", text=fixture("success.xml")
    )
    await _client(hass, allow_write=True).async_set_var("/112/10021/0/0/12080", 1802)
    method, _url, data, _ = aioclient_mock.mock_calls[0]
    assert method == "POST"
    assert data == {"value": "1802"}


async def test_write_timeslot(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.post(f"{BASE}/user/var/1/2/3", text=fixture("success.xml"))
    client = _client(hass, allow_write=True)
    await client.async_set_var("/1/2/3", 600, begin=24, end=88)
    assert aioclient_mock.mock_calls[0][2] == {
        "value": "600",
        "begin": "24",
        "end": "88",
    }
    with pytest.raises(ValueError):
        await client.async_set_var("/1/2/3", 600, begin=24, end=97)
    with pytest.raises(ValueError):
        await client.async_set_var("/1/2/3", 600, begin=24)


async def test_write_error_response(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.post(f"{BASE}/user/var/1/2/3", text=fixture("error.xml"))
    with pytest.raises(EtaApiError):
        await _client(hass, allow_write=True).async_set_var("/1/2/3", 1)


def test_normalize_uri() -> None:
    assert normalize_uri("112/10021/0/0/12080") == "/112/10021/0/0/12080"
    assert normalize_uri("/user/var/112/1") == "/112/1"
    assert normalize_uri("/user/varinfo/112/1/") == "/112/1"
    for bad in ("", "/../menu", "/112/abc", "/112?x=1"):
        with pytest.raises(ValueError):
            normalize_uri(bad)


def test_to_raw() -> None:
    assert to_raw(65.3, 10) == 653
    assert to_raw(1.2, 100) == 120
    assert to_raw(5, 0) == 5
