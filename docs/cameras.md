# Cameras

What happened at home while nobody was there: a photo at once, a video a moment later, kept until somebody says otherwise. It works with every camera
Home Assistant knows, whoever made it. On top of [features.md](features.md), which applies here as well.

In the settings it is the feature `camera`, people call it **Cameras** / **Kameras**.

## What people get

- **Overview:** as long as a report has not been ticked off, a card with the newest three, each with its photo. One tap opens the recording, another one ticks
  it off, on every device. While TARS watches, the live picture is beside it.
- **Technology:** the cameras live, with what they saw last.
- **One dialog**: live picture or recording on top (beside the list on a wide screen), then *Reports* and *Export*. For administrators a line says how much space is used, and leads
  to the settings: how long recordings are kept is chosen there and nowhere else.
- **On the phone:** the message "Movement: hallway" carries the photo. A tap opens this recording, also if the photo was not there in time. In TARS the button of
  this message does the same.
- **For the police:** one zip with a report to print, photos, videos, a table and checksums.

## Rules

1. **Never in the way.** The guard tells and alarms no matter what a camera does. A message waits for a photo 3 seconds at most, and only the message about
   movement, never the one about danger.
2. **What has been seen stays.** A line with place and time is never deleted by itself. Deleting takes photo and video only.
3. **Who may see it** is decided on the server for every single request, see below. Everybody else does not even learn that there are cameras in TARS.
4. **No sound** unless somebody has switched it on. TARS takes it out before a video is kept. If it can't, the video is deleted and photos stay. The settings always say so below the
   switch, and warn with the name of the camera once it has happened. The report says why it has no video (`lost`).
5. **Not in the room of a guest.** While a visit lasts, its cameras neither film nor show a live picture in TARS, and its sensors start nothing. A recording that runs when the
   visit begins ends at once. What there is from before stays.
6. **An empty battery helps nobody.** A camera with a battery or one that sends its picture through a cloud is only started when something happens.
7. **Nothing of a maker is needed.** What only one brand can do is an extra. If it breaks with an update, TARS films by itself.
8. **Pictures, names and addresses are never written to the log.**

## When it films

Every sensor of `options.guard.sensors` can start it, with the rules of the guard: only from `off` to `on`, not while a robot is out on this floor
(`options.guard.robot`), not from a room with a visit. The list is the same for both, also while the guard itself is switched off.

| Reason | When |
|---|---|
| `watch` | the guard is `watching` (setting `watch`) |
| `empty` | every person of Home Assistant has been somewhere else for 10 minutes, and neither `guests` nor a visit is on (setting `empty`) |
| `asked` | the action `tars.record`, for own automations such as a doorbell |
| `test` | somebody tries it out in the settings |

`empty` knows people only by their phone. A person who is `home`, `unknown` or `unavailable` may be there, and a home without any person never counts as empty. So one person without
a phone is enough that it never begins: the settings name that person and say so. Somebody who can't be reached for a moment does not start the ten minutes anew.
Both settings are on from the beginning. Where a person is counts only here: nothing else in TARS depends on it.

`away` with nobody home films from the first minute, with the reason `empty`, until the guard watches.

**The same place** within 5 minutes makes the report longer, unless it has been ticked off or its recording deleted: then it is a new one. A door or window is a report of its own
each time it opens, and ends when it is closed. A sensor that just stays on makes nothing longer, only new movement does.

**Several places at the same time**, because somebody walks through the rooms: each is a report of its own, and those that belong to the same camera share one recording. It goes
from the first to the last of them, so none is without its beginning.

**Which camera** films is chosen for each: everything (`rooms` empty) or what moves in certain rooms. A report no camera belongs to is still a line in the list.

## What is recorded

- **Photo:** at once, from the picture the camera has now.
- **Video:** from 10 seconds before to 25 seconds after the last movement, five minutes at most. By itself Home Assistant hands out a stream in whole parts only, so the seconds
  before are 10 to 18 then.

