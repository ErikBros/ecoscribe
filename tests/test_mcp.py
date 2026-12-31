"""Local MCP server (t0u.31): `Ecoscribe.exe --mcp` lets the Claude app read the meetings.
Read-only, stdio, newline-delimited JSON-RPC; nothing leaves the PC except what Claude asks for."""
import io
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from ecoscribe import mcp_server, sessions

_windows_layout = pytest.mark.skipif(sys.platform != "win32",
                                     reason="Claude's Windows folders; macOS: test_mac_claude_config, Linux: test_linux_platform")

SEGS = [{"t0": 1.0, "t1": 3.0, "text": "Vi flyttar releasen till fredag.", "speaker": "Speaker 1"},
        {"t0": 4.0, "t1": 6.0, "text": "Okej, jag fixar budgeten.", "speaker": "Me"}]


def make(root, title, day, segs=SEGS, app="signal", status="done", **meta):
    d = sessions.create(title, "sv", "meeting", root, now=datetime(2026, 10, day, 14, 0))
    sessions.write_meta(d, status=status, duration_s=125.0, app=app, **meta)
    if segs is not None:
        (d / "transcript.json").write_text(json.dumps({"segments": segs}), encoding="utf-8")
    return d


def rpc(root, *msgs):
    inp = io.BytesIO("".join(json.dumps(m) + "\n" for m in msgs).encode())
    out = io.BytesIO()
    mcp_server.serve(inp, out, root)
    return [json.loads(l) for l in out.getvalue().decode().splitlines()]


