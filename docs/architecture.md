# How TARS is built

TARS is one integration, `custom_components/tars`, with the home for everybody ([home.md](home.md)) and the settings
for administrators. Six layers answer one question each.
Everything TARS does by itself goes through them ([features.md](features.md)), and everybody can build on them with their
own automations.

```
Settings (what the person decided)          Inventory (what Home Assistant has)
        │                                            │
        ▼                                            ▼
 1 Day phase     What time is it for this home?      sensor.tars_day_phase
   and light curve: how bright, how warm?          sensor.tars_light_level, sensor.tars_light_warmth
 2 House mode    What is going on here?              sensor.tars_house_mode, switch.tars_*
 3 Hold          Who is in charge?                   tars.hold, tars.release
 4 Automatic     What happens in a room, and why?    asks 1 to 3 before it switches anything
 5 Messages      How urgent is it, who has to know?  tars.notify
 6 Status        What matters now? One sentence.     sensor.tars_status
```

A layer only knows the ones above it. None talks to a device except layer 4 (lamps and devices) and layer 5 (phones).

What TARS does by itself lies on top: `features/`, one file each. A feature listens, decides and asks layer 4 or 5. It
never talks to a device, and takes over from an automation only what it really does (`serves`).

## Fixed names

These never change, so your own automations keep working:

