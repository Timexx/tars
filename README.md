# TARS

One calm page for your home: light, devices, your day and messages, on top of Home Assistant.

![The overview of TARS in the evening: five rooms with light on, a guest, and the waking light for tomorrow](docs/pictures/overview-wide.webp)

TARS is a beta. All pictures show an invented home.

## All in one place

Many homes already work, with many automations and more than one app. TARS brings them onto one page that everybody at
home can use: what is on, what needs somebody, and what happens next today.

<p align="center">
  <img src="docs/pictures/overview-phone.webp" width="300" alt="The overview of TARS on a phone">
</p>

## Change it yourself

Move a time instead of rebuilding an automation. Drag a brightness, mark a few lamps, pick a colour. What you switch by
hand stays: TARS does not undo it.

![The living room: light moments, scenes, lamps, and at the bottom the light of the whole room](docs/pictures/room.webp)

## Much is ready

You switch on what fits your home:

- **Light on motion** and **evening light**
- **Light through the day:** lamps get warmer and calmer as the day goes on
- **Waking up gently** with light that slowly gets brighter
- **Switch-off timer** for devices such as a heater
- **While you are away:** your home looks lived in, and TARS says when something moves. It only tells you, it never
  unlocks anything.

**Room air** says when a room has been too damp or too dry for long, and what would help now.

![The climate page with the bathroom opened: temperature, humidity, the last 24 hours and what would help](docs/pictures/climate.webp)

**Light moments** bring the lamps of a room on one group after the other, each with its own light, for coming home or
for a film.

![The editor for light moments: a picture of the room and a timeline for the lamps](docs/pictures/light-moments.webp)

**Secure guest access:** somebody stays overnight, scans a code, and their phone becomes the remote for their room, for
one to six days. Without an account, without an app.

<p align="center">
  <img src="docs/pictures/guest-phone.webp" width="300" alt="The page of a guest on a phone: their room, scenes and when the light goes off">
</p>

## What you have stays

- Nothing is switched before you start TARS.
- TARS shows which automations switch the same lamps. It replaces one only after a yes for exactly that one.
- A replaced automation is switched off, never deleted or rewritten. One tap switches it on again.
- What reacts to smoke, water, gas or a break-in stays on.
- Your rooms in Home Assistant are read, never changed. Changes to your TARS settings can be undone.
- When you remove TARS, it switches the replaced automations on again, names any it can't, and gives you your start
  page back.

## What you need

- Home Assistant 2026.12.2 or newer
- Lights and devices that already work in Home Assistant. Hue is optional.
- For light on motion a motion sensor, for room air a humidity sensor
- For messages on a phone the Home Assistant app
- For guest access an external address of your Home Assistant with HTTPS, or Home Assistant Cloud

## How to install

1. In Home Assistant open **Settings**, then **Marketplace**.
2. Choose **Add from link** and paste `https://github.com/Timexx/tars`. It is an integration. Home Assistant may first
   ask you to connect a GitHub account.
3. Install TARS and restart Home Assistant.
4. Under **Settings**, **Devices & services**, add the integration **TARS**.
5. Open **Set up TARS** in the sidebar.

To remove TARS, delete the integration under **Devices & services** first, then remove it in the Marketplace.

## Setting it up

TARS looks around first and suggests rooms, devices and your day. You correct what doesn't fit, one question at a time.
You can stop and go on later.

![The setup page "Your rooms" with the rooms TARS found](docs/pictures/setup-rooms.webp)

If you like, [your AI can suggest the settings](docs/ai.md), connected directly or by copying two texts. It can only
propose: TARS shows you every change, you leave out what you don't want, and say yes or no.

At the end TARS asks whether it should be your start page. You can change that at any time.

![The question: should TARS be your start page?](docs/pictures/start-page.webp)

## Privacy

- TARS runs inside your Home Assistant. It has no cloud of its own, no account and no tracking.
- Messages to your phone go the way the Home Assistant app sends them.
- If you set up with your AI, TARS tells it the names of your rooms and devices and how TARS is set up. Never people,
  who is at home, the state of a device, your guests or your messages. When you connect it directly, it asks you to
  sign in to Home Assistant. Only do that in an app you trust, as with your sign-in it could do more than TARS allows.
- Guests need no account. A stranger finds no guest page. Only while a guest is being connected there is a neutral
  page without any name.

## For people who build

Your own automations can use what TARS knows. These names stay as they are:

- `sensor.tars_day_phase`, `sensor.tars_house_mode`, `sensor.tars_status`
- `sensor.tars_light_level`, `sensor.tars_light_warmth`
- `switch.tars_holiday`, `switch.tars_away`, `switch.tars_guests`, `switch.tars_party`, for the modes your home uses
- `tars.notify`, `tars.hold`, `tars.release`, `tars.play`
- a scene `scene.tars_…` for every light moment that is started with a tap, and the event `tars_switched`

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

Read on: [how TARS is built](docs/architecture.md), [what it does by itself](docs/features.md),
[light moments](docs/moments.md), [guest access](docs/guests.md), [taking over automations](docs/takeover.md),
[the interface](docs/home.md). To try it with an invented home, without touching your own, see
[the test environment](dev/README.md).

## Licence

[Apache License 2.0](LICENSE)
