"""The results page of the speech model check (tools/model_check_bench.py, dictado-vxs4).

One self-contained HTML page for the desktop: per language, word error rate, speed and VRAM of every candidate next
to Whisper large-v3, and the recommendation the numbers give. Numbers only, never what was said in a clip. It is
written on this PC (the local decision page), never into git.
"""
from __future__ import annotations

from html import escape

SOURCES = {"fleurs": ("FLEURS test clips", "Public read speech from Google's FLEURS test split, one clip per sentence."),
           "voice": ("Your own dictations", "Dictations you corrected in History, kept on this PC only.")}
VERDICTS = {"switch": ("A clear gain", "win"), "keep": ("Keep large-v3", "keep"), "waiting": ("Waiting", "wait")}

CSS = """
:root { --bg:#f4f3ee; --card:#fffefb; --ink:#1c2430; --mute:#69707c; --line:#e3e0d7; --blue:#23557a;
  --blue-soft:#dbe6ee; --green:#2f7a4f; --green-soft:#dcefe2; --amber:#a2661b; --grey-soft:#ecebe6; }
* { box-sizing:border-box; }
body { margin:0; background:var(--bg); color:var(--ink); font:15px/1.5 "IBM Plex Sans", "Segoe UI", sans-serif; }
main { max-width:1760px; margin:0 auto; padding:40px 56px 64px; }
header { display:grid; grid-template-columns:1fr auto; gap:32px; align-items:end; margin-bottom:28px; }
h1 { font-size:34px; line-height:1.15; margin:0 0 10px; font-weight:600; letter-spacing:-.01em; }
.lede { max-width:900px; color:var(--mute); font-size:16px; margin:0; }
.progress { min-width:340px; text-align:right; }
.progress .count { font:600 22px/1.2 "IBM Plex Mono", monospace; }
.progress .bar { height:8px; border-radius:4px; background:var(--grey-soft); margin:8px 0 6px; overflow:hidden; }
.progress .bar i { display:block; height:100%; background:var(--blue); border-radius:4px; }
.progress small { color:var(--mute); }
.verdicts { display:grid; grid-template-columns:repeat(auto-fit, minmax(300px, 1fr)); gap:16px; margin-bottom:32px; }
.verdict { background:var(--card); border:1px solid var(--line); border-left:6px solid var(--grey-soft);
  border-radius:10px; padding:16px 20px; }
.verdict.win { border-left-color:var(--green); } .verdict.keep { border-left-color:var(--blue); }
.verdict h3 { margin:0 0 4px; font-size:13px; text-transform:uppercase; letter-spacing:.06em; color:var(--mute); }
.verdict b { display:block; font-size:19px; margin-bottom:6px; }
.verdict.win b { color:var(--green); } .verdict.keep b { color:var(--blue); } .verdict.wait b { color:var(--mute); }
.verdict p { margin:0; font-size:14px; }
.sets { display:grid; grid-template-columns:repeat(auto-fit, minmax(640px, 1fr)); gap:24px; align-items:start; }
section { background:var(--card); border:1px solid var(--line); border-radius:12px; padding:22px 26px 18px; }
section h2 { margin:0; font-size:22px; font-weight:600; }
section .src { color:var(--mute); font-size:13px; margin:2px 0 14px; }
table { width:100%; border-collapse:collapse; table-layout:fixed; }
col.m { width:32%; } col.w { width:30%; } col.d { width:11%; } col.s { width:9%; } col.v { width:10%; } col.c { width:8%; }
th { text-align:left; font-size:12px; text-transform:uppercase; letter-spacing:.05em; color:var(--mute);
  font-weight:500; padding:6px 10px 8px; border-bottom:1px solid var(--line); }
td { padding:10px; overflow-wrap:anywhere; border-bottom:1px solid var(--line); vertical-align:middle; }
tr:last-child td { border-bottom:0; }
td.num, th.num { text-align:right; font-family:"IBM Plex Mono", monospace; white-space:nowrap; }
.model b { font-weight:600; } .model small { display:block; color:var(--mute); font-size:12px; }
tr.base td { background:#f7f9fb; } tr.base .model small { color:var(--blue); }
tr.best td { background:var(--green-soft); }
.wer { display:flex; align-items:center; gap:10px; }
.wer .track { flex:1; height:10px; background:var(--grey-soft); border-radius:5px; overflow:hidden; }
.wer .track i { display:block; height:100%; background:var(--blue); border-radius:5px; }
tr.best .wer .track i { background:var(--green); }
.wer span { font:600 15px "IBM Plex Mono", monospace; width:62px; text-align:right; }
.delta.better { color:var(--green); font-weight:600; } .delta.worse { color:var(--amber); }
.status { color:var(--mute); font-style:italic; } .status.fail { color:var(--amber); font-style:normal; }
footer { margin-top:36px; color:var(--mute); font-size:13px; max-width:1100px; }
footer p { margin:6px 0; }
"""


def _pct(x: float) -> str:
    return f"{x * 100:.1f} %"


