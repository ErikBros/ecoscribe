import json
import os
import sys
import time

import pytest

from ecoscribe import config, status, tomlw
from ecoscribe.window import Api


class FakeStartup:
    def __init__(self):
        self.value = None

    def app_command(self):
        return '"C:\\Apps\\Ecoscribe\\Ecoscribe.exe"'

    def is_enabled(self):
        return self.value is not None

    def enable(self, cmd):
        self.value = cmd

    def disable(self):
        self.value = None


@pytest.fixture
def api(tmp_path):
    signals = []
    a = Api(data_dir=tmp_path / "data", config_path=tmp_path / "cfg" / "config.toml",
            startup_mod=FakeStartup(), signal_reload=lambda: signals.append(1) or True,
            list_mic_names=lambda: ["Headset (Zone Vibe 100)", "Microphone (Anker PowerConf C20"],
            copy=lambda s: signals.append(("copy", s)))
    a._signals = signals
    (tmp_path / "data").mkdir()
    return a


def write_history(api, rows):
    with open(api._data_dir / "history.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")


def test_get_settings_defaults_and_options(api):
    s = api.get_settings()
    assert s["values"]["languages"] == "en"
    assert "ralt" not in [h["value"] for h in s["options"]["hotkeys"]]
    assert s["can_startup"] is True
    if config.MAC:  # Right Command, the system's default mic
        assert s["values"]["hotkey"] == "rcmd" and s["values"]["mic"] == ""
        assert {"value": "rcmd", "label": "Right Command (recommended)"} in s["options"]["hotkeys"]
        assert s["options"]["mics"][0] == {"value": "", "label": "System default"}
    else:
        assert s["values"]["hotkey"] == "rctrl"
        assert s["values"]["mic"] == ""  # a fresh install uses the Windows default mic
        assert {"value": "rctrl", "label": "Right Ctrl (recommended)"} in s["options"]["hotkeys"]
        assert s["options"]["mics"][0] == {"value": "", "label": "System default" if sys.platform.startswith("linux") else "Windows default"}
        assert {"value": "Microphone (Anker PowerConf C20", "label": "Anker PowerConf C20"} in s["options"]["mics"]


def test_current_mic_kept_even_if_unplugged(api):
    assert api.save_settings({"mic": "Anker PowerConf"})["ok"]
    api._list_mic_names = lambda: ["Headset (Zone Vibe 100)"]
    s = api.get_settings()
    assert any(m["value"] == "Anker PowerConf" for m in s["options"]["mics"])


def test_save_settings_writes_config_toggles_startup_and_reloads(api):
    r = api.save_settings({"hotkey": "f13", "mic": "Headset (Zone Vibe 100)", "extra_languages": ["es"], "languages": "en,es",
                           "sounds": False, "overlay": True, "unmute": False, "startup": True})
    assert r["ok"] and r["restarting"]
    c = config.load(api._config_path)
    assert c.hotkey.key == "f13" and c.audio.device == "Headset (Zone Vibe 100)"
    assert c.whisper.languages == ["en", "es"] and c.ui.sounds is False and c.audio.unmute_while_recording is False
    assert api._startup.value == '"C:\\Apps\\Ecoscribe\\Ecoscribe.exe"'
    assert api._signals == [1]
    api.save_settings({"startup": False})
    assert api._startup.value is None
    assert config.load(api._config_path).hotkey.key == "f13"  # partial save keeps the rest


def test_save_settings_rejects_bad_values(api):
    r = api.save_settings({"hotkey": "ralt"})
    assert not r["ok"] and "not allowed" in r["error"]  # Right Alt is AltGr on the user's layout
    assert not api._config_path.exists()
    assert not api.save_settings({"languages": "fr"})["ok"]


def test_default_mic_is_empty_string_and_disables_gate(api):
    api.save_settings({"mic": ""})
    assert config.load(api._config_path).audio.device == ""


def test_history_newest_first_search_and_stats(api):
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    write_history(api, [
        {"ts": "2026-09-30T10:00:00", "text": "old one here ", "target": "slack.exe", "pasted": True},
        {"ts": now, "text": "Send the report today ", "target": "WindowsTerminal.exe", "pasted": True},
        {"ts": now, "text": "Climbing on Thursday ", "target": "chrome.exe", "pasted": False},
    ])
    h = api.get_history()
    assert [r["text"] for r in h["items"]][0] == "Climbing on Thursday "
    assert h["stats"]["today_words"] == 7 and h["stats"]["total_words"] == 10 and h["stats"]["total"] == 3
    assert [r["text"] for r in api.get_history(query="report")["items"]] == ["Send the report today "]


def test_history_stamp_changes_when_a_dictation_lands(api):  # dictado-sgkj
    assert api.history_stamp() == ""  # no history yet
    write_history(api, [{"ts": "2026-09-30T10:00:00", "text": "first ", "pasted": True}])
    a = api.history_stamp()
    write_history(api, [{"ts": "2026-09-30T10:00:00", "text": "first ", "pasted": True},
                        {"ts": "2026-09-30T10:01:00", "text": "second one ", "pasted": True}])
    assert a and api.history_stamp() != a


def test_history_survives_garbage_lines(api):
    (api._data_dir / "history.jsonl").write_text('{"text": "ok "}\nnot json\n\n', encoding="utf-8")
    assert [r["text"] for r in api.get_history()["items"]] == ["ok "]


def test_history_missing_file(api):
    assert api.get_history()["items"] == []


def test_clear_history_keeps_a_backup(api):
    write_history(api, [{"text": "a "}])
    (api._data_dir / "command-recent.json").write_text("[]", encoding="utf-8")
    api.clear_history()
    assert api.get_history()["items"] == []
    assert list(api._data_dir.glob("history-*.bak"))
    assert not (api._data_dir / "command-recent.json").exists()


def test_copy_text(api):
    api.copy_text("hola ")
    assert ("copy", "hola ") in api._signals


def test_status_alive_and_dead(api):
    assert api.get_status()["state"] == "stopped"
    status.write(api._data_dir / "status.json", state="ready", device="cuda")
    s = api.get_status()
    assert s["state"] == "ready" and s["alive"] is True  # our own pid wrote it
    p = api._data_dir / "status.json"
    d = json.loads(p.read_text())
    d["pid"] = 999999
    p.write_text(json.dumps(d))
    assert api.get_status()["state"] == "stopped"


def test_welcome_flag(api):
    assert api.get_welcome()["done"] is False
    api.finish_welcome()
    assert api.get_welcome()["done"] is True


