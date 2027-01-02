# The interface of TARS

What people see every day. The setup and the settings are described in [voice.md](voice.md) and [architecture.md](architecture.md);
this is about the home itself: start, rooms, climate, technology.

## Two entries in the sidebar

| Entry | Address | For whom |
|---|---|---|
| **TARS** | `/tars` | everybody who is signed in. Appears once the setup is finished |
| **Set up TARS**, later **TARS settings** | `/tars-settings` | administrators |

## Where it comes from

- `tars/camera` tells who may see the cameras what they have recorded, and everybody else nothing at all ([cameras.md](cameras.md)).
- `tars/home` (websocket, everybody who is signed in) says which rooms and devices there are, and what TARS knows: modes,
  the day, holds, messages. It is told again whenever one of these changes. Nobody gets a device they may not see.
- What the devices are doing comes from the states of Home Assistant, which the panel has anyway.
- Switching goes straight to Home Assistant (`light.turn_on` and so on), in the name of the person. So the rights of
  Home Assistant apply, and history shows who it was.
- Types: `frontend/src/core/home.ts`. Reading states: `core/live.ts`. Switching: `core/hand.ts`. Colours: `core/tone.ts`.
- Every part of the page gets one object, `ctx` (`home/ctx.ts`), and draws from it. It never keeps a copy of a state.

## How it is laid out

Phone: one column. From 900 px on two halves: on the left the large statement, always in view, on the right the content.

- **Left:** TARS, one statement ("Good evening."), one line below, one main button, what comes next today. Behind it the light of
  the home, or a cover picture, see below.
- **Right:** the tabs Overview · Rooms · Climate · Technology, and the content below.
- **A room** takes the place of the right half. On the left it has the room as its statement. On a phone it lies on top.
- **A single device** opens in a sheet, from below on a phone, from the right on a wide screen (`<tars-sheet>`).

## Rules for the look

1. **Calm.** Areas with a background are only for what can be touched. No card inside a card, nothing is said twice.
2. **Few words.** One card: a name, one state. Reasons and single values are in the sheet.
3. **The grid.** Cards beside each other begin at the same height and are equally high. A heading stands above the whole
   width, never only above one column.
4. **Use the width.** The number of columns follows the space there is (container queries): 1, from 640 px 2, from 1040 px 3,
   from 1440 px 4. No fixed maximum with an empty area beside it. The last card fills the row if only one is left.
5. **Warm means on.** Orange (`--warm`) is only for something that is on: symbols, switches, light. Amber (`--amber`) needs
   attention. Green is "all right". White areas are for one thing per page: the main button, and what is chosen.
6. **Icons** are single-coloured, from `ui/icons.ts` (Material Design). No emoji. No fields or menus of the browser.
7. **Touch:** everything is at least 44 px high. What can be dragged also works with the keyboard and has a name for
   people who can't see it.
8. **Motion** is part of every new thing from the beginning, see below. Off with "reduce motion".
9. **Every text in English and German**, in `core/texts*.ts`, after [voice.md](voice.md).
10. **Undo instead of asking.** Whatever switches more than one thing says what happened and offers a way back.
11. **At most one question at a time.** What waits for an administrator stands on the overview: first the proposal of their AI ([ai.md](ai.md)), in a few words
    with a yes and all of it one tap away, then whether Home Assistant should open with TARS.

## How it moves

Everything is made of the same material. The pieces are in `ui/motion.ts`, nothing invents curves of its own.

- **It answers at once.** Whatever is pressed gives way a little (`:active`, 120 ms) and swings back (`--spring`). A switch
  shows its new state without waiting for the lamp. In the app of Home Assistant the phone taps back (`haptic`).
- **It glides from where it was.** Cards that move up slide there (`Glide`). The marked tab wanders. The dock grows.
- **Nothing vanishes under a finger.** A room that was switched off stays on the overview for three seconds, fades, and
  then the others move up (`Lasting`).
- **It comes from somewhere.** A room opens out of the card that was touched and goes back there. Tabs lie beside each
  other. A sheet comes from below, and what is behind it steps back.
