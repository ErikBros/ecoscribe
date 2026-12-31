"""dictado-9zeo.5: how the GitHub workflows may be written. Every action is named by its full commit; packages in the
release workflows come from lock files with hashes; a job that can write to the repo or sees a secret installs nothing
and runs nothing that was built. `problems` reads one workflow; the tests give it every file in .github/workflows and
small bad examples."""
import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml  # comes with ctranslate2

APP = Path(__file__).resolve().parent.parent
WORKFLOWS = sorted((APP / ".github" / "workflows").glob("*.y*ml"))
PINNED = re.compile(r"[\w.-]+/[\w./-]+@[0-9a-f]{40}")
PINNED_LINE = re.compile(r"\s*(?:- )?uses: \S+@[0-9a-f]{40} +# v\d+(\.\d+)*$")
PIP = re.compile(r"\bpip3?\s.*\b(install|download|wheel|sync)\b")
OTHER_INSTALL = re.compile(r"\b(uv\s+(sync|run|tool|add)|uvx|pipx|npx|npm\s+(install|ci|i|exec)|yarn|pnpm|brew\s+install|"
                           r"cargo\s+install|gem\s+install|go\s+install|conda|choco|winget|easy_install)\b|\|\s*(ba|z)?sh\b")
APT = re.compile(r"\bapt(-get)?\s.*\binstall\b")  # the system's own packages, checked by apt itself
BUILT = re.compile(r"build_linux\.py|build_mac\.py(?!.*--sign-only)|nogpu_check\.py\s+(install|time)|pyinstaller|"
                   r"dist/Ecoscribe/|\.app/Contents/MacOS/|--(help|audio-check|signature-check)\b", re.I)
# What a release workflow may check out: the run's own commit, or the tag by its full name. For a short name like v1.2.3
# actions/checkout looks for a branch first.
RUN_COMMIT = "${{ github.sha }}"
FULL_TAG = "${{ env.TAG && format('refs/tags/{0}', env.TAG) || github.sha }}"
TRUSTED_ACTIONS = {"actions/checkout", "actions/download-artifact", "actions/upload-artifact"}


def commands(step: dict) -> list[str]:
    lines = str(step.get("run") or "").replace("\\\n", " ").splitlines()
    lines = [c for line in lines if not line.strip().startswith("#") for c in re.split(r"&&|\|\||;", line)]
    return [c.strip() for c in lines if c.strip()]


def can_write(permissions) -> bool:
    if isinstance(permissions, dict):
        return "write" in permissions.values()
    return permissions != "read-all"  # not said: the repo's setting decides, which may be write


def problems(file: str, text: str) -> list[str]:
    wf, out, release = yaml.safe_load(text), [], "release" in file
    triggers = wf.get("on", wf.get(True)) or {}
    if {"pull_request_target", "workflow_run"} & set(triggers):
        out.append("starts on a trigger that gives other people's code this repo's rights")
    for line in text.splitlines():
        if re.match(r"\s*(- )?uses:", line) and not PINNED_LINE.fullmatch(line):
            out.append(f"an action without its full commit and version: {line.strip()}")
    if "permissions" not in wf or can_write(wf["permissions"]):
        out.append("top level: permissions must be there and read only")
    everywhere = str(wf.get("env")) + str(wf.get("defaults"))
    for job, j in (wf.get("jobs") or {}).items():
        steps = j.get("steps") or []
        if "uses" in j or not steps:
            out.append(f"{job}: a job from another file can't be checked here")
        powerful = can_write(j.get("permissions", wf.get("permissions"))) or "secrets" in str(j) + everywhere
        for s in steps:
            uses, given = str(s.get("uses") or ""), s.get("with") or {}
            action = uses.split("@")[0]
            if uses and not PINNED.fullmatch(uses):
                out.append(f"{job}: {uses} is not named by its commit")
            if action == "actions/checkout" and given.get("persist-credentials") is not False:
                out.append(f"{job}: the checkout keeps its credentials")
            if release and action == "actions/checkout" and given.get("ref", RUN_COMMIT) not in (RUN_COMMIT, FULL_TAG):
                out.append(f"{job}: checks out a short name: {given['ref']}")
            if powerful and uses and action not in TRUSTED_ACTIONS:
                out.append(f"{job}: {action} in a job that can write or sees a secret")
            if release and (given.get("cache") or action.startswith("actions/cache")
                            or (action == "astral-sh/setup-uv" and given.get("enable-cache") is not False)):
                out.append(f"{job}: a package cache in a release workflow")
            for c in commands(s):
                pip, other = PIP.search(c), OTHER_INSTALL.search(c)
                if release and (other or (pip and "--require-hashes" not in c)):
                    out.append(f"{job}: installs without hashes: {c}")
                if powerful and (pip or other or APT.search(c)):
                    out.append(f"{job}: installs packages in a job that can write or sees a secret: {c}")
                if powerful and BUILT.search(c):
                    out.append(f"{job}: runs a build in a job that can write or sees a secret: {c}")
    return out