from ecoscribe.window import pretty_mic


def test_pretty_mic():
    assert pretty_mic("Microphone (Anker PowerConf C20") == "Anker PowerConf C20"
    assert pretty_mic("Headset (Zone Vibe 100)") == "Zone Vibe 100"
    assert pretty_mic("Line In") == "Line In"
    assert pretty_mic("") == ""


class FakeRec:
    instances = []

    def __init__(self, cfg, fail_begin=False):
        self.cfg, self.closed, self.aborted, self.device_name, self.fell_back = cfg, False, False, cfg.device, False
        self.fail_begin = fail_begin
        FakeRec.instances.append(self)

    def open(self): pass
    def begin(self):
        if self.fail_begin:
            raise OSError("no mic")
    def abort(self): self.aborted = True
    def close(self): self.closed = True
    def level(self): return 0.1


class FakeGate:
    instances = []

    def __init__(self, *a, **k):
        self.opened = self.restored = 0
        FakeGate.instances.append(self)

    def open(self): self.opened += 1
    def restore(self): self.restored += 1


def _fake_mic(api, monkeypatch, fail_begin=False):
    FakeRec.instances, FakeGate.instances = [], []
    import ecoscribe.audio
    import ecoscribe.micgate
    monkeypatch.setattr(ecoscribe.audio, "Recorder", lambda cfg: FakeRec(cfg, fail_begin))
    monkeypatch.setattr(ecoscribe.micgate, "MicGate", FakeGate)


def test_mic_test_start_stop_restores_gate(api, monkeypatch):
    _fake_mic(api, monkeypatch)
    api.mic_test_start("Anker PowerConf")
    assert api.mic_test_level() == 0.1
    api.mic_test_start("Headset")  # a second start replaces the first, never leaks it
    api.mic_test_stop()
    assert all(r.closed for r in FakeRec.instances) and all(g.restored == 1 for g in FakeGate.instances)
    assert api.mic_test_level() == 0.0


def test_mic_test_start_failure_restores_gate(api, monkeypatch):
    _fake_mic(api, monkeypatch, fail_begin=True)
    r = api.mic_test_start("Anker PowerConf")
    assert r.get("error")
    assert FakeGate.instances[0].restored == 1 and FakeRec.instances[0].closed


def test_concurrent_mic_test_calls_leak_nothing(api, monkeypatch):
    import threading
    _fake_mic(api, monkeypatch)
    ts = [threading.Thread(target=api.mic_test_start, args=("Anker",)) for _ in range(8)]
    ts += [threading.Thread(target=api.mic_test_stop) for _ in range(4)]
    [t.start() for t in ts]; [t.join() for t in ts]
    api.mic_test_stop()
    assert all(r.closed for r in FakeRec.instances)
    assert all(g.restored == 1 for g in FakeGate.instances)


def test_api_exposes_no_public_data_attributes(api):
    """pywebview turns every public attribute into JS API; only methods may be public."""
    leaks = [n for n in dir(api) if not n.startswith("_") and not callable(getattr(api, n))]
    assert leaks == []


def test_meeting_settings_and_on_demand_round_trip(api):
    v = api.get_settings()
    assert v["values"]["meet_mode"] == "prompt" and v["values"]["meet_lang"] == "en" and v["values"]["on_demand"] is True
    assert [o["value"] for o in v["options"]["meet_modes"]] == ["prompt", "auto", "off"]
    assert api.save_settings({"meet_mode": "auto", "meet_lang": "el", "on_demand": False})["ok"]
    c = config.load(api._config_path)
    assert c.meetings.mode == "auto" and c.meetings.default_lang == "el" and c.whisper.on_demand is False
    assert not api.save_settings({"meet_mode": "siempre"})["ok"]
    assert not api.save_settings({"meet_lang": "xx"})["ok"]  # any Whisper language is fine; nonsense isn't


def test_meeting_end_wait_is_a_setting(api):
    v = api.get_settings()
    assert v["values"]["meet_end"] == "10"
    assert [o["value"] for o in v["options"]["meet_ends"]] == ["5", "10", "15", "30", "60", "120"]
    assert api.save_settings({"meet_end": "30"})["ok"]
    assert config.load(api._config_path).meetings.grace_s == 30
    assert not api.save_settings({"meet_end": "7"})["ok"]
    assert not api.save_settings({"meet_end": None})["ok"]
    assert config.load(api._config_path).meetings.grace_s == 30


def test_meeting_end_wait_keeps_a_hand_typed_value(api):
    c = config.load(api._config_path)
    c.meetings.grace_s = 45
    tomlw.save(c, api._config_path)
    v = api.get_settings()
    assert v["values"]["meet_end"] == "45" and v["options"]["meet_ends"][-1] == {"value": "45", "label": "45 seconds"}
    assert api.save_settings({"meet_end": "45", "meet_mode": "auto"})["ok"]  # saving the rest keeps it
    assert config.load(api._config_path).meetings.grace_s == 45



def test_combo_shortcuts(api):
    if config.MAC:
        assert api.check_hotkey("Shift + Cmd + D") == {"ok": True, "value": "shift+cmd+d", "label": "Shift+Cmd+D"}
        assert not api.check_hotkey("cmd+c")["ok"] and not api.check_hotkey("alt+d")["ok"]
        assert api.save_settings({"hotkey": "shift+cmd+d"})["ok"] and config.load(api._config_path).hotkey.vk == 0
        return
    assert api.check_hotkey("Ctrl + L") == {"ok": True, "value": "ctrl+l", "label": "Ctrl+L"}
    assert not api.check_hotkey("ctrl+c")["ok"] and not api.check_hotkey("ctrl+alt+d")["ok"]
    assert api.save_settings({"hotkey": "ctrl+shift+d"})["ok"]
    c = config.load(api._config_path)
    assert c.hotkey.key == "ctrl+shift+d" and c.hotkey.vk == 0  # combos go through hotkeys.ComboMatcher
    assert api.get_settings()["values"]["hotkey_label"] == "Ctrl+Shift+D"


