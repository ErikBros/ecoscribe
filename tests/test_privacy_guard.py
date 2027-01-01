"""The privacy guard (tools/privacy_guard.py, dictado-05h) blocks personal text and paths before a commit
or push. Invented text only: never a real dictation here."""
import importlib.util
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("privacy_guard", REPO / "tools" / "privacy_guard.py")
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)

SAID = "the purple walrus ordered seven lemon cakes for the harbour party tonight"


def test_a_quote_of_six_words_is_caught():
    assert guard.leaked([SAID], 'label = "walrus ordered seven lemon cakes for"', set())


def test_unrelated_text_and_allowed_test_sentences_pass():
    assert not guard.leaked([SAID], "the purple button opens settings", set())
    quote = "walrus ordered seven lemon cakes for"
    assert not guard.leaked([SAID], quote, guard.pieces(quote))


def test_only_added_lines_and_messages_count():
    diff = "--- a/x.py\n+++ b/x.py\n-old removed line\n+new added line\n    commit message line\n"
    assert guard.added_text(diff).splitlines() == ["new added line", "    commit message line"]


@pytest.mark.parametrize("hook", ["pre-commit", "pre-push"])
def test_the_git_hooks_run_the_guard(hook):
    text = (REPO / ".beads" / "hooks" / hook).read_text(encoding="utf-8")
    assert f"tools/privacy_guard.py\" {hook}" in text


@pytest.mark.skipif(not shutil.which("sh") or not shutil.which("git"), reason="no sh or git")
def test_the_commit_hook_refuses_a_key_first_and_still_runs_the_rest(tmp_path):
    """The whole pre-commit file on a scratch commit; bd and the two Python checks are stand-ins that note they ran."""
    if not shutil.which("gitleaks"):
        pytest.skip("gitleaks not installed here (CI runs it in pr-shape)")
    ran, repo, hooks, programs = (tmp_path / n for n in ("ran.txt", "repo", "hooks", "bin"))
    for folder in (repo / "tools", hooks, programs):
        folder.mkdir(parents=True)
    shutil.copy(REPO / ".beads" / "hooks" / "pre-commit", hooks / "pre-commit")
    (programs / "bd").write_text(f'#!/bin/sh\necho bd >> "{ran}"\n', encoding="utf-8")
    (programs / "bd").chmod(0o755)
    for name in ("privacy_guard", "glossary_check"):
        (repo / "tools" / f"{name}.py").write_text(f"open({str(ran)!r}, 'a').write('{name}\\n')\n", encoding="utf-8")
    env = {**os.environ, "PATH": f"{programs}{os.pathsep}{os.environ['PATH']}"}
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", f"core.hooksPath={hooks}"]

    def commit():
        subprocess.run([*git, "add", "-A"], cwd=repo, check=True)
        return subprocess.run([*git, "commit", "-qm", "t"], cwd=repo, env=env, capture_output=True, text=True)

    subprocess.run([*git, "init", "-q"], cwd=repo, check=True)
    key = "ghp_" + "q7Zk2Vx9Lm4Tn8Rb3Wc6Yd1Hf5Jg0PsAeUiO"  # invented, never a real one
    (repo / "notes.txt").write_text(f"token = {key}\n", encoding="utf-8")
    refused = commit()
    assert refused.returncode != 0 and "looks like a key or password" in refused.stderr
    assert key not in refused.stdout + refused.stderr
    assert not ran.exists()  # refused before anything else
    (repo / "notes.txt").write_text("nothing secret\n", encoding="utf-8")
    passed = commit()
    assert passed.returncode == 0, passed.stderr
    assert ran.read_text(encoding="utf-8").split() == ["bd", "privacy_guard", "glossary_check"]


