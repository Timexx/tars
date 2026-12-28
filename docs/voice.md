# How TARS speaks

TARS talks like a calm, attentive housemate: it says what it sees, makes one suggestion and lets you decide.
It never shows off, never lectures and never makes you feel you did something wrong.

The reader is someone who has no interest in technology. They stand in the kitchen with a phone in one hand.

## Principles

1. **Say what happens, not how.** "Off when nobody has moved for 3 min", not "motion timeout 180 s".
2. **One thought per screen.** The title asks or states it. The line below helps to answer it. Nothing else.
3. **Suggest first.** TARS fills in what it already knows. People correct, they don't start from zero.
4. **Take away the worry before it comes up.** "Nothing has been switched yet." "You can change this later."
5. **Be honest about limits.** Say what is missing and what to do about it. No promise TARS can't keep.
6. **Same thing, same word.** See the word list. A second word for the same thing makes people look for a difference.

## Why TARS

Many people already have a home that works. They ask: why should I do this at all? Every first contact (assistant, store
page, README) answers it in this order, and shows it with their own home where possible:

1. **All in one place.** Light, devices, the day and messages, instead of many automations and apps.
2. **Change it yourself.** Move a time instead of rebuilding an automation.
3. **Much is ready.** What takes others weeks comes along.
4. **What you have stays.** Nobody has to start over, and nothing is replaced without a yes.

Never talk down what people have built. It is "today", not "the old way".

## Tone by moment

| Moment | Tone | Example |
|---|---|---|
| First contact | warm, very short | Hello. |
| Question | open, from everyday life | What does your day look like? / Wie läuft euer Tag? |
| Waiting | says what is going on | TARS is looking around / TARS sieht sich um |
| Success | content, not cheering | TARS is ready. / TARS ist bereit. |
| Something is missing | friendly and useful | Needs a motion sensor / Braucht einen Bewegungsmelder |
| Something went wrong | calm: what happened, what helps | This answer is incomplete. Copy it once more from the first to the last line. |
| Real danger | plain and short, no softening | Motion in the hallway, 02:14 / Bewegung im Flur, 02:14 |

## Form

| Element | Rule |
|---|---|
| Title | a question or one plain statement, up to 50 characters |
| Lead | one or two sentences, up to 140 characters |
| Button | starts with what happens: "Send a test message", up to 32 characters. Never "OK", "Submit", "Yes" alone |
| Explanation in a row or card | one sentence, up to 110 characters, an example is better than a definition |
| Undo message | what just happened: "Bathroom removed". The button says "Undo" |
| Empty state | what will be here and how to fill it |

- No exclamation marks, no emoji, no "please", no "successfully", no "simply" or "just".
- No capitals for emphasis. Times as 21:45. Spell out what a number means.
- Ask for confirmation only when something cannot be undone. Otherwise do it and offer undo.
- German: "du" for the person holding the phone, "ihr" for the household. Never "Sie". Verbs instead of nouns in -ung.
- German runs about a third longer than English. Check both on a 360 px wide screen.

## Word list

| Use | German | Not |
|---|---|---|
| room | Raum | area, zone |
| device | Gerät | entity, node |
| lamp, light | Lampe, Licht | luminaire, light entity |
| sensor | Melder, Sensor | binary sensor, detector |
| socket | Steckdose | plug, switch entity |
| message | Meldung | notification, push |
| report (camera) | Meldung | event, alert, incident |
| recording | Aufnahme | clip, footage, Mitschnitt |
| your day | euer Tag | schedule, phases |
| away | verreist | absence mode, vacation mode |
| by hand | von Hand | manual override |
| light moment | Lichtmoment | choreography, sequence, transition, scene editor |
| secure guest access | gesicherter Gästezugang | guest remote |
| light through the day | Tageskurve | circadian lighting, adaptive lighting |
| backup | Sicherung | snapshot |
| automation | Automation | rule, routine, trigger |

Technical names appear only where people have to find them elsewhere, and then once and explained:
"The entrance is called MCP server in Home Assistant."

`frontend/src/core/texts.test.ts` checks the rules that a machine can check.
