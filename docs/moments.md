# Light moments

"Lamps come on as in the theatre": not all at once, but one group after the other, each with its own light. In the code they
are called `choreo`, people read "Light moments" / "Lichtmomente". Built on [features.md](features.md), all of its rules apply.

A moment belongs to a room and is one of two kinds:

| `plays` | When | Goes off |
|---|---|---|
| `room` | whenever the light of the room goes on as a whole: the switch of the room in TARS, light on motion, `tars.play` with a room. At most one per room | with its own way off, or by itself the way back |
| `button` | when somebody asks for it: a tap in the room, its scene in Home Assistant, a voice, `tars.play` | not by itself. The switch of the room, or "Undo" |

Without Hue everything works. With a paired bridge lamps that start together really start together, see "The bridge".

## The data

`settings.options.choreo.moments`, types in `core/model.ts`, checked in `settings.py`, worked out in `core/moment.ts` and
`features/moments.py`. Both calculate the same, `tests/shared/moments.json` holds them to it. Times are milliseconds.

```ts
interface Moment {
  id: string; name: string; icon: string; room: string; plays: "room" | "button";
  tracks: { id: string; name: string; lamps: string[] }[];   // lamps that move together. A lamp is in one of them at most
  on: Step[];
  off?: Step[];                                               // only for "room". Missing: the way back, by itself
  looks: { all: Record<string, Goal> } & Partial<Record<Phase, Record<string, Goal>>>;
}
interface Step { id: string; track: string; at: number; len: number; to: "look" | "off" | Goal; stay?: true }
type Goal = { off: true } | { day: number; kelvin?: number; rgb?: Rgb } | { bri: number; kelvin?: number; rgb?: Rgb };
```

- **A goal** says how a lamp looks when a step is done. `day`: as many percent of the brightness the light of the day has now, in its
  warmth unless a colour is named. `bri`: exactly this bright, in this colour. Without a colour the lamp keeps the one it has.
- **Looks.** `all` always holds. A time of day only names the lamps that are different then. A lamp that is named nowhere has `{ day: 100 }`.
  So one moment fits the whole day, and "at night only the lamps below" is one exception.
- **Steps** of a track follow each other. A step takes its lamps from wherever they are to its goal. If the next one begins earlier, it goes on
  from there.
- **Only for who stays** (`stay`, only on the way on of a `room` moment): by then TARS looks whether somebody is still there, with 10 seconds to spare. If not, the step is left out,
  and begins anew when somebody is back before the light has gone off. Without a sensor somebody always counts as there. The editor offers it from 10 seconds on, before that it means nothing.
  Such a step is never part of a message to the Hue Bridge.
- **The way back:** the group that came last goes first. All starts within one second, each fade 1.5 seconds.
- Lamps that are gone, hidden or without a room are left out. In a `room` moment also those that are in another room by now.

**The picture.** The editor and the ideas show the lamps of the room where they are. TARS guesses that from their names ("ceiling", "worktop",
"left"), and people move them in the picture. The place is part of the lamp, `settings.devices[id].at`, in percent from the left and from above, so it holds
for every moment. It also decides what "below" and "above" is in a proposal. Nobody has to do it, and no AI is needed for it.

`resolve(moment, on, phase, light)` turns that into **cues**: `{ lamp, at, len, on, level?, kelvin?, rgb? }`, in the order in which they begin.
`value(cues, lamp, t, before)` says how a lamp looks at a point in time, for the picture in the editor and for long fades.

## How it plays

`features/choreo.py`. Through layer 4, like everything else.

- **Who asked?** A person (tap, scene, voice, a wall button that an automation passes on) or TARS (light on motion) or an automation.
  - A person: a hold doesn't matter. The room counts as used by hand afterwards, just as if every lamp had been switched one by one: held if it
    is lit, and dark until everybody has left if it was switched off. History shows the person.
  - Light on motion: the reason stays `motion`, with the lamps it would have switched. A hold counts.
  - An automation: the reason is `choreo`, a hold counts, nothing is held.
- **Lamps with `day`** go on with the light of the day afterwards, with their share of it. A colour of their own stays.
- **With the time of day.** When a new one begins while the moment of a room stands, its lamps go to the look of the new one within 60 seconds. Not one that somebody has started with a tap,
  and not in a room that is held.
