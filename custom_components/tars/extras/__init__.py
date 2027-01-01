"""Extras: parts of TARS that people build themselves, or get from others. How to build one: docs/extras.md.

An extra is a folder outside of TARS, so no update ever touches it. TARS only reads it. Nothing of it runs before an
administrator has switched it on, and whatever goes wrong in it stays in it.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

from homeassistant.core import HomeAssistant, callback
from homeassistant.util.hass_dict import HassKey

from ..const import DOMAIN

# the extras that integrations bring along, by the domain of the integration
BROUGHT: Final[HassKey[dict[str, Path]]] = HassKey(f"{DOMAIN}_brought_extras")


@callback
def async_register_extra(hass: HomeAssistant, domain: str, path: str | Path) -> None:
    """For integrations with a page of their own in TARS: `path` is a folder as described in docs/extras.md.

    May be called before TARS is there, and without TARS nothing happens. People still have to switch it on.
    """
    hass.data.setdefault(BROUGHT, {})[domain] = Path(path)
