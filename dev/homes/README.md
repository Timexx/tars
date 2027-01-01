# Demo homes

Two invented homes. They feed the test Home Assistant, the simulated Hue bridge, the design preview and the
screenshots in the README. Nobody lives here: every name, time and ID is made up.

| File | Home | Good for |
|---|---|---|
| `flat.yaml` | small flat, one person, no Hue | the plain case, a few devices without a room, an automation that gets in the way |
| `house.yaml` | house on two floors, two people, Hue bridge | floors, Hue rooms and zones, lights with several colours, guests, choreographies |

## Format

- `name` is always `{en, de}`. The test Home Assistant uses one of them, depending on the language it is started with.
- `areas[].floor` refers to `floors[].id`, `devices[].area` to `areas[].id`. A device without `area` has no room yet.
- `devices[].kind`:

| kind | entities |
|---|---|
| `light` | one light, `can` lists `dim`, `temp`, `color`, `gradient` (each includes the ones before it) |
| `plug` | one switch, with `power: true` also a power sensor in watts |
| `cover` | one cover with position, with `odd: true` one that reports its goal as soon as it sets off, and a lock for its switch at the wall |
| `motion` | motion, illuminance and battery |
| `presence` | occupancy and illuminance |
| `contact` | door or window contact and battery |
| `air` | temperature, humidity and battery |
| `climate` | one climate entity, heating or cooling |
| `camera` | one camera that draws its picture. With `stream: true` a live stream with sound, without only photos |
| `vacuum`, `media`, `button` | one entity of that kind, `button` as an event entity |

- `weather` is optional: temperature in °C and humidity of the invented weather report, `weather.home`. `condition` says
  what the sky does, as Home Assistant names it (`cloudy` if missing). `forecast` is a list of such conditions for the
  days from today on (five cloudy ones if missing). `demo_home.set` can change all four.
- `via: hue` means that the device comes from the simulated bridge. Everything else comes from the `demo_home` integration.
- `state` is the state after a start. A light needs `"on"` (quoted, YAML 1.1 reads a bare `on` as true), and optionally `bri` (1 to 100), `kelvin` or `xy`.
- `groups[].source` is `hue_room`, `hue_zone` or `light_group`.
- IDs of the bridge are `00000000-0000-4000-8000-` plus twelve digits, so the privacy check can tell them from real ones.