| | Before | Later |
|---|---|---|
| **Recorder:** UniFi Protect, Reolink, Frigate | 10 seconds, from the recorder | anything it still has, for the export of a stretch of time |
| **Video:** any other camera with a stream | as much as Home Assistant keeps, about 10 seconds. None with a battery or through a cloud | |
| **Photos:** a camera that only has pictures | | five photos within 20 seconds |

**TARS always films by itself first**, also with a recorder, if the camera has a stream. The video of the recorder replaces it: it is sharper and begins earlier. If the
recorder has nothing, does not answer or has changed, the own one stays. Nobody loses a recording because of an update.

For that TARS keeps the stream of the chosen cameras running while a reason holds (`Eye.watch`), so that the seconds before are there. It ends with the reason. Nothing is
encoded anew, the pictures are only passed on.

A recorder is asked 20 seconds after the end, then after 1, 5 and 30 minutes, 2 and 6 hours, then every 6 hours for 3 days. "Nothing recorded at that time" is an answer:
after 10 minutes it is final. So is a video whose sound can't be taken out: it would be the same every time. One request at a time for each recorder, also while an export is
being made. If its integration is just starting or has no connection, TARS asks later.

If movement goes on after a recording has ended, another one is put behind it, without the seconds that are there already. If the two don't go together, because a camera now sends
another size, the first one stays.

When Home Assistant stops, a recording ends there and what it has is kept. TARS asks to be waited for (`async_add_shutdown_job`): by the time Home Assistant says that it stops, it
has already ended everything that runs in the background, recordings included.

## Where it is

- **The book** (`tars.cameras` in `.storage`): the reports. In every backup. At most 20,000 lines, then the oldest ones without a recording go.
- **The shelf:** photos and videos in the folder for media of Home Assistant, `.tars-<16 random characters>/2026-12/`. Never below `www`. Not in the backup unless media is.
  Home Assistant opens every folder of the media for everybody who is signed in, also one that begins with a point, if they know its name, and hands out every file whose ending says
  that it is a picture, a video or sound. So **no file on the shelf has an ending**, also not while it is being made, and the name of the folder can't be guessed: nobody can find out
  that there is one, or in which months something was recorded. Each of the two is enough by itself.
- **Space:** below 5 GB free (or a tenth of the disk, if that is less) no new videos are kept. Reports and photos are. An export that would go below it is refused.
- **Deleting by itself:** never, or after 1, 3, 6 or 12 months. It runs once an hour, so there is time to take a change back.
- **What is deleted goes.** From that moment nobody gets to see it. If the disk refuses, or Home Assistant stops in the middle, the book remembers which files are still to be
  removed (`litter`), TARS says that something is wrong with the folder and tries again every hour.
- **When TARS is removed** nothing hidden stays: photos and videos get their ending, the folder becomes `TARS recordings`, and a notification says so. From then on everybody who is
  signed in sees them in the media browser. Somebody may still need them. Without recordings it goes.

## Who may see it

Administrators, and the people chosen in `options.camera.people`. A person is found by the user behind the person of Home Assistant.

| | Administrators | Chosen people | Everybody else |
|---|---|---|---|
| live picture, reports, recordings, tick off, try again | yes | yes | no |
| delete, export, storage, settings | yes | no | no |

- Commands answer everybody else like Home Assistant answers a command it does not know. The subscription sends them `null`, whether there are cameras or not, and changes at once when
  somebody may no longer see them or may from now on, without a new page.
- Users that Home Assistant has made for itself, such as those of add-ons, see nothing: they are no people.
- `/api/tars/camera/…` checks every request itself (`requires_auth = False`): not signed in, not allowed, unknown or another method is always 404, never 401. An answer like 401 would give the
  address away and count as a wrong password.
- Addresses are signed for one sign-in and 12 hours. Signed out means 404 at once. No file extension, so that no proxy keeps a copy, `no-store` for videos and exports.
- An id from a request is only looked up in the book. It never becomes part of a path.
- At a time when a guest lived in the room of a camera, a recorder may have gone on filming. TARS never fetches or exports that. It remembers these times for good, for every room
  and every camera, without a name: also while the cameras are switched off, for a camera that is chosen only later, and for one that is in another room by then.
