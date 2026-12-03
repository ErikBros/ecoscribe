"""Heavy runs (GPU benches, model comparisons, batches) start only on an idle PC and stop when someone is back."""
import re
import threading
from pathlib import Path

import pytest

from tests import idle

APP = Path(__file__).resolve().parent.parent
HEAVY_SCRIPTS = sorted(str(p.relative_to(APP)).replace("\\", "/") for p in (APP / "tools").glob("*_bench.py"))


@pytest.fixture
def fake_idle(monkeypatch):
    """Feeds idle_seconds() from a list (last value repeats); no real input is read."""
    monkeypatch.delenv("ECOSCRIBE_FORCE_HEAVY", raising=False)
    monkeypatch.setattr(idle, "_can_read_idle", lambda: True)
    monkeypatch.setattr(idle.time, "sleep", lambda s: None)
    values = []

    def feed(*seq):
        values[:] = list(seq)

    def read():
        return values.pop(0) if len(values) > 1 else values[0]
    monkeypatch.setattr(idle, "idle_seconds", read)
    return feed


def test_busy_pc_never_starts_the_run(fake_idle):
    fake_idle(3)
    with pytest.raises(SystemExit) as e:
        idle.heavy_run_gate("bench", max_wait_s=0)
    assert "using the PC" in str(e.value.code)


def test_idle_pc_starts_and_input_stops_it(fake_idle):
    fake_idle(60, 60, 60, 1)
    stopped = threading.Event()
    watcher = idle.heavy_run_gate("bench", stop=stopped.set, poll_s=0)
    assert stopped.wait(5), "the run kept going after someone touched the PC"
    watcher.join(5)


def test_child_process_only_watches(fake_idle):
    fake_idle(1)  # busy, but a child of a gated run must not wait or refuse
    stopped = threading.Event()
    idle.heavy_run_gate("bench child", wait=False, stop=stopped.set, poll_s=0)
    assert stopped.wait(5)


def test_force_env_skips_the_gate(fake_idle, monkeypatch):
    fake_idle(0)
    monkeypatch.setenv("ECOSCRIBE_FORCE_HEAVY", "1")
    assert idle.heavy_run_gate("bench", max_wait_s=0) is None


@pytest.mark.parametrize("script", HEAVY_SCRIPTS)
def test_heavy_scripts_call_the_gate(script):
    src = (APP / script).read_text(encoding="utf-8")
    assert re.search(r"heavy_run_gate\(", src), f"{script} starts without waiting for an idle PC"


def test_rule_is_written_down():
    for doc in ("CLAUDE.md", ".claude/ship-profile.md"):
        text = (APP / doc).read_text(encoding="utf-8")
        assert "heavy_run_gate" in text, f"{doc} does not carry the heavy-run idle rule"


def test_stop_exits_even_when_the_print_fails(monkeypatch):
    """A child whose parent stopped first has no stdout left; it must still exit, not keep using the GPU."""
    import builtins

    def broken(*a, **k):
        raise OSError(22, "Invalid argument")
    exits = []
    monkeypatch.setattr(builtins, "print", broken)
    monkeypatch.setattr(idle.os, "_exit", lambda code: exits.append(code))
    idle._stop_now("bench")
    assert exits == [4]
