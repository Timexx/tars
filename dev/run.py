#!/usr/bin/env python3
"""Start a local Home Assistant with one of the invented homes.

    python dev/run.py flat --lang en
    python dev/run.py house --lang de --reset

The instance is bound to 127.0.0.1 and cannot reach anything but this computer, see
dev/custom_components/demo_home/netguard.py. Details: dev/README.md.

The script has two stages. The first runs with any Python 3.9+: it prepares
.local/venv-ha and replaces itself with the second stage, inside the operating system
sandbox where there is one. The second stage is Home Assistant.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import importlib.util
import json
import logging
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DEV = REPO / "dev"
DEMO_HOME = DEV / "custom_components" / "demo_home"
REQUIREMENTS = DEV / "requirements.txt"
LOCAL = REPO / ".local"
VENV = LOCAL / "venv-ha"
HOMES = LOCAL / "homes"

PYTHON = ">=3.14.2,<3.15"
PORTS = {"flat": 8124, "house": 8125}
COUNTRY = {"en": "GB", "de": "DE"}
RESTART_EXIT_CODE = 100
SANDBOX = "/usr/bin/sandbox-exec"

# Everything Home Assistant sets up, instead of its own defaults (which would bring
# analytics, the marketplace, brand images from the internet and more). There is no
# default_config and nothing that discovers devices. Dependencies of these come along;
# "hue" is only loaded by the config entry of the simulated bridge.
INTEGRATIONS = {
    # the interface and its API
    "frontend", "config", "http", "websocket_api", "logger", "labs", "application_credentials",
    # history; recorder uses SQLite in the instance folder
    "recorder", "history", "logbook",
    # what a home is made of
    "person", "zone", "tag", "automation", "scene", "script", "group", "template", "sun", "backup",
    # helpers that can be created in the interface
    "input_boolean", "input_button", "input_datetime", "input_number", "input_select", "input_text",
    "counter", "timer", "schedule",
    # cameras: "stream" passes their live pictures on to the browser, as HLS
    "camera", "stream",
    # the files of the media folder, for everybody who is signed in. Every real home has it, and TARS puts recordings there
    "media_source",
    # entity platforms
    "binary_sensor", "climate", "cover", "device_tracker", "event", "light", "media_player", "notify",
    "sensor", "switch", "vacuum", "weather",
    # local intents, for the LLM API of Home Assistant
    "conversation",
}  # fmt: skip


def load_netguard():
    """Load netguard.py on its own: importing the package would import Home Assistant."""
    spec = importlib.util.spec_from_file_location("demo_netguard", DEMO_HOME / "netguard.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def arguments(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Local test Home Assistant with an invented home.")
    parser.add_argument("home", choices=sorted(PORTS))
    parser.add_argument("--lang", choices=sorted(COUNTRY), default="en")
    parser.add_argument("--port", type=int, help="default: flat 8124, house 8125")
    parser.add_argument("--reset", action="store_true", help="start over with an empty instance")
    parser.add_argument("--without-bridge", action="store_true", help="demo_home provides the Hue devices too")
    parser.add_argument("--bridge-port", type=int, default=8443, help="port of the simulated Hue bridge")
    parser.add_argument("--instance", default="", help="suffix for a second folder, for example 'test'")
    parser.add_argument("--inside", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.instance and not args.instance.replace("-", "").isalnum():
        parser.error("--instance: letters, digits and '-' only")
    args.port = args.port or PORTS[args.home]
    return args


# --------------------------------------------------------------------------- stage 1


def find_uv() -> str:
    uv = shutil.which("uv") or str(Path.home() / ".local/bin/uv")
    if not Path(uv).is_file():
        sys.exit("uv is needed to create the environment: https://docs.astral.sh/uv/")
    return uv


def ensure_venv() -> Path:
    """Create .local/venv-ha, or update it when the requirements changed."""
    python = VENV / "bin" / "python"
    stamp = VENV / ".requirements-sha256"
    wanted = hashlib.sha256(REQUIREMENTS.read_bytes()).hexdigest()
    LOCAL.mkdir(exist_ok=True)
    with open(LOCAL / "venv-ha.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if python.exists() and stamp.is_file() and stamp.read_text() == wanted:
            return python
        uv = find_uv()
        print("Preparing .local/venv-ha, this takes a while the first time ...", file=sys.stderr)
        if not python.exists():
            subprocess.run([uv, "venv", "--quiet", "--python", PYTHON, str(VENV)], check=True)
        subprocess.run([uv, "pip", "install", "--quiet", "--python", str(python), "-r", str(REQUIREMENTS)], check=True)
        stamp.write_text(wanted)
    return python


def sandbox_command() -> list[str]:
    """The prefix that denies network access to the whole process tree, on macOS."""
    if sys.platform != "darwin" or not Path(SANDBOX).is_file():
        return []
    command = [SANDBOX, "-p", load_netguard().SANDBOX_PROFILE]
    # Fails inside another sandbox. The guard inside the process still applies.
    if subprocess.run([*command, "/usr/bin/true"], capture_output=True).returncode != 0:
        print("note: sandbox-exec is not usable here, relying on the guard in Python", file=sys.stderr)
        return []
    return command


def launch(argv: list[str]) -> None:
    python = ensure_venv()
    sandbox = sandbox_command()
    if sandbox:
        # In this sandbox sendfile() counts bytes that never left, and a file arrives with a piece missing.
        os.environ["AIOHTTP_NOSENDFILE"] = "1"
    command = [*sandbox, str(python), str(Path(__file__).resolve()), "--inside", *argv]
    sys.stdout.flush()
    os.execv(command[0], command)


# --------------------------------------------------------------------------- stage 2


def reset_folder(folder: Path) -> None:
    """Delete one instance folder, and only one directly inside .local/homes/."""
    if not folder.exists() and not folder.is_symlink():
        return
    if HOMES.is_symlink() or folder.is_symlink() or folder.resolve().parent != REPO / ".local" / "homes":
        sys.exit(f"refusing to delete {folder}: it is not a plain folder inside .local/homes/")
    shutil.rmtree(folder)  # removes the links to the integrations, not what they point at


def check_port_free(port: int, what: str) -> None:
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", port)) == 0:
            sys.exit(f"port {port} is in use, choose another one with {what}")


def write_storage(folder: Path, key: str, version: int, minor_version: int, data: dict) -> None:
    storage = folder / ".storage"
    storage.mkdir(exist_ok=True)
    content = {"version": version, "minor_version": minor_version, "key": key, "data": data}
    (storage / key).write_text(json.dumps(content, indent=2), encoding="utf-8")


def light_state(can: str, wanted: dict) -> dict:
    """One light of a scene, as Home Assistant stores it."""
    if not wanted.get("on"):
        return {"state": "off"}
    state: dict = {"state": "on", "brightness": max(1, round(wanted.get("bri", 100) * 255 / 100))}
    if "xy" in wanted and can in ("color", "gradient"):
        state.update(color_mode="xy", xy_color=list(wanted["xy"]))
    elif "kelvin" in wanted and can != "dim":
        state.update(color_mode="color_temp", color_temp_kelvin=wanted["kelvin"])
    return state


def write_configuration(folder: Path, args: argparse.Namespace, home: dict, bridge: str | None) -> None:
    """configuration.yaml and friends, generated from the home file."""
    import yaml

    def text(value) -> str:
        return value if isinstance(value, str) else value[args.lang]

    def from_bridge(group: dict) -> bool:
        return bool(bridge) and group["source"].startswith("hue_")

    url = f"http://127.0.0.1:{args.port}"
    location = home["location"]
    demo_home = {
        "home_file": str(DEV / "homes" / f"{args.home}.yaml"),
        "language": args.lang,
        "login_file": str(folder / "login.json"),
        "url": url,
    }
    if bridge:
        demo_home["bridge"] = bridge
    configuration: dict = {
        "homeassistant": {
            "name": text(home["name"]),
            "latitude": location["latitude"],
            "longitude": location["longitude"],
            "elevation": location["elevation"],
            "time_zone": location["time_zone"],
            "country": COUNTRY[args.lang],
            "language": args.lang,
            "unit_system": "metric",
            "currency": "EUR",
            "internal_url": url,
        },
        "logger": {
            "default": "warning",
            "logs": {
                "custom_components.demo_home": "info",
                # without libturbojpeg the camera component says so as an error. It only makes scaled photos slower
                "homeassistant.components.camera.img_util": "critical",
            },
        },
        "recorder": {"commit_interval": 1},
        "frontend": None,
        "config": None,
        "history": None,
        "logbook": None,
        "sun": None,
        "backup": None,
        "conversation": None,
        "demo_home": demo_home,
    }
    groups = [group for group in home.get("groups", []) if not from_bridge(group)]
    if groups:
        configuration["light"] = [
            {
                "platform": "group",
                "unique_id": group["id"],
                "name": text(group["name"]),
                "entities": [f"light.{member}" for member in group["members"]],
            }
            for group in groups
        ]
    body = yaml.safe_dump(configuration, allow_unicode=True, sort_keys=False)
    (folder / "configuration.yaml").write_text(
        "# Generated by dev/run.py at every start, changes here are lost.\n"
        + body
        + "automation: !include automations.yaml\n"
        + "scene: !include scenes.yaml\n"
        + "script: !include scripts.yaml\n",
        encoding="utf-8",
    )

    lights = {device["id"]: device for device in home["devices"] if device["kind"] == "light"}
    group_by_id = {group["id"]: group for group in home.get("groups", [])}
    scenes = [
        {
            "id": scene["id"],
            "name": text(scene["name"]),
            "entities": {
                f"light.{light}": light_state(lights[light]["can"], wanted)
                for light, wanted in scene["lights"].items()
            },
        }
        for scene in home.get("scenes", [])
        if not ("group" in scene and from_bridge(group_by_id[scene["group"]]))
    ]
    automations = [
        {
            "id": automation["id"],
            "alias": text(automation["name"]),
            "mode": "restart",
            "triggers": [{"trigger": "state", "entity_id": f"binary_sensor.{automation['motion']}", "to": "on"}],
            "actions": [
                {"action": "light.turn_on", "target": {"entity_id": f"light.{automation['light']}"}},
                {
                    "wait_for_trigger": [
                        {
                            "trigger": "state",
                            "entity_id": f"binary_sensor.{automation['motion']}",
                            "to": "off",
                            "for": {"minutes": automation["off_after_minutes"]},
                        }
                    ]
                },
                {"action": "light.turn_off", "target": {"entity_id": f"light.{automation['light']}"}},
            ],
        }
        for automation in home.get("automations", [])
    ]
    # Written once: what is changed in the interface stays until --reset.
    for name, content in (("automations.yaml", automations), ("scenes.yaml", scenes), ("scripts.yaml", {})):
        if not (folder / name).exists():
            (folder / name).write_text(yaml.safe_dump(content, allow_unicode=True, sort_keys=False), encoding="utf-8")


def link_integrations(folder: Path) -> None:
    """demo_home, plus whatever the repository has in custom_components/."""
    target = folder / "custom_components"
    target.mkdir(exist_ok=True)
    for link in target.iterdir():
        if link.is_symlink():
            link.unlink()
    sources = [DEMO_HOME]
    if (REPO / "custom_components").is_dir():
        sources += sorted(p for p in (REPO / "custom_components").iterdir() if (p / "manifest.json").is_file())
    for source in sources:
        (target / source.name).symlink_to(source, target_is_directory=True)


def prepare(folder: Path, args: argparse.Namespace, bridge: str | None) -> None:
    import yaml

    home = yaml.safe_load((DEV / "homes" / f"{args.home}.yaml").read_text(encoding="utf-8"))
    folder.mkdir(parents=True, exist_ok=True)

    marker = folder / "instance.json"
    mode = {"with_bridge": bridge is not None}
    if marker.is_file() and json.loads(marker.read_text()) != mode:
        sys.exit(f"{folder.name} was created {'with' if not bridge else 'without'} the bridge, add --reset")
    marker.write_text(json.dumps(mode))

    # Home Assistant keeps the HTTP settings in .storage only. Without this file it
    # would listen on every network interface.
    write_storage(
        folder,
        "http",
        3,
        2,
        {
            "stable": {
                "server_host": ["127.0.0.1"],
                "server_port": args.port,
                "cors_allowed_origins": [],
                "ssl_peer_certificate_remote": False,
                "login_attempts_threshold": -1,
                "ip_ban_enabled": False,
                "ssl_profile": "intermediate_v6",
                "use_x_frame_options": True,
                "created_at": datetime.now(UTC).isoformat(),
                "error": None,
                "error_message": None,
            },
            "pending": None,
            "yaml_migration_done": True,
        },
    )
    if not (folder / ".storage" / "onboarding").exists():
        write_storage(folder, "onboarding", 4, 1, {"done": ["user", "core_config", "analytics", "integration"]})
    write_configuration(folder, args, home, bridge)
    link_integrations(folder)
    (folder / "ready.json").unlink(missing_ok=True)


def start_bridge(folder: Path, args: argparse.Namespace) -> subprocess.Popen:
    """Start dev/hue_bridge and wait until it listens."""
    check_port_free(args.bridge_port, "--bridge-port")
    log = folder / "hue-bridge.log"
    with log.open("w") as output:
        process = subprocess.Popen(
            [sys.executable, "-m", "dev.hue_bridge", "--home", str(DEV / "homes" / f"{args.home}.yaml"),
             "--lang", args.lang, "--port", str(args.bridge_port)],
            cwd=REPO,
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=subprocess.STDOUT,
            start_new_session=True,  # Ctrl-C stops Home Assistant first, then this
        )  # fmt: skip
    for _ in range(150):
        if process.poll() is not None:
            break
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", args.bridge_port)) == 0:
                return process
        time.sleep(0.1)
    stop_process(process)
    sys.exit(f"the simulated Hue bridge did not start, see {log}")


def stop_process(process: subprocess.Popen | None) -> None:
    if process is None or process.poll() is not None:
        return
    process.send_signal(signal.SIGINT)
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def announce(folder: Path, args: argparse.Namespace, out: int, stopped: threading.Event) -> None:
    """Print the address once Home Assistant is complete."""

    def say(text: str) -> None:
        os.write(out, (text + "\n").encode())

    ready = folder / "ready.json"
    deadline = time.monotonic() + 180
    while not ready.exists():
        if stopped.wait(0.2):
            return
        if time.monotonic() > deadline:
            say(f"Home Assistant is not ready after three minutes, see {folder / 'home-assistant.log'}")
            return
    missing = json.loads(ready.read_text(encoding="utf-8"))["missing"]
    if missing:
        say(f"Incomplete, missing: {', '.join(missing)} (see {folder / 'home-assistant.log'})")
    say(f"Home Assistant: http://127.0.0.1:{args.port}")
    say(f"Login: {folder / 'login.json'}")


def configure_bootstrap() -> None:
    """Set up only what is listed above, and never fall back to recovery mode."""
    from homeassistant import bootstrap

    real_from_config_dict = bootstrap.async_from_config_dict

    async def from_config_dict(config, hass):
        # Recovery mode would load "cloud" and default HTTP settings for all interfaces.
        if "recovery_mode" in config:
            raise RuntimeError("Home Assistant could not start, a test instance has no recovery mode")
        return await real_from_config_dict(config, hass)

    bootstrap.async_from_config_dict = from_config_dict
    bootstrap.DEFAULT_INTEGRATIONS = set(INTEGRATIONS)
    bootstrap.DEFAULT_INTEGRATIONS_RECOVERY_MODE = set()


def serve(args: argparse.Namespace, argv: list[str]) -> int:
    name = f"{args.home}-{args.lang}" + (f"-{args.instance}" if args.instance else "")
    folder = HOMES / name
    HOMES.mkdir(parents=True, exist_ok=True)
    lock = open(HOMES / f".{name}.lock", "w")  # noqa: SIM115, held as long as the process lives
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        sys.exit(f"{name} is already running")

    bridge = None
    if args.home == "house" and not args.without_bridge:
        if (DEV / "hue_bridge").is_dir():
            bridge = f"127.0.0.1:{args.bridge_port}"
        else:
            print("note: dev/hue_bridge does not exist, running as with --without-bridge", file=sys.stderr)

    if args.reset:
        reset_folder(folder)
    check_port_free(args.port, "--port")
    prepare(folder, args, bridge)
    for variable in ("SUPERVISOR", "SETUP_PORT"):
        os.environ.pop(variable, None)
    # Home Assistant adds the instance folder itself; dev/ must not be a second
    # source of "custom_components".
    sys.path[:] = [entry for entry in sys.path if Path(entry or ".").resolve() != DEV]

    netguard = load_netguard()
    sandboxed = netguard.os_sandbox_active()
    netguard.install(folder / "blocked-network.jsonl")
    (folder / "sandbox.json").write_text(json.dumps({"os_sandbox": sandboxed}))

    process = None
    stopped = threading.Event()
    terminal = os.dup(1), os.dup(2)

    def interrupt(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, interrupt)  # until Home Assistant takes over
    try:
        if bridge:
            process = start_bridge(folder, args)
        with open(folder / "console.log", "w") as console:
            os.dup2(console.fileno(), 1)
            os.dup2(console.fileno(), 2)
        threading.Thread(target=announce, args=(folder, args, terminal[0], stopped), daemon=True).start()

        netguard.patch_homeassistant()
        from homeassistant import runner

        configure_bootstrap()
        code = runner.run(
            runner.RuntimeConfig(
                config_dir=str(folder),
                skip_pip=True,  # everything comes from dev/requirements.txt
                log_file=str(folder / "home-assistant.log"),
                log_no_color=True,
            )
        )
    except KeyboardInterrupt:
        code = 0
    except RuntimeError:
        logging.getLogger(__name__).exception("Start failed")
        code = 1
    finally:
        stopped.set()
        # From another thread: Home Assistant keeps refusing blocking calls on this one.
        stopper = threading.Thread(target=stop_process, args=(process,))
        stopper.start()
        stopper.join()
        os.dup2(terminal[0], 1)
        os.dup2(terminal[1], 2)

    if code == RESTART_EXIT_CODE:  # "Restart" in the interface
        again = [a for a in argv if a != "--reset"]
        os.execv(sys.executable, [sys.executable, str(Path(__file__).resolve()), *again])
    if code != 0:
        print(f"Home Assistant stopped with an error, see {folder / 'home-assistant.log'}", file=sys.stderr)
    return code


def main() -> int:
    argv = sys.argv[1:]
    args = arguments(argv)
    if not args.inside:
        launch(argv)
    return serve(args, argv)


if __name__ == "__main__":
    sys.exit(main())