- **Light behaves like light.** It runs into the tile when it goes on, and ebbs away in its own colour. One colour turns
  into the other (`flow`), it never jumps. Behind the large statement lies the light of the home: soft, without an edge,
  brighter when the rooms are brighter. It drifts slowly and never stands still.
- **While a finger moves, nothing lags.** No transition on what is being dragged.
- **Parts of a page come one after the other** (`cascade`), a changed sentence comes into focus (`swap`).
- 120 ms to give way, about 500 ms to settle, 900 ms for colours, 1.4 s for the light in the background.
- Only `transform`, `opacity`, `scale` and colours move all the time. Width and height only once, for a single element.

**Times** are those of the clock at home (`core/clock.ts`), wherever the phone is right now.

## The parts

**Overview.** Only what matters now: messages that need somebody, rooms with light on, what is running (music, climate,
vacuum, a moving blind, whatever goes off by itself soon). Nothing on: one calm sentence. From the evening before until it
is over, the waking light, with a switch to sleep in for once. While everybody is away, one card says whether TARS is
watching, what has moved, and when the home looks lived in. Who may see the cameras also finds here what they have recorded, until it has been ticked off.

**Rooms.** All rooms by floor. A card has the name, what is on, a switch and brightness: the card itself is the slider,
its filling is the brightness in the colour of the light. A tap opens the room.

**A room.** Its room modes first, a tile each: off it says what will happen, on it says since when and how it ends. Then light moments, then scenes, in one row on a phone and in two with more space. A moment that takes a while shows until when, with a
line that ebbs away. The switch of a room with a light moment of its own plays it: the switch shows at once where the light is going, the tiles
light up one after the other as the lamps do. If the moment can't be played, the lamps go on the usual way. Lamps by group ("Sofa corner"), each a tile with the same slider. A tap marks a lamp, several
can be marked, the icon switches it. The dock at the bottom works on what is marked, or on the whole room: on and off,
brightness, the colours used last, plus for a new one. A strip with several colours gets a wheel with one point per part.
Then blinds, climate, other devices, the waking light in its room, and one line about what TARS does here by itself.

**All scenes** of a room are behind the last chip (`home/scenes.ts`, `scenes.py`). On the page of the room stand those people want there, "More" holds the others.

- **Places are fixed.** Nothing is sorted by what was used last. People drag: with a mouse after 6 px, with a finger after holding for a moment or by the handle, with the arrow keys. It is the same for everybody.
  New scenes move nothing: one saved here comes last on the page of the room, one of another app waits first under "More". A scene that is missing keeps its place.
- **In their colours.** Each has a small ball and a tint made of what its lamps will look like, at most five colours. Of a scene of Hue and of Home Assistant TARS reads that, even without a paired bridge.
  Where it knows nothing, there is no colour: never an invented one. People only see the colours of lamps they may see.
- **Save the light as it is now:** a name, and other rooms with light on if they belong to it. It is an ordinary `scene.…` in Home Assistant. Those saved in TARS can be renamed, get the light of now, and be
  deleted, with undo.
- A scene for several rooms stands where most of its lamps are, and says which other rooms it switches.

**A device** that may go off by itself (`timer`) has the usual times as buttons and a slider for every other. For something
that is off it says "Switch on for". While the time runs: when it goes off, a line that ebbs away, longer, leave it on.

**A blind** is a window one pulls it down in. What is drawn is where it really is, a dashed line where it is going, and below how many seconds are left. Two phones show
the same. Where the blind has a lock, the switch at the wall can be locked there.

**Another time for once.** The row of the waking light and the one of the evening open a sheet, only the switch on them switches. Waking: a house under the sky, the sun is the
time and can be pulled, below it the next fourteen days, a dot on those that are different. Evening: a string of lights that is the time itself, what shines on it is when the lamps
shine. "As usual", "Longer", "Not today", and below every lamp by itself. Both lead to the settings for every day.

**Climate.** First what would help right now, at most three things, or one calm line when the air is good everywhere. Then
outside and every room as a list: temperature, humidity, the line of the last 24 hours, and in words the most important thing
(damp, open since, heats to), else lowest and highest. Below it everything that heats or cools.

The calm line comes only if no room that anything is known of is damp, dry, cold or hot, and none is as damp right now as
after a shower, also where TARS watches the air. The humidity of one room at least has to be known. The garden does not count.

