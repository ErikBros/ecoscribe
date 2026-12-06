"""One word per idea (dictado-4w7f.2): docs/GLOSSARY.md names each idea's word and the words to avoid, and
tools/glossary_check.py fails when text shown on screen uses an avoided word. All test text is invented."""
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import glossary_check as g  # noqa: E402

GLOSSARY = """# Test app

Words the screen uses.

## Language

**Snippet**:
Saved text typed when you say its name.
_Avoid_: text expansion, macro

**Fillers**:
Words that fill a pause.
_Avoid_: crutch words
_Pending_: fillers or filler words (recommended: filler words)
"""


def hits(name, text, glossary=GLOSSARY):
    entries = g.parse(glossary)
    return [(h.line, h.word) for h in g.find_hits({name: text}, g.enforced(entries), g.allowed(entries))]


def test_parse_reads_word_definition_avoid_and_pending():
    entries = g.parse(GLOSSARY)
    assert [e.word for e in entries] == ["Snippet", "Fillers"]
    assert entries[0].definition == "Saved text typed when you say its name."
    assert entries[0].avoid == ["text expansion", "macro"] and not entries[0].pending
    assert entries[1].pending
    assert g.enforced(entries) == {"text expansion": "Snippet", "macro": "Snippet"}


ALLOW_GLOSSARY = """## Language

**Voice command**:
A phrase that makes the app do something.
_Avoid_: command, commands
_Allow_: Right Command

**Command mode**:
Select text and say what to change.
_Avoid_: edit mode
"""


def test_allow_phrases_and_other_entry_words_are_not_hits():
    """dictado-4w7f.14: a bare "command" is avoided, but not inside an entry's own word (Voice command, Command
    mode, plurals too) or an `_Allow_:` phrase (the Mac key Right Command)."""
    assert g.parse(ALLOW_GLOSSARY)[0].allow == ["Right Command"]
    html = ("<p>See all commands</p>\n<p>Use voice commands, or Command mode</p>\n"
            "<p>Hold Right Command</p>\n<p>A voice command or a command</p>\n")
    assert hits("ecoscribe/web/index.html", html, ALLOW_GLOSSARY) == [(1, "commands"), (4, "command")]


def test_html_text_and_visible_attributes_count():
    html = ('<div>\n<h3>Text expansion</h3>\n<button title="Add a macro">Add</button>\n'
            '<input placeholder="Use a MACRO here">\n</div>\n')
    assert hits("ecoscribe/web/index.html", html) == [(2, "text expansion"), (3, "macro"), (4, "macro")]


def test_html_words_alone_in_an_inline_tag_count():
    """Everything outside script and style is on screen: a lone lowercase word in <b> or <a> is text too."""
    html = '<p>Shows the <b>macro</b> list</p>\n<p>Open <a href="#" title="macro">text expansion</a></p>\n'
    assert hits("ecoscribe/web/index.html", html) == [(1, "macro"), (2, "macro"), (2, "text expansion")]


def test_html_comments_scripts_styles_ids_and_classes_do_not():
    html = ('<!-- text expansion -->\n<div id="macro" class="macro">Fine</div>\n'
            '<script>const t = "macro";</script>\n<style>.macro{color:red}</style>\n')
    assert hits("ecoscribe/web/index.html", html) == []


def test_js_strings_count_but_comments_regexes_and_identifiers_do_not():
    js = ('// a macro in a comment\n'
          'const macro = 1; /* text expansion */\n'
          'el.textContent = "Add a macro";\n'
          "el.title = `Saved ${n} text expansion rows`;\n"
          "const re = /macro word/g;\n"
          'el.innerHTML = \'<span class="macro">Fine</span>\';\n'
          'const key = "macro";\n')
    assert hits("ecoscribe/web/app.js", js) == [(3, "macro"), (4, "text expansion")]


def test_python_strings_count_but_docstrings_comments_logs_and_keys_do_not():
    py = ('"""A macro in a docstring."""\n'
          'import logging\n'
          'log = logging.getLogger(__name__)\n'
          'def f():\n'
          '    """Text expansion here too."""\n'
          '    log.info("macro applied")  # a macro\n'
          '    flash("Your macro is saved")\n'
          '    d = {"macro": 1}\n'
          '    return f"Text expansion for {d}"\n')
    assert hits("ecoscribe/thing.py", py) == [(7, "macro"), (9, "text expansion")]


def test_installer_strings_count_but_comments_do_not():
    iss = ('; a macro in a comment\n'
           'Name: "x"; Description: "Start the macro with Windows"\n'
           "MsgBox('Text expansion is ready', mbInformation, MB_OK);\n")
    assert hits("packaging/windows/ecoscribe.iss", iss) == [(2, "macro"), (3, "text expansion")]


def test_whole_words_only():
    assert hits("ecoscribe/web/app.js", 'x = "Macros and macroscopic views";\n') == []


def test_pending_entries_are_not_enforced():
    assert hits("ecoscribe/web/index.html", "<p>Your crutch words</p>\n") == []


def test_a_line_marked_glossary_ok_is_skipped():
    js = 'el.title = "Excel macro files"; // glossary: ok, the Excel feature\n'
    assert hits("ecoscribe/web/app.js", js) == []


def test_only_screen_sources_are_scanned():
    assert g.on_screen("ecoscribe/web/index.html") and g.on_screen("ecoscribe/platform/windows/trayicon.py")
    assert g.on_screen("packaging/windows/ecoscribe.iss")
    assert not g.on_screen("tools/build.py") and not g.on_screen("tests/test_x.py")
    assert not g.on_screen("docs/dictation.md")


