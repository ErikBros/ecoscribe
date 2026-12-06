---
status: proposed
date: 2026-12-06
door: one-way
decided-by: Erik
governs: [ecoscribe/engine.py, ecoscribe/engine_proc.py, ecoscribe/transcribe.py, ecoscribe/models.py, ecoscribe/platform/macos/mlx_engine.py, ecoscribe/session_rec.py]
---

# 0002 Speech becomes text on this computer; audio never leaves it

## Context
Ecoscribe hears dictations and whole meetings. The app has always run its speech models locally (faster-whisper
on Windows, MLX on the Mac) and kept recordings in the user's own app folder. Nothing written down said this was a
rule, so a later change could swap in a cloud speech service "because it is faster" without anyone deciding it.

## Options looked at
- **A** (chosen): every speech model runs on this computer. Audio and recordings stay in the app folder.
- **B**: a cloud speech API. Rejected: every dictation and call would go to a third party, it costs money per
  minute, and it stops working offline.

## Decision
- Speech to text runs only on this computer, on its GPU or CPU. No audio, recording or live stream is sent to any
  server.
- Text may leave only when the user turns on a feature that says so, under the user's own login (Claude summaries
  and self-corrections through `claude_cli.py`, the read-only MCP server of note 0003).
- Downloads are fine: models, the GPU runtime and app updates come in; nothing personal goes out with them.

## Cost and undo
- Costs now: a big model to download and a GPU (or a slower CPU run) on each computer.
- Cost to undo later: one-way. Once audio has been sent to a server it can't be taken back, and the promise
  "your speech stays on your computer" is what users rely on.

## Confirmation
The reviewer reads this note for any change to the files it governs. Status stays `proposed` until Erik's Yes on
the decision page (dictado-4w7f.15); then the decision gate (`.claude/hooks/decision_gate.py`) blocks edits to them until it is read.
