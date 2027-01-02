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
    "camera",
)  # fmt: skip
KINDS: Final = (
    "light", "plug", "cover", "motion", "presence", "contact", "air", "climate", "vacuum", "media", "button", "camera",
)  # fmt: skip
# what somebody who moves does while a mode of the room is on, see "Room modes" in docs/features.md
MOTIONS: Final = ("ignore", "use")
LANGUAGES: Final = ("en", "de")
HOLDS: Final = ("hour", "night", "morning")
# what happens when a lamp has power again, see "Power again" in docs/features.md
POWERS: Final = ("usual", "stay")
# the picture on the home page that people can choose
PICTURES: Final = ("none", "mountains", "sea", "forest", "dunes", "aurora", "door", "flow", "arc", "lights")
# those of them that show the land outside, only these know snow
NATURE: Final = ("mountains", "sea", "forest", "dunes", "aurora")

# recorders whose earlier pictures TARS can fetch, by the name of the integration, see docs/cameras.md
RECORDERS: Final = {"unifiprotect": "UniFi Protect", "reolink": "Reolink", "frigate": "Frigate"}
# how long recordings are kept, in months. 0: until somebody deletes them
KEPT_MONTHS: Final = (0, 1, 3, 6, 12)

# A day begins at 3 o'clock. Times of the plan are minutes after midnight and may go beyond 24 hours.
DAY_START: Final = 180
DAY_END: Final = DAY_START + 1440

# darker than this is dark, in lux, in a room without a point of its own
DARK_LUX: Final = 40

# a lamp that has power again first says how it was, and only then how it is
SETTLES: Final = timedelta(seconds=30)

SERVICE_HOLD: Final = "hold"
SERVICE_RELEASE: Final = "release"
SERVICE_NOTIFY: Final = "notify"
SERVICE_LIGHT: Final = "light"
SERVICE_HOME: Final = "home"
SERVICE_DAY: Final = "day"

# told before TARS switches something by itself, with the same context as the change
EVENT_SWITCHED: Final = "tars_switched"
# a switch-off timer of a device has been set, has ended or was taken back
EVENT_TIMER: Final = "tars_timer"
# somebody has pressed a button of a message that `tars.notify` has sent
EVENT_PRESSED: Final = "tars_pressed"
