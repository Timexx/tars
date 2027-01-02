<h1 align="center">TARS</h1>

<!-- ha-marketplace:exclude-start -->
<p align="center">
  <a href="https://github.com/Timexx/tars/actions/workflows/checks.yml"><img src="https://github.com/Timexx/tars/actions/workflows/checks.yml/badge.svg?branch=main" alt="Checks: whether all tests pass right now"></a>
  <a href="https://github.com/Timexx/tars/actions/workflows/validate.yml"><img src="https://github.com/Timexx/tars/actions/workflows/validate.yml/badge.svg?branch=main" alt="Validate: whether Home Assistant accepts TARS as an integration"></a>
  <a href="https://github.com/Timexx/tars/releases"><img src="https://img.shields.io/badge/Version-1.3.0-c2702d?labelColor=2f363d" alt="Version 1.3.0"></a>
  <a href="#what-you-need"><img src="https://img.shields.io/badge/Home_Assistant-2026.12.2%2B-18a0d8?labelColor=2f363d&logo=homeassistant&logoColor=white" alt="Needs Home Assistant 2026.12.2 or newer"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/Licence-Apache_2.0-6e7781?labelColor=2f363d" alt="Licence: Apache 2.0"></a>
</p>
<!-- ha-marketplace:exclude-end -->

<p align="center"><b>A smart home that is ready to live in.</b></p>

<p align="center">
  One beautiful page for everybody at home, with the automations already included. TARS runs in Home Assistant.<br>
  You see what is happening at home right now, and what comes next.
</p>

<p align="center">
  <img src="docs/pictures/hero.webp" width="900" alt="Two views of TARS in the evening. Your home: everything on one page, with light on in five rooms. Guest access: the phone of a guest, with the light of their own room only">
</p>

<!-- ha-marketplace:exclude-start -->
<p align="center">
  <a href="https://my.home-assistant.io/redirect/marketplace_repository/?owner=Timexx&repository=tars&category=integration"><img src="https://my.home-assistant.io/badges/marketplace_repository.svg" alt="Open TARS in the Marketplace of your Home Assistant"></a>
</p>

<p align="center">English · <a href="docs/readme.de.md">Deutsch</a></p>
<!-- ha-marketplace:exclude-end -->

## Why TARS exists

You come home with your hands full, and the light in the hallway should go on. Home Assistant can do that, like almost
everything. But setting it up is complicated and takes a lot of time: the automation, the exception for the night, the
page where everybody controls the light. Then comes the next room.

I had this problem, and so did my friends. So I built a ready-made solution: install TARS, answer a few questions, and
your smart home is running.

<table>
  <tr><td><b>Quick to set up</b></td><td>TARS finds your rooms and devices and suggests the rest. You change what doesn't fit, and start.</td></tr>
  <tr><td><b>Automations included</b></td><td>Light, waking up, guests, cameras, air: you switch on what you want instead of building it.</td></tr>
  <tr><td><b>Beautiful and easy to understand</b></td><td>One page with clear words and large buttons. There is no dashboard to put together.</td></tr>
  <tr><td><b>You see what is happening</b></td><td>Where the light is on, who is staying over, and what needs somebody.</td></tr>
  <tr><td><b>You see what comes next</b></td><td>At 21:30 the light gets calmer, at 22:45 the night begins, at 06:15 the light wakes you.</td></tr>
</table>

*All pictures show an invented home.*

## What comes with it

<table>
  <tr><td><b>Somebody stays over</b></td><td>They scan a code, and their phone has the light of their room. No account, no app.</td></tr>
  <tr><td><b>Getting up</b></td><td>The light in the bedroom gets brighter for 20 minutes, slowly, until it is time. Sleeping in tomorrow takes one tap.</td></tr>
  <tr><td><b>Hands full</b></td><td>The hallway lights up when you come in, and goes dark again when nobody is there.</td></tr>
  <tr><td><b>Through the day</b></td><td>Lamps get warmer and calmer as the day goes on. Nobody has to think of it.</td></tr>
  <tr><td><b>Reading late</b></td><td>You switched on the lamp yourself, so it stays on: for an hour, until night or until morning, as you prefer.</td></tr>
  <tr><td><b>Film night</b></td><td>One tap, and the lamps go down one group after the other.</td></tr>
  <tr><td><b>You are away</b></td><td>In the evening your home looks lived in, and your phone tells you if something moves. With a camera it shows you what.</td></tr>