def test_languages_are_add_ons(tmp_path):
    """dictado-ehs: English + Swedish built in; added languages can be ticked, removed ones drop out."""
    from ecoscribe import config
    from ecoscribe.window import Api
    cfg = tmp_path / "config.toml"
    api = Api(data_dir=tmp_path, config_path=cfg, signal_reload=lambda: True)
    s = api.get_settings()
    assert [o["value"] for o in s["options"]["languages"]] == ["en", "sv"] and s["values"]["extra_languages"] == []
    assert [o["value"] for o in s["options"]["meet_langs"]] == ["en", "auto"]  # only the user's own (dictado-607)
    assert any(o["value"] == "el" for o in s["options"]["all_languages"]) and len(s["options"]["all_languages"]) == 98
    assert not api.save_settings({"languages": "en,es"})["ok"]  # Spanish isn't added yet
    assert api.save_settings({"extra_languages": ["es", "el"], "languages": "el,sv,en,es"})["ok"]
    s = api.get_settings()
    assert s["values"]["languages"] == "en,sv,es,el" and s["values"]["extra_languages"] == ["es", "el"]
    assert [o["value"] for o in s["options"]["meet_langs"]] == ["en", "sv", "es", "el", "en,sv,es,el", "auto"]
    assert api.save_settings({"meet_lang": "el"})["ok"]
    assert api.save_settings({"extra_languages": ["es"]})["ok"]  # remove Greek
    c = config.load(cfg)
    assert c.whisper.languages == ["en", "sv", "es"] and c.meetings.default_lang == "en"  # Greek dropped everywhere
    assert not api.save_settings({"extra_languages": ["xx"]})["ok"]


def test_setup_info_lists_both_models_and_no_permissions_off_mac(api, monkeypatch):
    monkeypatch.setattr("ecoscribe.window.sys.platform", "win32")
    monkeypatch.setattr("ecoscribe.models.no_gpu", lambda w: False)  # a GPU PC (CI runners have none)
    monkeypatch.setattr("ecoscribe.models.is_ready", lambda name, root=None: name == "large-v3-turbo")
    info = api.setup_info("en")
    assert [m["label"] for m in info["models"]] == ["Fast", "Most accurate"]
    assert [m["ready"] for m in info["models"]] == [True, False]
    assert info["models"][0]["required"] and not info["models"][1]["required"]
    assert info["permissions"] == []
    assert api.setup_info("en,sv")["models"][1]["required"]


def test_setup_models_download_in_order_with_progress(api, monkeypatch):
    done = []

    def fake_prepare(name, progress=None, **kw):
        progress(50, 100)
        progress(100, 100)
        done.append(name)
    monkeypatch.setattr("ecoscribe.models.prepare", fake_prepare)
    monkeypatch.setattr("ecoscribe.models.is_ready", lambda name, root=None: name in done)
    api.setup_models_start(["large-v3-turbo", "Systran/faster-whisper-large-v3"])
    for _ in range(100):
        p = api.setup_models_progress()
        if not p["running"]:
            break
        time.sleep(0.02)
    assert done == ["large-v3-turbo", "Systran/faster-whisper-large-v3"]
    assert all(m["done"] == m["total"] == 100 and m["ready"] for m in p["models"].values())
    assert p["error"] is None


def test_setup_models_error_is_reported(api, monkeypatch):
    def boom(name, progress=None, **kw):
        raise OSError("no network")
    monkeypatch.setattr("ecoscribe.models.prepare", boom)
    monkeypatch.setattr("ecoscribe.models.is_ready", lambda name, root=None: False)
    api.setup_models_start(["large-v3-turbo"])
    for _ in range(100):
        p = api.setup_models_progress()
        if not p["running"]:
            break
        time.sleep(0.02)
    assert "no network" in p["error"]


def test_initial_page_comes_from_python_not_the_url(tmp_path):
    assert Api(data_dir=tmp_path, page="bienvenida").initial_page() == "bienvenida"
    assert Api(data_dir=tmp_path).initial_page() is None


def test_history_says_which_dictations_can_be_retried(api):
    write_history(api, [{"ts": "2026-10-12T09:00:00", "text": "old one", "id": "a", "audio": True},
                        {"ts": "2026-10-12T09:01:00", "text": "new one", "id": "b", "audio": True}])
    (api._data_dir / "recent").mkdir()
    (api._data_dir / "recent" / "b.wav").write_bytes(b"")
    items = api.get_history()["items"]
    assert [(i["text"], i["audio"]) for i in items] == [("new one", True), ("old one", False)]


def test_retry_goes_to_the_background_app(tmp_path):
    sent = []
    a = Api(data_dir=tmp_path, send_command=lambda d, cmd, args, **kw: sent.append((cmd, args, kw)) or {"ok": True})
    assert a.retry_dictation("b", "sv") == {"ok": True}
    assert sent == [("retry", {"id": "b", "lang": "sv"}, {"wait_s": 120.0})]


def test_setup_info_without_a_gpu_lists_the_cpu_model_first(api, monkeypatch):
    monkeypatch.setattr("ecoscribe.models.no_gpu", lambda w: True)
    monkeypatch.setattr("ecoscribe.models.is_ready", lambda name, root=None: False)
    info = api.setup_info("en")
    assert [(m["label"], m["required"]) for m in info["models"]] == [
        ("For this computer", True), ("Fast", False), ("Most accurate", False)]
    assert api.models_info()["models"][0]["name"] == "small"


def test_models_info_and_delete(api, monkeypatch):
    monkeypatch.setattr("ecoscribe.models.no_gpu", lambda w: False)
    monkeypatch.setattr("ecoscribe.models.is_ready", lambda name, root=None: name == "large-v3-turbo")
    monkeypatch.setattr("ecoscribe.models.disk_size", lambda name, root=None: 1_600_000_000)
    deleted = []
    monkeypatch.setattr("ecoscribe.models.delete", lambda name, root=None: deleted.append(name) or True)
    info = api.models_info()["models"]
    assert [(m["label"], m["ready"], m["disk"]) for m in info] == [("Fast", True, 1_600_000_000), ("Most accurate", False, 0)]
    assert api.delete_model("large-v3-turbo") == {"ok": True} and deleted == ["large-v3-turbo"]
    assert api.delete_model("../../something")["ok"] is False


def test_delete_model_in_use_says_so(api, monkeypatch):
    def busy(name, root=None):
        raise PermissionError("in use")
    monkeypatch.setattr("ecoscribe.models.delete", busy)
    r = api.delete_model("large-v3-turbo")
    assert r["ok"] is False and "in use" in r["error"]


def _meeting_with(tmp_path, text, emails):
    from ecoscribe import sessions as S
    root = tmp_path / "transcripts"
    d = S.create("Weekly planning", "en", "meeting", root)
    S.write_meta(d, status="done", calendar={"title": "Weekly planning", "attendees": ["Ana Ruiz"], "emails": emails})
    (d / "transcript.json").write_text(json.dumps({"segments": [{"t0": 0, "t1": 2, "text": text, "speaker": "Others"}]}),
                                       encoding="utf-8")
    return d


