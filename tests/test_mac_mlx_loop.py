"""A window whose timestamps end at 0.00 s must not be decoded forever (no real model needed)."""
import sys
from types import SimpleNamespace

import numpy as np
import pytest

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="mlx")


class FakeWhisper:
    is_multilingual, num_languages = True, 100
    dims = SimpleNamespace(n_mels=128, n_audio_ctx=1500, n_text_ctx=448)

    def __init__(self, shape):
        from mlx_whisper.tokenizer import get_tokenizer
        self.tok = get_tokenizer(True, num_languages=100, language="en", task="transcribe")
        self.shape, self.calls = shape, 0

    def decode(self, mel, options):
        from mlx_whisper.decoding import DecodingResult
        self.calls += 1
        if self.calls > 5:
            raise AssertionError("decoded the same window over and over")
        t = self.tok.timestamp_begin
        tokens = [x for part in self.shape for x in (self.tok.encode(part) if isinstance(part, str) else [t + part])]
        return DecodingResult(audio_features=None, language="en", tokens=tokens, text="", avg_logprob=-0.2,
                              no_speech_prob=0.0, temperature=0.0, compression_ratio=1.0)


def run(shape, seconds=5):
    from ecoscribe.platform.macos import mlx_engine as me
    m = me.MlxWhisperModel.__new__(me.MlxWhisperModel)
    m.model, m.path, m.fp16 = FakeWhisper(shape), "fake", True
    raw = m._run(np.zeros(16000 * seconds, np.float32), "en", False, None, False)
    return m.model.calls, [s["text"].strip() for s in raw["segments"] if s["text"].strip()]


def test_timestamps_that_end_at_zero_move_on_and_keep_the_text():
    assert run([0, " green boats", 0, 0]) == (1, ["green boats"])
    assert run([0, " green boats", 0, 0, " and more"]) == (1, ["green boats and more"])


def test_normal_timestamps_are_left_alone():
    assert run([0, " green boats", 100, 100, " sail", 200]) == (1, ["green boats", "sail"])