def _git(repo, *args):
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


@pytest.mark.skipif(subprocess.run(["git", "--version"], capture_output=True).returncode != 0, reason="no git")
def test_pre_commit_mode_fails_on_a_staged_screen_string(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "GLOSSARY.md").write_text(GLOSSARY, encoding="utf-8")
    web = tmp_path / "ecoscribe" / "web"
    web.mkdir(parents=True)
    _git(tmp_path, "init", "-q")
    (web / "index.html").write_text("<p>Fine</p>\n", encoding="utf-8")
    _git(tmp_path, "add", "-A")
    assert g.main(["pre-commit"], root=tmp_path) == 0
    (web / "index.html").write_text("<p>Add a macro</p>\n", encoding="utf-8")
    _git(tmp_path, "add", "-A")
    assert g.main(["pre-commit"], root=tmp_path) == 1
    (web / "index.html").write_text("<p>Fine again</p>\n", encoding="utf-8")  # unstaged fix: the staged text counts
    assert g.main(["pre-commit"], root=tmp_path) == 1


# --- the real glossary and the real screen text ---------------------------------------------------------------

def real_entries():
    return g.parse((ROOT / "docs" / "GLOSSARY.md").read_text(encoding="utf-8"))


def test_the_glossary_has_the_ideas_the_ticket_names():
    words = {e.word for e in real_entries()}
    assert {"Command mode", "Snippet", "Voice command", "Format per app", "Hedges", "Filler words"} <= words


def test_no_open_choices_left_after_the_word_picks():
    """dictado-4w7f.14: the owner picked voice command, Format per app and filler words, so nothing is pending."""
    assert [e.word for e in real_entries() if e.pending] == []
    avoid = g.enforced(real_entries())
    assert {"command", "commands", "style per app", "fillers"} <= set(avoid)


def test_every_entry_says_what_it_is_and_what_to_avoid():
    for e in real_entries():
        assert e.definition and len(re.findall(r"[.!?](\s|$)", e.definition)) <= 2, e.word
        assert e.avoid, e.word
        assert not e.pending or "recommended" in e.pending.lower(), e.word  # an open choice comes with a pick


def test_no_text_on_screen_uses_an_avoided_word(capsys):
    assert g.enforced(real_entries())  # the gate checks something
    assert g.main([]) == 0, capsys.readouterr().err


def test_developer_only_text_is_not_screen_text():
    assert not g.on_screen("ecoscribe/platform/base.py")  # the platform contract's feature names
    assert not g.on_screen("ecoscribe/mcp_server.py")  # tool descriptions the Claude app reads


def _hook_tail(name, marker):
    """The part of a .beads/hooks file from `marker` on, the bit this gate added."""
    text = (ROOT / ".beads" / "hooks" / name).read_text(encoding="utf-8")
    return text[text.index(marker):]


def test_the_pre_commit_hook_runs_the_check():
    tail = _hook_tail("pre-commit", "# --- one word per idea")
    assert "tools/glossary_check.py" in tail and "pre-commit" in tail and "exit 1" in tail
    assert "glossary_check" in (ROOT / "tools" / "quick_tests.sh").read_text(encoding="utf-8")


SH = shutil.which("sh")


@pytest.mark.skipif(not SH or shutil.which("git") is None, reason="no sh or git")
def test_the_hook_blocks_a_staged_avoid_word_and_skips_a_tree_without_the_checker(tmp_path):
    """core.hooksPath points every worktree at the main checkout's hooks: a branch made before this gate has no
    tools/glossary_check.py and must still commit (CI checks it on the merge with main)."""
    hook = tmp_path / "hook.sh"
    hook.write_text(_hook_tail("pre-commit", "# --- one word per idea"), encoding="utf-8")
    repo = tmp_path / "repo"
    (repo / "ecoscribe" / "web").mkdir(parents=True)
    _git(repo, "init", "-q")
    (repo / "ecoscribe" / "web" / "index.html").write_text("<p>Add a macro</p>\n", encoding="utf-8")
    _git(repo, "add", "-A")
    run = lambda: subprocess.run([SH, str(hook)], cwd=repo, capture_output=True, text=True).returncode  # noqa: E731
    assert run() == 0  # no checker in this tree: let through
    (repo / "tools").mkdir()
    shutil.copy(ROOT / "tools" / "glossary_check.py", repo / "tools" / "glossary_check.py")
    (repo / "docs").mkdir()
    (repo / "docs" / "GLOSSARY.md").write_text(GLOSSARY, encoding="utf-8")
    _git(repo, "add", "-A")
    assert run() == 1


@pytest.mark.skipif(not SH or shutil.which("git") is None, reason="no sh or git")
def test_the_commit_msg_hook_skips_a_tree_without_the_bug_gate(tmp_path):
    """Same for the one-test-per-bug gate (dictado-4w7f.4) in commit-msg."""
    hook = tmp_path / "hook.sh"
    hook.write_text(_hook_tail("commit-msg", "# --- one test per bug"), encoding="utf-8")
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    msg = tmp_path / "msg"
    msg.write_text("Fix (ticket: dictado-x1)\n", encoding="utf-8")
    assert subprocess.run([SH, str(hook), str(msg)], cwd=repo, capture_output=True).returncode == 0
