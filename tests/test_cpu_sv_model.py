"""dictado-4w7f.5: KB-Whisper small, the offered Swedish model on a PC that dictates on the processor.

On the public FLEURS clips held to 4 cores (tools/cpu_bench.py) the standard small model made 22.2 errors per 100
Swedish words and KB-Whisper small 8.6, but KB-Whisper small wrote English as Swedish (78.7). So it is an extra,
unticked choice, never the default, and dictation uses it only once downloaded and only for Swedish alone."""
import numpy as np

from ecoscribe import models
from ecoscribe.config import TextCfg, WhisperCfg
from ecoscribe.engine import Engine

from tests.test_engine_recovery import factory_with


def ready(*names):
    return lambda name, root=None: name in names


def test_cpu_model_is_kb_small_only_for_swedish_alone_once_downloaded(monkeypatch):
    monkeypatch.setattr(models, "is_ready", ready(models.CPU_SV_MODEL))
    assert models.cpu_model(["sv"]) == models.CPU_SV_MODEL == "KBLab/kb-whisper-small"
    assert models.cpu_model(["en", "sv"]) == models.CPU_MODEL  # it can't write English
    assert models.cpu_model(["en"]) == models.CPU_MODEL
    monkeypatch.setattr(models, "is_ready", ready())
    assert models.cpu_model(["sv"]) == models.CPU_MODEL  # not downloaded: the standard one, never a download


def test_the_choice_is_offered_unticked_only_when_swedish_is_ticked_on_the_processor():
    row, = models.cpu_choices(["en", "sv"], cpu=models.NO_CARD)
    assert row["name"] == models.CPU_SV_MODEL and row["required"] is False and row["checked"] is False
    assert "Swedish" in row["label"] and "English" in row["use"] and row["size"] < 600_000_000
    assert models.cpu_choices(["en"], cpu=models.NO_CARD) == []
    assert models.cpu_choices(["sv"], cpu=None) == []  # a PC whose graphics card dictates: never offered


def test_the_engine_on_the_processor_loads_the_chosen_model(monkeypatch):
    monkeypatch.setattr(models, "is_ready", ready(models.CPU_SV_MODEL))
    for langs, want in ((["sv"], models.CPU_SV_MODEL), (["en", "sv"], models.CPU_MODEL)):
        factory, made = factory_with([])
        names = []
        e = Engine(WhisperCfg(device="cuda", languages=langs), TextCfg(),
                   model_factory=lambda n, d, c, local_files_only=False: names.append(n) or factory(n, d, c))
        e.skip_gpu = "the GPU failed before"
        e.load()
        assert (e.device, names[-1]) == ("cpu", want)
        assert e.transcribe(np.zeros(16000, np.float32)).text.strip()
