"""Whether an automation is still the one the person has seen."""

from __future__ import annotations

import hashlib
import json
from typing import Any


def fingerprint(config: Any) -> str:
    """The same for the same configuration, whatever the order of its keys."""
    text = json.dumps(config, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode()).hexdigest()[:32]
