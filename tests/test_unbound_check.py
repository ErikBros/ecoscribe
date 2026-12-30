"""tools/unbound_check.py: a name read before it is set fails the quick tests (ticket: dictado-jaaz.1)."""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CHECK = ROOT / "tools" / "unbound_check.py"
# An import inside one branch makes the name local to the whole function, so the other branch crashes.
BAD = '''from urllib.parse import parse_qs


def do_get(path):
    if path == "/one":
        from urllib.parse import parse_qs
        return parse_qs("a=1")
    return parse_qs("b=2")
'''
GOOD = BAD.replace("        from urllib.parse import parse_qs\n", "")

needs_uvx = pytest.mark.skipif(not (shutil.which("uvx") and shutil.which("git")), reason="no uvx or git")


def _repo(tmp_path, text, age_h=0):
    repo = tmp_path / ".claude" / "a repo"  # a hidden folder (worktrees live in one) and a space
    (repo / "tools").mkdir(parents=True)
    page = repo / "page.py"
    page.write_text(text, encoding="utf-8")
    then = time.time() - age_h * 3600
    os.utime(page, (then, then))
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    return repo


def _check(repo, *flags, **kw):
    return subprocess.run([sys.executable, str(CHECK), str(repo), *flags],
                          capture_output=True, text=True, timeout=100, **kw)


@needs_uvx
def test_a_name_read_before_it_is_set_fails(tmp_path):
    r = _check(_repo(tmp_path, BAD))
    assert r.returncode == 1 and "page.py:8" in r.stdout and "parse_qs" in r.stdout, r.stdout + r.stderr


@needs_uvx
def test_the_fixed_version_passes(tmp_path):
    r = _check(_repo(tmp_path, GOOD))
    assert r.returncode == 0 and "NOT CHECKED" not in r.stdout, r.stdout + r.stderr


@needs_uvx
def test_recent_reads_only_files_changed_in_the_last_day(tmp_path):
    assert _check(_repo(tmp_path / "new", BAD), "--recent").returncode == 1
    assert _check(_repo(tmp_path / "old", BAD, age_h=48), "--recent").returncode == 0


def test_without_uvx_it_says_so_and_does_not_block(tmp_path):
    git = shutil.which("git")
    if not git or os.name == "nt":
        pytest.skip("no git, or no symlinks")
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / "git").symlink_to(git)
    r = _check(_repo(tmp_path, BAD), env={**os.environ, "PATH": str(tmp_path / "bin")})
    assert r.returncode == 0 and "NOT CHECKED" in r.stdout, r.stdout + r.stderr


@needs_uvx
@pytest.mark.skipif(not shutil.which("bash"), reason="no bash")
def test_the_quick_tests_stop_on_it(tmp_path):
    repo = _repo(tmp_path, BAD)
    for name in ("quick_tests.sh", "unbound_check.py"):
        shutil.copy(ROOT / "tools" / name, repo / "tools" / name)
    for part in ("py", "names"):
        r = subprocess.run(["bash", str(repo / "tools" / "quick_tests.sh"), part],
                           capture_output=True, text=True, timeout=100)
        assert r.returncode == 1 and "page.py:8" in r.stdout, r.stdout + r.stderr
        assert "pytest" not in r.stdout + r.stderr  # stopped before the unit tests


def test_an_edited_python_file_starts_it():
    checks = json.loads((ROOT / ".claude" / "quick-tests.json").read_text(encoding="utf-8"))
    cmds = {p: c["cmd"] for c in checks for p in c["paths"]}
    assert cmds["ecoscribe/"] == cmds["tools/"] == "bash tools/quick_tests.sh py"
    assert cmds["tests/"] == "bash tools/quick_tests.sh names"
