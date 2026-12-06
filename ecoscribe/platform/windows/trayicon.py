"""The tray icon without the freeze (dictado-434): pystray turns the picture into an .ico file and
loads it again on every change, on the thread that sets it. A freeze dump caught the main thread
seconds deep in that. Here each state's picture is converted once; a change only swaps the handle.

Swapping the handle still calls Shell_NotifyIcon, which waits for Explorer (slow right after a wake; two
freeze dumps caught the main thread there, dictado-zt23), so the change itself runs on its own thread."""
from __future__ import annotations

import logging
import threading

log = logging.getLogger(__name__)
_NONE = object()


class LatestOnly:
    """Runs `apply(value)` on its own thread, one at a time. While one runs, a newer value replaces any
    still waiting: only the latest is shown, and `put` never waits."""

    def __init__(self, apply, name: str = "ecoscribe-tray-icon"):
        self._apply = apply
        self._cv = threading.Condition()
        self._next = _NONE
        threading.Thread(target=self._run, name=name, daemon=True).start()

    def put(self, value) -> None:
        with self._cv:
            self._next = value
            self._cv.notify()

    def _run(self) -> None:
        while True:
            with self._cv:
                while self._next is _NONE:
                    self._cv.wait()
                value, self._next = self._next, _NONE
            try:
                self._apply(value)
            except Exception:
                log.debug("tray icon change failed", exc_info=True)


def cached(base):
    """A subclass of pystray's Icon (`base`) that keeps one icon handle per picture."""
    class CachedIcon(base):
        def __init__(self, *a, **k):
            self._handles = {}
            super().__init__(*a, **k)

        def _release_icon(self):
            self._icon_handle = None  # the handle stays in the cache for the next time this picture shows

        def _assert_icon_handle(self):
            key = id(self.icon)
            if key not in self._handles:
                self._icon_handle = None
                super()._assert_icon_handle()  # the one conversion for this picture
                self._handles[key] = self._icon_handle
            self._icon_handle = self._handles[key]
    return CachedIcon
