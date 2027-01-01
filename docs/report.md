# The report about a mistake

Under **TARS settings, Help** there is a report to copy. It is made to be shown to strangers, because it ends up in a public
issue. Home Assistant offers the same one under Settings, Devices & services, TARS, Download diagnostics. To that file it adds
what it says about itself, such as the other integrations from the Marketplace. TARS sends neither of them anywhere.

## Built up, never cleaned

`custom_components/tars/report.py` starts with nothing and writes down what is on this page. It never copies the settings to take
names out afterwards: whatever is added to the settings one day stays out of the report until somebody puts it in on purpose.

| In it | How |
|---|---|
| Versions of TARS and Home Assistant, language, whether TARS runs and was started | |
| Rooms | `room 3` is the third one in the list of rooms, with its kind |
| Devices | `light 12`, its room, what it can do, whether it answers, and the integration it comes from. One that is not part of Home Assistant itself is only called `custom` |
| Features | which are on, and what is chosen for them, with those numbers |
| Room modes | the number of the room, how many lamps and candles, what motion does, and how it ends |
| Extras | how many were found, how many are on, and what kind of mistake there is |
| Cover picture | which one, and whether it shows animals |
| Cameras | how many, how TARS gets their pictures, and the makers of recorders among them. Not one of them by itself |
| Taken over automations | how many, and where they stand |
| The way in from outside | whether there is https and a proxy that is set up |
| Mistakes | where in the code, which kind, how often, how long ago |

## Never in it

- Names of rooms, devices, people, guests or networks, and names and ids of entities.
- Names of room modes and extras, what is set in an extra, and what it wrote down.
- Addresses, keys, and anything of the Hue Bridge except whether there is one.
- The times of the day, quiet hours and days off. They say when people sleep.
- Whether anybody is at home or away, which lamps make an empty home look lived in, and which sensors watch it.
- Which cameras film, where they are, who may see them, and anything they recorded.
- The words of a mistake in the log. They may hold any of this, so only the place in the code and the kind are told.

`tests/tars/test_report.py` fills a home with a secret in every place that takes a name and looks for it in the report.