- Photos in messages only go to phones of people who may see them. Everybody else gets the same message without. A phone that belongs to two people gets one only if both may see it.
- A camera as a device (`kind: "camera"`) is only in the `tars/home` of people who may see it. What Home Assistant itself shows is up to Home Assistant.
- An AI never sees a picture. That there are cameras it only learns once an administrator has switched on "People, guests and cameras" under "AI access". Then it may propose which ones film
  and who may see them, and nothing of it happens before an administrator has read it and said yes. A camera in a bedroom or a bathroom it can't propose. See [ai.md](ai.md).

## Settings

```ts
camera: {
  /** which ones film. `rooms`: only what moves there, empty: everything */
  cameras: { id: string; rooms: string[] }[];
  watch: boolean;   // while the guard watches
  empty: boolean;   // when nobody is at home
  sound: boolean;
  people: string[]; // may see it besides administrators, ids like in messages.people
  months: 0 | 1 | 3 | 6 | 12;
}
```

Suggested: every camera except those in rooms with a bed or a bath, one alone for everything, several each for its own room if a sensor is there. `watch`, `empty` on, `sound` off,
nobody, `0`. `features.camera` is off until somebody wants it. Both may be missing in what was saved before.

The page has a place of its own in the settings (like the light moments, once the feature is on), and is one of the questions of the setup. Each camera shows its picture and in one line what it can do. The space on
the disk is shown there as well: used, free, and how full it would be in two years for each choice (`<tars-keep>`). **"Try it out"** makes a test report
with every chosen camera at once and shows it. Deleting its recording takes the line away too.

A camera is a device in the inventory with `kind: "camera"`, so it has a room and a name like any other, and
`camera: { how: "recorder" | "video" | "photos"; by?: "UniFi Protect" | "Reolink" | "Frigate"; saves: boolean }`, `saves`: battery or cloud. One for each device, the first that is
enabled and has a stream. Several lenses are several devices in Home Assistant.

## How it is built

```
features/camera.py     Camera: listens, decides, fetches, cleans up. The only one who knows all of these
cameras/book.py        Book: the reports. Pure, without Home Assistant
cameras/shelf.py       Shelf: the files and the space
cameras/export.py      the zip. Pure
cameras/eye.py         Eye: one camera live: photo, own recording, the seconds before. mute() and join()
cameras/recorders.py   UniFi Protect, Reolink, Frigate behind one interface
cameras/who.py         who may see it
cameras/errors.py      why there is no picture
cameras/views.py       /api/tars/camera/photo|video|export/…
cameras/commands.py    tars/camera/…
```

Interface: `core/camera.ts` (types), `home/camera.ts` (cards, live tile), `home/reports.ts` (`<tars-reports>`, the dialog), `ui/live.ts` (`<tars-live>`), `ui/span.ts` and `ui/stretch.ts` (choosing a time),
`setup/cameras.ts` (settings), `preview/cameras.ts` (an invented hallway, drawn).

### A report, as it is kept

```python
{
    "id": "20260610-120000-a1b2c3",        # local time and 6 random characters
    "what": "motion" | "door" | "window",
    "device": str, "entity": str,           # the sensor. "" for `asked` and `test`
    "room": str | None, "place": str,       # the name of the room, for a door or window its own, as it was then
    "why": "watch" | "empty" | "asked" | "test",
    "at": float, "until": float | None,     # None: still open
    "done": float | None, "by": str | None,
    "takes": [Take],
}
Take = {
    "camera": str, "name": str,             # id in the registry, and its name then. Several with the same name are called after their rooms
    "key": str,                             # 16 random characters of the file names
    "photos": [int], "video": int,          # sizes in bytes, 0: none
    "source": None | "own" | "recorder",    # where the video is from
    "state": "waiting" | "there" | "missing" | "deleted",
    "lost": None | "sound",                 # there was a video, and its sound could not be taken out
    "upto": float | None, "tries": int, "next": float,
}
```

### Interfaces inside

