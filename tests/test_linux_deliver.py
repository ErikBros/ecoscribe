"""Linux paste: wl-clipboard calls, the virtual keyboard's key order, terminals, the KWin bridge's reports
(dictado-dbae.4, dictado-dbae.5). Pure logic with fakes: no Wayland, no /dev/uinput, no KWin needed."""
import json
import subprocess
import sys

import pytest

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux paste")


@pytest.fixture
def mods():
    from ecoscribe.platform.linux import deliver, kwin, keys
    return deliver, kwin, keys


class FakeDev:
    def __init__(self):
        self.out = []

    def write(self, etype, code, value):
        self.out.append((etype, code, value))

    def syn(self):
        self.out.append("syn")


def test_chord_presses_modifiers_first_and_releases_them_last(mods):
    _, _, keys = mods
    dev = FakeDev()
    n = keys.chord([keys.KEY_LEFTCTRL, keys.KEY_LEFTSHIFT], keys.KEY_V, dev=dev, sleep=lambda s: None)
    presses = [e for e in dev.out if e != "syn"]
    assert n == 6
    assert presses == [(1, 29, 1), (1, 42, 1), (1, 47, 1), (1, 47, 0), (1, 42, 0), (1, 29, 0)]
    assert dev.out.count("syn") == 6  # one report per key: apps see each press on its own


def test_terminal_gets_ctrl_shift_v(mods, monkeypatch):
    deliver, kwin, keys = mods
    sent = []
    monkeypatch.setattr(keys, "chord", lambda m, k, *a, **kw: sent.append((tuple(m), k)) or 4)
    keys.paste(terminal=True)
    keys.paste()
    assert sent == [((29, 42), 47), ((29,), 47)]
    assert deliver.is_terminal("konsole") and deliver.is_terminal("Ptyxis") and not deliver.is_terminal("firefox")


def test_app_name_from_kwin_window(mods):
    _, kwin, _ = mods
    assert kwin.app_name({"app": "org.kde.konsole"}) == "konsole"
    assert kwin.app_name({"app": "firefox", "cls": "firefox"}) == "firefox"
    assert kwin.app_name({"app": "", "cls": "Slack"}) == "slack"
    assert kwin.app_name({"app": "com.slack.Slack.desktop"}) == "slack"
    assert kwin.app_name(None) == ""
    assert kwin.window_id("{abc}") == kwin.window_id("{abc}") != kwin.window_id("{abd}")
    assert kwin.window_id("") == 0


def test_bridge_keeps_the_latest_reports(mods):
    _, kwin, _ = mods
    b = kwin.Bridge(service="org.ecoscribe.Bridge.test")
    w = {"id": "{1}", "app": "org.kde.kate", "cls": "kate", "pid": 5, "title": "notes.txt", "full": False,
         "normal": True}
    b.on_call("Active", (json.dumps(w),))
    b.on_call("Windows", (json.dumps([w, {"id": "{2}", "app": "firefox"}]),))
    assert b.active["title"] == "notes.txt" and len(b.windows) == 2 and b.updated
    b.on_call("Active", ("null",))  # the desktop has focus
    assert b.active is None
    b.on_call("Active", ("not json",))  # ignored, nothing breaks
    b.on_call("Other", (json.dumps(w),))
    assert b.active is None and len(b.windows) == 2


def test_kwin_script_points_at_our_service(mods):
    _, kwin, _ = mods
    s = kwin.SCRIPT.replace("%SERVICE%", "org.ecoscribe.Bridge.p1")
    assert 'const SVC = "org.ecoscribe.Bridge.p1"' in s
    assert "workspace.windowActivated.connect" in s and "callDBus" in s


class Run:
    """subprocess.run stand-in for wl-paste."""

    def __init__(self, types: str, text: bytes = b"", code: int = 0):
        self.types, self.text, self.code, self.calls = types, text, code, []

    def __call__(self, cmd, **kw):
        self.calls.append(cmd)
        if "--list-types" in cmd:
            return subprocess.CompletedProcess(cmd, self.code, stdout=self.types, stderr="")
        return subprocess.CompletedProcess(cmd, 0, stdout=self.text, stderr=b"")


def test_read_text_nontext_and_empty(mods):
    deliver, _, _ = mods
    assert deliver._read(Run("text/plain;charset=utf-8\nTEXT\n", "hej åäö".encode())) == ("hej åäö", False)
    assert deliver._read(Run("image/png\n")) == (None, True)
    assert deliver._read(Run("", code=1)) == (None, False)


class Popen:
    """subprocess.Popen stand-in for wl-copy."""

    made = []

    def __init__(self, cmd, **kw):
        self.cmd, self.kw, self.data = cmd, kw, b""
        Popen.made.append(self)
        me = self

        class In:
            def write(self, d):
                me.data += d

            def close(self):
                pass

        self.stdin = In()

    def wait(self, timeout=None):
        return 0


def test_set_clipboard_marks_dictation_sensitive_and_restore_not(mods):
    deliver, _, _ = mods
    Popen.made = []
    deliver.set_clipboard_text("a dictated line", private=True, popen=Popen)
    deliver.set_clipboard_text("what was there", private=False, popen=Popen)
    first, second = Popen.made
    assert "--sensitive" in first.cmd and "--sensitive" not in second.cmd
    assert first.data == b"a dictated line"
    assert first.kw["stderr"] == subprocess.DEVNULL  # a pipe here would hang: wl-copy's server keeps it open


