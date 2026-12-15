"""Linux: a meeting's transcription waits while a full-screen app or another heavy program holds the graphics card
(dictado-dbae.11). Fakes only: no NVIDIA card or KWin needed."""
import subprocess
import sys

import pytest

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux code (ecoscribe/platform/linux)")

PMON = """# gpu         pid   type     sm    mem    enc    dec    jpg    ofa    command
# Idx           #    C/G      %      %      %      %      %      %    name
    0       1001   C+G     12      3      -      -      -      -    kwin_wayland
    0       2002     G      -      -      -      -      -      -    plasmashell
    0       3003   C+G     88     40      -      -      -      -    game.x86_64
    0       4004     G     45     10      -      -      -      -    chrome
"""


def test_pmon_rows():
    from ecoscribe.platform.linux import sysutil
    run = lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, stdout=PMON, stderr="")
    assert sysutil._pmon(run) == [(1001, 12.0), (2002, 0.0), (3003, 88.0), (4004, 45.0)]


def test_heavy_program_counts_browsers_and_compositor_dont():
    from ecoscribe.platform.linux import sysutil
    names = {1: "kwin_wayland", 2: "chrome", 3: "game.x86_64", 4: "Xwayland", 5: "python3.12"}.get
    assert sysutil.busy_gpu([(1, 99.0), (2, 90.0), (3, 60.0)], names) == "game.x86_64 uses the graphics card"
    assert sysutil.busy_gpu([(1, 99.0), (2, 90.0), (4, 80.0)], names) is None
    assert sysutil.busy_gpu([(3, 20.0)], names) is None  # under the bar
    assert sysutil.busy_gpu([(3, 60.0)], names, skip_pids=[3]) is None  # Ecoscribe's own
    assert sysutil.busy_gpu([(5, 60.0)], names, own="python3.12") is None


def test_full_screen_first_and_failures_say_none():
    from ecoscribe.platform.linux import sysutil
    assert sysutil.gpu_taken_by(full=lambda: True, rows=lambda: []) == "a full-screen app is in front"
    assert sysutil.gpu_taken_by(full=lambda: False, rows=lambda: [(3, 70.0)], name=lambda p: "blender") == \
        "blender uses the graphics card"

    def boom():
        raise RuntimeError("no nvidia-smi")
    assert sysutil.gpu_taken_by(full=boom, rows=boom) is None


def test_full_screen_from_kwin(monkeypatch):
    from ecoscribe.platform.linux import kwin, sysutil
    monkeypatch.setattr(kwin, "active_window", lambda: {"app": "steam_app_1", "full": True})
    assert sysutil._full_screen() is True
    monkeypatch.setattr(kwin, "active_window", lambda: None)
    assert sysutil._full_screen() is False



def test_the_speaker_add_on_is_ecoscribe_too():
    """/proc's comm cuts EcoscribeSpeakers to 15 characters; it ran the speakers job that put itself off (dictado-78f0)."""
    from ecoscribe.platform.linux import sysutil
    assert sysutil.busy_gpu([(7, 95.0)], {7: "EcoscribeSpeake"}.get, own="Ecoscribe") is None