- A tap on a room, here or on the page of the room, opens its air: both values, both lines in one picture for a day or a week, the
  values of any moment under the finger, what would help and why, what is open, the target of its heating, outside, and which device
  measured it. Where TARS watches the air, a line shows what is good and where a whole day in this room was.
- What would help is reckoned in `core/air.ts` with the water in the air, not with percentages: at 4 °C and 90 % it is far drier outside than in a
  bathroom at 23 °C and 70 %. When airing would not help, it says so. It says that it is drier outside only when it has reckoned
  that, with temperature and humidity inside and outside; else only that airing may help. It also sees heating with something open,
  something that is open for long in the cold, and when fresh air cools. It only says so: nothing is switched and nobody gets a message.
- Outside (`outside` in the home) is a sensor in a room with the icon of a garden, else the weather report of Home Assistant. The
  water in the air is reckoned from two values of one of them, never one of each: where the garden does not measure both, from
  the weather report, while the page goes on showing what the garden measures.

**Technology.** What can't be reached, weak batteries, doors and windows, sockets and other devices, and the cameras with their live picture. Administrators find
the settings here.

**Cameras.** One dialog over whatever page one was on (`/tars/camera`, `/tars/camera/<report>`): the picture on top, on a wide screen beside the list, then the reports and the
export. Closing it leads back. Only one live picture runs at a time. Whoever may not see the cameras finds none of this, and an address of it leads to the overview. See
[cameras.md](cameras.md).

**The editor for light moments** (settings) is a workbench, made for up to thirty lamps in one room. On large windows nothing scrolls but the list of
lamps: one line with the name and the way on or off, below it the room as a picture with its lamps where they are (they can be moved, and the picture can be
hidden), one line of tools, and the rest of the window belongs to the list. Beside it what is chosen, with everything that can be changed.

- **The list.** One narrow row for each group with its light over time, and one for each lamp when the group is open. With up to twelve lamps they are open from
  the beginning. Its head and "All together" stay in sight.
- **Order.** Lamps and groups are dragged by their name: a line shows where they go, the name on the pointer says into which group. Between two groups, or on
  "New group", a new one begins. With a finger by the handle, with keys Alt and up or down. Rows slide to their new place.
- **Several at once.** Shift or Ctrl and a click. What is changed then holds for all of them, and they are dragged together.
- **Groups by hand.** "New group" at the end of the list: tap the lamps, in the list or in the picture, give it a name. The groups a room has in the settings are
  a short cut. "Split up" puts every lamp on its own, "Join" makes one of two, the name is changed where it stands. Times are never lost by any of it.
- Everything is saved at once and can be taken back. On phones the picture stays on top and the list is as long as it is.

**Room modes** (settings). A list by room, and for a new one ideas that fit what the room has. On the page of one: name, icon, the lamps with a slider each and the warmth,
what motion does, and the end. "Try it" shows the light in the room, and takes it back.

**Functions** (settings). A card for each. Later on people come here to change something, so a tap on the card opens its page, and only the switch on it switches.
The same switch is at the top of the page behind it, and the way back leads to where the card was. During the setup the whole card is the switch: the questions follow by themselves.

**The page of a feature** (settings and setup, `setup/box.ts`) is always built alike, whatever it asks:

1. One card with the name, the switch and the picture. The picture begins where the second column does, and stands above the name below 540 px. In the setup there is no switch: people have just switched it on.
2. Below it cards on two equal columns (one below 760 px), 14 px apart. One card, one question, its heading at the top. Two beside each other belong together, have the same
   height and both a line below the heading or none, so that their controls begin at the same height.
3. A card takes both columns (`wide`) when it holds rooms with their lamps, and when it would be alone in its row. No row ends with a hole.
4. In a card: what it is on the left, what changes it on the right (`line`). Rooms below each other in three columns: the name, the lamps, all of them at once (`roomLine`).
   If the question is a switch itself, the heading is the switch (`turn`), and what belongs to it follows below while it is on.
5. Nothing stands loose between the cards, and no card stands in a card.