</table>

You build none of this. You choose what you want, and each of these can be switched off on its own.

**[See all functions](docs/functions.md)**

## Your home, for everyone in it

Many smart homes have one person who knows how everything works. Everybody else asks that person, or feels for the
switch in the dark. TARS is for the others too: for whoever is cooking, and for the friend on the sofa bed.

What is on, what needs somebody, and what comes next today. A lamp is called lamp, a time is a time, and every button is
large enough for a thumb. In English and German, on the phone, on a tablet and on a large screen.

<p align="center">
  <img src="docs/pictures/phones.webp" width="900" alt="Three phones in the evening. Overview: a guest, the light in each room, and what comes next today. One room: light moments, scenes, lamps and the light of the whole living room. Guest access: brightness and four scenes for their own room only">
</p>

Everybody who signs in to your Home Assistant can use it. Only administrators can change how it works.

## A picture that lives with your home

You come home and switch on a light, and on the tablet in the hallway a window lights up in a little hut as well. Choose
a picture for your home page that suits you. There are nine, from the mountains to the string lights, and none of them
ever stands still.

<p align="center">
  <img src="docs/pictures/covers.webp" width="900" alt="All nine cover pictures: mountains, sea, forest, dunes, northern lights, open door, synapse, arc of the day and string lights">
</p>

Each one shows how things are at home, in real time. When a light goes on or the sun goes down, the picture goes along.
You don't have to do anything for it.

<p align="center">
  <img src="docs/pictures/covers-moments.webp" width="900" alt="The forest on the home page at four times: in the afternoon with sun between the trees, in the evening with light in the hut, at night with an owl in front of the moon, and in the snow with a penguin">
</p>

| At your home | In the picture |
|---|---|
| **A lamp goes on** | The sky takes on some of its colour. In the forest a window lights up, on the string lights the bulb of that room. |
| **The sun goes down** | It becomes evening there too, then night. The wolf howls, and the northern lights dance over the lake. |
| **In the evening all lights are off** | The picture gets darker and calmer. |
| **It snows, or will soon** | A penguin with a scarf stands in the forest, up to two days ahead. On the sea, icebergs drift by. |
| **You are away** | A hut stands in the landscape, and there is light in it whenever there is light at your home. |

<p align="center">
  <img src="docs/pictures/covers-live.webp" width="900" alt="Rooms get light one after the other, and on the string lights the bulb of each room begins to glow in the same colour. Then all lights go off">
</p>

An administrator chooses the picture in the settings under **Cover picture**, and everybody at home sees it. If you
prefer it plain, stay with your light alone. For the snow, TARS reads the weather report in your Home Assistant.

## The light goes down like in a cinema

A light moment brings the lamps of a room on or down one group after the other, each with its own light. You put it
together on a picture of your room and watch it there first. Then it starts with a tap, or whenever the light in the
room goes on.

<p align="center">
  <img src="docs/pictures/film.webp" width="900" alt="The page where you put a light moment together, on a tablet. It plays: the lamps above go down first, then those in the middle, and at the end the strips turn red and blue">
</p>

## Guests feel at home

A friend stays for the weekend. They scan a code on your phone, and theirs greets them by name and has the light of
their room: bright, cosy, for reading, for the night. They choose when it goes off and when it wakes them.

They see their room and the rooms you add, nothing else. After one to six days it ends by itself. The next time, one
tap on their name is enough. This is called secure guest access, and [here is what protects it](docs/guests.md).

<p align="center">
  <img src="docs/pictures/guest-code.webp" width="900" alt="How a guest gets in: you show a code on your phone, your guest scans it and has the light of their room, without an app or an account">
