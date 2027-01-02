# Setting up TARS with an AI

People can talk to the AI they already use, and it fills in what they would otherwise do page by page. There are two ways. Both carry the same thing, a
**proposal**, and both end at the same page, where a person looks at it and says yes or no.

| Way | How |
|---|---|
| Directly | The AI speaks to TARS through the MCP server of Home Assistant, at `/api/mcp/tars` |
| By copying | TARS gives a text to paste into any AI, the person pastes the answer back. Always works, also without any connection |

## How safe is it

What is light comes from outside, what is in the dark field happens in your Home Assistant. Through TARS, the only way from an AI to your settings is your yes, in
orange. The dotted line goes around TARS, more about it below.

```mermaid
%%{init: {"theme": "base", "themeVariables": {"fontFamily": "Helvetica, Arial", "fontSize": "15px", "lineColor": "#938b7f", "textColor": "#f2efe9", "titleColor": "#f2efe9", "primaryColor": "#3a3834", "primaryTextColor": "#f2efe9", "primaryBorderColor": "#6f695f", "edgeLabelBackground": "#1d1b18"}, "flowchart": {"rankSpacing": 40, "nodeSpacing": 28, "padding": 14, "wrappingWidth": 330, "subGraphTitleMargin": {"top": 8, "bottom": 14}}}}%%
flowchart TB
  accTitle: The way of a proposal from an AI
  accDescr: An AI comes in with your sign-in and gets three tools, or you paste its answer. TARS checks the proposal, it waits, and only your yes saves it.
  ai["<b>Directly</b><br>your AI app, with your sign-in"]:::outside
  copy["<b>By copying</b><br>any AI, without a sign-in"]:::outside

  subgraph home[" "]
    login["<b>Sign-in of Home Assistant</b><br>only administrators"]:::step
    gate["<b>TARS asks again at every call</b><br>an administrator? through the open entrance?"]:::step
    tools["<b>Three tools, no more</b><br>read the home, check a proposal, hand it over"]:::step
    fits["<b>Does everything fit?</b><br>what TARS does not know is refused"]:::step
    waits["<b>The proposal waits</b><br>nothing has changed"]:::step
    yes["<b>You read it and say yes</b>"]:::person
    saved["<b>TARS saves it</b><br>and you can undo it"]:::step
  end
  rest["<b>The rest of Home Assistant</b><br>TARS can't guard this"]:::no

  ai --> login --> gate --> tools --> fits
  copy --> fits
  fits --> waits --> yes --> saved
  ai -.-> rest
  class home field

  classDef outside fill:#e9dcc8,stroke:#cdb993,color:#241a10,rx:12,ry:12
  classDef step fill:#3a3834,stroke:#6f695f,color:#f2efe9,rx:12,ry:12
  classDef person fill:#ffc58f,stroke:#ffc58f,color:#241a10,rx:12,ry:12
  classDef no fill:#1d1b18,stroke:#938b7f,color:#f2efe9,stroke-dasharray:5 4,rx:12,ry:12
  classDef field fill:#1d1b18,stroke:#4a463f,color:#f2efe9,rx:18,ry:18
```

The same from a wish to the yes:

```mermaid
%%{init: {"theme": "base", "themeVariables": {"fontFamily": "Helvetica, Arial", "textColor": "#f2efe9", "actorBkg": "#3a3834", "actorBorder": "#6f695f", "actorTextColor": "#f2efe9", "actorLineColor": "#5b554c", "signalColor": "#c9c1b4", "signalTextColor": "#f2efe9", "noteBkgColor": "#ffc58f", "noteTextColor": "#241a10", "noteBorderColor": "#ffc58f", "labelBoxBkgColor": "#3a3834", "labelBoxBorderColor": "#6f695f", "labelTextColor": "#f2efe9", "loopTextColor": "#f2efe9"}, "sequence": {"mirrorActors": false, "actorMargin": 70, "width": 160, "height": 46, "messageMargin": 30, "boxMargin": 12}}}%%
sequenceDiagram
  accTitle: From a wish to a yes
  accDescr: You tell your AI what you want. It reads the home and hands over a proposal, which waits. You open it in TARS, see what will change and say yes. If the result is no longer the one you saw, nothing is saved.
  box rgb(29, 27, 24)
    participant You
    participant AI as Your AI
    participant TARS
  end
  You->>AI: The kitchen light should go off sooner
  AI->>TARS: Read the home
  TARS-->>AI: Names of rooms and devices, settings
  AI->>TARS: A proposal
  TARS-->>AI: It waits. Nothing has changed
  Note over You,TARS: From here on, only you
  You->>TARS: Open it, leave out what you don't want
  TARS-->>You: Exactly what will change
  You->>TARS: Yes, to exactly this
  alt The result is still the same
    TARS-->>You: Saved. You can undo it
  else Something has changed since
    TARS-->>You: Not saved. Look at it again
  end
```

