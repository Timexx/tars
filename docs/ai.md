# Setting up TARS with an AI

People can talk to the AI they already use, and it fills in what they would otherwise do page by page. There are two ways. Both carry the same thing, a
**proposal**, and both end at the same page, where a person looks at it and says yes or no.

| Way | How |
|---|---|
| Directly | The AI speaks to TARS through the MCP server of Home Assistant, at `/api/mcp/tars` |
| By copying | TARS gives a text to paste into any AI, the person pastes the answer back. Always works, also without any connection |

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
- **It never answers for the person.** A proposal that touches `others`, `huePaired`, `backup`, the start page, people and their messages, or guests is refused in words.
- What an AI app does with the login of an administrator *outside* these tools is not in the hands of TARS. The page says: use an app you trust.
- Text from an AI is data. It is shown as plain text, cut to its length, without signs nobody can see, and never as markup.

## The proposal

One JSON object, made to be written by an AI and read by a person. Names instead of ids where people know them, times as `"HH:MM"`. Everything except
`tars` is optional, and what is missing stays as it is.

```json
{
  "tars": 1,
  "say": "Short: what this is and why, at most 300 characters",
  "rooms": [{ "name": "Living room", "floor": "Ground floor", "kind": "living", "devices": ["<id>", "<id>"] }],
  "names": { "<id>": "Reading lamp" },
  "lamps": { "<id of a socket>": true },
  "hidden": ["<id>"],
  "day": { "work": { "waking": "06:30" }, "free": { "waking": "06:45" }, "free_days": ["sat", "sun"] },
  "modes": { "holiday": true, "party": false },
  "quiet": { "from": "22:00", "to": "07:00" },
  "features": { "motion": { "on": true, "rooms": ["Hallway"], "minutes": 5 }, "follow": { "on": false } }
}
```

- `rooms` is the whole list when it is there: a room that is not in it is gone, a device that is in none has no room. A room that keeps its name keeps its id,
  its icon, its groups and everything that hangs on it. A room that says nothing about `devices` keeps them. `kind` is one of the kinds the setup offers
  and gives the icon of a new room. Names are compared without caring for capital letters. If two rooms have the same name, their `floor` has to tell them apart.
- A room that goes away also leaves the options of the features (motion, climate, wake, guests). Light moments stay, they are the person's work.
- `day`: only the times that change. The phases come in their order, times after midnight belong to the night before.
- `features`: `on` and the options of docs/features.md, with rooms by name and devices by id. The two lists of `evening` are called `turn_on` and `turn_off`,
  because `on` switches the feature itself. A list replaces the present one, but keeps what the AI could not see, such as a hidden lamp.
  `choreo`, `guests` and `sound` can only be switched on or off, for the first two as a wish: the person sets them up. `simulation`, `guard` and `wake` may
  be proposed like any other.
- Unknown fields, unknown devices and names that fit twice are **problems**, never guesses. All problems are told at once, each with where it is and what would be right, in
  English, so that the AI can correct itself: `rooms[2].devices[0]: there is no device "abc"`.
- At most 200 kB of text. An answer pasted by hand may have words or a code fence around the object.

## The tools

`custom_components/tars/ai.py`, registered with `llm.async_register_api` under the id `tars`, with the lifetime of the entry.

| Tool | Annotations | What it does |
|---|---|---|
| `tars_read` | read only | The guide (not every app loads the prompt) and the home for the AI: floors, rooms, devices (`id`, `name`, `kind`, `area`, what a lamp can do), the present settings **in the form of a proposal**, every feature with a sentence and its options, the kinds of rooms, and what became of the last proposal |
| `tars_check` | read only | Takes a proposal, stores nothing. Returns the problems, or what it would change in a few words |
| `tars_propose` | writes, not destructive, idempotent | The same check. Without problems it is laid before the person, in place of an earlier one |

The prompt of the API is the guide for the AI: ask one thing at a time (rooms, devices, the day, features), suggest from what is there, never ask for passwords, never
claim that something is done: it is done when the person has accepted it in TARS. The text to copy is the same guide with the result of `tars_read` in it. Both come from
`ai.py`, so they can't drift apart.

## On the server

- `proposal.py`: the schema, `read(text)` for a pasted answer, `apply(settings, inventory, proposal, parts) -> Settings` and `problems(...)`. It has no side effects. What comes out always passes
  `settings.check`, else it is a problem.
- The proposal waits in `Memory` under `proposal`: `{"id", "changes", "way": "mcp" | "copy", "at"}`. It is applied to the settings **as they are when the person says yes**.
  What became of the last one is under `proposal_became`.
- Before the settings have been saved for the first time there is nothing to apply a proposal to: the tools and the paste say so, `tars/ai` answers `not_possible`.
- Commands, all for administrators: `tars/ai` (`{"copy": bool}` gives the text), `tars/proposal/paste` (`{"text"}`), `tars/proposal/accept` (`{"proposal", "revision", "parts"}`),
  `tars/proposal/decline` (`{"proposal"?}`), `tars/ai/open` and `tars/ai/close`. `proposal` is the id of the one the person has seen: a newer one is never accepted unseen. `tars/get` and `tars/subscribe` carry `proposal` (with the settings it leads to, so that the page can show the difference) and `ai`.
- Accepting saves like a person does, with a label, so that undo works. `parts` are those of the page: `rooms`, `day`, `features`. The proposal has to fit
  as a whole. What a chosen part takes from one that is left out, such as a new room in an option of a feature, is left out too.
- `ai`: `{"entrance": "open" | "closed" | "unavailable", "ours": bool}`. Opening adds the integration `mcp_server` of Home Assistant, limited to the API of TARS and to administrators. An entrance
  that is there already stays exactly as it is: `/api/mcp/tars` works with it. One that is there but not running counts as `unavailable`, TARS doesn't touch it. Closing and removing TARS take away only an entrance that TARS opened and nobody has changed since.
- Logs say that a proposal came or was refused, never what is in it.

## The page

In the setup after "With my AI", and in the settings under "AI access".

1. What the AI sees and what it never sees. Then "Open the entrance" or "Copy it myself instead".
2. Open: the address, the text for the AI, and "The app of your AI asks you to sign in to Home Assistant. Do that only in an app you trust." Below it, a calm line that waits: "As soon as
   your AI has a proposal, you see it here."
3. The proposal, wherever the person is in the setup or the settings: a card "Your AI has a proposal", with its `say`. It opens the review.
4. The review: one block for each part with what changes, in the words of the pages people know. Rooms as small cards with their devices, new ones and moved devices marked; the day as the ribbon,
   before and after; features as a list with on and off. Each block can be left out with a switch. Below: "Accept" and "Decline", and "You can undo this."
5. After the yes the setup goes on with the next page that is still open, so the person sees everything once more in peace.

Both languages, 320, 390, 811 and 1280 px, and a way back everywhere.