def test_there_are_workflows_to_read():
    assert {"linux-release.yml", "mac-release.yml", "nogpu-release.yml", "pr-shape.yml", "tests.yml"} == {
        p.name for p in WORKFLOWS}


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_the_workflow_follows_the_rules(path):
    assert problems(path.name, path.read_text(encoding="utf-8")) == []


# ---------------- each rule fails on a small bad example ----------------
SHA = "a" * 40
GOOD = f"""
on:
  release:
permissions:
  contents: read
jobs:
  build:
    runs-on: ubuntu-22.04
    steps:
      - uses: actions/checkout@{SHA}  # v4.4.0
        with:
          persist-credentials: false
      - run: |
          sudo apt-get install -y libegl1
          python -m pip install --require-hashes \\
            -r x.lock.txt
          python tools/build_linux.py
  attach:
    needs: build
    runs-on: ubuntu-latest
    permissions:
      contents: write
    steps:
      - uses: actions/download-artifact@{SHA}  # v4.3.0
      - run: gh release upload "$TAG" x.tar.gz
"""


def bad(old: str, new: str, file: str = "x-release.yml") -> str:
    assert GOOD.count(old) >= 1
    return " / ".join(problems(file, GOOD.replace(old, new, 1)))


def test_the_good_example_passes():
    assert problems("x-release.yml", GOOD) == []


@pytest.mark.parametrize("uses", ["actions/checkout@v4  # v4.4.0", f"actions/checkout@{SHA[:39]}  # v4", "actions/checkout@main",
                                  f"actions/checkout@{SHA}", "docker://alpine:3", "./local"])
def test_an_action_without_its_commit_or_version_fails(uses):
    assert "full commit" in bad(f"actions/checkout@{SHA}  # v4.4.0", uses)


@pytest.mark.parametrize("command", [
    "pip install x", "python -m pip install -r requirements.txt", "uv pip install x==1", "pip3 -q install x", "npm install",
    "npx thing", "pipx run x", "uvx x", "uv tool install x", "brew install x", "curl -s https://example.org/x | sh"])
def test_an_install_without_hashes_in_a_release_workflow_fails(command):
    assert "without hashes" in bad("python tools/build_linux.py", command)
    if "npm" in command or "pip install" in command:
        assert "without hashes" not in bad("python tools/build_linux.py", command, "tests.yml")


def test_an_install_split_over_lines_is_still_seen():
    assert "without hashes" in bad("--require-hashes \\\n", "\\\n")


@pytest.mark.parametrize("join", ["&&", "||", ";"])
def test_a_second_install_on_the_same_line_is_still_seen(join):
    assert "without hashes: pip install x" in bad("-r x.lock.txt", f"-r x.lock.txt {join} pip install x")


@pytest.mark.parametrize("command", ["pip install --require-hashes -r x.lock.txt", "sudo apt-get install -y x", "npm ci",
                                     "python tools/build_linux.py", "python tools/build_mac.py --unsigned",
                                     "build/linux/dist/Ecoscribe/Ecoscribe --help"])
