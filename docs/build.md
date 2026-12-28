# Build on TARS

Your own automations can use what TARS knows. These names stay as they are:

| What | Names |
|---|---|
| Time of day, mode, what matters now | `sensor.tars_day_phase`, `sensor.tars_house_mode`, `sensor.tars_status` |
| The light of this moment | `sensor.tars_light_level`, `sensor.tars_light_warmth` |
| Modes your home uses | `switch.tars_holiday`, `switch.tars_away`, `switch.tars_guests`, `switch.tars_party` |
| Actions | `tars.notify`, `tars.hold`, `tars.release`, `tars.play`, `tars.record` |
| Light moments that start with a tap | a scene `scene.tars_…` for each |
| TARS has switched something | the event `tars_switched` |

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

## Read on

- [How TARS is built](architecture.md): the six layers, the names, what each action takes
- [What it does by itself](features.md)
- [Light moments](moments.md)
- [Secure guest access](guests.md)
- [Taking over automations](takeover.md)
- [The way with an AI](ai.md)
- [The interface](home.md) and [how TARS speaks](voice.md)
- [The test environment](../dev/README.md): an invented home, so that you don't have to touch your own