def test_email_participants_short_transcript_goes_in_the_draft(tmp_path, monkeypatch):
    opened, copied = [], []
    d = _meeting_with(tmp_path, "The blue bicycle is mine.", ["ana@example.com", "bo@example.com"])
    a = Api(data_dir=tmp_path, copy=copied.append, open_url=opened.append)
    monkeypatch.setattr(a, "_session", lambda name: d)
    monkeypatch.setattr(a, "get_session", lambda name: {"segments": json.loads((d / "transcript.json").read_text())["segments"], "notes": ""})
    r = a.email_participants(d.name)
    assert r["ok"] and r["to"] == ["ana@example.com", "bo@example.com"] and r["inline"]
    url = opened[0]
    assert url.startswith("mailto:ana@example.com,bo@example.com?subject=Transcript%3A%20Weekly%20planning")
    assert "blue%20bicycle" in url and "automatically" in url  # says plainly it's an automatic transcript
    assert "blue bicycle" in copied[0]


def test_email_participants_long_transcript_is_copied_to_paste(tmp_path, monkeypatch):
    opened, copied = [], []
    d = _meeting_with(tmp_path, "word " * 2000, [])
    a = Api(data_dir=tmp_path, copy=copied.append, open_url=opened.append)
    monkeypatch.setattr(a, "_session", lambda name: d)
    monkeypatch.setattr(a, "get_session", lambda name: {"segments": json.loads((d / "transcript.json").read_text())["segments"], "notes": ""})
    r = a.email_participants(d.name, "draft")  # no guests and no calendar would go to Google Calendar (dictado-qxr)
    assert r["ok"] and not r["inline"] and r["to"] == []
    assert len(opened[0]) < 1800 and "paste%20it%20here" in opened[0]
    assert copied[0].count("word") == 2000


def _no_guests(tmp_path, monkeypatch, cfg_text="", source="meeting"):
    from ecoscribe import sessions as S
    d = S.create("Call", "en", source, tmp_path / "transcripts", now=__import__("datetime").datetime(2026, 3, 7, 18, 5))
    S.write_meta(d, status="done")
    (d / "transcript.json").write_text(json.dumps({"segments": [{"t0": 0, "t1": 2, "text": "The red kite flew.", "speaker": "Others"}]}),
                                       encoding="utf-8")
    cfg = tmp_path / "config.toml"
    cfg.write_text(cfg_text, encoding="utf-8")
    opened, copied = [], []
    a = Api(data_dir=tmp_path, config_path=cfg, copy=copied.append, open_url=opened.append)
    monkeypatch.setattr(a, "_session", lambda name: d)
    monkeypatch.setattr(a, "get_session", lambda name: {"segments": json.loads((d / "transcript.json").read_text())["segments"], "notes": ""})
    return a, d, opened, copied


def test_no_guests_and_no_calendar_opens_google_calendar_on_that_day(tmp_path, monkeypatch):  # dictado-qxr
    a, d, opened, copied = _no_guests(tmp_path, monkeypatch)
    r = a.email_participants(d.name)
    assert r == {"ok": True, "to": [], "via": "calendar", "day": "2026-03-07", "chars": len("The red kite flew.")}
    assert opened == ["https://calendar.google.com/calendar/r/day/2026/3/7"]
    assert copied[0].startswith("Hi,") and "red kite" in copied[0]  # ready to paste into Email guests
    r = a.email_participants(d.name, "draft")  # "an empty email instead"
    assert r["via"] == "draft" and opened[1].startswith("mailto:?subject=")


def test_with_a_calendar_link_or_an_imported_file_it_stays_a_draft(tmp_path, monkeypatch):
    a, d, opened, _ = _no_guests(tmp_path, monkeypatch, '[meetings]\ncalendar_url = "https://example.com/basic.ics"\n')
    assert a.email_participants(d.name)["via"] == "draft" and opened[0].startswith("mailto:")
    a, d, opened, _ = _no_guests(tmp_path / "imp", monkeypatch, source="import")
    assert a.email_participants(d.name)["via"] == "draft"


def test_session_rows_carry_people_and_app_for_the_meeting_page(tmp_path):
    from ecoscribe import sessions as S
    d = S.create("Weekly planning", "en", "meeting", tmp_path)
    S.write_meta(d, app="msteams", calendar={"title": "Weekly planning", "attendees": ["Ana Ruiz", "Bo Lind"]})
    row = Api._row(S.read_meta(d) | {"dir": str(d)})
    assert row["people"] == ["Ana Ruiz", "Bo Lind"] and row["app"] == "msteams"


def test_claude_switches_round_trip_with_their_phrase_list(api):  # dictado-bd6
    v = api.get_settings()
    assert v["values"]["self_corrections"] is False and v["values"]["command_mode"] is False
    rows = {r["what"]: r for r in v["correction_list"]}
    assert '"scratch that"' in rows["Drops the sentence before it"]["en"]
    assert '"no wait"' in rows["Claude applies the correction"]["en"] and rows["Claude applies the correction"]["el"]
    assert api.save_settings({"self_corrections": True, "command_mode": True})["ok"]
    c = config.load(api._config_path)
    assert c.text.self_corrections is True and c.text.command_mode is True


@pytest.mark.skipif(sys.platform == "darwin", reason="Windows key names")
def test_command_mode_keys_are_picked_and_saved(api):  # dictado-a1d
    v = api.get_settings()["values"]
    assert v["command_key"] == "e" and v["command_key_label"] == "Right Ctrl + E"
    assert api.check_command_key("rctrl+k", "rctrl") == {"ok": True, "value": "k", "label": "Right Ctrl + K"}
    assert api.check_command_key("ctrl+shift+e", "f13")["label"] == "Ctrl+Shift+E"
    assert not api.check_command_key("rctrl+l", "rctrl")["ok"] and not api.check_command_key("e", "ctrl+l")["ok"]
    assert api.save_settings({"command_key": "ctrl+shift+e"})["ok"]
    assert config.load(api._config_path).text.command_key == "ctrl+shift+e"
    assert api.get_settings()["values"]["command_key_label"] == "Ctrl+Shift+E"
    assert api.save_settings({"hotkey": "f13", "command_key": "f13+k"})["ok"]  # checked against the new dictation key
    assert config.load(api._config_path).text.command_key == "k"
    assert not api.save_settings({"command_key": "r"})["ok"]


