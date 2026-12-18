"""The test run's own temporary folders (tests/conftest.py): on Linux /tmp is often RAM, so a run leaves
nothing behind there, and the speech models are linked from the user's models folder, never copied into it."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parent.parent

INNER = '''
from ecoscribe import paths

def test_models_linked():
    link = paths.data_dir() / "models" / "Fake--model"
    assert link.is_symlink(), sorted(p.name for p in (paths.data_dir() / "models").glob("*"))
    assert (link / "model.bin").read_bytes() == b"weights"
'''


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the XDG folders are the Linux test setup")
def test_run_leaves_no_folders_in_tmp_and_links_models(tmp_path):
    real_models = tmp_path / "real" / "ecoscribe" / "models" / "Fake--model"
    real_models.mkdir(parents=True)
    (real_models / "model.bin").write_bytes(b"weights")
    (real_models / ".complete").write_text("x", encoding="utf-8")
    tmp = tmp_path / "tmp"
    tmp.mkdir()
    inner = tmp_path / "inner" / "test_inner.py"
    inner.parent.mkdir()
    inner.write_text(INNER, encoding="utf-8")
    env = {k: v for k, v in os.environ.items()
           if k not in ("ECOSCRIBE_TEST_XDG", "ECOSCRIBE_DOWNLOADS", "ECOSCRIBE_DATA_DIR")}
    env.update(TMPDIR=str(tmp), XDG_DATA_HOME=str(tmp_path / "real"), XDG_CONFIG_HOME=str(tmp_path / "cfg"),
               PYTHONPATH=str(APP))
    run = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "tests.conftest",
                          "--rootdir", str(inner.parent), str(inner)],
                         cwd=APP, env=env, capture_output=True, text=True, timeout=120)
    assert run.returncode == 0, run.stdout + run.stderr
    assert sorted(p.name for p in tmp.iterdir()) == []
    assert (real_models / "model.bin").read_bytes() == b"weights"  # the cleanup never follows the link
