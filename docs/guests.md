# Secure guest access

Somebody stays overnight, scans a code, and their phone becomes the remote for their room, for one to six days. Without an account, without an
app. In the code `guests`, people read "Secure guest access" / "Gesicherter Gästezugang", never "remote for guests". Built on
[features.md](features.md) and [architecture.md](architecture.md), all of their rules apply.

This is the only part of TARS that answers without a Home Assistant login. So the first rule is: **when in doubt, no**, and the second:
**who is not invited can't even tell that it exists.**

## How it goes

1. **Somebody who lives here** (administrator) enters names, room, days and which other rooms may be switched. TARS shows a code. It is valid for 15 minutes
   and only for connecting. A new one ends the one before.
2. **The guest** scans it → "Who are you?" → the page as an icon on the home screen (instructions for this phone and browser) → the Wi-Fi (scan the second
   code on the host's phone, or copy the password) → the room.
3. The visit ends at 18:00 on the last day, or with "End visit".
4. **Next time** a tap on the name under "Have been here before" is enough: their phone works again at once, without a code.
5. Who still has the page as an icon can scan a new code right there. The camera pictures stay on the phone.

## The data

`settings.options.guests`: `rooms` (where guests sleep), `shared` (rooms whose light a visit may be given), `wifi` (its name), `open` (guest room → rooms
without a door in between, "The kitchen is part of the same space").

Everything else lies in `.storage/tars.guests` and in no export: people, phones, visits, tickets, what is set in each room, and which night lights
are still to be switched off. Of keys, codes and tickets only the
SHA-256 value is kept. All of them are 256 bits of chance. The password of the Wi-Fi is entered in the options of the integration in Home Assistant and stays
there. It only goes to connected phones and to administrators who show the code. Without a name or a password that step does not exist.

```
person   { name, phones: { id: { keys: [hash, at most 4], kind, since, home, wifi } }, last }
visit    { room, people: [id], from, days: 1-6, until, shared: [room] }        one per room, at most 8 people, 4 phones each
ticket   { visit, person, phone, until }                                       once, for the icon of an iPhone, 24 hours
night    room -> { lamps: [id], since, sent: { id: brightness } }              only until its night light is off
```

- A person without a visit is known and has no rights whatsoever. Whoever never connected is forgotten after the visit.
- Rights end by the clock at every single request, not when something tidies up.
- A phone that is connected as somebody else loses its old key.
- A phone that was removed hears that it is no longer connected until Home Assistant restarts. After that there is nothing for it either.
- Somebody who is forgotten finds nothing at all, at once. Nobody is forgotten in the middle of a visit.
- Somebody who has not been here for 400 days is forgotten, as a browser forgets the key by then.

## The door

`guests/access.py` decides (pure, without Home Assistant), `guests/actions.py` knows what can be asked for at all, `guests/door.py` answers. Addresses: `/guest`,
`/guest/{file}`, `/guest/api/state`, `/guest/api/connect`, `/guest/api/move`, `/guest/api/do`.

1. **Only if it can be safe.** Without an external address with HTTPS in Home Assistant, or its cloud, nobody is at the door, and the settings say what is
   missing. Feature off: the same. A proxy that Home Assistant does not know is refused by Home Assistant itself.
2. **Invisible.** Everything answers exactly like an address that does not exist (404, every method, every path), unless this phone is known, or a code is being
   shown: 15 minutes, 15 more so that a late scan gets an answer, and up to 24 hours while a phone moves to its home screen.
3. **Three parts.** `start` is neutral: no name, room, product or purpose, "Not connected yet". `camera` reads codes and only accepts one of this page.
   `app` is the remote, and only known phones get it, as code as well. Words about the home come from the server and only with a valid code.
4. **No file name extensions** and `no-store` or `private`: caches of proxies keep what looks like `.js`.
5. **Only under the address of the home:** `Host` must match. Writing additionally needs the matching `Origin`, a header of our own and JSON, at most 2 KB, read in
   pieces.
6. **The key** lies in a cookie `__Host-…`, HttpOnly, Secure, SameSite=Lax (the first call from the home screen has to know the phone).
   Scripts can't read it, no answer holds it.
7. **The code** stands behind the `#`. It never reaches a server log.
8. **Brakes.** Ten wrong codes or tickets in ten minutes: 15 minutes of silence for this address. A known phone is never limited by its address
   (mobile networks share them), but by itself: 80 actions in 20 seconds.
9. **Never `HTTPUnauthorized`.** That would count as a wrong login and could ban guests, or the whole home behind the same address.
10. **Headers:** a CSP without exceptions for scripts, `frame-ancestors 'none'`, `nosniff`, `no-referrer`, `noindex`, camera only for itself.
11. Refusals are one word. The reason only goes to the debug log, without names, addresses or keys.

A guest never sends an entity, a service or a room of their own. They send one of these, and the server looks up what it means in *their* room:

| `what` | `value` |
|---|---|
| `scene` | `bright`, `cosy`, `read`, `night` |
| `light` | true, false |
| `level` | 1 to 100 |
| `off` | `{on, at?, once?}`, when the light goes off by itself |
| `wake` | `{on, at?, once?, kind?}`, `kind`: `bright` or `begin` |
| `waking` | `up`, `later`, `stop` |
| `blind` | `up`, `down`. Only if the room has one |
| `rest` | true. Only in a room with `open` |
| `room` | `{id, on}`. Only rooms this visit was given |
| `help` | true. At most every two minutes |
| `step` | how far they are with setting up |

Anything else, anything too much and any wrong type is refused. This list is tested by trying everything that is not on it.

The page gets its answers as `Guest` in [types.ts](../frontend/src/guest/types.ts), the only place that describes them. `state` is asked for every 2.5 seconds
while the page can be seen, always as POST: no cache keeps it and no other page can ask.

**Language.** Guests see the page in the language of their phone: German if it is set to German, English otherwise. So the neutral part needs no language of
the home either.

## Commands for those who live here

Over the connection of Home Assistant, only for administrators, checked at every command. An error has one of the reasons as its code.

| Command | |
|---|---|
| `tars/guests/subscribe` | `Visits`, at once and after every change |
| `tars/guests/invite` `{room, days, names, known, shared}` → `{visit}` | refused with `away`, `address`, `room_taken`, `already_here`, `people`, `name`, `days`, `shared` |
| `tars/guests/change` `{visit, days?, shared?}` | |
| `tars/guests/code` `{visit}` → `{url, until}` | a new code. `url` with the code behind the `#`. Refused with `away`, `address`, `visit` |
| `tars/guests/wifi` → `{name, code}` | `code` is the text for the picture that phones connect with (`WIFI:T:WPA;S:…;P:…;;`, with `\\`, `;`, `,`, `:` and `"` escaped) |
| `tars/guests/drop` `{visit, person}` | the phones of somebody |
| `tars/guests/end` `{visit}` | |
| `tars/guests/forget` `{person}` | |
| `tars/guests/help` `{visit, on}` | they see that somebody helps, for five minutes unless it is said again |
| `tars/guests/do` `{visit, what, value}` | the same actions as guests, without `help` and `step`. `rest` may also be ended |

Everybody who may see a lamp of the room gets `guests: [{room, until}]` with the home (`home.py`), without any name, so that the room can say whose it is right now.

## Who may what

- `tars/guests/…` (subscribe, invite, change, code, wifi, phone away, end, forget, help, do): administrators only.
- **Nobody is invited while `away` is on**, so never while the house is watched or looks lived in. The server refuses a new visit and a new code, not only the
  page, a code that is just being shown ends, and the mode `guests` goes off. Phones that are connected stay connected. The page
  explains it, offers to switch `away` off, says what that means, and goes on where the person was, with everything they had entered.
- Every new phone is a message (`normal`), and so is a call for help (`urgent`). A tap opens TARS, where the visit is on the overview.
- "Open their view and help": the host sees the same page and may do the same things. The guest sees that somebody is helping.

## The room during a visit

- **It belongs to the guest.** Layer 4 refuses every lamp of the room to everything that switches by itself (motion, evening light, following the day, looks
  lived in, leaving, light moments that nobody tapped). `watch over the house` reports nothing from there. What the guest does counts as a person.
- The mode `guests` is on as long as a visit runs, if TARS switched it on. It is off while `away` is on.
- Whoever chooses `away` while guests are there is asked first whether they have left.
- After the visit everything set in the room is gone, the light stays as it is, and the room follows TARS again.

**Scenes** are made for every room from its lamps: `bright` 100 % at 3000 K, `cosy` 45 % at 2200 K, `read` 75 % at 2700 K without the ceiling if there is something
else, `night` 8 % in deep orange, only the lowest lamps, at most three.

**Light goes off at**, 01:00 until they change it, once or every evening. A minute of fading, the blind goes down with it, but only if the light was still on: nobody is woken by
a motor.

**Waking up with light.** Like the waking light of the home: one group of lamps after the other from below, orange to apricot, never white, the ceiling
at most 35 %.

| They choose | First light | Brightest | Goes off by itself |
|---|---|---|---|
| "Be awake at 8:30" (`bright`) | 20 minutes before | at the time | 60 minutes after the first light |
| "Wake up slowly from 8:30" (`begin`) | at the time | 20 minutes later | 45 minutes after the first light |

- "10 more minutes": sinks to a glimmer in 20 seconds and rises again. The alarm of every day stays as it is.
- Set at short notice: it fits into the time that is left. If bright light is still on, it begins after that goes off.
- **People win:** light off while it gets brighter means not today. Light on, a scene, a dimmed lamp: they are awake and keep their light.
- Nobody needs the phone in the morning. Everything runs by itself, and blinds go up when it is brightest.
- After a restart in the middle it goes on. A lamp only counts as switched off by hand if it had really been on.

**Rest at night**, only for a room with `open`, from 20:00 to 06:00. It begins when the guest's light goes off and nobody has been in the open rooms for two minutes,
or when their time to switch off has come and it has been quiet there for ten (at most 90 minutes, so nobody sits in the dark in the middle of a sentence).
Then those rooms are dark, nothing else goes on there by itself, and motion only gives a night light: at most two low lamps, 5 % in deep orange, until
nobody has been there for the minutes of "Light on motion". It ends with the waking light, when the
guest makes real light (more than 12 %), or at 10:00, with a later alarm at 13:00 at the latest.

**The night light goes off again**, whatever happens in between: it belongs to the room, not to the rest or the visit. Both may be over, guest access may be
off by then, Home Assistant may have started anew. It goes off the minutes of "Light on motion" after the last motion in that room, and without a sensor that
answers that long after it went on. A lamp that can't be reached then is looked at again every minute and when it comes back. A lamp that somebody made
brighter or switched by hand is theirs and stays, and so is a room that belongs to a guest by then. One that had no power for a moment and comes back with a light of its own, as Hue lamps
do, is a night light again after 30 seconds, or stays on if that is chosen ("Power again" in [features.md](features.md)). A room or lamp that is taken out of TARS is forgotten.

**No power.** If a lamp of the room can't be reached for a minute while others of the same maker can, somebody has used the switch on the wall. The page says so, with a
picture, until it is back, and then asks once whether the light should stay on.

## What the page looks like

- **Whether the light is on must be seen, not read.** On top a picture of the room: the lamp glows and the room is bright, or everything is dark and the lamp is
  grey. Its brightness and colour follow the light. A tap on it switches, and so does the button below, which says what it does: "Switch on", "Switch off". While the light is
  off, the pictures of the scenes are dimmed as well, and "brighter" can't be tapped.
- Then the scenes as pictures, "What happens in the room" (off, waking, rest), the blind, the rooms they may switch.
- One tap counts at once, the lamps follow. What the guest did wins over what lamps report for five seconds.
- When somebody else in the same room changes a time, it says who.
- In the morning one screen: the time, "Get up", "10 more minutes".
- All rules for the look in [home.md](home.md) apply.

## Greeting them

Whoever stays here is a guest, not a user. The page calls them by the name their hosts entered, where one would say it in person, and nowhere else:

| Moment | Words |
|---|---|
| A valid code was scanned | "Hello, Robin." With several names: "Welcome. Who are you?" |
| Connected | "Lovely to have you here, Robin." The light in the picture goes on, with the room and until when |
| A new visit begins while the page is open | "Welcome back, Robin." |
| The room | Good morning, hello, good evening. In the night "Good night, Robin." as soon as the light is off |
| Waking, getting up | "Good morning, Robin.", "Have a lovely day, Robin." |
| Last step of setting up, help | "Almost there, Robin.", "How can we help, Robin?" |
| The visit is over | "It was lovely to have you here, Robin." |

A name only goes to a phone that belongs to it, or to somebody with a valid code. That is why `{"state": "resting", "me": …}` has one and `{"state": "unknown"}` has none,
and "Not connected yet" stays without. In the view for the hosts nobody is greeted.

## What those who live here see

`frontend/src/home/visits.ts`, only for administrators, opened from the overview, from "What is going on?" and from the page of the room:

- **Invite:** names, people who have been here before (a tap is enough), the room if there are several, nights, rooms they may switch as well. One button.
- **The code** is drawn on this device (`core/qr.ts`), nobody else ever gets it. The page says who has arrived, turns to the Wi-Fi by itself as soon as somebody
  needs it, and keeps the screen on. After 15 minutes it blurs and offers a new one.
- **The visit:** open their view and help, phones, nights, rooms, night rest, end. What takes something away needs a second tap.
- **While `away` is on**, inviting explains why nobody gets in, offers "We are home", and goes on right where the person was, with everything they had entered.
- Everybody else only sees that there is a visit and until when, without a name. Messages that name a guest only go to administrators, and `sensor.tars_status`, which
  everybody can read, says "Your guests ask for help".

## What a visitor from the internet can find

Nothing. `tests/tars/test_guests_door.py` tries: every address and method without a cookie, with an invented one, with one of a visit that is over; wrong host, origin, type
and size; codes that are old, used, of another visit; every action that is not allowed, for a room that is not theirs; asking too often; reading
`start` for words that give something away. `tests/dev/test_real_guests.py` does the same against a running Home Assistant. Both have to pass before every
release.