```python
# book.py
class Book:
    def __init__(self, saved: Json | None = None, zone: tzinfo | None = None) -> None
    def data(self) -> Json                          # what is saved
    def get(self, report: str) -> Json | None
    def take(self, report: str, camera: str) -> Json | None
    def note(self, what, place, room, device, entity, why, now, cameras: list[tuple[str, str]]) -> tuple[Json, bool]   # True: a new one
    def closed(self, device: str, now: float) -> Json | None
    def ajar(self) -> list[Json]                     # doors and windows nobody has seen shut yet, also ticked off ones
    def span(self, report: Json) -> tuple[float, float]          # from when to when the video goes
    def photo(self, take, n: int, size: int) -> None
    def filmed(self, report, take, size: int, upto: float, source: str, more: bool) -> None   # more: a recorder is still to be asked
    def lost(self, take) -> None                     # its sound could not be taken out
    def losing(self) -> set[str]                     # cameras whose latest video was lost that way
    def due(self, now: float) -> list[tuple[Json, Json]]
    def missed(self, report, take, now) -> None      # later again, or given up after 3 days
    def nothing(self, report, take, now) -> None     # the recorder has nothing: final after 10 minutes
    def again(self, report: str, now) -> bool
    def open(self) -> list[Json]                     # not ticked off, the newest first
    def done(self, reports: list[str] | None, on: bool, by: str, now) -> list[str]           # the ones that changed
    def delete(self, reports: list[str], now) -> list[tuple[Json, list[Json]]]               # their files are litter now
    def discard(self, report, take) -> None          # litter: files that nobody may see any more
    def litter(self) -> list[tuple[str, str]]        # report and key. Saved, until they are
    def swept(self, keys) -> None                    # gone from the disk
    def older(self, now, months: int) -> list[str]
    def page(self, before: float | None, count: int, only_open=False, since: float | None = None) -> tuple[list[Json], bool]
    def between(self, since: float, until: float) -> list[Json]
    def used(self) -> tuple[int, int]                # recordings, bytes
    def forecast(self, now, free: int, keep: int) -> Json

# shelf.py. Everything that touches the disk runs in the executor
class Shelf:
    def __init__(self, media: Mapping[str, str], public: str) -> None     # hass.config.media_dirs, hass.config.path("www")
    folder: Path                                      # the one that is there, or a new name. Never told to anybody
    def prepare(self) -> None                         # makes the folder, takes away what a restart has left half done
    def photo(self, report, take, n: int = 0) -> Path
    def video(self, report, take) -> Path
    def export(self, export: str) -> Path
    def write(self, path: Path, data: bytes) -> int   # first beside it, then in one step
    def remove(self, report, takes) -> None
    def space(self) -> Space                          # total, free, keep, low
    def give_up(self) -> Path | None                  # TARS is removed: the visible folder, None if there was nothing

# errors.py
class NotThere(Exception)                             # .code: offline · recorder · full · slow · sound · changed
class Nothing(NotThere)                               # it answered, and there is nothing

# eye.py, loaded only once cameras are chosen: without any, Home Assistant may not have the packages for video
class Eye:
    def __init__(self, hass, entity_id: str) -> None
    how: Literal["video", "photos"]                   # what it can do by itself
    saves: bool                                       # battery or cloud: never keep it running
    async def photo(self) -> bytes
    def watch(self, on: bool) -> None                 # keep the last seconds
    async def record(self, target: Path, seconds: float, missed: float = 0) -> None     # begins with the seconds before, ends by itself. Raises NotThere
    def longer(self, seconds: float) -> bool          # the recording that runs ends this many seconds from now
    async def stop(self) -> None                      # what runs is ended and written. Afterwards nothing films any more
def how_of(hass, entity_id: str) -> Literal["video", "photos"]
def mute(path: Path) -> None                          # in the executor. Takes the sound out, or takes the file away and raises NotThere("sound")
def join(parts: list[Path], target: Path, last: float | None = None) -> None     # in the executor. last: only so many seconds of the last one

# recorders.py
class Recorder(Protocol):
    by: str                                           # as people call it
    key: str                                          # one request at a time for each
    async def photo(self, at: float) -> bytes
    async def video(self, start: float, end: float, target: Path) -> None
def recorder_of(hass, entity_id: str) -> Recorder | None     # None: there is none, or it can't be asked for videos
def away(hass, entity_id: str) -> bool                       # its integration is just starting, or has no connection
```

