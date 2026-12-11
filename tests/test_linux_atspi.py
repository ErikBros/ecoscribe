"""Reading inside windows on Linux through AT-SPI (dictado-dbae.16), with a fake accessibility bus."""
import sys
import time
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux code (ecoscribe/platform/linux)")
pytest.importorskip("jeepney")


def test_state_bits():
    from ecoscribe.platform.linux import atspi
    words = [(1 << atspi.STATE_EDITABLE) | (1 << atspi.STATE_FOCUSED), 0]
    assert atspi.has_state(words, atspi.STATE_EDITABLE) and atspi.has_state(words, atspi.STATE_FOCUSED)
    assert not atspi.has_state(words, 40) and not atspi.has_state([], 7)


def signal(member, body, sender=":1.9", path="/org/a11y/atspi/accessible/42"):
    from jeepney import HeaderFields, MessageType
    h = SimpleNamespace(message_type=MessageType.signal, fields={HeaderFields.member: member,
                                                                 HeaderFields.sender: sender, HeaderFields.path: path})
    return SimpleNamespace(header=h, body=body)


def test_only_gaining_focus_is_kept():
    from ecoscribe.platform.linux import atspi
    r = atspi.Reader(enable=False)
    r.on_signal(signal("StateChanged", ("focused", 0, 0, ("i", 0), {})))
    r.on_signal(signal("StateChanged", ("checked", 1, 0, ("i", 0), {})))
    assert r.focus is None
    r.on_signal(signal("StateChanged", ("focused", 1, 0, ("i", 0), {})))
    assert r.focus[:2] == (":1.9", "/org/a11y/atspi/accessible/42")


def fake_reader(tree, pids, focus=None, states=None, role="entry"):
    """A Reader whose D-Bus calls answer from dicts: tree {path: (name, [child paths])}, pids {bus: pid}."""
    from ecoscribe.platform.linux import atspi
    r = atspi.Reader(enable=False)
    r.ok = True
    r.focus = focus

    def ask(dest, path, iface, method, sig="", body=()):
        if method == "GetConnectionUnixProcessID":
            return (pids[body[0]],)
        if method == "GetChildren" and dest == atspi.REGISTRY:
            return ([(b, atspi.ROOT) for b in pids],)
        if method == "GetChildren":
            return ([(dest, c) for c in tree[path][1]],)
        if method == "Get":
            return (("s", tree[path][0]),)  # Properties.Get: one variant
        if method == "GetState":
            return (states or [0, 0],)
        if method == "GetRoleName":
            return (role,)
        raise AssertionError(method)
    r.ask = ask
    return r


def test_texts_of_the_front_app_within_the_budget():
    from ecoscribe.platform.linux import atspi
    tree = {atspi.ROOT: ("Mail", ["/a", "/b"]), "/a": ("Inbox", ["/c"]), "/b": ("", []), "/c": ("Ada Lovelace", [])}
    r = fake_reader(tree, {":1.5": 111, ":1.9": 222})
    assert r.texts(222) == ["Mail", "Inbox", "Ada Lovelace"]
    assert r.texts(222, max_nodes=2) == ["Mail", "Inbox"]
    assert r.texts(333) == [] and r.texts(0) == []
    r.focus = (":1.9", "/c", 20.0)  # a sandboxed app: no pid match, but its focus moved after the window came forward
    assert r.texts(333, since=10.0) == ["Mail", "Inbox", "Ada Lovelace"]
    assert r.texts(333, since=30.0) == []


def test_focus_kind_reads_the_focused_role_of_the_front_window(monkeypatch):
    from ecoscribe.platform.linux import atspi, context, kwin
    focused = [(1 << atspi.STATE_FOCUSED) | (1 << atspi.STATE_EDITABLE), 0]
    r = fake_reader({}, {":1.9": 222}, focus=(":1.9", "/x", time.monotonic()), states=focused, role="entry")
    bridge = SimpleNamespace(active={"pid": 222}, active_at=0.0)
    monkeypatch.setattr(atspi, "_reader", r)
    monkeypatch.setattr(kwin, "bridge", lambda wait_s=2.0: bridge)
    assert context.focus_kind() == "text"
    r2 = fake_reader({}, {":1.9": 222}, focus=(":1.9", "/x", time.monotonic()), states=[1 << atspi.STATE_FOCUSED, 0],
                     role="push button")
    monkeypatch.setattr(atspi, "_reader", r2)
    assert context.focus_kind() == "other"
    # another app's focus from before this window came to the front: not this window's
    r2.focus = (":1.9", "/x", 5.0)
    bridge.active, bridge.active_at = {"pid": 999}, 10.0
    assert context.focus_kind() == "unknown"
    # behind a sandbox proxy the pid differs, but the focus moved after the window came forward: it counts
    r2.focus = (":1.9", "/x", 11.0)
    assert context.focus_kind() == "other"
    monkeypatch.setattr(atspi, "_reader", None)  # the switch off
    assert context.focus_kind() == "unknown"


def test_switch_is_off_by_default():
    from ecoscribe import config
    assert config.Config().text.read_inside_windows is False


class FakeStatus:
    def __init__(self, on):
        self.on, self.sets = on, []

    def __call__(self, value=None):
        if value is None:
            return self.on
        self.on = value
        self.sets.append(value)


def test_accessibility_switched_back_even_across_a_restart(tmp_path):
    """A Settings save restarts without the exit steps: the marker lets the next run undo what Ecoscribe switched on."""
    from ecoscribe.platform.linux import atspi
    marker = tmp_path / "run" / "atspi-enabled"
    bus = FakeStatus(False)
    first = atspi.Reader(marker=marker)
    first._status, first._session = bus, object()
    first._switch_on()
    assert bus.on is True and marker.exists()
    # restarted with the switch still on: accessibility is still ours to switch back
    second = atspi.Reader(marker=marker)
    second._status, second._session = bus, object()
    second._switch_on()
    second.stop()
    assert bus.on is False and not marker.exists()
    # restarted with the switch off: release() undoes it
    first._switch_on()
    assert atspi.release(marker, set_status=bus) is True
    assert bus.on is False and not marker.exists()
    assert atspi.release(marker, set_status=bus) is False


def test_accessibility_left_on_when_it_was_on_already(tmp_path):
    from ecoscribe.platform.linux import atspi
    marker = tmp_path / "atspi-enabled"
    bus = FakeStatus(True)
    r = atspi.Reader(marker=marker)
    r._status, r._session = bus, object()
    r._switch_on()
    r.stop()
    assert bus.on is True and bus.sets == [] and not marker.exists()
