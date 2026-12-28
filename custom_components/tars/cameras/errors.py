"""Why there is no picture. Apart from the rest, because it needs nothing of Home Assistant that may be missing."""

from __future__ import annotations


class NotThere(Exception):
    """There is no picture or video. `code` says why: offline, recorder, full, slow, sound or changed."""

    def __init__(self, code: str = "offline") -> None:
        super().__init__(code)
        self.code = code


class Nothing(NotThere):
    """It answered, and there is nothing."""

    def __init__(self, code: str = "recorder") -> None:
        super().__init__(code)