**What is left for you to decide:**

- Directly, your AI app signs in to Home Assistant as you. TARS gives it three tools, but with this sign-in the app itself could do more, outside of TARS. Connect only an app you trust. By
  copying, it needs no sign-in at all.
- What an AI reads goes to whoever makes it: the names of your rooms and devices, and how TARS is set up. People, guests and cameras only once you allow it.
- An AI can be wrong. Read before you say yes. Afterwards you can undo it.

**Check it yourself:**

| What we say | In the code | Tried in |
|---|---|---|
| Three tools, and every call asks again who is there | [ai.py](../custom_components/tars/ai.py) | [test_ai.py](../tests/tars/test_ai.py) |
| What it must not see is in no answer | [proposal.py](../custom_components/tars/proposal.py) | [test_proposal.py](../tests/tars/test_proposal.py) |
| The yes only counts for exactly what you have seen | [ai.py](../custom_components/tars/ai.py) | [test_ai.py](../tests/tars/test_ai.py) |
| Only an administrator can say yes | [websocket.py](../custom_components/tars/websocket.py) | [test_real_strangers.py](../tests/dev/test_real_strangers.py) |

Found a way around it? [Tell us privately](../SECURITY.md).

## What an AI can and can't do

- **It can only propose.** There is no tool that switches, starts, saves, accepts or removes anything. A proposal is stored next to the settings and changes nothing.
- **Only administrators.** The tools exist only for an administrator who is signed in and active. For everybody else, for voice assistants and
  for requests without a person the API has no tools and says nothing. It never raises an error there: Home Assistant may merge all APIs, and TARS must not
  break the others.
- **Only through the open entrance.** The tools exist only for requests of the MCP server of Home Assistant, and only while it runs. Its address
  `/api/mcp/tars` keeps answering until Home Assistant restarts, also after the entrance is closed, so the tools check this themselves, at every call.
  A conversation agent or voice assistant gets nothing.
- **It never sees** people, who is at home, states of any device, notification services, network names, the Hue Bridge, guests, messages, or what other
  automations do. It does see names of rooms and devices, because it can't help without them. The page says so before anything is opened or copied.
- **It can propose every setting.** Also the finer points of a feature, light moments, room modes, scenes and the cover picture. A test sets a home up in every detail with one proposal
  (`tests/tars/test_proposal_finer.py`), so a new setting without a form for an AI fails there.
- **People, guests and cameras only if a person allows it.** That is a switch on the page, "People, guests and cameras", off until an administrator turns it on, and never part of a
  proposal. Until then none of them is told, and a proposal about them is refused in words. With it an AI sees the names of people and cameras and may propose who gets which messages, how
  guest access works, and which cameras film when. Switched off again, a proposal about them that is waiting no longer fits.
- **Never, with or without it:** pictures and recordings, who is at home, notification services, the name of the guest Wi-Fi as it is now, passwords and keys. A camera in a bedroom or a
  bathroom can only be chosen by the person.
- **It never answers for the person.** Saying yes, starting TARS, `others`, `huePaired`, `backup`, the start page, inviting a guest and switching on an extra are refused in words.
- What an AI app does with the login of an administrator *outside* these tools is not in the hands of TARS. The page says: use an app you trust.
- Text from an AI is data. It is shown as plain text, cut to its length, without signs nobody can see, and never as markup. A name without anything to see is a problem. Names that are in the settings already are never changed by this.

## The proposal