</p>

## Air that speaks up

TARS tells you when a room has been too damp or too dry for a long time, not after every shower. And it says whether
opening a window would help right now, because sometimes the air outside is damper.

<p align="center">
  <img src="docs/pictures/climate.webp" width="900" alt="On the tablet the climate of every room, with the advice to open a window in the bathroom. On the phone the bathroom: temperature, humidity, the last 24 hours, and that ten minutes are enough">
</p>

## You see what moved

Something moves while nobody is at home? If you have cameras, the message on your phone already carries the photo, and
the video follows a moment later. Whoever has looked ticks it off, and it is done on every phone.

It works with the cameras in your Home Assistant, whoever made them. Videos are silent unless you want sound. A guest's
room is not filmed while they stay. You choose who may see the recordings and how long they are kept. And should you
ever need them for the police, TARS puts everything into one file.

<p align="center">
  <img src="docs/pictures/cameras.webp" width="900" alt="A report of the camera in the hallway, on the tablet and on the phone: the recording, buttons to tick it off, export or delete it, and the list of all reports">
</p>

## Something only your home has

The bins go out tonight, and the palm in the living room needs water. TARS can't know everything that matters to you. So
you can add parts of your own: a card, a window with more behind it, an entry under "Coming up". They are called
**extras**, and you find them in the settings.

| You wonder | With extras |
|---|---|
| **Do I have to be able to program?** | No, your AI can build it. TARS has a text for it that you only add your wish to. If you would rather do it yourself, there is a template. |
| **Does an update take it away?** | No. An extra lies in a folder of its own, and no update of TARS touches it. |
| **What can it do?** | Everything you can. It knows your rooms and devices, switches lights and sends messages. So only switch on what you know. |
| **Where do I see it?** | Where you want it. You drag it above or below your rooms. |
| **And if it has a mistake?** | Then only this extra takes a break. A tap shows you what went wrong. |

[This is how to build one](docs/extras.md). An integration you have made yourself can bring its own page along, too.

## What you have stays

Your home works already, and you put time into it. So:

- Nothing is switched before you start TARS.
- TARS shows which automations switch the same lamps. It takes over one only after your yes for exactly that one. The
  old one is switched off, never deleted, and one tap brings it back.
- What reacts to smoke, water, gas or a break-in stays on.
- Your rooms in Home Assistant are read, never changed. What you change in TARS can be undone.
- If you remove TARS, it switches your automations on again, names any it can't, and gives you your start page back.

## What TARS does not do

- It is no alarm system. It tells you that something moves, but it calls nobody, and it never opens a lock.
- It connects no devices. What works in Home Assistant works in TARS.
- It is young. Make a backup first: TARS offers one before it starts.

## What you need

- Home Assistant 2026.12.2 or newer, with lights that already work in it. Philips Hue is welcome, but not needed.
- For light on motion a motion sensor, for the air a humidity sensor.
- For messages the Home Assistant app on your phone.
- For recordings a camera in your Home Assistant. TARS films by itself. If UniFi Protect, Reolink or Frigate records as
  well, it takes the better video from there. So far these three have only been tested with simulated devices.
- For guests an address of your Home Assistant that can be reached from outside with HTTPS, or Home Assistant Cloud.

<!-- ha-marketplace:exclude-start -->
## Install it

1. Use the button at the top. Or open **Settings**, **Marketplace**, **Add from link** in Home Assistant and paste
   `https://github.com/Timexx/tars`. Home Assistant may first ask you to connect a free GitHub account.
2. Install TARS. If Home Assistant asks for a restart, do that first.
3. Add TARS when it asks, or later under **Settings**, **Devices & services**.
4. Open **Set up TARS** in the sidebar.
<!-- ha-marketplace:exclude-end -->

## Set it up

TARS looks around first and suggests rooms, devices and your day. You correct what doesn't fit, one question at a time.
There is nothing to program. You can stop at any point and go on later, also on another device.

