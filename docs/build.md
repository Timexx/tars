# Build on TARS

There are three ways. A room that should be different for a while needs no code: [room modes](features.md#room-modes). Something to see and to
tap is an [extra](extras.md). And your own automations can use what TARS knows. These names stay as they are:

| What | Names |
|---|---|
| Time of day, mode, what matters now | `sensor.tars_day_phase`, `sensor.tars_house_mode`, `sensor.tars_status` |
| The light of this moment | `sensor.tars_light_level`, `sensor.tars_light_warmth` |
| Modes your home uses | `switch.tars_holiday`, `switch.tars_away`, `switch.tars_guests`, `switch.tars_party` |
| Actions | `tars.light`, `tars.notify`, `tars.hold`, `tars.release`, `tars.play`, `tars.record`, and `tars.home`, which answers with rooms, lamps and pauses |
| Your room modes | `switch.tars_…` for each |
| Light moments that start with a tap | a scene `scene.tars_…` for each |
| TARS has switched something | the event `tars_switched` |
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
