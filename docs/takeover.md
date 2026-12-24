# Taking over from what already switches the light

Most homes that install TARS already have automations. If both switch the same lamp, the light flickers, goes off
while somebody is reading, or comes back on at night. TARS finds what is in the way, explains it in plain words and
replaces it, one by one, only with a yes from the person.

This is the most delicate part of TARS. A mistake here means a dark hallway, or an alarm that no longer works.

## Rules that are never broken

1. **Nothing is switched off without a yes for exactly this one.** No "all", no preselected choice. "Keep" is the default.
2. **Nothing is deleted or rewritten.** TARS only switches off. The automation stays where it is, unchanged.
3. **When in doubt, hands off.** If TARS can't tell what something does, it says so and keeps away from those lamps.
4. **Safety stays on.** Anything that reacts to smoke, water, gas, a break-in or a panic button can't be switched off here.
5. **By hand stays by hand.** Wall switches, remotes and buttons are how people use their home. They are not in the way.
6. **Never two at once, never none.** The old one goes off, that is checked, then TARS takes over. If TARS can't, the old one comes back.
7. **Always a way back.** One tap per automation, one for all, and by itself when TARS is removed.
8. **TARS never runs something to find out what it does.** It only reads.

"No mistakes" can't be promised for every home. Rule 3 is what makes mistakes harmless: not recognising something costs
convenience, never control.

## Where to look

| Source | How it is read | Can TARS switch it off? |
|---|---|---|
| Automations from the interface and YAML | configuration in Home Assistant | yes |
| Automations from blueprints | configuration after the inputs are filled in | yes |
| Scripts | configuration, followed from whoever calls them | no, only the caller. Voice, dashboards and buttons may need the script |
| Automations of the Hue app | switches that the Hue integration provides | yes, through that switch |
| Adaptive lighting, Flux and similar | their switches, recognised by integration | yes, through that switch |
| Schedules, timers and helpers | only as triggers of the above | no need |
| Packages | same as YAML | yes |
| Direct links between a switch and a lamp (Hue, Zigbee) | not visible | no need, these are by hand |
| Node-RED, AppDaemon, voice routines, other hubs | not visible, only what they do | no. TARS shows that something else switches |

## Two independent looks

**1. What is written.** TARS walks through the whole configuration: triggers, conditions and every branch of the actions,
including `choose`, `if`, `repeat`, `parallel`, waits and called scripts (with a stop for circles). For each step it works
out which lamps are meant:

- entity, device, area, floor, label, `all`, light groups, Hue rooms and zones, scenes, sockets with a lamp
- on, off, toggle, brightness, colour, scenes, `homeassistant.turn_on`, device actions, `light.*`, `switch.*`, `scene.*`, `hue.*`
- steps that are disabled don't count. A disabled automation is listed as "already off"
- a template is **not** evaluated. Entity names inside it are a hint, never proof

**2. What really happened.** Every change in Home Assistant carries its origin. From the last ten days of history and from
then on live, TARS sees which automation changed which lamp, even with templates. It also sees changes that belong to
nobody it knows: "Something else switches this lamp, mostly around 22:00." TARS signs its own changes (event `tars_switched`),
so it never takes itself for a stranger. If history is missing or incomplete, nothing is concluded from it.

| Written | Happened | Result |
|---|---|---|
| lamp is named | same lamp | **certain** |
| lamp is named | never ran in ten days | **certain**, with "hasn't run lately" |
| lamp is named | another lamp too | **unsure**, with both lamps: it does more than TARS understands |
| only a hint, or a template | lamp was switched by it | **certain** for this lamp, others stay open |
| only a hint, or a template | nothing | **unsure**: TARS asks |
| nothing | unknown origin | **something else**: TARS names lamp and time |

## What is it for?

Checked in this order, the first match counts:

| # | Kind | Recognised by | What TARS offers |
|---|---|---|---|
| 1 | **Safety** | trigger or condition with smoke, gas, water (meters too), carbon monoxide, tamper, alarm panel, siren, lock; action on siren, lock or alarm | nothing. "Stays on." |
| 2 | **By hand** | every trigger is a button, remote, switch, dimmer, voice or dashboard | nothing. "Stays as it is. What you switch by hand always comes first." |
| 3 | **Does more** | every lamp is certain, and besides light it moves a cover, sends a message, heats, plays music … | keep, or switch off after a second question that names everything that would stop |
| 4 | **In the way** | only light, and every lamp is certain | TARS takes over, with the function that does the same |
| 5 | **Partly by hand** | every lamp is certain, buttons and automatic triggers in one | like 3. The second question names the buttons |
| 6 | **Unsure** | anything else | keep, or look at it together: the person names the lamps, TARS leaves them alone. Switching off only after a second question that says TARS can't read everything and names what else would stop |

"The function that does the same" is a comparison, not a guess: same room, same lamps, same kind of trigger.

| Old automation | TARS |
|---|---|
| motion turns light on, off after a while | light by motion, same room, with the same time until it goes off |
| light at sunset or at a fixed time | evening light, the same lamps, at sunset or when the evening begins |
| off at a fixed time, all off | evening light, the same lamps, off when the night begins |
| on in the evening and off at night, in one | evening and night. Both have to be part of the day |
| any of these, but only on some days of the week | no match. TARS has every evening, not only some |
| slowly brighter in the morning | waking light |
| on and off at random while away | looks lived in |
| warmer and dimmer in the evening, such as Adaptive Lighting | light follows the day, the same lamps |
| on when somebody comes home | not part of TARS. Better kept |