def call(root, tool, **args):
    r = rpc(root, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": args}})
    assert r[0]["id"] == 1 and "result" in r[0], r
    return r[0]["result"]


def _when(d) -> str:
    """A session folder's date and time, as the debrief names the call."""
    return f"{d.name[:10]} {d.name[11:13]}:{d.name[13:15]}"


def body(answer) -> str:
    """What a tool answer (or its text) holds: the part between its data marks, or all of it when it has none."""
    text = answer if isinstance(answer, str) else answer["content"][0]["text"]
    m = re.search(r"^<<<DATA (\w+)>>>\n(.*)\n<<<END DATA \1>>>$", text, re.S | re.M)
    return m.group(2) if m else text


def test_handshake_and_tool_list(tmp_path):
    r = rpc(tmp_path, {"jsonrpc": "2.0", "id": 0, "method": "initialize",
                       "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 2, "method": "ping"},
            {"jsonrpc": "2.0", "id": 3, "method": "resources/list"})
    assert len(r) == 4  # the notification gets no answer
    assert r[0]["result"]["protocolVersion"] == "2025-06-18" and r[0]["result"]["serverInfo"]["name"] == "ecoscribe"
    names = {t["name"] for t in r[1]["result"]["tools"]}
    assert names == {"list_meetings", "read_meeting", "search_meetings", "calls_with_person"}
    assert all(t["annotations"]["readOnlyHint"] for t in r[1]["result"]["tools"])
    assert r[2]["result"] == {}
    assert r[3]["error"]["code"] == -32601


def test_list_newest_first_with_a_filter(tmp_path):
    make(tmp_path, "Planering", 3)
    make(tmp_path, "Retro", 5, app="msteams")
    make(tmp_path, "prueba e2e", 6)  # Ecoscribe's own tests stay out
    text = call(tmp_path, "list_meetings")["content"][0]["text"]
    rows = json.loads(body(text))
    assert [x["title"] for x in rows] == ["Retro", "Planering"]
    assert rows[0]["app"] == "msteams" and rows[0]["duration"] == "2:05" and rows[0]["id"].startswith("2026-10-05")
    assert [x["title"] for x in json.loads(body(call(tmp_path, "list_meetings", query="plan")))] == ["Planering"]
    assert len(json.loads(body(call(tmp_path, "list_meetings", since="2026-10-04")))) == 1


def test_read_meeting_has_names_and_notes(tmp_path):
    d = make(tmp_path, "Retro", 5, speaker_names={"Speaker 1": "Ana"})
    (d / "notes.md").write_text("- ask Tom", encoding="utf-8")
    text = call(tmp_path, "read_meeting", id=d.name)["content"][0]["text"]
    assert "App: signal" in text and "My notes:\n- ask Tom" in text and "Ana" in text and "releasen" in text


def test_read_a_live_meeting_and_unknown_ids(tmp_path):
    d = make(tmp_path, "Live", 5, segs=None, status="recording")
    (d / "live.jsonl").write_text(json.dumps(SEGS[0]) + "\n", encoding="utf-8")
    assert "releasen" in call(tmp_path, "read_meeting", id=d.name)["content"][0]["text"]
    bad = call(tmp_path, "read_meeting", id="..\\..\\Windows")
    assert bad["isError"] is True


def test_search_finds_lines_with_time_and_speaker(tmp_path):
    make(tmp_path, "Retro", 5, speaker_names={"Speaker 1": "Ana"})
    make(tmp_path, "Planering", 3, segs=[{"t0": 0, "t1": 1, "text": "Inget om det.", "speaker": "Me"}])
    text = call(tmp_path, "search_meetings", text="RELEASEN")["content"][0]["text"]
    hits = json.loads(body(text))
    assert len(hits) == 1 and hits[0]["title"] == "Retro"
    assert hits[0]["hits"][0]["at"] == "00:00:01" and hits[0]["hits"][0]["speaker"] == "Ana"


def test_runs_as_a_real_process(tmp_path):
    """The way the Claude app starts it: a child process, JSON lines on stdin/stdout."""
    make(tmp_path, "Retro", 5)
    cfg = tmp_path / "config.toml"
    cfg.write_text(f'[transcribe]\nroot = "{tmp_path.as_posix()}"\n', encoding="utf-8")
    app_dir = Path(__file__).resolve().parent.parent
    msgs = [{"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "list_meetings", "arguments": {}}}]
    p = subprocess.run([sys.executable, "-m", "ecoscribe", "--mcp", "--config", str(cfg)], cwd=str(app_dir),
                       input="".join(json.dumps(m) + "\n" for m in msgs).encode(), capture_output=True, timeout=60,
                       env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    lines = [json.loads(l) for l in p.stdout.decode().splitlines()]
    assert [l["id"] for l in lines] == [0, 1], p.stderr.decode()[-500:]
    assert "Retro" in lines[1]["result"]["content"][0]["text"]


@_windows_layout
def test_connect_to_claude_desktop_keeps_the_rest(tmp_path):
    from ecoscribe import claude_link
    store = tmp_path / "local" / "Packages" / "Claude_pzs8sxrjxfjjc" / "LocalCache" / "Roaming" / "Claude"
    store.mkdir(parents=True)
    (store / "claude_desktop_config.json").write_text(json.dumps({"preferences": {"x": 1}, "mcpServers": {"other": {"command": "a"}}}))
    files = claude_link.config_files(tmp_path / "roaming", tmp_path / "local")
    assert files == [store / "claude_desktop_config.json"]  # the Store build only
    assert not claude_link.is_connected(files)
    claude_link.connect(files, claude_link.server_entry(r"C:\Apps\Ecoscribe.exe"))
    data = json.loads((store / "claude_desktop_config.json").read_text())
    assert data["preferences"] == {"x": 1} and data["mcpServers"]["other"] == {"command": "a"}
    assert data["mcpServers"]["ecoscribe"] == {"command": r"C:\Apps\Ecoscribe.exe", "args": ["--mcp"]}
    assert (store / "claude_desktop_config.json.bak").exists() and claude_link.is_connected(files)


@_windows_layout
def test_connect_without_any_claude_creates_the_classic_file(tmp_path):
    from ecoscribe import claude_link
    files = claude_link.config_files(tmp_path / "roaming", tmp_path / "local")
    assert files == [tmp_path / "roaming" / "Claude" / "claude_desktop_config.json"]
    claude_link.connect(files, claude_link.server_entry("D.exe"))
    assert claude_link.is_connected(files)


def test_old_dictado_entry_is_renamed(tmp_path):
    """dictado-c9u: the link from before the rename counts as connected and becomes `ecoscribe` at start."""
    from ecoscribe import claude_link
    old, other = tmp_path / "a" / "claude_desktop_config.json", tmp_path / "b" / "claude_desktop_config.json"
    for f, servers in ((old, {"dictado": {"command": "Dictado.exe", "args": ["--mcp"]}, "x": {"command": "x"}}),
                       (other, {"x": {"command": "x"}})):
        f.parent.mkdir()
        f.write_text(json.dumps({"mcpServers": servers}))
    assert claude_link.is_connected([old]) and not claude_link.is_connected([other])
    assert claude_link.relink_old([old, other], claude_link.server_entry("Ecoscribe.exe")) == [old]
    assert json.loads(old.read_text())["mcpServers"] == {"x": {"command": "x"},
                                                        "ecoscribe": {"command": "Ecoscribe.exe", "args": ["--mcp"]}}
    assert json.loads(other.read_text())["mcpServers"] == {"x": {"command": "x"}}  # never linked: untouched


def test_broken_config_is_never_overwritten(tmp_path):
    import pytest
    from ecoscribe import claude_link
    f = tmp_path / "Claude" / "claude_desktop_config.json"
    f.parent.mkdir()
    f.write_text("{not json")
    with pytest.raises(ValueError):
        claude_link.connect([f], claude_link.server_entry("D.exe"))
    assert f.read_text() == "{not json"


def test_window_api_connect(tmp_path, monkeypatch):
    from ecoscribe import claude_link
    from ecoscribe.window import Api
    f = tmp_path / "Claude" / "claude_desktop_config.json"
    monkeypatch.setattr(claude_link, "config_files", lambda *a: [f])
    api = Api(data_dir=tmp_path, config_path=tmp_path / "config.toml", signal_reload=lambda: True)
    assert api.claude_app()["connected"] is False
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert api.connect_claude_app()["ok"] and api.claude_app()["connected"] is True


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS")
def test_mac_claude_config(tmp_path):
    from ecoscribe import claude_link
    files = claude_link.config_files(tmp_path)
    assert files == [tmp_path / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"]
    files[0].parent.mkdir(parents=True)
    files[0].write_text(json.dumps({"mcpServers": {"other": {"command": "a"}}}))
    claude_link.connect(files, claude_link.server_entry("/Applications/Dictado.app/Contents/MacOS/Dictado"))
    data = json.loads(files[0].read_text())
    assert data["mcpServers"]["other"] == {"command": "a"}
    assert data["mcpServers"]["ecoscribe"] == {"command": "/Applications/Dictado.app/Contents/MacOS/Dictado",
                                             "args": ["--mcp"]}
    assert claude_link.is_connected(files)


def test_calls_with_person_by_speaker_guest_and_title(tmp_path):
    """dictado-igs: a named voice, a calendar guest or the title finds the call; unnamed voices never do."""
    make(tmp_path, "Retro", 5, speaker_names={"Speaker 1": "Ána María"})
    make(tmp_path, "Planering", 6, calendar={"title": "Planering", "attendees": ["Tom Berg", "Ana Lund"],
                                             "emails": ["tom@example.com", "ana.lund@example.com"]})
    make(tmp_path, "Fika med Ana", 7)
    make(tmp_path, "Mariana sync", 8)  # "ana" starts no word of it
    make(tmp_path, "Unnamed", 9)  # Others / Speaker N only
    make(tmp_path, "prueba Ana", 10)  # Ecoscribe's own tests stay out
    rows = json.loads(body(call(tmp_path, "calls_with_person", name="ana")))
    assert [r["title"] for r in rows] == ["Fika med Ana", "Planering", "Retro"]
    assert rows[0]["matched"] == {"title": ["Fika med Ana"]}
    assert rows[1]["matched"] == {"guest": ["Ana Lund", "ana.lund@example.com"]}
    assert rows[1]["guests"] == ["Tom Berg", "Ana Lund"]
    assert rows[2]["matched"] == {"speaker": ["Ána María"]} and rows[2]["speakers"] == {"Speaker 1": "Ána María"}
    two = json.loads(body(call(tmp_path, "calls_with_person", name="ANA mar")))
    assert [r["title"] for r in two] == ["Retro"]  # every word starts a word of the name
    assert [r["title"] for r in json.loads(body(call(tmp_path, "calls_with_person", name="ana", since="2026-10-07")))] == ["Fika med Ana"]
    assert len(json.loads(body(call(tmp_path, "calls_with_person", name="ana", limit=1)))) == 1


def test_calls_with_person_nothing_found_points_at_search(tmp_path):
    make(tmp_path, "Retro", 5)
    r = call(tmp_path, "calls_with_person", name="Tom")
    assert not r.get("isError") and "search_meetings" in r["content"][0]["text"]
    assert call(tmp_path, "calls_with_person", name="  ")["isError"] is True
def _get(root, **params):
    return rpc(root, {"jsonrpc": "2.0", "id": 1, "method": "prompts/get", "params": params})[0]


def test_debrief_my_call_prompt(tmp_path):
    """dictado-2mu: the Claude app's 'Debrief my call': to-dos as proposed tickets made only after the user's OK,
    a follow-up to paste, no mailbox or calendar; the call itself comes with it, its checked summary first."""
    r = rpc(tmp_path, {"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            {"jsonrpc": "2.0", "id": 1, "method": "prompts/list"})
    assert "prompts" in r[0]["result"]["capabilities"]
    p = r[1]["result"]["prompts"][0]
    assert p["name"] == "debrief_call" and p["title"] == "Debrief my call" and not p["arguments"][0]["required"]
    old = make(tmp_path, "Planering", 3)
    new = make(tmp_path, "Retro", 5, speaker_names={"Speaker 1": "Ana"})
    (new / "summary.md").write_text("## To-dos\n- fix the budget", encoding="utf-8")
    make(tmp_path, "Still going", 6, status="recording")  # not finished: never the default
    make(tmp_path, "prueba e2e", 7)
    res = _get(tmp_path, name="debrief_call")["result"]
    text = res["messages"][0]["content"]["text"]
    assert res["messages"][0]["role"] == "user" and res["description"] == f"Debrief of the call of {_when(new)}"
    assert "one ticket per to-do" in text and "Create nothing yet" in text and "ready to paste" in text
    assert "Never open my mailbox or calendar" in text
    assert text.index("Create nothing yet") < text.index("## To-dos") < text.index("releasen")
    other = _get(tmp_path, name="debrief_call", arguments={"id": old.name})["result"]
    assert "Planering" in other["messages"][0]["content"]["text"]


def test_debrief_errors(tmp_path):
    assert _get(tmp_path, name="debrief_call")["error"]["code"] == -32602  # no call yet
    make(tmp_path, "Retro", 5)
    assert _get(tmp_path, name="debrief_call", arguments={"id": "nope"})["error"]["code"] == -32602
    assert _get(tmp_path, name="other")["error"]["code"] == -32602


# dictado-rsk8: questions about one tag ("what did we promise Customer A?") draw only on that tag's meetings.

def _rows(root, tool, **args):
    r = call(root, tool, **args)
    assert not r.get("isError"), r
    return json.loads(body(r))


def test_search_keeps_to_a_tag_before_the_limit(tmp_path):
    many = [{"t0": float(i), "t1": float(i) + 1, "text": "The release slips again.", "speaker": "Me"} for i in range(6)]
    make(tmp_path, "Team sync", 5, segs=many, tags=["Weekly ops"])  # ranks first: more lines say it
    make(tmp_path, "Vendor call", 6, segs=many)
    make(tmp_path, "Kickoff", 3, segs=[{"t0": 2.0, "t1": 3.0, "text": "Release in May then.", "speaker": "Speaker 1"}],
         tags=["Customer A", "Pilot"])
    assert [r["title"] for r in _rows(tmp_path, "search_meetings", text="release", limit=1)] != ["Kickoff"]
    rows = _rows(tmp_path, "search_meetings", text="release", tag="CUSTOMER a", limit=1)
    assert [r["title"] for r in rows] == ["Kickoff"] and rows[0]["tags"] == ["Customer A", "Pilot"]
    assert [r["title"] for r in _rows(tmp_path, "search_meetings", text="release", tag="weekly ops")] == ["Team sync"]
    assert _rows(tmp_path, "search_meetings", text="release", tag="Customer") == []  # the whole tag only
    assert _rows(tmp_path, "search_meetings", text="release", tag="Customer A", since="2026-10-04") == []


def test_calls_with_person_keeps_to_a_tag_before_the_limit(tmp_path):
    make(tmp_path, "Kickoff with Ana", 3, tags=["Customer A"])
    make(tmp_path, "Lunch with Ana", 8)  # newer: first without a tag
    make(tmp_path, "Ana and Tom", 9, tags=["Weekly ops"])
    assert [r["title"] for r in _rows(tmp_path, "calls_with_person", name="ana", limit=1)] == ["Ana and Tom"]
    assert [r["title"] for r in _rows(tmp_path, "calls_with_person", name="ana", tag="customer a", limit=1)] \
        == ["Kickoff with Ana"]
    none = call(tmp_path, "calls_with_person", name="ana", tag="Pilot")
    assert not none.get("isError") and none["content"][0]["text"].startswith("No call with that tag")


def test_tools_offer_the_tag_filter():
    for t in mcp_server.TOOLS:
        if t["name"] != "read_meeting":
            assert t["inputSchema"]["properties"]["tag"] == mcp_server.TAG
            assert "tag" in t["description"]
    json.loads(json.dumps(mcp_server.TOOLS))  # still plain JSON schema


def test_sum_up_a_tag_prompt(tmp_path):
    """The 'Sum up a tag' prompt: Claude lists the tag's meetings and reads them, summaries first, and answers
    per meeting, newest first, with decisions, promises and open to-dos, each meeting named by title and date."""
    r = rpc(tmp_path, {"jsonrpc": "2.0", "id": 1, "method": "prompts/list"})
    p = {x["name"]: x for x in r[0]["result"]["prompts"]}["tag_digest"]
    assert p["title"] == "Sum up a tag"
    assert [(a["name"], a["required"]) for a in p["arguments"]] == [("tag", True), ("since", False)]
    res = _get(tmp_path, name="tag_digest", arguments={"tag": "  Customer   A ", "since": "2026-09-01"})["result"]
    text = res["messages"][0]["content"]["text"]
    assert res["messages"][0]["role"] == "user" and res["description"] == "Meetings tagged Customer A since 2026-09-01"
    assert 'list_meetings with tag="Customer A", since="2026-09-01"' in text
    assert "read_meeting" in text and "summary" in text and "not found in the call" in text
    for words in ("newest first", "title and date", "decisions", "promises", "open to-dos", "Never open my mailbox"):
        assert words in text
    every = _get(tmp_path, name="tag_digest", arguments={"tag": "Weekly ops"})["result"]
    every = every["messages"][0]["content"]["text"]
    assert 'list_meetings with tag="Weekly ops" and' in every and "since" not in every.split("\n")[0]
    for bad in ({}, {"tag": "  "}, {"tag": "Weekly ops", "since": "September"}):
        assert _get(tmp_path, name="tag_digest", arguments=bad)["error"]["code"] == -32602


def test_debrief_my_last_call_with_a_tag(tmp_path):
    kickoff = make(tmp_path, "Kickoff", 3, tags=["Customer A"])
    make(tmp_path, "Review", 4, tags=["customer a"], status="recording")  # not finished: never picked
    make(tmp_path, "Team sync", 5, tags=["Weekly ops"])
    r = rpc(tmp_path, {"jsonrpc": "2.0", "id": 1, "method": "prompts/list"})
    arg = {x["name"]: x for x in r[0]["result"]["prompts"]}["debrief_call"]["arguments"][1]
    assert arg["name"] == "tag" and arg["required"] is False and "latest finished call" in arg["description"]
    res = _get(tmp_path, name="debrief_call", arguments={"tag": "CUSTOMER A"})["result"]
    assert res["description"] == f"Debrief of the call of {_when(kickoff)}" and "Kickoff" in res["messages"][0]["content"]["text"]
    assert "Team sync" in _get(tmp_path, name="debrief_call")["result"]["messages"][0]["content"]["text"]
    err = _get(tmp_path, name="debrief_call", arguments={"tag": "Pilot"})["error"]
    assert err["code"] == -32602 and "Pilot" in err["message"]
