# Ecoscribe decisions

What this app already decided and why, one short note per decision (MADR minimal format, from the shared
`decision-log` skill). Read the note before changing what it governs (`governs:` in its front matter). An accepted
note is never edited to change its decision: write a new note that supersedes it and set the old one's status to
`superseded by NNNN`.

Door type decides who decides. **Two-way** (one commit undoes it, no data moves, nothing is published): Claude
decides, writes the note as `accepted` and says so in one line. **One-way** (data on disk, sync, what leaves the
computer, publishing, money, what users see shipped): written as `proposed`, shown to Erik on a decision page, and
`accepted` only on his Yes.

The decision gate (`.claude/hooks/decision_gate.py`) enforces accepted one-way notes: Claude can't edit a file in
such a note's `governs:` list until it has read that note in the same session. Two-way and proposed notes block
nothing.

The code map and the rules about what never depends on what: [ARCHITECTURE.md](../../ARCHITECTURE.md).

- [0001 Windows and Mac code live apart, behind one platform contract](0001-platform-split.md) (accepted, two-way)
- [0002 Speech becomes text on this computer; audio never leaves it](0002-speech-stays-on-this-computer.md) (accepted, one-way)
- [0003 Claude reaches the meetings only through a local, read-only MCP server](0003-mcp-server-read-only.md) (accepted, two-way)
- [0004 Accuracy before speed in the speech engine](0004-accuracy-before-speed.md) (accepted, two-way)
- [0005 The code repo is public; tickets and personal data stay private](0005-public-code-private-data.md) (accepted, one-way)
- [0006 Meeting text may travel between the user's own computers; audio and voices never do](0006-meeting-text-syncs-between-own-computers.md) (superseded by 0008, one-way)
- [0007 Linux is the third platform, shipped as a native per-user install, never a Flatpak](0007-linux-native-per-user-install.md) (accepted, two-way)
- [0008 Meeting text syncs through the user's own online storage, encrypted on the computer first](0008-meeting-text-syncs-encrypted-online.md) (accepted, one-way)
- [0009 Windows is frozen at 1.32.0; only Linux and macOS are supported](0009-windows-frozen.md) (accepted, one-way)
- [0010 A keep time deletes meetings only after a yes to its list, and only in the background app](0010-keep-times.md) (proposed, one-way)
