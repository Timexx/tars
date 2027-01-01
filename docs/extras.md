# Extras: parts of your own

An extra is something you add to TARS yourself: a card, a window of its own, a sentence on the home page, an entry under
"Coming up". It lies in a folder outside of TARS, so **no update ever changes it**. It gets everything TARS and Home
Assistant know, and it can do everything you can do.

If all you want is another light in a room for a while, such as for a bath or a party, you need no extra: there are
[room modes](features.md#room-modes) for that, without a line of code.

## In five minutes

1. In TARS: **TARS settings, Extras, Build one yourself**. There is a template to download, and a text for your AI.
2. Put the folder into `/config/tars_extras/`.
3. TARS finds it by itself. The settings show what it reads and what it does, and you switch it on.

Three to look at are in [`docs/examples`](examples): `my_extra` is the template, `bin_day` gives TARS an entry under "Coming up",
`plant_watch` has a window of its own and a look back.

## The folder

```
/config/tars_extras/bin_day/
  extra.yaml      what it is, what it needs, what it gives to TARS
  main.js         what people see. May be missing, then it only gives something to TARS
  picture.webp    a picture for the settings, if you like (also .png, .jpg)
  *.js, *.json …  more files, loaded when you ask for them
  preview.js      only for looking at it without Home Assistant, see below
```

The name of the folder is its id: small letters, digits and underscores, beginning with a letter. TARS never writes into this folder and never deletes it.

## extra.yaml

```yaml
api: 1                                        # this version of the promise
name: { en: Bin day, de: Müllabfuhr }         # or simply one text
about: { en: Reminds you the evening before, de: Erinnert am Abend vorher }
icon: mdi:trash-can-outline
by: Sam
version: 1.0.0

settings:                                     # TARS makes the page with the settings out of this
  pickup: { type: entity, domain: sensor, name: Next pickup }
  hour: { type: time, name: Remind at, default: "19:00" }

places:                                       # where it can be
  overview: { size: card }
  dialog: {}

gives:                                        # worked out by Home Assistant, also while nobody looks
  next: { at: $hour, text: Put the bins out }

reads: [The pickup calendar of the city]      # in your words, for the page that asks before switching on
does: [Sends a message in the evening]
```

Every text may be one text or one for each language. Whatever people see should be there in German and English.

### `settings`

Each one has a `type` and a `name`, if you like `about` (a sentence below it), `default`, and `optional: true`. As long as one that is not
optional has no value, the extra is not loaded, and administrators are told what is missing. A `room` and `lamps` have no `default`, and an `entity`
should only have one if it is surely there, such as in an integration that brings its extra along.

| `type` | What people choose | What you get |
|---|---|---|
| `entity` | something from Home Assistant, narrowed by `domain` and `device_class`. `many: true`: several | its id, or a list |
| `room` | a room. `many: true`: several | its id, or a list |
| `lamps` | lamps | a list of ids |
| `time` | a time | `"19:00"` |
| `number` | a number, with `min`, `max`, `step`, `unit` | a number |
| `text` | a text | a text |
| `toggle` | on or off | `true`, `false` |
| `choice` | one of `options: [{ value: …, name: … }]` | its value |

### `places`

| Place | Where | Options |
|---|---|---|
| `overview`, `climate`, `tech` | on these pages | `size`: `card` (several side by side) or `wide` (all of the width) |
| `room` | on the page of a room | `size`, and `rooms: $setting` for only the rooms chosen there |
| `dialog` | a window of its own, at `/tars/extra/<id>` | `wide: true`: with a second half beside it |

People can switch each place off. If there are several extras on a page, they also choose the **order** by dragging, with what TARS shows there
as the fixed point. An extra can't choose its order itself.

### `gives`

| | What TARS does with it |
|---|---|
| `status: { when, text, level }` | a sentence on the home page and in `sensor.tars_status`. With `level: urgent` it is the big one |
| `next: { at, text, when }` | an entry under "Coming up", if it is within a day |
| `hold: { room, while }` | TARS leaves the room alone as long as `while` is true |
| `warn: { when, text }` | a note on the page "Technology" |

Each may also be a list of up to five. Every value is a text, a [template](https://www.home-assistant.io/docs/configuration/templating/) of Home Assistant, or short: `$pickup` is the
state of what was chosen there (or the value of a setting that is no entity), `$pickup.start_time` is one of its attributes. In a template the settings are there by
their name: `{{ states(pickup) }}`, `{{ hour }}`.

`at` is a date with a time, seconds since 1970, or only a time, which means today.

## main.js

A module that exports one function. It gets the kit and answers with a part for each place. TARS calls a part again whenever something in it has changed, and hands it `x`.

```js
export default ({ html, css, ui }) => ({
  styles: css`.big { font-size: 44px; }`,
  overview: (x) => ui.card({ icon: "mdi:flower-outline", title: x.state(x.settings.sensor), press: () => x.open() }),
  dialog: {
    title: (x) => "Plant",
    body: (x) => html`<p class="big">${x.state(x.settings.sensor)}</p>`,
    side: (x) => html`…`,                     // the second half, with `wide: true`
  },
  start(x) { const end = x.listen("my_event", () => x.draw()); return end; },   // once, while TARS is open
});
```

- A part that returns `nothing` takes no room.
- `dialog` may also be one function. The title is then the name of the extra.
- Your styles only hold for your extra, and those of TARS never touch your classes: call them what you like, only not `tars-…`. Buttons, headings and lists begin without a look of their own. For buttons, cards and lines like those of TARS take `ui`. Its colours stay: `var(--text)`, `var(--dim)`, `var(--line)`, `var(--card)`, `var(--row)`, `var(--sheet)` (the window), `var(--warm)` (on), `var(--green)` (good), `var(--amber)` (look at it), `var(--red)`, `var(--blue)`, and the two ways in which things move: `var(--out)`, `var(--spring)`.
- What you remember in variables of your module is the same in all of its parts. `x.draw()` draws all of them again.
- To get hold of an element, for a canvas or to measure it: `<canvas ${ref(mount)}>`. `mount(element)` is called when it is there, and `mount()` when it is gone. Hand over the same function each time, not a new one.
- `data-slide` on an element: dragging in it is yours and doesn't pull the window away.
- More files: `import("./plan.js")` or `new URL("./map.webp", import.meta.url)`. Never with an absolute address. An extra may hold scripts, styles, pictures,
  fonts, sound, video, JSON and 3D models (`.glb`, `.gltf`).
- Libraries: put them into the folder. Nothing is loaded from elsewhere, so it also works without the internet.

### The kit

| | |
|---|---|
| `html`, `svg`, `css`, `nothing`, `repeat`, `ref` | from [Lit](https://lit.dev) |
| `icon("mdi:…", size)` | an icon |
| `ui.card({ icon, title, sub, on, press, button: { text, icon, press } })` | a card like those of TARS |
| `ui.box(content, { press, label })` | an empty card, for whatever you draw in it. With `press` the whole card is a button, `label` is what it says to people who can't see it |
| `ui.button({ text, icon, press, main, off })` | a button. With `href` instead of `press` it opens another page beside TARS |
| `ui.choice({ title, options: [{ value, name }], value, press })` | one of a few, side by side. `press(value)` |
| `ui.tag(text, how)` | a word or two about how it is. `how`: `"good"`, `"look"` or nothing |
| `ui.toggle({ icon, title, sub, on, press })` | a line with a switch |
| `ui.section(title, content)` | a small heading with something below it |

### What `x` knows

| | |
|---|---|
| `x.home` | the home as TARS sees it: `name`, `phase`, `light`, `modes`, `floors`, `rooms`, `devices`, `moments`, `roomModes`, `why` |
| `x.states`, `x.state(id)` | everything from Home Assistant that this person may see. `state` is `""` for what isn't there |
| `x.settings` | what people have set |
| `x.room` | the room in which it is drawn, else `null` |
| `x.user`, `x.language`, `x.now`, `x.wide` | who looks (`name`, `admin`), in which language, when, and whether there is much room |
| `x.path` | what was asked for when the window was opened, else `""`. `/tars/extra/<id>/friday` gives `"friday"` |
| `x.time(when)` | a time as people read it, in the time zone of the home |
| `await x.history(ids, hours)` | what was: for each id a list of `{ at, state }` |
| `await x.history(ids, hours, { every: "hour" })` | the same for weeks and months, for what is measured: the mean of each hour (or `"day"`), with `low` and `high` |
| `x.listen(event, fn)`, `x.subscribe(message, fn)` | events, and answers that go on. They end by themselves |
| `await x.ask(message)` | any question to Home Assistant over its connection |

### What `x` can do

| | |
|---|---|
| `x.light(lamps, { on, level, kelvin, rgb, seconds })` | switches through TARS, so that "Why is this light on?" has an answer |
| `x.hold(room, { until })`, `x.hold(room, { while: entity })`, `x.release(room)` | TARS leaves a room alone, and is back |
| `x.play(moment)`, `x.mode(name, on)` | a light moment, a mode of the home or of a room |
| `x.notify({ level, message, title, people, tag, open, buttons })` | a message, see [build.md](build.md) |
| `x.call("light.turn_on", data)` | any action of Home Assistant |
| `x.memory.get(key)`, `await x.memory.set(key, value)` | remembers something, the same on every device. 64 KB at most, no secrets |
| `x.open()`, `x.open("friday")`, `x.close()`, `x.go("room/kitchen")` | its window, its window at a certain place, a page of TARS |
| `x.told(text, undo)` | a short word at the bottom, with "Undo" if you hand it a function |
| `x.draw()` | draw all of its parts again, after something TARS can't know about |
| `x.log(…)` | writes a line for whoever repairs it |

## Look at it without Home Assistant

The preview of TARS shows an invented home, without Home Assistant around it. It can take your extras along, so that you see them on every size of screen while you build:

```bash
cd frontend && npm ci
TARS_EXTRAS=/where/your/extras/are npm run preview:dev
```

Then open `http://127.0.0.1:5199/?home=house&extras=own`. After each change of a file the page loads itself again. What your extra reads, the invented home doesn't have. So a file `preview.js` beside `main.js`, which TARS itself never loads, can say it:

```js
export const settings = { sensor: "sensor.plant" };
export const states = { "sensor.plant": { state: "24", attributes: { unit_of_measurement: "%" } } };
export const history = (id, from, to) => [{ at: from, state: "40" }, { at: to, state: "24" }];   // for x.history
```

## When something goes wrong

A mistake never stops TARS. Instead of the extra there is a calm card, and after three mistakes within a minute it rests until somebody loads it again.

Administrators tap on this card, or open **TARS settings, Extras** and the extra. There it says what went wrong: when, where (the place, or the action that was
refused), in which file and line, and the way there. Mistakes on a press, in a timer and in a promise are in the list as well, and everything from
`x.log`. **Copy for your AI** takes all of it along. The list belongs to this device and begins anew when the page is loaded.

A mistake in `extra.yaml` is found before it is switched on, and names the line to look at. After a change, load the page again
(or tap **Load again**): TARS reads the folder each time TARS or the page "Extras" is opened. No restart is needed.

If an extra is ever in the way: `/tars?extras=off` opens TARS without any.

## What you can rely on

1. **An extra can't stop TARS.** Each call is guarded.
2. **Nothing without a yes.** A new extra is only named. Nothing of it runs before an administrator has switched it on. No link and no AI can do that.
3. **Home Assistant checks the rights.** An extra can never do more than the person who looks at it. Whoever may only look can't switch anything with it either.
4. **Never for guests.** The page for guests knows no extras, and they are in no report and in nothing an AI gets to read.
5. **Files only for those who are signed in.** Every address belongs to one sign-in and is checked each time. After signing out it leads nowhere.
   Still, put no passwords into the folder: everybody in your home who is signed in could read them.
6. **`api: 1` stays.** Names in here are never changed, there are only more. Should there be an `api: 2` one day, `api: 1` goes on. If an extra needs a newer TARS, TARS says so.

What an extra **is** allowed to do is everything you are allowed to do. Only switch on what you have built yourself or whose author you trust.

## Together with Python

An integration of your own can bring its extra along. People still switch it on themselves.

```python
from custom_components.tars import async_register_extra

async_register_extra(hass, DOMAIN, Path(__file__).parent / "tars")
```

The folder is the same as above, its id is the domain. Put `"after_dependencies": ["tars"]` into your manifest, and catch `ImportError` if your integration should also work without TARS.

## Later

A place `stage` is reserved for a picture of a room in the editor for light moments, for example in 3D. It isn't there yet.
