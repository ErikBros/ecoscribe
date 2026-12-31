"""The Linux tray, pill and prompt box (dictado-dbae.6) on Qt's offscreen platform: nothing reaches the screen."""
import os
import sys
import time

import pytest

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux code (ecoscribe/platform/linux)")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture(scope="module")
def root():
    from ecoscribe.platform.linux import shell
    return shell.Root(platform="offscreen")


def pump(root, s=0.05):
    end = time.monotonic() + s
    while time.monotonic() < end:
        root.app.processEvents()


def test_after_runs_on_the_main_loop_from_any_thread(root):
    import threading
    got = []
    t = threading.Thread(target=lambda: root.after(0, got.append, "now"))
    t.start()
    t.join()
    root.after(10, got.append, "later")
    pump(root, 0.2)
    assert got == ["now", "later"]


def test_the_pill_shows_each_state_and_hides(root):
    from ecoscribe.platform.linux import shell
    o = shell.Overlay(root, level_fn=lambda: 0.04)
    o.recording(time.monotonic())
    pump(root)
    assert o.win.visible() and o.win.image is not None
    w0 = o.win.image.width()
    o.live("hello there, this is a longer live line")
    o.tick()
    assert o.win.image.height() > 0 and o.win.image.width() >= w0
    assert o.win.clickable  # a dictating pill can be dragged
    o.busy()
    o.tick()
    assert o.win.visible()
    o.idle()
    pump(root)
    assert not o.win.visible()
    o.flash("Copied", 0.05)
    assert o.win.visible() and not o.win.clickable
    time.sleep(0.06)
    o.tick()
    pump(root)
    assert not o.win.visible()


def test_the_meeting_chip_opens_on_hover(root):
    from ecoscribe.platform.linux import shell
    o = shell.Overlay(root)
    view = {"label": "Meeting 0:12", "line": "the latest line", "busy": False}
    o.set_meeting(view)
    pump(root)
    assert o.win.visible()
    closed = o.win.image.width()
    o.open = True
    o._show_layer()
    assert o.win.image.width() > closed
    o.set_meeting(None)
    assert not o.win.visible()


def test_a_leave_from_the_pills_own_resize_keeps_it_open(root, monkeypatch):
    """Opening the chip resizes the window under the mouse; XWayland then sends a leave and an enter. The chip must
    stay open through that pair, and close only when the mouse has really gone (dictado-45es: it cycled
    open, closed, open while the user held still)."""
    from ecoscribe.platform.linux import shell
    o = shell.Overlay(root)
    o.set_meeting({"label": "Meeting 0:12", "line": "the latest line", "busy": False})
    pump(root)
    x, y = o._origin()
    monkeypatch.setattr(o, "_cursor", lambda: (x + shell.art.M + 10, y + shell.art.M + 10))
    o._on_mouse("enter", None)
    assert o.open
    draws = []
    real = o.win.show_image
    monkeypatch.setattr(o.win, "show_image", lambda img, x, y: (draws.append((x, y)), real(img, x, y)))
    o._on_mouse("leave", None)  # the resize's leave ...
    o.tick()
    o._on_mouse("enter", None)  # ... and its enter, a moment later
    o.tick()
    assert o.open and not draws
    o._on_mouse("leave", None)  # the mouse really leaves
    o.tick()
    assert o.open  # not yet: a leave waits its grace first
    o._left_at -= shell.LEAVE_GRACE + 0.01
    o.tick()
    assert not o.open and draws


def test_dragging_moves_and_saves_the_spot(root, tmp_path, monkeypatch):
    from ecoscribe.platform.linux import shell
    o = shell.Overlay(root)
    o.remember_at(tmp_path / "pill.json")
    o.recording(time.monotonic())
    pump(root)
    x, y = o._origin()
    cx, cy = x + shell.art.M + o.w // 2, y + shell.art.M + o.h // 2
    pos = {"p": (cx, cy)}
    monkeypatch.setattr(o, "_cursor", lambda: pos["p"])
    o._on_mouse("enter", None)
    o._on_mouse("press", None)
    pos["p"] = (cx - 200, cy - 100)
    o._on_mouse("move", None)
    o._on_mouse("release", None)
    assert (tmp_path / "pill.json").exists()
    assert o._spot is not None and o._spot != (cx, cy)