@pytest.mark.parametrize("file", ["x-release.yml", "tests.yml"])
def test_a_job_that_can_write_installs_and_builds_nothing(command, file):
    assert "can write" in bad('gh release upload "$TAG" x.tar.gz', command, file)


def test_the_signing_half_is_allowed_beside_a_secret():
    ok = 'python3 tools/build_mac.py --sign-only "$APP" --identity "$ID"'
    assert bad('gh release upload "$TAG" x.tar.gz', ok) == ""


@pytest.mark.parametrize("old,new", [
    ("      - run: |\n", "      - env:\n          K: ${{ secrets.KEY }}\n        run: |\n"),
    ("    needs: build\n    runs-on: ubuntu-latest\n    permissions:\n      contents: write\n",
     "    needs: build\n    runs-on: ubuntu-latest\n    env:\n      K: ${{ secrets['KEY'] }}\n"),
    ("jobs:\n", "env:\n  K: ${{ secrets.KEY }}\njobs:\n")])
def test_a_secret_beside_an_install_fails(old, new):
    text = GOOD.replace(old, new, 1)
    if "['KEY']" in new:
        text = text.replace('gh release upload "$TAG" x.tar.gz', "pip install --require-hashes -r x")
    assert "sees a secret" in " / ".join(problems("x-release.yml", text))


def test_write_rights_at_the_top_or_unsaid_fail():
    assert "read only" in bad("permissions:\n  contents: read\n", "permissions:\n  contents: write\n")
    assert "read only" in bad("permissions:\n  contents: read\n", "")
    assert "read only" in bad("permissions:\n  contents: read\n", "permissions: write-all\n")
    assert "installs packages" in bad("  build:\n", "  build:\n    permissions:\n      packages: write\n")


def test_other_actions_in_a_job_that_can_write_fail():
    assert "actions/setup-python in" in bad(f"actions/download-artifact@{SHA}  # v4.3.0", f"actions/setup-python@{SHA}  # v5.6.0")


@pytest.mark.parametrize("new", ["", "        with:\n          persist-credentials: true\n", "        with:\n          fetch-depth: 0\n"])
def test_a_checkout_that_keeps_its_credentials_fails(new):
    assert "credentials" in bad("        with:\n          persist-credentials: false\n", new)


@pytest.mark.parametrize("ref", ["${{ env.TAG || github.sha }}", "${{ env.TAG }}", "${{ inputs.tag }}", "v1.2.3", "main",
                                 "${{ github.event.release.tag_name }}", "${{ github.ref_name }}"])
def test_a_release_workflow_that_checks_out_a_short_name_fails(ref):
    given = "          persist-credentials: false\n"
    assert "short name" in bad(given, given + f"          ref: {ref}\n")
    for full in (RUN_COMMIT, FULL_TAG):
        assert bad(given, given + f"          ref: {full}\n") == ""


@pytest.mark.parametrize("step", [
    f"      - uses: actions/setup-python@{SHA}  # v5.6.0\n        with:\n          cache: pip\n",
    f"      - uses: astral-sh/setup-uv@{SHA}  # v6.8.0\n", f"      - uses: actions/cache@{SHA}  # v4.2.0\n"])
def test_a_package_cache_in_a_release_workflow_fails(step):
    assert "cache" in bad("      - run: |\n", step + "      - run: |\n")
    assert "cache" not in bad("      - run: |\n", step + "      - run: |\n", "tests.yml")


def test_triggers_that_lend_rights_and_jobs_from_elsewhere_fail():
    assert "trigger" in bad("  release:\n", "  pull_request_target:\n")
    assert "another file" in bad("  attach:\n", f"  other:\n    uses: x/y/.github/workflows/z.yml@{SHA}  # v1\n  attach:\n")