def test_an_open_window_takes_the_page_it_was_asked_for_once(tmp_path, monkeypatch):  # dictado-1b7
    from ecoscribe import ipc, paths
    monkeypatch.setattr(paths, "data_dir", lambda: tmp_path)
    api = Api(data_dir=tmp_path)
    assert api.take_page() is None
    ipc.ask_page("ajustes/claude")
    assert api.take_page() == "ajustes/claude"
    assert api.take_page() is None  # once


def test_the_window_remembers_its_page_for_an_install_to_reopen_it_on(tmp_path):  # dictado-uwga
    from ecoscribe import window
    api = Api(data_dir=tmp_path)
    f = tmp_path / window.WINDOW_PAGE
    assert api.remember_page("reuniones/2026-01-05_0900_weekly-planning") is True
    assert f.read_text(encoding="utf-8") == "reuniones/2026-01-05_0900_weekly-planning\n"
    assert api.remember_page("ajustes") is True
    assert f.read_text(encoding="utf-8") == "ajustes\n"
    for bad in ("", "ajustes\n--quiet", "-x", "x" * 300, None, 3):  # one plain line install.sh can pass as --page
        assert api.remember_page(bad) is False
    assert f.read_text(encoding="utf-8") == "ajustes\n"
    assert not list(tmp_path.glob("*.tmp"))


def test_lists_show_only_the_users_languages(tmp_path):
    """dictado-607: a built-in language nobody ticked (Swedish) stays out of the meeting list; a saved
    meeting language stays in it; voice commands carry their key for the window's help line."""
    from ecoscribe.window import Api
    api = Api(data_dir=tmp_path, config_path=tmp_path / "config.toml", signal_reload=lambda: True)
    s = api.get_settings()
    assert s["values"]["meet_lang"] == "en"
    assert [r["key"] for r in s["voice_command_list"]] == ["paragraph", "line", "enter", "tab", "undo"]
    assert api.save_settings({"meet_lang": "sv"})["ok"]  # chosen by hand (or an older config): kept selectable
    assert [o["value"] for o in api.get_settings()["options"]["meet_langs"]] == ["en", "sv", "en,sv", "auto"]
    assert api.save_settings({"meet_lang": "en", "extra_languages": ["es"], "languages": "en,es"})["ok"]
    assert [o["value"] for o in api.get_settings()["options"]["meet_langs"]] == ["en", "es", "en,es", "auto"]


def test_swedish_on_the_processor_offers_kb_whisper_small(api, monkeypatch):
    """dictado-4w7f.5: an extra, unticked row after the standard three; downloadable and deletable."""
    monkeypatch.setattr("ecoscribe.models.no_gpu", lambda w: "this computer has no NVIDIA graphics card")
    monkeypatch.setattr("ecoscribe.models.is_ready", lambda name, root=None: name == "small")
    monkeypatch.setattr("ecoscribe.models.disk_size", lambda name, root=None: 484_000_000)
    deleted = []
    monkeypatch.setattr("ecoscribe.models.delete", lambda name, root=None: deleted.append(name) or True)
    rows = api.setup_info("en,sv")["models"]
    assert [m["name"] for m in rows] == ["small", "large-v3-turbo", "Systran/faster-whisper-large-v3",
                                         "KBLab/kb-whisper-small"]
    assert (rows[-1]["required"], rows[-1]["checked"], rows[-1]["ready"]) == (False, False, False)
    assert [m["name"] for m in api.setup_info("en")["models"]][-1] != "KBLab/kb-whisper-small"
    api._config_path.parent.mkdir(parents=True, exist_ok=True)
    api._config_path.write_text('[whisper]\nlanguages = ["sv"]\n', encoding="utf-8")
    assert api.models_info()["models"][-1]["name"] == "KBLab/kb-whisper-small"
    assert api.delete_model("KBLab/kb-whisper-small") == {"ok": True} and deleted == ["KBLab/kb-whisper-small"]


def _sv_only(api):
    api._config_path.parent.mkdir(parents=True, exist_ok=True)
    api._config_path.write_text('[whisper]\nlanguages = ["sv"]\n', encoding="utf-8")


def test_kb_whisper_small_shows_in_use_when_it_dictates(api, monkeypatch):
    """dictado-4w7f.5 round 2: Swedish alone with KB-Whisper small downloaded: that row is the one in use."""
    monkeypatch.setattr("ecoscribe.models.no_gpu", lambda w: "this computer has no NVIDIA graphics card")
    monkeypatch.setattr("ecoscribe.models.is_ready", lambda name, root=None: name in ("small", "KBLab/kb-whisper-small"))
    monkeypatch.setattr("ecoscribe.models.disk_size", lambda name, root=None: 484_000_000)
    _sv_only(api)
    used = {m["name"]: m["required"] for m in api.models_info()["models"]}
    assert used["KBLab/kb-whisper-small"] is True and used["small"] is False
    api._config_path.write_text('[whisper]\nlanguages = ["en", "sv"]\n', encoding="utf-8")
    used = {m["name"]: m["required"] for m in api.models_info()["models"]}
    assert used["small"] is True and used["KBLab/kb-whisper-small"] is False  # it can't write English: not used


def test_kb_whisper_small_download_and_delete_reload_dictation(api, monkeypatch):
    """Used once downloaded, back to the standard one once deleted: the app reloads its engine at once."""
    import time
    ready = {"small"}
    monkeypatch.setattr("ecoscribe.models.no_gpu", lambda w: "this computer has no NVIDIA graphics card")
    monkeypatch.setattr("ecoscribe.models.is_ready", lambda name, root=None: name in ready)
    monkeypatch.setattr("ecoscribe.models.prepare", lambda name, progress=None: ready.add(name))
    monkeypatch.setattr("ecoscribe.models.delete", lambda name, root=None: ready.discard(name) or True)
    _sv_only(api)
    api.setup_models_start(["KBLab/kb-whisper-small"])
    for _ in range(200):
        if not api.setup_models_progress()["running"]:
            break
        time.sleep(0.01)
    assert "KBLab/kb-whisper-small" in ready and api._signals == [1]
    assert api.delete_model("KBLab/kb-whisper-small") == {"ok": True} and api._signals == [1, 1]
    api._config_path.write_text('[whisper]\nlanguages = ["en", "sv"]\n', encoding="utf-8")
    api.setup_models_start(["KBLab/kb-whisper-small"])
    for _ in range(200):
        if not api.setup_models_progress()["running"]:
            break
        time.sleep(0.01)
    assert api._signals == [1, 1]  # English ticked too: dictation keeps the standard one, nothing to reload


