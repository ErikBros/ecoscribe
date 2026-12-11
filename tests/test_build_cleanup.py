"""Builds clean up after themselves (dictado-7plc): after the release gate and after the speaker add-on's
installer, a single Setup file of each kind is left and the work and dist folders are gone."""
import importlib.util
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
import build_cleanup  # noqa: E402

spec = importlib.util.spec_from_file_location("release_gate", REPO / "tools" / "release_gate.py")
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)


def _installers(folder: Path) -> dict[str, list[str]]:
    by = {}
    for p in folder.glob("*.exe"):
        by.setdefault(p.name.rsplit("-", 1)[0], []).append(p.name)
    return by


def _filled(folder: Path, *names: str) -> None:
    for n in names:
        p = folder / n
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x" * 10)


def test_installers_sort_versions_as_numbers_and_leave_other_products(tmp_path):
    _filled(tmp_path, "Ecoscribe-Setup-1.9.0.exe", "Ecoscribe-Setup-1.10.0.exe", "Ecoscribe-Setup-1.2.3.exe",
            "Ecoscribe-Speakers-Setup-1.2.0.exe", "notes.txt")
    found = build_cleanup.installers(tmp_path, "Ecoscribe-Setup-")
    assert [p.name for p in found] == [
        "Ecoscribe-Setup-1.2.3.exe", "Ecoscribe-Setup-1.9.0.exe", "Ecoscribe-Setup-1.10.0.exe"]
    assert build_cleanup.remove(found[:-1]) == 20
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "Ecoscribe-Setup-1.10.0.exe", "Ecoscribe-Speakers-Setup-1.2.0.exe", "notes.txt"]


def test_remove_skips_missing_paths_and_counts_bytes(tmp_path):
    _filled(tmp_path, "dist/Ecoscribe/a.dll", "dist/Ecoscribe/b.dll", "pack.zip")
    freed = build_cleanup.remove([tmp_path / "dist", tmp_path / "pack.zip", tmp_path / "never-made"])
    assert freed == 30 and list(tmp_path.iterdir()) == []


def _gate_build(tmp_path, monkeypatch, tests_pass: bool):
    m = gate.gpu_runtime.manifest(platform="win32")
    setup = tmp_path / f"Ecoscribe-Setup-{gate.app_version()}.exe"
    _filled(tmp_path, setup.name, "Ecoscribe-Setup-1.0.0.exe", "Ecoscribe-Speakers-Setup-1.2.0.exe",
            "dist/Ecoscribe/Ecoscribe.exe", "work/ecoscribe/x.toc", "gate-runtime/cublas.dll", m["asset"])
    monkeypatch.setattr(gate, "check_tests", lambda: (tests_pass, "ok" if tests_pass else "1 failed"))
    for name in ("check_split", "check_runtime_pack", "check_runtime_published", "check_selftest",
                 "check_no_meeting"):
        monkeypatch.setattr(gate, name, lambda: (True, "ok"))
    monkeypatch.setattr(gate, "check_disk", lambda *a, **k: (True, "room"))
    monkeypatch.setattr(gate, "OUT", tmp_path)
    monkeypatch.setattr(gate, "DOWNLOADS", tmp_path / "none")
    return setup, m


def test_a_finished_gate_leaves_one_installer_per_product_and_no_build_folders(tmp_path, monkeypatch, capsys):
    setup, m = _gate_build(tmp_path, monkeypatch, tests_pass=True)
    assert gate.run(setup, do_install=False) == 0
    assert all(len(v) == 1 for v in _installers(tmp_path).values())
    assert setup.exists() and (tmp_path / "Ecoscribe-Speakers-Setup-1.2.0.exe").exists()
    for gone in ("dist", "work", "gate-runtime", m["asset"]):
        assert not (tmp_path / gone).exists(), gone
    assert "Cleaned the build folder" in capsys.readouterr().out


def test_a_failed_gate_keeps_the_build_for_a_rerun_but_not_its_own_scratch(tmp_path, monkeypatch):
    setup, m = _gate_build(tmp_path, monkeypatch, tests_pass=False)
    assert gate.run(setup, do_install=False) == 1
    assert all(len(v) == 1 for v in _installers(tmp_path).values())
    assert (tmp_path / "dist" / "Ecoscribe" / "Ecoscribe.exe").exists() and (tmp_path / m["asset"]).exists()
    assert not (tmp_path / "gate-runtime").exists() and not (tmp_path / "work").exists()


def _speakers(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / "Downloads").mkdir(parents=True)
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    s = importlib.util.spec_from_file_location("build_speakers", REPO / "packaging" / "speakers" / "build_speakers.py")
    mod = importlib.util.module_from_spec(s)
    s.loader.exec_module(mod)
    return mod, home / "ecoscribe-build", home / "Downloads"


def test_the_speakers_installer_build_leaves_one_installer_and_no_dist_or_work(tmp_path, monkeypatch):
    sp, out, downloads = _speakers(tmp_path, monkeypatch)
    _filled(out, "Ecoscribe-Speakers-Setup-1.1.0.exe", "Ecoscribe-Setup-1.31.0.exe",
            "speakers-dist/EcoscribeSpeakers/EcoscribeSpeakers.exe", "speakers-work/x.toc")

    def iscc(cmd, **kw):  # Inno Setup writes the installer into the /O folder
        _filled(out, f"Ecoscribe-Speakers-Setup-{sp.VERSION}.exe")
    monkeypatch.setattr(sp.subprocess, "run", iscc)
    setup = sp.installer()
    assert setup.exists()
    assert sorted(p.name for p in out.glob("*.exe")) == [
        "Ecoscribe-Setup-1.31.0.exe", f"Ecoscribe-Speakers-Setup-{sp.VERSION}.exe"]
    assert not (out / "speakers-dist").exists() and not (out / "speakers-work").exists()
    assert list(downloads.iterdir()) == []  # no 2 GB copy loose in Downloads


def test_freezing_the_speakers_app_drops_the_pyinstaller_work_folder(tmp_path, monkeypatch):
    sp, out, _ = _speakers(tmp_path, monkeypatch)

    def pyinstaller(cmd, **kw):
        _filled(out, "speakers-dist/EcoscribeSpeakers/EcoscribeSpeakers.exe", "speakers-work/x.toc")
    monkeypatch.setattr(sp.subprocess, "run", pyinstaller)
    sp.freeze()
    assert (out / "speakers-dist" / "EcoscribeSpeakers" / "EcoscribeSpeakers.exe").exists()
    assert not (out / "speakers-work").exists()


def test_the_gated_installer_stays_even_when_a_higher_version_sits_next_to_it(tmp_path, monkeypatch):
    setup, _ = _gate_build(tmp_path, monkeypatch, tests_pass=True)
    _filled(tmp_path, "Ecoscribe-Setup-99.0.0.exe")
    assert gate.run(setup, do_install=False) == 0
    assert setup.exists() and not (tmp_path / "Ecoscribe-Setup-99.0.0.exe").exists()


def test_the_speakers_installer_just_built_stays_even_next_to_a_higher_version(tmp_path, monkeypatch):
    sp, out, _ = _speakers(tmp_path, monkeypatch)
    _filled(out, "Ecoscribe-Speakers-Setup-99.0.0.exe")
    monkeypatch.setattr(sp.subprocess, "run", lambda cmd, **kw: _filled(out, f"Ecoscribe-Speakers-Setup-{sp.VERSION}.exe"))
    setup = sp.installer()
    assert [p.name for p in out.glob("*.exe")] == [setup.name]
