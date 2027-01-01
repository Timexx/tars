"""Layer 5: how urgent is it, and who has to know?"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime
from typing import Any, NamedTuple

from homeassistant.auth.models import User
from homeassistant.components import persistent_notification
from homeassistant.core import CALLBACK_TYPE, Context, Event, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from homeassistant.util.ulid import ulid_now

from ..cameras.who import may_watch, users_of
from ..const import DOMAIN, EVENT_PRESSED
from ..phones import Phone, Platform, phones_of
from . import Layer

_LOGGER = logging.getLogger(__name__)

MEMORY = "messages"
KEPT = 50
# tag -> persons with such a message on their phone, also after the list here has forgotten it
ON_PHONES = "messages_on_phones"
# seconds a phone gets before TARS gives up on it
PHONE_LIMIT = 10
# what a message with buttons opens
PAGE = "/tars"
# what the companion apps take as "remove the message with this tag"
CLEAR = "clear_notification"

# the event of the companion app for a button, and how the buttons of `tars.notify` begin
TAPPED = "mobile_app_notification_action"
OWN_BUTTON = "TARS_PRESSED_"


class Button(NamedTuple):
    """What a button sends back as the action of that event, what is written on it, and whether it also works on a
    locked phone, whoever holds it."""

    action: str
    label: str
    locked: bool = False


type Buttons = Sequence[Button]
# level, quiet hours, title, message, tag, buttons, url
type Content = tuple[str, bool, str | None, str, str | None, Buttons, str | None]
# a report of the cameras and the address of its photo, if there is one
type Photo = tuple[str, str | None]


def is_quiet(quiet: dict[str, int], now: datetime) -> bool:
    """Whether this local time lies in the quiet hours. The end does not belong to them."""
    start, end = quiet["from"], quiet["to"]
    minute = now.hour * 60 + now.minute
    if start <= end:
        return start <= minute < end
    return minute >= start or minute < end


def payload(
    level: str,
    quiet: bool,
    platform: Platform,
    title: str | None,
    message: str,
    tag: str | None,
    buttons: Buttons = (),
    url: str | None = None,
    photo: Photo | None = None,
) -> dict[str, Any]:
    """What goes to a notify action of the Home Assistant companion app. `quiet`: the quiet hours are on.

    `photo`: only for a phone whose owner may see it. The app signs in to load it, so its address needs no key.
    """
    silent = level == "quiet" or (level == "normal" and quiet)
    data: dict[str, Any] = {"tag": tag} if tag else {}
    if platform == "ios":
        if level == "danger":
            data["push"] = {
                "sound": {"name": "default", "critical": 1, "volume": 1.0},
                "interruption-level": "critical",
            }
        elif level == "urgent":
            data["push"] = {"interruption-level": "time-sensitive"}
        elif silent:
            data["push"] = {"sound": "none", "interruption-level": "passive"}
    elif platform == "android":
        # Android fixes how loud a channel is when it is first used, so silent messages need a channel of their own
        if level in ("danger", "urgent"):
            channel = "alarm_stream" if level == "danger" else "TARS: Urgent"
            data |= {"channel": channel, "importance": "high", "ttl": 0, "priority": "high"}
        elif silent:
            data |= {"channel": "TARS: Quiet hours", "importance": "low"}
        else:
            data |= {"channel": "TARS: Messages", "importance": "default"}
    if buttons and platform == "ios":
        data["url"] = PAGE
        data["actions"] = [
            {"action": action, "title": label, "authenticationRequired": not locked} for action, label, locked in buttons
        ]
    elif buttons and platform == "android":
        # A button there works on a locked phone as well, whoever holds it. So they open TARS, which asks to unlock.
        data["clickAction"] = PAGE
        data["actions"] = [
            {"action": action, "title": label} if locked else {"action": "URI", "title": label, "uri": PAGE}
            for action, label, locked in buttons
        ]
    if url and platform == "ios":
        data["url"] = url
    elif url and platform == "android":
        data["clickAction"] = url
    if photo and platform in ("ios", "android"):
        report, picture = photo
        data["url" if platform == "ios" else "clickAction"] = f"{PAGE}/camera/{report}"
        if picture and platform == "ios":
            # the round picture is seen on the closed message as well, the large one is loaded when it is opened
            data |= {"icon_url": picture, "attachment": {"url": picture, "content-type": "jpeg", "lazy": True}}
        elif picture:
            data["image"] = picture
    result: dict[str, Any] = {"message": message}
    if title:
        result["title"] = title
    if data:
        result["data"] = data
    return result


class MessagesLayer(Layer):
    """Keeps what TARS was told and brings it to the right phones."""

    _stop: CALLBACK_TYPE | None = None

    async def async_start(self) -> None:
        @callback
        def ours(data: Mapping[str, Any]) -> bool:
            return str(data.get("action", "")).startswith(OWN_BUTTON)

        self._stop = self.hass.bus.async_listen(TAPPED, self._async_tapped, event_filter=ours)

    async def async_stop(self) -> None:
        if self._stop:
            self._stop()
            self._stop = None

    @property
    def items(self) -> list[dict[str, Any]]:
        """The last messages, the newest first."""
        return self.memory.get(MEMORY, [])

    @property
    def state(self) -> str:
        return str(len(self.items))

    async def async_notify(
        self,
        level: str,
        message: str,
        title: str | None = None,
        people: list[str] | None = None,
        tag: str | None = None,
        buttons: Buttons = (),
        url: str | None = None,
        admins: bool = False,
        photo: Photo | None = None,
        own: Sequence[Mapping[str, Any]] = (),
    ) -> dict[str, list[str]]:
        """Keep the message and send it. Returns which persons were reached and which were not. `url`: what a tap on it
        opens. `admins`: it names a guest, so only administrators get it, here and on their phones. `photo`: of the
        cameras. Everybody gets the message, but only who may see the cameras gets it with the photo. `own`: buttons of an automation or an
        extra, with `id`, `title` and `locked`. Who presses one is told as an event.
        """
        if (settings := self.store.settings) is None:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_ready")
        chosen: dict[str, list[str]] = settings["messages"]["people"]
        if people is None:
            wanted = [person for person, levels in chosen.items() if level in levels]
        else:
            wanted = list(dict.fromkeys(self._person(person) for person in people))
            if level != "danger":
                wanted = [person for person in wanted if level in chosen.get(person, [])]
        if admins:
            wanted = [person for person in wanted if await self._is_admin(person)]

        message_id = ulid_now()
        if own:
            # once it is answered, it goes from every phone. For that it needs a tag.
            tag = tag or f"{DOMAIN}_{message_id}"
            buttons = [
                Button(f"{OWN_BUTTON}{message_id}_{number}", each["title"], bool(each.get("locked")))
                for number, each in enumerate(own)
            ]
        item = {
            "id": message_id,
            "level": level,
            "title": title,
            "message": message,
            "tag": tag,
            "at": dt_util.utcnow().isoformat(),
            "failed": [],
            "sent": [],
        }
        if own:
            item["buttons"] = [{"id": each["id"], "title": each["title"]} for each in own]
        if url:
            item["open"] = url
        if admins:
            item["admins"] = True
        if photo:
            # only told to who may see the cameras, see home.py
            item["report"] = photo[0]
        self._keep(item)
        if level == "quiet":
            return {"sent": [], "failed": []}

        quiet = is_quiet(settings["messages"]["quiet"], dt_util.now())
        content = (level, quiet, title, message, tag, buttons, url)
        # before it is sent: it may be over while the slowest phone has not answered yet
        self._on_phones(tag, wanted)
        sent, failed = await self._async_send(
            {person: phones_of(self.hass, person) for person in wanted}, content, photo
        )
        if level == "danger" and not sent:
            # danger has to reach somebody: everybody else who has a phone
            others = {
                person: phones
                for person in self._everybody()
                if person not in wanted and (phones := phones_of(self.hass, person))
            }
            self._on_phones(tag, others)
            sent, more = await self._async_send(others, content)
            failed += more
            if not sent:
                persistent_notification.async_create(self.hass, message, title or "TARS", _note_id(item["id"]))
        if sent or failed:
            self._note(item["id"], sent, failed)
        return {"sent": sent, "failed": failed}

    async def async_clear(self, tag: str) -> None:
        """It is over: take the messages with this tag away, in TARS and from the phones."""
        items = self.items
        if gone := [item for item in items if item["tag"] == tag]:
            for item in gone:
                persistent_notification.async_dismiss(self.hass, _note_id(item["id"]))
            self.memory.async_set(MEMORY, [item for item in items if item["tag"] != tag])
            self.async_tell()
        on_phones: dict[str, list[str]] = self.memory.get(ON_PHONES, {})
        if people := on_phones.pop(tag, None):
            self.memory.async_set(ON_PHONES, on_phones)
            await self._async_send(
                {person: phones_of(self.hass, person) for person in people},
                ("quiet", False, None, CLEAR, tag, (), None),
            )

    @callback
    def _on_phones(self, tag: str | None, people: Iterable[str]) -> None:
        """Remember who gets a message with this tag, to be able to take it away again."""
        if not tag or not (people := list(people)):
            return
        known: dict[str, list[str]] = self.memory.get(ON_PHONES, {})
        known[tag] = list(dict.fromkeys([*known.pop(tag, ()), *people]))
        while len(known) > 2 * KEPT:
            del known[next(iter(known))]
        self.memory.async_set(ON_PHONES, known)

    async def _async_tapped(self, event: Event[Any]) -> None:
        message_id, _, number = event.data["action"].removeprefix(OWN_BUTTON).rpartition("_")
        if number.isdecimal():
            await self.async_press(message_id, int(number), event.context)

    async def async_press(self, message_id: str, number: int, by: Context) -> bool:
        """Somebody has answered, on a phone or on the page: tell it, and take the message away. False: it is not
        there any more, because somebody else was faster."""
        item = next((item for item in self.items if item["id"] == message_id), None)
        if item is None or number >= len(item.get("buttons", ())):
            return False
        self.hass.bus.async_fire(
            EVENT_PRESSED, {"button": item["buttons"][number]["id"], "tag": item["tag"]}, context=by
        )
        await self.async_clear(item["tag"])
        return True

    async def async_dismiss(self, message_id: str) -> None:
        items = self.items
        rest = [item for item in items if item["id"] != message_id]
        if len(rest) == len(items):
            return
        persistent_notification.async_dismiss(self.hass, _note_id(message_id))
        self.memory.async_set(MEMORY, rest)
        self.async_tell()

    @callback
    def _keep(self, item: dict[str, Any]) -> None:
        older = []
        for old in self.items:
            if item["tag"] and old["tag"] == item["tag"]:
                persistent_notification.async_dismiss(self.hass, _note_id(old["id"]))
            else:
                older.append(old)
        self.memory.async_set(MEMORY, [item, *older][:KEPT])
        self.async_tell()

    @callback
    def _note(self, message_id: str, sent: list[str], failed: list[str]) -> None:
        # read again: other messages may have come while this one was being sent
        items = self.items
        for item in items:
            if item["id"] == message_id:
                item["failed"], item["sent"] = failed, sent
                self.memory.async_set(MEMORY, items)
                self.async_tell()

    async def _user(self, person: str) -> User | None:
        """Who signs in as this person."""
        user_id = next(iter(users_of(self.hass, [person])), None)
        return await self.hass.auth.async_get_user(user_id) if user_id else None

    async def _is_admin(self, person: str) -> bool:
        user = await self._user(person)
        return user is not None and user.is_admin

    async def _may_watch(self, person: str) -> bool:
        return may_watch(self.hass, self.store, await self._user(person))

    def _person(self, given: str) -> str:
        """The id the settings use, for a person given by id or entity id."""
        registry = er.async_get(self.hass)
        chosen = self.store.settings["messages"]["people"] if self.store.settings else {}
        entry = registry.async_get(given)
        entity_id = entry.entity_id if entry else given
        for person in chosen:
            known = registry.async_get(person)
            if (known.entity_id if known else person) == entity_id:
                return person
        if entity_id.startswith("person.") and (entry or self.hass.states.get(entity_id)):
            return entry.id if entry else entity_id
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="unknown_person",
            translation_placeholders={"person": given},
        )

    def _everybody(self) -> list[str]:
        """All persons: the ones of the settings and the ones Home Assistant has besides."""
        chosen = self.store.settings["messages"]["people"] if self.store.settings else {}
        others = (self._person(entity_id) for entity_id in self.hass.states.async_entity_ids("person"))
        return list(dict.fromkeys([*chosen, *others]))

    async def _async_send(
        self, people: dict[str, list[Phone]], content: Content, photo: Photo | None = None
    ) -> tuple[list[str], list[str]]:
        """Send to all phones at once. A person is reached if one of their phones took it."""
        phones = {phone.service: phone for owned in people.values() for phone in owned}
        # a phone that also belongs to somebody who may not see the cameras gets no photo, whoever this message is for
        blind = {
            phone.service
            for person in (dict.fromkeys([*people, *self._everybody()]) if photo else ())
            if not await self._may_watch(person)
            for phone in phones_of(self.hass, person)
        }
        results = await asyncio.gather(
            *(
                self._async_send_to(phone, content, None if phone.service in blind else photo)
                for phone in phones.values()
            )
        )
        reached = {service for service, ok in zip(phones, results, strict=True) if ok}
        if len(reached) < len(phones):
            _LOGGER.warning("A message did not reach %d of %d phones", len(phones) - len(reached), len(phones))
        sent = [person for person, owned in people.items() if any(phone.service in reached for phone in owned)]
        return sent, [person for person in people if person not in sent]

    async def _async_send_to(self, phone: Phone, content: Content, photo: Photo | None) -> bool:
        level, quiet, title, message, tag, buttons, url = content
        what = payload(level, quiet, phone.platform, title, message, tag, buttons, url, photo)
        if message == CLEAR:
            what = {"message": CLEAR, "data": {"tag": tag}}
        try:
            async with asyncio.timeout(PHONE_LIMIT):
                await self.hass.services.async_call("notify", phone.service, what, blocking=True)
        except Exception as error:  # whatever one phone raises must not stop the others
            _LOGGER.warning("A phone could not be reached: %s", type(error).__name__)
            return False
        return True


def _note_id(message_id: str) -> str:
    return f"{DOMAIN}_{message_id}"
