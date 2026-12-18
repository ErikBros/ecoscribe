"""The start check (tools/in_step.py, dictado-trtz.3): the words it prints for each situation, from invented
inputs. Nothing here calls bd, gh or the network."""
import importlib.util
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("in_step", REPO / "tools" / "in_step.py")
in_step = importlib.util.module_from_spec(spec)
sys.modules["in_step"] = in_step  # dataclasses look their module up here
spec.loader.exec_module(in_step)

NOW = datetime(2026, 11, 3, 9, 0, tzinfo=timezone.utc)


def rel(version, tgz=True, dmg=True, tag=None):
    assets = ([f"Ecoscribe-{version}-linux-x86_64.tar.gz"] if tgz else []) + ([f"Ecoscribe-{version}.dmg"] if dmg else [])
    return {"tag": tag or f"v{version}", "assets": assets, "draft": False, "prerelease": False}


def releases():
    return [rel("1.25.2"), rel("1.25.1"), {"tag": "gpu-runtime-3", "assets": ["x.zip"]}, rel("1.25.0")]


def green_check(name="unit (macos-15)"):
    return {"__typename": "CheckRun", "name": name, "status": "COMPLETED", "conclusion": "SUCCESS"}


def pr(number, hours_old=2, checks=None, draft=False):
    return {"number": number, "isDraft": draft, "createdAt": (NOW - timedelta(hours=hours_old)).isoformat(),
            "statusCheckRollup": checks if checks is not None else []}


def facts(**kw):
    base = dict(computer="linux", now=NOW, pull_error=None, prs=[], releases=releases(),
                installed={"installed-linux": "1.25.2 2026-11-03T08:02", "installed-mac": "1.25.2 2026-11-03T08:40",
                           "some-other-memory": "unrelated"})
    base.update(kw)
    return in_step.Facts(**base)


def test_all_green_is_one_line():
    assert in_step.lines(facts()) == ["Linux and Mac in step: 1.25.2 on both, tickets synced, nothing waiting."]


def test_missing_mac_download_names_the_releases_since_the_last_one_that_had_it():
    rs = [rel("1.25.2", dmg=False), rel("1.25.1", dmg=False), rel("1.25.0"), rel("1.24.4", dmg=False)]
    out = in_step.lines(facts(releases=rs))
    assert "2 releases have no Mac download: v1.25.1, v1.25.2. GitHub builds them: re-run Actions > mac-release" \
        " if it failed." in out
    assert not any("1.24.4" in line for line in out)  # older gaps don't matter: updates go to the newest


def test_missing_linux_download_and_one_release_wording():
    out = in_step.lines(facts(releases=[rel("1.25.2", tgz=False), rel("1.25.1")]))
    assert "1 release has no Linux download: v1.25.2. GitHub builds them: re-run Actions > linux-release if it failed." in out


def test_windows_is_frozen_and_not_counted():
    """Decision 0009: no Windows .exe since 1.33.0 is expected; Windows installs are not compared."""
    out = in_step.lines(facts(installed={"installed-linux": "1.25.2 x", "installed-mac": "1.25.2 y",
                                         "installed-windows": "1.20.0 z"}))
    assert out == ["Linux and Mac in step: 1.25.2 on both, tickets synced, nothing waiting."]
    assert not any("Windows" in line for line in out)


def test_a_computer_behind_the_newest_release():
    inst = {"installed-linux": "1.25.2 2026-11-03T08:02", "installed-mac": "1.25.0 2026-10-30T10:00"}
    out = in_step.lines(facts(installed=inst, computer="mac"))
    assert out == ["Mac (this computer): 1.25.0; newest release 1.25.2."]


def test_unrecorded_and_unreleased_versions():
    out = in_step.lines(facts(installed={"installed-linux": "1.25.3 2026-11-03T08:02"}))
    assert len(out) == 1
    assert "Linux (this computer): 1.25.3, not released" in out[0]
    assert "Mac: no install recorded" in out[0] and "record_install.py" in out[0]


def test_green_and_old_prs():
    prs = [pr(226, checks=[green_check(), green_check("pr-shape")]), pr(227, hours_old=30, checks=[green_check()]),
           pr(228, hours_old=50, checks=[{"status": "IN_PROGRESS", "conclusion": ""}]),
           pr(229, checks=[green_check()], draft=True), pr(230, checks=[])]
    out = in_step.lines(facts(prs=prs))
    assert out == ["2 green PRs waiting to merge: #226, #227; 2 PRs open over a day: #227, #228."]


def test_a_failed_check_or_a_commit_status_is_not_green():
    assert not in_step.is_green(pr(1, checks=[green_check(), {"status": "COMPLETED", "conclusion": "FAILURE"}]))
    assert in_step.is_green(pr(1, checks=[{"__typename": "StatusContext", "state": "SUCCESS"}]))
    assert not in_step.is_green(pr(1, checks=[{"__typename": "StatusContext", "state": "PENDING"}]))


