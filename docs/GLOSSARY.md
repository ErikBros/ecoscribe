# Ecoscribe glossary

The one word Ecoscribe uses on screen for each idea it is about, so the same thing is never called two names.
For whoever writes text the user reads: the window, the pill, the tray menu, the prompt box, pop-ups, What's new
and the installer.

How it is used:

- Each entry is the word, one or two plain sentences on what it is, and `_Avoid_:` the words that must not appear
  on screen for it. Format borrowed from mattpocock/skills (domain-modeling, GLOSSARY-FORMAT.md).
- `tools/glossary_check.py` fails a commit (the pre-commit hook in `.beads/hooks`) and CI
  (`tests/test_glossary_check.py`) when on-screen text uses an `_Avoid_` word. Whole words, any case. Comments,
  docstrings, log lines and code names are not on screen. A real exception carries `glossary: ok, <why>` in a
  comment on the same line.
- An entry with a `_Pending_:` line is an open choice: the screen uses competing words today. Its `_Avoid_` words
  are not checked until the owner picks; then the rename goes through the look check (CLAUDE.md rule 10), the
  `_Pending_` line goes and the check starts.
- A new idea on screen gets an entry here in the same change.

## Language

### Dictation

**Dictation**:
What you say while you hold the dictation key, typed into the app in front of you. One press is one dictation.
_Avoid_: voice note, voice memo, voice typing

**Pill**:
The small bar on screen that shows Ecoscribe listening, working or with a note for you. A **Meeting** has its own meeting pill.
_Avoid_: overlay, floating bar, HUD, bubble

**Your words**:
Names and terms you list so the speech model spells them your way while it listens.
_Avoid_: vocabulary, dictionary, word list, custom words

**Replace**:
Your list of fixes made after the text is written: the words on the left always become the ones on the right. One line of it is a replacement.
_Avoid_: auto-replace, find and replace, substitution, autocorrect

**Snippet**:
Saved text that Ecoscribe types when you say its name on its own, such as your email address for "my email". A snippet types text, a **Voice command** does something.
_Avoid_: text expansion, text expander, abbreviation, macro

**Voice command**:
A phrase said on its own that makes Ecoscribe do something instead of typing it, such as "new line" or "send it". It acts on what you dictate, while **Command mode** changes text you already selected.
_Avoid_: spoken command, dictation command, voice shortcut
_Pending_: the Words tab also says only "command" ("Commands work in the ones ticked", "See all commands", "A command only counts"), right next to Command mode. Candidates: voice command, command. Recommended: "voice command" everywhere, never the short "command".

**Style per app**:
How sentences come out in each kind of app (terminal, chat, email, everything else): a capital at the start, a full stop at the end and **Voice commands**, each on or off per kind.
_Avoid_: app profile, formatting rule
_Pending_: "style" names two ideas on screen, this one and Writing style. Candidates: keep "Style per app" and rename Writing style, or rename this one. Recommended: call this one "Format per app" and keep "style" for Writing style.

**Writing style**:
A text file you choose that says how you write. **Command mode** sends it with every change so the result sounds like you.
_Avoid_: style guide, tone file
_Pending_: same choice as Style per app (one word, two ideas). Recommended: keep "Your writing style" as it is.

### With Claude

**Command mode**:
Select text, press its keys, say what to change, and Claude rewrites the selection in place. Ctrl+Z brings the old text back.
_Avoid_: edit mode, voice edit, AI edit, rewrite mode, edit by voice

**Fix it when you correct yourself**:
When you correct yourself in a dictation ("on Tuesday, no wait, on Thursday"), Claude pastes only what you meant. The setting's name is the word for it, with no shorter name.
_Avoid_: self-correction, self-corrections, auto-fix

### Insights

**Filler words**:
Words that fill a pause without adding anything, such as "like", "basically" and "you know". Insights counts them per 100 words.
_Avoid_: fillers, crutch words, verbal tics, um words
_Pending_: Settings > Dictation says "the pill lists your fillers" while every other place says filler words. Candidates: filler words, fillers. Recommended: "filler words" everywhere.

**Hedges**:
Words that soften what you say, such as "maybe", "I think" and "kind of". Insights counts them per 100 words, in your dictations and in meetings.
_Avoid_: softeners, qualifiers, weasel words, hedge words, hedging

### Meetings

**Meeting**:
A talk Ecoscribe records and writes down, kept on the Meetings tab with its transcript, your notes and its summary. The live video call in Teams, Zoom or Meet is the call.
_Avoid_: conference, recording session
