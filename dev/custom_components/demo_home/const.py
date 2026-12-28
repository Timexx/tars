"""Constants of the demo home."""

DOMAIN = "demo_home"
MANUFACTURER = "Demo Home"

CONF_HOME_FILE = "home_file"
CONF_LANGUAGE = "language"
CONF_BRIDGE = "bridge"
CONF_LOGIN_FILE = "login_file"
CONF_URL = "url"

PLATFORMS = [
    "binary_sensor",
    "camera",
    "climate",
    "cover",
    "device_tracker",
    "event",
    "light",
    "media_player",
    "sensor",
    "switch",
    "vacuum",
    "weather",
]

BUTTON_EVENTS = ["initial_press", "short_release", "long_press", "long_release", "double_press"]
MIN_KELVIN = 2000
MAX_KELVIN = 6500
