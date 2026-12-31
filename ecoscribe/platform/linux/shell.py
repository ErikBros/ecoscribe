"""The tray, the pill and the prompt box on Linux (dictado-dbae.6): PySide6 (LGPL), the same pictures and texts as
Windows.

The pill is pillart's picture (the Windows pill, drawn once by shared code) in a frameless, see-through, always-on-top
window that never takes focus. Wayland lets no ordinary window pick its own spot or stay on top, and layer-shell has
no Python binding for the pip Qt, so the background app runs its Qt on XWayland (QT_QPA_PLATFORM=xcb, decision 0007's
fallback): the pill sits at the bottom centre of the screen under the mouse, or where the user dragged it, above
everything. The window (pywebview, its own process) stays a native Wayland window.

Root gives the background app the tk calls it makes (after, withdraw, mainloop, destroy) on Qt's main loop;
after() may be called from any thread.
"""
from __future__ import annotations

import logging
import math
import os
import shutil
import subprocess
import time
from pathlib import Path

from ... import glyphs, meetui
from ... import palette as P
from ... import pillart as art
from ...notice import notice

log = logging.getLogger(__name__)
W, H = 210, 44  # the window before its first picture
# A leave counts only once the mouse has stayed away this long: opening the chip resizes the window under the mouse,
# and XWayland answers with a leave and an enter, which closed and reopened the chip in a loop (dictado-45es).
LEAVE_GRACE = 0.25

_qt = None


def qt():
    """PySide6, imported on first use (the hook process and the tests that don't draw never load Qt)."""
    global _qt
    if _qt is None:
        from PySide6 import QtCore, QtGui, QtWidgets
        _qt = (QtCore, QtGui, QtWidgets)
    return _qt


def qimage(pil_img):
    """A PIL RGBA picture as a QImage (a copy: PIL's buffer may go away)."""
    _, QtGui, _ = qt()
    img = pil_img.convert("RGBA")
    data = img.tobytes("raw", "RGBA")
    q = QtGui.QImage(data, img.width, img.height, img.width * 4, QtGui.QImage.Format.Format_RGBA8888).copy()
    q.setDevicePixelRatio(float(pil_img.info.get("scale", 1.0)))  # drawn for the screen's scale: shown 1:1
    return q


def logical(pil_img) -> tuple[int, int]:
    """A pillart picture's size in logical px (the window's size): its pixels over the scale it was drawn for."""
    k = float(pil_img.info.get("scale", 1.0))
    return round(pil_img.width / k), round(pil_img.height / k)


def match_screen_scale(app) -> float:
    """Draw the pill for the screen's scale (dictado-dbae.20). Under KDE's "apply scaling themselves" XWayland reports
    125% and Qt scales by 1.25: a picture drawn at 1x would be stretched and soft."""
    screen = app.primaryScreen()
    used = art.set_scale(screen.devicePixelRatio() if screen else 1.0)
    log.info("pill drawn for screen scale %.2f", used)
    return used


class Root:
    """The tk calls Ecoscribe's background app makes, on Qt's main loop (XWayland: see the module docstring)."""

    def __init__(self, platform: str | None = None):
        if platform or not os.environ.get("ECOSCRIBE_QT_NATIVE"):
            os.environ["QT_QPA_PLATFORM"] = platform or "xcb"
        QtCore, _, QtWidgets = qt()
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["Ecoscribe"])
        self.app.setQuitOnLastWindowClosed(False)
        self.app.setApplicationName("Ecoscribe")
        self.app.setDesktopFileName("ecoscribe")
        match_screen_scale(self.app)

        class Invoker(QtCore.QObject):
            call = QtCore.Signal(object)

        self._inv = Invoker()
        self._inv.call.connect(lambda fn: fn(), QtCore.Qt.ConnectionType.QueuedConnection)

    def after(self, ms: int, fn, *args) -> None:
        QtCore = qt()[0]
        if ms <= 0:
            self._inv.call.emit(lambda: fn(*args))
        else:
            self._inv.call.emit(lambda: QtCore.QTimer.singleShot(int(ms), lambda: fn(*args)))

    def withdraw(self) -> None:
        pass

    def mainloop(self) -> None:
        self.app.exec()

    def destroy(self) -> None:
        self.app.quit()


