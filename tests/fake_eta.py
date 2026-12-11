"""A fake ETA boiler for entity tests. It is never contacted over the network."""

from __future__ import annotations

import dataclasses
from typing import Any
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.eta_heiztechnik.api import (
    EtaApiError,
    EtaConnectionError,
    EtaErrorEntry,
    EtaValue,
    EtaVarInfo,
)
from custom_components.eta_heiztechnik.api import EtaMenuNode as Node
from custom_components.eta_heiztechnik.const import CONF_ALLOW_WRITE, DOMAIN


def VarInfo(
    uri,
    name,
    unit="",
    dec_places=0,
    scale_factor=1,
    *,
    is_writable=False,
    type="DEFAULT",
    min=None,
    max=None,
    valid_values=None,
):
    return EtaVarInfo(
        uri=uri,
        name=name,
        full_name=name,
        unit=unit,
        dec_places=dec_places,
        scale_factor=scale_factor,
        adv_text_offset=0,
        is_writable=is_writable,
        type=type,
        min=min,
        max=max,
        valid_values=valid_values or {},
    )


def Value(uri, raw, str_value, unit="", dec_places=0, scale_factor=1):
    return EtaValue(
        uri=uri,
        raw=raw,
        str_value=str_value,
        unit=unit,
        dec_places=dec_places,
        scale_factor=scale_factor,
        adv_text_offset=0,
    )


# A small but representative ETA menu (Kessel, Puffer, Heizkreis).
MENU = [
    Node(
        "Kessel",
        "/112/10021",
        [
            Node(
                "Kessel",
                "/112/10021/0/0/12000",
                [
                    Node("Kesseltemperatur", "/112/10021/0/0/12161"),
                    Node("Kesselsoll", "/112/10021/0/0/12001"),
                ],
            ),
            Node("Ein/Aus", "/112/10021/0/0/12080"),
            Node("Zustand", "/112/10021/0/0/19400"),
            Node("Pelletsverbrauch", "/112/10021/0/0/12016"),
        ],
    ),
    Node(
        "Heizkreis",
        "/120/10101",
        [
            Node("Betriebsart", "/120/10101/0/0/12111"),
            Node("Heizzeiten", "/120/10101/12113/0/1082"),
            Node("Pumpe", "/120/10101/0/11125/2001"),
        ],
    ),
]

ONOFF = {1802: "Aus", 1803: "Ein"}
INFOS = {
    "112/10021/0/0/12161": VarInfo(
        "112/10021/0/0/12161", "Kesseltemperatur", "°C", 0, 10
    ),
    "112/10021/0/0/12001": VarInfo(
        "112/10021/0/0/12001",
        "Kesselsoll",
        "°C",
        0,
        10,
        is_writable=True,
        min=600,
        max=900,
    ),
    "112/10021/0/0/12080": VarInfo(
        "112/10021/0/0/12080", "Ein/Aus", is_writable=True, valid_values=ONOFF
    ),
    "112/10021/0/0/19400": VarInfo(
        "112/10021/0/0/19400",
        "Zustand",
        valid_values={2000: "Aus", 2001: "Heizen", 2002: "Bereit"},
    ),
    "112/10021/0/0/12016": VarInfo(
        "112/10021/0/0/12016", "Pelletsverbrauch", "kg", 0, 1
    ),
    "120/10101/0/0/12111": VarInfo(
        "120/10101/0/0/12111",
        "Betriebsart",
        is_writable=True,
        valid_values={1: "Auto", 2: "Tag", 3: "Nacht"},
    ),
    "120/10101/12113/0/1082": VarInfo(
        "120/10101/12113/0/1082",
        "Heizzeiten",
        "°C",
        0,
        10,
        is_writable=True,
        type="TIMESLOTPLUSTEMPERATURE",
    ),
    "120/10101/0/11125/2001": VarInfo(
        "120/10101/0/11125/2001", "Pumpe", valid_values=ONOFF
    ),
}
VALUES = {
    "112/10021/0/0/12161": Value("112/10021/0/0/12161", 712, "71", "°C", 0, 10),
    "112/10021/0/0/12001": Value("112/10021/0/0/12001", 700, "70", "°C", 0, 10),
    "112/10021/0/0/12080": Value("112/10021/0/0/12080", 1803, "Ein"),
    "112/10021/0/0/19400": Value("112/10021/0/0/19400", 2001, "Heizen"),
    "112/10021/0/0/12016": Value("112/10021/0/0/12016", 4711, "4711", "kg"),
    "120/10101/0/0/12111": Value("120/10101/0/0/12111", 1, "Auto"),
    "120/10101/12113/0/1082": Value(
        "120/10101/12113/0/1082", 24, "06:00 - 22:00 21 °C"
    ),
    "120/10101/0/11125/2001": Value("120/10101/0/11125/2001", 1802, "Aus"),
}


class FakeEtaClient:
    """In-memory stand-in for EtaApiClient. Records writes instead of sending them."""

    def __init__(self, session=None, host=None, port=None, allow_write=False) -> None:
        self.allow_write = allow_write
        self.values = {k: dataclasses.replace(v) for k, v in VALUES.items()}
        self.errors = [
            EtaErrorEntry(
                "/112/10021",
                "Kessel",
                "Füllstand",
                "Warnung",
                "2026-12-11 08:00:00",
                "Pelletsbehälter fast leer",
            )
        ]
        self.writes: list[tuple[str, Any, Any, Any]] = []
        self.offline = False

    async def async_get_menu(self):
        if self.offline:
            raise EtaConnectionError("offline")
        return MENU

    async def async_get_var_info(self, uri: str):
        try:
            return INFOS[uri.strip("/")]
        except KeyError as err:
            raise EtaApiError("no variable") from err

    async def async_get_var(self, uri: str):
        if self.offline:
            raise EtaConnectionError("offline")
        return self.values[uri.strip("/")]

    async def async_get_errors(self):
        return self.errors

    async def async_set_var(self, uri, raw_value, begin=None, end=None):
        if not self.allow_write:
            raise AssertionError("write without allow_write")
        self.writes.append((uri, raw_value, begin, end))
        key = uri.strip("/")
        info = INFOS[key]
        text = info.valid_values.get(raw_value, str(raw_value))
        self.values[key] = Value(
            key, raw_value, text, info.unit, info.dec_places, info.scale_factor
        )


@pytest.fixture
def fake_client():
    client = FakeEtaClient()
    with patch("custom_components.eta_heiztechnik.EtaApiClient", return_value=client) as cls:

        def make(*args, **kwargs):
            client.allow_write = kwargs.get("allow_write", False)
            return client

        cls.side_effect = make
        yield client


def make_entry(allow_write: bool) -> MockConfigEntry:
    from .conftest import ENTRY_DATA

    return MockConfigEntry(
        domain=DOMAIN,
        title="ETA",
        unique_id="eta-test",
        data=ENTRY_DATA,
        options={CONF_ALLOW_WRITE: allow_write},
    )