def test_stop_lines_come_first_and_name_the_fix():
    out = in_step.lines(facts(stop=["git hooks are off (git config core.hooksPath .beads/hooks)",
                                    "gitleaks is not installed"]))
    assert out[0].startswith("STOP: ")
    assert "core.hooksPath" in out[0] and "gitleaks" in out[0]
    assert len(out) == 1


def test_ticket_pull_failure_says_run_bd_sync():
    out = in_step.lines(facts(pull_error="error: merge conflict in issues"))
    assert out == ["Tickets didn't sync on this computer (a conflict): run bd sync before any ticket work."]
    out = in_step.lines(facts(pull_error="ssh: Could not resolve hostname github-personal"))
    assert "offline" in out[0] and "bd sync" in out[0]


def test_network_failure_wording():
    out = in_step.lines(facts(prs=None, releases=None, unchecked=["open PRs (offline?)", "releases (offline?)"]))
    assert out == ["Couldn't check open PRs (offline?), releases (offline?)."]


def test_never_more_than_five_lines():
    out = in_step.lines(facts(
        stop=["gitleaks is not installed"], pull_error="timed out",
        installed={"installed-mac": "1.25.0 x"},
        releases=[rel("1.25.2", dmg=False, tgz=False), rel("1.25.1")],
        prs=[pr(5, checks=[green_check()])], unchecked=["the mass-delete guard (timed out)"]))
    assert len(out) == 5
    assert out[0].startswith("STOP:")
    assert "Couldn't check" in out[-1]  # the overflow joins the last line, nothing is dropped


def test_the_whole_run_offline_prints_lines_not_a_traceback(monkeypatch, tmp_path, capsys):
    rules = tmp_path / "privacy-rules.toml"
    rules.write_text("[extend]\n", encoding="utf-8")
    monkeypatch.setattr(in_step, "LOCAL_RULES", rules)
    monkeypatch.setattr(in_step.shutil, "which", lambda name: "/fake/" + name)

    def fake_run(cmd, timeout, env=None):
        if cmd[:2] == ["git", "config"]:
            return in_step.Result(True, ".beads/hooks\n", "")
        return in_step.Result(False, "", "timed out")

    monkeypatch.setattr(in_step, "run", fake_run)
    assert in_step.main() == 0
    out = capsys.readouterr().out.strip().splitlines()
    assert 1 <= len(out) <= 5
    assert not any("Traceback" in line or line.startswith("STOP") for line in out)
    assert any("bd sync" in line for line in out)
    assert any(line.startswith("Couldn't check") and "open PRs" in line for line in out)


def test_safety_failures_found_locally(monkeypatch, tmp_path):
    monkeypatch.setattr(in_step, "LOCAL_RULES", tmp_path / "missing.toml")
    monkeypatch.setattr(in_step.shutil, "which", lambda name: None)
    monkeypatch.setattr(in_step, "run", lambda cmd, timeout, env=None: in_step.Result(False, "", "exit 1"))
    f = in_step.Facts()
    in_step.check_local(f)
    text = " ".join(f.stop)
    assert "core.hooksPath .beads/hooks" in text and "gitleaks" in text and "privacy-rules.toml" in text


def test_hooks_path_may_be_absolute(monkeypatch, tmp_path):
    rules = tmp_path / "r.toml"
    rules.write_text("", encoding="utf-8")
    monkeypatch.setattr(in_step, "LOCAL_RULES", rules)
    monkeypatch.setattr(in_step.shutil, "which", lambda name: "/fake/gitleaks")
    monkeypatch.setattr(in_step, "run", lambda cmd, timeout, env=None: in_step.Result(True, "/src/app/.beads/hooks\n", ""))
    f = in_step.Facts()
    in_step.check_local(f)
    assert f.stop == []


def test_mass_delete_guard_off_is_a_stop(monkeypatch):
    answers = {"pull": in_step.Result(True, "", ""), "kv": in_step.Result(True, "{}", ""),
               "list": in_step.Result(True, "[]", ""), "config": in_step.Result(True, "false\n", "")}

    def fake_run(cmd, timeout, env=None):
        return answers[cmd[2] if cmd[1] == "dolt" else cmd[1]]

    monkeypatch.setattr(in_step, "run", fake_run)
    f = in_step.Facts()
    in_step.check_bd(f)
    assert any("mass-delete" in s and "bd config set" in s for s in f.stop)
    assert f.pull_error is None and f.installed == {} and f.tickets == []


def test_installed_versions_come_from_plain_kv_keys_then_the_old_memory_keys():
    """dictado-xpku.1: record_install.py writes the plain key installed-<platform> with bd kv set; until the old
    bd memories are forgotten, the memory.<key> copy in the same store still counts, the plain key first."""
    kv = {"installed-windows": "1.26.0 2026-12-06T10:00", "memory.installed-windows": "1.25.0 2026-11-01T10:00",
          "memory.installed-mac": "1.25.2 2026-11-03T08:40", "schema_version": 1}
    assert in_step.installed_version(kv, "windows") == "1.26.0"
    assert in_step.installed_version(kv, "mac") == "1.25.2"
    assert in_step.installed_version({"schema_version": 1}, "mac") is None