def test_never_record_lists_round_trip(api, tmp_path):
    """Settings > Meetings > Never record (dictado-p49p.3): apps and title words saved to [meetings] and read back,
    trimmed, without blanks or repeats."""
    s = api.get_settings()
    assert s["values"]["not_call_apps"] == [] and s["values"]["not_calls"] == []
    assert {"value": "signal", "label": "Signal"} in s["options"]["call_apps"]
    r = api.save_settings({"not_call_apps": ["Signal", " whatsapp ", "signal", ""],
                           "not_calls": ["Practice  page", "practice page", " "]})
    assert r["ok"]
    from ecoscribe import config
    c = config.load(tmp_path / "cfg" / "config.toml")
    assert c.meetings.not_call_apps == ["signal", "whatsapp"] and c.meetings.not_calls == ["Practice page"]
    assert api.get_settings()["values"]["not_call_apps"] == ["signal", "whatsapp"]
    assert not api.save_settings({"not_calls": "Practice"})["ok"]  # a list or nothing


def test_never_record_apps_are_ones_the_detector_knows():
    from ecoscribe import detect, window
    assert all(detect.is_call_app(a) for a in window.CALL_APP_LABELS if a != "facetime")  # FaceTime: the Mac only
    assert "facetime" in detect.CALL_APPS or sys.platform != "darwin"


def test_a_failed_dictation_is_listed_while_its_recording_is_kept(api):
    """dictado-las5: a line without text, there only for its Retry, and counted nowhere."""
    write_history(api, [{"ts": "2026-10-05T10:00:00", "text": "invented words here", "id": "a"},
                        {"ts": "2026-10-05T10:01:00", "text": "", "failed": True, "id": "b", "pasted": False}])
    assert [r["id"] for r in api.get_history()["items"]] == ["a"]  # no recording: nothing to retry
    (api._data_dir / "recent").mkdir()
    (api._data_dir / "recent" / "b.wav").write_bytes(b"RIFF")
    h = api.get_history()
    assert [(r["id"], r["audio"]) for r in h["items"]] == [("b", True), ("a", False)]
    assert h["stats"]["total"] == 1 and h["stats"]["total_words"] == 3
    assert [r["id"] for r in api.get_history(query="invented")["items"]] == ["a"]
    assert len(api._history_rows()) == 1  # Insights


def _meet(api):
    s = api.get_settings()
    return s["values"]["meet_langs"], [o["value"] for o in s["options"]["meet_langs"]]


def test_swedish_for_meetings_only_survives_a_save_and_a_restart(tmp_path):
    """dictado-f9wr: English-only dictation, Swedish added for meetings; dictation stays on turbo."""
    from ecoscribe import config
    from ecoscribe.engine import dictation_model
    from ecoscribe.window import Api
    cfg = tmp_path / "config.toml"
    api = Api(data_dir=tmp_path, config_path=cfg, signal_reload=lambda: True)
    assert _meet(api) == (["en"], ["en", "auto"])
    assert api.save_settings({"meet_langs": ["en", "sv"]}, True)["ok"]
    assert api.save_settings({"extra_languages": [], "languages": "en"}, True)["ok"]  # the save that dropped it before
    again = Api(data_dir=tmp_path, config_path=cfg, signal_reload=lambda: True)  # a restart reads the file
    assert _meet(again) == (["en", "sv"], ["en", "sv", "en,sv", "auto"])
    c = config.load(cfg)
    assert c.whisper.languages == ["en"] and c.whisper.extra_languages == []
    assert dictation_model(c.whisper)[0] == "large-v3-turbo"


def test_dictation_languages_never_change_a_saved_meeting_list(tmp_path):
    from ecoscribe import config
    from ecoscribe.window import Api, save_dictation_languages
    cfg = tmp_path / "config.toml"
    api = Api(data_dir=tmp_path, config_path=cfg, signal_reload=lambda: True)
    assert api.save_settings({"meet_langs": ["en", "sv", "el"], "meet_lang": "el"}, True)["ok"]
    assert api.save_settings({"extra_languages": ["es", "de"], "languages": "en,es,de"}, True)["ok"]
    assert _meet(api)[0] == ["en", "sv", "el"]
    assert api.save_settings({"extra_languages": ["de"], "languages": "de"})["ok"]  # setup's save too
    save_dictation_languages(cfg, "en")  # and the tray's
    c = config.load(cfg)
    assert _meet(api)[0] == ["en", "sv", "el"] and c.meetings.default_lang == "el"
    assert api.save_settings({"meet_langs": ["en", "sv"]}, True)["ok"]  # the default's language removed
    c = config.load(cfg)
    assert c.meetings.default_lang == "en" and c.whisper.languages == ["en"]
    assert not api.save_settings({"meet_langs": []}, True)["ok"] and not api.save_settings({"meet_langs": ["xx"]}, True)["ok"]
    assert _meet(api)[0] == ["en", "sv"]


def test_a_settings_save_stores_the_list_the_page_showed(tmp_path):
    """dictado-f9wr: never saved, the list follows the dictation languages; any save from the Settings page keeps
    what the page showed. Setup's save names no meeting list, so it stays unset there."""
    from ecoscribe import config
    from ecoscribe.window import Api
    cfg = tmp_path / "config.toml"
    api = Api(data_dir=tmp_path, config_path=cfg, signal_reload=lambda: True)
    assert api.save_settings({"extra_languages": ["es"], "languages": "en,es"})["ok"]  # setup
    assert config.load(cfg).meetings.languages == [] and _meet(api)[0] == ["en", "es"]
    assert api.save_settings({"extra_languages": [], "languages": "en"}, True)["ok"]  # Settings: Spanish off for dictation
    assert _meet(api)[0] == ["en", "es"] and config.load(cfg).whisper.languages == ["en"]


@pytest.mark.parametrize("from_settings", [True, False])
def test_swedish_put_in_the_file_by_hand_stays_a_meeting_language(tmp_path, from_settings):
    """dictado-f9wr: a save drops a built-in language from extra_languages; the meeting list keeps it."""
    from ecoscribe import config
    from ecoscribe.window import Api
    cfg = tmp_path / "config.toml"
    cfg.write_text('[whisper]\nlanguages = ["en"]\nextra_languages = ["sv"]\n', encoding="utf-8")
    api = Api(data_dir=tmp_path, config_path=cfg, signal_reload=lambda: True)
    assert _meet(api)[0] == ["en", "sv"]
    assert api.save_settings({"extra_languages": ["sv", "es"], "languages": "en,es"}, from_settings)["ok"]
    c = config.load(cfg)
    assert c.whisper.extra_languages == ["es"] and c.meetings.languages == ["en", "sv"]
    assert _meet(api)[0] == ["en", "sv"]


