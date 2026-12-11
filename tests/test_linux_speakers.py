"""Linux: where the speaker add-on lives and whether the GPU has room for it next to a call (dictado-dbae.12).
Fakes only: no NVIDIA card needed."""
import subprocess
import sys

import pytest

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux code (ecoscribe/platform/linux)")


def test_speakers_addon_place_and_gpu_room(tmp_path):
    from ecoscribe.platform.linux import speakers
    assert speakers.addon_exe({"XDG_DATA_HOME": str(tmp_path)}) == tmp_path / "ecoscribe-speakers" / "EcoscribeSpeakers"
    run = lambda free: (lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, stdout=f"{free}\n", stderr=""))
    assert speakers.gpu_room(run=run(5200)) is True
    assert speakers.gpu_room(run=run(1200)) is False

    def no_smi(cmd, **kw):
        raise FileNotFoundError("nvidia-smi")
    assert speakers.gpu_room(run=no_smi) is False


def test_diarize_takes_the_linux_place():
    from ecoscribe import diarize
    from ecoscribe.platform.linux import speakers
    assert diarize.addon_exe is speakers.addon_exe and diarize.gpu_room is speakers.gpu_room