One JSON object, made to be written by an AI and read by a person. Names instead of ids where people know them, times as `"HH:MM"`. Everything except
`tars` is optional, and what is missing stays as it is.

```json
{
  "tars": 1,
  "say": "What this is and why, and what you had to guess, at most 500 characters",
  "rooms": [{ "name": "Living room", "floor": "Ground floor", "kind": "living", "devices": ["<id>", "<id>"] }],
  "names": { "<id>": "Reading lamp" },
  "lamps": { "<id of a socket>": true },
  "hidden": ["<id>"],
  "day": { "work": { "waking": "06:30" }, "free": { "waking": "06:45" }, "free_days": ["sat", "sun"] },
  "modes": { "holiday": true, "party": false },
  "quiet": { "from": "22:00", "to": "07:00" },
  "features": { "motion": { "on": true, "rooms": ["Hallway"], "minutes": 5, "each": { "Kitchen": { "after": 60 } } }, "follow": { "on": false } },
  "moments": {
    "Film night": {
      "room": "Living room", "icon": "film", "plays": "button",
      "groups": { "Above": ["<id>"], "Below": ["<id>"] },
      "steps": [{ "group": "Above", "at": 0, "takes": 3 }, { "group": "Below", "at": 2, "takes": 4 }],
      "looks": { "all": { "<id>": "off", "<id>": { "brightness": 15, "kelvin": 2200 } } }
    }
  },
  "room_modes": { "Bath": { "room": "Bathroom", "icon": "bath", "light": { "<id>": { "brightness": 20, "kelvin": 2000 } }, "candle": ["<id>"], "motion": "ignore", "empty": 15 } },
  "scenes": { "Living room": { "top": ["Cosy", "Reading"], "saved": { "Reading": { "light": { "<id>": { "brightness": 80, "kelvin": 3000 } } } } } },
  "picture": { "name": "sea", "animals": true },
  "language": "en"
}
```

- `rooms` is the whole list when it is there: a room that is not in it is gone, a device that is in none has no room. A room that keeps its name keeps its id,
  its icon, its groups and everything that hangs on it. A room that says nothing about `devices` keeps them. `kind` is one of the kinds the setup offers
  and gives a room its icon. A room that is there already keeps its own one, unless it is to be another kind of room than it looks like. `was` is the present name of a room that gets another one: it stays the same room and gets exactly the new name, also when only capital letters change. Names are compared without caring for capital letters, for signs nobody can see, or for how an accent is written. If two rooms have the same name, their `floor` has to tell them apart, or else the exact spelling.
- A room that goes away also leaves the options of the features (motion, climate, wake, guests, cameras). A camera whose last room goes no longer films. Light moments stay, they are the person's work.
- `groups` in a room is the whole list of its groups of lamps, by name. `places` says where a lamp is in the picture of its room, in percent from the left and from above.
- `day`: only the times that change. The phases come in their order, times after midnight belong to the night before. A time that is `null` is left out. `light` is the brightness and the
  warmth at each time, `hold`, `power` and `dusk` are those of the settings, `up` is `{"rooms", "from"}` or `null`.
- `null` takes away what can be missing: a room of its own in `each`, a time of its own, a light moment, a room mode, a saved scene.
- `moments` and `room_modes`: by their name, and only those that are named change. A new name is a new one, `name` inside gives another name, and the id stays, so that automations find it.
  Times are seconds. A light is `"off"` or `brightness` with `kelvin` or `rgb`, `with_the_day` in place of `brightness` goes with the light of the day. What a new one doesn't say gets a sensible
  value: one group with all lamps, all of them coming on together. Two of one name are told apart as "Name (2)".
- `scenes`: by room. `top` is the whole list of what stands on the page of the room, what is no longer in it waits first under "More". `saved` are the scenes that were saved in TARS. Those of Hue and
  of other apps can be sorted, and only be changed where they were made.
- With the switch for people, guests and cameras: `messages` (`{"Kim": ["danger", "urgent"]}`), and the options of `guests` and `camera` in `features`. No rooms for a camera means everything it
  sees. That never comes about because a room was left out.
