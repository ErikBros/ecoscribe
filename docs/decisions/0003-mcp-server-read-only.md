---
status: accepted
date: 2026-12-06
door: two-way
decided-by: Claude
governs: [ecoscribe/mcp_server.py, ecoscribe/claude_link.py]
---

# 0003 Claude reaches the meetings only through a local, read-only MCP server

## Context
The user wants to ask Claude about past calls (t0u.31). Claude needs the transcripts, and the transcripts are
some of the most private data the app keeps. Whatever Claude can do with them, a mistaken prompt can do too.

## Options looked at
- **A** (chosen): `Ecoscribe.exe --mcp`, a local MCP server started by the Claude app, with read-only tools only
  (list, read, search, calls with a person) and two prompts.
- **B**: tools that also rename, tag or delete meetings. Rejected: one wrong tool call could change or lose a
  transcript, and nothing asked for it.
- **C**: copy transcripts into Claude projects. Rejected: copies drift and pile up outside the app.

## Decision
- The MCP server only reads. Its one write is the search index cache next to the transcripts.
- Every tool carries `readOnlyHint: true` and `openWorldHint: false`. It sends nothing anywhere by itself: the
  client gets only what it asks for.
- A tool that changes a meeting needs a new decision note first.

## Cost and undo
- Costs now: changes to meetings (tags, names) happen in the window, not from Claude.
- Cost to undo later: adding a write tool is one PR, but a bad one could lose a transcript, so it gets its own note.

## Confirmation
`tests/test_mcp.py` checks the tool list and that every tool is marked read-only.