def _gitleaks(tmp_path: Path, files: dict[str, str]) -> set[str]:
    if not shutil.which("gitleaks") or not shutil.which("git"):
        pytest.skip("gitleaks not installed here (CI runs it in pr-shape)")
    for name, body in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(body, encoding="utf-8")
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.hooksPath=/dev/null"]
    subprocess.run([*git, "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run([*git, "add", "-A"], cwd=tmp_path, check=True)
    subprocess.run([*git, "commit", "-qm", "t"], cwd=tmp_path, check=True)
    report = tmp_path.parent / f"{tmp_path.name}-report.json"
    subprocess.run(["gitleaks", "git", "--no-banner", "-c", str(guard.RULES), "-r", str(report), str(tmp_path)],
                   capture_output=True)
    import json
    return {f["RuleID"] for f in json.loads(report.read_text(encoding="utf-8") or "[]")}


def test_gitleaks_rules_catch_personal_paths_and_files(tmp_path):
    found = _gitleaks(tmp_path, {
        "a.py": 'p = r"C:\\Users\\Jdoe\\AppData\\Local"\nq = "/home/jdoe/notes"\n',
        "data/history.jsonl": '{"text": "x"}\n',
        "clip.flac": "not really audio\n",
        "notes.local.md": "x\n",
    })
    assert found >= {"personal-home-path", "personal-data-file", "recording-outside-fixtures", "private-local-file"}


def test_gitleaks_rules_let_placeholders_and_fixtures_through(tmp_path):
    found = _gitleaks(tmp_path, {
        "a.md": "Put it in /Users/me/Library or C:\\Users\\you\\Downloads.\n",
        "tests/fixtures/hello.wav": "scripted test recording\n",
    })
    assert not found, found


def test_wsl_finds_the_windows_app_folder_without_cmd_on_path(monkeypatch):
    """A WSL session whose PATH has no Windows folders (a background job) still finds the app folder."""
    seen = []

    def fake_run(args, **kw):
        seen.append(args[0])
        out = "C:\\Users\\someone\\AppData\\Local" if args[0].endswith("cmd.exe") else "/mnt/c/Users/someone/AppData/Local"
        return subprocess.CompletedProcess(args, 0, stdout=out + "\n", stderr="")

    for var in ("ECOSCRIBE_PERSONAL_DIR", "LOCALAPPDATA"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(guard.sys, "platform", "linux")
    monkeypatch.setattr(guard.Path, "read_text", lambda self, **kw: "Linux microsoft-standard-WSL2")
    monkeypatch.setattr(guard.shutil, "which", lambda name: None)
    monkeypatch.setattr(guard.subprocess, "run", fake_run)
    assert guard.data_dirs() == [Path("/mnt/c/Users/someone/AppData/Local/ecoscribe")]
    assert seen[0] == guard.WIN_CMD


def test_whisper_silence_inventions_are_not_personal_speech(tmp_path, monkeypatch):
    """dictado-777t: the inventions list in ecoscribe/text.py (and its older layouts in the history) holds
    the same stock phrases Whisper writes into a dictation on silence, so they are no one's own speech."""
    said = ("Gracias. Gracias. Gracias. Gracias por ver el video. Thank you for watching! "
            + SAID)
    (tmp_path / "history.jsonl").write_text(json.dumps({"text": said}) + "\n", encoding="utf-8")
    monkeypatch.setenv("ECOSCRIBE_PERSONAL_DIR", str(tmp_path))
    monkeypatch.setattr(guard, "_cache", {})
    # the list as an old commit wrote it, normalized, and as the current file writes it
    old_list = '"subtitles by the amaraorg community", "you", "gracias", "gracias por ver el video",'
    new_list = '"Gracias.", "Muchas gracias.", "Gracias por ver.", "Gracias por ver el video.",'
    assert guard.speech_hits("gracias gracias gracias gracias por ver") == []
    assert guard.speech_hits(old_list) == []
    assert guard.speech_hits(new_list) == []
    # real speech next to an invention is still caught
    assert guard.speech_hits("watching the purple walrus ordered seven")
    assert guard.speech_hits("walrus ordered seven lemon cakes for")
    # the same skip in the commit, push and history checks
    assert guard.leaked([said], old_list, set()) == []
    assert guard.leaked([said], "watching the purple walrus ordered seven", set())