def test_prompt_box_answers_and_counts_down(root):
    from ecoscribe import meetui
    from ecoscribe.platform.linux import shell
    answers = []
    pw = shell.PromptWindow(root, lambda p, choice, lang: answers.append((choice, lang)))
    prompt = _a_start_prompt(meetui)
    pw.show(prompt)
    pump(root)
    assert pw.box is not None and pw.box.w.isVisible()
    assert pw.box.chip is not None  # a call: the language chip
    pw.lang = "en"
    pw.tick()
    pw._answer("transcribir")
    assert answers == [("transcribir", "en")] and pw.box is None


def test_prompt_chip_names_a_language_outside_the_list(root, monkeypatch):
    """dictado-f9wr: an app's remembered mix the list no longer offers was drawn as "Swedish"."""
    from ecoscribe import meetui
    from ecoscribe.platform.linux import shell
    monkeypatch.setattr(meetui, "LANGS", [("en", "English"), ("auto", "Detect")])
    asked, real = [], meetui.lang_label
    monkeypatch.setattr(meetui, "lang_label", lambda c: asked.append(real(c)) or real(c), raising=False)
    pw = shell.PromptWindow(root, lambda *a: None)
    pw.show(meetui.Prompt("start", "zoom", "en,es", time.monotonic()))
    pump(root)
    pw.box.w.grab()  # paints it
    wide = pw.box.chip[2]
    pw._answer("ahora_no")
    assert set(asked) == {"English + Spanish"}
    pw.show(meetui.Prompt("start", "zoom", "en", time.monotonic()))
    assert wide > pw.box.chip[2]  # the longer name gets the room it needs
    pw._answer("ahora_no")


def _a_start_prompt(meetui):
    return meetui.Prompt("start", "zoom", "sv", time.monotonic())


def test_tray_menu_has_the_windows_items(root, tmp_path):
    from ecoscribe.platform.linux import shell
    t = shell.Tray(lambda: None, tmp_path / "log", lambda: None, open_window=lambda: None)
    titles = [e[0] for e in t.entries() if e]
    assert titles[0] == "Open Ecoscribe" and titles[-1] == "Quit" and "Copy last" in titles
    t._build()
    assert len(t.menu.actions()) >= 5
    t.set_state("recording")
    t.stop()


def test_sounds_play_through_pipewire(tmp_path, monkeypatch):
    from ecoscribe.platform.linux import shell
    calls = []
    monkeypatch.setattr(shell.subprocess, "Popen", lambda cmd, **k: calls.append(cmd))
    s = shell.Sounds(tmp_path / "sounds")
    s.player = "pw-play"
    s.play("start")
    assert calls == [["pw-play", str(tmp_path / "sounds" / "start.wav")]]
    s.enabled = False
    s.play("stop")
    assert len(calls) == 1


def test_pill_window_is_logical_size_at_125_percent(root):
    """dictado-dbae.20: a picture drawn for 125% fills a window of the logical size, shown 1:1."""
    from ecoscribe.platform.linux import shell
    img = shell.art.busy(now=0)
    try:
        shell.art.set_scale(1.25)
        big = shell.art.busy(now=0)
    finally:
        shell.art.set_scale(1)
    assert all(abs(a - b) <= 3 for a, b in zip(shell.logical(big), img.size))  # text measures a hair wider when drawn larger
    q = shell.qimage(big)
    assert q.devicePixelRatio() == 1.25 and q.width() == big.width


# ---------- dictado-p49p.5: the open chip's Never for <App> button ----------
NEVER_VIEW = {"label": "Taking notes 2:14", "short": "2:14", "line": "…so the release can wait until Monday",
              "busy": False, "never": "Never for Signal"}


