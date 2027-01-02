# Build on TARS

There are three ways. A room that should be different for a while needs no code: [room modes](features.md#room-modes). Something to see and to
tap is an [extra](extras.md). And your own automations can use what TARS knows. These names stay as they are:

| What | Names |
|---|---|
| Time of day, mode, what matters now | `sensor.tars_day_phase`, `sensor.tars_house_mode`, `sensor.tars_status` |
| The light of this moment | `sensor.tars_light_level`, `sensor.tars_light_warmth` |
| The night, or the day, before its time | `button.tars_night_now`, `button.tars_up_now` |
| A guest is asleep | `binary_sensor.tars_guests_resting`, with guest access |
| Modes your home uses | `switch.tars_holiday`, `switch.tars_away`, `switch.tars_guests`, `switch.tars_party` |
| Actions | `tars.light`, `tars.notify`, `tars.hold`, `tars.release`, `tars.play`, `tars.record`, `tars.day` (`to`: `night`, `up` or `plan`, and `keep_lights`: the night begins, and what is on stays on until its usual time), and `tars.home`, which answers with rooms, lamps and pauses |
| Your room modes | `switch.tars_…` for each |
| Light moments that start with a tap, and scenes saved in TARS | a scene `scene.tars_…` for each |
| TARS has switched something | the event `tars_switched` |
| A switch-off timer was set or has ended | the event `tars_timer` with `entity_id` and `what`: `set`, `ended`, `cancelled` or `failed` |
| Somebody has pressed a button of your message | the event `tars_pressed` |

An example: a message in the evening, but only on an ordinary day.

```yaml
alias: Remember the bin
triggers:
  - trigger: state
    entity_id: sensor.tars_day_phase
    to: winddown
conditions:
  - condition: state
    entity_id: sensor.tars_house_mode
    state: normal
actions:
  - action: tars.notify
    data:
      level: normal
      message: The bin goes out tonight
      tag: bin
```

A message with a button, and what happens when somebody presses it. It works on the phone and in TARS, and only once:

```yaml
alias: The washing is done
triggers:
  - trigger: state
    entity_id: sensor.washing_machine
    to: done
actions:
  - action: tars.notify
    data:
      level: normal
      message: The washing is done
      tag: washing
      open: /tars/room/bathroom
      buttons:
        - { id: later, title: Remind me in an hour }
  - wait_for_trigger:
      - trigger: event
        event_type: tars_pressed
        event_data: { tag: washing, button: later }
    timeout: "06:00:00"
    continue_on_timeout: false
  - delay: "01:00:00"
  - action: tars.notify
    data: { level: normal, message: The washing is still in the machine, tag: washing }
```

The switch at the bed begins the night in the whole home:

```yaml
alias: Good night
triggers:
  - trigger: state
    entity_id: event.bed_switch_button
actions:
  - action: tars.day
    data: { to: night }
```

TARS leaves a room alone as long as the television is on:

```yaml
action: tars.hold
data: { room: living_room, while: media_player.living_tv }
```

Light through TARS, so that "Why is this light on?" has an answer, and nothing happens to a lamp somebody has set by hand:

```yaml
action: tars.light
data: { room: kitchen, level: 60, kelvin: 2700, seconds: 3 }
```

## Where it is kept

An update only replaces the folder `custom_components/tars`. What people have made is somewhere else, and is part of every backup of Home Assistant:

| What | Where in the configuration folder |
|---|---|
| All settings, with the last steps for undo | `.storage/tars.settings` |
| Saved scenes, and the order of all scenes | `.storage/tars.scenes` |
| What TARS remembers: pauses, timers, whose light it is | `.storage/tars.state` |
| Guests, cameras, the Hue Bridge, whether an extra is on | `.storage/tars.guests`, `tars.cameras`, `tars.hue`, `tars.extras` |
| Your own extras | `tars_extras/` |

Don't change the files in `.storage` by hand or with an AI: Home Assistant overwrites them while it runs, and a mistake in there keeps TARS from starting. The page for it is **TARS settings**, and an AI goes
[through the proposal](ai.md). `tests/tars/test_published.py` watches that the settings of every version ever published can be read without losing a word. Removing the TARS integration deletes its files in `.storage`, an update never does.

## Read on

- [Extras](extras.md): parts of your own in TARS

- [How TARS is built](architecture.md): the six layers, the names, what each action takes
- [What it does by itself](features.md)
- [Light moments](moments.md)
- [Secure guest access](guests.md)
- [Taking over automations](takeover.md)
- [The way with an AI](ai.md)
- [The interface](home.md) and [how TARS speaks](voice.md)
- [The test environment](../dev/README.md): an invented home, so that you don't have to touch your own