def test_check_bd_reads_the_kv_store_not_bd_memories(monkeypatch):
    cmds = []
    kv = '{"memory.installed-mac": "1.25.2 2026-11-03T08:40", "installed-windows": "1.25.2 x", "schema_version": 1}'
    answers = {"pull": in_step.Result(True, "", ""), "kv": in_step.Result(True, kv, ""),
               "list": in_step.Result(True, "[]", ""), "config": in_step.Result(True, "true\n", "")}

    def fake_run(cmd, timeout, env=None):
        cmds.append(cmd)
        return answers[cmd[2] if cmd[1] == "dolt" else cmd[1]]

    monkeypatch.setattr(in_step, "run", fake_run)
    f = in_step.Facts()
    in_step.check_bd(f)
    assert ["bd", "kv", "list", "--json"] in cmds and not any("memories" in c for c in cmds)
    assert in_step.installed_version(f.installed, "mac") == "1.25.2"
    assert in_step.installed_version(f.installed, "windows") == "1.25.2"


def test_a_public_tickets_repo_is_a_stop(monkeypatch):
    monkeypatch.setattr(in_step, "gh_env", lambda: {})
    monkeypatch.setattr(in_step, "check_bd", lambda f: None)
    monkeypatch.setattr(in_step, "check_local", lambda f: None)
    monkeypatch.setattr(in_step, "check_prs", lambda env: ([], ""))
    monkeypatch.setattr(in_step, "check_releases", lambda env: (releases(), ""))
    monkeypatch.setattr(in_step, "check_private", lambda env: (False, ""))
    f = in_step.gather()
    assert any("PUBLIC" in s for s in f.stop)
    assert in_step.lines(f)[0].startswith("STOP:")


def test_a_crash_inside_is_one_line_and_exit_zero(monkeypatch, capsys):
    def boom():
        raise RuntimeError("something odd")
    monkeypatch.setattr(in_step, "gather", boom)
    assert in_step.main() == 0
    out = capsys.readouterr().out.strip().splitlines()
    assert len(out) == 1 and "RuntimeError" in out[0]


# ---- open tickets whose PR already merged (dictado-0agh) ----

def ticket(tid, updated, status="open"):
    return {"id": tid, "status": status, "updated_at": updated}


def merged_pr(number, title, at):
    return {"number": number, "title": title, "mergedAt": at}


def test_an_open_ticket_untouched_since_its_pr_merged_is_named():
    tickets = [ticket("dictado-abc", "2026-11-02T10:00:00Z"), ticket("dictado-xyz", "2026-11-02T10:00:00Z")]
    merged = [merged_pr(240, "Pill moves by drag (dictado-abc)", "2026-11-03T08:45:00Z"),
              merged_pr(241, "Something else (dictado-other)", "2026-11-03T08:46:00Z")]
    out = in_step.lines(facts(tickets=tickets, merged=merged))
    assert "1 open ticket is named in a merged PR: dictado-abc (#240). Close if finished (bd close)." in out
    assert not any("dictado-xyz" in line for line in out)


def test_a_ticket_worked_on_after_the_merge_is_left_alone():
    tickets = [ticket("dictado-abc", "2026-11-03T08:52:00Z", status="in_progress")]
    merged = [merged_pr(244, "Desktop check: paste again, command mode (dictado-cp1, dictado-abc)", "2026-11-03T08:45:00Z")]
    assert in_step.done_tickets(tickets, merged) == []
    assert in_step.lines(facts(tickets=tickets, merged=merged)) == [
        "Linux and Mac in step: 1.25.2 on both, tickets synced, nothing waiting."]


def test_several_tickets_and_the_newest_pr_naming_one():
    tickets = [ticket("dictado-abc", "2026-11-01T00:00:00Z"), ticket("dictado-trtz.2", "2026-11-01T00:00:00Z")]
    merged = [merged_pr(250, "Second part (dictado-abc)", "2026-11-04T00:00:00Z"),
              merged_pr(248, "Tickets out of the repo (dictado-trtz.2)", "2026-11-03T00:00:00Z"),
              merged_pr(246, "First part (dictado-abc)", "2026-11-02T00:00:00Z")]
    assert in_step.done_tickets(tickets, merged) == [("dictado-abc", 250), ("dictado-trtz.2", 248)]
    assert any(line.startswith("2 open tickets are named in a merged PR: dictado-abc (#250), dictado-trtz.2 (#248).")
               for line in in_step.lines(facts(tickets=tickets, merged=merged)))


def test_no_ticket_or_pr_list_means_no_ticket_line():
    merged = [merged_pr(240, "x (dictado-abc)", "2026-11-03T08:45:00Z")]
    assert in_step.lines(facts(tickets=None, merged=merged)) == in_step.lines(facts())
    assert in_step.lines(facts(tickets=[ticket("dictado-abc", "2026-11-01T00:00:00Z")], merged=None)) == in_step.lines(facts())