# ---------- dictado-8db4: keep times and voices, the window's side ----------
class Kept:
    """The window's API over invented meetings in a temporary folder, and the background app's sweeper beside it."""

    def __init__(self, tmp_path):
        from datetime import datetime

        from ecoscribe import keep
        self.data, self.root, self.cfg = tmp_path / "data", tmp_path / "calls", tmp_path / "cfg" / "config.toml"
        self.data.mkdir()
        self.restarts = []
        c = config.Config()
        c.transcribe.root = str(self.root)
        tomlw.save(c, self.cfg)
        self.api = Api(data_dir=self.data, config_path=self.cfg, startup_mod=FakeStartup(), list_mic_names=lambda: [],
                       signal_reload=lambda: self.restarts.append(1) or True)
        self.now, self.t = datetime.now(), [time.time()]
        self.sweeper = keep.Sweeper(self.data, self.cfg, self.root, clock=lambda: self.t[0])

    def meeting(self, title, days, **meta):
        from datetime import timedelta

        from ecoscribe import sessions
        d = sessions.create(title, "en", "meeting", self.root, now=self.now - timedelta(days=days))
        (d / "audio" / "mix.flac").write_bytes(b"x" * 50)
        (d / "transcript.json").write_text(json.dumps({"segments": [{"t0": 0, "t1": 1, "text": "invented", "speaker": "Speaker 1"}]}))
        sessions.write_meta(d, **{"status": "done", "app": "signal", **meta})
        return d

    def save(self, yes=None, **values):
        return self.api.save_settings({**values, **({"keep_ok": yes} if yes else {})}, True)

    def agree(self, **values):
        return self.save(yes=self.save(**values)["keep"]["yes"], **values)

    def days(self):
        m = config.load(self.cfg).meetings
        return m.keep_audio_days, m.keep_transcripts_days

    def sweep(self):
        n = self.sweeper.runs
        self.t[0] += 3601
        while self.sweeper.runs == n:
            self.sweeper.tick()
        return self.sweeper.last

    def files(self):
        return sorted(str(p) for p in self.root.rglob("*") if p.is_file())


@pytest.fixture
def kept(tmp_path):
    return Kept(tmp_path)


def test_a_first_keep_time_is_refused_with_its_list_and_nothing_saved(kept):
    kept.meeting("Old", 20)
    was, text = kept.files(), kept.cfg.read_text()
    r = kept.save(keep_audio_days="14", my_name="Ana")
    assert r["ok"] is False and r["needs_keep_ok"] and r["keep"]["asks"] == ["audio"]
    assert [x["title"] for x in r["keep"]["audio"]] == ["Old"] and r["keep"]["transcripts"] == []
    assert kept.cfg.read_text() == text and kept.restarts == [] and not (kept.data / "keep.json").exists()
    kept.sweep()
    assert kept.files() == was


def test_the_yes_must_be_for_these_days_and_this_folder(kept):
    yes = kept.save(keep_audio_days="14")["keep"]["yes"]
    text = kept.cfg.read_text()
    for wrong in ({**yes, "audio": 7}, {**yes, "audio": 30}, {**yes, "audio": "14"}, {"audio": 14}, {**yes, "folder": "/elsewhere"},
                  {"transcripts": 14, "folder": yes["folder"]}, True, "yes"):
        assert kept.save(yes=wrong, keep_audio_days="14")["needs_keep_ok"], wrong
    assert kept.cfg.read_text() == text and not (kept.data / "keep.json").exists()
    assert kept.save(yes=yes, keep_audio_days="14") == {"ok": True, "restarting": False} and kept.days() == (14, 0)


def test_the_yes_lets_the_background_app_delete_and_the_window_never_does(kept):
    old, new = kept.meeting("Old", 20), kept.meeting("New", 3)
    was = kept.files()
    assert kept.agree(keep_audio_days="14")["ok"]
    kept.api.get_settings(), kept.api.keep_preview("14", "0"), kept.api.list_sessions(), kept.api.get_session(old.name)
    assert kept.files() == was
    assert kept.sweep()["audio"] == 1
    assert not (old / "audio" / "mix.flac").exists() and (new / "audio" / "mix.flac").exists()


def test_a_shorter_time_asks_and_a_longer_one_does_not(kept):
    assert kept.agree(keep_audio_days="30")["ok"]
    assert kept.save(keep_audio_days="14")["needs_keep_ok"] and kept.days() == (30, 0)
    assert kept.agree(keep_audio_days="14")["ok"]
    assert kept.save(keep_audio_days="30")["ok"] and kept.days() == (30, 0)
    kept.meeting("Old", 40)
    assert kept.sweep()["audio"] == 1  # and it goes on by itself
    assert kept.save(keep_audio_days="14")["needs_keep_ok"]  # 30 back to 14 asks again


def test_forever_stops_it_and_turning_it_on_again_asks_again(kept):
    kept.agree(keep_audio_days="14")
    assert kept.save(keep_audio_days="0")["ok"] and kept.days() == (0, 0)
    kept.meeting("Old", 40)
    assert kept.sweep()["audio"] == 0
    assert kept.save(keep_audio_days="14")["needs_keep_ok"] and kept.save(keep_audio_days="90")["needs_keep_ok"]


def test_from_days_typed_by_hand_any_number_asks(kept):
    c = config.load(kept.cfg)
    c.meetings.keep_audio_days = 20
    tomlw.save(c, kept.cfg)
    s = kept.api.get_settings()
    assert s["keep_pending"] == ["audio"] and s["values"]["keep_audio_days"] == "20"
    assert {"value": "20", "label": "20 days"} in s["options"]["keep_times"]["keep_audio_days"]
    for days in ("30", "14", "365"):
        assert kept.save(keep_audio_days=days)["needs_keep_ok"]
    got = kept.api.keep_preview("20", "0")  # the line's button: the list for the days that are there
    assert got["asks"] == ["audio"]
    assert kept.save(yes=got["yes"], keep_audio_days="20")["ok"] and kept.api.get_settings()["keep_pending"] == []