If TARS has no match, it says so and recommends to keep it. Whoever switches it off anyway is asked a second time, with
the sentence that nobody does this any more. The same goes for a time of the day that was left out.

If the person later switches off the part of TARS that took over, the old automation counts as needed again: before the
start it simply stays on, afterwards TARS offers to switch it on again.

## What is there becomes the suggestion

What a home already does fits better than any default. TARS reads the values and puts them on the matching page, with
the source beside them: "Taken from your 'Good night'". Everything can be changed as usual, and the note then disappears.

| Found | Suggested on |
|---|---|
| areas, floors, Hue rooms and zones, light groups | Rooms and devices |
| light that slowly gets brighter, alarm times | Your day: waking, and the waking light with its lamps |
| only on workdays | Your day: days off without waking |
| light at a fixed time in the evening, all off at night | Your day: evening, night |
| off after a while without motion | Light on motion: rooms and minutes. With several the longest, so nobody sits in the dark |
| phones quiet at night | Messages: quiet hours |
| socket off after a while | Timer: these devices |
| light at random while away | Looks lived in: these lamps |
| message on motion or an open door while away | Guard: these sensors |

- Only certain values are taken over. No value from a template, none from an automation that is switched off or hasn't run in the last ten days.
- Sunset is not a time. Where light follows the sun, TARS keeps its own suggestion for the evening.
- If two automations disagree, TARS takes the one that ran more often and names it.
- Suggesting is not replacing. The automation stays on until there is a yes on the page "What already switches your light?".

## Switching over, step by step

1. **Check again.** Is the automation still the one the person saw (fingerprint of the configuration)? If not, show it again.
2. **Write down first.** Name, fingerprint, on or off, last run, chosen lamps, date. The note is on disk before anything changes.
3. **Backup**, if the person wanted one.
4. **Let it finish.** A light that is waiting to go off again still goes off: `stop_actions: false`, then wait until nothing runs, at most 10 minutes.
5. **Switch off** and read back that it is really off. Three attempts, then stop and say so.
6. **TARS takes over** these lamps and checks its own function.
7. **If one step fails**, everything of this one goes back, in reverse order. The others are not affected.

One after the other, never in parallel. If Home Assistant restarts in the middle, the notes show where it stopped: an
unfinished one is taken back, not continued.

## Afterwards

- **Restart.** An automation with `initial_state: true` comes back after every restart. TARS sees this beforehand and says
  it. After a restart it compares with its notes and switches off again what the person had replaced.
- **Somebody switches it on again.** TARS doesn't fight. It steps back from these lamps and asks once which of the two it should be.
- **Somebody changes it**, or a script it calls. Different fingerprint: TARS asks again. If it has become something else,
  above all an alarm or a button, TARS switches it on again at once and says so.
- **Somebody switches one on or off** in Home Assistant: two seconds later TARS keeps away from its lamps, or may switch them.
- **A new automation** appears in the interface or after a reload: checked like in the beginning, a quiet note, no alarm.
- **Settings → What else switches** always shows the state: replaced, kept, unsure. With "Switch on again".
- **TARS is switched off or removed:** everything it had replaced is switched on again, if it still exists and nobody changed it since.
  What can't be brought back is named.
- **Only administrators** can see and change this. An AI may read and explain it, but never say yes for the person.

## Kept means kept

Where the person keeps an automation, TARS leaves its lamps alone in everything automatic. By hand they still work in
TARS. One lamp never has two automatic masters.

If one automation is replaced and another one that stays switches some of the same lamps, TARS keeps away from exactly
these lamps and names them on the card: "Not the arc lamp: 'Light by weather' still switches there."

## How this is tested

Every case is a real automation in the test Home Assistant, in both invented homes. The checks compare with a list
written by hand, not with the code.

**Reading:** time, sun, motion, presence, brightness, door, state, zone, calendar, webhook, MQTT, event, template, several
triggers · entity, list, device, area, floor, label, `all`, group, group in a group, Hue room, Hue zone, scene, scene made on the
fly, socket as a lamp, renamed lamp, lamp that no longer exists · `choose`, `if`, `repeat`, `parallel`, `wait_for_trigger`, `delay`,
`stop`, disabled steps · script, script in a script, circle, script with fields, blueprint, blueprint with a lamp as input ·
template for the lamp, for the action, for the whole target · YAML without an id, package, broken configuration, empty, 300 at once

**Judging:** each kind above, both neighbours of every border (light and one message, button and motion, smoke detector as a
motion sensor), German and English names that mislead ("Alarm clock", "Fire place light")

**Switching:** running at that moment, waiting for off, mode queued · changed or deleted between seeing and saying yes ·
switch-off refused · restart at each of the seven steps · `initial_state` · switched on again by a person, by another automation ·
two people at once · Hue bridge not reachable · taking back one, all, by removing TARS

**Must always hold**, checked with thousands of random automations:

- never "certain" for a lamp the automation can't switch
- never an offer for safety or by hand
- never a change without a yes, never more than the one that was confirmed
- after taking back, everything is exactly as before
- never two automatic masters for a lamp, at any moment
- never a lamp that TARS stays away from without naming it

Where: the cases are in `tests/takeover/cases/`, with `decided.yaml` for the questions this text leaves open. Reading,
history, deciding and switching are in `tests/tars/test_takeover_*.py` and `test_others.py`, the way through a real Home
Assistant is in `tests/dev/test_real_tars.py`, the rules of the page in `frontend/src/core/model.test.ts`.

A single false "certain" or a missed safety case stops the release.
