import threading
import time

import pytest

from ecoscribe.platform.windows import deliver as dl
from ecoscribe.platform.windows.sendkeys import send_keys
from tests.winhelp import Target

pytestmark = pytest.mark.win


@pytest.fixture
def target():
    t = Target("EcoscribeTargetDeliver")
    assert t.focus()
    yield t
    t.close()


def test_pastes_and_restores_clipboard(target):
    dl.set_clipboard_text("SENTINEL", private=False)
    r = dl.deliver("Hola mundo ", restore_delay_s=0.4)
    assert r.pasted and r.reason == "ok"
    assert r.target_exe.lower() == "python.exe"
    assert target.wait_text(lambda t: t == "Hola mundo ") == "Hola mundo "
    time.sleep(0.8)
    assert dl.get_clipboard_text() == "SENTINEL"


def test_undo_takes_back_the_paste_in_that_window(target):
    r = dl.deliver("Taken back ", restore_delay_s=0.2)
    assert r.pasted and r.window == target.hwnd == dl.foreground_window()
    assert target.wait_text(lambda t: t == "Taken back ") == "Taken back "
    assert dl.undo_paste()
    assert target.wait_text(lambda t: t == "") == ""


def test_the_selection_is_copied_and_the_edit_replaces_it(target):
    dl.deliver("Teh shop ", restore_delay_s=0.2)
    assert target.wait_text(lambda t: t == "Teh shop ") == "Teh shop "
    time.sleep(0.5)
    dl.set_clipboard_text("SENTINEL", private=False)
    send_keys([(0x10, True), (0x24, True), (0x24, False), (0x10, False)])  # Shift+Home: select the line
    time.sleep(0.2)
    got = dl.copy_selection()
    assert got == "Teh shop ", repr(got)
    assert dl.get_clipboard_text() == "SENTINEL"  # the user's clipboard is back
    assert dl.deliver("The shop", restore_delay_s=0.2).pasted
    assert target.wait_text(lambda t: t == "The shop") == "The shop"


def test_nothing_selected_copies_nothing(target):
    assert dl.copy_selection(timeout_s=0.3) is None


def test_unicode_roundtrip(target):
    s = "Mañana, Ελλάδα, naïve, 😀 "
    dl.deliver(s, restore_delay_s=0.2)
    assert target.wait_text(lambda t: t == s) == s


def test_shift_held_waits_then_pastes(target):
    send_keys([(0x10, True)])
    holder = threading.Timer(0.5, lambda: send_keys([(0x10, False)]))
    holder.start()
    r = dl.deliver("Plain paste ", restore_delay_s=0.2)
    holder.join()
    assert r.waited_ms >= 400
    assert target.wait_text(lambda t: t == "Plain paste ") == "Plain paste "


def _hold_clipboard(seconds):
    """Another process holds the clipboard WITH an owner window, like real apps do.
    (OpenClipboard(NULL) does not block other processes, measured 2026-10-01.)
    If someone else has it open right then (the clipboard service reading the last paste), the holder
    retries for up to 3 s instead of dying with Access denied (dictado-v6fe)."""
    import subprocess
    import sys
    code = ("import win32clipboard,win32gui,time\n"
            "h=win32gui.CreateWindowEx(0,'STATIC','holder',0,0,0,0,0,0,0,0,None)\n"
            "end=time.monotonic()+3\n"
            "while True:\n"
            "    try:\n"
            "        win32clipboard.OpenClipboard(h)\n"
            "        break\n"
            "    except win32clipboard.error:\n"
            "        if time.monotonic()>end: raise\n"
            "        time.sleep(0.01)\n"
            "print('held',flush=True)\n"
            f"time.sleep({seconds})\nwin32clipboard.CloseClipboard()\n")
    p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
    assert p.stdout.readline().strip() == "held"
    return p


def test_holder_waits_for_a_busy_clipboard():
    """dictado-v6fe: the holder itself must not fail when another reader has the clipboard open right then
    (the clipboard service reading the last paste, a restore): it waits its turn like real apps do."""
    first = _hold_clipboard(0.6)
    second = _hold_clipboard(0.1)  # starts while the first one still holds it
    assert first.wait(5) == 0 and second.wait(5) == 0


def test_clipboard_busy_retries(target):
    p = _hold_clipboard(0.1)
    r = dl.deliver("busy ok ", restore_delay_s=0.2)
    p.wait(5)
    assert r.pasted and target.wait_text(lambda x: x == "busy ok ") == "busy ok "

    p = _hold_clipboard(2.0)
    r = dl.deliver("never ", restore_delay_s=0.2)
    p.wait(5)
    assert not r.pasted and r.reason == "clipboard_busy"


def test_user_copied_meanwhile_not_clobbered(target):
    dl.set_clipboard_text("OLD", private=False)
    dl.deliver("x ", restore_delay_s=0.5)
    time.sleep(0.2)
    dl.set_clipboard_text("NEW", private=False)
    time.sleep(0.8)
    assert dl.get_clipboard_text() == "NEW"


def test_empty_is_noop(target):
    r = dl.deliver("")
    assert not r.pasted and r.reason == "empty"


def test_wait_clipboard_quiet_waits_for_readers():
    t = [0.0]
    owners = iter([1, 1, 1, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0])

    def clock():
        return t[0]

    def sleep(s):
        t[0] += s

    waited = dl._wait_clipboard_quiet(quiet_s=0.04, max_s=0.4, owner=lambda: next(owners, 0), clock=clock, sleep=sleep)
    assert 0.04 <= waited <= 0.08


def test_wait_clipboard_quiet_gives_up():
    t = [0.0]
    waited = dl._wait_clipboard_quiet(quiet_s=0.04, max_s=0.4, owner=lambda: 1,
                                      clock=lambda: t[0], sleep=lambda s: t.__setitem__(0, t[0] + s))
    assert 0.4 <= waited <= 0.42


def test_consecutive_deliveries_all_land(target):
    """Realistic spacing: dictations are seconds apart (talk + transcribe), so each
    write's clipboard watchers (incl. the clipboard service's read ~200 ms later and
    our own restore at 0.8 s) are done before the next paste. Firing them 100 ms apart
    collides with that late read; measured 2026-10-01, see runbook section 9."""
    import win32gui
    for i in range(10):
        time.sleep(1.2)
        before = target.text()
        r = dl.deliver(f"w{i} ", restore_delay_s=0.8)
        got = target.wait_text(lambda t, i=i: t.endswith(f"w{i} "), 2)
        fg = win32gui.GetForegroundWindow()
        assert got.endswith(f"w{i} "), (
            f"step {i}: reason={r.reason} delta={got[len(before):]!r} fg_is_target={fg == target.hwnd} "
            f"fg={win32gui.GetClassName(fg)}|{win32gui.GetWindowText(fg)[:40]} clip={dl.get_clipboard_text()!r} "
            f"pastes={target.pastes()[-3:]}")


def test_modifier_held_too_long_copies_instead_of_pasting(target):
    send_keys([(0x12, True)])  # Alt held past the 1.5 s wait
    try:
        r = dl.deliver("held alt ", restore_delay_s=0.2)
    finally:
        send_keys([(0x12, False)])
    assert not r.pasted and r.reason == "modifier_held"
    time.sleep(0.4)
    assert target.text() == ""
    assert dl.get_clipboard_text() == "held alt "  # left for a manual Ctrl+V, not restored away