def test_nothing_old_enough_still_asks_once(kept):
    kept.meeting("New", 1)
    r = kept.save(keep_audio_days="14")
    assert r["needs_keep_ok"] and r["keep"]["audio"] == []
    assert kept.save(yes=r["keep"]["yes"], keep_audio_days="14")["ok"]
    assert kept.save(keep_audio_days="14")["ok"]  # saved again: not a change, no question


def test_another_setting_neither_asks_nor_changes_a_keep_time(kept):
    c = config.load(kept.cfg)
    c.meetings.keep_audio_days = 20  # typed by hand, no yes
    tomlw.save(c, kept.cfg)
    assert kept.save(my_name="Ana")["ok"] and kept.days() == (20, 0)
    assert kept.api.save_settings({"mic": "", "hotkey": "f13"})["ok"] and kept.days() == (20, 0)  # setup's saves
    assert not (kept.data / "keep.json").exists()
    kept.save(keep_audio_days="0")
    kept.agree(keep_audio_days="14")
    was = (kept.data / "keep.json").read_text()
    assert kept.save(sounds=False)["ok"] and kept.api.save_settings({"languages": "en"})["ok"]
    assert kept.days() == (14, 0) and (kept.data / "keep.json").read_text() == was


def test_a_save_refused_for_another_reason_stores_no_yes(kept):
    yes = kept.save(keep_audio_days="14")["keep"]["yes"]
    r = kept.save(yes=yes, keep_audio_days="14", hotkey="ralt")
    assert not r["ok"] and "needs_keep_ok" not in r
    r = kept.save(yes=yes, keep_audio_days="14", meet_mode="nonsense")
    assert not r["ok"] and not (kept.data / "keep.json").exists() and kept.days() == (0, 0)


@pytest.mark.parametrize("bad", ["-1", "13", "abc", "14.5", None, True, [14], "99999999999"])
def test_a_keep_time_the_picker_does_not_have_is_refused(kept, bad):
    r = kept.save(keep_audio_days=bad)
    assert not r["ok"] and "needs_keep_ok" not in r and kept.days() == (0, 0)
    assert not kept.api.keep_preview(bad, "0")["ok"]


def test_both_keep_times_in_one_list(kept):
    kept.meeting("Oldest", 400)
    kept.meeting("Old", 20)
    r = kept.save(keep_audio_days="14", keep_transcripts_days="365")["keep"]
    assert r["asks"] == ["audio", "transcripts"]
    assert [x["title"] for x in r["transcripts"]] == ["Oldest"] and [x["title"] for x in r["audio"]] == ["Old"]
    assert r["audio"][0]["bytes"] == 50 and r["transcripts"][0]["bytes"] > 50
    kept.save(yes={**r["yes"], "transcripts": 180}, keep_audio_days="14", keep_transcripts_days="365")
    assert kept.days() == (0, 0)  # one of the two isn't agreed to: neither is saved
    assert kept.save(yes=r["yes"], keep_audio_days="14", keep_transcripts_days="365")["ok"]
    assert kept.api.keep_preview("7", "365")["asks"] == ["audio"]
    assert [x["title"] for x in kept.api.keep_preview("7", "365")["audio"]] == ["Old"]  # Oldest goes whole anyway


def test_the_list_leaves_out_what_is_in_use(kept):
    d = {n: kept.meeting(n, 40) for n in ("meeting", "job", "next_meeting", "queue", "later", "idle")}
    (kept.data / "meetings.json").write_text(json.dumps(
        {**{k: {"dir": str(d[k])} for k in ("meeting", "job", "next_meeting")}, "queue": [str(d["queue"])],
         "later": [str(d["later"])]}))
    assert [x["title"] for x in kept.save(keep_audio_days="14")["keep"]["audio"]] == ["idle"]


def test_a_yes_left_over_is_forgotten_when_settings_opens_at_forever(kept):
    kept.agree(keep_audio_days="14")
    text = kept.cfg.read_text()
    kept.cfg.write_text(text.replace("keep_audio_days = 14", "keep_audio_days = 0"))
    kept.api.get_settings()
    kept.cfg.write_text(text)
    assert kept.api.get_settings()["keep_pending"] == ["audio"]


def test_the_two_app_lists_are_apart(kept):
    assert kept.save(no_voice_apps=["Signal", "msteams", "signal"]) == {"ok": True, "restarting": False}
    v = kept.api.get_settings()["values"]
    assert v["no_voice_apps"] == ["signal", "teams"] and v["not_call_apps"] == []
    kept.save(not_call_apps=["slack"])
    v = kept.api.get_settings()["values"]
    assert v["no_voice_apps"] == ["signal", "teams"] and v["not_call_apps"] == ["slack"]
    assert not kept.save(no_voice_apps="signal")["ok"]


def test_the_meetings_own_voice_switch(kept):
    from ecoscribe import sessions
    d = kept.meeting("Call", 1)
    page = lambda: kept.api.get_session(d.name)["session"]  # noqa: E731
    assert page()["voices_off"] is None
    assert kept.api.set_session_voices(d.name, False) == {"ok": True, "voices_off": "meeting"}
    assert page()["voices_off"] == "meeting" and kept.api.get_live(d.name)["session"]["voices_off"] == "meeting"
    assert kept.api.set_session_voices(d.name, True)["voices_off"] is None and page()["voices_off"] is None
    kept.save(no_voice_apps=["signal"])
    assert page()["voices_off"] == "app" and not kept.api.set_session_voices(d.name, True)["ok"]
    kept.save(voice_memory=False)
    assert page()["voices_off"] == "all" and not kept.api.set_session_voices(d.name, False)["ok"]
    assert sessions.read_meta(d)["voice_memory"] is True


def test_the_page_knows_the_audio_from_the_files(kept):
    d = kept.meeting("Old", 20)
    page = lambda: kept.api.get_session(d.name)["session"]  # noqa: E731
    assert page()["audio"] is True and page()["audio_removed"] is None
    kept.agree(keep_audio_days="14")
    kept.sweep()
    assert page()["audio"] is False and page()["audio_removed"][:4].isdigit()
    other = kept.meeting("No audio", 1)
    (other / "audio" / "mix.flac").unlink()
    got = kept.api.get_session(other.name)["session"]
    assert got["audio"] is False and got["audio_removed"] is None  # gone for another reason: nothing to say
    from ecoscribe import sessions
    sessions.write_meta(d, status="failed")
    assert page()["audio_removed"] is None
