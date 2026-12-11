"""Gemeinsame Test-Fixtures."""

from __future__ import annotations

from pathlib import Path

import pytest
from homeassistant.const import CONF_HOST, CONF_PORT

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
