import sys

import pytest

from ecoscribe import config

MAC = config.MAC
DEF_KEY, DEF_VK = ("rcmd", 54) if MAC else ("rctrl", 0xA3)
DEF_MIC, DEF_HOST = "", ("Core Audio" if MAC else "PipeWire" if sys.platform.startswith("linux") else "MME")


def test_defaults():
    c = config.load(None)
    assert c.hotkey.key == DEF_KEY
    assert c.hotkey.vk == DEF_VK
    assert c.audio.device == DEF_MIC
    assert c.audio.host == DEF_HOST
    assert c.whisper.model == "large-v3-turbo"
    assert c.whisper.languages == ["en"]
    assert c.limits.max_record_s == 600.0


def test_toml_overrides_merge(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text('[audio]\ndevice = "Blue Yeti"\n[whisper]\nlanguages = ["es"]\n', encoding="utf-8")
    c = config.load(p)
    assert c.audio.device == "Blue Yeti"
    assert c.audio.host == DEF_HOST
    assert c.whisper.languages == ["es"]
    assert c.whisper.model == "large-v3-turbo"


def test_unknown_key_ignored(tmp_path, caplog):
    p = tmp_path / "config.toml"
    p.write_text('[audio]\nbogus = 1\n[nope]\nx = 2\n', encoding="utf-8")
    c = config.load(p)
    assert c.audio.device == DEF_MIC
    assert "bogus" in caplog.text


def test_ralt_forbidden(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text('[hotkey]\nkey = "ralt"\n', encoding="utf-8")
    with pytest.raises(ValueError):
        config.load(p)


def test_missing_file_gives_defaults(tmp_path):
    assert config.load(tmp_path / "absent.toml").hotkey.key == DEF_KEY


def test_meetings_defaults_and_round_trip(tmp_path):
    from ecoscribe import tomlw
    c = config.load(None)
    assert (c.meetings.mode, c.meetings.grace_s, c.meetings.silence_stop_s, c.meetings.default_lang) == \
        ("prompt", 10, 180, "en")  # English by default (dictado-607)
    c.meetings.mode, c.meetings.default_lang = "auto", "sv"
    p = tmp_path / "c.toml"
    tomlw.save(c, p)
    back = config.load(p)
    assert back.meetings.mode == "auto" and back.meetings.default_lang == "sv"


def test_a_saved_old_call_end_wait_moves_to_10_s(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text("[meetings]\ngrace_s = 20\n", encoding="utf-8")
    assert config.load(p).meetings.grace_s == 10  # the old default, written by every Settings save
    p.write_text("[meetings]\ngrace_s = 30\n", encoding="utf-8")
    assert config.load(p).meetings.grace_s == 30  # a value the user chose stays


def test_auto_tags_are_off_by_default_and_for_an_existing_config(tmp_path):
    """dictado-ng5i.1: auto tags are opt-in. A new install and a config saved before the switch existed read off."""
    assert config.load(None).meetings.auto_tags is False
    p = tmp_path / "c.toml"
    p.write_text('[meetings]\nmode = "prompt"\nspeakers = true\n', encoding="utf-8")
    assert config.load(p).meetings.auto_tags is False


def test_auto_tags_switch_saves_from_settings_and_survives_a_reload(tmp_path):
    from ecoscribe.window import Api
    p = tmp_path / "config.toml"
    api = Api(data_dir=tmp_path / "data", config_path=p, signal_reload=lambda: True)
    assert api.get_settings()["values"]["auto_tags"] is False
    assert api.save_settings({"auto_tags": True})["ok"]
    assert config.load(p).meetings.auto_tags is True
    assert Api(data_dir=tmp_path / "data", config_path=p, signal_reload=lambda: True).get_settings()["values"]["auto_tags"] is True
    assert api.save_settings({"auto_tags": False})["ok"]
    assert config.load(p).meetings.auto_tags is False


# ---------- dictado-p49p.5: Never for <App> adds the app to [meetings] not_call_apps ----------
def _saved(path, **meetings):
    from ecoscribe import tomlw
    c = config.Config()
    c.meetings.mode = "auto"
    c.meetings.default_lang = "sv"
    c.text.vocabulary = ["Ecoscribe"]
    for k, v in meetings.items():
        setattr(c.meetings, k, v)
    tomlw.save(c, path)
    return c


def test_add_never_app_writes_the_settings_list_once(tmp_path):
    import tomllib
    p = tmp_path / "config.toml"
    _saved(p, not_call_apps=["whatsapp"])
    before = tomllib.loads(p.read_text(encoding="utf-8"))
    assert config.add_never_app(p, "Signal") == ["whatsapp", "signal"]
    assert config.add_never_app(p, "signal") == ["whatsapp", "signal"]  # a second press adds nothing
    assert config.add_never_app(p, "signaldesktop") == ["whatsapp", "signal"]  # already matched, as the detector does
    assert config.add_never_app(p, "  ") == ["whatsapp", "signal"]  # a blank is ignored
    after = tomllib.loads(p.read_text(encoding="utf-8"))
    assert after["meetings"].pop("not_call_apps") == ["whatsapp", "signal"]
    before["meetings"].pop("not_call_apps")
    assert after == before  # every other setting as it was
    assert config.load(p).meetings.not_call_apps == ["whatsapp", "signal"]


def test_add_never_app_to_a_missing_file_starts_one(tmp_path):
    p = tmp_path / "sub" / "config.toml"
    assert config.add_never_app(p, "slack") == ["slack"]
    assert config.load(p).meetings.not_call_apps == ["slack"]


def test_add_never_app_that_cannot_write_logs_and_returns_none(tmp_path, caplog):
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    with caplog.at_level("ERROR"):
        assert config.add_never_app(blocker / "config.toml", "signal") is None  # its folder is a file
    assert any("never" in r.getMessage() for r in caplog.records)


def test_settings_and_the_never_button_write_the_same_form():
    from ecoscribe import window
    raw = ["Signal", " whatsapp ", "signal", "", "Zoom  Video"]
    assert window._word_list(raw, lower=True) == config.word_list(raw, lower=True) == ["signal", "whatsapp", "zoom video"]


def test_never_apps_have_one_name_each(tmp_path):
    """dictado-p49p.7: the Mac's start box and pill save Teams by the detector's name ('msteams'); the list keeps
    the one name Settings shows ('teams'), on save and when an older config is read."""
    p = tmp_path / "config.toml"
    assert config.add_never_app(p, "msteams") == ["teams"]
    assert config.add_never_app(p, "ms-teams") == ["teams"]  # the same app: nothing added
    _saved(p, not_call_apps=["msteams", "signal", "MS-Teams"])
    assert config.load(p).meetings.not_call_apps == ["teams", "signal"]
    assert config.app_list(["msteams", " Signal "]) == ["teams", "signal"]


def test_settings_save_keeps_one_name_per_app():
    from ecoscribe import window
    assert window._app_list(["msteams", "teams", "Zoom"]) == ["teams", "zoom"]


# ---------- dictado-8db4: keep times, and the apps whose voices aren't remembered ----------
def test_keep_times_are_forever_for_a_new_and_an_older_config(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text('[meetings]\nmode = "prompt"\n', encoding="utf-8")
    for c in (config.load(None), config.load(p)):
        assert (c.meetings.keep_audio_days, c.meetings.keep_transcripts_days, c.meetings.no_voice_apps) == (0, 0, [])


@pytest.mark.parametrize("raw", ['"14"', "true", "14.5", "-3", "0", "99999999999", '[14]', "14.0"])
def test_a_keep_time_that_is_not_a_number_of_days_is_forever(tmp_path, raw):
    p = tmp_path / "c.toml"
    p.write_text(f"[meetings]\nkeep_audio_days = {raw}\nkeep_transcripts_days = {raw}\n", encoding="utf-8")
    m = config.load(p).meetings
    assert m.keep_audio_days == 0 and m.keep_transcripts_days == 0


def test_keep_times_and_the_no_voice_list_round_trip(tmp_path):
    p = tmp_path / "c.toml"
    _saved(p, keep_audio_days=14, keep_transcripts_days=365, no_voice_apps=["msteams", " Signal ", "teams"])
    m = config.load(p).meetings
    assert (m.keep_audio_days, m.keep_transcripts_days, m.no_voice_apps) == (14, 365, ["teams", "signal"])


def test_the_never_button_leaves_the_no_voice_list(tmp_path):
    p = tmp_path / "c.toml"
    _saved(p, no_voice_apps=["slack"])
    config.add_never_app(p, "signal")
    m = config.load(p).meetings
    assert m.not_call_apps == ["signal"] and m.no_voice_apps == ["slack"]