- **Whoever touches a lamp has it.** A lamp that somebody else changes leaves the moment, the others go on. The same if another part of TARS switches it.
- **Whoever switches off all that has come on so far wants it dark.** Then nothing comes on minutes later, whether it was a switch on the wall, a group
  or another app.
- **A light the way off leaves on**, such as a night light, lights nobody. Light on motion counts the room as dark, so whoever comes in gets the moment
  again, and it does not switch that lamp off either. As soon as somebody changes it, it is a lamp like any other.
- **One lamp, one moment:** a new moment takes the lamps it needs from one that is still running. The same moment again begins anew.
- **Long fades** (more than 60 seconds) are cut into pieces of at most 60 seconds, so that a hand is noticed and a restart does no harm.
- **After a restart** a moment that takes longer than a minute goes on where it would be now. If its time is over, only what should have gone
  off goes off, if it is still as TARS left it.
- Settings change in the middle: it goes on as it began. Feature switched off, moment or room gone: it stops where it is.
- **It stands** until somebody changes one of its lamps or the last one goes off. That long the interface shows it as chosen.
- `away`: only when a person asks.
- A room without a moment: `tars.play` with the room switches all its lamps on with the light of the day, or off.

### Layer 4

`async_switch(..., by=Context | None, share=100, own=False)`: `by` is the context of the person behind it, `share` the share of the light of the day that goes
with `follow`, `own` keeps the colour. `async_together(goals, reason, how, ...)` is for the bridge: the same checks, the same memory and the same event, but
`how()` does the switching. If it fails, nothing has been switched and nothing is remembered.

## The bridge

`hue.py`. Home Assistant tells a Hue Bridge one lamp after the other, about eight a second. A scene is one message for all of them. So TARS
keeps scenes of its own on the bridge, if the person has paired it.

- **Pairing** happens with the button on the bridge and gives TARS a key of its own. Only bridges that are connected to Home Assistant, only version 2.
  The key lies in `.storage/tars.hue`, never in the settings, never in the interface, a log or an export. TARS remembers the certificate the bridge
  showed while pairing and speaks to no other one after that.
- **What gets a scene:** cues of one moment that begin within 400 ms, for at least three lamps of one bridge, with a fade of at most a minute. One zone for each set
  of lamps, one scene for each look: every time of day that looks different, and off. A start that is later than the first of them becomes part of
  the fade. For lamps with `day` the scene holds the goal of that time of day. If the light is still on its way there, `follow` corrects it afterwards.
- At most 20 zones and 80 scenes per bridge, the rest goes the normal way. Written five seconds after the last change of the settings, slowly, and only what is
  different. The bridge stores them in the lamps, that takes a moment and must not happen while light is needed.
- **Playing:** only if every lamp of the scene may be switched, can be reached and is part of this run. Otherwise, and whenever the bridge doesn't answer within a
  second, the lamps go the normal way. Nobody notices anything except the order.
- Zones are called "TARS" and the room, scenes like the moment. TARS never touches others, shows its own nowhere as groups or scenes, and removes them when the pairing is undone or
  TARS is removed.

## What the interface gets

`tars/home`, only for lamps this person may see:

```ts
/** light moments, those of a room first. `on`, `off`: when each lamp begins, in milliseconds */
moments: {
  id: string; name: string; icon: string; room: string; plays: "room" | "button";
  on: Record<string, number>; off?: Record<string, number>;
  /** it stands: nobody has changed anything since */
  now?: boolean;
  /** one that takes longer than ten seconds is running, until then */
  until?: string;
}[]
```

| Command | Who |
|---|---|
| `tars/home/moment` `{moment}` or `{room, on}` | may control at least one of the lamps. Only those are switched |
| `tars/moment/try` `{moment, on, from}` | administrators. Plays what is in the editor right now, without saving it. `from`: begins in the middle |
| `tars/moment/back` | administrators. The lamps as they were before the first try |
| `tars/moment/look` `{lamps}` | administrators. How they look right now, as goals |
| `tars/hue/pair`, `tars/hue/unpair` | administrators |

For Home Assistant: the action `tars.play` with `moment` (name or id) or `room`, and `on`. Every `button` moment is a scene, `scene.tars_…`, for dashboards, voice and
HomeKit.