# ---------------- what the release runs do, beyond the rules ----------------
def jobs(file: str) -> dict:
    return yaml.safe_load((APP / ".github" / "workflows" / file).read_text(encoding="utf-8"))["jobs"]


def runs(job: dict) -> str:
    return "\n".join(c for s in job["steps"] for c in commands(s))


@pytest.mark.parametrize("file,lock", [("linux-release.yml", "requirements-linux.lock.txt"),
                                       ("mac-release.yml", "requirements-mac.lock.txt")])
def test_the_build_installs_the_locks_and_starts_on_a_change_to_them(file, lock):
    build = runs(jobs(file)["build"])
    tools, app = build.index("-r requirements-build-tools.lock.txt"), build.index(f"-r {lock}")
    assert tools < app and "--no-build-isolation" in build[tools:app]
    wf = yaml.safe_load((APP / ".github" / "workflows" / file).read_text(encoding="utf-8"))
    paths = wf[True]["pull_request"]["paths"]
    assert {lock, "requirements-build-tools.lock.txt", f".github/workflows/{file}"} <= set(paths)


@pytest.mark.parametrize("file", ["linux-release.yml", "mac-release.yml"])
def test_only_the_last_job_reaches_the_release_and_never_on_a_pull_request(file):
    js = jobs(file)
    assert [n for n, j in js.items() if can_write(j.get("permissions", {}))] == ["attach"]
    assert "github.event_name != 'pull_request'" in js["attach"]["if"]
    assert [n for n, j in js.items() if "gh release upload" in runs(j)] == ["attach"]


def test_the_linux_build_is_made_from_the_commit_its_run_is_recorded_on():
    """tools/release.py --sign finds the run by that commit."""
    steps = jobs("linux-release.yml")["build"]["steps"]
    assert [s["with"]["ref"] for s in steps if str(s.get("uses")).startswith("actions/checkout")] == [RUN_COMMIT]


@pytest.mark.parametrize("ref,ok", [("refs/tags/v1.2.3", True), ("refs/heads/main", False), ("refs/heads/v1.2.3", False),
                                    ("refs/tags/v1.2.30", False), ("", False)])
def test_the_linux_build_for_a_release_stops_unless_it_was_started_on_the_tag(ref, ok):
    first = jobs("linux-release.yml")["build"]["steps"][0]
    assert first["if"] == "env.TAG != ''"  # a pull request has no tag
    p = subprocess.run(["bash", "-e", "-c", first["run"]], env={"PATH": os.environ["PATH"], "TAG": "v1.2.3", "GITHUB_REF": ref},
                       capture_output=True, text=True)
    assert (p.returncode == 0) is ok and ("--ref v1.2.3" in p.stdout) is not ok


def test_the_linux_run_keeps_the_tarball_for_the_signing_step():
    """tools/release.py --sign compares the attached file with this artifact, found by the tarball's own name."""
    [up] = [s for s in jobs("linux-release.yml")["build"]["steps"] if str(s.get("uses")).startswith("actions/upload-artifact")]
    assert up["with"]["name"] == "Ecoscribe-${{ steps.version.outputs.version }}-linux-x86_64.tar.gz"
    assert up["with"]["if-no-files-found"] == "error" and up["with"]["retention-days"] >= 14


def test_the_certificate_is_only_in_the_mac_signing_job():
    js = jobs("mac-release.yml")
    assert [n for n, j in js.items() if "secrets." in str(j)] == ["sign"]
    text = runs(js["sign"])
    assert "--sign-only" in text and text.index("tar -x") < text.index("create-keychain") and "RUNNER_TEMP" in text


@pytest.mark.parametrize("file", ["linux-release.yml", "mac-release.yml", "nogpu-release.yml"])
def test_a_second_try_of_a_run_may_keep_its_files_again(file):
    """upload-artifact v4 stops on a name the run already has, unless it may replace it."""
    ups = [s for j in jobs(file).values() for s in j["steps"] if str(s.get("uses")).startswith("actions/upload-artifact")]
    assert ups and all(s["with"].get("overwrite") is True for s in ups)