def _open_chip(root, monkeypatch, tmp_path, view=NEVER_VIEW):
    from ecoscribe.platform.linux import shell
    o = shell.Overlay(root)
    o.remember_at(tmp_path / "pill.json")
    o._spot = (700, 700)  # a spot the user picked: a double-click would put the pill back
    fired = []
    o.on_never = fired.append
    o.set_meeting(dict(view))
    pump(root)
    pos = {"p": None}
    x, y = o._origin()
    pos["p"] = (x + shell.art.M + 12, y + shell.art.M + 12)
    monkeypatch.setattr(o, "_cursor", lambda: pos["p"])
    o._on_mouse("enter", None)
    o.tick()
    assert o.open
    return o, pos, fired


def _button_centre(o):
    from ecoscribe.platform.linux import shell
    x, y = o._origin()
    x0, y0, x1, y1 = shell.art.never_box(o.meeting)
    return round(x + shell.art.M + (x0 + x1) / 2), round(y + shell.art.M + (y0 + y1) / 2)


def _click(o, pos, at):
    pos["p"] = at
    o._on_mouse("move", None)
    o._on_mouse("press", None)
    o._on_mouse("release", None)


def test_a_click_on_the_never_button_runs_it_once(root, monkeypatch, tmp_path):
    o, pos, fired = _open_chip(root, monkeypatch, tmp_path)
    _click(o, pos, _button_centre(o))
    assert len(fired) == 1 and fired[0]["never"] == "Never for Signal"


def test_a_click_elsewhere_on_the_open_chip_does_not(root, monkeypatch, tmp_path):
    from ecoscribe.platform.linux import shell
    o, pos, fired = _open_chip(root, monkeypatch, tmp_path)
    x, y = o._origin()
    _click(o, pos, (x + shell.art.M + 60, y + shell.art.M + 20))  # on the label
    bx, by = _button_centre(o)
    x0 = x + shell.art.M + shell.art.never_box(o.meeting)[0]
    _click(o, pos, (round(x0) - 4, by))  # just left of the button
    assert fired == []


def test_a_drag_that_starts_on_the_button_moves_the_pill_and_does_not_run_it(root, monkeypatch, tmp_path):
    o, pos, fired = _open_chip(root, monkeypatch, tmp_path)
    bx, by = _button_centre(o)
    pos["p"] = (bx, by)
    o._on_mouse("move", None)
    o._on_mouse("press", None)
    pos["p"] = (bx - 150, by - 80)
    o._on_mouse("move", None)
    o._on_mouse("release", None)
    assert fired == [] and o._spot not in (None, (700, 700))
    assert (tmp_path / "pill.json").exists()


def test_button_clicks_never_count_toward_the_double_click(root, monkeypatch, tmp_path):
    from ecoscribe.platform.linux import shell
    o, pos, fired = _open_chip(root, monkeypatch, tmp_path)
    x, y = o._origin()
    chip = (x + shell.art.M + 60, y + shell.art.M + 20)
    _click(o, pos, chip)
    _click(o, pos, _button_centre(o))  # chip, then button, fast: no reset
    _click(o, pos, _button_centre(o))  # button, button
    _click(o, pos, chip)  # button, then chip
    assert o._spot == (700, 700) and len(fired) == 2
    _click(o, pos, chip)  # two clicks on the chip itself still reset it
    assert o._spot is None


def test_the_never_button_click_at_125_percent(root, monkeypatch, tmp_path):
    from ecoscribe.platform.linux import shell
    shell.art.set_scale(1.25)
    try:
        o, pos, fired = _open_chip(root, monkeypatch, tmp_path)
        assert o.win.image.devicePixelRatio() == 1.25
        _click(o, pos, _button_centre(o))
        x, y = o._origin()
        x0, y0, x1, y1 = shell.art.never_box(o.meeting)
        _click(o, pos, (round(x + shell.art.M + x1) + 4, round(y + shell.art.M + (y0 + y1) / 2)))  # right of it
        assert len(fired) == 1
    finally:
        shell.art.set_scale(1)


def test_no_never_button_no_click(root, monkeypatch, tmp_path):
    view = {k: v for k, v in NEVER_VIEW.items() if k != "never"}
    o, pos, fired = _open_chip(root, monkeypatch, tmp_path, view=view)
    x, y = o._origin()
    _click(o, pos, (x + shell_m() + o.w - 40, y + shell_m() + 28))
    assert fired == []


def shell_m():
    from ecoscribe.platform.linux import shell
    return shell.art.M
