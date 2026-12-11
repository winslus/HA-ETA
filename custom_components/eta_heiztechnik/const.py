"""Konstanten für die ETA-Heizung-Integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "eta_heiztechnik"

# ETAtouch REST-API (Standardport der ETA-Webservices)
DEFAULT_PORT: Final = 8080
DEFAULT_SCAN_INTERVAL: Final = 60  # Sekunden
MIN_SCAN_INTERVAL: Final = 10
MAX_SCAN_INTERVAL: Final = 3600
REQUEST_TIMEOUT: Final = 10  # Sekunden

# Optionen
CONF_ALLOW_WRITE: Final = "allow_write"
DEFAULT_ALLOW_WRITE: Final = False  # Standard: nur lesen

# Endpunkte der ETA REST-API
API_PATH_MENU: Final = "/user/menu"
API_PATH_API_VERSION: Final = "/user/api"
API_PATH_VAR: Final = "/user/var"
API_PATH_VARINFO: Final = "/user/varinfo"
API_PATH_ERRORS: Final = "/user/errors"