- `features`: `on` and the options of docs/features.md, with rooms by name and devices by id. The two lists of `evening` are called `turn_on` and `turn_off`,
  because `on` switches the feature itself. A list replaces the present one, but keeps what the AI could not see, such as a hidden lamp. Its order says nothing.
  What `choreo` plays stands in `moments`. Whoever gets their first light moment gets the feature with it.
- `lamps` says for each socket whether a lamp is in it. One of Hue counts as a lamp until somebody says `false`, any other as none until somebody says `true`.
- The ids of Home Assistant are 32 characters long. An AI gets, and may use, only as much of the beginning as it takes to tell the devices apart, at least 4.
- Unknown fields, unknown devices and names that fit twice are **problems**, never guesses. All problems are told at once, each with where it is and what would be right, in
  English, so that the AI can correct itself: `rooms[2].devices[0]: there is no device "abc"`. What only follows from another problem is
  not told as well. One device named twice in `names` or `lamps` is a problem.
- At most 200 kB of text. An answer pasted by hand may have words or a code fence around the object.

## The tools

`custom_components/tars/ai.py`, registered with `llm.async_register_api` under the id `tars`, with the lifetime of the entry.

| Tool | Annotations | What it does |
|---|---|---|
| `tars_read` | read only | The guide (not every app loads the prompt) and the home for the AI: floors, rooms, devices (`id`, `name`, `kind`, `area`, what a lamp can do), the present settings **in the form of a proposal**, every feature with a sentence and its options, the kinds of rooms, the icons and pictures, and what became of the last proposal |
| `tars_check` | read only | Takes a proposal, stores nothing. Returns the problems, or what it would change in a few words |
| `tars_propose` | writes, not destructive, idempotent | The same check. Without problems it is laid before the person, in place of an earlier one |

The prompt of the API is the guide for the AI: do just what the person asks for, or else ask one thing at a time (rooms, devices, the day, features, what makes it special), suggest from what is there, never ask for passwords, never
claim that something is done: it is done when the person has accepted it in TARS. The text to copy is the same guide with the result of `tars_read` in it. Both come from
`ai.py`, so they can't drift apart.

## On the server

- `proposal_forms.py`: how every finer setting looks for an AI, both ways: `show` turns what is saved into what it reads, `take` turns what it writes into what is saved. Taking what was shown
  changes nothing. `plain.py`: names, times and lists in words.
- Scenes are not in the settings. What a proposal does to them stands beside the settings until the yes, is part of the seal, and is done by `Scenes.async_take`: all of it, or nothing. Undo brings them
  back unless somebody has changed a scene since.
- `proposal.py`: the schema, `read(text)` for a pasted answer, `apply(settings, inventory, proposal, parts) -> Settings`, `ways(settings, inventory, proposal)` with the result of every
  choice of parts, and `problems(...)`. It has no side effects. What comes out always passes
  `settings.check`, else it is a problem.
- The proposal waits in `Memory` under `proposal`: `{"id", "changes", "way": "mcp" | "copy", "at"}`. It is applied to the settings and the devices **as they are when the person says yes**,
  and saved only if this leads to exactly what the person has seen.
  What became of the last one is under `proposal_became`.
- Before the settings have been saved for the first time there is nothing to apply a proposal to: the tools and the paste say so, `tars/ai` answers `not_possible`.
- Commands, all for administrators: `tars/ai` (`{"copy": bool}` gives the text), `tars/proposal/paste` (`{"text"}`), `tars/proposal/accept` (`{"proposal", "revision", "parts", "seal"}`),
  `tars/proposal/decline` (`{"proposal"?}`), `tars/proposal/back` (the scenes as they were before this proposal), `tars/ai/open`, `tars/ai/close` and `tars/ai/allow` (`{"whole": bool}`). `proposal` is the id of the one the person has seen: a newer one is never accepted unseen. `tars/get` and `tars/subscribe` carry `proposal` and `ai`.
- `proposal`: `{"id", "way", "at", "say", "settings", "scenes", "parts", "seal", "fewer"}`. `settings` is the whole result, `scenes` what happens to the scenes of each room, `parts` the fewest parts that lead to it, `fewer` every other choice of
  these parts, each as `{"parts", "settings", "scenes", "seal"}`. If it no longer fits, `settings` and `seal` are null and both lists are empty. If it changes nothing, `settings` is the present state
  and `parts` is empty. It is worked out once and kept until the proposal, the revision, the devices, the scenes it speaks of or the switch are others.
