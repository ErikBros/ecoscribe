"""The commit-msg gate: a commit that fixes a bug ticket and changes code carries a test (tools/bug_test_gate.py)."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import bug_test_gate as g  # noqa: E402

TYPES = {"dictado-x1": "bug", "dictado-x2": "task", "dictado-x3.1": "bug"}


def missing(msg, files):
    return g.missing_test(msg, files, lambda ids: {i: TYPES[i] for i in ids if i in TYPES})


def test_bug_with_code_and_no_test_is_blocked():
    assert missing("Fix the pill (ticket: dictado-x1)", ["ecoscribe/app.py"]) == ["dictado-x1"]


def test_bug_with_a_python_test_passes():
    assert missing("Fix (ticket: dictado-x1)", ["ecoscribe/app.py", "tests/test_app.py"]) == []


def test_bug_with_a_window_js_test_passes():
    assert missing("Fix (ticket: dictado-x1)", ["ecoscribe/ui/app.js", "tests/ui/smoke.mjs"]) == []


def test_no_test_with_a_reason_passes():
    assert missing("Fix (ticket: dictado-x1)\n\nno test: wording only", ["ecoscribe/app.py"]) == []


def test_no_test_without_a_reason_is_blocked():
    assert missing("Fix (ticket: dictado-x1)\n\nno test:", ["ecoscribe/app.py"]) == ["dictado-x1"]


def test_a_task_is_not_gated():
    assert missing("Thing (ticket: dictado-x2)", ["ecoscribe/app.py"]) == []


def test_no_code_is_not_gated():
    assert missing("Notes (ticket: dictado-x1)", ["docs/README.md", "FEATURES.md"]) == []


def test_child_ids_and_tools_count():
    assert missing("Fix (ticket: dictado-x3.1)", ["tools/build.py"]) == ["dictado-x3.1"]


def test_type_lookup_skipped_when_nothing_to_gate():
    calls = []
    g.missing_test("Docs (ticket: dictado-x1)", ["docs/a.md"], lambda ids: calls.append(ids) or {})
    g.missing_test("Fix (ticket: dictado-x1)", ["ecoscribe/a.py", "tests/test_a.py"], lambda ids: calls.append(ids) or {})
    assert calls == []


def _git(repo, *args):
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True,
                   env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"})


def _run_gate(tmp_path, staged, msg):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    for f in staged:
        p = repo / f
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x\n", encoding="utf-8")
        _git(repo, "add", f)
    (tmp_path / "msg").write_text(msg, encoding="utf-8")
    (tmp_path / "types.json").write_text(json.dumps(TYPES), encoding="utf-8")
    env = {**os.environ, "BUG_TEST_GATE_TYPES": str(tmp_path / "types.json")}
    return subprocess.run([sys.executable, str(ROOT / "tools" / "bug_test_gate.py"), str(tmp_path / "msg")],
                          cwd=repo, env=env, capture_output=True, text=True)


def test_commit_closing_a_bug_without_a_test_fails_the_gate(tmp_path):
    r = _run_gate(tmp_path, ["ecoscribe/app.py"], "Fix the pill (ticket: dictado-x1)\n")
    assert r.returncode == 1
    assert "dictado-x1" in r.stderr and "no test:" in r.stderr


def test_commit_closing_a_bug_with_a_test_passes_the_gate(tmp_path):
    r = _run_gate(tmp_path, ["ecoscribe/app.py", "tests/test_app.py"], "Fix the pill (ticket: dictado-x1)\n")
    assert r.returncode == 0, r.stderr


def test_commit_msg_hook_calls_the_gate():
    hook = (ROOT / ".beads" / "hooks" / "commit-msg").read_text(encoding="utf-8")
    assert "tools/bug_test_gate.py" in hook and '"$1"' in hook