def _screen_at(pos=None):
    _, QtGui, _ = qt()
    pos = pos if pos is not None else QtGui.QCursor.pos()
    return QtGui.QGuiApplication.screenAt(pos) or QtGui.QGuiApplication.primaryScreen()


def _work(pos=None) -> tuple[int, int, int, int] | None:
    s = _screen_at(pos)
    if s is None:
        return None
    g = s.availableGeometry()
    return g.left(), g.top(), g.right() + 1, g.bottom() + 1


class PictureWindow:
    """A frameless, see-through, always-on-top window that shows one picture and never takes focus. `clickable`
    False: clicks go through to the window below."""

    def __init__(self, on_mouse=None):
        QtCore, QtGui, QtWidgets = qt()
        owner = self

        class View(QtWidgets.QWidget):
            def paintEvent(self, _e):
                p = QtGui.QPainter(self)
                p.setCompositionMode(QtGui.QPainter.CompositionMode.CompositionMode_Source)
                p.fillRect(self.rect(), QtCore.Qt.GlobalColor.transparent)
                if owner.image is not None:
                    p.setCompositionMode(QtGui.QPainter.CompositionMode.CompositionMode_SourceOver)
                    p.drawImage(QtCore.QPointF(0, 0), owner.image)  # honours the image's device pixel ratio
                p.end()

            def mousePressEvent(self, e):
                owner._mouse("press", e)

            def mouseReleaseEvent(self, e):
                owner._mouse("release", e)

            def mouseMoveEvent(self, e):
                owner._mouse("move", e)

            def enterEvent(self, e):
                owner._mouse("enter", e)

            def leaveEvent(self, e):
                owner._mouse("leave", e)

        F = QtCore.Qt.WindowType
        self.flags = (F.FramelessWindowHint | F.WindowStaysOnTopHint | F.Tool | F.WindowDoesNotAcceptFocus
                      | F.X11BypassWindowManagerHint | F.NoDropShadowWindowHint)
        self.w = View(None, self.flags)
        self.w.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground)
        self.w.setAttribute(QtCore.Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.w.setMouseTracking(True)
        self.w.setWindowTitle("Ecoscribe pill")
        self.image = None
        self.on_mouse = on_mouse
        self.clickable = True
        self.set_clickable(False)

    def _mouse(self, kind, e) -> None:
        if self.on_mouse:
            try:
                self.on_mouse(kind, e)
            except Exception:
                log.exception("pill mouse")

    def set_clickable(self, on: bool) -> None:
        if on == self.clickable:
            return
        self.clickable = on
        QtCore = qt()[0]
        shown = self.w.isVisible()
        self.w.setWindowFlag(QtCore.Qt.WindowType.WindowTransparentForInput, not on)
        if shown:
            self.w.show()  # a flag change hides the window

    def show_image(self, pil_img, x: int, y: int) -> None:
        self.image = qimage(pil_img)
        resized = self.w.size() != qt()[0].QSize(*logical(pil_img))
        self.w.setGeometry(int(x), int(y), *logical(pil_img))
        if not self.w.isVisible():
            self.w.show()
        # a new size paints at once: a later paint showed the grown window empty (black) for a frame (dictado-45es)
        self.w.repaint() if resized else self.w.update()

    def move(self, x: int, y: int) -> None:
        self.w.move(int(x), int(y))

    def hide(self) -> None:
        self.w.hide()

    def visible(self) -> bool:
        return self.w.isVisible()


class Overlay:
    """The pill: ui.Overlay for Linux. The same states as Windows (hidden / recording / busy + flash + the meeting
    layer), the same pictures (pillart), the same dragging (meetui.Drag, fed by the window's own mouse events)."""

    def __init__(self, root=None, level_fn=lambda: 0.0, hint: str = "Right Ctrl + Esc to cancel"):
        self.level_fn = level_fn
        self.lang_fn = lambda: None
        self.hint = hint
        self.win = PictureWindow(on_mouse=self._on_mouse)
        self.mode = "hidden"
        self._t0 = 0.0
        self._flash_until = 0.0
        self._flash_msg = ""
        self.w, self.h = W, H
        self._img = None
        self._anchor: tuple[int, int] | None = None  # the pill's bottom centre
        self.meeting: dict | None = None
        self._drawn = None
        self.live_text = ""
        self._levels: list[float] = []
        self.open = False
        self._spot: tuple[int, int] | None = None
        self._spot_path = None
        self._drag = meetui.Drag()
        self._hover = False
        self._left_at: float | None = None  # when a leave came that hasn't counted yet (LEAVE_GRACE)
        self._down = False
        self.on_never = None  # (view) -> None: the open chip's Never for <App> button (dictado-p49p.5), set by __main__
        self._never_press = False  # the button is down on that button

    def remember_at(self, path) -> None:
        self._spot_path = path
        self._spot = meetui.load_spot(path)

    # --- drawing ---
    def _present(self, img) -> None:
        self._img = img
        w, h = logical(img)
        self.w, self.h = w - 2 * art.M, h - 2 * art.M
        if self._anchor and self.win.visible():
            x, y = self._origin()
            self.win.show_image(img, x, y)

    def _origin(self) -> tuple[int, int]:
        cx, bottom = self._anchor or (600 + W // 2, 900 + H)
        return cx - self.w // 2 - art.M, bottom - self.h - art.M

    def _place_and_show(self) -> None:
        if self._drag.moving:
            pass
        elif self._spot and (work := _work(self._qpoint(self._spot))):
            self._anchor = meetui.fit_spot(self._spot, (self.w, self.h), work)
        elif work := _work():
            left, _, right, bottom = work
            self._anchor = ((left + right) // 2, bottom - 80)
        else:
            self._anchor = (600 + W // 2, 900 + H)
        if self._img is not None:
            x, y = self._origin()
            self.win.show_image(self._img, x, y)

    @staticmethod
    def _qpoint(p):
        return qt()[0].QPoint(int(p[0]), int(p[1]))

    def _notice(self, msg: str) -> None:
        self._drawn = None
        self._present(art.notice(notice(msg)))

    def _dictating_pill(self, secs: int, level: float) -> None:
        self._levels.append(level)
        del self._levels[:-art.WAVE_N]
        self._drawn = None
        keys = self.hint.split(" to ")[0].split(" + ")
        lang = (self.lang_fn() or "").upper()
        self._present(art.dictating(secs, self._levels, keys, self.live_text, lang=lang))

    # --- mouse: drag the pill, open the meeting chip ---
    def _on_mouse(self, kind: str, e) -> None:
        if kind == "enter":
            self._hover, self._left_at = True, None
        elif kind == "leave":
            self._left_at = time.monotonic()  # tick() makes it count after LEAVE_GRACE
            return
        elif kind == "press":
            self._down = True
            self._never_press = self._on_never_button(self._cursor())
        elif kind == "release":
            self._down = False
            pressed, self._never_press = self._never_press, False
            if pressed and not self._drag.moving and self._on_never_button(self._cursor()):
                self._drag.cancel()  # a button click: no drop, and never half of the double-click that resets the spot
                self._step(time.monotonic())
                self._never(dict(self.meeting))
                return
        self._step(time.monotonic())

    def _on_never_button(self, cursor) -> bool:
        """Is the mouse on the open chip's Never for <App> button? The same logical-px box the picture drew."""
        box = art.never_box(self.meeting) if self.open and self.mode == "hidden" else None
        if box is None or not self._anchor or not cursor:
            return False
        x, y = self._origin()
        x0, y0, x1, y1 = box
        return x + art.M + x0 <= cursor[0] <= x + art.M + x1 and y + art.M + y0 <= cursor[1] <= y + art.M + y1

    def _never(self, view: dict) -> None:
        if self.on_never is not None:
            try:
                self.on_never(view)
            except Exception:
                log.exception("Never for this app failed")

    def _cursor(self) -> tuple[int, int]:
        p = qt()[1].QCursor.pos()
        return p.x(), p.y()

    def _over_pill(self, cursor) -> bool:
        if not self._anchor or not self._hover:
            return False
        x, y = self._origin()
        return meetui.hovering(cursor, (x + art.M, y + art.M, x + art.M + self.w, y + art.M + self.h))

    def _step(self, now: float, chip: bool | None = None) -> None:
        chip = (self.mode == "hidden") if chip is None else chip
        cursor = self._cursor()
        over = self._over_pill(cursor)
        act = self._drag.step(now, cursor, self._down, over, self._anchor)
        if act and act[0] == "move":
            work = _work(self._qpoint(cursor))
            self._anchor = meetui.fit_spot(act[1], (self.w, self.h), work) if work else act[1]
            self.win.move(*self._origin())
        elif act and act[0] == "drop":
            self._spot = self._anchor
            if self._spot_path:
                meetui.save_spot(self._spot_path, self._spot)
        elif act and act[0] == "reset":
            self._spot = None
            if self._spot_path:
                meetui.save_spot(self._spot_path, None)
            self._place_and_show()
        if chip and over != self.open and not self._drag.moving:
            self.open = over
            self._show_layer()

    # --- the meeting layer ---
    def _meeting_pill(self, view: dict) -> None:
        key = (view["label"], view["line"], view["busy"], view.get("never"), view.get("nomic"), self.open)
        if key == self._drawn:
            return
        self._present(art.meeting_open(view) if self.open else art.meeting_chip(view))
        self._place_and_show()
        self._drawn = key

    def _show_layer(self) -> None:
        if meetui.pill_layer(self.mode, self.meeting) == "meeting":
            self._meeting_pill(self.meeting)
        else:
            self._drawn = None
            self.win.hide()

    def set_meeting(self, view: dict | None) -> None:
        self.meeting = view
        if self.mode == "hidden" and time.monotonic() >= self._flash_until:
            self._show_layer()

    # --- the states ui.Ui calls ---
    def live(self, text: str) -> None:
        if self.mode == "recording":
            self.live_text = text or ""

    def recording(self, t0: float) -> None:
        self.mode, self._t0 = "recording", t0
        self.live_text = ""
        self._levels = []
        self._dictating_pill(0, 0.0)
        self._place_and_show()

    def busy(self) -> None:
        self.mode = "busy"
        self.live_text = ""
        self._busy_frame()
        self._place_and_show()

    def _busy_frame(self) -> None:
        self._drawn = None
        self._present(art.busy())

    def idle(self) -> None:
        self.mode = "hidden"
        self.live_text = ""
        if time.monotonic() >= self._flash_until:
            self._show_layer()

    def flash(self, msg: str, seconds: float = 2.0) -> None:
        self._flash_msg, self._flash_until = msg, time.monotonic() + seconds
        if self.mode == "recording":
            return
        self._notice(msg)
        self._place_and_show()

    def tick(self) -> None:
        """Called every 50 ms by the UI loop."""
        now = time.monotonic()
        if self._left_at is not None and now - self._left_at >= LEAVE_GRACE:
            self._hover, self._left_at = False, None
            self._step(now)
        draggable = bool((self.mode == "hidden" and self.meeting or self.mode == "recording") and not self._flash_until)
        self.win.set_clickable(draggable)
        if not draggable:
            self._drag.press = None
            self._drag.moving = False
        if self.mode == "recording":
            self._dictating_pill(int(now - self._t0), min(1.0, math.sqrt(self.level_fn()) * 4))
        elif self.mode == "hidden" and self._flash_until and now >= self._flash_until:
            self._flash_until = 0.0
            self._show_layer()
        elif self.mode == "busy" and self._flash_until and now >= self._flash_until:
            self._flash_until = 0.0
            self.busy()
        elif self.mode == "busy" and not self._flash_until:
            self._busy_frame()


PW = 360  # the prompt box's least width
PAD, BH, GAP, TILE = 18, 32, 8, 38


class PromptWindow:
    """The clickable box above the pill: a call started, long silence, transcript ready. Never takes focus from the
    call window. The same layout and colours as Windows (ecoscribe/platform/windows/shell.py)."""

    def __init__(self, root, on_answer):
        self.root, self.on_answer = root, on_answer
        self.prompt: meetui.Prompt | None = None
        self.box = None
        self._later: list[meetui.Prompt] = []
        self.lang = "sv"

    def show(self, prompt: meetui.Prompt) -> None:
        if meetui.placement(self.prompt, prompt) == "queue":
            self._later.append(prompt)
            return
        self._close()
        self.prompt = prompt
        self.lang = prompt.lang or "sv"
        self.box = _PromptBox(self, prompt)
        self.box.place()

    def _answer(self, choice: str) -> None:
        p = self.prompt
        lang = self.lang if p and p.kind == "start" else None
        self.hide()
        if p is not None and choice != "hide":
            try:
                self.on_answer(p, choice, lang)
            except Exception:
                log.exception("prompt answer failed")

    def dismiss(self, kind: str = "start") -> None:
        if self.prompt is not None and self.prompt.kind == kind:
            self.hide()

    def _close(self) -> None:
        if self.box is not None:
            try:
                self.box.close()
            except Exception:
                pass
        self.box, self.prompt = None, None

    def hide(self) -> None:
        self._close()
        if self._later:
            nxt = self._later.pop(0)
            nxt.opened_at = time.monotonic()
            self.show(nxt)

    def tick(self) -> None:
        if self.prompt is None:
            return
        now = time.monotonic()
        what = self.prompt.expired(now)
        if what is not None:
            self._answer(what)
            return
        if self.box is not None:
            self.box.update_texts(now)


class _PromptBox:
    """The prompt box as one painted widget: the card, the icon tile, the title and question, the language chip,
    the buttons and the countdown line along the bottom."""

    def __init__(self, owner: PromptWindow, prompt):
        QtCore, QtGui, QtWidgets = qt()
        self.owner, self.prompt = owner, prompt
        box = self

        class View(QtWidgets.QWidget):
            def paintEvent(self, _e):
                box.paint(QtGui.QPainter(self))

            def mouseMoveEvent(self, e):
                box.hover(e.position().toPoint())

            def mousePressEvent(self, e):
                box.click(e.position().toPoint(), e.globalPosition().toPoint())

            def leaveEvent(self, _e):
                box.hover(None)

        F = QtCore.Qt.WindowType
        self.w = View(None, F.FramelessWindowHint | F.WindowStaysOnTopHint | F.Tool | F.WindowDoesNotAcceptFocus
                      | F.X11BypassWindowManagerHint)
        self.w.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground)
        self.w.setAttribute(QtCore.Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.w.setMouseTracking(True)
        self.w.setWindowTitle("Ecoscribe")
        self.f_title, self.f_text, self.f_btn = _font(11, True), _font(10), _font(10, True)
        self.hot = None
        self.layout(time.monotonic())

    def layout(self, now: float) -> None:
        _, QtGui, _ = qt()
        p = self.prompt
        fm_t, fm_x, fm_b = QtGui.QFontMetrics(self.f_title), QtGui.QFontMetrics(self.f_text), QtGui.QFontMetrics(self.f_btn)
        labels = [(p.button_text(c, now), c) for _l, c in p.buttons]
        bws = [fm_b.horizontalAdvance(t) + 32 for t, _c in labels]
        self.tx = PAD + TILE + 14
        width = max(PW, sum(bws) + GAP * (len(bws) - 1) + 2 * PAD, self.tx + fm_t.horizontalAdvance(p.title) + PAD)
        y = PAD + 1
        self.title_y = y
        y += fm_t.lineSpacing() + 4
        self.question_rect = None
        if p.question:
            r = fm_x.boundingRect(0, 0, width - self.tx - PAD, 1000, _wrap_flags(), p.question)
            self.question_rect = (self.tx, y, width - self.tx - PAD, r.height())
            y += r.height() + 4
        y = max(y, PAD + TILE)
        self.chip = None
        if p.kind == "start":
            cw = max(fm_x.horizontalAdvance(n) for n in [meetui.lang_label(p.lang or "sv"), *(n for _, n in meetui.LANGS)]) + 44
            self.chip = (self.tx, y + 4, cw, 28)
            y += 28 + 12
        y += 10
        self.buttons = []
        x = width - PAD
        for i, ((text, choice), bw) in reversed(list(enumerate(zip(labels, bws)))):
            self.buttons.append({"rect": (x - bw, y, bw, BH), "choice": choice, "text": text, "primary": i == 0})
            x -= bw + GAP
        self.width, self.height = width, y + BH + PAD + 2

    def place(self) -> None:
        work = _work()
        if work:
            left, _, right, bottom = work
            x, y = (left + right - self.width) // 2, bottom - art.MH - 80 - self.height - 12
        else:
            x, y = 600, 760
        self.w.setGeometry(int(x), int(y), self.width, self.height)
        self.w.show()

    def close(self) -> None:
        self.w.close()
        self.w.deleteLater()

    def update_texts(self, now: float) -> None:
        changed = False
        for b in self.buttons:
            t = self.prompt.button_text(b["choice"], now)
            if t != b["text"]:
                b["text"], changed = t, True
        self.w.update()  # the countdown line drains every tick
        if changed:
            pass

    def _hit(self, pos):
        if pos is None:
            return None
        for b in self.buttons:
            x, y, w, h = b["rect"]
            if x <= pos.x() <= x + w and y <= pos.y() <= y + h:
                return b["choice"]
        if self.chip:
            x, y, w, h = self.chip
            if x <= pos.x() <= x + w and y <= pos.y() <= y + h:
                return "lang"
        return None

    def hover(self, pos) -> None:
        QtCore = qt()[0]
        hot = self._hit(pos)
        if hot != self.hot:
            self.hot = hot
            self.w.setCursor(QtCore.Qt.CursorShape.PointingHandCursor if hot else QtCore.Qt.CursorShape.ArrowCursor)
            self.w.update()

    def click(self, pos, global_pos) -> None:
        hit = self._hit(pos)
        if hit == "lang":
            self._lang_menu(global_pos)
        elif hit:
            self.owner._answer(hit)

    def _lang_menu(self, at) -> None:
        _, QtGui, QtWidgets = qt()
        menu = QtWidgets.QMenu()
        group = QtGui.QActionGroup(menu)
        for code, name in meetui.LANGS:
            a = menu.addAction(name)
            a.setCheckable(True)
            a.setChecked(code == self.owner.lang)
            group.addAction(a)
            a.triggered.connect(lambda _c=False, code=code: (setattr(self.owner, "lang", code), self.w.update()))
        menu.exec(at)

    def paint(self, p) -> None:
        QtCore, QtGui, _ = qt()
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        p.setPen(QtCore.Qt.PenStyle.NoPen)
        p.setBrush(QtGui.QColor(P.INK))
        p.drawRoundedRect(QtCore.QRectF(0, 0, self.width, self.height), 20, 20)
        # the icon tile
        p.setBrush(QtGui.QColor(P.TILE_CALL if self.prompt.kind == "start" else P.TILE_NOTE))
        p.drawRoundedRect(QtCore.QRectF(PAD, PAD, TILE, TILE), 11, 11)
        cx, cy = PAD + TILE / 2, PAD + TILE / 2
        if self.prompt.kind == "start":
            p.setBrush(QtGui.QColor(P.CLAY_BRIGHT))
            p.drawEllipse(QtCore.QPointF(cx, cy), 6, 6)
        else:
            kind = self.prompt.kind if self.prompt.kind in glyphs.GLYPHS else "doc"
            p.drawImage(QtCore.QPointF(PAD, PAD), qimage(art.glyph_image(kind, TILE, 22, P.AEGEAN_MUTED, 1.8)))
        # the texts
        p.setPen(QtGui.QColor(P.PAPER))
        p.setFont(self.f_title)
        fm = QtGui.QFontMetrics(self.f_title)
        p.drawText(QtCore.QPointF(self.tx, self.title_y + fm.ascent()), self.prompt.title)
        if self.question_rect:
            p.setPen(QtGui.QColor(P.LINE))
            p.setFont(self.f_text)
            x, y, w, h = self.question_rect
            p.drawText(QtCore.QRectF(x, y, w, h), _wrap_flags(), self.prompt.question)
        if self.chip:
            x, y, w, h = self.chip
            p.setPen(QtCore.Qt.PenStyle.NoPen)
            p.setBrush(QtGui.QColor(P.PILL_OFF if self.hot == "lang" else P.INK_2))
            p.drawRoundedRect(QtCore.QRectF(x, y, w, h), h / 2, h / 2)
            p.setPen(QtGui.QColor(P.PAPER))
            p.setFont(self.f_text)
            name = meetui.lang_label(self.owner.lang)
            p.drawText(QtCore.QRectF(x + 12, y, w - 24, h), int(QtCore.Qt.AlignmentFlag.AlignVCenter), name)
            p.setPen(QtGui.QColor(P.LINE))
            p.drawText(QtCore.QRectF(x + w - 24, y, 14, h), int(QtCore.Qt.AlignmentFlag.AlignCenter), "▾")
        for b in self.buttons:
            x, y, w, h = b["rect"]
            hot = self.hot == b["choice"]
            fill, ink = ((P.PAPER_HOVER if hot else P.PAPER), P.INK) if b["primary"] else \
                ((P.INK_2 if hot else P.PILL_OFF), P.PAPER)
            p.setPen(QtCore.Qt.PenStyle.NoPen)
            p.setBrush(QtGui.QColor(fill))
            p.drawRoundedRect(QtCore.QRectF(x, y, w, h), h / 2, h / 2)
            p.setPen(QtGui.QColor(ink))
            p.setFont(self.f_btn)
            p.drawText(QtCore.QRectF(x, y, w, h), int(QtCore.Qt.AlignmentFlag.AlignCenter), b["text"])
        # the countdown drains along the bottom edge
        left = max(0.0, 1 - (time.monotonic() - self.prompt.opened_at) / self.prompt.timeout_s)
        pen = QtGui.QPen(QtGui.QColor(P.AEGEAN_MID), 3)
        pen.setCapStyle(QtCore.Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        yb = self.height - 2
        if left > 0:
            p.drawLine(QtCore.QPointF(20, yb), QtCore.QPointF(20 + (self.width - 40) * left, yb))
        p.end()


def _wrap_flags() -> int:
    QtCore = qt()[0]
    return int(QtCore.Qt.TextFlag.TextWordWrap | QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignTop)


_family: str | None = None


def _font(pt: float, bold: bool = False):
    """The app's font (Hanken Grotesk, the window's) at Windows' Segoe UI sizes; the system's sans if it won't load."""
    global _family
    _, QtGui, _ = qt()
    if _family is None:
        _family = ""
        fid = QtGui.QFontDatabase.addApplicationFont(str(art.FONT))
        fams = QtGui.QFontDatabase.applicationFontFamilies(fid) if fid >= 0 else []
        _family = fams[0] if fams else ""
    f = QtGui.QFont(_family) if _family else QtGui.QFont()
    f.setPointSizeF(pt)
    f.setBold(bold)
    return f


class Tray:
    """ui.Tray for Linux: a StatusNotifierItem through QSystemTrayIcon (KDE's system tray, GNOME with the
    AppIndicator extension). The same items as the Windows and Mac trays, rebuilt each time the menu opens."""

    def __init__(self, app_ref, log_path: Path, on_quit, open_window=None, meeting_label=None, on_meeting=None,
                 open_meetings=None, meeting_state=None, last_lang=None, start_meeting=None,
                 dict_langs=None, dict_lang=None, set_dict_lang=None):
        _, QtGui, QtWidgets = qt()
        from ...icon import TRAY, tray_image
        self.a = dict(app_ref=app_ref, log_path=log_path, on_quit=on_quit, open_window=open_window,
                      meeting_label=meeting_label, on_meeting=on_meeting, open_meetings=open_meetings,
                      meeting_state=meeting_state, last_lang=last_lang, start_meeting=start_meeting,
                      dict_langs=dict_langs, dict_lang=dict_lang, set_dict_lang=set_dict_lang)
        self._icons = {s: QtGui.QIcon(QtGui.QPixmap.fromImage(qimage(tray_image(s)))) for s in TRAY}
        self._state = "idle"
        self.icon = QtWidgets.QSystemTrayIcon(self._icons["idle"])
        self.icon.setToolTip("Ecoscribe")
        self.menu = QtWidgets.QMenu()
        self.menu.aboutToShow.connect(self._build)
        self.icon.setContextMenu(self.menu)
        self.icon.activated.connect(self._activated)
        self._build()
        self.icon.show()
        if not QtWidgets.QSystemTrayIcon.isSystemTrayAvailable():
            log.warning("no system tray on this desktop: Ecoscribe runs without its tray icon")

    def _activated(self, reason) -> None:
        QtWidgets = qt()[2]
        if reason == QtWidgets.QSystemTrayIcon.ActivationReason.Trigger and self.a["open_window"]:
            self.a["open_window"]()

    def entries(self) -> list:
        """The menu as data: (title, action | None, checked, submenu entries | None); None = separator."""
        a = self.a
        out = [("Open Ecoscribe", a["open_window"], False, None), None]
        if a["dict_langs"] and a["dict_lang"] and a["set_dict_lang"]:
            cur = a["dict_lang"]()
            out.append(("Next dictation in", None, False,
                        [(n, (lambda c=c: a["set_dict_lang"](c)), cur == c, None) for c, n in a["dict_langs"]]))
        if a["meeting_label"] and a["on_meeting"] and a["meeting_state"] and a["start_meeting"]:
            if meetui.tray_recording(a["meeting_state"]()):
                out.append((a["meeting_label"](), a["on_meeting"], False, None))
            else:
                last = a["last_lang"]() if a["last_lang"] else "sv"
                out.append(("Transcribe meeting now", None, False,
                            [(n, (lambda c=c: a["start_meeting"](c)), checked, None)
                             for c, n, checked in meetui.tray_lang_items(last)]))
            out.append(("Open Meetings", a["open_meetings"], False, None))
            out.append(None)
        out += [("Copy last", lambda: a["app_ref"]().copy_last(), False, None),
                ("Cancel recording", lambda: a["app_ref"]().on_action("cancel"), False, None),
                ("Open log", lambda: _open(a["log_path"]), False, None),
                ("Quit", a["on_quit"], False, None)]
        return out

    def _fill(self, menu, entries) -> None:
        menu.clear()
        for e in entries:
            if e is None:
                menu.addSeparator()
                continue
            title, fn, checked, sub = e
            if sub is not None:
                self._fill(menu.addMenu(title), sub)
                continue
            act = menu.addAction(title)
            if checked:
                act.setCheckable(True)
                act.setChecked(True)
            if fn is not None:
                act.triggered.connect(lambda _c=False, fn=fn: _safe(fn))
            else:
                act.setEnabled(False)

    def _build(self) -> None:
        self._fill(self.menu, self.entries())

    def set_state(self, state: str) -> None:
        if state == self._state:
            return
        self._state = state
        self.icon.setIcon(self._icons.get(state, self._icons["idle"]))

    def refresh(self) -> None:
        pass  # rebuilt every time it opens

    def stop(self) -> None:
        try:
            self.icon.hide()
        except Exception:
            pass


def _safe(fn) -> None:
    try:
        fn()
    except Exception:
        log.exception("tray action failed")


def _open(path) -> None:
    from .desktop import startfile
    startfile(str(path))  # xdg-open with the system's libraries (dictado-1iks)


class Sounds:
    """The start / stop / cancel / error tones, played by PipeWire's pw-play (paplay as the fallback)."""

    def __init__(self, folder: Path, enabled: bool = True):
        from ...ui import _tone
        self.enabled = enabled
        self.files = {}
        folder.mkdir(parents=True, exist_ok=True)
        for name, (f0, f1, ms) in {"start": (660, 880, 70), "stop": (880, 660, 70),
                                   "cancel": (440, 440, 120), "error": (330, 220, 160)}.items():
            p = folder / f"{name}.wav"
            if not p.exists():
                _tone(p, f0, f1, ms)
            self.files[name] = p
        self.player = next((p for p in ("pw-play", "paplay") if shutil.which(p)), None)

    def play(self, name: str) -> None:
        if not self.enabled or name not in self.files or not self.player:
            return
        try:
            from .desktop import system_env
            subprocess.Popen([self.player, str(self.files[name])], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True, env=system_env())
        except OSError:
            log.exception("sound not played")


def cancel_hint(hk) -> str:
    """The pill's hint, as on Windows (hotkeys.cancel_hint)."""
    from ...hotkeys import cancel_hint as hint
    return hint(hk.key)
