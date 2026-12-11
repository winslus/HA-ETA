"""Gemeinsame Test-Fixtures."""

from __future__ import annotations

from pathlib import Path

import pytest
from homeassistant.const import CONF_HOST, CONF_PORT

from .fake_eta import fake_client  # noqa: F401 (Fixture)

FIXTURES = Path(__file__).parent / "fixtures"
HOST = "192.0.2.10"  # Dokumentations-IP, keine echte Heizung
PORT = 8080
BASE = f"http://{HOST}:{PORT}"
ENTRY_DATA = {CONF_HOST: HOST, CONF_PORT: PORT}


def fixture(name: str) -> str:
    """Liest eine XML-Fixture."""
    return (FIXTURES / name).read_text(encoding="utf-8")


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Custom Integrations in allen Tests erlauben."""
    return


def assert_read_only(aioclient_mock) -> None:
    """Stellt sicher, dass nur GET-Anfragen gesendet wurden."""
    methods = {call[0].upper() for call in aioclient_mock.mock_calls}
    assert methods <= {"GET"}, f"Unerwartete Schreibanfrage: {methods}"


def mock_device_values(aioclient_mock) -> None:
    """Mockt varinfo, var und errors für alle Objekte aus menu.xml (nur GET)."""
    var = f"{BASE}/user/var"
    info = f"{BASE}/user/varinfo"
    aioclient_mock.get(f"{info}/112/10021/0/0/12080", text=fixture("varinfo_text.xml"))
    aioclient_mock.get(f"{var}/112/10021/0/0/12080", text=fixture("var_text.xml"))
    aioclient_mock.get(f"{info}/112/10021/0/0/12000", text=fixture("error.xml"))
    aioclient_mock.get(f"{info}/112/10021/0/11109/0", text=fixture("varinfo_temp.xml"))
    aioclient_mock.get(f"{var}/112/10021/0/11109/0", text=fixture("var_temp.xml"))
    aioclient_mock.get(f"{info}/112/10101/0/0/12111", text=fixture("varinfo_number.xml"))
    aioclient_mock.get(f"{var}/112/10101/0/0/12111", text=fixture("var_number.xml"))
    aioclient_mock.get(f"{BASE}/user/errors", text=fixture("errors.xml"))