| Name | States |
|---|---|
| `sensor.tars_day_phase` | `early`, `waking`, `active`, `day`, `evening`, `winddown`, `night`. Attributes: `next`, `next_at`, `day_off` |
| `sensor.tars_light_level`, `sensor.tars_light_warmth` | percent and kelvin the light should have now. `unknown` while `away` |
| `sensor.tars_house_mode` | `normal`, `holiday`, `away`. Attributes: `guests`, `party`, `since` |
| `sensor.tars_status` | one sentence in the language of TARS. Attributes: `kind`, `items` |
| `switch.tars_holiday`, `switch.tars_away`, `switch.tars_guests`, `switch.tars_party` | on, off |
| `switch.tars_…` | one for every room mode, see [features.md](features.md#room-modes) |
| `tars.hold` | `room` (one or several), `until`: `hour`, `night`, `morning` or a time. Without it, what is set applies. Or `while`: an entity, for as long as it is on |
| `tars.light` | `lamps` (by entity or name) or `room`, with `on`, `level`, `kelvin`, `rgb`, `seconds`. Without a level and a colour: the light of the day |
| `tars.home` | switches nothing. It answers with the home as an extra gets it: rooms, devices, moments, room modes, pauses, and why a light is on |
| `tars.release` | `room`, or everything |
| `tars.play` | plays a light moment: `moment` (its name or id), or `room` with `on` for the light of a whole room, see [moments.md](moments.md) |
| `scene.tars_…` | one for every light moment that is started with a tap. For dashboards, voice and other apps |
| event `tars_switched` | told whenever TARS switches something by itself: `entity_id`, `on`, `reason`. The changes carry its context |
| `tars.notify` | `level`: `danger`, `urgent`, `normal`, `quiet`; `message`, `title`, `people`, `tag`, `open` (a page that opens with a tap), `buttons` (up to three, each with `id` and `title`) |
| event `tars_pressed` | somebody has pressed one of these buttons: `button`, `tag`. Only the first press counts |
| `tars.record` | `place`, `camera` (only if not all are meant): the cameras record now, see [cameras.md](cameras.md) |

## 1 Day phase

- Times are wall-clock times of the home. A day begins at 03:00, everything before belongs to the evening before.
- There are two plans, workday and day off. **Morning** (`early` to `day`) follows the day itself. **Evening** (`evening`
  to `night`) follows the next one: whoever can sleep in on Saturday has a free evening on Friday, and Sunday evening is
  a workday evening.
- With `holiday` on, every day is a day off.
- A phase that is left out does not exist, the one before goes on. At least two always stay.
- The clock going forward or back must neither skip a phase nor run it twice.

### The light curve

Every phase has a brightness (`level`, 1 to 100 %) and a warmth (`kelvin`). Between them the light glides, nothing jumps.
`layers/curve.py` and `frontend/src/core/curve.ts` calculate the same, `tests/shared/curve.json` holds both to it.

- `used` are the phases that are not left out. Before the first one of the day, the last one still goes on.
- At the beginning of a phase the light glides from the goal of the phase before to its own. Minutes: `early` 15,
  `active` 10, `day` 45, `evening` 60, `winddown` 30, `night` 15, but never longer than half the phase. `waking` glides
  over its whole length, at most 45 minutes.
- Brightness glides evenly in percent, warmth evenly in mired (1,000,000 / kelvin). Results are rounded half up, to
  whole percent and to 10 kelvin.
- **When it gets dark early** (`house.dusk`): in the hour before sunset the light glides to the goal of `evening`, and stays there until the evening begins. Never brighter
  or whiter by it, only in the phases before `winddown`, and only on days with an `evening`. In summer, when the sun sets later than the evening begins, it changes
  nothing. The day phase stays what it is. On for a new home, off for settings from before 1.2, so that nobody's light changes with an update.

The mode changes the curve, not only the times:

| Mode | Light |
|---|---|
| `holiday` | the times of a day off, every day |
| `guests` | `active` at most 60 %, `night` at least 10 %, so visitors find their way and nobody is dazzled |
| `party` | `winddown`, `night` and `early` have the goal of `evening`, until the party ends |
| `away` | no light by itself, except what "Looks lived in" switches |

`away` comes first, then `party`, then `guests`.

## 2 House mode

`away` comes before `holiday`, `holiday` before `normal`. Party is independent of it. `guests` and `away` never go together: `away` ends it, and while
`away` is on it can't be switched on. Otherwise watching over the house and looking lived in would run with people inside. A mode that is switched
off in the settings has no switch. All of it survives a restart.

## 3 Hold

What people set by hand wins over the automatic, room by room, until it ends: after an hour, when `night` begins, or when
the first phase of the morning begins. "Until the night" said during the night means until the morning. `away` and `danger`
ignore a hold. A hold survives a restart and ends on time even if Home Assistant was off at that moment.

There are three kinds. One is asked for: "Pause" on the page of a room, or `tars.hold`. The other comes by itself when
somebody uses a lamp at the wall, in an app or by voice (`features/by_hand.py`). What an automation does is not by hand,
unless all it does is pass on a press of a button. A lamp that has power again and shines by itself counts as by hand or as nobody, as chosen in
`house.power`, see "Power again" in [features.md](features.md).

The third lasts as long as something else is on (`layers/whiles.py`): `tars.hold` with `while`, or `gives: hold` of an extra. It ends with
that, or when that has not been reachable for a minute, so a short gap ends nothing. Going on with a tap ends it too. What an extra asks for only begins again after it was off once.

A room mode is no hold. While one is on, the room belongs to it (`HoldLayer.taken`), and only the mode switches there.

## 4 Automatic

The only way in which TARS switches something by itself: `async_switch(lamps, on, data, reason)`. Before that it checks:

1. TARS has been started, and the person finished setting it up
2. the lamp is in a room, not hidden and not kept by another automation (see [takeover.md](takeover.md))
3. no hold in this room

It remembers for each lamp what it did last and why, so the interface can answer "Why is this light on?". It also knows
its own echo: lamps answer late, round what they were told, and glide. So for every change of a lamp it can say who it
was: TARS, its echo, a hand, or another automation.

- Nothing goes on or off with a jerk: one second up, three seconds down, unless a feature says otherwise.
- `async_together` lets one message to a Hue Bridge switch several lamps. The same checks, the same memory, only the way is another one.
- `async_adjust` only changes lamps that are on, for light that follows the day. `async_end` switches off a device that is
  no lamp, and only the timer uses it.

## 5 Messages

| Level | Phone | Quiet hours |
|---|---|---|
| `danger` | loud, even when muted | ignored |
| `urgent` | with sound, breaks through focus where the phone allows it | ignored |
| `normal` | with sound | silent |
| `quiet` | none, only in TARS | |

Each person decides which levels reach them. `danger` always goes to somebody: if nobody chose it, to everybody with a
phone. A message with the same `tag` replaces the one before. If a phone can't be reached, the others still get it, and
TARS shows what went wrong.

## 6 Status

The first that applies: danger, devices that must not fail, urgent messages, a hold, a mode, lights that are on, all quiet.

## Settings

- One document for assistant, settings page and AI, described in `settings.py` and `frontend/src/core/model.ts`. A test
  keeps both the same.
- Every change is checked, saved in Home Assistant at once and gets a number (`revision`). Whoever saves names the
  revision they started from. If it is no longer the current one, nothing is overwritten.
- The last 20 states stay available for undo.
- Rooms in TARS are its own. Areas in Home Assistant are read, never changed.
- The cameras (`camera`) have a page of their own as well: which ones film and when, sound, who may see it, how long recordings stay.
- The cover picture of the home page (`look`) is a choice for the whole home, see [home.md](home.md).
- Room modes (`roomModes`) have a section of their own as well. Switching one on is no change of the settings.
- [Extras](extras.md) are not part of this document. What people set for them lies in a store of its own (`extras/shelf.py`), so neither an undo nor a
  proposal of an AI ever reaches it.
- Light moments (`choreo` in the settings) have a section of their own with their editor, next to rooms, devices and the
  day. It appears once the feature is switched on. How they work is in [moments.md](moments.md).

## The start page

TARS is meant to be the only page people need. After the start, the last page of the setup asks "Should TARS be your start page?", and whoever did not
answer finds the same question once on the overview. `start_page.py` does what the answer says:

- **Yes:** Home Assistant opens with TARS on every device (`default_panel` of the whole home), and the "Overview" of Home Assistant and whatever was
  the start page before disappear from the sidebar. It is the setting Home Assistant has itself, so changing it there is fine too: as soon as Home
  Assistant no longer opens with TARS, what TARS had hidden or put aside comes back by itself, and what was chosen there stays. Was it changed while
  TARS was not running, this happens at the next start.
- **The bar on the left** folds in to its icons, so that the home has the room (`core/sidebar.ts`). Home Assistant remembers the bar on each device,
  so TARS does this once on each device, whoever comes, the first time somebody opens it there who has TARS as start page. Whoever unfolds it again
  keeps it that way. Once TARS is no longer the start page, for everybody or for the person for whom the bar was folded, it gets as wide as it was the
  next time TARS is opened there, unless somebody has changed it since.
- **The way back** is in the settings of TARS under "Start page", at any time, with a picture of both. What was there before comes back exactly as it was. Nothing
  is ever deleted.
- Whoever has picked a page of their own keeps it, except the person who says yes.
- When TARS is removed or switched off, it takes all of this back by itself. Nobody is left with a page that does not exist.

## Safety

- Every command that changes or reads settings requires an administrator. The check is on the server, not in the interface.
- Whether Home Assistant opens with TARS is the answer of an administrator (`tars/start_page`), never of an AI.
- The home (`tars/home`) is for everybody who is signed in, but only shows devices they may see in Home Assistant, and
  never settings, people or other automations.
- Files of the interface can be loaded without signing in, as with every integration. They never contain anything about
  the home. That only comes over the signed-in connection.
- An AI can propose every setting, those about people, guests and cameras only if an administrator has allowed it. Only a person can accept a proposal, start TARS or replace an automation.
- The key for a paired Hue Bridge lies in a file of its own in `.storage`. It is in no setting, export, answer or log, and
  only goes to the bridge that showed the same certificate as while pairing.
- Recordings of the cameras are only for administrators and the people they have chosen, checked on the server for every single request. Nobody else learns that there are any,
  also not through the media of Home Assistant. See [cameras.md](cameras.md).
- Names, messages and settings are never written to the log.