`features/camera.py` has an `Eye` for every chosen camera, and none for one in the room of a guest: without it nothing can film. A recording (`_Film`) belongs to the camera, not
to the report, and every report that wants it gets its own copy, without taking the space twice where the disk can do that.

Whatever a recorder raises becomes `NotThere("recorder")` or `Nothing`. An integration that looks different after an update is `NotThere("changed")`, never an exception further up.

### Commands

`tars/camera` (subscription) sends `Cameras` of `core/camera.ts`, or `null`. Admins only: marked with *.

| Command | |
|---|---|
| `tars/camera/list` `{before?, since?, count, open?}` | reports, the newest first, and whether there are `more` |
| `tars/camera/times` `{since, until}` | when there was something, for the points in the calendar |
| `tars/camera/one` `{report}` | one report |
| `tars/camera/done` `{ids?, on}` | ticks off, without `ids` all open ones. Answers which changed, for undo |
| `tars/camera/again` `{report}` | tries once more to get the recording |
| `tars/camera/delete` `{ids}` * | photos and videos |
| `tars/camera/older` `{months}` * | how many recordings a setting would delete |
| `tars/camera/export` `{ids?}` or `{camera, since, until}` * | reports, or a video in one piece from a recorder, an hour at most |
| `tars/camera/space` * | used, free and the outlook, for the settings. `lost`: names of cameras whose latest video was deleted because of its sound |
| `tars/camera/test` * | a test report |

Times are seconds since 1970 going in, ISO going out. The action `tars.record` takes `place` and, if not all, `camera`.

### With the guard and the messages

- The guard asks `Camera.async_photo_of(device, contact, since)` before it tells of movement: the report and the address of its photo. Without the photo after 3 seconds, or at once if
  there will be none. `None` if no camera belongs to it. Whatever goes wrong there, the message goes out.
- `messages.async_notify(..., photo=…)`: only the phones of who may see it get it. iPhone: `icon_url` and `attachment` with `lazy: true`, so that the round picture is seen on the closed message as well.
  Android: `image`. A tap opens `/tars/camera/<id>`.
- When the last report is ticked off, the list of the guard is emptied and its message goes. "All good" and "Empty" tick off everything here. Neither calls the other twice.
- When the watch begins, cameras that can't be reached are named in a message of their own, to administrators only.

### Live picture

`<tars-live>` needs nothing but the connection: WebRTC (`camera/webrtc/offer`), else HLS where the browser plays it by itself, else single pictures. HLS gets fifteen seconds and a second try,
with a new picture every second until then: Home Assistant holds the first piece of a stream back until it is complete. Muted always. Only one runs at a time, only
while it can be seen, and it rests while the dialog is open in front of it. All others show a still picture every 10 seconds.

## How it is tested

- `book`, `export`, `shelf`: every sentence above, without Home Assistant.
- `eye`: against a real stream. The demo home has two cameras that draw an invented hallway and send it as video, one that only has photos.
- `recorders`: against stand-ins, and their calls against the real libraries (`uiprotect`, `reolink-aio`), so that an update that changes them is noticed. Never tried with a real recorder of any of the three: say so.
- Strangers: every address and every command, not signed in, as `visitor`, as a chosen person, after signing out, after the person has been taken off the list, with other methods, with invented ids.
  And the way around TARS: the media browser of Home Assistant, as somebody who knows the name of every file.
- With sound in the stream: no file on the shelf and none in the export has any.
- What goes wrong: a camera, a recorder or a disk that fails at any moment, a stop, a crash and a restart in the middle, a visit that begins during a recording.
- All of it once more in a real Home Assistant (`tests/dev/test_real_camera_night.py`): switched on, filmed, attacked, restarted in the middle of a recording, removed.
