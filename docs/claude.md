# With Claude

([All guides](README.md).) Ecoscribe works with Claude in three ways. None of them is on until you turn it on, and
each says below what it sends where.

## Ask the Claude app about your meetings

If you use the Claude desktop app: Settings > Meetings > Claude app > **Connect**, then quit and reopen Claude. It
reads your transcripts (and your notes) through a small read-only server on your computer; it can never change them.
Everything it gets from a meeting comes marked as recorded material, so Claude reads it and doesn't take what somebody
said in a call for a request from you.

Now you can ask Claude:

- "Summarize yesterday's call", "what did Ana say about the budget?"
- "My calls with Ana": it finds the calls where someone is a named speaker, a calendar guest or in the title (part of
  a name is enough, accents don't matter).
- "My meetings tagged Customer A": it lists the meetings with one of your [tags](meetings.md#tags), and sees every
  meeting's tags. Name a tag in a question and Claude looks only at those meetings: "what did we promise Customer A
  since September?", "open to-dos from all Weekly ops meetings", "when did Ana mention the price in a Customer A
  call?". The whole tag counts, capitals don't.
- **Debrief my call:** pick it from Ecoscribe in Claude's + menu after a call. It lists the to-dos as tickets to make
  (only the ones you OK) and drafts a follow-up message for you to paste. It never opens your mail or calendar. Give
  it a tag to debrief your last call with that tag ("my last Customer A call").
- **Sum up a tag:** also in the + menu. Give it a tag (and a date to start from, if you like): Claude reads that tag's
  meetings, summaries first, and lists the decisions, promises and open to-dos of each, newest first, with its title
  and date.

**Search by meaning:** when a search finds no call with your words, Ecoscribe counts the miss (only how many, never
the words) and from then on Claude can also search by meaning, so "the trip with friends" finds a call where it was
said in other words or another language. For that it downloads a 0.55 GB model once and, while nothing is recording,
reads your calls with it on the processor (about a minute for an hour of call). To keep it off: `[search] meaning =
"off"` in config.toml.

To disconnect, remove the `ecoscribe` entry under `mcpServers` in Claude's `claude_desktop_config.json`.

## Copy for Claude

On any meeting page, **Copy ▾ > Copy for Claude** copies the transcript with its date, app and language (and your
notes), ready to paste into any Claude chat. **Copy a summary prompt** adds a request for decisions and action items.
Both put the call between two marks, with one line that says it is recorded material to read.
Settings > General > Help > **Copy debug info for Claude** does the same for a problem with Ecoscribe itself.

## Which Claude Code login

Ecoscribe starts `claude` the way a new terminal would: on Windows inside WSL, on a Mac from a zsh login shell. It
doesn't read your shell's interactive setup (`.zshrc`, `.bashrc`), so functions or aliases there that pick a Claude
config folder don't apply. If you keep more than one Claude login (say one for work and one for home), tell Ecoscribe
which one in config.toml, for example:

```toml
[claude]
command = ["/usr/bin/env", "CLAUDE_CONFIG_DIR=/Users/you/.claude-home", "/bin/zsh", "-lc", "exec claude \"$@\"", "claude"]
```

Ecoscribe adds the `claude` arguments after that list. Quit Ecoscribe from the menu bar or tray before editing the file.

## Fix it when you correct yourself

Settings > Dictation > With Claude > **Fix it when you correct yourself** (off by default). Needs Claude Code logged in
on the computer; Ecoscribe sends the text through it and nothing else.

- **"scratch that"** drops the sentence before it. No Claude needed for this one. Said on its own right after a paste, it
  takes the whole last dictation back (Ctrl+Z, on a Mac ⌘Z, only in the same window and within 60 seconds; also with
  Voice commands on).
- **"no wait"** or **"sorry, I mean"**: Claude fixes that dictation before it's pasted. "On Tuesday, no wait, on
  Thursday" becomes "on Thursday", about 3 seconds later. If Claude doesn't answer in 5 seconds, the text goes in as
  you said it.

| What it does | English | Spanish | Swedish | Greek |
|---|---|---|---|---|
| Drops the sentence before it | "scratch that", "delete that", "strike that" | "borra eso", "tacha eso" | "stryk det", "sudda det" | "σβήσε το", "σβήσ' το" |
| Claude applies the correction | "no wait", "sorry I mean", "sorry I meant", "correction" | "no perdón", "no espera", "perdón quise decir", "corrijo" | "nej förlåt", "nej vänta", "förlåt jag menar", "rättelse" | "όχι συγγνώμη", "όχι περίμενε", "συγγνώμη εννοώ" |

A phrase only counts on its own, after a pause or punctuation: "scratch that itch" stays text. Only dictations with
one of these phrases go to Claude.

## Command mode

Settings > Dictation > With Claude > **Command mode** (off by default; on a Mac, Right Command + E). Change selected
text by voice:

1. Select text anywhere.
2. Press **Right Ctrl + E**.
3. Say what to change: "make it shorter", "translate to Swedish".
4. Tap Right Ctrl.

Claude rewrites it in place; Ctrl+Z brings the old text back. "Make it shorter" aims for about half the length,
"much shorter" for about a third; say a number ("make it 50 words") to set it yourself. The last five edits (what
you selected, what you said, what came back) stay in `command-recent.json` in Ecoscribe's data folder, on your
computer only, so a wrong one can be looked into; **Clear history** removes them.

**change** next to the keys picks other ones (your dictation key + a letter, or a combo of its own, pressed again
to stop). Pressing the keys while it's off shows a box
that takes you to the switch.

### Your writing style

How you speak isn't how you write. **Your writing style** (under the Command mode switch) takes a text or Markdown
file that describes how you write: your tone, the words you use and avoid, how you write in Slack or email, how you
write in each language. **Choose file**, then Save. Every command-mode edit then comes out in that style, translations
included: "translate to Swedish" gives your Swedish, not a literal one.

- Ecoscribe reads the file on every edit, so changes to it apply on the next one. **Open** opens it to edit,
  **Remove** goes back to no style.
- With a style set, edits use Claude Sonnet, which follows a style much better than Haiku; an edit takes a few
  seconds.
- The file stays on your computer; its text goes to Claude with each edit, like the selected text.
