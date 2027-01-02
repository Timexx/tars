# What TARS does by itself

The parts of TARS that act without anybody touching anything. They are built on the six layers of
[architecture.md](architecture.md) and live in `custom_components/tars/features/`, one file each. Each can be switched on
and off. Whoever takes over from an automation ([takeover.md](takeover.md)) gets one of these.

| Name | People call it | What it does |
|---|---|---|
| `motion` | Light on motion | on when somebody comes, off when the room has been empty for a while |
| `evening` | Evening light | on when it gets dark or when the evening begins, off when the night begins or at a time of its own. Also in the morning, for those who like it |
| `follow` | Light follows the day | lamps that are on get warmer and calmer with the day |
| `wake` | Waking up gently | light that slowly gets brighter until the alarm time, or from then on |
| `timer` | Switch-off timer | a device goes off after the time somebody chose |
| `climate` | Room air | says when a room has been too damp or too dry for long |
| `simulation` | Looks lived in | light at believable times while away |
| `guard` | Watch over the house | says when something moves while away |
| `modes` | Room modes | a room is different for a while, such as for a bath, see [below](#room-modes) |
| `choreo` | Light moments | lamps come on one group after the other, see [moments.md](moments.md) |
| `camera` | Cameras | photos and videos of what happens while nobody is at home, see [cameras.md](cameras.md) |

Always there, without a switch: **by hand** (what people switch stays), **leaving** (the light goes off after the
last one has left) and **room modes** (they do nothing until somebody has made one).

## Rules for all of them

1. **Nothing before the start, nothing without a yes.** A feature only acts while TARS has been started and the feature is
   switched on.
2. **Lamps only through layer 4**, `automatic.async_switch(...)` with the name of the feature as the reason. It refuses what
   is held, hidden, without a room or in other hands. A feature never works around it. Nothing calls `light.*` itself.
3. **People win.** A feature never undoes what a person has just done.
4. **Every state survives a restart**, or can be worked out again from the time and the settings. After a restart a feature
   continues where it would be now. It never makes up for what has been missed, except switching off.
5. **An answer that is missing is no answer.** `unavailable`, `unknown` and the first state after a restart are never
   motion, never "off", never dark.
6. **Settings can change at any moment.** Every feature listens to the store and works out anew what it has to do.
7. **Time is the time of the home**, through `layers/day.py`. The clock going forward or back must neither skip nor repeat.
8. **No waiting inside.** Nothing sleeps. Everything is a timer that can be cancelled, and stopping leaves no timer and no
   listener behind.
9. **Light moves softly.** On in 1 second, off in 3, with the fade written at each feature where it differs.
10. **Names, rooms and messages are never written to the log.**

## The base

`features/__init__.py`

```python
class Feature(Layer):
    key: str                      # the name in the settings
    def __init__(self, tars: Tars)
    self.tars, self.hass, self.store, self.memory, self.things
    active -> bool                # started, switched on, and not stopped
    options -> dict               # settings["options"][key]
    rooms() -> set[str]           # rooms in which it switches lamps by itself, according to the settings
    async_review()                # called after a change of settings, mode, hold, things or what is in other hands
    serves(finding) -> bool       # whether it really does what this automation did, see "Taking over"
```

`features/things.py` answers what there is, read once until something changes: `device(id)`, `entity(id, role="main")`,
`sensors(room, *kinds)`, `lamps(room)`, `room_of(id)`, `room(id)`, `sun()` for the sky, `sunrise(day)`, `sunset(day)`, and calls whoever
listens when that changes. Nobody else reads the inventory. A feature that depends on the time sets a timer (`at`, `after`),
the light of the moment tells of itself (`tars.day.async_listen`).

## Layer 4, what is new

- `async_switch(lamps, on, reason, data=None, urgent=False, follow=False)`. `data` may hold `brightness_pct`,
  `color_temp_kelvin`, `rgb_color` and `transition`, the last one also for "off". `follow` means: from now on this lamp goes
  with the light of the day.
- `shine`: a feature can make something else of the light of the day for the lamps that are on for its reason, as the evening light does. `own_light(lamp, light)`
  is what such a lamp gets, for everybody who takes lamps through the day.
- `async_end(device, reason)` switches off a device that is no lamp. Only for the timer, only for devices chosen there.
- `why(lamp)` as before. `asked(lamp)` is what TARS asked for last.
- **Echo.** Many lamps report their state once more, a little later, with rounded values and without saying who it was. That
  is not a person. While a fade runs and 5 seconds after it, any brightness between where the lamp was and where it goes counts
  as the echo of TARS, and so does any colour. After that, brightness within 10 points and warmth within 15 % of what TARS asked
  for still do, measured at what the lamp can do. On and off against what TARS asked for is always somebody else.
- **After a restart** the reason still counts for every lamp that is as TARS left it. Any other was touched in between.
- **Who was it?** `who(event)` says `tars`, `hand`, `other` or `echo`. A person in Home Assistant: `hand`. An automation, or a
  script that no person started: `other`, also if it reacts to what TARS did. No name at all (wall switch, remote, the app of the maker): `hand`, except for a
  lamp in other hands, there it is `other`. Coming back from `unavailable` is nobody, unless the lamp has a light of its own then,
  see "Power again".

## Power again

Somebody switches a lamp off at the wall, or takes its power away for a moment so that it connects anew. When it has power again, a Hue lamp shines at
full brightness in warm white, whatever it did before. `house.power` says what happens then. Layer 4 decides it in one place, for everybody who asks `who`.

- **Power again** is a lamp that was `unavailable` or `unknown` and comes back on, looking neither like TARS left it nor like it was before. As it was: nothing has
  happened. What Home Assistant shows while it starts or loads an integration anew says nothing about a lamp, so a different light after that was somebody.
- **Never by its light.** A lamp that was not gone and jumps to full warm white is `hand`: a person can choose exactly this light, and nobody can tell the
  difference.
- **30 seconds** (`SETTLES`) belong to coming back: many lamps first say how they were, and then how they are. A change with a name behind it (somebody in Home Assistant,
  an automation) is always theirs and ends this at once. So does a lamp that goes off: power makes light, it does not take it.
- **`usual`**, the default, in rooms with a motion or presence sensor that is not hidden, whether it answers or not: it was nobody. What TARS had on gets the light it should have
  now after the 30 seconds, with the same reason, ticket and `follow`: the light of the day, or what was asked for last. Not in a room that is held, except for
  what a person asked TARS for, the night light and lamps that only go with the day, if it is held by hand. What TARS had off or knows nothing about stays on, for whoever used the
  switch on the wall to have light. "Light on motion" switches it off when nobody is there, its minutes count from when it came back.
- **`stay`**, and always in rooms without a sensor: it counts as switched on by hand, with everything that follows from that, and TARS does not dim it, not even a lamp that
  goes with the day, until it has been off or TARS is asked to switch it.
- In the room of a guest neither applies, see "No power" in [guests.md](guests.md).

## By hand

"What you switch by hand stays." It applies to rooms in which something of TARS switches by itself (`rooms()` of any
feature), and never while `away`.

- Two seconds after the last change by hand in a room TARS looks again. If everything is as before, nothing happened.
- **Something is on:** the room is held, until what the person chose (`house.hold`).
- **Everything is off:** it stays dark while somebody is there. The hold ends when the room has been empty for 30 minutes,
  in a room without a sensor after an hour, at the latest when `house.hold` says so. Otherwise "all off" at noon would leave
  the hallway dark in the evening.
- A hold that somebody asked for (`tars.hold`, the button in the room) is never made shorter by this.
- `until: night` set during the night means until the morning. Otherwise a lamp switched on at one o'clock would burn until
  the next night.

- **The light from before** (`motion.each[room].back`, below) is the exception: there the light somebody has chosen gives way while somebody is in the room.

## Light on motion

`options.motion`: `rooms`, `minutes`, `without` (lamps that stay out of it), `dark` (rooms without a light sensor that are
dark in daytime as well).

- **Its lamps:** all lamps of the room, except those in `without`, those that are on because of `evening`, `wake` or
  `simulation`, and those in other hands.
- **On** when a motion or presence sensor of the room goes from `off` to `on`, none of its lamps is on, and it is dark.
  With the light of the day at this moment, and `follow`.
- **Dark?** With a light sensor in the room: below 40 lux. The value only counts if no lamp of the room has been on since it was
  measured, otherwise TARS would see its own light. Then the last value that counted is used, for an hour. Without a value that counts:
  a room in `dark` always is, any other when the sun is less than 5° up.
- **Off** when every sensor of the room has been `off` for `minutes`: whatever of its lamps is on, no matter who switched it on, as long as
  the room is not held. When a hold ends in an empty room, the minutes begin anew. A sensor that is `unavailable` says nothing. If
  all of them are, TARS leaves the light as it is, and after 30 minutes switches off only what it had switched on itself.
- **Asleep:** in a room with a bed (icon) or with the waking light, motion switches nothing on from `night` until `waking` is over. Whoever
  turns over must not be dazzled.
- After a restart: a room in which nobody is seen gets its minutes from the beginning. Nothing goes on.
- `away`: nothing, unless the room says so itself (`away` below).

### One room of its own

`options.motion.each[room]`. Without an entry, or without a field, a room is like all others. The page asks only for what people change often, the rest is behind "More".

| Field | What is different there |
|---|---|
| `after` | seconds until the light goes off, 5 to 14400. Also counts for room modes and the night rest of guests: `motion.behind(room)` is the one answer |
| `lux` | below this it is dark, instead of 40 |
| `bright` | above this, measured for ten minutes, the light goes off although somebody is there. If it then gets dark within two minutes, TARS has measured its own light: on again, and not once more during this visit. Only light TARS has switched on itself |
| `empty` | what somebody has chosen by hand ends as soon as the room is empty. Switched on before anybody is there, such as with the phone, it waits ten minutes for them |
| `back` | the light from before, see below |
| `away` | light on motion also while everybody is away, but not while a robot vacuum is on its way |

### The light from before

`back: {minutes, with?}`, `features/mood.py`. Somebody has chosen a cosy light in the kitchen. Whoever comes in gets the normal one, and when they have left, the cosy one is back.

- **Coming in:** only if the room is held because of what somebody did by hand. TARS remembers how each lamp is, with its effect, and switches on the normal light. Never darker than it was.
- **Leaving:** after the usual time the light from before comes back within 3 seconds, and is held as before. Was it dark, it only gets dark.
- Away for less than 60 seconds is the same visit.
- Whoever changes something in between has decided anew: nothing comes back.
- After more than `minutes` it does not come back, nor if there is no light left in the room `with`. Then the room is like any other that is empty.
- The same holds for light somebody chooses while they are there: after more than `minutes` since then it goes off when they leave. They have cooked or eaten there, and nobody wants it on until the night.
- Whoever only switches off has chosen nothing that could stay: what TARS had on by itself goes off as always.
- When the last light in the room `with` goes off, the light from before goes off as well, half a minute later. Not if it was chosen while that room was dark already.
- A restart changes nothing.

## Evening light

`options.evening`: `on` (lamps), `off` (lamps), `when`: `dark` or `evening`. Without the other three it is as bright as the evening of the day, until the night
begins, and only in the evening: `level` (percent), `until` (`work` and `free`, minutes after midnight, for evenings before a workday and before a day off),
`morning` (`from`, `until`: `light` or a minute, `lamps`, of those in `on`).

- **What it is like:** the light of the day, as it is between the beginning of `evening` and that of `night`. A lamp that goes on at four in the afternoon in
  winter is as cosy as in the evening, whatever the day is like, and one that stays on after the night has begun does not get as dark as the night. `level` is always
  the same brightness, warmer it gets all the same. Changing it shows at once.
- **On** once a day: `dark` at sunset, `evening` when the phase begins (without the phase at sunset). Only lamps that are off, with
  this light and `follow`, fading in over 5 seconds. In a room that is held because somebody has light on there, those that nobody has touched since: whoever sits on the sofa is at home, and that is what
  this light is for. Not where somebody has switched everything off or asked for a pause. Not if it would be over already.
- **Off** when `night` begins (on days without it at 03:00, when the day of TARS ends): every
  lamp in `off` that is on, fading out over 20 seconds. In a held room when the hold ends, as long as it is still night. During a party when the party
  ends, as long as it is still night. With `until` all lamps in `on` go off at that time instead, whether they are in `off` or not, and
  all others in `off` with the night.
- **Everything off at a time of its own:** `offAt` (`work` and `free`, like `until`) instead of the beginning of the night. This is the last look around: it also ends what
  somebody has switched on by hand. It waits for a room where a sensor sees somebody right now, for a pause somebody asked for and for a party, and looks once more after 15 seconds
  whether all lamps have really gone off. Whoever switches one on after that has it.
- **For once:** `tars/home/evening` with `is` (`evening` or `morning`), `lamps` and `to`: a point in time up to five hours later than usual, `null` for not this time, or `usual`.
  It counts for the running evening, else for the next one, and is remembered with its date. What has begun changes at once: lamps go off, or on again if they were
  not to be on. Longer does not switch on what somebody has switched off by hand. At the usual end of the night even a lamp that was not to be on goes off.
- **In the morning** the same, from `from` until `until`, or until sunrise. If it is light by then it stays off. Only what is still on because of it goes off, also in
  a room that is held because somebody has used another lamp there: that would keep it on until the night. The waking light does not take it for somebody who is up.
- A lamp that is added to `off` at night stays on for this night.
- After a restart: if the evening began in the meantime and the light has not been on today, it goes on. Same for off.
- Switched on for the first time during the night, that night is left alone: nobody who is just setting up TARS sits in the dark.
- `away`: nothing. When `away` ends in the evening, the lamps go on as if the evening had just begun.

## Light follows the day

- **Always:** lamps that TARS switched on with `follow` glide with the light of the day until somebody touches them.
- **With the feature:** the lamps in `options.follow.lamps` do so no matter who switched them on, from the first second. As soon as
  somebody chooses a brightness, a colour or a scene for a lamp, it is left alone until it has been off.
- It only asks for something new when the difference is worth it: 3 points of brightness or 5 % of warmth, then with a fade of 30
  seconds, at most once a minute and one call for all lamps that get the same.
- Brightness only for lamps that can dim, warmth only for those that can. A lamp that shows a colour stays as it is.
- A room that somebody asked to be left alone is left alone. A room that is held because somebody switched the light on still follows, if
  its lamps are in the list and nobody chose how they look.
- `away`: nothing.

## Waking up gently

`options.wake`: `room`, `lamps`. The time is the beginning of `waking` in the plan of the day. Whoever sleeps in has left it out.

- **When it begins** is the choice of whoever is woken, `before`: 1 to 60 minutes before the alarm time, and then it is fully bright at that time. 20 if nothing is set. `0`: it begins at the
  alarm time and is fully bright 20 minutes later. What is going on ends as it began, a change counts from the next morning on. An automation that wakes begins at its time, so TARS goes on with `0` when it takes over.
- It begins with 1 %. A step every 60 seconds with a fade of 60 seconds. Slowly at
  first: the eye sees twice as much light as one step, so brightness follows a curve (`(t ** 2)`), not a line.
- Lamps with colour go from deep orange (255, 118, 38) to warm apricot (255, 165, 85). White comes later in the day, never here.
  Lamps with white tones only stay at their warmest. The goal is the brightness of `waking`.
- If a lamp of the room is already on when it begins, somebody is up: nothing happens today.
- If somebody touches one of the lamps, today's waking light ends, and what they did stays.
- 60 minutes after it is fully bright the lamps go off, fading over 60 seconds, if they are still on because of it. Until then they stay
  as they are: the light of the day is only just getting brighter by then, and following it would make them dark again. If somebody
  has asked for a pause or a lamp is out of reach, it goes off as soon as that is over. Another lamp of the room that somebody has switched on does not keep these on.
- The hold that comes from switching off the light in the evening ends when it begins. A hold somebody asked for stays: no waking light then.
- **On one day at another time, or not at all:** `tars/home/wake` with `date` (one of the next 14 mornings) and `at`: a minute of that day, `null` to sleep in, or `usual`.
  It works on days without `waking` too. That is remembered with the date, never for longer. The plan of the day stays as it is, only the light comes at another time.
- While it gets brighter: a little later or earlier goes on from there. Much later or not at all: the light goes off, and comes again when it is time.
- **One lamp after the other:** `each[lamp]` with `after` (begins so many minutes later, 1 to 19, at the latest a minute before the end) and `most` (never brighter than this). First the floor, last the lamp beside the bed.
- `stays`: minutes until it goes off, instead of 60.
- `home: true`: not while TARS is certain that nobody is there, so when every person is known to be somewhere else. Suggested for new homes.
- `skip: true` leaves out the next one, `skip: false` takes that back.
- After a restart in the middle: goes on where it would be now, but only makes lamps brighter, and only if none is brighter already.
- `away`: nothing.

## The night, or the day, before its time

`layers/day.py` (`turn`), `features/up.py`. Somebody goes to bed early, or gets up early. Only for today, the plan stays as it is.

- **Night now:** the sheet behind the mode button, `button.tars_night_now`, or the action `tars.day` with `to: night`. The phase `night` begins, and whatever goes off at night goes off. One tap takes it
  back (`to: plan`), as long as the night would not have begun anyway.
- **The night begins, and the light stays:** `keep_lights: true` with `to: night`. New light is that of the night, and what is on stays on until its usual time: for a film in bed while somebody else is still up.
- **We are up:** the same in the morning, `button.tars_up_now` or `to: up`. The day begins for the whole home, and the waking light does not come.
- **Whoever is in the bathroom early is up** (`house.up`: `rooms`, `from`): two minutes there, not before `from`, and the day begins. This only ends the night for the rooms. Whoever
  is still asleep is woken as planned.
- Who may: whoever may press the button in Home Assistant. Others are not shown it.
- A restart keeps it.

## Switch-off timer

`options.timer.devices`, never lamps or sockets with a lamp: they have rules of their own. A person chooses the time when they need it, `tars/home/timer` with `device` and `minutes` (1 to 720, `null` to
cancel).

- At the end the device goes off. If somebody switched it off before, the timer is gone. A new time replaces the old one.
- A restart does not stop it. If the time ran out while Home Assistant was off, the device goes off as soon as it is back.
- If the device can't be reached at the end, TARS tries again every 30 seconds for 10 minutes, then says so (`normal`): "The heater did
  not switch off."
- Whoever may control the device in Home Assistant may set its timer.
- **For your own automations:** the event `tars_timer` with `entity_id` and `what`: `set` (also `minutes` and `at`), `ended`, `cancelled`, `failed`.
- **Sockets of Hue** are lights for Home Assistant. TARS recognises them by what the maker calls them, so they can get a timer as well. Without a
  word from anybody such a socket stays a lamp, as it is for Hue. `lamp: false` in the settings makes it a device like any other, and the setup suggests that
  when the name says so ("Printer", "TV corner"). One rule decides this everywhere: `counts_as_lamp` in `layers/automatic.py`, `countsAsLamp` in
  `core/model.ts`.

## Room air

`options.climate`: `rooms`, `from`, `to` in percent of humidity.

- What counts is the mean of the last 24 hours, not the moment. A shower is no reason for a message, a week at 68 % is.
- It keeps one mean per hour and per sensor, weighted by time, and saves them once an hour. Less than 6 hours of values: no verdict.
- A room with several sensors: the mean of them.
- **Too damp / too dry** when the mean is outside, **all right again** when it is 2 points inside. One message (`normal`) when it begins: room,
  since when, the mean, and what is good. When it is all right again the message disappears. It does not come back every day.
- The message names what is, and gives no advice that may be wrong. Airing a cellar in summer makes it damper.
- It never switches anything.

## Leaving

`away` is switched on by a button, never by where a phone is. People press it with their coat on and bags in hand.

- Nothing changes at first. As soon as nobody has moved or touched anything for 10 minutes, everybody counts as **gone**, and all
  lamps that are on go off (reason `away`), except what "Looks lived in" wants to be on. Whatever is switched on by hand after that, for
  example by a neighbour, goes off the same way, and so does a lamp that has power again and shines by itself.
- "Gone" survives a restart.
- When `away` is switched off, the lamps that are on because of "Looks lived in" go off, except those of the evening light if it
  is evening: they stay on and belong to it from then on. Everything reacts as usual.

## Room modes

A bath, a party in the kitchen, reading in peace: a room gets a light of its own for a while, and everything else keeps out. People make them in
**TARS settings, Room modes**, begin with an idea or an empty one, and try the light before they save. Each has a name, an icon, a room, and for
each lamp how bright, how warm or in which colour, or off. Hue lamps that can do it also flicker like a **candle**.

- **Switched on** by the tile at the top of the room, on the overview while it is on, by its switch in Home Assistant, by voice, a button, an automation, or an extra. At most one is on in each room: another one takes over.
- **While it is on** TARS switches nothing else in this room by itself. Messages, cameras and what protects the home go on. A lamp somebody uses by hand stays as it
  was left, and the mode goes on. What was held by hand before is over.
- **Motion** (`motion`): `ignore` changes nothing. With `use` the light goes off when nobody is there and comes back with the next step, in the light of the mode.
- **The end.** A tap, the switch, `away`, after `empty` minutes without anybody there (only with a sensor that can tell), or at `until` at the latest. A sensor that says nothing ends nothing.
- **Afterwards** the light of the day is there again if somebody is in the room. If nobody is, it gets dark. Whoever ends it from
  the sofa does not light an empty bathroom: if a presence sensor has been sure for two minutes that nobody is there, it stays dark.
- **A candle** begins alone and gets its brightness a moment later, because the lamp forgets it otherwise. Whoever dims it at once keeps their light.
- **Rights.** Who may switch lamps of this room may switch the mode, and only those lamps follow.
- **A restart** changes nothing. If its end was in between, it ends then.

## Looks lived in

`options.simulation.lamps`: what can be seen from outside.

- Begins when everybody is gone. Ends with `away`.
- **One plan per evening**, from noon to noon, in `features/evening_plan.py`: a pure function of the date, a secret number of this home, sunset and
  sunrise, and the plan of the day. The same evening always has the same plan, so a restart in the middle changes nothing. The secret number
  is made up once and never leaves the home: with the code public, nobody can work out when a home only looks lived in.
- **What a room does** follows from its icon: living rooms are lit from dusk until bedtime, kitchens once for long and then for short visits,
  bedrooms from bedtime for up to an hour, hallways, stairs and bathrooms for a few minutes when somebody would walk through, any other room now
  and then for one stretch. If there is no living room, the room with the most lamps takes its part.
- Bedtime lies around the beginning of `night` of this day, a little different every evening. On a dark morning there is light around `waking`,
  until the sun is up.
- **To save power** at most two thirds of the lamps of a room, at least one, others every evening. With the light of the day for this time, as if
  somebody were at home.
- It switches only when the plan changes, so it does not fight with a neighbour. 15 seconds later it looks once whether all lamps have
  understood.

## Watch over the house

`options.guard`: `sensors`, `calm` (minutes), `robot`.

- **Waiting** from the moment `away` is switched on. **Watching** after `calm` minutes in which no chosen sensor has seen anything. So leaving
  the house is no alarm. A sensor that has been `on` for 45 minutes without a break is stuck and doesn't count.
- When it begins to watch, a `quiet` note says so. If windows or doors are open or sensors can't be reached, it is a `normal` message that names them:
  that is still worth knowing on the way to the airport.
- If it could not begin for two hours, a `normal` message asks whether somebody is still there.
- **Something moves or opens** (`off` to `on`): it is written down with room, device and time, and an `urgent` message goes out: "Movement: hallway, 02:14".
  Below it where it was before. The next one replaces it. At most one every 10 seconds. The same place again within 5 minutes only makes
  the entry longer.
- **Somebody stays:** if 2 minutes after the first movement something still moves (or moves again within the next 10) and nobody has
  reacted, a `danger` message: "Somebody is in your home". Two minutes are the time to get to the phone when coming home. After that, if it goes on,
  `urgent` every 15 minutes, four times at most, then quiet until it has been calm for 30 minutes.
- **Buttons in the message:** "Switch off" (ends `away`) and "All good" (waits for calm again and empties the list). The phone has to be unlocked.
  They carry a number that is only good for this incident, and the person behind the phone must be allowed to control the switch.
- **The robot:** while a vacuum is driving, and 3 minutes after, motion sensors on its floor don't count. After 2 hours of driving it counts as stuck, and
  they count again: better one false alarm than none. Doors and windows always count.
- The list of what moved survives a restart, up to 50 entries. "Empty" clears it without stopping to watch. When `away` ends, the messages go, the list stays until
  the next time.
- It never switches a lamp and never opens a lock.

## Blinds

`blinds.py` is no feature, it never moves anything. It only knows where blinds are while they move, for the page to show.

- Many say where they will be as soon as they set off, and some say "opening" while they close. So TARS reckons from the action in Home Assistant that sent them, whoever
  it was: from where, to where, and how long that takes.
- **How long** a blind needs for the whole way TARS learns from journeys of at least a quarter of it that nobody has interrupted, the middle one of the last three.
  Until then it takes 20 seconds. One that says at once that it is there and nothing afterwards can't be measured.
- One that tells where it is on the way is believed. So is one that moves without an action, such as at the wall.
- **The lock** of the switch at the wall is an entity of its own on the same device, with a name such as "child lock" (`lock` in the roles of the inventory). TARS only shows and
  switches it if there is one.

## Taking over

`takeover/others.py` asks `functions[match["by"]](finding)` before it lets go of an automation. The answer is only yes if the feature **really** does it
for these lamps now:

| `match.by` | Feature | Yes, if |
|---|---|---|
| `motion` | `motion` | every lamp is one of its lamps, and each room has a sensor that answers |
| `wake` | `wake` | every lamp is in `lamps`, and there is a next time |
| `phase` | `evening` | every lamp is in `on` (for `evening`) and in `off` (for `night` or `until`) |
| `curve` | `follow` | every lamp is in `lamps` |

`cover`, `takeOver` and `keep` in `model.ts` and `decide.py` follow the same table, and bring what is missing: rooms, lamps, and for motion the other
lamps of a new room as `without`, so that TARS lights exactly what was lit before.

## What the interface gets

`tars/home` has for everybody who may see the devices behind it:

```ts
/** when a device goes off, by device */
timers: Record<string, string>
/** the next waking light. `skip`: it is left out once. `days`: the next 14 mornings, in minutes of the day, null: no light */
wake: { room: string; at: string; before: number; skip: boolean; now: boolean; days: { date: string; at: number | null; usual: number | null }[] } | null
/** the next evening, and the next morning if there is one. `to`: as usual, `most`: the latest for once, `lamps`: until when each of them, null: not this time */
evening: { is: "evening" | "morning"; from: string; to: string; most: string; light?: boolean; stays?: string[]; lamps: Record<string, string | null> }[] | null
/** blinds on their way, in percent closed. `seconds`: for the whole way, `passed`: since it set off */
blinds: Record<string, { from: number; to: number; seconds: number; passed: number; stopped?: boolean }>
/** rooms in which the air is watched: the mean of a day, and what is wrong with it */
air: Record<string, { mean?: number; bad?: "damp" | "dry"; since?: string }>
/** the room modes of rooms this person may see. `entity`: its switch. `on`: since then it is on */
roomModes: { id: string; name: string; icon: string; room: string; light: Record<string, Goal>; candle: string[]; motion: "ignore" | "use"; empty?: number; until?: number; entity?: string; on?: string }[]
/** good air, in percent */
band: { from: number; to: number } | null
/** while away. `gone`: everybody has left. `until`: "Looks lived in" has light until then */
away: { gone: boolean; since: string; simulation?: { from: string; until: string } } | null
/** what the guard does and has seen, the newest first */
guard: { state: "waiting" | "watching"; since: string; seen: { id: string; device: string; name: string; room?: string; at: string; until: string }[] } | null
```

A device that may have a timer has `timer: true`. Commands, each checked on the server for the rights in Home Assistant:

| Command | Who |
|---|---|
| `tars/home/timer` `{device, minutes}` | may control the device |
| `tars/home/mode` `{mode, on}` | may control a lamp of the mode |
| `tars/home/press` `{message_id, button}` | may control something in the home, as for taking a message away |
| `tars/home/wake` `{skip}` | may control one of the lamps |
| `tars/home/guard` `{do: "good" \| "empty"}` | may control the switch for `away` |

## How this is tested

In `tests/tars/test_feature_<name>.py`, with the clock of `conftest.py`: every sentence above has a test, and besides, for each feature:

- switched off, not started, `away`, held, lamp in other hands, hidden, room gone
- a restart before, in the middle of and after everything that takes time
- the settings change in the middle
- a sensor or lamp that is `unavailable`, comes back, or never answers
- both nights on which the clock changes
- nothing left after stopping: no timer, no listener

For the plan of "Looks lived in" thousands of random evenings: no room beyond its lamps, nothing in bright daylight, nobody up at three in the
morning, no two evenings the same.
