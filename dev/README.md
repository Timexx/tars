# Test environment

A real Home Assistant 2026.12.3 on your computer, filled with an invented home. It never talks to your own
devices.

```
python dev/run.py flat --lang en      # http://127.0.0.1:8124
python dev/run.py house --lang de     # http://127.0.0.1:8125, with a simulated Hue bridge
```

You need macOS or Linux and [uv](https://docs.astral.sh/uv/). The first start installs everything into
`.local/venv-ha`. When Home Assistant is ready, you get its address and the path of `login.json`, which holds the
passwords and tokens. Stop with Ctrl-C.

| Option | What it does |
|---|---|
| `--lang en`, `--lang de` | Language of names and interface |
| `--port 8200` | Another port |
| `--reset` | Start again with a fresh home |
| `--without-bridge` | No simulated bridge. All Hue lamps, rooms, zones and scenes come from `demo_home` |
| `--bridge-port 9443` | Another port for the simulated bridge (default 8443) |
| `--instance name` | A second folder, for example to keep two states |

Each home and language has its own folder in `.local/homes/`. Your changes stay there until `--reset`. Only
`configuration.yaml` is written again at every start. Switching `--without-bridge` on or off needs `--reset`.

## Off the network

The instance can only reach `127.0.0.1`:

- **Sandbox (macOS):** the whole process runs in `sandbox-exec`, which denies all other network access.
- **Guard in Python:** `custom_components/demo_home/netguard.py` refuses connections, lookups and listening
  anywhere else, and writes each attempt to `blocked-network.jsonl`. The tests expect this file to be empty.
- **No discovery:** `run.py` lists the integrations it loads. No `default_config`, zeroconf, SSDP, DHCP,
  Bluetooth, USB, cloud, analytics or update checks.
- **Hue:** the bridge lookup of the Hue dialog is replaced. It only knows the simulated bridge.

On Linux there is no sandbox, so only the other three apply. Your browser is not part of this: a link you click
in the interface opens as usual.

## The invented home

`homes/*.yaml` describes it, see [homes/README.md](homes/README.md). Entity IDs are the same in every language:

- `<domain>.<device id>`, for example `light.sofa_strip` or `binary_sensor.kitchen_motion`
- extra entities add a suffix: `sensor.living_air_temperature`, `light.tv_strip_segment_1`
- rooms, zones, light groups, scenes, automations: `light.hue_living`, `scene.cosy`, `automation.hallway_light`
- one phone per person: `device_tracker.sam_phone` and `notify.mobile_app_sam_phone`

Users: `demo` (administrator) and `visitor` (no administrator).

## Stage a situation

Use these actions in Developer tools → Actions, or over the API:

```yaml
action: demo_home.set
data: { device: kitchen_motion, motion: true, lux: 3 }
```

```yaml
action: demo_home.unavailable
data: { device: kitchen_counter }   # add "unavailable: false" to bring it back
```

`demo_home.set` accepts what fits the device: `on`, `bri`, `kelvin`, `xy`, `watts`, `position`, `motion`,
`occupied`, `open`, `lux`, `temperature`, `humidity`, `battery`, `mode`, `target`, `status`, `playing`,
`volume`, `muted`, `source`, `press`, `available`, and `home` for `<person>_phone`. Devices of the simulated
bridge are switched through Home Assistant or the bridge, not with `demo_home.set`.

`device: weather` is the invented weather report, with `temperature`, `humidity`, `condition` (such as `snowy`) and
`forecast` (a list of such conditions, beginning with today).

```yaml
action: demo_home.past   # eight days of history for the thermometers and the weather, once per instance
```

Nothing is sent to a phone. `sensor.demo_notifications` lists what would have been sent, with all data.

## Your own integration

Every folder with a `manifest.json` in the repository's `custom_components/` is linked into the instance. Set it
up in the interface. The instance installs nothing while running, so add its Python requirements to
`requirements.txt`. After a code change, restart from the interface or stop and start again.

## Pictures of the README

`python3 tools/pictures/shoot.py` makes all pictures in `docs/pictures/` again, the German ones in `de/`, from the house
and with the Google Chrome on your computer, in about two minutes for each language. `share.jpg` is for shared links: it is
uploaded by hand in the settings of the project on GitHub. It takes the built interface as it is. Look at every picture,
then note them for the privacy check with `python3 tools/pictures/shoot.py --record`.

## Tests

```
.local/venv-ha/bin/python -m pytest tests/dev/test_demo_home.py
```

Starts three instances side by side on free ports and takes well under a minute.
