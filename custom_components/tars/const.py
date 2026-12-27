"""Fixed names of TARS. They match frontend/src/core/model.ts."""

from datetime import timedelta
from typing import Final

DOMAIN: Final = "tars"

PHASES: Final = ("early", "waking", "active", "day", "evening", "winddown", "night")
MORNING: Final = ("early", "waking", "active", "day")
MODES: Final = ("holiday", "away", "guests", "party")
LEVELS: Final = ("danger", "urgent", "normal", "quiet")
FEATURES: Final = (
    "motion", "evening", "follow", "wake", "timer", "climate", "simulation", "guard", "choreo", "guests", "sound",
)  # fmt: skip
KINDS: Final = (
    "light", "plug", "cover", "motion", "presence", "contact", "air", "climate", "vacuum", "media", "button",
)  # fmt: skip
LANGUAGES: Final = ("en", "de")
HOLDS: Final = ("hour", "night", "morning")
# what happens when a lamp has power again, see "Power again" in docs/features.md
POWERS: Final = ("usual", "stay")

# A day begins at 3 o'clock. Times of the plan are minutes after midnight and may go beyond 24 hours.
DAY_START: Final = 180
DAY_END: Final = DAY_START + 1440

# a lamp that has power again first says how it was, and only then how it is
SETTLES: Final = timedelta(seconds=30)

SERVICE_HOLD: Final = "hold"
SERVICE_RELEASE: Final = "release"
SERVICE_NOTIFY: Final = "notify"

# told before TARS switches something by itself, with the same context as the change
EVENT_SWITCHED: Final = "tars_switched"
