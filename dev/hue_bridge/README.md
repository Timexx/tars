# Simulated Hue bridge

A Philips Hue bridge (CLIP API v2) built from a demo home. Home Assistant's `hue` integration talks to it, and
so does anything that speaks CLIP v2 over HTTPS, such as the choreography engine. All names and IDs are invented.

```
python -m dev.hue_bridge --home dev/homes/house.yaml --lang en --port 8443
```

It needs `aiohttp`, `pyyaml` and `cryptography`, all of which a Home Assistant environment already has.
It listens on `127.0.0.1` only. On first start it writes a self-signed certificate to `.local/hue_bridge/`
(ignored by git), so clients must not verify it.

## Keys and pairing

- `demo-app-key` always works, in the header `hue-application-key`. Unknown keys get 403.
- Pairing works like on a real bridge: `POST /api` answers "link button not pressed" until the button is
  pressed, then hands out a new key for 30 seconds. Press it with `POST /demo/press-button`, or with Enter in the
  terminal. Paired keys are kept in `.local/hue_bridge/app_keys.json`.

## Connecting Home Assistant

**Mind the real bridge.** The integration's own "Add integration" dialog asks `discovery.meethue.com` and probes
what it finds, and the `zeroconf` integration discovers bridges on the network by itself. In a home with a real
bridge, do not use that dialog and do not load `default_config`, `zeroconf`, `ssdp` or `dhcp` in a test instance.

Instead, create the config entry directly, or start the flow with a fixed host (`source: import`, data
`{"host": "127.0.0.1:8443"}`), press the button and continue. The entry then holds:

```json
{"host": "127.0.0.1:8443", "api_key": "demo-app-key", "api_version": 2}
```

with the unique id `00005e005301`.

## For tests

- `GET /demo/timeline`: every change of a lamp with `lamp` (id in the home file), `light` (resource id),
  `start` and `duration` in milliseconds (start counted from the first change), `target` and `source`
  (`light`, `grouped_light` or `scene`). `DELETE` clears it. No key needed, loopback only.
- `create_app(home, lang)` returns the aiohttp application.

`--realistic` makes it behave like a bridge under load: one request after the other, 130 ms per light or
grouped light command (`--light-ms`), 120 ms per scene recall (`--scene-ms`), and 429 once 20 requests are waiting
(`--queue-limit`). Ten single commands then start over more than a second; one scene recall starts all lamps at
the same instant.

## What it serves

`bridge`, `bridge_home`, `device`, `light`, `grouped_light`, `room`, `zone`, `scene`, `button`, `device_power`,
`zigbee_connectivity`, `geofence_client` (aiohue's keepalive) and the event stream `/eventstream/clip/v2`.
Lights, grouped lights, scenes (recall and editing), devices (name, identify) can be changed; scenes and zones
can be created and deleted. Resource ids are `00000000-0000-4000-8000-` plus two digits for the kind and ten for
the position in the home file.

`GET` reports where a lamp is at this moment of a transition. Events name where it is going, like a real bridge,
and repeat it once when a transition of more than a second ends.

## Where it differs from a real bridge

- Created zones and scenes, changed names and lamp states are gone after a restart.
- Colours are not clamped to the gamut of the lamp, and the xy value shown for a white is approximate.
- A dynamic scene only sets the status; no colours cycle. Effects, timed effects, power-up behaviour, signalling,
  smart scenes, entertainment, sensors and automations are missing.
- No `id_v1` and no v1 API beyond pairing and `/api/config`.
- Rooms cannot be changed. The button can never be pressed.
- No "may not have effect" warning when a switched-off lamp is dimmed.
- Error texts are its own. Status codes for errors and for `POST` (200) are not compared with real hardware.
- The waiting times of `--realistic` are round figures; a real bridge also limits grouped light commands harder.

## Tests

```
uv venv .local/venv-hue
uv pip install --python .local/venv-hue/bin/python aiohue==4.9.3 aiohttp pyyaml cryptography pytest
.local/venv-hue/bin/python -m pytest tests/dev/test_hue_bridge.py
```