def test_clipboard_files_are_a_uri_list(mods, tmp_path):
    deliver, _, _ = mods
    Popen.made = []
    f = tmp_path / "meeting notes.md"
    deliver.set_clipboard_files([f], popen=Popen)
    p = Popen.made[0]
    assert p.cmd[:3] == ["wl-copy", "--type", "text/uri-list"]
    assert p.data.decode() == f"file://{str(f).replace(' ', '%20')}\r\n"


@pytest.fixture
def desk(mods, monkeypatch):
    """A fake desktop: a clipboard, the app in front, held modifiers, the keys sent."""
    deliver, kwin, keys = mods
    st = {"clip": "earlier text", "front": {"id": "{w1}", "app": "org.kde.kate", "title": "notes"},
          "mods": False, "sent": []}
    monkeypatch.setattr(deliver, "_read", lambda: (st["clip"], False))
    monkeypatch.setattr(deliver, "get_clipboard_text", lambda: st["clip"])
    monkeypatch.setattr(deliver, "set_clipboard_text", lambda s, private=True: st.update(clip=s))
    monkeypatch.setattr(kwin, "active_window", lambda: st["front"])
    monkeypatch.setattr(keys, "modifiers_down", lambda: st["mods"])

    def chord(m, k, *a, **kw):
        st["sent"].append((tuple(m), k))
        if k == keys.KEY_C and st.get("selection") is not None:
            st["clip"] = st["selection"]
        return 2 * len(m) + 2
    monkeypatch.setattr(keys, "chord", chord)

    class T:  # restore runs at once instead of 0.8 s later
        def __init__(self, delay, fn, args=()):
            self.fn, self.args = fn, args

        def start(self):
            self.fn(*self.args)
    monkeypatch.setattr(deliver.threading, "Timer", T)
    return deliver, keys, st


def test_deliver_pastes_and_restores(desk):
    deliver, keys, st = desk
    r = deliver.deliver("hello there")
    assert r.pasted and r.reason == "ok" and r.target_exe == "kate"
    assert st["sent"] == [((29,), 47)]
    assert r.window == deliver.kwin.window_id("{w1}")
    assert st["clip"] == "earlier text"  # put back


def test_deliver_in_terminal_uses_ctrl_shift_v(desk):
    deliver, keys, st = desk
    st["front"] = {"id": "{t}", "app": "org.kde.konsole"}
    assert deliver.deliver("ls").pasted
    assert st["sent"] == [((29, 42), 47)]


def test_held_modifier_leaves_text_on_clipboard(desk, monkeypatch):
    deliver, keys, st = desk
    st["mods"] = True
    monkeypatch.setattr(deliver, "_wait_modifiers_released", lambda: 0)
    r = deliver.deliver("hello")
    assert not r.pasted and r.reason == "modifier_held" and st["clip"] == "hello" and not st["sent"]


def test_undo_never_in_a_terminal(desk):
    deliver, keys, st = desk
    assert deliver.undo_paste() is True and st["sent"] == [((29,), 44)]
    st["sent"].clear()
    st["front"] = {"id": "{t}", "app": "org.kde.konsole"}
    assert deliver.undo_paste() is False and not st["sent"]


def test_copy_selection_reads_and_restores(desk):
    deliver, keys, st = desk
    st["selection"] = "the selected words"
    assert deliver.copy_selection(timeout_s=0.2) == "the selected words"
    assert st["clip"] == "earlier text"
    st["selection"] = None  # nothing selected: Ctrl+C changes nothing
    assert deliver.copy_selection(timeout_s=0.1) is None
    assert st["clip"] == "earlier text"


def test_context_reads_the_front_window(mods, monkeypatch):
    _, kwin, _ = mods
    from ecoscribe import context
    from ecoscribe.platform.linux import context as lctx
    monkeypatch.setattr(kwin, "active_window", lambda: {"app": "org.mozilla.firefox", "title": "Inbox - Mail"})
    monkeypatch.setattr(kwin, "window_list", lambda: [{"title": "Chat with Ana Ortiz"}, {"title": ""}])
    assert context.foreground_title() == "Inbox - Mail"
    assert context.foreground_app() == "firefox"
    assert lctx.window_texts() == ["Inbox - Mail", "Chat with Ana Ortiz"]
    assert "Ortiz" in context.names_from_text(lctx.window_texts())
    assert lctx.classify_focus("entry", None, False) == "text"
    assert lctx.classify_focus("push button", False, False) == "other"
    assert lctx.classify_focus("filler", False, False) == "unknown"


def test_two_bridges_never_unload_each_others_script(mods, tmp_path):
    """dictado-dbae.21: each bridge loads, and on stop unloads, only its own KWin script."""
    kwin = mods[1]
    loaded, calls = set(), []

    class Reply:
        def __init__(self, v):
            self.body = (v,)

    def fake(self, path, iface, method, sig="", body=()):
        calls.append((self.service, method, tuple(body)))
        if method == "isScriptLoaded":
            return Reply(body[0] in loaded)
        if method == "loadScript":
            loaded.add(body[1]); return Reply(1)
        if method == "unloadScript":
            loaded.discard(body[0]); return Reply(True)
        return Reply(None)

    a = kwin.Bridge(service="org.ecoscribe.Bridge.p100", script_dir=tmp_path)
    b = kwin.Bridge(service="org.ecoscribe.Bridge.p200", script_dir=tmp_path)
    for br in (a, b):
        br._kwin = fake.__get__(br)
        br._ctl = object()
    a._load(); b._load()
    assert loaded == {"ecoscribe-bridge-p100", "ecoscribe-bridge-p200"}
    b.stop()
    assert loaded == {"ecoscribe-bridge-p100"}
    assert all(c[2][:1] != ("ecoscribe-bridge-p100",) for c in calls if c[0].endswith("p200"))