<p align="center">
  <img src="docs/pictures/setup-rooms.webp" width="900" alt="The setup on a tablet shows the rooms TARS has found, by floor">
</p>

If you would rather say it than tap it, [your AI can set up everything](docs/ai.md): rooms, your day, every feature, scenes
and light moments. Say "the kitchen light should go off sooner", and the suggestion waits on your overview. You read what
changes, leave out what you don't want, and say yes or no. Until then nothing happens.

## Your home stays yours

- TARS runs inside your Home Assistant. It has no cloud, no account and no tracking.
- Recordings stay on the disk of your Home Assistant. Your AI never sees them.
- Messages go the way the Home Assistant app sends them. A photo in them is loaded straight from your Home Assistant.
- Your AI only learns something if you ask it for help: the names of rooms and devices, and how TARS is set up. People,
  guests and cameras stay out of it unless you allow them. TARS never tells it who is at home, who your guests are or
  what your messages say. If you connect it directly, it asks you to sign in to Home Assistant. Only do that in an app
  you trust, as with your sign-in it could do more than TARS allows.
- Strangers find no guest page. While a guest is connecting there is one page, and it names nobody.

## Tested with every change

Light that stays off is annoying, and guest access has to hold. So every change goes through all of this before it
reaches you:

- **More than 4,000 unit and integration tests:** light, times, messages, guests, cameras, and the nights when the clocks
  change.
- **A real Home Assistant with invented homes.** TARS is set up, started, restarted and removed there. Guests come and
  go, cameras film, and strangers must find nothing.
- **A search for private things.** Nothing goes in with a password, a key or the address of a real home.

You can [watch it on GitHub](https://github.com/Timexx/tars/actions) and [run it yourself](dev/README.md).

## Questions

<details>
<summary><b>Do I have to give up my dashboards?</b></summary>

No. TARS is one more page. At the end of the setup it asks whether it should be your start page, and you can change that
at any time.
</details>

<details>
<summary><b>I switch a lamp at the wall. Does TARS mind?</b></summary>

No. People win. What somebody switches by hand stays that way for as long as you have chosen, no matter whether it was
the wall, a remote or another app.
</details>

<details>
<summary><b>What happens when a lamp had no power?</b></summary>

Many lamps shine brightly when they get power again. You choose what happens then: in rooms with a sensor TARS goes on as
usual, or the light stays on.
</details>

<details>
<summary><b>Does it work without internet?</b></summary>

The light and the page at home: yes. Messages to your phone and the page for guests need a connection.
</details>

<details>
<summary><b>How do I get rid of it?</b></summary>

Delete TARS under <b>Settings</b>, <b>Devices &amp; services</b> first, then remove it in the Marketplace. Your
automations are switched on again. Recordings of your cameras are not deleted: they are then in the media folder under
<b>TARS recordings</b>, for everybody who signs in to your Home Assistant.
</details>

## Take part

The best ideas come from living with it. "My father looks for the switch in the wrong place" is as useful as a finished
fix.

- **Something is odd, or missing?** [Write it down here](https://github.com/Timexx/tars/issues/new/choose). Under <b>TARS
  settings</b>, <b>Help</b> there is a report to paste, [without names, addresses or times](docs/report.md).
- **You found a security hole?** [Tell us privately](SECURITY.md).
- **You like to build?** [Make an extra](docs/extras.md), or let [your own automations use what TARS knows](docs/build.md).
  There is [an invented home to try things in](dev/README.md).
- **TARS makes your evenings nicer?** A star helps others to find it.

TARS is made in spare time, so an answer may take a few days. It was built with the help of AI, and a person decides
what goes in.

## Licence

[Apache License 2.0](LICENSE)

<!-- ha-marketplace:exclude-start -->
<p align="center">
  <a href="https://my.home-assistant.io/redirect/marketplace_repository/?owner=Timexx&repository=tars&category=integration"><img src="https://my.home-assistant.io/badges/marketplace_repository.svg" alt="Open TARS in the Marketplace of your Home Assistant"></a>
</p>
<!-- ha-marketplace:exclude-end -->