def _speed(rtf: float) -> str:
    if not rtf:
        return ""
    x = 1 / rtf
    return f"{x:.0f}×" if x >= 10 else f"{x:.1f}×"


def _gb(mb) -> str:
    return f"{mb / 1024:.1f} GB" if mb else ""


def _row(row: dict, base_wer: float | None, top: float, best_key: str | None) -> str:
    cls = " ".join(c for c, on in (("base", row["baseline"]), ("best", row["key"] == best_key)) if on)
    model = f'<td class="model"><b>{escape(row["label"])}</b><small>{escape(row["note"])}</small></td>'
    if "wer" not in row:
        fail = " fail" if row["status"].startswith("could not run") else ""
        return (f'<tr class="{cls}">{model}<td colspan="5" class="status{fail}">{escape(row["status"])}</td></tr>')
    w = row["wer"]
    width = 100 * w / top if top else 0
    if row["baseline"] or base_wer is None:
        delta = '<td class="num"></td>'
    else:
        rel = (w - base_wer) / base_wer if base_wer else 0
        kind = "better" if rel < 0 else "worse" if rel > 0 else ""
        delta = f'<td class="num delta {kind}">{rel * 100:+.0f} %</td>'
    return (f'<tr class="{cls}">{model}<td><div class="wer"><div class="track"><i style="width:{width:.1f}%"></i>'
            f'</div><span>{_pct(w)}</span></div></td>{delta}<td class="num">{_speed(row.get("rtf"))}</td>'
            f'<td class="num">{_gb(row.get("vram_mb"))}</td><td class="num">{row.get("clips") or ""}</td></tr>')


def _section(s: dict) -> str:
    title, about = SOURCES.get(s["source"], (s["source"], ""))
    rows = s["rows"]
    base = next((r for r in rows if r["baseline"] and "wer" in r), None)
    top = max((r["wer"] for r in rows if "wer" in r), default=0)
    rec = s["recommendation"]
    best = rec["model"] if rec["verdict"] == "switch" else None
    body = "".join(_row(r, base["wer"] if base else None, top, best) for r in rows)
    return (f'<section><h2>{escape(s["name"])}</h2><p class="src">{escape(title)}. {escape(about)}</p>'
            '<table><colgroup><col class="m"><col class="w"><col class="d"><col class="s"><col class="v"><col class="c">'
            '</colgroup><thead><tr><th>Model</th><th>Word error rate</th><th class="num">Change</th>'
            '<th class="num">Speed</th><th class="num">VRAM</th><th class="num">Clips</th></tr></thead>'
            f'<tbody>{body}</tbody></table></section>')


def _verdict(s: dict) -> str:
    rec = s["recommendation"]
    head, cls = VERDICTS[rec["verdict"]]
    if rec["provisional"] and rec["verdict"] != "waiting":
        head = f"So far: {head[0].lower()}{head[1:]}"
    title, _ = SOURCES.get(s["source"], (s["source"], ""))
    return (f'<div class="verdict {cls}"><h3>{escape(s["name"])} · {escape(title)}</h3><b>{head}</b>'
            f'<p>{escape(rec["text"])}</p></div>')


def build(summary: dict, *, updated: str, done: int, total: int, failed: int = 0, state: str = "") -> str:
    sets = summary["sets"]
    pct = 100 * done / total if total else 0
    failed_note = f" · {failed} could not run" if failed else ""
    state = state or "Runs only while the PC is idle and stops the moment you use it; the page fills itself in."
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Speech model check</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600&family=IBM+Plex+Mono:wght@400;600&display=swap" rel="stylesheet">
<style>{CSS}</style></head><body><main>
<header><div><h1>Speech model check</h1>
<p class="lede">Newer free speech models against Whisper large-v3, the model Ecoscribe uses today, per language.
Accuracy comes first: a model is recommended only when its word error rate is clearly lower (at least 10 % fewer
errors and a full point less). Speed only breaks a tie. Nothing in the app changes without your yes.</p></div>
<div class="progress"><div class="count">{done} of {total}</div><div class="bar"><i style="width:{pct:.0f}%"></i></div>
<small>measurements done{escape(failed_note)} · updated {escape(updated)}<br>{escape(state)}</small></div></header>
<div class="verdicts">{"".join(_verdict(s) for s in sets)}</div>
<div class="sets">{"".join(_section(s) for s in sets)}</div>
<footer><p>Word error rate: wrong, missing and extra words divided by the words in the reference text, over all
clips of the language, after lower-casing and removing punctuation (Greek accents count); lower is better. Speed: seconds of audio
transcribed per second on the RTX 3070 Ti (12× means a minute of audio in 5 seconds), one clip at a time, language given. VRAM: graphics memory the model
added while it ran (the card's peak minus what the app and the desktop held before it loaded). Change: errors compared with large-v3 (minus is fewer errors).</p>
<p>Each model runs in its own process, one at a time, only on an idle PC. A model that would not install or run
on Windows shows why instead of numbers.</p></footer>
</main></body></html>
"""