6. **Few questions.** Two to four cards are in sight: what people change often. What is right without them is behind one line "More", which says what is in there, and shows a dot when somebody has changed
   something (`finer` in `setup/page.ts`). Something that would have no effect right now is not shown at all. Before a new card: does it fit into one that is there? During the setup there is no "More" on these pages.

The cameras follow the same grid. New features get no layout of their own.

**Extras** (settings). What people have built themselves, see [extras.md](extras.md). A card for each with its own picture in it: the extra itself, small, and nothing in it can be pressed.
The card is a light surface all the way round this picture, so it is seen where it begins and ends. Something new waits on top until somebody has decided. Before it is switched on, one page says what it reads and what it does.

- **Order.** On the page of an extra, and below the list: the page as a small picture, the extras as rows, "Your rooms" as the fixed point. Drag a row, on a phone by its handle, or use
  the arrow keys. It can be undone.
- **On the pages** an extra is drawn in an element of its own (`<tars-extra>`), apart from TARS: what goes wrong in it stays there. Cards that follow each other share a row. One that has nothing to say takes no room.
- **Broken.** A calm card in its place. With a tap administrators see what went wrong, in which file and line, and can copy it. Nobody else is told more than that it takes a break.

**House mode.** The button beside the main button. Only modes this home uses. Below them "Just for today": "Night now" in the evening, "We are up" in the morning, only for who may.

## Cover pictures

Behind the large statement lies the light of the home and nothing else, unless an administrator chooses a picture in the settings
("Cover picture", the second entry). It then is there for everybody, on the home page and its tabs, but not in a room, which has
its own light. Five show nature: mountains, sea, forest, dunes, northern lights. Four are light and shape: an open door, the synapse,
the arc of the day, string lights. Everything is drawn in code (`frontend/src/scenery/`), there are no image files.

- **Each one has a feeling** and is staged for each device: `CAMERA` in `scenes.ts` says which part of a picture a high, a flat and a
  wide place shows, the others are built anew for each. It fills the place to its edges, stays calm behind the words and runs out
  into the page. On a phone the words stand below it.
- **It goes with the home.** The sky takes some of the colour of the lamps. The windows of the hut and the bulbs on the string
  shine where a light is on, each bulb in the colour of its room. In the forest the hut is always there, in the others while
  everybody is away. In the evening without any light on, a picture is darker, the sun almost gone.
- **It goes with the sky.** Day, dusk and dark follow the height of the sun, snow the weather report of Home Assistant: falling
  now, or expected today or within two days (`sky.py`). Without a report it never snows. The server only asks while a picture that shows it is chosen.
- **Who comes with the snow:** a penguin in the mountains, the forest and at the lake with the northern lights. On the sea icebergs and floes drift
  by, over the dunes a caravan passes with blankets over the humps. On other nights a wolf, a whale, an owl, a moose and the
  caravan. "Show animals" switches them off.
- **The synapse** (`flow` in the code) is waves that seem to think: they gather where the attention is, which moves on like eyes do, and thoughts run
  outwards from there as soft brightness. No sparks, nothing that glitters. Where lines come together each one gives less light, so it stays warm and never
  burns out to white.
- **It never stands still**, at no time of the day and however long nobody touches the page. Calm is enough: in the quietest pictures one or two
  percent change within four seconds. Clouds always go with the wind, mist drifts through the valley, sand blows off the crest. Only with "reduce motion" nothing moves.
- **It is sharp.** What is painted has a dot for every dot of the screen, also after the window has become larger (`fit` in `scenery.ts`).
- **Old tablets.** What stands still is a layer of its own and painted once, only what moves is painted again. The two that are
  painted all the time (northern lights, synapse) do so less often on a slow device.
- **Nothing about the home is in the drawings.** They only get numbers and choices, colours come in as variables. Files of the
  interface can be loaded by anybody.

All of them beside each other, without Home Assistant: `npm run preview:dev`, then `/?view=scenery&format=phone&sky=dusk&snow=now`,
see `preview/scenery.ts`. In the played home: `/?home=house&picture=forest&sky=dark`. At another time of the day: `&at=2027-01-07T20:40`, with a sheet open: `&open=wake`,
`&open=evening` or `&open=living_blind`.