- A `seal` is the SHA-256 value of the settings and scenes a choice leads to. It is no secret, it only names this result. The yes brings along the seal the person saw. TARS works the result out again, and if its
  seal is another one, for example because a lamp has come back since, nothing is saved: `conflict`.
- Accepting saves like a person does, with a label, so that undo works. `parts` are those of the page: `rooms`, `day`, `features`, `moments` (with room modes) and `page` (cover picture, language, scenes). The proposal has to fit
  as a whole. What a proposal means is worked out once, for the whole: a name in
  `features` always means the same room, also when the rooms are left out. A renamed room then keeps its old name and its place in the options, a new one is left out of them, and
  one that would have gone away stays in them. The same goes for devices.
- `ai`: `{"entrance": "open" | "closed" | "unavailable", "ours": bool, "whole": bool}`. `whole` is the switch for people, guests and cameras. Opening adds the integration `mcp_server` of Home Assistant, limited to the API of TARS and to administrators. An entrance
  that is there already stays exactly as it is: `/api/mcp/tars` works with it. One that is there but not running counts as `unavailable`, TARS doesn't touch it. Closing and removing TARS take away only an entrance that TARS opened and nobody has changed since.
- Logs say that a proposal came or was refused, never what is in it.

## The page

`<tars-ai>` in `setup/ai.ts`: in the setup after "With my AI", and in the settings under "AI access".

1. What the AI sees and what TARS never tells it, always in sight before anything is opened or copied. Then "Open the entrance" or "Copy it myself instead". Without the MCP server of
   Home Assistant only copying is offered.
2. Open: the address, that the AI asks to sign in to Home Assistant (only in an app one trusts), and the text for it. Below it a calm line that waits. An entrance TARS has opened can be
   closed right there.
3. The proposal waits wherever an administrator is. In the setup and in the settings a card leads to the review. On the overview of the home it stands there in a few words
   (`<tars-offer>` in `home/offer.ts`, the words in `core/brief.ts`): what the AI says about it, one line for each part with everything it touches, "Accept", and "Read all of it", which opens the whole
   review over the page. Undo is offered at once.
   - If it is about people, guests or cameras, or about something that can't be shown, there is no "Accept" on the card: it has to be read first.
   - The card fetches the settings only while a proposal waits, and only administrators get them. The yes names the seal of exactly what the card was made from.
4. The review has one block for each part with what changes, in the words of the pages people know: new rooms, rooms that go away, devices with the room they come from, the day as a band before and
   after, features that go on or off and each of their options, light moments and room modes as a picture, scenes by room. Every finer point has a row with what it was and what it will be
   (`core/review-finer.ts`). A switch leaves a block out. Below: "Accept" and "Decline", and "You can undo it afterwards."
   - What is shown is always the difference between the settings now and exactly what the switches as they are lead to. The names of rooms and devices are those of this result.
   - A block that is off is dimmed and shows what it would bring. One that is on but brings nothing without another one says which one it needs.
   - What changes where nobody has a switch for it, because the block is off or there is none, stands in one more card below: "This changes along with it". Guest access brings the mode
     "Guests" along, and a room that goes leaves the features.
   - If the choice changes nothing, it can't be accepted.
5. After the yes the setup goes on with the next page, so the person sees everything once more in peace. In the settings the undo is offered at once.

**Nothing goes unsaid.** `core/review.ts` compares the settings before and after. The compiler asks for a decision whenever the settings get a new field: shown, or never to be touched by an AI. If a
choice changes something that can't be shown, it can't be accepted. If guests can switch more than before, the review names each of these lamps, also when guest access itself goes on: before, it was
nothing. Then it also names the rooms without a door in between, which stay dark at night from then on.

**The devices come along.** News carry no devices. So before a new or changed proposal is shown, the page fetches them with `tars/get`, and shows both together. If that fails, nothing of the proposal is
shown until the connection is back. If a proposal still gives something to a device the page does not know, it can't be accepted.
