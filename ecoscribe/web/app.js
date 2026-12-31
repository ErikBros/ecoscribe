/* Ecoscribe window logic. Talks to Python through window.pywebview.api (see ecoscribe/window.py).
   ?demo=1 swaps in a fake API so the page can be screenshotted and smoke-tested anywhere. */
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const params = new URLSearchParams(location.search);
const LANG_LABEL = { en: "English", "en,es": "English and Spanish", es: "Spanish", sv: "Swedish", el: "Greek" };
// macOS (WKWebView): ?mac=1 forces it for screenshots. Windows wording stays the default everywhere else.
const MAC = /Mac/.test(navigator.platform || "") || new URLSearchParams(location.search).get("mac") === "1";
const LINUX = /Linux/.test(navigator.platform || "") || new URLSearchParams(location.search).get("linux") === "1";

/* Linux: every <select> opens a list drawn in the page (dictado-bbjb). Qt WebEngine on Wayland draws the native list as
   its own pop-up surface: at a scaled screen it came out tiny, light on the dark theme and inside a bigger white box.
   The <select> stays the real control (value, change events, labels); only its list is ours. Windows and the Mac keep
   their native lists. */
const selMenu = { el: null, sel: null, idx: -1 };
function selMenuClose(refocus = true) {
  if (!selMenu.el) return;
  selMenu.el.remove();
  const sel = selMenu.sel;
  selMenu.el = selMenu.sel = null; selMenu.idx = -1;
  if (refocus && sel) sel.focus();
}
function selMenuPick(i) {
  const sel = selMenu.sel;
  if (!sel || i < 0 || sel.options[i].disabled) return;
  const changed = sel.selectedIndex !== i;
  sel.selectedIndex = i;
  selMenuClose();
  if (changed) { sel.dispatchEvent(new Event("input", { bubbles: true })); sel.dispatchEvent(new Event("change", { bubbles: true })); }
}
function selMenuMark(i) {
  if (!selMenu.el) return;
  selMenu.idx = i;
  [...selMenu.el.children].forEach((b, k) => b.classList.toggle("on", k === i));
  selMenu.el.children[i]?.scrollIntoView?.({ block: "nearest" });
}
function selMenuStep(d) {
  const opts = [...selMenu.sel.options];
  let i = selMenu.idx;
  do { i += d; } while (i >= 0 && i < opts.length && opts[i].disabled);
  if (i >= 0 && i < opts.length) selMenuMark(i);
}
function selMenuOpen(sel) {
  selMenuClose(false);
  if (sel.disabled || !sel.options.length) return;
  const m = document.createElement("div");
  m.className = "sel-menu"; m.setAttribute("role", "listbox");
  [...sel.options].forEach((o, i) => {
    const b = document.createElement("div");
    b.className = "sel-opt" + (i === sel.selectedIndex ? " cur" : "");
    b.setAttribute("role", "option"); b.setAttribute("aria-selected", String(i === sel.selectedIndex));
    if (o.disabled) b.setAttribute("aria-disabled", "true");
    b.textContent = o.textContent;
    b.onmousedown = (e) => e.preventDefault();  // the select keeps the focus
    b.onclick = () => selMenuPick(i);
    b.onmousemove = () => { if (selMenu.idx !== i && !o.disabled) selMenuMark(i); };
    m.append(b);
  });
  document.body.append(m);
  const r = sel.getBoundingClientRect(), vh = window.innerHeight || 0;
  m.style.minWidth = `${Math.round(r.width)}px`;
  m.style.left = `${Math.round(r.left)}px`;
  const below = vh - r.bottom - 8, above = r.top - 8, h = m.offsetHeight;
  if (h > below && above > below) { m.style.bottom = `${Math.round(vh - r.top + 4)}px`; m.style.maxHeight = `${Math.round(above)}px`; }
  else { m.style.top = `${Math.round(r.bottom + 4)}px`; m.style.maxHeight = `${Math.max(120, Math.round(below))}px`; }
  selMenu.el = m; selMenu.sel = sel;
  selMenuMark(Math.max(0, sel.selectedIndex));
}
if (LINUX) {
  document.addEventListener("mousedown", (e) => {
    const sel = e.target.closest?.("select");
    if (sel && !sel.multiple && !(sel.size > 1)) {
      e.preventDefault(); sel.focus();
      if (selMenu.sel === sel) selMenuClose(); else selMenuOpen(sel);
    } else if (selMenu.el && !selMenu.el.contains(e.target)) selMenuClose(false);
  }, true);
  document.addEventListener("keydown", (e) => {
    if (selMenu.el) {
      if (e.key === "ArrowDown") selMenuStep(1);
      else if (e.key === "ArrowUp") selMenuStep(-1);
      else if (e.key === "Enter" || e.key === " ") selMenuPick(selMenu.idx);
      else if (e.key === "Escape" || e.key === "Tab") { selMenuClose(e.key === "Escape"); if (e.key === "Tab") return; }
      else return;
      e.preventDefault(); e.stopPropagation();
      return;
    }
    const sel = e.target.closest?.("select");
    if (sel && !sel.multiple && (e.key === " " || e.key === "Enter" || (e.altKey && e.key === "ArrowDown"))) {
      e.preventDefault(); selMenuOpen(sel);
    }
  }, true);
  window.addEventListener("resize", () => selMenuClose(false));
  document.addEventListener("scroll", (e) => { if (selMenu.el && !selMenu.el.contains(e.target)) selMenuClose(false); }, true);
}
const HOTKEY_LABEL = { rctrl: MAC ? "Right Control" : "Right Ctrl", scrolllock: "Scroll Lock", pause: "Pause", rcmd: "Right Command", fn: "Fn" };
const DEFAULT_MIC = MAC ? "System default" : "Windows default";
const hotkeyLabel = (k) => HOTKEY_LABEL[k] || (k ? k.split("+").map((p) => (p.length > 1 && !/^f\d/.test(p) ? p[0].toUpperCase() + p.slice(1) : p.toUpperCase())).join("+") : (MAC ? "Right Command" : "Right Ctrl"));

/* ---------------------------------------------------------------- demo API */
function demoInsights(days) {  // invented numbers and text for the demo and screenshots
  const k = days === 7 ? 0.3 : days === 30 ? 0.8 : 1;
  const hours = [0, 0, 0, 0, 0, 0, 1, 3, 8, 12, 10, 6, 4, 9, 14, 11, 7, 4, 2, 3, 2, 1, 0, 0].map((v) => Math.round(v * k));
  const today = new Date();
  const dayList = Array.from({ length: 14 }, (_, i) => {
    const d = new Date(today); d.setDate(today.getDate() - 13 + i);
    return { date: d.toISOString().slice(0, 10), words: [210, 480, 0, 350, 620, 0, 0, 390, 530, 270, 0, 440, 710, 380][i] };
  });
  return {
    days, first: "2026-09-14",
    totals: { dictations: Math.round(240 * k), words: Math.round(11800 * k), talk_s: Math.round(5530 * k), wpm: 128, saved_s: Math.round(12170 * k), typing_wpm: 40 },
    rhythm: { hours, days: dayList, streak: 2 },
    languages: [{ lang: "en", words: Math.round(8200 * k) }, { lang: "sv", words: Math.round(2900 * k) }, { lang: "de", words: Math.round(500 * k) }, { lang: "mixed", words: Math.round(200 * k) }],
    apps: [{ app: "slack.exe", dictations: 96 }, { app: "code.exe", dictations: 71 }, { app: "outlook.exe", dictations: 44 }, { app: "chrome.exe", dictations: 29 }, { app: "SnippingTool.exe", dictations: 3 }],
    habits: [{ lang: "en", words: 8200, per_100: 3.1, top: [{ word: "like", count: 120 }, { word: "you know", count: 61 }, { word: "basically", count: 40 }, { word: "literally", count: 33 }] },
      { lang: "sv", words: 2900, per_100: 1.4, top: [{ word: "typ", count: 25 }, { word: "liksom", count: 16 }] }],
    phrases: [{ phrase: "at the end of", count: 18 }, { phrase: "let me check", count: 14 }, { phrase: "as soon as", count: 11 }, { phrase: "on the other hand", count: 9 }],
    suggestions: [{ heard: "Ecoskribe", count: 5, suggest: "Ecoscribe" }, { heard: "Klaude", count: 3, suggest: "Claude" }, { heard: "Kristineberg", count: 3, suggest: "Kristineberg" }],
    clarity: { dictations: Math.round(90 * k), clarity: 91, since: "2026-09-20",
      weeks: [null, null, null, null, 86, 89, 90, 93].map((c, i) => {
        const d = new Date(today); d.setDate(today.getDate() - today.getDay() + 1 - 7 * (7 - i));
        return { week: d.toISOString().slice(0, 10), clarity: c, dictations: c ? 20 : 0 };
      }),
      words: [{ lang: "en", words: [{ word: "particularly", unsure: 4, said: 6 }, { word: "Kristineberg", unsure: 3, said: 3 }, { word: "rural", unsure: 2, said: 5 }] },
        { lang: "sv", words: [{ word: "sjuksköterska", unsure: 2, said: 2 }] }] },
    markers: { words: Math.round(3100 * k), dictations: Math.round(64 * k), fillers_per_100: 1.2, hedges_per_100: 2.4,
      weeks: [null, null, 3.6, 3.1, 2.9, null, 2.2, 1.8].map((h, i) => {
        const d = new Date(today); d.setDate(today.getDate() - today.getDay() + 1 - 7 * (7 - i));
        return { week: d.toISOString().slice(0, 10), words: h ? 400 : 20, hedges_per_100: h, fillers_per_100: h ? 1.1 : null };
      }),
      top_fillers: [{ word: "like", count: 22 }, { word: "basically", count: 9 }],
      top_hedges: [{ word: "maybe", count: 31 }, { word: "i think", count: 24 }, { word: "kind of", count: 12 }] },
    meetings: { meetings: 4, talk_share: 41, monologues: 2, questions: 17, hedges_per_100: 1.9, top_hedges: [{ word: "i think", count: 14 }],
      list: [{ created: "2026-10-06T10:00", title: "Weekly planning with the product team", talk_share: 38, monologues: 0, questions: 6, longest_s: 70, hedges_per_100: 1.4 },
        { created: "2026-10-03T14:30", title: "Design review", talk_share: 57, monologues: 2, questions: 3, longest_s: 140, hedges_per_100: 2.6 },
        { created: "2026-10-01T09:00", title: "Intro call", talk_share: 29, monologues: 0, questions: 8, longest_s: 45, hedges_per_100: 1.2 },
        { created: "2026-09-29T15:00", title: "Retro", talk_share: 44, monologues: 0, questions: 0, longest_s: 60, hedges_per_100: 2.1 }] },
    pace: { people: { dictations: Math.round(64 * k), wpm: 148, pauses: 22, in_range: 58 }, ai: { dictations: Math.round(150 * k), wpm: 163, pauses: 31, in_range: 35 },
      range: [130, 160], histogram: [0, 1, 1, 3, 5, 8, 12, 14, 9, 5, 3, 2, 1, 0, 0].map((n, i) => ({ from: 80 + 10 * i, dictations: n })) },
  };
}

const DEMO_LANG_NAMES = { en: "English", sv: "Swedish", es: "Spanish", el: "Greek", de: "German", fr: "French" };
function demoApi() {
  const atParam = params.get("autotags");  // auto tags in the demo (dictado-ng5i.1): see `at` below
  const demoLangs = (params.get("langs") || "en").split(",").filter((c) => DEMO_LANG_NAMES[c]);  // ?langs=en,sv,es
  const demoMeet = (params.get("mlangs") || demoLangs.join(",")).split(",").filter((c) => DEMO_LANG_NAMES[c]);  // ?mlangs=en,sv (dictado-f9wr)
  const now = new Date();
  const iso = (mins) => new Date(now - mins * 60000).toISOString().slice(0, 19);
  const dl = { running: false, error: null, models: {} };  // the demo model download
  // nogpu=1: a PC without an NVIDIA card, nogpu=small: a 2 GB card, as models.setup_models(cpu=no_gpu(...)) lists them
  const DEMO_CPU_WHY = params.get("nogpu") === "small" ? "this computer's graphics card has 2 GB of memory and the big models need 3 GB" : "this computer has no NVIDIA graphics card";
  const DEMO_SLOW = params.get("nogpu") === "small" ? "; slow on this computer" : "; slow without a graphics card";
  const DEMO_CPU_MODELS = (langs) => [
    { name: "small", label: "For this computer", tag: "Needed on this computer", use: "Dictation on the processor: " + DEMO_CPU_WHY, why: DEMO_CPU_WHY,
      size: 4.84e8, required: true, ready: false },
    { name: "large-v3-turbo", label: "Fast", use: "For your English; finds the language in meetings and files" + DEMO_SLOW, size: 1.62e9, required: false, checked: false, ready: false },
    { name: "Systran/faster-whisper-large-v3", label: "Most accurate", use: "Languages the fast one isn't good at; meetings and files in them" + DEMO_SLOW,
      size: 3.09e9, required: false, checked: false, ready: false },
    // dictado-4w7f.5: Swedish ticked, as models.cpu_choices lists it
    ...((langs || demoLangs.join(",")).split(",").includes("sv") ? [{ name: "KBLab/kb-whisper-small", label: "Swedish on this computer",
      use: "KB-Whisper small, free from the National Library of Sweden: Swedish dictation here with far fewer errors (9 instead of 22 in 100 words in a public test). "
        + "Used once downloaded, when Swedish is your only dictation language: it can't write English",
      size: 4.84e8, required: false, checked: false, ready: false }] : [])];
  // keep times (dictado-8db4): keep=0 both Forever, keep=pending days without a yes, keep=list the list open; old=0 nothing old, old=many a long list
  const demoYes = { audio: ["0", "pending", "list"].includes(params.get("keep")) ? 0 : 14, transcripts: 0 };
  const DEMO_OLD = params.get("old") === "0" ? [] : [["Kitchen plans", 412, 3.1e8], ["Budget review with Harbour Works", 398, 5.4e8], ["Course evening", 371, 2.2e8],
    ["Planning week 12", 240, 6.1e8], ["Interview, summer job", 186, 1.4e8], ["Boat club committee", 121, 4.8e8], ["voice-memo-allotment.m4a", 96, 3.6e7], ["Design review", 74, 3.9e8],
    ["Questions for the plumber before the bathroom is taken apart and put back together", 52, 1.1e8], ["Reading group", 41, 5.7e8], ["Weekly check-in", 27, 3.3e8], ["Trip to Uppsala", 19, 2.6e8]];
  if (params.get("old") === "many") DEMO_OLD.unshift(...Array.from({ length: 90 }, (_, i) => [`Weekly ops ${90 - i}`, 420 + (90 - i) * 7, 2.4e8]));
  const demoKeepList = (days) => {
    const asks = Object.keys(days).filter((k) => Number(days[k]) && (!demoYes[k] || Number(days[k]) < demoYes[k])).sort();
    const now = Date.now(), whole = Number(days.transcripts ?? demoYes.transcripts), out = { audio: [], transcripts: [] };
    for (const [title, age, bytes] of DEMO_OLD) {
      const kind = whole && age > whole ? "transcripts" : Number(days.audio) && age > Number(days.audio) ? "audio" : null;
      if (asks.includes(kind)) out[kind].push({ kind, name: `old-${age}`, title, created: new Date(now - age * 864e5).toISOString().slice(0, 19), bytes });
    }
    const agreed = Object.fromEntries(asks.map((k) => [k, Number(days[k])]));
    return { asks, days: agreed, ...out, yes: { ...agreed, folder: "demo" } };
  };
  const DEMO_KEEP = [["0", "Forever"], ["7", "7 days"], ["14", "14 days"], ["30", "30 days"], ["90", "90 days"], ["180", "180 days"], ["365", "1 year"]].map(([value, label]) => ({ value, label }));
  let settings = {
    values: { hotkey: "rctrl", mic: "Anker PowerConf", languages: demoLangs.join(","), extra_languages: demoLangs.filter((c) => !["en", "sv"].includes(c)), sounds: true, overlay: true, live_text: true, insights: params.get("insights") === "1", speech_feedback: false, unmute: true, startup: true,
      meet_mode: "prompt", meet_end: "10", meet_lang: demoMeet[0], meet_langs: demoMeet, on_demand: true, speakers: true, vocabulary: "Göteborg\npyannote", voice_commands: params.get("styles") === "1" && params.get("vc") !== "0", self_corrections: false, command_mode: params.get("cm") === "1", command_key: params.get("cmkey") || "e", command_style_file: params.get("cmstyle") === "1" ? "C:/Users/you/Documents/writing-style.md" : "", voice_phrases: params.get("vp") === "1" ? { line: { en: ["new line", "next line"] }, enter: { en: ["send it", "press enter", "ship it"] } } : {}, voice_langs: params.get("vl") ? params.get("vl").split(",") : [], screen_names: true, read_inside_windows: false, hold_to_talk: false, numpad_enter: false, voice_memory: true, auto_tags: atParam === "1" || atParam === "on", not_call_apps: params.get("never") === "0" ? [] : ["signal", "whatsapp"], not_calls: params.get("never") === "0" ? [] : ["Practice"], no_voice_apps: params.get("never") === "0" ? [] : ["discord"], keep_audio_days: ["0", "list"].includes(params.get("keep")) ? "0" : "14", keep_transcripts_days: "0", update_check: true, auto_update: params.get("auto") === "1", theme: params.get("theme") || "system",
      export_dir: "C:/x/Downloads", export_default: true,
      snippets: [{ trigger: "my email", text: "alex@example.com" }], replacements: [{ heard: "poll request", write: "pull request" }],
      per_app_styles: params.get("styles") === "1",
      app_styles: [
        { kind: "terminal", label: "Terminal", apps: "Windows Terminal, PowerShell, iTerm2, Warp", capital: false, full_stop: false, commands: true },
        { kind: "chat", label: "Chat", apps: "Slack, Teams, WhatsApp, Claude, ChatGPT, and their sites", capital: true, full_stop: false, commands: true },
        { kind: "email", label: "Email", apps: "Outlook, Mail, Thunderbird, Gmail in a browser", capital: true, full_stop: true, commands: true },
        { kind: "other", label: "Everything else", apps: "Word, Notepad, a code editor, any other app", capital: true, full_stop: true, commands: true }] },
    options: {
      hotkeys: [{ value: "rctrl", label: "Right Ctrl (recommended)" }, { value: "scrolllock", label: "Scroll Lock" }, { value: "pause", label: "Pause" }, { value: "f13", label: "F13" }],
      mics: [{ value: "", label: DEFAULT_MIC }, { value: "Headset (Zone Vibe 100)", label: "Zone Vibe 100" }, { value: "Anker PowerConf", label: "Anker PowerConf C20" }],
      languages: [{ value: "en", label: "English" }, { value: "sv", label: "Swedish" }],
      base_languages: ["en", "sv"],
      all_languages: [{ value: "el", label: "Greek" }, { value: "de", label: "German" }, { value: "es", label: "Spanish" }, { value: "fr", label: "French" }],
      meet_modes: [{ value: "prompt", label: "Ask" }, { value: "auto", label: "Start by itself" }, { value: "off", label: "Don't detect" }],
      keep_times: { keep_audio_days: DEMO_KEEP, keep_transcripts_days: DEMO_KEEP },
      call_apps: [["discord", "Discord"], ["facetime", "FaceTime"], ["signal", "Signal"], ["slack", "Slack"], ["teams", "Teams"], ["telegram", "Telegram"], ["webex", "Webex"], ["whatsapp", "WhatsApp"], ["zoom", "Zoom"]].map(([value, label]) => ({ value, label })),
      themes: [{ value: "system", label: MAC ? "Match macOS" : "Match Windows" }, { value: "light", label: "Light" }, { value: "dark", label: "Dark" }],
      meet_ends: [{ value: "5", label: "5 seconds" }, { value: "10", label: "10 seconds" }, { value: "15", label: "15 seconds" }, { value: "30", label: "30 seconds" }, { value: "60", label: "1 minute" }, { value: "120", label: "2 minutes" }],
      meet_langs: [...demoMeet.map((c) => ({ value: c, label: DEMO_LANG_NAMES[c] })),  // only the user's (dictado-607)
        ...(demoMeet.length > 1 ? [{ value: demoMeet.join(","), label: demoMeet.map((c) => DEMO_LANG_NAMES[c]).join(" + ") }] : []), { value: "auto", label: "Detect" }],
    },
    keep_pending: params.get("keep") === "pending" ? ["audio"] : [],
    can_startup: true,
    speakers_addon: params.get("addon") !== "0",
    auto_update_supported: true,
    voice_command_list: [  // like window._voice_command_list: `builtin` per language; get_settings adds `phrases` (dictado-67v)
      { key: "paragraph", what: "Paragraph break", builtin: { en: ["new paragraph"], es: ["nuevo párrafo", "punto y aparte"], sv: ["nytt stycke"] } },
      { key: "line", what: "Line break", builtin: { en: ["new line"], es: ["nueva línea"], sv: ["ny rad"] } },
      { key: "enter", what: "Press Enter after the text (at the very end only)", builtin: { en: ["send it", "press enter"], es: ["envíalo", "enviar"], sv: ["skicka"] } },
      { key: "tab", what: "Press Tab after the text (at the very end only)", builtin: { en: ["next field", "press tab"], es: ["siguiente campo", "pulsa tabulador"], sv: ["nästa fält", "tryck tabb"] } },
      { key: "undo", what: "Take back the last dictation (said on its own)", builtin: { en: ["undo that"], es: ["deshaz eso"], sv: ["ångra det"] } }],
    correction_list: [{ what: "Drops the sentence before it", en: '"scratch that", "delete that", "strike that"', es: '"borra eso", "tacha eso"', sv: '"stryk det", "sudda det"', el: '"σβήσε το", "σβήσ\' το"' },
      { what: "Claude applies the correction", en: '"no wait", "sorry I mean", "sorry I meant", "correction"', es: '"no perdón", "no espera", "perdón quise decir", "corrijo"', sv: '"nej förlåt", "nej vänta", "förlåt jag menar", "rättelse"', el: '"όχι συγγνώμη", "όχι περίμενε", "συγγνώμη εννοώ"' }],
  };
  const history = [
    ...(params.get("failed") === "1" ? [{ ts: iso(1), text: "", pasted: false, failed: true, id: "d0", audio: true }] : []),  // dictado-las5: the engine failed on it
    ...(params.get("longdict") === "1" ? [{ ts: iso(1), text: "Okay, notes for the planning on Monday. First, the release: we said we'd ship the new export before the end of the month, but the review found two problems with how dates are written in other languages, so that moves a week. Second, the onboarding page: the copy is done, the pictures aren't, and nobody owns them yet, so let's pick someone on Monday. Third, the bug list is down to eleven, and four of those are the same crash on old laptops. Let's look at that one together before we split up the rest. And last, the offsite: the venue is booked, the train tickets aren't, so please do that this week. ", target: "notepad.exe", pasted: true, id: "dl1" }] : []),
    { ts: iso(2), text: "Can you check why the deploy failed last night and send me the logs before the standup? ", target: "WindowsTerminal.exe", pasted: true, id: "d1", audio: true },
    { ts: iso(14), text: "Sounds good, let's do Thursday at six. I'll bring the new shoes. ", target: "slack.exe", pasted: true, id: "d2", audio: true },
    { ts: iso(41), text: "Remind me to book the climbing gym for the weekend. ", target: "chrome.exe", pasted: false },
    { ts: iso(60 * 26), text: "The quick brown fox jumps over the lazy dog, then runs back to the barn. ", target: "notepad.exe", pasted: true },
    { ts: iso(60 * 27), text: "Send the draft to Quinta Vell before lunch, she has the numbers. ", target: "slack.exe", pasted: true, id: "d1b" },
  ];
  let t = 0;
  const S = (name, title, mins, status, extra = {}) => ({ name, title, created: iso(mins), status, lang: "sv", lang_name: "Swedish",
    duration_s: 1860, source: "meeting", pct: null, error: null, slow: false, ...extra });
  const rec = params.get("rec") !== "0";
  const demoState = () => window.__demoState ?? params.get("state");  // a test flips the app's state on an open page
  // dictado-4vms: invented tags on a few meetings; ?tags=0: nobody has tagged anything yet
  const tg = (...t) => (params.get("tags") === "0" ? [] : t);
  // dictado-fnnr: each call's calendar event (only the mock reads it), invented; ownco.example is the user's own company
  const OWN = "ownco.example", ev = (title, ...who) => ({ title, emails: who.map((w) => w.includes("@") ? w : `${w}@${OWN}`) });
  const sess = [
    ...(rec ? [S("2026-10-05_1400_retro", "Sprint retro", 12, "recording", { duration_s: null, tags: tg("Weekly ops"), cal: ev("Weekly ops", "kim", "lee") })] : []),
    S("2026-10-05_1130_podcast", "Super Easy Greek 12", 40, "running", { lang: "el", lang_name: "Greek", source: "import", pct: 42, duration_s: 412 }),
    S("2026-10-05_0915_planering", "Planering vecka 41", 60 * 5, "done", { summary: "done", tags: tg("Weekly ops", "Hiring"), cal: ev("Weekly ops", "kim", "lee", "jo") }),
    S("2026-10-04_1600_kund", "Client call", 60 * 22, "done", { lang: "en", lang_name: "English", duration_s: 2710, speakers: "done", speaker_names: { "Speaker 2": "Ana" }, summary: "running", tags: tg("Customer A"),
      cal: ev("Customer A weekly", "ana@customer-a.example", "bo@customer-a.example", "kim") }),
    S("2026-10-03_1000_fallo", "Meeting", 60 * 50, "failed", { error: "CUDA out of memory", duration_s: 300, tags: tg("Customer A"), cal: ev("Customer A weekly", "ana@customer-a.example", "kim") }),
  ];
  // auto tags, like ecoscribe/autotags.py. Off by default (dictado-ng5i.1). ?autotags=1: on, with two rules already made
  // (Settings > Meetings); ?autotags=on: on, no rules yet; ?autotags=paused: the two rules, switched off; ?autotags=off: the
  // default, Settings scrolled to the card (screenshots)
  const atOn = () => settings.values.auto_tags === true;
  const at = { rules: atParam === "1" || atParam === "paused" ? [{ kind: "title", match: "weekly ops", label: "Weekly ops", tag: "Weekly ops" },
    { kind: "domain", match: "customer-a.example", label: "", tag: "Customer A" }] : [], dismissed: [] };
  const tkey = (t) => String(t || "").split(/\s+/).filter(Boolean).join(" ").toLowerCase();
  const atMatch = (rule, x) => (rule.kind === "title" ? tkey(x.cal?.title) === rule.match : (x.cal?.emails || []).some((e) => e.endsWith("@" + rule.match)));
  const atApply = () => {
    let n = 0;
    for (const x of sess) {
      const add = at.rules.filter((rule) => atMatch(rule, x) && !hasTag(x, rule.tag) && x.status !== "recording").map((rule) => rule.tag);
      if (add.length) { x.tags = [...(x.tags || []), ...add]; n++; }
    }
    return n;
  };
  const atOffer = (n, tag) => {
    if (!atOn()) return null;
    const c = find(n)?.cal, k = tkey(c?.title);
    if (!k || at.rules.some((x) => x.kind === "title" && x.match === k && x.tag.toLowerCase() === tag.toLowerCase())
      || at.dismissed.includes(`title|${k}|${tag.toLowerCase()}`)) return null;
    return { title: c.title, tag, others: sess.filter((x) => x.name !== n && tkey(x.cal?.title) === k && !hasTag(x, tag)).length };
  };
  const atSuggest = (n) => {
    if (!atOn()) return null;
    const x = find(n);
    for (const d of new Set((x?.cal?.emails || []).map((e) => e.split("@")[1]))) {
      if (d === OWN || at.dismissed.includes(`domain|${d}`) || at.rules.some((y) => y.kind === "domain" && y.match === d)) continue;
      const name = d.split(".")[0].split("-").map((w) => w[0].toUpperCase() + w.slice(1)).join(" ");
      const tag = sess.flatMap((y) => y.tags || []).find((t) => t.toLowerCase() === name.toLowerCase()) || name;
      if (!hasTag(x, tag)) return { domain: d, tag };
    }
    return null;
  };
  const tagCounts = () => {  // like sessions.tag_counts: most used first, then by name
    const c = {};
    for (const x of sess) for (const t of x.tags || []) c[t] = (c[t] || 0) + 1;
    return Object.entries(c).map(([name, count]) => ({ name, count }))
      .sort((a, b) => b.count - a.count || a.name.toLowerCase().localeCompare(b.name.toLowerCase()));
  };
  const hasTag = (x, t) => (x.tags || []).some((y) => y.toLowerCase() === t.toLowerCase());
  const SEGS = [
    { t0: 4.2, t1: 9.8, text: "Okej, ska vi köra? Jag tänkte att vi börjar med det som inte gick bra.", speaker: "Me" },
    { t0: 10.1, t1: 16.4, text: "Ja, deployen i torsdags tog nästan två timmar och ingen visste varför.", speaker: "Others" },
    { t0: 16.9, t1: 22.0, text: "Det var cachen. Vi glömde att rensa den efter migreringen.", speaker: "Others" },
    { t0: 22.6, t1: 28.3, text: "Bra, då skriver vi in det som en åtgärd till nästa sprint.", speaker: "Me" },
  ];
  const SEGS_MULTI = [
    { t0: 3.1, t1: 8.0, text: "Thanks for joining, everyone. Shall we start with the timeline?", speaker: "Me" },
    { t0: 8.6, t1: 15.2, text: "Yes. The data team needs two more weeks and one more poll request for the export.", speaker: "Speaker 1" },
    { t0: 15.8, t1: 21.0, text: "Two weeks works for us if the format stays the same.", speaker: "Speaker 2" },
    { t0: 21.4, t1: 26.9, text: "I can confirm that on Friday after I talk to legal.", speaker: "Speaker 3" },
    { t0: 27.3, t1: 31.0, text: "Great, I'll open the poll request and we lock the plan today.", speaker: "Me" },
  ];
  const SUMMARY = { kind: "job", checked: 2, total: 3,  // dictado-nl5: what summary.json holds, invented
    summary: "Retro om den långsamma deployen i torsdags: orsaken var cachen efter migreringen.",
    decisions: [{ text: "Rensa cachen efter varje migrering", at: "00:00:16", quote: "Vi glömde att rensa den efter migreringen", checked: true }],
    todos: [{ text: "Skriv in åtgärden i nästa sprint", at: "00:00:22", quote: "då skriver vi in det som en åtgärd", checked: true },
            { text: "Boka en genomgång med plattformsteamet", at: "00:00:25", quote: "vi bokar en genomgång med plattformsteamet", checked: false }],
    open_questions: [] };
  // dictado-xuu: the week's own to-dos by person, invented. ?todos=0: a week with none yet
  const day = (k) => { const d = new Date(now); d.setDate(now.getDate() - k); return d.toISOString().slice(0, 10); };
  const T = (text, k, session, title, extra = {}) => ({ text, at: "00:12:40", checked: true, session, title, day: day(k), key: `${session}/${text.toLowerCase()}`, done: false, ...extra });
  const weeks = [[
    { person: "Ana", items: [T("Send Ana the photos from the trip", 3, "2026-10-04_1600_kund", "Catch-up with Ana", { done: true }),
      T("Book the table for Friday at eight", 3, "2026-10-04_1600_kund", "Catch-up with Ana"),
      T("Ask the landlord about the bike room", 1, "2026-10-05_0915_planering", "Ana, weekend plans", { checked: false })] },
    { person: "Mia and Leo", items: [T("Buy the museum tickets for Saturday", 2, "2026-10-05_0915_planering", "Saturday plans"),
      T("Bring the board game", 2, "2026-10-05_0915_planering", "Saturday plans")] },
    { person: "Tom", items: [T("Read chapter 4 before the next lesson", 0, "2026-10-05_0915_planering", "Lesson 12"),
      T("Practise the past tense, ten sentences", 0, "2026-10-05_0915_planering", "Lesson 12")] },
  ], [
    { person: "Tom", items: [T("Write five sentences with the new words", 8, "2026-10-05_0915_planering", "Lesson 11", { done: true })] },
  ]];
  const todoDone = {};
  const weekOf = (back) => {
    const people = params.get("todos") === "0" ? [] : weeks[back] || [];
    const groups = people.map((g) => ({ ...g, items: g.items.map((i) => ({ ...i, done: todoDone[i.key] ?? i.done })) }));
    const all = groups.flatMap((g) => g.items);
    const mon = new Date(now); mon.setDate(now.getDate() - ((now.getDay() + 6) % 7) - 7 * back);
    const sun = new Date(mon); sun.setDate(mon.getDate() + 6);
    return { start: mon.toISOString().slice(0, 10), end: sun.toISOString().slice(0, 10), people: groups, count: all.length,
      open: all.filter((i) => !i.done).length, calls: new Set(all.map((i) => i.title)).size, enabled: true, back };
  };
  let liveN = 2;
  const notes = { "2026-10-05_1400_retro": "- Is the export date firm?\n- Ask legal about the format" };
  const find = (n) => sess.find((s) => s.name === n);
  const segsNow = {}, segsBefore = {};  // dictado-9lo: the demo transcripts, which the Replace list changes
  const segsFor = (n) => segsNow[n] || (segsNow[n] = (n.endsWith("kund") ? SEGS_MULTI : SEGS).map((x) => ({ ...x })));
  const replaceIn = (n) => {  // like text.replace_counted: whole words, any case, longest first, real changes counted
    const rep = Object.fromEntries(settings.values.replacements.map((p) => [p.heard.toLowerCase().split(/\s+/).join(" "), p.write]));
    const keys = Object.keys(rep).sort((a, b) => b.length - a.length), counts = {};
    if (!keys.length) return { segs: segsFor(n), counts };
    const alt = keys.map((k) => k.split(" ").map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("\\s+")).join("|");
    const rx = new RegExp(`(?<![\\p{L}\\p{N}_])(${alt})(?![\\p{L}\\p{N}_])`, "giu");
    const segs = segsFor(n).map((x) => ({ ...x, text: x.text.replace(rx, (m) => {
      const k = m.toLowerCase().split(/\s+/).join(" ");
      if (m !== rep[k]) counts[k] = (counts[k] || 0) + 1;
      return rep[k];
    }) }));
    return { segs, counts, rep };
  };
  const total = (counts) => Object.values(counts).reduce((a, b) => a + b, 0);
  // dictado-gb25: &state=stopped, or window.__demoState set by a test, is an app that isn't running: nothing live, and
  // the meetings it left mid-way are paused (like Api.meetings_state and Api._row)
  const stoppedNow = () => demoState() === "stopped";
  const MID_WAY = new Set(["recording", "stopping", "finalizing", "running", "downloading"]);
  const row = (x) => (x && stoppedNow() && MID_WAY.has(x.status) ? { ...x, paused: true } : x);
  // dictado-8db4: audio=deleted a keep time took the audio, audio=none it has none; voices=all / app: off in Settings
  const demoQuiet = new Set(), demoOff = (n) => (["all", "app"].includes(params.get("voices")) ? params.get("voices") : demoQuiet.has(n) ? "meeting" : null);
  const kept = (x) => x && ({ ...x, audio: !["deleted", "none"].includes(params.get("audio")), audio_removed: params.get("audio") === "deleted" ? iso(60 * 24 * 14) : null, voices_off: demoOff(x.name) });
  const mstate = () => (stoppedNow() ? { meeting: null, job: null, queue: [], app: "stopped", left: sess.some((x) => MID_WAY.has(x.status)) }
    : { meeting: rec && find("2026-10-05_1400_retro")?.status === "recording"
      ? { name: "2026-10-05_1400_retro", app: "ms-teams", lang: "sv", started: iso(12), status: "recording" } : null, job: null, queue: [], app: "running" });
  return {
    list_sessions: async (q, tag) => ({ state: mstate(), tags: tagCounts(), items: sess.filter((s) => (!tag || hasTag(s, tag))
      && (!q || [s.title, ...(s.tags || [])].some((x) => x.toLowerCase().includes(q.toLowerCase())))).map(row) }),
    set_tags: async (n, tags) => {  // like sessions.normalize_tags, and another meeting's spelling wins
      const known = sess.filter((x) => x.name !== n).flatMap((x) => x.tags || []), out = [];
      for (let t of tags) {
        t = String(t).replace(/[\u0000-\u001f\u007f]/g, " ").replace(/\s+/g, " ").trim().slice(0, 40).trim();
        if (!t || out.some((y) => y.toLowerCase() === t.toLowerCase())) continue;
        out.push(known.find((y) => y.toLowerCase() === t.toLowerCase()) || t);
        if (out.length >= 10) break;
      }
      const before = find(n).tags || [], added = out.filter((t) => !before.some((y) => y.toLowerCase() === t.toLowerCase()));
      find(n).tags = out; window.__tags = out;
      return { ok: true, tags: out, offer: added.length ? atOffer(n, added[added.length - 1]) : null };
    },
    set_session_voices: async (n, on) => { if (["all", "app"].includes(demoOff(n))) return { ok: false, error: "It's off in Settings › Meetings." };
      if (on) demoQuiet.delete(n); else demoQuiet.add(n); return { ok: true, voices_off: demoOff(n) }; },
    get_session: async (n) => ({ session: kept(row(find(n))), segments: find(n)?.status !== "done" ? [] : segsFor(n), autotag: atSuggest(n),
      exports: ["transcript.txt"], notes: notes[n] || "", summary: find(n)?.summary === "done" ? SUMMARY : null }),
    autotag_title: async (n, tag) => {
      if (!atOn()) return { ok: false, error: "Auto tags are off. Turn them on in Settings > Meetings." };
      at.rules.push({ kind: "title", match: tkey(find(n).cal.title), label: find(n).cal.title, tag }); window.__atRules = at.rules;
      return { ok: true, tags: find(n).tags, count: atApply() };
    },
    autotag_domain: async (n, domain, tag) => {
      if (!atOn()) return { ok: false, error: "Auto tags are off. Turn them on in Settings > Meetings." };
      at.rules.push({ kind: "domain", match: domain, label: "", tag }); window.__atRules = at.rules;
      const count = atApply();
      return { ok: true, tags: find(n).tags, count: Math.max(0, count - 1) };
    },
    dismiss_autotag: async (kind, match, tag = "") => {
      at.dismissed.push(kind === "title" ? `title|${tkey(match)}|${tag.toLowerCase()}` : `domain|${match}`); window.__atDismissed = at.dismissed;
      return { ok: true };
    },
    autotag_rules: async () => ({ rules: at.rules.map((x) => ({ ...x })), on: atOn() }),
    remove_autotag_rule: async (kind, match, tag) => {
      at.rules = at.rules.filter((x) => !(x.kind === kind && x.match === match && x.tag === tag)); window.__atRules = at.rules;
      return { ok: true, rules: at.rules, on: atOn() };
    },
    voices_info: async () => window.__noVoices ? { count: 0, names: [], on: true } : { count: 2, names: ["Ana", "Tom"], on: true },
    crashes: async () => (params.get("crash") === "1" ? { items: [{ name: "2026-10-06_140325", when: "2026-10-06 140325", exit: MAC ? "unknown" : "0xC0000005 (access violation)" }], gave_up: false } : { items: [], gave_up: false }),
    copy_crash_report: async () => ({ ok: true }), dismiss_crash: async () => ({ ok: true }),
    update_notice: async () => {  // update=1 offer, dl downloading, ready, failed (dictado-nmo); ask the pop-up,
      // installing, call (a call records: Finish the call first), dlerr (the download stopped), pressed (downloading after
      // Install now), installbusy (the Installing screen waits for a job), quitdl / quitbusy (the last Quit couldn't
      // install), stopped (the app isn't running: Install now says so) (dictado-9zeo.1)
      const u = params.get("update");
      if (!u || window.__updDismissed) return {};
      const n = { version: "1.18.0", url: "https://github.com/ErikBros/ecoscribe/releases/tag/v1.18.0",
        highlights: params.get("hl") === "0" ? [] : ["Share in Slack", "Meetings in another language", "Voice commands"] };
      if (window.__updForce) return { ...n, ...window.__updForce };  // the smoke test moves the state on
      const inCall = u === "call" && !window.__updCallOver;
      if (window.__updNow) return { ...n, in_call: inCall, ...(["1", "dl", "dlerr"].includes(u) ? { install: "downloading", pct: 42, pressed: true } : { install: "installing" }) };
      const later = window.__updLater === n.version;
      const st = { 1: { install: "offer" }, dl: { install: "downloading", pct: 42 }, ready: { install: "ready" }, failed: { install: "failed" },
        ask: { install: "ready", ask: !later }, installing: { install: "installing" }, call: { install: "ready", ask: !later },
        dlerr: { install: "downloading", pct: 42, error: "The download stopped: no connection to GitHub.", retry_at: Date.now() / 1000 + 1800 },
        pressed: { install: "downloading", pct: 42, pressed: true }, installbusy: { install: "installing", waiting: "busy" },
        quitdl: { install: "downloading", pct: 42, quit: "downloading" }, quitbusy: { install: "ready", quit: "busy" },
        stopped: { install: "ready" },
      }[u] || { install: "offer" };
      return { ...n, ...st, in_call: inCall };
    },
    install_update_now: async (v) => {
      if (params.get("update") === "call" && !window.__updCallOver) { window.__updTried = v; return { ok: false, blocked: "call" }; }
      if (params.get("update") === "stopped") { window.__updTried = v; return { ok: false, stopped: true }; }
      window.__updNow = v; return { ok: true };
    },
    update_later: async (v) => { window.__updLater = v; return { ok: true }; },
    open_update: async () => { window.__updOpened = true; return { ok: true }; },
    open_guide: async (p, s) => { window.__guide = p + (s ? "#" + s : ""); return { ok: true }; },
    dismiss_update: async (v) => { window.__updDismissed = v; return { ok: true }; },
    whats_new: async () => (params.get("new") && !window.__newDismissed ? { version: "1.28.0", url: "https://github.com/ErikBros/ecoscribe/releases/tag/v1.28.0", items: [
      { title: "Tags on meetings", text: "label a meeting, for example by customer or recurring call, then pick a tag above the list to see only those.",
        show: { page: "reuniones", y: .2, spots: [["#r-tags", "Click a tag to see only those meetings."], ["#r-list > li", "Open a meeting and add a tag under its title."]] } },
      { title: "What's new on Home", text: "after an update, this card says what the new version brings." },
      { title: "Share in Slack", text: "a meeting's Share menu copies the transcript as a Markdown file and opens Slack. Paste it in a chat to attach it." },
      { title: "Meetings in another language", text: "when a call sounds like a different language than the one picked, Ecoscribe offers to switch." },
      { title: "Voice commands", text: "pick the languages they work in." },
      { title: "Auto tags", text: "rules tag past and new meetings. Off until you turn it on in Settings > Meetings.",
        show: { page: "ajustes", card: "autotags", y: .75, spots: [["#at-head", "Turn auto tags on here. Then tagging a meeting offers to tag the rest of the series."]] } }] } : {}),
    dismiss_whats_new: async () => { window.__newDismissed = true; return { ok: true }; },
    open_release_notes: async () => { window.__notesOpened = true; return { ok: true }; },
    copy_debug_info: async () => ({ ok: true }), open_logs_folder: async () => ({ ok: true }),
    save_export: async (name, fmt) => { window.__exported = fmt; return { ok: true, path: "C:/x/Downloads/t." + fmt, name: "t." + fmt, folder: "Downloads" }; },
    show_export: async (p) => { window.__revealed = p; return { ok: true }; },
    pick_export_dir: async () => ({ ok: true, export_dir: "D:/Transcripts", export_default: false }),
    set_export_dir: async (p) => ({ ok: true, export_dir: p || "C:/x/Downloads", export_default: !p }),
    google_calendar: async () => ({ connected: !!window.__gcal, client: true }),
    connect_google: async () => { window.__gcal = true; return { ok: true, today: 3, now: "Weekly sync" }; },
    disconnect_google: async () => { window.__gcal = false; return { ok: true }; },
    test_calendar: async (u) => (u ? { ok: true, today: 4, now: "Sprint retro" } : { ok: false, error: "Paste the secret address in iCal format first." }),
    forget_voices: async () => { window.__noVoices = true; return { ok: true }; },
    claude_app: async () => ({ connected: !!window.__claude, frozen: true }),
    connect_claude_app: async () => { window.__claude = true; return { ok: true, files: ["C:/x/claude_desktop_config.json"] }; },
    save_notes: async (n, text) => { notes[n] = text; window.__notes = notes; return { ok: true }; },
    get_live: async (n, since) => {  // a meeting that keeps talking: the 4 lines again, later on
      liveN += 1;
      const lines = [];
      for (let i = since; i < liveN; i++) { const x = SEGS[i % SEGS.length], k = Math.floor(i / SEGS.length) * 30; lines.push({ ...x, t0: x.t0 + k, t1: x.t1 + k }); }
      return { lines, next: Math.max(since, liveN), session: kept(row(find(n))), notes: notes[n] || "", autotag: atSuggest(n) };
    },
    meetings_state: async () => mstate(),
    start_meeting: async () => ({ ok: true, dir: "C:/x/2026-10-05_1400_retro" }),
    meeting_sources: async () => {  // dictado-s1a; &src=mic or &src=system: that one silent, the call on another device
      const bad = params.get("src") || "";
      return { ok: true, call: { app: "Teams", mic: "Microphone (Jabra Evolve2 65)", out: "Headphones (Jabra Evolve2 65)" },
        mic: bad === "mic" ? { name: "Microphone (Realtek Audio)", level: 0, quiet_s: 95 } : { name: "Microphone (Jabra Evolve2 65)", level: 0.021, quiet_s: 0 },
        system: bad === "system" ? { name: "Speakers (Realtek Audio)", level: 0, quiet_s: 140 } : { name: "Headphones (Jabra Evolve2 65)", level: 0.0009, quiet_s: 4 } };
    },
    use_meeting_source: async (kind, device) => { window.__srcSwitched = [kind, device]; return { ok: true }; },
    set_meeting_lang: async (lang) => { const s = find("2026-10-05_1400_retro"); if (s) s.lang = lang; window.__lang = lang; return { ok: true }; },
    stop_meeting: async () => { const s = find("2026-10-05_1400_retro"); if (s) s.status = "finalizing"; return { ok: true }; },
    save_later: async () => { window.__savedLater = (window.__savedLater || 0) + 1; return { ok: true }; },
    import_files: async (paths) => { window.__imported = paths; return { ok: true, queued: paths.length }; },
    pick_files: async () => ({ paths: [] }),
    pick_style_file: async () => ({ path: "C:/Users/you/Documents/writing-style.md" }),  // dictado-jq7p
    open_style_file: async (p) => { window.__styleOpened = p; return { ok: true }; },
    rename_session: async (n, title) => { find(n).title = title; return { ok: true }; },
    rename_speaker: async (n, label, name) => { const s = find(n); s.speaker_names = { ...(s.speaker_names || {}) };
      if (name) s.speaker_names[label] = name; else delete s.speaker_names[label]; window.__renamed = [label, name]; return { ok: true, names: s.speaker_names }; },
    delete_session: async (n) => { sess.splice(sess.indexOf(find(n)), 1); return { ok: true }; },
    open_folder: async () => ({ ok: true }),
    replace_preview: async (n) => {
      const { counts, rep } = replaceIn(n);
      const pairs = Object.entries(counts).map(([heard, k]) => ({ heard, write: rep[heard], n: k })).sort((a, b) => b.n - a.n);
      return { ok: true, places: total(counts), pairs, empty: !settings.values.replacements.length, undo: !!segsBefore[n] };
    },
    apply_replacements: async (n) => {
      if (!settings.values.replacements.length) return { ok: false, error: "Your Replace list is empty: add pairs in Settings › Words." };
      const { segs, counts } = replaceIn(n), places = total(counts);
      if (places) { segsBefore[n] = segsFor(n); segsNow[n] = segs; }
      window.__replaced = places;
      return { ok: true, places };
    },
    undo_replacements: async (n) => {
      if (!segsBefore[n]) return { ok: false, error: "There's nothing to undo." };
      segsNow[n] = segsBefore[n]; delete segsBefore[n]; window.__undone = n;
      return { ok: true };
    },
    copy_transcript: async () => ({ ok: true }),
    week_todos: async (back) => weekOf(back || 0),
    todo_done: async (key, done) => { todoDone[key] = !!done; window.__todoDone = [key, !!done]; return { ok: true }; },
    share_slack: async (name) => { window.__slacked = name; return { ok: true, file: "Weekly planning · Ana, Bo · 42 min.md", people: ["Ana", "Bo"] }; },
    email_participants: async (name, how) => {  // ?noguests=1: a call with no invite and no calendar (dictado-qxr)
      window.__emailed = name; window.__emailHow = how || "";
      if (how === "calendar" || (how !== "draft" && params.get("noguests") === "1"))
        return { ok: true, to: [], via: "calendar", day: (find(name)?.created || "2026-10-05").slice(0, 10), chars: 9000 };
      return { ok: true, to: params.get("noguests") === "1" ? [] : ["ana@example.com", "bo@example.com"], inline: false, chars: 9000, via: "draft" };
    },
    get_status: async () => (demoState() === "stopped" ? { state: "stopped", alive: false, version: "1.1.0" }
      : { state: demoState() || "ready", alive: true, device: "cuda", model: "large-v3-turbo", mic: "Microphone (Anker PowerConf C20", languages: settings.values.languages.split(","), hotkey: "rctrl", version: "1.1.0",
          ...(params.get("gpurt") === "downloading" ? { device: "cpu", gpu_runtime: { state: "downloading", version: 1, done: 214e6, total: 476e6 } }
            : params.get("gpurt") === "failed" ? { device: "cpu", gpu_runtime: { state: "failed", version: 1, error: "no connection", retry_s: 300 } } : {}) }),
    start_app: async () => { window.__started = (window.__started || 0) + 1; return { ok: true }; },
    remember_page: async (p) => { window.__remembered = p; return true; },
    restart_app: async () => ({ ok: true }),
    get_settings: async () => {
      const out = JSON.parse(JSON.stringify(settings));
      for (const r of out.voice_command_list) {  // the user's phrases over the built-in ones, as the window gets them
        r.phrases = { ...r.builtin, ...((out.values.voice_phrases || {})[r.key] || {}) };
        for (const [l, ps] of Object.entries(r.phrases)) if (ps.length) r[l] = ps.map((p) => `"${p}"`).join(", ");
      }
      return out;
    },
    check_command_key: async (v, hk) => {  // dictado-a1d, like window.check_command_key
      const k = String(v).toLowerCase().replace(`${hk}+`, "");
      if (/^[a-z0-9]$/.test(k) && !hk.includes("+") && !"lr".includes(k)) return { ok: true, value: k, label: `${hotkeyLabel(hk)} + ${k.toUpperCase()}` };
      if (/^(ctrl|alt|shift|win)\+/.test(k) && k !== hk && !/^ctrl\+[cvxzyasfpwnt]$/.test(k)) return { ok: true, value: k, label: hotkeyLabel(k) };
      return { ok: false, error: `${hotkeyLabel(k)} can't start Command mode: hold ${hotkeyLabel(hk)} and press a letter, or press a combo like Ctrl+Shift+E` };
    },
    check_hotkey: async (v) => (/^(ctrl\+[cvxzyasfpwnt]|alt\+tab|[a-z0-9])$/.test(v) ? { ok: false, error: `${v} is not allowed` }
      : { ok: true, value: v, label: hotkeyLabel(v) }),
    keep_preview: async (audio, transcripts) => ({ ok: true, ...demoKeepList({ audio, transcripts }) }),
    save_settings: async (v) => {
      const was = atOn(), { keep_ok: ok, ...rest } = v, picked = Object.entries(KEEP).filter(([, key]) => key in v);
      if (picked.length) {  // dictado-8db4, like window.save_settings: refused with its list until it carries that list's yes
        const list = demoKeepList(Object.fromEntries(picked.map(([k, key]) => [k, v[key]])));
        if (list.asks.some((k) => ok?.[k] !== list.yes[k])) return { ok: false, needs_keep_ok: true, keep: list };
        for (const [k, key] of picked) demoYes[k] = Number(v[key]);
        settings.keep_pending = settings.keep_pending.filter((k) => !picked.some(([p]) => p === k));
      }
      Object.assign(settings.values, rest);
      if (atOn() && !was) atApply();  // dictado-ng5i.1: switched on, the rules tag past meetings at once
      return { ok: true, restarting: true };
    },
    mic_test_start: async () => ({ device: "Microphone (Anker PowerConf C20", fell_back: false }),
    mic_test_level: async () => { t += 1; return Math.abs(Math.sin(t / 3)) * 0.08; },
    mic_test_stop: async () => ({ ok: true }),
    history_stamp: async () => String(history.length) + ":" + (history[0]?.ts || ""),
    get_history: async (limit, q) => {
      const items = history.filter((r) => !q || r.text.toLowerCase().includes(q.toLowerCase()));
      return { items, stats: { total: 312, total_words: 4210, today_words: 152 } };
    },
    copy_text: async () => ({ ok: true }),
    get_insights: async (days) => { const d = demoInsights(days); if (window.__wpm) d.totals.typing_wpm = window.__wpm; return d; },
    set_typing_wpm: async (n) => { window.__wpm = Math.max(10, Math.min(200, Math.round(n) || 40)); return { ok: true, typing_wpm: window.__wpm }; },
    delete_dictation: async (id, ts) => {
      const i = history.findIndex((x) => (id ? x.id === id : x.ts === ts));
      if (i >= 0) history.splice(i, 1);
      window.__deletedDictation = id || ts;
      return { ok: true, gone: i >= 0 };
    },
    edit_dictation: async (id, ts, text) => {  // dictado-1ph: the demo learns the one name it knows
      const r = history.find((x) => (id ? x.id === id : x.ts === ts));
      if (!r) return { ok: false, error: "That dictation isn't in the history any more." };
      const before = r.text; r.text = text; window.__edited = text;
      return { ok: true, text, learn: /Quintavelle/.test(text) && !/Quintavelle/.test(before) ? [{ kind: "word", write: "Quintavelle" }] : [] };
    },
    learn_word: async (kind, write, heard) => { window.__learned = [kind, write, heard || ""]; return { ok: true }; },
    add_word: async (w) => { settings.values.vocabulary += "\n" + w; window.__added = w; return { ok: true }; },
    insights_for_claude: async () => ({ ok: true, chars: 5120 }),
    clear_history: async () => { history.length = 0; return { ok: true }; },
    open_log: async () => ({ ok: true }),
    get_welcome: async () => ({ done: params.get("welcome") !== "1" }),
    get_theme: async () => ({ theme: settings.values.theme }),
    window_theme: async () => ({ ok: true }),
    finish_welcome: async () => ({ ok: true }),
    setup_info: async (langs) => {
      const big = (langs || "").split(",").some((c) => c && !["en", "es", "de", "fr"].includes(c));
      if (["1", "small"].includes(params.get("nogpu"))) return { models: DEMO_CPU_MODELS(langs), permissions: [] };
      return { models: [
        { name: "large-v3-turbo", label: "Fast", use: "For your English; finds the language in meetings and files", size: 1.62e9, required: !big, ready: params.get("models") === "ready" },
        { name: "Systran/faster-whisper-large-v3", label: "Most accurate", use: "Languages the fast one isn't good at; meetings and files in them", size: 3.09e9, required: big, ready: false }],
      permissions: MAC ? [{ key: "microphone", label: "Microphone", granted: true }, { key: "accessibility", label: "Accessibility", granted: false },
        { key: "input", label: "Input Monitoring", granted: false, ask: true }]
        : LINUX && params.get("access") === "0" ? [{ key: "keyboard", label: "Dictation key", granted: false, ask: true },
          { key: "typing", label: "Typing into apps", granted: true, ask: true }] : [],
      fix_command: LINUX ? "sudo usermod -aG input $USER" : "" };
    },
    setup_models_start: async (names) => {
      dl.models = Object.fromEntries(names.map((n) => [n, { done: 0, total: n === "small" || n.endsWith("kb-whisper-small") ? 4.84e8 : n.includes("turbo") ? 1.62e9 : 3.09e9, ready: false }]));
      dl.running = true; dl.error = null;
      return JSON.parse(JSON.stringify(dl));
    },
    setup_models_progress: async () => {  // each poll moves the demo download along
      for (const m of Object.values(dl.models)) if (!m.ready && dl.running) { m.done = Math.min(m.total, m.done + m.total / 4); m.ready = m.done >= m.total; break; }
      dl.running = Object.values(dl.models).some((m) => !m.ready);
      return JSON.parse(JSON.stringify(dl));
    },
    open_permission: async (k) => { window.__perm = k; return { ok: true }; },
    retry_dictation: async (id, lang) => {  // the demo "hears" it again in the asked language
      const r = history.find((x) => x.id === id);
      if (!r) return { ok: false, error: "That dictation's audio isn't kept any more." };
      r.text = lang === "sv" ? "Kan du kolla varför deployen misslyckades i går? " : r.failed ? "The meeting room is free after two. " : r.text.replace("Can you", "Could you");
      delete r.failed;
      r.lang = lang || "en"; r.retried = true;
      return { ok: true, text: r.text, lang: r.lang };
    },
    models_info: async () => (["1", "small"].includes(params.get("nogpu")) ? { models: DEMO_CPU_MODELS().map((m) => {
      // kb=ready: KB-Whisper small downloaded; with Swedish alone it is the one in use (models.cpu_model, dictado-4w7f.5)
      const kb = m.name === "KBLab/kb-whisper-small", kbReady = params.get("kb") === "ready", svOnly = demoLangs.join(",") === "sv";
      const used = kbReady && svOnly && (kb || m.name === "small") ? kb : m.required;
      return { ...m, ready: m.required || (kb && kbReady), required: used, disk: m.size };
    }) } : { models: [
      { name: "large-v3-turbo", label: "Fast", use: "For your English; finds the language in meetings and files", size: 1.62e9, required: true, ready: !window.__deleted, disk: 1.62e9 },
      { name: "Systran/faster-whisper-large-v3", label: "Most accurate", use: "Languages the fast one isn't good at; meetings and files in them", size: 3.09e9, required: false,
        ready: !!(dl.models["Systran/faster-whisper-large-v3"] || {}).ready, disk: 3.09e9 }] }),
    delete_model: async (name) => { window.__deleted = name; return { ok: true }; },
  };
}

let api = null;
function getApi() {
  if (params.get("demo") === "1" || !window.pywebview) return demoApi();
  return window.pywebview.api;
}

/* ---------------------------------------------------------------- helpers */
// Text for a piece of HTML: every name from outside the page (a device, app, model, language, key, error) goes through
// this, or into textContent; it shows as typed, in an attribute too
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
function toast(msg, ms = 2600) {
  const el = $("#toast");
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(toast._t);
  toast._t = setTimeout(() => (el.hidden = true), ms);
}
const UNDO_MS = Number(params.get("undo_ms")) || 5000;  // smoke tests wait less
function toastUndo(msg, onUndo, ms = UNDO_MS) {  // a toast with Undo (dictado-vfo); false when it times out
  return toastAction(msg, "Undo", onUndo, ms);
}
function toastAction(msg, label, onClick, ms) {  // a toast with one button: true when it was clicked
  const el = $("#toast");
  el.textContent = msg + " ";
  const b = document.createElement("button");
  b.type = "button"; b.className = "toast-btn"; b.textContent = label;
  el.append(b);
  el.hidden = false;
  clearTimeout(toast._t);
  return new Promise((done) => {
    b.onclick = () => { clearTimeout(toast._t); el.hidden = true; onClick(); done(true); };
    toast._t = setTimeout(() => { el.hidden = true; done(false); }, ms);
  });
}
async function download(name, fmt) {  // dictado-yq9: say where it went, with Open folder
  const out = await api.save_export(name, fmt);
  if (!out.ok) { toast(out.error || "Couldn't export."); return; }
  toastAction(`In ${out.folder}: ${out.name}`, "Open folder", () => api.show_export(out.path), 6000);
}
function prettyMic(n) {
  const m = /^[^(]*\((.+?)\)?$/.exec(n || "");
  return m ? m[1].trim() : (n || "");
}
function fmtNum(n) { return Number(n || 0).toLocaleString("en-GB"); }
function appName(exe) {
  const m = { "windowsterminal.exe": "Terminal", "slack.exe": "Slack", "chrome.exe": "Chrome", "msedge.exe": "Edge",
    "code.exe": "VS Code", "teams.exe": "Teams", "ms-teams.exe": "Teams", "notepad.exe": "Notepad", "firefox.exe": "Firefox",
    "obsidian.exe": "Obsidian", "outlook.exe": "Outlook", "olk.exe": "Outlook", "python.exe": "Python", "pythonw.exe": "Python",
    "explorer.exe": "File Explorer", "winword.exe": "Word", "excel.exe": "Excel", "powerpnt.exe": "PowerPoint",
    "whatsapp.exe": "WhatsApp", "whatsapp.root.exe": "WhatsApp", "chatgpt.exe": "ChatGPT", "vlc.exe": "VLC" };
  if (!exe) return "";
  const known = m[exe.toLowerCase()];
  if (known) return known;
  // anything else as words: "SnippingTool.exe" -> "Snipping Tool", "discord" -> "Discord" (dictado-d4h)
  const base = exe.replace(/\.exe$/i, "").replace(/[_-]+/g, " ").replace(/([a-z])([A-Z])/g, "$1 $2").trim();
  return base.charAt(0).toUpperCase() + base.slice(1);
}
function when(ts) {
  if (!ts) return "";
  const d = new Date(ts);
  if (isNaN(d)) return "";
  const today = new Date();
  const hm = d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  if (d.toDateString() === today.toDateString()) return `Today, ${hm}`;
  const y = new Date(today); y.setDate(today.getDate() - 1);
  if (d.toDateString() === y.toDateString()) return `Yesterday, ${hm}`;
  return d.toLocaleDateString("en-GB", { day: "numeric", month: "short" }) + `, ${hm}`;
}
async function copy(text, btn) {
  await api.copy_text(text);
  if (btn) {
    const old = btn.textContent;
    btn.textContent = "Copied";
    btn.classList.add("done");
    setTimeout(() => { btn.textContent = old; btn.classList.remove("done"); }, 1400);
  }
}

/* ---------------------------------------------------------------- navigation */
const PAGES = ["inicio", "reuniones", "historial", "insights", "ajustes"];
let current = null;
let remembered = null;
function rememberPage() {  // dictado-uwga: Python keeps it, so a Linux install reopens the window here
  const here = current === "reuniones" && r.open ? `reuniones/${r.open}` : current;
  if (!here || here === remembered || !api.remember_page) return;
  remembered = here;
  api.remember_page(here).catch(() => {});
}
async function show(page) {
  let card = null;  // "ajustes/claude": Settings, scrolled to that card, which lights up (dictado-1b7)
  if (page && page.startsWith("ajustes/")) { card = page.slice("ajustes/".length); page = "ajustes"; }
  if (page && page.startsWith("inicio/")) { card = page.slice("inicio/".length); page = "inicio"; }  // "inicio/todos" (dictado-xuu)
  if (page && page.startsWith("reuniones/")) { r.open = page.slice("reuniones/".length); r.next = 0; r.status = null; r.tagsShown = null; $("#r-segs").innerHTML = ""; page = "reuniones"; }
  if (!PAGES.includes(page)) page = "inicio";
  if (current === "ajustes" && page !== "ajustes") await stopMicTest();
  current = page;
  $("#side-status").hidden = page === "inicio";  // Home's hero says it (dictado-9jf)
  paintSideStart();
  for (const p of PAGES) $(`#page-${p}`).hidden = p !== page;
  for (const b of $$(".nav-item")) b.classList.toggle("active", b.dataset.page === page);
  if (page === "inicio") await renderInicio();
  if (page === "reuniones") await renderReuniones();
  if (page === "historial") await renderHistory();
  if (page === "insights") await renderInsights();
  if (page === "ajustes") await renderSettings();
  const el = card && $(`[data-card="${card}"]`);
  if (el) {
    if (el.dataset.sec && window.__secShow) window.__secShow(el.dataset.sec);  // its Settings tab
    el.scrollIntoView?.({ block: "start" });
    el.classList.remove("card-lit"); void el.offsetWidth; el.classList.add("card-lit");
  }
  rememberPage();
}

/* ---------------------------------------------------------------- insights (dictado-3je) */
let iDays = null;
const SVGNS = "http://www.w3.org/2000/svg";
const langName = (c) => {
  if (c === "mixed") return "Mixed languages";
  try { return new Intl.DisplayNames(["en"], { type: "language" }).of(c); } catch { return c; }
};
function svgEl(tag, attrs) {
  const e = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, v);
  return e;
}
function tip(e, title, lines) {  // title first (the week, day or hour), then one value per line (dictado-9bl.2)
  const t = $("#i-tip");
  if (!e) { t.hidden = true; return; }
  t.textContent = "";
  const b = document.createElement("strong"); b.textContent = title; t.append(b);
  for (const line of lines || []) { const l = document.createElement("span"); l.textContent = line; t.append(l); }
  t.hidden = false;
  const r = e.target.getBoundingClientRect();
  const x = e.clientX || r.left + r.width / 2, y = e.clientY || r.top;
  t.style.left = `${Math.min(window.innerWidth - t.offsetWidth - 8, x + 12)}px`;
  t.style.top = `${y - t.offsetHeight - 10}px`;
}
/* Columns, one series: thin bars (<= 24 px), 4 px rounded tops square at the baseline, a hairline
   baseline, a few tick labels, and a hover / focus readout per column (dataviz). Drawn at the chart's own
   width, so the labels stay small however wide the card is (dictado-9bl). */
function columns(el, data, tickEvery) {
  el.textContent = "";
  const W = Math.round(el.clientWidth) || 320, H = 118, top = 6, base = 96, slot = W / data.length;
  const bw = Math.min(24, slot * 0.62), max = Math.max(1, ...data.map((d) => d.value));
  const svg = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": el.dataset.label || "" });
  data.forEach((d, i) => {
    const x = i * slot + (slot - bw) / 2, h = d.value ? Math.max(2, (base - top) * d.value / max) : 0;
    const hit = svgEl("rect", { x: i * slot, y: top, width: slot, height: base - top, class: "hit", tabindex: 0 });
    const show = (e) => tip(e, d.tipTitle, d.tipLines);
    hit.addEventListener("pointermove", show); hit.addEventListener("focus", show);
    hit.addEventListener("pointerleave", () => tip(null)); hit.addEventListener("blur", () => tip(null));
    svg.append(hit);
    if (h > 0) {
      const r = Math.min(4, bw / 2, h);
      svg.append(svgEl("path", { class: d.dim ? "bar dim" : "bar",
        d: `M${x},${base}V${base - h + r}Q${x},${base - h} ${x + r},${base - h}H${x + bw - r}Q${x + bw},${base - h} ${x + bw},${base - h + r}V${base}Z` }));
    } else svg.append(svgEl("g"));
    if (tickEvery(i)) {
      const t = svgEl("text", { x: i * slot + slot / 2, y: base + 16, "text-anchor": "middle", class: "tick" });
      t.textContent = d.label; svg.append(t);
    }
  });
  svg.append(svgEl("line", { x1: 0, x2: W, y1: base + 0.5, y2: base + 0.5, class: "base" }));
  el.append(svg);
}
function hbars(el, items, scale) {  // scale: the full bar's value (100 for a share); default the biggest
  el.textContent = "";
  const box = document.createElement("div"); box.className = "i-hbars";
  const max = scale || Math.max(1, ...items.map((x) => x.value));
  for (const it of items) {
    const row = document.createElement("div"); row.className = "i-hbar";
    const name = document.createElement("span"); name.className = "i-hbar-name"; name.textContent = it.name; name.title = it.name;
    const track = document.createElement("span"); track.className = "i-hbar-track";
    const fill = document.createElement("span"); fill.className = "i-hbar-fill"; fill.style.display = "block";
    fill.style.width = `${Math.max(1.5, 100 * it.value / max)}%`; track.append(fill);
    const val = document.createElement("span"); val.className = "i-hbar-val"; val.textContent = it.label;
    row.append(name, track, val); box.append(row);
  }
  el.append(box);
}
function iChip(text, count, title) {
  const c = document.createElement("span"); c.className = "i-chip";
  c.append(document.createTextNode(text));
  if (count != null) { const b = document.createElement("b"); b.textContent = `×${count}`; c.append(b); }
  if (title) c.title = title;
  return c;
}
function weekly(el, weeks, has, value, lines) {  // dictado-9bl.5: from the first week with data, every week labelled
  const first = weeks.findIndex(has), shown = first < 0 ? weeks.slice(-1) : weeks.slice(first), n = shown.length;
  columns(el, shown.map((w, i) => {
    const now = i === n - 1;
    return { value: has(w) ? value(w) : 0, dim: !now, label: now ? "This week" : shortDate(w.week),
      tipTitle: now ? `This week (from ${shortDate(w.week)})` : `Week of ${shortDate(w.week)}`, tipLines: lines(w) };
  }), () => true);
}
function renderMarkers(m) {  // dictado-9jc.3: fillers and hedges in messages to people
  const has = !!(m && m.words);
  $("#i-markers-empty").hidden = has; $("#i-markers-body").hidden = !has;
  if (!has) return;
  $("#i-hedges").textContent = String(m.hedges_per_100);
  $("#i-fillers").textContent = String(m.fillers_per_100);
  // dictado-9bl.1: what a hedge is, right under the number, and what it was counted in
  $("#i-markers-how").textContent = `Hedges soften what you say: "maybe", "I think", "kind of". Filler words fill a pause: "like", "basically". `
    + `Counted in ${fmtNum(m.dictations)} ${m.dictations === 1 ? "message" : "messages and emails"} to people (${fmtNum(m.words)} words), not in prompts to AI apps.`;
  weekly($("#i-markers-weeks"), m.weeks, (w) => w.hedges_per_100 != null, (w) => w.hedges_per_100,
    (w) => w.hedges_per_100 == null ? [w.words ? `Only ${fmtNum(w.words)} words to people: too few to count` : "No messages to people"]
      : [`${w.hedges_per_100} hedges per 100 words`, `${w.fillers_per_100} filler words per 100 words`, `${fmtNum(w.words)} words to people`]);
  const chips = $("#i-top-hedges"); chips.textContent = "";
  for (const h of m.top_hedges) chips.append(iChip(h.word, h.count));
  if (!m.top_hedges.length) chips.append(iChip("None so far"));
}
function renderMeetings(m) {  // dictado-9jc.5
  const has = !!(m && m.meetings);
  $("#i-meet-empty").hidden = has; $("#i-meet-body").hidden = !has;
  if (!has) return;
  $("#i-meet-how").textContent = `From ${fmtNum(m.meetings)} recorded ${m.meetings === 1 ? "meeting" : "meetings"}${m.list.length < m.meetings ? ` (the last ${m.list.length} below)` : ""}. Your mic is you, the call's sound is everyone else.`;
  $("#i-meet-share").textContent = `${m.talk_share}%`;
  $("#i-meet-mono").textContent = fmtNum(m.monologues);
  $("#i-meet-q").textContent = fmtNum(m.questions);
  $("#i-meet-hedges").textContent = String(m.hedges_per_100);
  const body = $("#i-meet-list tbody"); body.textContent = "";
  for (const x of m.list) {
    const tr = document.createElement("tr");
    const name = document.createElement("td"), nameBox = document.createElement("div"); nameBox.className = "i-table-name";
    const title = document.createElement("span"); title.textContent = x.title; title.title = x.title;
    const when = document.createElement("span"); when.className = "muted"; when.textContent = shortDate(String(x.created).slice(0, 10));
    nameBox.append(title, when); name.append(nameBox);
    const share = document.createElement("td"), shareBox = document.createElement("div"); shareBox.className = "i-table-share";
    const bar = document.createElement("span"); bar.className = "i-table-bar";
    const fill = document.createElement("span"); fill.style.width = `${Math.max(1.5, x.talk_share)}%`; bar.append(fill);
    const pct = document.createElement("span"); pct.textContent = `${x.talk_share}%`;
    shareBox.append(bar, pct); share.append(shareBox);
    tr.append(name, share);
    for (const v of [fmtNum(x.monologues), fmtNum(x.questions), x.hedges_per_100 == null ? "0" : String(x.hedges_per_100)]) {
      const td = document.createElement("td"); td.className = "num"; td.textContent = v; tr.append(td);
    }
    body.append(tr);
  }
}
function renderPace(p) {  // dictado-9jc.4
  const has = !!(p && (p.people || p.ai));
  $("#i-pace-empty").hidden = has; $("#i-pace-body").hidden = !has;
  if (!has) return;
  const rows = $("#i-pace-rows"); rows.textContent = "";
  for (const [key, who, unit] of [["people", "in messages to people", ["message", "messages"]], ["ai", "in prompts to AI apps", ["prompt", "prompts"]]]) {
    const g = p[key]; if (!g) continue;
    const row = document.createElement("div"); row.className = "i-habit";
    const num = document.createElement("span"); num.className = "i-habit-num"; num.textContent = String(g.wpm);
    const lab = document.createElement("span"); lab.className = "muted";
    lab.textContent = `words a minute ${who}, pausing ${g.pauses}% of the time (${fmtNum(g.dictations)} ${unit[g.dictations === 1 ? 0 : 1]})`;
    row.append(num, lab); rows.append(row);
  }
  const [lo, hi] = p.range, last = p.histogram.length - 1;
  $("#i-pace-hist").hidden = !p.histogram.length;
  columns($("#i-pace-hist"), p.histogram.map((b, i) => {
    const name = i === 0 ? `under ${b.from + 10}` : i === last ? `${b.from}+` : `${b.from}-${b.from + 9}`;
    return { value: b.dictations, dim: b.from < lo || b.from >= hi, label: i === last ? `${b.from}+` : String(b.from),
      tipTitle: `${name} words a minute`, tipLines: [`${b.dictations} ${b.dictations === 1 ? "message" : "messages"} to people`] };
  }), (i) => i === 0 || i === last || p.histogram[i].from === lo || p.histogram[i].from === hi);
}
function renderClarity(c) {  // dictado-9jc.1
  const has = !!(c && c.dictations);
  $("#i-clarity-empty").hidden = has; $("#i-clarity-body").hidden = !has;
  if (!has) return;
  $("#i-clarity").textContent = `${c.clarity}%`;
  $("#i-clarity-how").textContent = `of your words heard clearly (Ecoscribe was sure of them), over ${fmtNum(c.dictations)} ${c.dictations === 1 ? "dictation" : "dictations"} since ${shortDate(c.since)}`;
  weekly($("#i-clarity-weeks"), c.weeks, (w) => w.clarity != null, (w) => w.clarity,
    (w) => w.clarity == null ? ["No dictations"] : [`${w.clarity}% of words heard clearly`, `${fmtNum(w.dictations)} ${w.dictations === 1 ? "dictation" : "dictations"}`]);
  const box = $("#i-unsure"); box.textContent = "";
  for (const l of c.words) {
    const row = document.createElement("div"); row.className = "i-habit";
    const lab = document.createElement("span"); lab.className = "muted"; lab.textContent = langName(l.lang);
    const chips = document.createElement("span"); chips.className = "i-chips";
    for (const w of l.words) chips.append(iChip(w.word, w.unsure, `Unsure ${w.unsure} of the ${w.said} times you said it`));
    row.append(lab, chips); box.append(row);
  }
  if (!c.words.length) box.textContent = "None so far: every word came through clearly.";
}
function iWeek(m) {  // the one-line "this week" from the hedges per week (dictado-6oe.6)
  const box = $("#i-week");
  const weeks = ((m && m.weeks) || []).filter((w) => w.hedges_per_100 != null);
  box.hidden = weeks.length < 2;
  if (box.hidden) return;
  const [prev, last] = weeks.slice(-2), a = prev.hedges_per_100, b = last.hedges_per_100;
  const top = (m.top_hedges || [])[0], all = m.weeks || [];
  const when = last === all[all.length - 1] ? "This week" : `Week of ${shortDate(last.week)}`;
  const dir = b < a ? "fewer" : b > a ? "more" : "as many";
  $("#i-week-text").innerHTML = `<b>${when}:</b> <span></span>`;
  $("#i-week-text span").textContent = `${dir} hedges ("maybe", "I think") in your messages to people, `
    + (dir === "as many" ? `${b} per 100 words, as the week before.` : `${a} → ${b} per 100 words.`)
    + (top ? ` "${top.word}" is still the one you use most.` : "");
}
async function renderInsights() {
  for (const b of $$("#i-range .seg")) b.setAttribute("aria-checked", String((b.dataset.days || null) === iDays));
  const d = await api.get_insights(iDays ? Number(iDays) : null);
  const t = d.totals;
  $("#i-empty").hidden = t.dictations > 0;
  $("#i-body").hidden = t.dictations === 0;
  if (!t.dictations) return;
  $("#i-saved").textContent = fmtDur(t.saved_s);
  $("#i-saved-how").textContent = t.wpm
    ? `You talk at ${t.wpm} words a minute and type at ${t.typing_wpm}. ${fmtNum(t.words)} words took ${fmtDur(t.talk_s)} to say.`
    : `Typing ${fmtNum(t.words)} words at ${t.typing_wpm} a minute takes longer than saying them.`;
  const wpmIn = $("#i-wpm");  // dictado-d8e: measured against the user's own typing speed
  if (document.activeElement !== wpmIn) wpmIn.value = String(t.typing_wpm);
  wpmIn.onchange = async () => {
    const res = await api.set_typing_wpm(Number(wpmIn.value));
    if (!res.ok) { toast(res.error); return; }
    wpmIn.value = String(res.typing_wpm);
    renderInsights();
  };
  $("#i-words").textContent = fmtNum(t.words);
  $("#i-dictations").textContent = fmtNum(t.dictations);
  $("#i-talk").textContent = fmtDur(t.talk_s);
  $("#i-streak").textContent = `${d.rhythm.streak} ${d.rhythm.streak === 1 ? "day" : "days"}`;
  const peak = Math.max(...d.rhythm.hours);
  columns($("#i-hours"), d.rhythm.hours.map((v, h) => ({ value: v, label: `${String(h).padStart(2, "0")}:00`, dim: v < peak,
    tipTitle: `${String(h).padStart(2, "0")}:00-${String((h + 1) % 24).padStart(2, "0")}:00`, tipLines: [`${v} ${v === 1 ? "dictation" : "dictations"}`] })),
    (i) => i % 6 === 0);
  const busy = d.rhythm.hours.indexOf(peak), hh = (h) => `${String(h % 24).padStart(2, "0")}:00`;  // dictado-7qo
  $("#i-hours-note").textContent = `The highlighted bar is your busiest hour, ${hh(busy)}-${hh(busy + 1)}.`;
  const n = d.rhythm.days.length;
  columns($("#i-days"), d.rhythm.days.map((x, i) => {
    const dt = new Date(x.date + "T12:00:00");
    return { value: x.words, dim: i !== n - 1,
      label: i === n - 1 ? "Today" : dt.toLocaleDateString("en-GB", { day: "numeric", month: "short" }),
      tipTitle: dt.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" }), tipLines: [`${fmtNum(x.words)} ${x.words === 1 ? "word" : "words"}`] };
  }), (i) => i === 0 || i === n - 1 || i === Math.floor((n - 1) / 2));
  const lw = d.languages.reduce((a, x) => a + x.words, 0) || 1;
  hbars($("#i-langs"), d.languages.map((x) => ({ name: langName(x.lang), value: x.words,
    label: `${fmtNum(x.words)} ${x.words === 1 ? "word" : "words"} · ${Math.round(100 * x.words / lw)}%` })));
  hbars($("#i-apps"), d.apps.map((x) => ({ name: appName(x.app), value: x.dictations,
    label: `${fmtNum(x.dictations)} ${x.dictations === 1 ? "dictation" : "dictations"}` })));
  const hab = $("#i-habits"); hab.textContent = "";
  for (const h of d.habits) {
    const row = document.createElement("div"); row.className = "i-habit";
    const num = document.createElement("span"); num.className = "i-habit-num"; num.textContent = String(h.per_100);
    const lab = document.createElement("span"); lab.className = "muted"; lab.textContent = `filler words per 100 words in ${langName(h.lang)}`;
    const chips = document.createElement("span"); chips.className = "i-chips";
    for (const f of h.top) chips.append(iChip(f.word, f.count));
    row.append(num, lab, chips); hab.append(row);
  }
  if (!d.habits.length) hab.textContent = "A few more dictations and your filler words show up here.";
  renderClarity(d.clarity);
  renderMarkers(d.markers);
  renderPace(d.pace);
  renderMeetings(d.meetings);
  iWeek(d.markers);
  const ph = $("#i-phrases"); ph.textContent = "";
  for (const p of d.phrases) ph.append(iChip(p.phrase, p.count));
  if (!d.phrases.length) ph.append(iChip("Nothing repeated three times yet"));
  const sl = $("#i-suggest"); sl.textContent = "";
  $("#i-suggest-card").hidden = !d.suggestions.length;
  for (const s of d.suggestions) {
    const li = document.createElement("li");
    const heard = document.createElement("span");
    heard.className = "i-suggest-word";  // dictado-9bl.4: a name you say, and how often
    const b = document.createElement("b"); b.textContent = s.heard;
    const note = document.createElement("span"); note.className = "muted";
    note.textContent = s.heard === s.suggest ? `said ${s.count} times` : `written this way ${s.count} times; probably ${s.suggest}`;
    heard.append(b, note);
    const input = document.createElement("input"); input.value = s.suggest; input.setAttribute("aria-label", `Add ${s.suggest} to Your words`);
    const btn = document.createElement("button"); btn.type = "button"; btn.className = "btn btn-ghost btn-sm"; btn.textContent = "Add";
    btn.onclick = async () => {
      const r = await api.add_word(input.value);
      if (r.ok) { li.remove(); toast(`Added “${input.value.trim()}” to Your words.`); }
    };
    li.append(heard, input, btn); sl.append(li);
  }
  $("#i-foot").textContent = `Worked out on this computer from your dictation history${d.first ? ` since ${new Date(d.first + "T12:00:00").toLocaleDateString("en-GB", { day: "numeric", month: "long" })}` : ""}; nothing is sent anywhere.`;
}

/* ---------------------------------------------------------------- status */
const STATE_TEXT = {
  ready: ["Running", "Ready to dictate"],
  loading: ["Loading", "Loading the model…"],
  restarting: ["Restarting", "Applying your settings…"],
  error: ["Error", "Something failed at startup"],
  stopped: ["Stopped", "Ecoscribe isn't running"],
};
// what the hero says under the title while dictation can't start (dictado-9jf: no "tap the key" then)
const STATE_HOW = {
  loading: "The speech model is loading. Dictation works in a few seconds.",
  restarting: "Ecoscribe restarts with your new settings. Back in a few seconds.",
  error: "Open the log to see what failed, then start Ecoscribe again from the tray.",
  stopped: "Start it to dictate again. Your settings and history are kept.",
};
let lastStatus = null;
async function refreshStatus() {
  let s;
  try { s = await api.get_status(); } catch (e) { return; }
  lastStatus = s;
  const state = STATE_TEXT[s.state] ? s.state : "loading";
  const [short, long] = STATE_TEXT[state];
  const side = $("#side-status");
  side.dataset.state = state;
  $(".side-status-text", side).textContent = state === "ready" ? `Ready · ${hotkeyLabel(s.hotkey)}` : short;
  side.hidden = current === "inicio";  // Home's hero says it: status once per screen (dictado-9jf)
  $("#ver").textContent = `v${s.version || ""}`;
  paintFacts(s, state);  // the sidebar card, on every page (dictado-6oe.3)
  paintSideStart();
  if (current === "inicio") paintHero(s, state, short, long);
}
function paintFacts(s, state) {
  // stopped: what it doesn't know yet, said once instead of three dashes (dictado-9jf)
  const off = state === "stopped" && !s.mic && !s.device;
  $(".side-facts").hidden = off;
  $("#side-off").hidden = !off;
  const none = "…";
  $("#fact-mic").textContent = s.mic ? (s.fell_back ? DEFAULT_MIC : prettyMic(s.mic)) : none;
  $("#fact-mic").title = s.mic || "";
  const langs = s.languages || [];
  $("#fact-lang").textContent = !langs.length ? none
    : langs.length === 1 ? (DICT_LANGS[langs[0]] || langs[0]) : langs.map((l) => l.toUpperCase()).join(" · ") + ", detected";
  $("#fact-lang").title = langs.map((l) => DICT_LANGS[l] || l).join(", ");
  $("#fact-engine").textContent = engineFact(s, none);
  $("#fact-engine").title = engineTitle(s.gpu_runtime);
}
// dictado-7e1: while the GPU part (the CUDA libraries) downloads once, dictation runs on the CPU
function engineFact(s, none) {
  const rt = s.gpu_runtime || {};
  if (rt.state === "downloading") return `CPU · getting GPU ${rt.total ? Math.floor((100 * rt.done) / rt.total) : 0}%`;
  if (rt.state === "failed") return "CPU · GPU download failed";
  return s.device ? (s.device === "cuda" || s.device === "mlx" ? "GPU · fast" : "CPU · slow") : none;
}
function engineTitle(rt) {
  if (!rt) return "";
  const mb = (n) => `${Math.round((n || 0) / 1e6)} MB`;
  if (rt.state === "downloading") return `Downloading the GPU part once: ${mb(rt.done)} of ${mb(rt.total)}`;
  if (rt.state === "failed") return `GPU part not downloaded: ${rt.error || "unknown error"}. Ecoscribe tries again by itself.`;
  return "";
}
// dictado-gb25: the sidebar's Stopped card offers Start on every page but Home, whose hero has the button
function paintSideStart() {
  const b = $("#side-start"), off = lastStatus?.state === "stopped";
  if (off && b.hidden) b.disabled = false;  // a fresh stop: the last Start press is over
  b.hidden = !off || current === "inicio";
}
// Every Start Ecoscribe button: Home's hero, the sidebar, the Meetings card and a paused meeting (dictado-gb25)
// A start that never comes up leaves nothing to repaint the button, so it can be pressed again after 10 s
async function startApp(b) {
  b.disabled = true;
  setTimeout(() => { b.disabled = false; }, 10000);
  await api.start_app(); toast("Starting Ecoscribe…");
}
function paintHero(s, state, short, long) {
  $(".hero").dataset.state = state;
  $("#hero-title").textContent = long;
  const actions = $("#hero-actions");
  actions.innerHTML = "";
  if (state === "stopped") {
    const b = document.createElement("button");
    b.className = "btn btn-primary"; b.textContent = "Start Ecoscribe";
    b.onclick = () => startApp(b);
    actions.append(b);
  } else if (state === "error") {
    const b = document.createElement("button");
    b.className = "btn btn-ghost"; b.textContent = "Open the log";
    b.onclick = () => api.open_log();
    actions.append(b);
  }
  if (STATE_HOW[state]) {  // can't dictate right now: say why, not how to dictate
    $("#hero-how").textContent = STATE_HOW[state];
  } else if (s.hotkey && s.hotkey.includes("+")) {  // a combo: no tap, and no Esc cancel (tray > Cancel recording)
    $("#hero-how").textContent = `Press ${hotkeyLabel(s.hotkey)}, talk, and press it again. The text appears wherever the cursor is.`;
  } else if (s.hotkey) {  // the user's own key, as a keycap
    $("#hero-how").innerHTML = `Tap <kbd class="key key-wide"></kbd>, talk, and tap it again. The text appears wherever the cursor is.`;
    $("#hero-how kbd").textContent = hotkeyLabel(s.hotkey);
  }
  paintTip(s);
}

/* Home tips (dictado-3vj): one a day from the ones that still apply; × hides a tip for good. */
const TIPS = [
  { id: "cancel", when: (s) => s.hotkey && !s.hotkey.includes("+"), html: (k) => `Hold <kbd>${k}</kbd> and press <kbd>Esc</kbd> to cancel a dictation.` },
  { id: "lang-key", when: (s, v) => s.hotkey && !s.hotkey.includes("+") && String(v.languages || "").split(",").filter(Boolean).length > 1,
    html: (k) => `Wrong language? Hold <kbd>${k}</kbd> and press <kbd>L</kbd> to pick the next dictation's.` },
  { id: "retry", when: () => true, html: () => "A dictation came out wrong? <strong>Retry</strong> it from History, in the same or another language." },
  { id: "replace", when: (s, v) => !(v.replacements || []).length, html: () => "A word that keeps coming out wrong? Add it to <strong>Replace</strong> in Settings › Words." },
  { id: "snippets", when: (s, v) => !(v.snippets || []).length, html: () => "Say “my email.” on its own and Ecoscribe types the address: set up <strong>Snippets</strong> in Settings › Words." },
  { id: "calendar", when: (s, v) => !v.calendar_url, html: () => "Recorded meetings can take their names from your calendar: Settings › Meetings." },
  { id: "insights", when: (s, v) => !v.insights, html: () => "Turn on <strong>Insights</strong> in Settings to see how you talk and the time you save." },
  { id: "delete", when: () => true, html: () => "Delete a dictation from History with its <strong>Delete</strong> button; you get a few seconds to undo." },
];
let tipValues = null;
let tipsHidden = null;  // also kept in memory: storage may be off in a private or preview window
function hiddenTips() {
  if (!tipsHidden) { try { tipsHidden = new Set(JSON.parse(store("ecoscribe.tips.hidden") || "[]")); } catch { tipsHidden = new Set(); } }
  return tipsHidden;
}
async function paintTip(s) {
  if (!tipValues) { try { tipValues = (await api.get_settings()).values; } catch { return; } }
  const hidden = hiddenTips();
  const ok = TIPS.filter((t) => !hidden.has(t.id) && t.when(s, tipValues));
  const box = $("#home-tip");
  box.hidden = !ok.length;
  if (!ok.length) return;
  const day = Math.floor((Date.now() - new Date().getTimezoneOffset() * 60000) / 864e5);
  const t = ok[day % ok.length];
  $("#home-tip-text").innerHTML = `<strong>Tip</strong> · ${t.html(esc(hotkeyLabel(s.hotkey)))}`;
  box.dataset.tip = t.id;
  $("#home-tip-x").onclick = () => { hidden.add(t.id); store("ecoscribe.tips.hidden", JSON.stringify([...hidden])); paintTip(s); };
}

// dictation languages (dictado-bvf): any mix, auto-detected among them; set in Settings
const DICT_LANGS = { en: "English", es: "Spanish", sv: "Swedish", el: "Greek" };

/* ---------------------------------------------------------------- inicio */
async function crashCard() {  // t0u.37: a crash is never silent
  const c = await api.crashes().catch(() => ({ items: [] }));
  const card = $("#crash-card"), x = c.items[0];
  card.hidden = !x && !c.gave_up;
  if (card.hidden) return;
  const more = c.items.length > 1 ? ` (${c.items.length} crashes)` : "";
  $("#crash-title").textContent = c.gave_up ? "Ecoscribe crashed 3 times and stopped" : `Ecoscribe crashed${x ? " " + x.when.slice(11, 13) + ":" + x.when.slice(13, 15) : ""} and restarted${more}`;
  $("#crash-sub").textContent = c.gave_up ? (MAC ? "Open it again from Applications." : "Start it again from the Start menu.") + " The reports say where it failed."
    : `${x.exit && x.exit !== "unknown" ? x.exit + ". " : ""}A report with everything needed to find the cause was saved.`;  // macOS: no exit code
  $("#crash-copy").hidden = !x;
  $("#crash-copy").onclick = async () => { await api.copy_crash_report(x.name); toast("Copied. Paste it to Claude."); crashCard(); };
  $("#crash-dismiss").onclick = async () => { for (const i of c.items) await api.dismiss_crash(i.name); crashCard(); };
}

// dictado-cjk, nmo, 9zeo.1: a newer version. Home's notice: offer -> downloading -> ready -> installing (or failed:
// Download). When it's downloaded a pop-up asks Install now / Later over any page; Install now shows the Installing
// screen until the new version opens by itself. A call recording at the press: "Finish the call first".
const upd = { n: {}, quit: "", tried: "", installing: false };
function updCallBlocked(n) {
  if (upd.tried && !n.in_call) upd.tried = "";  // the call ended: Install now is offered again
  return n.blocked === "call" || (upd.tried === n.version && !!n.in_call);
}
function updWhen(t) {
  const d = new Date(t * 1000);
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}
async function updPress(v) {  // Install now, on Home or the pop-up
  const r = await api.install_update_now(v).catch(() => ({ ok: false }));
  if (r.blocked === "call") upd.tried = v;
  if (r.stopped) toast("Ecoscribe isn't running. Start it, then press Install now.");
  await updSync();
}
function updNowButton(b, n) {
  const blocked = updCallBlocked(n);
  b.disabled = blocked;
  b.textContent = blocked ? "Finish the call first" : "Install now";
  b.onclick = () => updPress(n.version);
}
function updInstalling(on, n) {  // the full-window Installing screen: no buttons, keys and clicks do nothing
  const o = $("#upd-installing");
  if (on) {
    $("#upd-installing-title").textContent = `Installing Ecoscribe ${n.version}`;
    $("#upd-installing-sub").textContent = n.waiting === "busy"  // a file job or a saving meeting goes first
      ? "Ecoscribe finishes what it's working on first, then installs and opens again by itself."
      : "Ecoscribe opens again by itself when it's done.";
  }
  if (on === upd.installing) return;
  upd.installing = on;
  o.hidden = !on;
  $(".shell")?.toggleAttribute("inert", on || !$("#keep-ask").hidden);
  if (on) { $("#upd-ask").hidden = true; o.focus?.(); }
}
function updBlock(e) {  // window capture: before every other handler
  if (!upd.installing) return;
  e.preventDefault(); e.stopImmediatePropagation();
}
for (const t of ["keydown", "keyup", "keypress", "click", "mousedown", "pointerdown", "dblclick", "contextmenu", "wheel"])
  window.addEventListener(t, updBlock, { capture: true, passive: false });
function updAsk(n) {  // the pop-up: once it's downloaded, until Install now or Later; never over a recording call
  const box = $("#upd-ask");  // (it shows when the call ends; Home's Install now says Finish the call first meanwhile)
  const show = !!n.ask && !n.in_call && !upd.installing && n.install === "ready";
  box.hidden = !show;
  if (!show) return;
  $("#upd-ask-title").textContent = `Install Ecoscribe ${n.version} now?`;
  const hl = (n.highlights || []).filter(Boolean);
  $("#upd-ask-sub").textContent = hl.length ? `New: ${hl.length > 1 ? hl.slice(0, -1).join(", ") + " and " + hl.at(-1) : hl[0]}.`
    : "Your settings and history stay as they are.";
  updNowButton($("#upd-ask-now"), n);
  $("#upd-ask-later").onclick = async () => { box.hidden = true; await api.update_later(n.version).catch(() => {}); updSync(); };
}
async function updSync() {  // every few seconds, on any page: the pop-up, the Installing screen and Home's notice
  const n = await api.update_notice().catch(() => ({}));
  upd.n = n;
  if (n.quit) upd.quit = n.quit;  // said once by the app; kept while this window is open
  updInstalling(n.install === "installing", n);
  updAsk(n);
  if (current === "inicio") paintUpdateNote(n);
  return n;
}
async function updateNote() { paintUpdateNote(await updSync()); }
function paintUpdateNote(n) {
  const box = $("#update-note");
  box.hidden = !n.version;
  if (box.hidden) return;
  const step = n.install || "";
  const have = `You have ${lastStatus?.version || "an older version"}.`;
  const hl = (n.highlights || []).filter(Boolean);  // dictado-owyk: what the new version brings, before you install it
  const brings = hl.length ? `New: ${hl.length > 1 ? hl.slice(0, -1).join(", ") + " and " + hl.at(-1) : hl[0]}. ` : "";
  const about = brings ? `${brings}${have}` : `${have} Your settings and history stay as they are.`;
  const quit = upd.quit === "downloading" ? "Ecoscribe closed before the download finished; it goes on now. "
    : upd.quit === "busy" ? "It wasn't installed when Ecoscribe closed, because something was still running. " : "";
  const dl = n.error ? `${n.error}${n.retry_at ? ` Trying again at ${updWhen(n.retry_at)}.` : ""}`
    : `Downloading, ${n.pct || 0}%.${n.pressed ? " It installs as soon as it's here." : ""}`;
  const [title, sub] = {
    offer: [`Ecoscribe ${n.version} is out`, about],
    downloading: [`Getting Ecoscribe ${n.version}`, quit + dl],
    ready: [`Ecoscribe ${n.version} is ready to install`, quit + about],
    installing: [`Installing Ecoscribe ${n.version}`, "Ecoscribe opens again by itself when it's done."],
    failed: [`Ecoscribe ${n.version} is out`, "It didn't install. Download it and run the installer."],
  }[step] || [`Ecoscribe ${n.version} is out`, `${brings}${have}`];
  box.dataset.step = step;
  $("#update-title").textContent = title;
  $("#update-sub").textContent = sub;
  const get = $("#update-get"), now = $("#update-now");
  now.hidden = !(step === "offer" || step === "ready" || (step === "downloading" && (!n.pressed || n.error)));
  updNowButton(now, n);
  get.hidden = !(step === "" || step === "offer" || step === "failed");
  get.className = step === "offer" ? "btn btn-sm" : "btn btn-primary btn-sm";
  get.onclick = () => api.open_update();
  $("#update-x").onclick = async () => { await api.dismiss_update(n.version); updateNote(); };
}

async function whatsNew() {  // dictado-owyk: what this version brings, once after an update, until closed
  const n = await api.whats_new().catch(() => ({}));
  const box = $("#new-card");
  box.hidden = !n.items?.length;
  if (box.hidden) return;
  const short = n.version.replace(/\.0$/, "");
  $("#new-title").textContent = box.dataset.look === "line" ? `New in ${short}:` : `What's new in Ecoscribe ${short}`;
  $("#new-line").textContent = n.items.map((i) => i.title).join(" · ");
  $("#new-list").replaceChildren(...n.items.map((i) => {
    const li = document.createElement("li"), b = document.createElement("strong");
    b.textContent = i.title;
    if (!i.show) { li.append(b, i.text ? `: ${i.text}` : ""); return li; }
    const t = document.createElement("span"), go = document.createElement("button");  // dictado-3zfe: Show me
    t.className = "new-li-text"; t.append(b, i.text ? `: ${i.text}` : "");
    go.type = "button"; go.className = "btn btn-ghost btn-sm new-show"; go.textContent = "Show me";
    go.onclick = () => showMe(i.show);
    li.className = "has-show";
    li.append(miniMap(i.show), t, go);
    return li;
  }));
  const more = $("#new-more");
  more.hidden = box.dataset.look !== "line";
  more.onclick = () => { box.classList.toggle("open"); more.textContent = box.classList.contains("open") ? "Show less" : "See what's new"; };
  $("#new-all").onclick = (e) => { e.preventDefault(); api.open_release_notes(); };
  $("#new-x").onclick = async () => { await api.dismiss_whats_new(); box.hidden = true; };
}

const MAP_PAGES = ["inicio", "reuniones", "historial", "ajustes"];
function miniMap(w) {  // dictado-3zfe: the window drawn small, the page's tab and the feature's place marked
  const svg = document.createElementNS(SVGNS, "svg"), el = (tag, cls, a) => {
    const e = document.createElementNS(SVGNS, tag); e.setAttribute("class", cls);
    for (const [k, v] of Object.entries(a)) e.setAttribute(k, v);
    svg.append(e); return e;
  };
  svg.setAttribute("class", "mini-map"); svg.setAttribute("viewBox", "0 0 96 61"); svg.setAttribute("aria-hidden", "true");
  el("rect", "w", { x: .5, y: .5, width: 95, height: 60, rx: 5 });
  el("rect", "side", { x: 1, y: 1, width: 22, height: 59, rx: 4.5 });
  MAP_PAGES.forEach((p, k) => el("rect", "nav" + (p === w.page ? " on" : ""), { x: 5, y: 9 + k * 7, width: 14, height: 3, rx: 1.5 }));
  el("rect", "bar", { x: 29, y: 6, width: 30, height: 5, rx: 2 });
  for (let k = 0; k < 4; k++) el("rect", "bar", { x: 29, y: 17 + k * 10, width: 60, height: 6, rx: 2 });
  const y = 14 + Math.max(0, Math.min(1, w.y ?? .3)) * 38;
  el("rect", "spot", { x: 27, y, width: 64, height: 8, rx: 3 });
  return svg;
}

function clearSpot() {
  for (const e of $$(".spot-ring, .spot-tip")) e.remove();
  document.removeEventListener("pointerdown", clearSpot, true);
  document.removeEventListener("keydown", clearSpot, true);
  if (clearSpot.follow) { window.removeEventListener("scroll", clearSpot.follow, true); window.removeEventListener("resize", clearSpot.follow); }
  clearSpot.follow = null;
  clearTimeout(clearSpot.timer);
}

async function showMe(w) {  // dictado-3zfe: open the page, ring the first spot that's on screen, say what to do there
  clearSpot();
  await show(w.card ? `${w.page}/${w.card}` : w.page);  // a Settings card: its tab first (show() picks it)
  await new Promise((r) => setTimeout(r, 60));
  const on = (e) => e && !e.hidden && !e.closest("[hidden]");
  const hit = (w.spots || []).map(([sel, hint]) => [$(sel), hint, sel]).find(([e]) => on(e));
  if (!hit) return;
  let [target, hint, sel] = hit;
  target.scrollIntoView?.({ block: "center" });
  const ring = document.createElement("div"), tip = document.createElement("div");
  ring.className = "spot-ring";
  tip.className = "spot-tip"; tip.setAttribute("role", "status"); tip.textContent = hint;
  const place = () => {  // where the spot is now: a page still settling (Settings scrolls to its card) moves it
    if (!target.isConnected) target = $(sel) || target;  // the page redrew it (Meetings refreshes its rows): ring the new one
    const box = target.getBoundingClientRect();
    const kids = [...target.children].map((c) => c.getBoundingClientRect()).filter((b) => b.width);
    const narrow = kids.length && Math.max(...kids.map((b) => b.right)) - Math.min(...kids.map((b) => b.left)) < box.width * .8;
    const r = narrow ? {  // a row of chips: ring the chips, not the empty row
      left: Math.min(...kids.map((b) => b.left)), top: Math.min(...kids.map((b) => b.top)),
      right: Math.max(...kids.map((b) => b.right)), bottom: Math.max(...kids.map((b) => b.bottom)) } : box, pad = 6;
    Object.assign(ring.style, { left: `${r.left - pad}px`, top: `${r.top - pad}px`, width: `${r.right - r.left + 2 * pad}px`, height: `${r.bottom - r.top + 2 * pad}px` });
    const below = r.bottom + pad + 10, roomBelow = innerHeight - below > 60;
    Object.assign(tip.style, { left: `${Math.max(12, r.left)}px`, top: roomBelow ? `${below}px` : "", bottom: roomBelow ? "" : `${innerHeight - r.top + pad + 10}px` });
  };
  place();
  document.body.append(ring, tip);
  const until = Date.now() + 1200;
  const follow = () => { if (!ring.isConnected) return; place(); if (Date.now() < until) requestAnimationFrame(follow); };
  requestAnimationFrame?.(follow);
  setTimeout(() => {  // the click that opened it doesn't close it
    document.addEventListener("pointerdown", clearSpot, true);
    document.addEventListener("keydown", clearSpot, true);
  }, 0);
  clearSpot.follow = place;  // scrolling moves the ring with the spot (Settings scrolls to its card a moment later)
  window.addEventListener("scroll", place, true); window.addEventListener("resize", place);
  clearSpot.timer = setTimeout(clearSpot, 9000);
}

async function renderInicio() {  // the dictate banner, today's numbers, recent dictations (dictado-6oe.3)
  crashCard();
  const hour = new Date().getHours();
  $("#home-hello").textContent = hour < 5 ? "Good night" : hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
  $("#home-date").textContent = new Date().toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" });
  await refreshStatus();
  updateNote();  // after the status: it says which version you have
  whatsNew();
  const h = await api.get_history(200, "");
  const today = new Date().toISOString().slice(0, 10);
  h.items = h.items.filter((x) => !x.failed);  // no text to show or copy here: those wait in History (dictado-las5)
  const todays = h.items.filter((x) => String(x.ts || "").startsWith(today));
  $("#stat-today").textContent = fmtNum(h.stats.today_words);
  $("#stat-saved").textContent = `${Math.max(0, Math.round(h.stats.today_words / 40))} min`;  // typing runs about 40 words a minute
  $("#stat-count").textContent = fmtNum(todays.length);
  $("#stat-total").textContent = h.stats.total_words ? `${fmtNum(h.stats.total_words)} words in total` : "";
  const list = $("#recent-list");
  list.innerHTML = "";
  for (const [i, x] of h.items.slice(0, 3).entries()) {
    const li = document.createElement("li"); li.className = "recent-item";
    const p = document.createElement("p"); p.className = "last-text"; p.textContent = x.text.trim();
    if (i === 0) p.id = "last-text";
    const meta = document.createElement("span"); meta.className = "recent-meta";
    meta.textContent = [when(x.ts), x.pasted === false ? "" : appName(x.target)].filter(Boolean).join(" · ");
    li.append(p, meta);
    if (x.pasted === false) {  // dictado-bhe: no text box under the cursor at the stop
      const b = document.createElement("span"); b.className = "badge"; b.textContent = "Not pasted"; li.append(b);
    }
    const c = document.createElement("button"); c.type = "button"; c.className = "btn btn-ghost btn-sm"; c.textContent = "Copy";
    c.onclick = () => copy(x.text, c);
    li.append(c);
    list.append(li);
  }
  if (!h.items.length) list.innerHTML = '<li class="recent-item"><p class="last-text" id="last-text"><span class="muted">You haven\'t dictated anything yet. Tap the key and talk.</span></p></li>';
  await renderTodos();
}

/* Home > your own to-dos from the week's call summaries, one column per person (dictado-xuu) */
let todoBack = 0;
const shortDay = (iso) => new Date(iso + "T12:00").toLocaleDateString("en-GB", { weekday: "short" });
const shortDate = (iso) => new Date(iso + "T12:00").toLocaleDateString("en-GB", { day: "numeric", month: "short" });
async function renderTodos() {
  const box = $("#todos");
  let w;
  try { w = await api.week_todos(todoBack); } catch { box.hidden = true; return; }
  box.hidden = !w.enabled && !w.count && !todoBack;  // summaries off and nothing to show: no card
  if (box.hidden) return;
  for (const b of $$("#todos-weeks .seg")) b.setAttribute("aria-checked", String(Number(b.dataset.back) === todoBack));
  $("#todos-title").textContent = todoBack ? "Your to-dos last week" : "Your to-dos this week";
  const range = `${shortDate(w.start)} to ${shortDate(w.end)}`;
  $("#todos-sub").textContent = w.count
    ? `${w.open} of ${w.count} still to do · from ${w.calls} ${w.calls === 1 ? "call" : "calls"}, ${range}` : range;
  const people = $("#todos-people");
  people.textContent = "";
  const empty = $("#todos-empty");
  empty.hidden = !!w.count;
  empty.textContent = !w.enabled ? "Call summaries are off, so no to-dos are collected. Turn them on in Settings."
    : todoBack ? "No to-dos came out of last week's personal calls."
    : "None yet this week. When a personal call's summary is written, the things you said you'd do show up here, by person.";
  for (const g of w.people) {
    const col = document.createElement("div"); col.className = "todo-person";
    const who = document.createElement("div"); who.className = "todo-who";
    const ini = document.createElement("span"); ini.className = "todo-initial"; ini.setAttribute("aria-hidden", "true");
    ini.textContent = (g.person.trim()[0] || "?").toUpperCase();
    const name = document.createElement("strong"); name.textContent = g.person; name.title = g.person;
    const n = document.createElement("span"); n.className = "muted small";
    const left = g.items.filter((i) => !i.done).length;
    n.textContent = left ? `${left} to do` : "all done";
    who.append(ini, name, n);
    const ul = document.createElement("ul"); ul.className = "todo-list";
    for (const it of g.items) {
      const li = document.createElement("li"); li.className = "todo";
      li.classList.toggle("done", !!it.done);
      li.classList.toggle("unchecked", !it.checked);
      const lab = document.createElement("label"); lab.className = "todo-tick";
      const cb = document.createElement("input"); cb.type = "checkbox"; cb.checked = !!it.done;
      const txt = document.createElement("span"); txt.className = "todo-text"; txt.textContent = it.text;
      cb.onchange = async () => {
        li.classList.toggle("done", cb.checked);
        const out = await api.todo_done(it.key, cb.checked);
        if (!out.ok) { toast(out.error || "Couldn't save that."); cb.checked = !cb.checked; }
        renderTodos();
      };
      lab.append(cb, txt);
      const from = document.createElement("button"); from.type = "button"; from.className = "todo-from";
      from.textContent = `${shortDay(it.day)} · ${it.title}`; from.title = "Open this call";
      from.onclick = () => show("reuniones/" + it.session);
      li.append(lab, from);
      if (!it.checked) {
        const miss = document.createElement("span"); miss.className = "r-sum-miss"; miss.textContent = "Not found in the call";
        miss.title = "The words this to-do came from aren't in the transcript near that moment: check it before you rely on it.";
        li.append(miss);
      }
      ul.append(li);
    }
    col.append(who, ul);
    people.append(col);
  }
}

/* ---------------------------------------------------------------- reuniones */
const SPEAKER = { Yo: "Me", Otros: "Others" };
// Meeting / file languages: the user's own (dictado-ehs, dictado-607); boot() loads the real list.
let R_LANGS = [["en", "English"], ["auto", "Detect"]], R_DEFAULT = "";
const R_STATUS = {
  recording: "Recording", finalizing: "Saving", stopping: "Saving", queued: "Queued", new: "Queued",
  running: "Transcribing", downloading: "Downloading model", done: "Ready", failed: "Failed",
};
const r = { open: null, next: 0, timer: null, status: null, segs: 0, busy: false, speakers: null, names: {},
  tag: params.get("rtag") || "", rowTag: null, tagsKey: null, tags: [], tagsShown: null, offer: null, suggest: null, suggestRaw: null, suggestKey: null, suggestGone: new Set(), audio: false, keptAt: 0 };  // ?rtag=: a demo shot with a tag picked
const ACTIVE = new Set(["recording", "finalizing", "stopping", "queued", "new", "running", "downloading"]);
function store(k, v) { try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); } catch (e) { return null; } }
function rLang() { return $("#r-lang").value || R_LANGS[0][0]; }
function fmtDur(s) {
  if (!s && s !== 0) return "";
  s = Math.round(s);
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), x = s % 60;
  return h ? `${h} h ${m} min` : m ? `${m} min` : `${x} s`;
}
function fmtT(s) {
  s = Math.max(0, Math.floor(s || 0));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), x = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${x}` : `${m}:${x}`;
}
// dictado-gb25: a meeting or file left mid-way while the app isn't running (Api._row's `paused`)
const PAUSED_TITLE = "Ecoscribe isn't running. It goes on when Ecoscribe starts.";
function statusText(row) {
  if (row.paused) return "Paused";
  const t = R_STATUS[row.status] || row.status || "";
  if (row.status === "running" && row.pct != null) return `${t} ${row.pct} %`;
  return t;
}
function chip(el, row) {
  el.textContent = statusText(row);
  el.dataset.status = row.paused ? "paused" : row.status || "";
  el.title = row.paused ? PAUSED_TITLE : "";
}
async function renderReuniones() {
  if (r.open) return renderDetail(r.open);
  $("#r-list-view").hidden = false; $("#r-detail-view").hidden = true;
  let out;
  try { out = await api.list_sessions($("#r-search").value, r.tag); } catch (e) { return; }
  const o = r.rowTag;  // a row's tag box is open (dictado-ng5i.2): keep it with its text, caret and focus; repaint once it closes
  if (o && o.input.isConnected && (document.activeElement === o.input || !document.hasFocus())) return paintFollow(out);
  if (o) closeRowTag();
  const inUse = out.tags || [];
  if (r.tag && !inUse.some((t) => same(t.name, r.tag))) { r.tag = ""; return renderReuniones(); }  // its last meeting lost the tag
  paintTagFilter(inUse);
  paintNow(out.state); r.app = out.state.app;
  const list = $("#r-list");
  list.innerHTML = "";
  let day = null;
  for (const row of out.items) {
    const d = dayLabel(row.created);  // grouped by day (dictado-6oe.4)
    if (d !== day) {
      day = d;
      const h = document.createElement("li"); h.className = "r-day"; h.textContent = d; list.append(h);
    }
    const li = document.createElement("li");
    li.className = "h-item r-row"; li.tabIndex = 0; li.dataset.name = row.name;
    li.insertAdjacentHTML("afterbegin", row.source === "import"
      ? '<svg class="r-ico" viewBox="0 0 24 24" aria-hidden="true"><path class="t" d="M6 4.5A1.5 1.5 0 0 1 7.5 3H13l5 5v11.5a1.5 1.5 0 0 1-1.5 1.5h-9A1.5 1.5 0 0 1 6 19.5z"/><path d="M13 3v3.5A1.5 1.5 0 0 0 14.5 8H18"/><path d="M9.5 13.5v2.5M12 11.5v6.5M14.5 13v3.5"/></svg>'
      : '<svg class="r-ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M4.5 10.5v3M8.25 8v8M12 4.5v15M15.75 8.5v7M19.5 10.5v3"/></svg>');
    const title = document.createElement("p");
    title.className = "h-text r-row-title"; title.textContent = row.title || "Untitled";
    const st = document.createElement("span");
    st.className = "r-chip"; chip(st, row);
    if (row.status === "done") { st.className = "r-dur"; st.textContent = fmtDur(row.duration_s); }  // finished: just how long
    const meta = document.createElement("div");
    meta.className = "h-meta";
    const facts = document.createElement("span");
    facts.textContent = [timeOf(row.created), row.source === "import" ? "file" : appName((row.app || "") + ".exe") || "meeting", row.lang_name,
      row.people && row.people.length ? row.people.slice(0, 3).join(", ") : ""].filter(Boolean).join(" · ");
    meta.append(facts);
    for (const t of row.tags || []) {  // its tags, as small badges (dictado-4vms)
      const b = document.createElement("span"); b.className = "badge badge-tag"; b.textContent = t; meta.append(b);
    }
    if ((row.tags || []).length < 10) meta.append(rowTagAdd(row));  // + Tag: tag it without opening it (dictado-ng5i.2)
    li.append(title, st, meta);
    li.onclick = () => openSession(row.name);
    li.onkeydown = (e) => { if (e.key === "Enter") openSession(row.name); };
    list.append(li);
  }
  const q = $("#r-search").value;
  $("#r-empty").hidden = out.items.length > 0;
  $("#r-empty-text").textContent = q && r.tag ? `Nothing tagged ${r.tag} matches "${q}".` : q ? `Nothing matches "${q}".`
    : r.tag ? `No meetings tagged ${r.tag}.` : "Your meetings and the audio you import will show up here.";
}
/* tagging from the list (dictado-ng5i.2): + Tag on a row turns into an input with the meeting page's suggestions; Enter
   saves through set_tags (same storage and spelling rule), Escape or leaving the box closes without saving. It only adds:
   removing stays on the meeting's page, and the list shows no suggested tag and no series offer. */
function rowTagAdd(row) {
  const b = document.createElement("button");
  b.type = "button"; b.className = "r-row-tag-add"; b.textContent = "+ Tag"; b.title = "Add a tag";
  b.setAttribute("aria-label", `Add a tag to ${row.title || "Untitled"}`);
  b.onclick = (e) => { e.stopPropagation(); openRowTag(row, b); };  // the row itself opens the meeting
  b.onkeydown = (e) => e.stopPropagation();  // Enter on the button clicks it, never opens the meeting
  return b;
}
function openRowTag(row, btn) {
  closeRowTag();  // one open at a time
  const tags = row.tags || [], known = $("#r-row-tag-known");
  known.textContent = "";
  for (const t of r.tags) {  // the tags in use it doesn't have yet, as on the meeting's page; never a suggested one
    if (tags.some((y) => same(y, t.name))) continue;
    const o = document.createElement("option"); o.value = t.name; known.append(o);
  }
  const input = document.createElement("input");
  input.className = "vc-add r-row-tag-input"; input.maxLength = 40; input.autocomplete = "off"; input.spellcheck = false;
  input.placeholder = "Tag"; input.setAttribute("list", "r-row-tag-known");
  input.setAttribute("aria-label", `Add a tag to ${row.title || "Untitled"}`);
  const o = { name: row.name, row, tags, input };
  input.onclick = (e) => e.stopPropagation();
  input.onkeydown = (e) => {
    e.stopPropagation();  // the row's own Enter opens the meeting
    if (e.key === "Escape") { e.preventDefault(); closeRowTag()?.focus(); return; }
    if (e.key !== "Enter") return;
    e.preventDefault();
    saveRowTag(o);
  };
  input.onblur = () => { if (r.rowTag === o) closeRowTag(); };  // leaving the box: closed, nothing saved
  r.rowTag = o;
  btn.replaceWith(input);
  input.focus({ preventScroll: true });  // the row was in view to be clicked: the list keeps still
}
async function saveRowTag(o) {
  const v = o.input.value.trim();
  if (!v || o.saving) return;
  o.saving = true;
  const out = await api.set_tags(o.name, [...o.tags, v]).catch((e) => ({ ok: false, error: String(e) }));
  o.saving = false;
  if (!out.ok) { toast(out.error || "Couldn't save the tag."); return; }  // the box stays open with the text
  if (r.rowTag === o) r.rowTag = null;  // out.offer (the series) is the meeting page's: never offered on the list
  r.tagsKey = null;  // the row's badges and the chips above the list count it at once
  await renderReuniones();
  [...document.querySelectorAll("#r-list .r-row")].find((x) => x.dataset.name === o.name)?.focus({ preventScroll: true });  // the keyboard stays on the row
}
function closeRowTag() {  // back to + Tag; returns it
  const o = r.rowTag;
  if (!o) return null;
  r.rowTag = null;
  if (!o.input.isConnected) return null;
  const b = rowTagAdd(o.row);
  o.input.replaceWith(b);
  return b;
}
/* tags (dictado-4vms): the user's own labels, e.g. a customer or a recurring meeting. Above the list: All and every
   tag in use with how many meetings have it; one click shows only those, a second click (or All) shows all again. */
const same = (a, b) => String(a).toLowerCase() === String(b).toLowerCase();
function paintTagFilter(inUse) {
  r.tags = inUse;
  const box = $("#r-tags"), key = JSON.stringify([r.tag, inUse]);
  box.hidden = !inUse.length;
  if (key === r.tagsKey) return;  // the list repaints every second: keep the chips (and the focus on one)
  r.tagsKey = key;
  box.textContent = "";
  const pick = (t) => { r.tag = t; renderReuniones(); };
  const all = document.createElement("button");
  all.type = "button"; all.className = "r-tag"; all.textContent = "All";
  all.setAttribute("aria-pressed", String(!r.tag)); all.onclick = () => pick("");
  box.append(all);
  for (const t of inUse) {
    const b = document.createElement("button"), on = same(t.name, r.tag);
    b.type = "button"; b.className = "r-tag"; b.setAttribute("aria-pressed", String(on));
    b.title = on ? "Show all meetings again" : `Show only the ${t.count === 1 ? "meeting" : `${t.count} meetings`} tagged ${t.name}`;
    const n = document.createElement("b"); n.textContent = t.count;
    b.append(t.name, n);
    b.onclick = () => pick(on ? "" : t.name);
    box.append(b);
  }
}
function paintTags(tags) {  // the meeting's page: its tags, each with ×, and Add tag
  r.tagsShown = JSON.stringify(tags);
  const list = $("#r-d-taglist");
  list.textContent = "";
  for (const t of tags) {
    const c = document.createElement("span"); c.className = "vc-chip r-d-tag"; c.textContent = t;
    const x = document.createElement("button"); x.type = "button"; x.className = "vc-x"; x.textContent = "×";
    x.setAttribute("aria-label", `Remove the tag ${t}`); x.title = "Remove this tag";
    x.onclick = () => saveTags(tags.filter((y) => y !== t));
    c.append(x); list.append(c);
  }
  const known = $("#r-tag-known");
  known.textContent = "";
  for (const t of r.tags) {
    if (tags.some((y) => same(y, t.name))) continue;
    const o = document.createElement("option"); o.value = t.name; known.append(o);
  }
  const add = $("#r-tag-add");
  add.disabled = tags.length >= 10;
  add.placeholder = add.disabled ? "10 tags at most" : "Add tag";
  showSuggest();  // dictado-fnnr: a suggested tag the meeting now has goes
}
async function saveTags(tags) {
  const name = r.open;
  const out = await api.set_tags(name, tags).catch((e) => ({ ok: false, error: String(e) }));
  if (!out.ok) { toast(out.error || "Couldn't save the tags."); return; }
  if (r.open !== name) return;
  paintTags(out.tags);
  r.tagsKey = null;  // the chips above the list count again
  r.offer = out.offer || (r.offer && out.tags.some((t) => same(t, r.offer.tag)) ? r.offer : null);
  paintOffer();
}
/* auto tags (dictado-fnnr): a tag added to a calendar meeting offers to tag the whole series; a dashed chip suggests a
   customer tag from the guests' email domain. Both make a rule, listed in Settings > Meetings > Auto tags. */
function paintOffer() {
  const o = r.offer, box = $("#r-tag-offer");
  box.hidden = !o;
  if (!o) return;
  const b = document.createElement("b"); b.textContent = o.tag;
  $("#r-tag-offer-text").replaceChildren(`Tag every “${o.title}” meeting with `, b,
    "?" + (o.others === 1 ? " Also tags the earlier one." : o.others > 1 ? ` Also tags the ${o.others} earlier ones.` : ""));
}
function paintSuggest(sug) {  // what the meeting's page got from Python; shown while the meeting lacks that tag
  r.suggestRaw = sug && !r.suggestGone.has(sug.domain) ? sug : null;  // just clicked: the poll may not know yet
  showSuggest();
}
function showSuggest() {
  const tags = JSON.parse(r.tagsShown || "[]"), raw = r.suggestRaw;
  const sug = raw && tags.length < 10 && !tags.some((t) => same(t, raw.tag)) ? raw : null;
  const key = JSON.stringify(sug);
  if (key === r.suggestKey) return;
  r.suggestKey = key; r.suggest = sug || null;
  $("#r-tag-suggest").hidden = !sug;
  if (!sug) return;
  const add = $("#r-tag-suggest-add");
  add.textContent = `+ Add ${sug.tag}`;  // a suggestion: dashed and blue, so it never reads as a tag it has
  add.title = `Tag this meeting and every meeting with people from ${sug.domain}`;
  add.setAttribute("aria-label", `Tag ${sug.tag}: this meeting and every meeting with people from ${sug.domain}`);
}
async function offerYes() {
  const o = r.offer, name = r.open;
  if (!o) return;
  r.offer = null; paintOffer();
  const out = await api.autotag_title(name, o.tag).catch((e) => ({ ok: false, error: String(e) }));
  if (!out.ok) { toast(out.error || "Couldn't make the rule."); return; }
  if (r.open === name) paintTags(out.tags);
  r.tagsKey = null;
  const rest = `New “${o.title}” meetings get ${o.tag} by themselves.`;
  toast(out.count ? `Tagged ${out.count} earlier meeting${out.count === 1 ? "" : "s"} too. ${rest}` : rest, 4000);
}
function offerNo() {
  const o = r.offer;
  r.offer = null; paintOffer();
  if (o) api.dismiss_autotag("title", o.title, o.tag).catch(() => {});
}
async function suggestAdd() {
  const g = r.suggest, name = r.open;
  if (!g) return;
  r.suggestGone.add(g.domain); paintSuggest(null);
  const out = await api.autotag_domain(name, g.domain, g.tag).catch((e) => ({ ok: false, error: String(e) }));
  if (!out.ok) { toast(out.error || "Couldn't make the rule."); return; }
  if (r.open === name) paintTags(out.tags);
  r.tagsKey = null;
  toast(out.count ? `Added ${g.tag} here and to ${out.count} other meeting${out.count === 1 ? "" : "s"} with people from ${g.domain}.`
    : `Added ${g.tag}. Meetings with people from ${g.domain} get it by themselves.`, 4000);
}
function suggestNo() {
  const g = r.suggest;
  if (!g) return;
  r.suggestGone.add(g.domain); paintSuggest(null);
  api.dismiss_autotag("domain", g.domain).catch(() => {});
}
async function loadKnownTags() {  // the suggestions: every tag in use (a deep link never saw the list)
  try { r.tags = (await api.list_sessions("", "")).tags || []; } catch (e) { r.tags = []; }
}
function dayLabel(iso) {
  const d = new Date(iso || 0), t = new Date(), y = new Date(t); y.setDate(t.getDate() - 1);
  if (isNaN(d)) return "Earlier";
  if (d.toDateString() === t.toDateString()) return "Today";
  if (d.toDateString() === y.toDateString()) return "Yesterday";
  return d.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" });
}
function timeOf(iso) { const d = new Date(iso || 0); return isNaN(d) ? "" : d.toTimeString().slice(0, 5); }
const R_OFF_TITLE = "Start Ecoscribe first";
function paintNow(state) {
  // dictado-gb25: the app isn't running, so nothing it left in meetings.json is live: no Recording card, no Stop
  const off = !!state && state.app === "stopped";
  const offCard = $("#r-off"), offStart = $("#r-off-start");
  if (off && offCard.hidden) offStart.disabled = false;  // a fresh stop: the last Start press is over
  offCard.hidden = !off;
  $("#r-start").title = off ? R_OFF_TITLE : "";
  if (off) {
    $("#r-now").hidden = true;
    $("#r-start").disabled = true;
    $("#r-off-line").textContent = state.left ? "Start it to finish saving the meeting." : "Start it to record meetings. Your meetings are kept.";
    return;
  }
  const m = state && state.meeting;
  $("#r-now").hidden = !m;
  const stopping = !!m && (m.status === "stopping" || m.status === "finalizing");
  $("#r-start").disabled = !!m && !stopping;  // a new call can start while the last one saves: its save finishes after
  if (!m) return;
  $("#r-now-title").textContent = stopping ? "Saving the meeting" : "Recording";
  const lang = (R_LANGS.find(([c]) => c === m.lang) || [null, DICT_LANGS[m.lang] || m.lang])[1];
  $("#r-now-meta").textContent = [m.app ? appName(m.app + ".exe") : "", lang, m.started ? `since ${when(m.started)}` : ""].filter(Boolean).join(" · ");
  $("#r-now-stop").textContent = stopping ? "Finish later" : "Stop";  // dictado-gzc3: put the save off
  $("#r-now-stop").title = stopping ? "Stop saving now; the transcript is made when the PC is idle" : "";
  $("#r-now-open").onclick = () => openSession(m.name);
}
function atBottom(el) { return el.scrollHeight - el.scrollTop - el.clientHeight < 40; }
function renameSpeaker(el) {
  if (el.querySelector("input")) return;
  const label = el.dataset.label, input = document.createElement("input");
  input.className = "r-who-input"; input.value = whoName(label); input.maxLength = 40;
  input.setAttribute("aria-label", "Speaker name");
  el.textContent = ""; el.append(input); input.focus(); input.select();
  let done = false;
  const finish = async (save) => {
    if (done) return; done = true;
    const v = input.value.trim();
    if (save && v !== whoName(label)) {
      const out = await api.rename_speaker(r.open, label, v);
      if (!out.ok) toast(out.error || "Couldn't rename.");
      else if (out.merged) { toast(`Merged into ${whoName(out.merged)}.`); openSession(r.open); return; }  // dictado-gk9
      else r.names = out.names;
    }
    for (const w of document.querySelectorAll(".r-who-edit")) if (w.dataset.label === label) w.textContent = whoName(label);
  };
  input.onkeydown = (e) => { if (e.key === "Enter") finish(true); if (e.key === "Escape") finish(false); e.stopPropagation(); };
  input.onblur = () => finish(true);
  input.onclick = (e) => e.stopPropagation();
}
async function openSession(name) {
  closeRowTag();
  r.open = name; r.next = 0; r.status = null; r.segs = 0; r.speakers = null; r.names = {}; r.tagsShown = null;
  $("#r-tag-add").value = "";
  r.offer = null; paintOffer(); paintSuggest(null);
  r.notesLoaded = false; clearTimeout(r.notesTimer);
  r.repAsked = false; paintReplace(null);
  $("#r-notes-text").value = "";
  $("#r-segs").innerHTML = "";
  $("#r-jump").hidden = true;
  await renderDetail(name);
}
/* the call's summary (dictado-nl5): every point with its moment in the call, and marked when its words weren't found */
const SUM_SECTIONS = [["decisions", "Decisions"], ["todos", "To-dos"], ["open_questions", "Open questions"]];
const atSecs = (at) => String(at || "").split(":").reduce((t, x) => t * 60 + (Number(x) || 0), 0);
function renderSummary(s, summ) {
  const box = $("#r-summary");
  box.hidden = !(summ || s.summary === "running");
  if (box.hidden) return;
  $("#r-sum-check").textContent = summ ? `${summ.checked} of ${summ.total} points found in the call` : "";
  const text = $("#r-sum-text");
  text.textContent = summ ? (summ.summary || "") : "Writing the summary…";
  text.classList.toggle("muted", !summ);
  const lists = $("#r-sum-lists");
  lists.textContent = "";
  if (!summ) return;
  for (const [key, title] of SUM_SECTIONS) {
    const items = summ[key] || [];
    if (!items.length) continue;
    const h = document.createElement("h4"); h.className = "r-sum-h"; h.textContent = title;
    const ul = document.createElement("ul"); ul.className = "r-sum-list";
    for (const it of items) {
      const li = document.createElement("li");
      const txt = document.createElement("span"); txt.className = "r-sum-item";
      txt.textContent = it.text + (it.who ? ` (${it.who})` : "");
      const at = document.createElement("button"); at.type = "button"; at.className = "r-sum-at";
      at.textContent = fmtT(atSecs(it.at)); at.title = "Go to this moment in the transcript";
      at.onclick = () => jumpTo(atSecs(it.at));
      li.append(txt, at);
      if (!it.checked) {
        li.classList.add("unchecked");
        const miss = document.createElement("span"); miss.className = "r-sum-miss"; miss.textContent = "Not found in the call";
        miss.title = "The words this point came from aren't in the transcript near that moment: check it before you rely on it.";
        li.append(miss);
      }
      ul.append(li);
    }
    lists.append(h, ul);
  }
}
function jumpTo(t) {  // the last line that starts at or before t
  const lines = [...$$("#r-segs .r-seg")];
  const li = lines.filter((x) => Number(x.dataset.t0) <= t + 1).pop() || lines[0];
  if (!li) return;
  const list = $("#r-segs");
  list.scrollTop = li.offsetTop - list.offsetTop - 8;
  li.classList.remove("r-seg-hit"); void li.offsetWidth; li.classList.add("r-seg-hit");
}
function whoName(label) { return r.names[label] || SPEAKER[label] || label || ""; }  // transcripts before 1.2.1 say Yo / Otros
function segLi(s, editable) {
  const li = document.createElement("li");
  li.className = "r-seg";
  li.dataset.t0 = s.t0;
  const t = document.createElement("span");
  t.className = "r-t"; t.textContent = fmtT(s.t0);
  const who = document.createElement("span");
  const sp = SPEAKER[s.speaker] || s.speaker || "";
  who.className = "r-who"; who.textContent = whoName(s.speaker);
  who.dataset.who = sp.startsWith("Speaker") ? "Others" : sp;
  if (editable && s.speaker) {
    who.dataset.label = s.speaker; who.tabIndex = 0; who.classList.add("r-who-edit");
    who.title = "Click to name this speaker. Give two speakers the same name to make them one.";
    who.onclick = () => renameSpeaker(who);
    who.onkeydown = (e) => { if (e.key === "Enter") renameSpeaker(who); };
  }
  const p = document.createElement("p");
  p.className = "r-text"; p.textContent = s.text;
  const av = document.createElement("span");  // a conversation, not a table (dictado-6oe.4)
  av.className = "r-av"; av.dataset.who = who.dataset.who; av.setAttribute("aria-hidden", "true");
  const nm = whoName(s.speaker);  // "Me" until the user gives their name in Settings
  av.textContent = nm === "Me" ? "Me" : (nm || "?").slice(0, 1).toUpperCase();
  const head = document.createElement("span"); head.className = "r-seg-head";
  head.append(who, t);
  li.append(av, head, p);
  return li;
}
// What the meeting records (dictado-s1a): the mic and the computer's audio, each with its device, a live
// level and how long it has heard nothing. A source silent while the call app uses another device (or
// silent for long) gets a warning with a one-click switch, so a silent recording is seen during the call.
const SRC_SILENT_S = 30, SRC_LONG_S = 120;  // silent this long with the call on another device / with no better guess
const SRC_WORD = { mic: "hearing you", system: "hearing them" };
let srcPlaced = false, srcFix = null;
// A warning closed with its ×: hidden for that meeting and source, also after the window reopens.
const srcHidden = (() => { try { return JSON.parse(store("ecoscribe.srcwarn.hidden") || "[]"); } catch (e) { return []; } })();
function srcPlace() {
  $("#r-d-live-actions").insertBefore($("#r-src"), $("#r-d-live-actions .r-lang"));  // small meters in the Stop row (look C, picked)
  $("#r-src-fix").onclick = async () => {
    if (!srcFix) return;
    if (!srcFix.device) { await show("ajustes"); window.__secShow?.("dictation"); $("#f-mic")?.scrollIntoView?.({ block: "center" }); return; }
    const out = await api.use_meeting_source(srcFix.kind, srcFix.device).catch(() => ({ ok: false }));
    toast(out.ok ? `Recording ${srcFix.device} from now on.` : out.error || "Couldn't switch.");
  };
  $("#r-src-x").onclick = () => {
    if (!srcFix) return;
    srcHidden.push(`${r.open}:${srcFix.kind}`);
    store("ecoscribe.srcwarn.hidden", JSON.stringify(srcHidden.slice(-20)));
    srcFix = null; $("#r-src-warn").hidden = true;
  };
  srcPlaced = true;
}
function srcWarning(k, s, call) {
  const other = k === "mic" ? call?.mic : call?.out;
  if (!s.quiet_s || s.quiet_s < SRC_SILENT_S || !(other && other !== s.name) && s.quiet_s < SRC_LONG_S) return null;
  const app = call?.app || "The call";
  return {
    kind: k, device: other && other !== s.name ? other : "",
    title: k === "mic" ? "Ecoscribe hears nothing from your mic" : "Ecoscribe hears nothing from the call",
    detail: other && other !== s.name
      ? `It records ${s.name}, but ${app} ${k === "mic" ? "uses" : "plays to"} ${other}.`
      : `It records ${s.name || "the default device"}, silent for ${fmtT(s.quiet_s)}. ${k === "mic" ? "Is it muted, or is the call on another mic?" : "Is the call playing somewhere else?"}`,
  };
}
async function renderSources(recording) {
  const box = $("#r-src"), warn = $("#r-src-warn");
  const out = recording ? await api.meeting_sources(r.open).catch(() => null) : null;
  if (!out || !out.ok) { box.hidden = warn.hidden = true; return; }
  if (!srcPlaced) srcPlace();
  box.hidden = false;
  let bad = null;
  for (const k of ["mic", "system"]) {
    const s = out[k] || {}, row = $(`.r-src-row[data-src="${k}"]`, box);
    const pct = Math.round(Math.min(1, Math.sqrt(s.level || 0) * 4) * 100);  // the same scale as the pill's waveform
    const w = srcWarning(k, s, out.call);
    row.classList.toggle("bad", !!w);
    const bar = $(".r-src-bar", row), state = w ? `silent ${fmtT(s.quiet_s)}` : pct >= 8 ? SRC_WORD[k] : "quiet";
    $("span", bar).style.width = `${pct}%`; bar.setAttribute("aria-valuenow", pct);
    row.title = `${k === "mic" ? "You" : "The others"}: ${s.name || "the default device"} · ${state}`;  // the device on hover
    if (w && !srcHidden.includes(`${r.open}:${k}`)) bad = bad || w;
  }
  srcFix = bad;
  warn.hidden = !bad;
  if (bad) {
    $("#r-src-warn-title").textContent = bad.title;
    $("#r-src-warn-detail").textContent = bad.detail;
    $("#r-src-fix").textContent = bad.device ? `Record ${bad.device}` : "Pick a mic in Settings";
    $("#r-src-fix").hidden = !bad.device && bad.kind !== "mic";
  }
}
const VOICES_WHY = { all: "Remember voices is off in Settings", app: "Off for this app in Settings" };
function paintKept(s) {  // dictado-8db4: the audio a keep time deleted, and whether this meeting's voices are remembered
  const gone = s.status === "done" && !s.audio && !!s.audio_removed;
  r.audio = !!s.audio; r.keptAt = Date.now();
  $("#r-d-gone").hidden = !gone;
  if (gone) $("#r-d-gone").textContent = `Audio deleted on ${new Date(s.audio_removed).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" })}, as set in Settings.`;
  paintVoices(s.voices_off || null);
}
function paintVoices(off) {
  const b = $("#r-voices"), why = VOICES_WHY[off];
  b.setAttribute("aria-checked", String(!off)); b.disabled = !!why;
  $("#r-voices-why").hidden = !why; $("#r-voices-why").textContent = why || "";
}
async function renderDetail(name) {
  $("#r-list-view").hidden = true; $("#r-detail-view").hidden = false;
  const live = r.status === null || r.status === "recording" || r.status === "stopping" || r.status === "finalizing";
  let s, segs = null, summ = null, sug = null;
  try {
    if (live) {
      const out = await api.get_live(name, r.next);
      s = out.session; sug = out.autotag || null;
      notesIn(out.notes);
      if (s.status === "recording" || s.status === "finalizing" || s.status === "stopping") {
        const list = $("#r-segs"), follow = atBottom(list);  // scrolled up to read: stay there
        for (const l of out.lines) list.append(segLi(l, false));
        r.next = out.next;
        r.segs += out.lines.length;
        if (out.lines.length) { if (follow) list.scrollTop = list.scrollHeight; else $("#r-jump").hidden = false; }
      }
    }
    if (!s || !(s.status === "recording" || s.status === "finalizing" || s.status === "stopping")) {
      const out = await api.get_session(name);
      s = out.session; segs = out.segments; summ = out.summary || null; sug = out.autotag || null;
      notesIn(out.notes);
    }
  } catch (e) {
    if (!/FileNotFound|not found/i.test(String(e && (e.message || e)))) { console.error(e); return; }  // a hiccup: next poll retries
    toast("That session no longer exists."); r.open = null; return renderReuniones();
  }
  const changed = s.status !== r.status || (s.speakers || null) !== r.speakers;  // a finished speakers pass relabels the lines
  r.status = s.status; r.speakers = s.speakers || null; r.names = s.speaker_names || {};
  if (document.activeElement !== $("#r-d-title")) $("#r-d-title").value = s.title || "";
  if (r.tagsShown === null) await loadKnownTags();
  if (JSON.stringify(s.tags || []) !== r.tagsShown) paintTags(s.tags || []);
  paintSuggest(sug);
  chip($("#r-d-status"), s);
  $("#r-d-meta").textContent = [when(s.created), s.lang_name, fmtDur(s.duration_s),
    s.source === "import" ? "imported file" : "mic and the computer's audio",
    s.recovered ? `recovered (${s.recovered}): the text ends where the recording stopped` : "",
    s.speakers === "running" ? "identifying speakers…" : "",
    s.speakers === "pending" ? "speakers: waiting to start" : "",
    s.speakers === "failed" ? "couldn't tell the speakers apart" : "",
    s.recognised?.length ? `recognised by voice: ${s.recognised.join(", ")}` : ""].filter(Boolean).join(" · ");
  paintKept(s);
  const recording = s.status === "recording" && !s.paused;  // paused: no Stop, language or sources (dictado-gb25)
  const paused = $("#r-d-paused");
  if (s.paused && paused.hidden) $("#r-d-paused-start").disabled = false;  // a fresh stop: the last Start press is over
  paused.hidden = !s.paused;
  if (recording && document.activeElement !== $("#r-d-lang")) {
    const dl = $("#r-d-lang");
    if (s.lang && ![...dl.options].some((o) => o.value === s.lang)) {  // a language outside the user's list (dictado-607)
      const o = document.createElement("option"); o.value = s.lang; o.textContent = s.lang_name || s.lang; dl.append(o);
    }
    dl.value = s.lang || R_LANGS[0][0];
  }
  $("#r-d-live-actions").hidden = !recording;
  renderSources(recording);
  if (!recording) $("#r-jump").hidden = true;
  $("#r-d-done-actions").hidden = s.status !== "done";
  const working = !s.paused && (s.status === "running" || s.status === "queued" || s.status === "new" || s.status === "downloading");
  $("#r-d-progress").hidden = !working;
  if (working) {
    $("#r-d-progress-fill").style.width = `${s.pct || 0}%`;
    $("#r-d-progress-text").textContent = s.status === "queued" && s.waits === "gpu" ? "Queued: starts when the graphics card is free."  // dictado-e3mn
      : s.status === "queued" || s.status === "new" ? "Queued: starts when the previous one finishes."
      : s.status === "downloading" ? "Downloading this language's model (first time only)." : `${s.pct || 0} %${s.slow ? " · on CPU, slow" : ""}`;
  }
  const people = s.people || [];
  $("#r-people").hidden = !people.length;
  $("#r-people-list").innerHTML = "";
  for (const n of people) {
    const li = document.createElement("li");
    li.innerHTML = '<span class="r-av"></span><span></span>';
    li.firstChild.textContent = n.slice(0, 1).toUpperCase(); li.lastChild.textContent = n;
    $("#r-people-list").append(li);
  }
  if (segs && (changed || $("#r-segs").childElementCount !== segs.length)) {
    const list = $("#r-segs");
    list.innerHTML = "";
    for (const x of segs) list.append(segLi(x, s.status === "done"));
  }
  renderSummary(s, s.status === "done" ? summ : null);
  if (s.status === "done" && s.speakers !== "pending" && s.speakers !== "running" && !r.repAsked) { r.repAsked = true; replaceCheck(name); }
  const n = $("#r-segs").childElementCount;
  $("#r-segs-empty").hidden = n > 0;
  $("#r-segs-empty-text").textContent = s.status === "failed" ? `Failed: ${s.error || "unknown error"}`
    : recording ? "Listening: the first text arrives in a few seconds." : s.paused ? "No text yet." : working ? "The text appears when it finishes." : "This session has no text.";
}
/* the Replace list on a saved transcript (dictado-9lo): offered when it would change something, one Undo after */
const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
async function replaceCheck(name) {
  const out = await api.replace_preview(name).catch(() => ({ ok: false }));
  if (r.open === name) paintReplace(out.ok && out.places > 0 ? { offer: out } : null);
}
function paintReplace(st) {
  $("#r-replace").hidden = !st;
  if (!st) return;
  const o = st.offer;
  if (o) {
    $("#r-replace-title").textContent = `${plural(o.places, "place matches", "places match")} your Replace list`;
    $("#r-replace-detail").textContent = o.pairs.slice(0, 3).map((p) => `${p.heard} → ${p.write}${o.pairs.length > 1 ? ` (${p.n})` : ""}`).join(" · ")
      + (o.pairs.length > 3 ? ` · and ${o.pairs.length - 3} more` : "");
  } else {
    $("#r-replace-title").textContent = `Changed ${plural(st.done, "place", "places")} with your Replace list`;
    $("#r-replace-detail").textContent = "Also in the downloads. The audio is untouched.";
  }
  $("#r-replace-go").hidden = !o; $("#r-replace-undo").hidden = !!o;
  $("#r-replace-later").textContent = o ? "Not now" : "Hide";
}
async function reloadSegs(name) {  // the same lines with their new text, where the reader was
  const list = $("#r-segs"), top = list.scrollTop;
  list.innerHTML = "";
  await renderDetail(name);
  list.scrollTop = top;
}
async function replaceApply() {
  const name = r.open, b = $("#r-replace-go");
  b.disabled = true;
  const out = await api.apply_replacements(name).catch(() => ({ ok: false }));
  b.disabled = false;
  if (!out.ok) { toast(out.error || "Couldn't apply the Replace list."); return; }
  if (r.open !== name) return;
  if (!out.places) { paintReplace(null); toast("Nothing in this transcript matches your Replace list now."); return; }
  await reloadSegs(name);
  paintReplace({ done: out.places });
}
async function replaceUndo() {
  const name = r.open;
  const out = await api.undo_replacements(name).catch(() => ({ ok: false }));
  if (!out.ok) { toast(out.error || "Couldn't undo it."); return; }
  if (r.open !== name) return;
  await reloadSegs(name);
  toast("Undone: the transcript is back as it was.");
  replaceCheck(name);
}
function notesIn(text) {  // once per open: polls must never overwrite what the user is typing
  if (r.notesLoaded) return;
  r.notesLoaded = true;
  $("#r-notes-text").value = text || "";
}
function notesWire() {
  const box = $("#r-notes-text"), state = $("#r-notes-state");
  box.addEventListener("input", () => {
    clearTimeout(r.notesTimer);
    const name = r.open;
    state.textContent = "Saving…";
    r.notesTimer = setTimeout(async () => {
      const out = await api.save_notes(name, box.value).catch(() => ({ ok: false }));
      state.textContent = out.ok ? "Saved." : "Couldn't save the notes.";
    }, 600);
  });
}
async function rKept() {  // a finished meeting left open: its audio, or all of it, can go meanwhile (dictado-8db4)
  if (!r.audio || Date.now() - r.keptAt < 30000) return;
  r.keptAt = Date.now();
  const name = r.open;
  try { const s = (await api.get_session(name)).session; if (r.open === name) paintKept(s); }
  catch (e) { if (r.open === name) await renderDetail(name); }  // gone: it says so and goes back to the list
}
function rPoll() {
  clearInterval(r.timer);
  r.timer = setInterval(async () => {
    if (current !== "reuniones" || r.busy) return;  // a slow call must not run twice and append lines twice
    r.busy = true;
    try {
      if (r.open) { if (ACTIVE.has(r.status) || r.status === null || r.speakers === "pending" || r.speakers === "running") await renderDetail(r.open); else await rKept(); }
      else if (document.activeElement !== $("#r-search")) await renderReuniones();
      else await rFollowApp();
    } finally { r.busy = false; }
  }, 1000);
}
// dictado-gb25: the list isn't rebuilt while the search box or a row's tag box has focus, but the live card and the
// chips still follow the app stopping or starting. The rows are read again only when that changes: with words in the
// search box a read is a full search
async function rFollowApp() {
  let st, out;
  try {
    st = await api.meetings_state();
    if (st.app !== r.app) out = await api.list_sessions($("#r-search").value, r.tag);
  } catch (e) { return; }
  if (out) paintFollow(out); else paintNow(st);
}
function paintFollow(out) {
  paintNow(out.state); r.app = out.state.app;
  const rows = new Map(out.items.map((x) => [x.name, x]));
  for (const li of $$("#r-list .r-row")) {
    const row = rows.get(li.dataset.name), st = $(".r-chip", li);
    if (row && st) chip(st, row);
  }
}
async function rStart() {
  $("#r-start").disabled = true;
  const out = await api.start_meeting(rLang());
  if (!out.ok) { $("#r-start").disabled = false; toast(out.error || "Couldn't start."); return; }
  toast("Taking notes.");
  if (out.dir) openSession(out.dir.split(/[\\/]/).pop());
  else renderReuniones();
}
async function rStop() {
  if ($("#r-now-stop").textContent === "Finish later") return rSaveLater();
  const out = await api.stop_meeting();
  if (!out.ok) { toast(out.error || "Couldn't stop."); return; }
  toast("Stopping: saving the transcript.");
  if (r.open) renderDetail(r.open); else renderReuniones();
}
async function rSaveLater() {  // dictado-gzc3
  const out = await api.save_later();
  if (!out.ok) { toast(out.error || "Couldn't stop the save."); return; }
  toast("Saving stopped. The transcript is made when the PC is idle; the live text is there until then.");
  if (r.open) renderDetail(r.open); else renderReuniones();
}
async function rImport(paths) {
  if (!paths || !paths.length) return;
  const out = await api.import_files(paths, rLang());
  if (!out.ok) { toast(out.error || "Couldn't import."); return; }
  toast(paths.length === 1 ? "Queued for transcription." : `${paths.length} files queued.`);
  r.open = null;
  setTimeout(renderReuniones, 600);
}
async function rDropped(paths) {  // from Python's drop handler: full paths of the dropped files
  $("#r-drop").hidden = true;
  if (current !== "reuniones") await show("reuniones");
  const ok = (paths || []).filter(Boolean);
  if (!ok.length) { toast(MAC ? "Drag the file from Finder." : "Drag the file from Windows Explorer."); return; }
  await rImport(ok);
}
function fillMeetPickers() {  // Record meeting / files, and a recording meeting's language
  const has = (c) => R_LANGS.some(([v]) => v === c), opts = R_LANGS.map(([value, label]) => ({ value, label }));
  const stored = store("ecoscribe.r-lang");  // else Settings' meeting language; a stored one may have been removed
  fillSelect($("#r-lang"), opts, has(stored) ? stored : has(R_DEFAULT) ? R_DEFAULT : R_LANGS[0][0]);
  fillSelect($("#r-d-lang"), opts, $("#r-d-lang").value || R_LANGS[0][0]);
}
function rWire() {
  fillMeetPickers();
  const sel = $("#r-lang");
  sel.onchange = () => store("ecoscribe.r-lang", sel.value);
  $("#r-start").onclick = rStart;
  $("#home-record").onclick = async () => { await show("reuniones"); rStart(); };  // Home's quick actions (dictado-6oe.3)
  $("#home-file").onclick = async () => { const out = await api.pick_files(); if (out.paths && out.paths.length) { await show("reuniones"); rImport(out.paths); } };
  $("#recent-all").onclick = (e) => { e.preventDefault(); show("historial"); };
  $("#r-now-stop").onclick = rStop;
  $("#r-off-start").onclick = () => startApp($("#r-off-start"));
  $("#side-start").onclick = () => startApp($("#side-start"));
  $("#r-d-paused-start").onclick = () => startApp($("#r-d-paused-start"));
  document.addEventListener("click", (e) => {  // the Copy and ··· menus: close after a choice or a click elsewhere
    for (const m of $$("details.menu[open]")) if (!m.contains(e.target) || e.target.closest(".menu-item")) m.open = false;
  });
  $("#r-d-stop").onclick = rStop;
  $("#r-segs").addEventListener("scroll", () => { if (atBottom($("#r-segs"))) $("#r-jump").hidden = true; });
  $("#r-jump").onclick = () => { const l = $("#r-segs"); l.scrollTop = l.scrollHeight; $("#r-jump").hidden = true; };
  const dl = $("#r-d-lang");
  dl.onchange = async () => {
    const out = await api.set_meeting_lang(dl.value);
    toast(out.ok ? `Now transcribing in ${dl.selectedOptions[0].textContent}. The final transcript uses it for the whole meeting.` : out.error || "Couldn't change the language.");
  };
  $("#r-import").onclick = async () => { const out = await api.pick_files(); rImport(out.paths); };
  $("#r-search").addEventListener("input", () => { clearTimeout(searchTimer); searchTimer = setTimeout(renderReuniones, 120); });
  $("#r-back").onclick = () => { r.open = null; renderReuniones(); };
  $("#r-tag-offer-yes").onclick = offerYes; $("#r-tag-offer-no").onclick = offerNo;  // dictado-fnnr
  $("#r-tag-suggest-add").onclick = suggestAdd; $("#r-tag-suggest-x").onclick = suggestNo;
  $("#r-tag-add").addEventListener("keydown", (e) => {  // Enter adds the tag typed or picked from the suggestions
    if (e.key === "Escape") { e.target.value = ""; return; }
    if (e.key !== "Enter") return;
    e.preventDefault();
    const v = e.target.value.trim();
    if (!v) return;
    e.target.value = "";
    saveTags([...JSON.parse(r.tagsShown || "[]"), v]);
  });
  $("#r-d-title").addEventListener("change", async () => {
    const out = await api.rename_session(r.open, $("#r-d-title").value);
    if (!out.ok) toast(out.error); else toast("Title saved.");
  });
  $("#r-copy").onclick = async () => { await api.copy_transcript(r.open, "text"); toast("Copied."); };
  $("#r-copy-claude").onclick = async () => { await api.copy_transcript(r.open, "claude"); toast("Copied with date, app and language, ready to paste into Claude."); };
  $("#r-email").onclick = async () => {  // dictado-fnw: the user's mail program sends, never Ecoscribe
    const res = await api.email_participants(r.open);
    if (!res.ok) { toast(res.error || "Couldn't open a draft."); return; }
    if (res.via === "calendar") {  // dictado-qxr: no guest list and no calendar to ask: Google Calendar on the call's day
      const day = new Date(res.day + "T12:00").toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" });
      toast(`Transcript copied. Google Calendar is open on ${day}: click this call, then Email guests (the envelope), and paste.`, 9000);
      return;
    }
    const who = res.to.length ? `to ${res.to.length} ${res.to.length === 1 ? "person" : "people"}` : "with an empty To (no calendar invite)";
    toast(res.inline ? `Draft opened ${who}. Check it and press Send.` : `Draft opened ${who}. The transcript is copied: paste it in, then Send.`, 5000);
  };
  $("#r-slack").onclick = async () => {  // dictado-pnuy: the .md as a file on the clipboard; the user pastes it in Slack
    const res = await api.share_slack(r.open);
    if (!res.ok) { toast(res.error || "Couldn't copy the transcript."); return; }
    toast(`Slack is opening with the transcript copied as a file. Open the chat and press ${MAC ? "Cmd" : "Ctrl"}+V.`, 7000);
  };
  $("#r-copy-summary").onclick = async () => { await api.copy_transcript(r.open, "summary"); toast("Summary prompt copied: paste it into Claude."); };
  for (const b of $$("[data-fmt]")) b.onclick = () => download(r.open, b.dataset.fmt);
  $("#r-folder").onclick = () => api.open_folder(r.open);
  $("#r-replace-go").onclick = replaceApply;
  $("#r-replace-undo").onclick = replaceUndo;
  $("#r-replace-later").onclick = () => paintReplace(null);
  $("#r-voices").onclick = async () => {  // dictado-8db4
    const on = $("#r-voices").getAttribute("aria-checked") !== "true";
    const out = await api.set_session_voices(r.open, on).catch(() => ({ ok: false }));
    if (!out.ok) { toast(out.error || "Couldn't save it."); return; }
    paintVoices(out.voices_off);
    toast(on ? "Voices from this meeting are remembered." : "Voices from this meeting aren't remembered. The ones already known stay.");
  };
  $("#r-delete").onclick = async () => {
    try { paintKept((await api.get_session(r.open)).session); } catch (e) { /* as last shown */ }  // the audio may have gone since (dictado-8db4)
    if (!confirm(`Delete this transcript${r.audio ? " and its audio" : ""}? This can't be undone.`)) return;
    const out = await api.delete_session(r.open);
    if (!out.ok) { toast(out.error); return; }
    r.open = null; toast("Deleted."); renderReuniones();
  };
  // drag and drop: the page shows where to drop; Python reads the full paths (pywebview DOM drop event)
  let depth = 0;
  const dragging = (e) => e.dataTransfer && [...(e.dataTransfer.types || [])].includes("Files");
  document.addEventListener("dragenter", (e) => { if (!dragging(e)) return; depth++; $("#r-drop").hidden = false; });
  document.addEventListener("dragleave", () => { depth = Math.max(0, depth - 1); if (!depth) $("#r-drop").hidden = true; });
  document.addEventListener("dragover", (e) => { if (dragging(e)) e.preventDefault(); });
  document.addEventListener("drop", (e) => {
    e.preventDefault(); depth = 0; $("#r-drop").hidden = true;
    if (!window.pywebview) rDropped([...(e.dataTransfer?.files || [])].map((f) => f.path || f.name));  // demo / tests
  });
  rPoll();
}

/* ---------------------------------------------------------------- historial */
let searchTimer = null;
let hKind = "all";  // History's filter: all | dict | meet (dictado-6oe.5)
const H_CLAMP_CHARS = 240;  // longer than about three lines: clamped, with Show all (dictado-rtpi)
let hStamp = null;  // the history file as last drawn (dictado-sgkj)
async function renderHistory() {
  const q = $("#search").value;
  hStamp = api.history_stamp ? await api.history_stamp().catch(() => null) : null;
  const h = await api.get_history(200, q);
  let meets = [];
  try { meets = (await api.list_sessions(q)).items; } catch (e) { meets = []; }
  const list = $("#history");
  list.innerHTML = "";
  const rows = [...h.items.map((x) => ({ kind: "dict", ts: x.ts, x })), ...meets.map((x) => ({ kind: "meet", ts: x.created, x }))]
    .filter((row) => hKind === "all" || row.kind === hKind)
    .sort((a, b) => String(b.ts).localeCompare(String(a.ts)));
  let day = null, group = null;
  for (const row of rows) {
    const d = dayLabel(row.ts);  // grouped by day, a card each (dictado-6oe.5)
    if (d !== day) {
      day = d;
      const hd = document.createElement("li"); hd.className = "r-day"; hd.textContent = d; list.append(hd);
      const g = document.createElement("li"); g.className = "h-group"; group = document.createElement("ol"); group.className = "h-group-list";
      g.append(group); list.append(g);
    }
    if (row.kind === "meet") { group.append(meetingHistoryItem(row.x)); continue; }
    const r = row.x;
    const li = document.createElement("li");
    li.className = "h-item"; if (r.id) li.dataset.id = r.id;
    const t = document.createElement("span"); t.className = "h-time"; t.textContent = timeOf(r.ts);
    const p = document.createElement("p");
    p.className = "h-text"; p.textContent = r.text.trim();
    if (r.failed) { li.classList.add("h-failed"); p.classList.add("muted"); p.textContent = "No text from this dictation. Its recording is kept: press Retry."; }  // dictado-las5
    const meta = document.createElement("div");
    meta.className = "h-meta";
    const tag = (txt, cls = "") => { const b = document.createElement("span"); b.className = "h-tag " + cls; b.textContent = txt; meta.append(b); };
    if (r.text.trim().length > H_CLAMP_CHARS) {  // a long one shows its first lines (dictado-rtpi)
      p.classList.add("h-clamp");
      const more = document.createElement("button"); more.type = "button"; more.className = "h-more"; more.textContent = "Show all";
      more.onclick = () => { const open = p.classList.toggle("h-clamp"); more.textContent = open ? "Show all" : "Show less"; };
      meta.append(more);
    }
    if (r.lang && !String(r.lang).includes("+")) tag(String(r.lang).toUpperCase(), "h-tag-line");
    if (appName(r.target)) tag(appName(r.target));
    if (r.pasted === false && !r.failed) tag("Not pasted: copy it here", "h-tag-dark");
    if (r.retried) tag("Retried", "h-tag-blue");
    const btns = document.createElement("div");
    btns.className = "h-btns";
    if (r.audio && r.id) btns.append(retryButton(r, p));
    if (!r.failed) {  // no text yet: nothing to copy or fix
      const btn = document.createElement("button");
      btn.className = "btn btn-ghost btn-sm h-copy"; btn.textContent = "Copy";
      btn.onclick = () => copy(r.text, btn);
      btns.append(btn);
      const ed = document.createElement("button");  // dictado-1ph
      ed.className = "btn btn-ghost btn-sm h-copy h-edit-btn"; ed.textContent = "Edit"; ed.title = "Fix the text; a name you fix can be learned";
      ed.onclick = () => editDictation(r, li, p, btns);
      btns.append(ed);
    }
    const del = document.createElement("button");  // dictado-vfo
    del.className = "btn btn-ghost btn-sm h-copy h-del"; del.textContent = "Delete"; del.title = "Delete this dictation";
    del.onclick = () => deleteDictation(r, li);
    btns.append(del);
    li.append(t, p, btns, meta);
    group.append(li);
  }
  for (const c of $$("#history .h-clamp")) {
    if (c.clientHeight && c.scrollHeight <= c.clientHeight + 1) { c.classList.remove("h-clamp"); $(".h-more", c.closest(".h-item"))?.remove(); }
  }
  const empty = rows.length === 0;
  $("#history-empty").hidden = !empty;
  $("#history-empty-text").textContent = q ? `Nothing matches "${q}".` : "Everything you dictate will show up here.";
  const count = h.stats.total ? `${fmtNum(h.stats.total)} dictations · ${fmtNum(h.stats.total_words)} words` : "";
  $("#history-count").textContent = count;
  $("#history-sub").textContent = count ? count + " · kept on this computer" : "";
  $("#history-clear").hidden = !h.stats.total;
  const demo = $('#history .h-item[data-id="d1b"]');  // screenshots of the edit and the offer
  if (demo && params.get("hedit") === "1") demo.querySelector(".h-edit-btn").click();
  if (demo && params.get("learn") === "1") {
    showLearn(demo, [{ kind: "word", write: "Quintavelle" }, { kind: "replace", heard: "eco scribe", write: "Ecoscribe" }]);
    demo.scrollIntoView?.({ block: "center" });
  }
}

/* History > Edit (dictado-1ph): fix the text in place; a misheard name you fix is offered for next
   time (Your words, or a Replace rule when it's already there). Nothing is learned until a chip is clicked. */
function editDictation(r, li, p, btns) {
  if (li.querySelector(".h-edit")) return;
  const box = document.createElement("textarea");
  box.className = "h-edit"; box.value = r.text.trim(); box.setAttribute("aria-label", "Dictation text");
  box.rows = Math.min(8, Math.max(2, Math.ceil(box.value.length / 70)));
  const bar = document.createElement("div"); bar.className = "h-edit-bar";
  const hint = document.createElement("span"); hint.className = "muted small"; hint.textContent = "Fix a misheard name and Ecoscribe offers to learn it.";
  const cancel = document.createElement("button"); cancel.type = "button"; cancel.className = "btn btn-ghost btn-sm"; cancel.textContent = "Cancel";
  const save = document.createElement("button"); save.type = "button"; save.className = "btn btn-primary btn-sm"; save.textContent = "Save";
  bar.append(hint, cancel, save);
  const close = () => { box.remove(); bar.remove(); p.hidden = false; btns.hidden = false; };
  cancel.onclick = close;
  box.onkeydown = (e) => {
    if (e.key === "Escape") close();
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) save.click();
  };
  save.onclick = async () => {
    const text = box.value.trim();
    if (!text || text === r.text.trim()) { close(); return; }
    save.disabled = true;
    const res = await api.edit_dictation(r.id || "", r.id ? "" : r.ts, text);
    save.disabled = false;
    if (!res.ok) { toast(res.error || "Couldn't save it."); return; }
    r.text = res.text; p.textContent = res.text; close();
    if ((res.learn || []).length) showLearn(li, res.learn); else toast("Saved.");
  };
  p.hidden = true; btns.hidden = true;
  p.after(box, bar);
  box.focus();
}
function showLearn(li, items) {  // one quiet line of chips under the dictation (look B, picked)
  li.querySelector(".h-learn")?.remove();
  const box = document.createElement("div"); box.className = "h-learn h-learn-chips";
  const lab = document.createElement("span"); lab.className = "muted small"; lab.textContent = "Learn for next time:";
  box.append(lab);
  for (const s of items) {
    const chip = document.createElement("button"); chip.type = "button"; chip.className = "h-learn-chip";
    chip.textContent = s.kind === "replace" ? `${s.heard} → ${s.write}` : `+ ${s.write}`;
    chip.title = s.kind === "replace" ? "Add a Replace rule" : "Add to Your words";
    chip.onclick = async () => {
      const out = await api.learn_word(s.kind, s.write, s.heard || "");
      if (!out.ok) { toast(out.error || "Couldn't learn it."); return; }
      chip.disabled = true; chip.classList.add("done"); chip.textContent = `✓ ${s.write}`;
    };
    box.append(chip);
  }
  const x = document.createElement("button"); x.type = "button"; x.className = "btn btn-ghost btn-sm"; x.textContent = "Not now";
  x.onclick = () => box.remove();
  box.append(x);
  li.append(box);
}

/* History > Delete (dictado-vfo): the row goes at once; the line and its audio after a few seconds to Undo. */
async function deleteDictation(r, li) {
  li.hidden = true;
  const undone = await toastUndo("Dictation deleted.", () => { li.hidden = false; });
  if (undone) return;
  const res = await api.delete_dictation(r.id || "", r.id ? "" : r.ts);
  if (!res.ok) { li.hidden = false; toast(res.error || "Couldn't delete it."); return; }
  renderHistory();
}

/* History > Retry (dictado-a2r): transcribe a recent dictation again, by itself or in a language.
   Only the last few keep their audio, so only those have the button. */
let retryLangs = null;
function retryButton(r, textEl) {
  const wrap = document.createElement("div");
  wrap.className = "h-retry";
  const b = document.createElement("button");
  b.className = "btn btn-ghost btn-sm h-copy"; b.textContent = "Retry ▾";
  const menu = document.createElement("div");
  menu.className = "h-menu"; menu.hidden = true;
  b.onclick = async (e) => {
    e.stopPropagation();
    $$(".h-menu").forEach((m) => { if (m !== menu) m.hidden = true; });
    if (!retryLangs) {
      try {
        const st = await api.get_settings();
        const lab = Object.fromEntries([...st.options.languages, ...st.options.all_languages].map((o) => [o.value, o.label]));
        retryLangs = st.values.languages.split(",").filter(Boolean).map((c) => [c, lab[c] || c]);
      } catch { retryLangs = []; }
    }
    menu.innerHTML = "";
    for (const [code, label] of [["", "Again, detect the language"], ...retryLangs.map(([c, l]) => [c, `Again, in ${l}`])]) {
      const it = document.createElement("button");
      it.type = "button"; it.className = "h-menu-item"; it.textContent = label;
      it.onclick = async (ev) => {
        ev.stopPropagation();
        menu.hidden = true;
        b.disabled = true; b.textContent = "Retrying…";
        const wasFailed = r.failed;
        const res = await api.retry_dictation(r.id, code);
        b.disabled = false; b.textContent = "Retry ▾";
        if (!res.ok) { toast(res.error || "Couldn't retry it."); return; }
        r.text = res.text; textEl.textContent = res.text.trim();
        toast("Done: the new text is copied, paste it where you need it.");
        if (wasFailed) renderHistory();  // it has text now: a line like the others
      };
      menu.append(it);
    }
    menu.hidden = !menu.hidden;
  };
  wrap.append(b, menu);
  return wrap;
}
document.addEventListener("click", () => $$(".h-menu").forEach((m) => (m.hidden = true)));

function meetingHistoryItem(m) {  // a meeting transcript in History: opens in Meetings, .md to Downloads
  const li = document.createElement("li");
  li.className = "h-item h-meeting";
  const p = document.createElement("p");
  p.className = "h-text"; p.textContent = m.title || "Untitled";
  const st = document.createElement("span"); st.className = "r-chip"; chip(st, m);
  const meta = document.createElement("div");
  meta.className = "h-meta";
  meta.textContent = [m.source === "import" ? "Imported file" : "Meeting", m.lang_name, fmtDur(m.duration_s)].filter(Boolean).join(" · ");
  if (m.status !== "done") meta.prepend(st);  // a finished one needs no chip (dictado-6oe.5)
  const t = document.createElement("span"); t.className = "h-time"; t.textContent = timeOf(m.created);
  const btns = document.createElement("div");
  btns.className = "h-btns";
  const open = document.createElement("button");
  open.className = "btn btn-ghost btn-sm"; open.textContent = "Open";
  open.onclick = () => show("reuniones/" + m.name);
  btns.append(open);
  if (m.status === "done") {
    const dl = document.createElement("button");
    dl.className = "btn btn-ghost btn-sm"; dl.textContent = "Download .md";
    dl.onclick = () => download(m.name, "md");
    btns.append(dl);
  }
  li.append(t, p, btns, meta);
  return li;
}

/* ---------------------------------------------------------------- ajustes */
let saved = null;   // values as last loaded/saved
// Never record (dictado-p49p.3): call apps (by the name the detector knows) and words in a browser window's title
// and Remember voices > Not in these apps (dictado-8db4): the same chips and picker over a list of its own
const nr = { apps: [], words: [], voice: [], labels: {} };
const NR_APPS = [["apps", "#nr-apps", "#nr-apps-empty", "#nr-app-add"], ["voice", "#nv-apps", "#nv-apps-empty", "#nv-app-add"]];
function nrChip(text, onRemove) {
  const chip = document.createElement("span"); chip.className = "vc-chip"; chip.textContent = text;
  const x = document.createElement("button"); x.type = "button"; x.className = "vc-x"; x.textContent = "×";
  x.title = `Remove ${text}`; x.setAttribute("aria-label", x.title);
  x.onclick = () => { onRemove(); nrRender(); dirty(); };
  chip.append(x);
  return chip;
}
function nrRender() {
  for (const [list, chips, empty, add] of NR_APPS) {
    $(chips).replaceChildren(...nr[list].map((a) => nrChip(nr.labels[a] || a, () => { nr[list] = nr[list].filter((x) => x !== a); })));
    $(empty).hidden = nr[list].length > 0;
    const sel = $(add), free = Object.keys(nr.labels).filter((a) => !nr[list].includes(a));
    sel.replaceChildren(new Option("Add an app…", ""), ...free.map((a) => new Option(nr.labels[a], a)));
    sel.disabled = free.length === 0;
  }
  $("#nr-words").replaceChildren(...nr.words.map((w) => nrChip(w, () => { nr.words = nr.words.filter((x) => x !== w); })));
}
function nrAddWord() {
  const inp = $("#nr-word-in"), w = inp.value.trim().replace(/\s+/g, " ");
  if (w && !nr.words.some((x) => x.toLowerCase() === w.toLowerCase())) { nr.words = [...nr.words, w]; nrRender(); dirty(); }
  inp.value = "";
}
function nrInit(s) {
  nr.labels = Object.fromEntries((s.options.call_apps || []).map((o) => [o.value, o.label]));
  nr.apps = [...(s.values.not_call_apps || [])]; nr.words = [...(s.values.not_calls || [])];
  nr.voice = [...(s.values.no_voice_apps || [])];
  for (const [list, , , add] of NR_APPS) {
    const sel = $(add);
    sel.onchange = (e) => { e.stopPropagation(); if (sel.value && !nr[list].includes(sel.value)) { nr[list] = [...nr[list], sel.value]; nrRender(); dirty(); } };
  }
  const inp = $("#nr-word-in");
  inp.onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); nrAddWord(); } };
  inp.oninput = (e) => e.stopPropagation(); inp.onchange = (e) => e.stopPropagation();  // a word counts once it's added
  $("#nr-word-add").onclick = nrAddWord;
  nrRender();
}
function formValues() {
  return {
    hotkey: $("#f-hotkey").value, mic: $("#f-mic").value,
    languages: $$("#f-languages input:checked").map((i) => i.value).join(",") || "en",
    extra_languages: [...extraLangs],
    sounds: $("#f-sounds").checked, overlay: $("#f-overlay").checked, live_text: $("#f-live-text").checked, insights: $("#f-insights").checked, speech_feedback: $("#f-speech-feedback").checked, unmute: $("#f-unmute").checked, startup: $("#f-startup").checked,
    meet_mode: $("#f-meet-mode").value, meet_end: $("#f-meet-end").value, meet_lang: $("#f-meet-lang").value,
    meet_langs: [...meetLangs],  // dictado-f9wr
    on_demand: $("#f-on-demand").checked,
    speakers: $("#f-speakers").checked, voice_commands: $("#f-voice-commands").checked,
    voice_phrases: vcSaved(),  // dictado-67v
    voice_langs: vcLangs,  // dictado-gee5: [] = every language
    self_corrections: $("#f-self-corrections").checked, command_mode: $("#f-command-mode").checked, command_key: $("#f-command-key").value,
    command_style_file: $("#f-command-style-file").value,  // dictado-jq7p
    screen_names: $("#f-screen-names").checked, read_inside_windows: LINUX ? $("#f-inside").checked : undefined,  // dbae.16
    hold_to_talk: $("#f-hold").checked, numpad_enter: $("#f-numpad-enter").checked,
    theme: $("#f-theme").value || "system",
    not_call_apps: [...nr.apps], not_calls: [...nr.words],  // dictado-p49p.3
    no_voice_apps: [...nr.voice], keep_audio_days: $("#f-keep-audio").value, keep_transcripts_days: $("#f-keep-transcripts").value,  // dictado-8db4
    voice_memory: $("#f-voice-memory").checked, auto_tags: $("#f-auto-tags").checked, debug_log: $("#f-debug-log").checked, update_check: $("#f-update-check").checked, auto_update: $("#f-auto-update").checked, calendar_url: $("#f-calendar").value.trim(), my_name: $("#f-my-name").value.trim(),
    vocabulary: $("#f-vocabulary").value.split("\n").map((w) => w.trim()).filter(Boolean).join("\n"),
    snippets: $$(".snip").map((r) => ({ trigger: $(".snip-trigger", r).value.trim().toLowerCase().replace(/\s+/g, " "),
                                       text: $(".snip-text", r).value }))
      .filter((x) => x.trigger && x.text.trim()),
    replacements: $$(".rep").map((r) => ({ heard: $(".rep-heard", r).value.trim(), write: $(".rep-write", r).value.trim() }))
      .filter((x) => x.heard && x.write),
    per_app_styles: $("#f-per-app").checked,
    app_styles: $$("#st-rows .st-row").map((row) => {
      const [capital, full_stop] = $('.seg[aria-checked="true"]', row).dataset.look.split(",").map((x) => x === "1");
      return { kind: row.dataset.kind, capital, full_stop, commands: $(".st-vc input", row).checked };
    }),
  };
}
// Style per app (dictado-h0m): one row per kind of app, a menu of how a sentence comes out there, and voice commands.
const ST_SAMPLE = "Check the logs first.";
const ST_LOOKS = [[true, true], [true, false], [false, false]];  // [capital first, full stop]
function stName(capital, fullStop) {  // dictado-lrm: each choice says what it does, then shows it
  return capital ? (fullStop ? "Normal" : "No full stop") : (fullStop ? "Lower case start" : "Lower case, no full stop");
}
function stSample(capital, fullStop) {
  let t = ST_SAMPLE;
  if (!capital) t = t[0].toLowerCase() + t.slice(1);
  if (!fullStop) t = t.replace(/\.$/, "");
  return t;
}
function stylesCard(rows) {
  const body = $("#st-rows"); body.innerHTML = "";
  for (const r of rows || []) {
    const row = document.createElement("div"); row.className = "row st-row"; row.dataset.kind = r.kind;
    row.innerHTML = '<span class="row-text"><span class="row-label"></span><span class="muted small"></span></span>'
      + '<span class="st-pick"><span class="segmented st-looks" role="radiogroup"></span><span class="st-out"></span></span>'
      + '<label class="st-vc"><input type="checkbox" class="switch"><span class="muted small">Voice commands</span></label>';
    $(".row-label", row).textContent = r.label; $(".muted", row).textContent = r.apps;
    const segs = $(".st-looks", row), mine = [!!r.capital, !!r.full_stop];
    segs.setAttribute("aria-label", `${r.label}: how a sentence comes out`);
    const looks = ST_LOOKS.some(([c, f]) => c === mine[0] && f === mine[1]) ? ST_LOOKS : [...ST_LOOKS, mine];  // a saved mix stays
    for (const [c, f] of looks) {
      const b = document.createElement("button"); b.type = "button"; b.className = "seg"; b.setAttribute("role", "radio");
      b.dataset.look = `${+c},${+f}`; b.textContent = stName(c, f).replace("Lower case, no full stop", "Lower case");
      b.setAttribute("aria-checked", String(c === mine[0] && f === mine[1]));
      b.onclick = () => { for (const x of $$(".seg", segs)) x.setAttribute("aria-checked", String(x === b)); stylesState(); dirty(); };
      segs.append(b);
    }
    const vc = $(".st-vc input", row); vc.checked = !!r.commands;
    vc.onchange = () => { stylesState(); dirty(); };
    body.append(row);
  }
  stylesState();
}
function stylesState() {
  const on = $("#f-per-app").checked, vc = $("#f-voice-commands").checked;
  $("#st-wrap").classList.toggle("off", !on);
  for (const row of $$("#st-rows .st-row")) {
    const cur = $('.seg[aria-checked="true"]', row).dataset.look.split(",").map((x) => x === "1");
    $(".st-out", row).textContent = stSample(...cur);
    for (const b of $$(".seg", row)) b.disabled = !on;
    $(".st-vc input", row).disabled = !on || !vc;
    $(".st-vc span", row).textContent = on && !vc ? "Voice commands (off in Words)" : "Voice commands";
  }
}
// Languages you dictate in (dictado-ehs): English, plus the ones the user added from "Add a language".
// dictado-607: a built-in language nobody ticked (Swedish) waits in the picker like any other, so the
// card and the voice commands show only the user's own languages.
let extraLangs = [], langNames = {}, baseLangs = ["en", "sv"], shownBase = [];
function langCard(on) {
  const box = $("#f-languages");
  box.innerHTML = "";
  for (const code of ["en", ...shownBase, ...extraLangs]) {
    const l = document.createElement("label"); l.className = "lang-check";
    const i = document.createElement("input"); i.type = "checkbox"; i.value = code; i.checked = on.has(code);
    i.onchange = () => { if (!$$("#f-languages input:checked").length) i.checked = true; phraseTables(); dirty(); };  // at least one
    l.append(i, document.createTextNode(langNames[code] || code));
    if (code !== "en") {
      const x = document.createElement("button"); x.type = "button"; x.className = "lang-x"; x.textContent = "×";
      x.title = `Remove ${langNames[code] || code}`; x.setAttribute("aria-label", x.title);
      x.onclick = (e) => { e.preventDefault(); extraLangs = extraLangs.filter((c) => c !== code); shownBase = shownBase.filter((c) => c !== code);
        const checks = currentChecks(on); checks.delete(code); if (![...checks].length) checks.add("en");
        langCard(checks); dirty(); };
      l.append(x);
    }
    box.append(l);
  }
  const add = $("#lang-add");
  add.innerHTML = '<option value="">Add a language…</option>';
  for (const [code, label] of Object.entries(langNames).sort((a, b) => a[1].localeCompare(b[1]))) {
    if (code === "en" || shownBase.includes(code) || extraLangs.includes(code)) continue;
    const o = document.createElement("option"); o.value = code; o.textContent = label; add.append(o);
  }
  add.onchange = () => {
    if (!add.value) return;
    (baseLangs.includes(add.value) ? shownBase : extraLangs).push(add.value);
    const checks = currentChecks(on); checks.add(add.value);  // a new language is ticked right away
    langCard(checks); dirty();
  };
  phraseTables();
}
// Meeting languages (dictado-f9wr): what the call box, the tray and the Meetings page offer. A list of its own: a
// language here never joins the dictation ones, so dictation stays on the fast model.
let meetLangs = [], meetDefault = "";  // meetDefault: the saved one, also a mix typed into the file that isn't offered
function meetOptions(langs) {  // like languages.meeting_options
  const label = (c) => langNames[c] || c, mix = langs.length === 2 ? langs.map(label).join(" + ") : "Mixed: " + langs.map((c) => c.toUpperCase()).join(" · ");
  return [...langs.map((c) => ({ value: c, label: label(c) })), ...(langs.length > 1 ? [{ value: langs.join(","), label: mix }] : []), { value: "auto", label: "Detect" }];
}
function fitMeetLang(code, langs) {  // like languages.fit_meeting_lang: the default stays one of the list
  if (code === "auto") return code;
  const kept = code.split(",").filter((c) => langs.includes(c));
  return kept.length > 1 ? langs.join(",") : kept[0] || langs[0];
}
function meetCard() {
  const change = (langs) => {
    meetLangs = langs;
    fillSelect($("#f-meet-lang"), meetOptions(langs), fitMeetLang($("#f-meet-lang").value || meetDefault, langs));
    meetCard(); dirty();
  };
  $("#f-meet-langs").replaceChildren(...meetLangs.map((code) => {
    const label = langNames[code] || code, chip = document.createElement("span"); chip.className = "lang-check"; chip.textContent = label;
    if (meetLangs.length > 1) {  // at least one stays
      const x = document.createElement("button"); x.type = "button"; x.className = "lang-x"; x.textContent = "×";
      x.title = `Remove ${label}`; x.setAttribute("aria-label", x.title);
      x.onclick = () => change(meetLangs.filter((c) => c !== code));
      chip.append(x);
    }
    return chip;
  }));
  const add = $("#meet-lang-add"), rest = Object.entries(langNames).filter(([c]) => !meetLangs.includes(c)).sort((a, b) => a[1].localeCompare(b[1]));
  add.replaceChildren(new Option("Add a language…", ""), ...rest.map(([c, l]) => new Option(l, c)));
  add.onchange = () => { if (add.value) change([...meetLangs, add.value]); };
}
// The user's own languages (dictado-607): ticked or added in the card above.
function myLangs() {
  return [...new Set([...$$("#f-languages input:checked").map((i) => i.value), ...extraLangs])];
}
const andList = (xs) => xs.length < 2 ? xs.join("") : xs.slice(0, -1).join(", ") + " and " + xs[xs.length - 1];
let vcList = [], scList = [];
// Voice commands and the self-correction phrases: English (they always work), then the user's other
// languages that have phrases; nobody sees Spanish or Swedish they never added (dictado-607).
function phraseTables() {
  const mine = myLangs(), cols = ["en", ...mine.filter((c) => c !== "en")];
  const label = (c) => langNames[c] || DICT_LANGS[c] || c;
  const table = (head, body, rows) => {
    const have = cols.filter((c) => c === "en" || rows.some((r) => r[c]));
    head.innerHTML = "";
    for (const t of ["What it does", ...have.map(label)]) { const th = document.createElement("th"); th.textContent = t; head.append(th); }
    body.innerHTML = "";
    for (const r of rows) {
      const tr = document.createElement("tr");
      for (const k of ["what", ...have]) { const td = document.createElement("td"); td.textContent = r[k] || ""; tr.append(td); }
      body.append(tr);
    }
  };
  vcLangChecks();  // dictado-gee5
  vcEditor();  // the voice commands: the user's own phrases, per language (dictado-67v)
  table($("#sc-head"), $("#sc-rows"), scList);
  const first = (key, c) => { const p = vcPhrases(vcList.find((r) => r.key === key) || {}, c)[0]; return p && `"${p}"`; };
  const vc = vcCols(), more = vc.filter((c) => c !== "en" && vcList.some((r) => vcPhrases(r, c).length));
  const eg = more.flatMap((c) => [first("line", c), first("enter", c)]).filter(Boolean);
  $("#vc-help").textContent = vc.includes("en")
    ? '"New line" makes a break; ending with "send it" presses Enter, "next field" presses Tab. "Undo that" on its own takes back the last dictation.'
      + (more.length ? ` ${andList(more.map(label))} work${more.length === 1 ? "s" : ""} too: ${eg.join(", ")}.` : "")
    : `Say a phrase in ${andList(vc.map(label))} to make a break or press Enter${eg.length ? `: ${eg.join(", ")}` : ""}.`;
}
// Voice commands > See all commands (dictado-67v): the phrases are the user's to change, per action and
// language: English (built in for everyone) and the user's other languages. × removes one, typing and
// Enter adds one, Reset puts a cell back to the built-in phrases. Saved as [text] voice_phrases (only
// what differs), and the real matcher uses it.
let vcCustom = {};
// dictado-gee5: the languages voice commands work in. [] = all of them, so a language added later is on too.
let vcLangs = [];
function vcAll() { return ["en", ...myLangs().filter((c) => c !== "en")]; }
function vcCols() {
  const all = vcAll(), on = all.filter((c) => !vcLangs.length || vcLangs.includes(c));
  return on.length ? on : all;
}
function vcLangChecks() {
  const all = vcAll(), on = new Set(vcCols()), box = $("#vc-langs");
  box.replaceChildren(...all.map((code) => {
    const l = document.createElement("label"); l.className = "lang-check";
    const i = document.createElement("input"); i.type = "checkbox"; i.value = code; i.checked = on.has(code);
    i.onchange = () => {
      const ticked = $$("#vc-langs input:checked").map((x) => x.value);
      if (!ticked.length) { i.checked = true; return; }  // at least one
      vcLangs = ticked.length === all.length ? [] : ticked;
      phraseTables(); dirty();
    };
    l.append(i, document.createTextNode(vcLabel(code)));
    return l;
  }));
  $("#row-vc-langs").hidden = all.length < 2;  // one language: nothing to choose
}
const vcLabel = (c) => langNames[c] || DICT_LANGS[c] || c;
const vcSame = (a, b) => JSON.stringify(a || []) === JSON.stringify(b || []);
function vcPhrases(row, lang) { return (vcCustom[row.key] || {})[lang] ?? (row.builtin || {})[lang] ?? []; }
function vcSet(row, lang, list) {
  const cell = { ...(vcCustom[row.key] || {}) };
  if (vcSame(list, row.builtin[lang] || [])) delete cell[lang]; else cell[lang] = list;
  if (Object.keys(cell).length) vcCustom[row.key] = cell; else delete vcCustom[row.key];
  phraseTables(); dirty();  // the help line names the first phrases too
}
function vcSaved() {  // what formValues() saves: commands in table order, languages sorted
  const out = {};
  for (const r of vcList) {
    const c = vcCustom[r.key];
    if (c) out[r.key] = Object.fromEntries(Object.keys(c).sort().map((l) => [l, c[l]]));
  }
  return out;
}
function vcAdd(row, lang, input) {
  const p = input.value.toLowerCase().replace(/\s+/g, " ").replace(/^[\s.,;:!?"“”']+|[\s.,;:!?"“”']+$/g, "").slice(0, 40);
  if (!p) return;
  const other = vcList.find((r) => r.key !== row.key && vcCols().concat(Object.keys(r.builtin || {})).some((l) => vcPhrases(r, l).includes(p)));
  if (other) { toast(`“${p}” is already ${other.what.split(" (")[0]}: keep it in one.`); input.select(); return; }
  const list = vcPhrases(row, lang);
  if (list.includes(p)) { input.value = ""; return; }
  if (list.length >= 8) { toast("Up to 8 phrases each."); return; }
  vcSet(row, lang, [...list, p]);
  $(`.vc-add[data-key="${row.key}"][data-lang="${lang}"]`)?.focus();
}
function vcEditor() {
  const cols = vcCols(), head = $("#vc-list thead tr"), body = $("#vc-rows");
  head.replaceChildren(...["What it does", ...cols.map(vcLabel)].map((t) => { const th = document.createElement("th"); th.textContent = t; return th; }));
  body.replaceChildren();
  for (const r of vcList) {
    const tr = document.createElement("tr"), what = document.createElement("td");
    what.textContent = r.what; tr.append(what);
    for (const lang of cols) {
      const td = document.createElement("td"), box = document.createElement("div"); box.className = "vc-cell";
      for (const p of vcPhrases(r, lang)) {
        const chip = document.createElement("span"); chip.className = "vc-chip"; chip.textContent = p;
        const x = document.createElement("button"); x.type = "button"; x.className = "vc-x"; x.textContent = "×";
        x.title = `Remove “${p}”`; x.setAttribute("aria-label", x.title);
        x.onclick = () => vcSet(r, lang, vcPhrases(r, lang).filter((q) => q !== p));
        chip.append(x); box.append(chip);
      }
      const add = document.createElement("input"); add.className = "vc-add"; add.maxLength = 40; add.spellcheck = false;
      add.placeholder = "Add…"; add.dataset.key = r.key; add.dataset.lang = lang;
      add.setAttribute("aria-label", `Add a ${vcLabel(lang)} phrase for ${r.what.split(" (")[0].toLowerCase()}`);
      add.onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); vcAdd(r, lang, add); } };
      add.onchange = (e) => e.stopPropagation();  // typing isn't a change until it's added
      add.oninput = (e) => e.stopPropagation();
      box.append(add);
      if (!vcSame(vcPhrases(r, lang), r.builtin[lang] || [])) {
        const back = document.createElement("button"); back.type = "button"; back.className = "vc-reset";
        back.textContent = "Reset"; back.title = (r.builtin[lang] || []).length ? `Back to ${r.builtin[lang].map((q) => `“${q}”`).join(", ")}` : "Back to none";
        back.onclick = () => vcSet(r, lang, r.builtin[lang] || []);
        box.append(back);
      }
      td.append(box); tr.append(td);
    }
    body.append(tr);
  }
  $("#vc-reset-all").hidden = !Object.keys(vcCustom).length;
}
function currentChecks(fallback) {
  const boxes = $$("#f-languages input");
  return boxes.length ? new Set(boxes.filter((i) => i.checked).map((i) => i.value)) : fallback;
}
function snipRow(trigger = "", text = "") {
  const row = document.createElement("div");
  row.className = "snip";
  row.innerHTML = `<input class="snip-trigger" placeholder="Name you say: my email" maxlength="60" spellcheck="false">
    <textarea class="snip-text vocab" rows="2" placeholder="Text it types"></textarea>
    <button type="button" class="btn btn-ghost btn-sm snip-del" title="Remove this snippet">Remove</button>`;
  $(".snip-trigger", row).value = trigger; $(".snip-text", row).value = text;
  $(".snip-del", row).onclick = () => { row.remove(); dirty(); };
  $("#snips").append(row);
  return row;
}
function repRow(heard = "", write = "") {  // Replace: heard -> write (dictado-b7u)
  const row = document.createElement("div");
  row.className = "rep";
  row.innerHTML = `<input class="rep-heard rep-input" placeholder="poll request" maxlength="60" spellcheck="false" aria-label="When it writes">
    <span class="rep-arrow" aria-hidden="true">→</span>
    <input class="rep-write rep-input" placeholder="pull request" maxlength="200" spellcheck="false" aria-label="Write instead">
    <button type="button" class="btn btn-ghost btn-sm snip-del" title="Remove this replacement">Remove</button>`;
  $(".rep-heard", row).value = heard; $(".rep-write", row).value = write;
  $(".snip-del", row).onclick = () => { row.remove(); dirty(); };
  $("#reps").append(row);
  return row;
}
function fillSelect(sel, options, value) {
  sel.innerHTML = "";
  for (const o of options) {
    const opt = document.createElement("option");
    opt.value = o.value; opt.textContent = o.label;
    sel.append(opt);
  }
  sel.value = value;
}
/* Settings > Speech models (dictado-z4q): what each model is for, on disk or not, download / delete. */
// models.no_gpu's reason: no NVIDIA card (dictado-7t38) or one too small for the big models (dictado-5d6y)
const cpuHint = (models) => {
  const why = (models.find((m) => m.why) || {}).why || "this computer has no NVIDIA graphics card";
  return why[0].toUpperCase() + why.slice(1) + ", so dictation uses the smaller model made for it. "
    + (models.some((m) => m.name === "KBLab/kb-whisper-small") ? "Fast and Most accurate are optional" : "The other two are optional")
    + ": only meetings and files use them, and slowly here.";
};
const modelTag = (m) => m.tag || (m.required ? null : m.checked === false ? "Optional" : "Recommended");

async function renderModelsPage() {
  let info, p;
  try { [info, p] = [await api.models_info(), await api.setup_models_progress()]; } catch { return; }
  const box = $("#m-rows");
  if (info.models.some((m) => m.tag)) $("#m-intro").textContent = cpuHint(info.models);
  box.innerHTML = info.models.map((m) => {
    const g = (p.models || {})[m.name] || {};
    const going = p.running && p.models[m.name] && !g.ready;
    const total = g.total || m.size;
    const pct = going && g.done ? Math.min(99, Math.round((100 * g.done) / total)) : 0;
    const tag = m.required ? '<span class="s-tag req">In use</span>' : `<span class="s-tag">${esc(modelTag(m))}</span>`;
    const state = m.ready ? `${gb(m.disk || m.size)} on this computer` : going ? (g.done ? `Downloading: ${gb(g.done)} of ${gb(total)}` : "Waiting…")
      : `Not downloaded · ${gb(m.size)}`;
    const act = m.ready ? `<button type="button" class="btn btn-ghost btn-sm" data-del="${esc(m.name)}">Delete</button>`
      : going ? "" : `<button type="button" class="btn btn-ghost btn-sm" data-get="${esc(m.name)}">Download</button>`;
    return `<div class="row m-row"><span class="row-text"><span class="row-label">${esc(m.label)} ${tag}</span>
      <span class="muted small">${esc(m.use)}</span>
      ${going ? `<div class="s-progress"><div style="width:${pct}%"></div></div>` : ""}
      <span class="muted small">${state}</span></span>${act}</div>`;
  }).join("") + (p.error ? `<p class="muted small m-err">Download stopped: ${esc(p.error)}</p>` : "");
  $$("#m-rows [data-get]").forEach((b) => (b.onclick = async () => { await api.setup_models_start([b.dataset.get]); renderModelsPage(); watchModelsPage(); }));
  $$("#m-rows [data-del]").forEach((b) => (b.onclick = async () => {
    if (!confirm("Delete this model? It downloads again the next time it's needed.")) return;
    const r = await api.delete_model(b.dataset.del);
    toast(r.ok ? "Deleted. The space is free." : r.error || "Couldn't delete it.");
    renderModelsPage();
  }));
  if (p.running) watchModelsPage();
}
let mPoll = null;
function watchModelsPage() {
  if (mPoll) return;
  mPoll = setInterval(async () => {
    const p = await api.setup_models_progress();
    if ($("#page-ajustes").hidden) { clearInterval(mPoll); mPoll = null; return; }
    if (!p.running) { clearInterval(mPoll); mPoll = null; }
    renderModelsPage();
  }, 700);
}

async function renderSettings() {
  renderModelsPage();
  const s = await api.get_settings();
  $("#f-hotkey").value = s.values.hotkey;
  $("#hk-label").textContent = s.values.hotkey_label || hotkeyLabel(s.values.hotkey);
  fillSelect($("#f-mic"), s.options.mics, s.values.mic);
  fillSelect($("#f-meet-mode"), s.options.meet_modes, s.values.meet_mode);
  fillSelect($("#f-meet-end"), s.options.meet_ends, s.values.meet_end);
  fillSelect($("#f-meet-lang"), s.options.meet_langs, s.values.meet_lang);
  $("#f-on-demand").checked = s.values.on_demand;
  $("#f-vocabulary").value = s.values.vocabulary || "";
  $("#f-voice-commands").checked = !!s.values.voice_commands;
  $("#f-self-corrections").checked = !!s.values.self_corrections;  // dictado-bd6
  $("#f-command-mode").checked = !!s.values.command_mode;
  $("#f-command-key").value = s.values.command_key || "e";  // dictado-a1d
  $("#f-command-style-file").value = s.values.command_style_file || "";  // dictado-jq7p
  cmPaint(); cmStylePaint();
  $("#f-screen-names").checked = s.values.screen_names !== false;
  $("#row-inside").hidden = !LINUX; $("#f-inside").checked = !!s.values.read_inside_windows;  // Linux only (dbae.16)
  $("#f-hold").checked = !!s.values.hold_to_talk; $("#f-numpad-enter").checked = !!s.values.numpad_enter;
  holdFits();
  $("#f-auto-tags").checked = s.values.auto_tags === true;  // dictado-ng5i.1: opt-in, a missing value is off
  claudeRow(); gcalRow(); exportRow(s.values); autotagRows(); nrInit(s);
  $("#f-voice-memory").checked = s.values.voice_memory !== false;
  voicesRow(); keepRow(s);
  $("#f-calendar").value = s.values.calendar_url || "";
  $("#f-my-name").value = s.values.my_name || "";
  $("#f-debug-log").checked = !!s.values.debug_log;
  $("#f-update-check").checked = s.values.update_check !== false;
  $("#f-auto-update").checked = !!s.values.auto_update;  // dictado-nmo: off by default
  if (!s.auto_update_supported) $("#f-updates [value=auto]")?.remove();  // a copy that can't install itself: Tell me only
  fillSelect($("#f-theme"), s.options.themes || [{ value: "system", label: "Match Windows" }, { value: "light", label: "Light" }, { value: "dark", label: "Dark" }],
             s.values.theme || "system");
  applyTheme(s.values.theme || "system");  // back to the saved one (Discard, or a preview left unsaved)
  $("#f-theme").onchange = () => { applyTheme($("#f-theme").value, false); dirty(); };  // a preview until Save
  if (params.get("vc") === "1") $("#vc-list").open = true;  // screenshot
  vcCustom = JSON.parse(JSON.stringify(s.values.voice_phrases || {}));  // dictado-67v
  vcLangs = [...(s.values.voice_langs || [])];  // dictado-gee5
  $("#vc-reset-all").onclick = () => { vcCustom = {}; phraseTables(); dirty(); };
  if (params.get("sc") === "1") $("#sc-list").open = true;  // screenshot
  vcList = s.voice_command_list || []; scList = s.correction_list || [];  // drawn after the language card (phraseTables)
  $("#dbg-copy").onclick = async () => { await api.copy_debug_info(); toast("Copied. Paste it to Claude."); };
  $("#dbg-open").onclick = () => api.open_logs_folder();
  $("#cal-result").textContent = "";
  $("#cal-test").onclick = calendarTest;
  $("#snips").innerHTML = "";
  for (const x of s.values.snippets || []) snipRow(x.trigger, x.text);
  $("#snip-add").onclick = () => { $(".snip-trigger", snipRow()).focus(); };
  $("#reps").innerHTML = "";
  for (const x of s.values.replacements || []) repRow(x.heard, x.write);
  $("#rep-add").onclick = () => { $(".rep-heard", repRow()).focus(); };
  $("#f-per-app").checked = !!s.values.per_app_styles;
  stylesCard(s.values.app_styles);
  $("#f-per-app").onchange = $("#f-voice-commands").onchange = () => { stylesState(); dirty(); };
  if (params.get("styles") === "1") $("#styles-card").scrollIntoView?.({ block: "start" });  // screenshot
  if (params.get("vc") === "1") $("#f-voice-commands").closest(".row").scrollIntoView?.({ block: "start" });  // screenshot
  if (params.get("cm") === "1") $("#cm-block").scrollIntoView?.({ block: "center" });  // screenshot (dictado-jq7p)
  $("#f-speakers").checked = s.values.speakers && s.speakers_addon;
  $("#f-speakers").disabled = !s.speakers_addon;
  $("#f-speakers-help").textContent = s.speakers_addon
    ? "Splits the other side into Speaker 1, 2, 3… Click a name in a transcript to rename."
    : MAC ? "Needs the speaker add-on (Ecoscribe Speakers, drag it to Applications), which isn't installed."
    : LINUX ? "Needs the speaker add-on (Ecoscribe-Speakers for Linux: unpack it, run its install.sh), which isn't installed."
    : "Needs the speaker add-on (Ecoscribe-Speakers-Setup), which isn't installed.";
  extraLangs = [...(s.values.extra_languages || [])];
  langNames = Object.fromEntries([...s.options.languages, ...(s.options.all_languages || [])].map((o) => [o.value, o.label]));
  baseLangs = s.options.base_languages || ["en", "sv"];
  shownBase = String(s.values.languages || "en").split(",").filter((c) => baseLangs.includes(c) && c !== "en");
  langCard(new Set(String(s.values.languages || "en").split(",")));
  meetLangs = [...(s.values.meet_langs || ["en"])]; meetDefault = s.values.meet_lang || ""; meetCard();  // dictado-f9wr
  $("#lang-key").textContent = hotkeyLabel(s.values.hotkey || "rctrl");
  $("#f-sounds").checked = s.values.sounds; $("#f-overlay").checked = s.values.overlay; $("#f-live-text").checked = s.values.live_text !== false; $("#f-insights").checked = !!s.values.insights; $("#f-speech-feedback").checked = !!s.values.speech_feedback;
  $("#nav-insights").hidden = !s.values.insights;
  menusPaint();
  $("#f-unmute").checked = s.values.unmute; $("#f-startup").checked = s.values.startup;
  $("#f-startup").disabled = !s.can_startup;
  $("#startup-hint").textContent = s.can_startup ? "Ecoscribe starts by itself when you sign in." : "Available in the installed version.";
  saved = formValues();
  dirty();
}
// One menu each for the pill and for new versions (dictado-o955); the switches they set stay as they were.
function menusPaint() {
  $("#f-pill").value = !$("#f-overlay").checked ? "off" : $("#f-live-text").checked ? "live" : "timer";
  $("#f-updates").value = !$("#f-update-check").checked ? "off" : $("#f-auto-update").checked && $("#f-updates [value=auto]") ? "auto" : "tell";
  $("#f-pill").onchange = () => {
    const v = $("#f-pill").value;
    $("#f-overlay").checked = v !== "off";
    if (v !== "off") $("#f-live-text").checked = v === "live";
  };
  $("#f-updates").onchange = () => {
    const v = $("#f-updates").value;
    $("#f-update-check").checked = v !== "off"; $("#f-auto-update").checked = v === "auto";
  };
}
function dirty() {
  if (!saved) return;
  const changed = JSON.stringify(formValues()) !== JSON.stringify(saved);
  $("#savebar").hidden = !changed;
  $("#savebar-text").textContent = "You have unsaved changes.";
}
async function save(keepOk) {  // keepOk: the yes of the list just shown, only from its button (dictado-8db4)
  const btn = $("#save");
  btn.disabled = true;
  const v = formValues();
  const changed = Object.fromEntries(Object.entries(v).filter(([k, x]) => JSON.stringify(saved[k]) !== JSON.stringify(x)));
  let r;
  try { r = await api.save_settings(keepOk ? { ...changed, keep_ok: keepOk } : changed, true); }  // true: from here the meeting list is saved, never following (dictado-f9wr)
  catch (e) { r = { ok: false, error: String(e) }; }
  finally { btn.disabled = false; }
  if (r.needs_keep_ok) {  // nothing was saved: a new or shorter keep time shows what goes first
    keepAsk(r.keep, () => save(r.keep.yes), () => {
      for (const k of r.keep.asks) $(keepPick[k]).value = saved[KEEP[k]];
      dirty();
    });
    return;
  }
  if (!r.ok) { toast(`Couldn't save: ${r.error}`); return; }
  saved = v;
  $("#savebar").hidden = true;
  if (Object.values(KEEP).some((k) => k in changed)) keepAgain();
  if ("insights" in changed) $("#nav-insights").hidden = !v.insights;
  if ("theme" in changed) applyTheme(v.theme);
  if ("meet_langs" in changed || "meet_lang" in changed) {  // the Meetings page offers them at once
    R_LANGS = [...$("#f-meet-lang").options].map((o) => [o.value, o.textContent]); R_DEFAULT = v.meet_lang;
    fillMeetPickers();
  }
  const noRestart = ["startup", "insights", "theme", "auto_tags", "no_voice_apps", ...Object.values(KEEP)];
  const needsRestart = Object.keys(changed).some((k) => !noRestart.includes(k));
  toast(!needsRestart ? "Saved." : r.restarting ? "Saved. Ecoscribe restarts, a few seconds."
    : "Saved. It applies the next time Ecoscribe starts.");
  refreshStatus();
}
/* One mic-test controller for Ajustes and the welcome. `on` flips synchronously so a
   double click or a fast page change can't start two tests; a start that resolves after
   a newer start/stop is stale and gets undone. */
const mic = { on: false, token: 0, timer: null };
async function micStart(device, onLevel) {
  const my = ++mic.token;
  mic.on = true;
  clearInterval(mic.timer); mic.timer = null;
  let r;
  try { r = await api.mic_test_start(device); } catch (e) { r = { error: String(e) }; }
  if (my !== mic.token) {                       // superseded while starting
    if (!mic.on) await api.mic_test_stop();     // ...by a stop: make sure nothing stays open
    return null;
  }
  if (r.error) { mic.on = false; toast("Couldn't open the mic."); return r; }
  mic.timer = setInterval(async () => {
    const lvl = await api.mic_test_level();
    if (my === mic.token && mic.on) onLevel(lvl);
  }, 80);
  return r;
}
async function micStop() {
  if (!mic.on) return;
  mic.token++; mic.on = false;
  clearInterval(mic.timer); mic.timer = null;
  await api.mic_test_stop();
}
const meterWidth = (lvl) => `${Math.min(100, Math.sqrt(lvl) * 260)}%`;

async function startMicTest() {
  $("#mic-test").textContent = "Stop";
  $("#meter").classList.add("live");
  const r = await micStart($("#f-mic").value, (lvl) => { $("#meter-fill").style.width = meterWidth(lvl); });
  if (!mic.on) resetMeter();
  return r;
}
function resetMeter() {
  $("#mic-test").textContent = "Test";
  $("#meter").classList.remove("live");
  $("#meter-fill").style.width = "0";
}
async function stopMicTest() {
  await micStop();
  resetMeter();
}

/* Shortcut recorder: Change, then tap a lone key or press a combo; Python validates it. */
const HK_CODE = MAC ? { MetaRight: "rcmd", ControlRight: "rctrl", Fn: "fn" } : { ControlRight: "rctrl", ScrollLock: "scrolllock", Pause: "pause" };
const HK_HINT = MAC ? "Tap a lone key (Right Command, Fn, F13-F19) or press a combo like Shift+Cmd+D."
  : "Tap a lone key (Right Ctrl, F13-F24, Pause) or press a combo like Ctrl+L.";
const HK_MODS = new Set(["ControlLeft", "ControlRight", "ShiftLeft", "ShiftRight", "AltLeft", "AltRight", "MetaLeft", "MetaRight"]);
/* How long meetings are kept (dictado-8db4). The background app deletes; the window shows the list and stores the yes. */
const KEEP = { audio: "keep_audio_days", transcripts: "keep_transcripts_days" };
const keepPick = { audio: "#f-keep-audio", transcripts: "#f-keep-transcripts" };
function keepRow(s) {
  for (const [kind, key] of Object.entries(KEEP)) fillSelect($(keepPick[kind]), s.options.keep_times[key], s.values[key]);
  keepPending(s.keep_pending || [], s.values);
  $("#keep-see").onclick = keepSee;
}
async function keepAgain() {
  const s = await api.get_settings().catch(() => null);
  if (s) keepPending(s.keep_pending || [], s.values);
}
async function keepSee() {  // the days are set already and only the yes is missing
  const k = await api.keep_preview(saved.keep_audio_days, saved.keep_transcripts_days).catch(() => ({ ok: false }));
  if (!k.ok) { toast("Couldn't make the list. Try again in a moment."); return; }
  if (!k.asks.length) { keepAgain(); return; }
  keepAsk(k, async () => {
    const days = Object.fromEntries(k.asks.map((x) => [KEEP[x], saved[KEEP[x]]]));
    const r = await api.save_settings({ ...days, keep_ok: k.yes }).catch(() => ({ ok: false, error: "try again in a moment" }));
    if (r.needs_keep_ok) toast("The list changed meanwhile. Open it again.");
    else toast(r.ok ? "Saved." : `Couldn't save: ${r.error}`);
    keepAgain();
  }, () => {});
}
const keepSize = (n) => (n < 5e5 ? "under 1 MB" : gb(n));
const keepDate = (iso) => new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
const KEEP_WORDS = {  // what each keep time deletes, in words
  audio: { count: (n) => plural(n, "recording", "recordings"), head: "Recordings", none: "No recording",
    goes: "Only the audio goes. The transcripts and your notes stay.", later: "the audio of each recording" },
  transcripts: { count: (n) => plural(n, "meeting", "meetings"), head: "Meetings", none: "No meeting",
    goes: "The whole meeting goes: transcript, notes and audio.", later: "each meeting" },
};
/* The list and the yes. `k` is window.save_settings' or keep_preview's list; `yes` runs only from the button, and
   everything else (Keep them, Escape, a click outside) is `no`. */
function keepAsk(k, yes, no) {
  const box = $("#keep-ask"), go = $("#keep-ask-yes"), kinds = ["transcripts", "audio"].filter((x) => k.asks.includes(x));
  const both = kinds.length > 1, full = kinds.filter((x) => k[x].length), sum = (x) => k[x].reduce((t, m) => t + m.bytes, 0);
  const age = (x) => [...$(keepPick[x]).options].find((o) => o.value === String(k.days[x]))?.textContent || `${k.days[x]} days`;
  const what = full.map((x) => KEEP_WORDS[x].count(k[x].length)).join(" and ");
  $("#keep-ask-title").textContent = full.length ? `Delete ${what}?` : "Nothing is that old yet";
  $("#keep-ask-sub").textContent = !full.length ? `${kinds.map((x, i) => `${i ? KEEP_WORDS[x].none.toLowerCase() : KEEP_WORDS[x].none} is older than ${age(x)}`).join(" and ")}, so nothing goes now.`
    : both ? `${k[full[0]].length === 1 && full.length === 1 ? "It takes" : "Together they take"} ${keepSize(full.reduce((t, x) => t + sum(x), 0))}.`
    : `${KEEP_WORDS[kinds[0]].count(k[kinds[0]].length)} ${k[kinds[0]].length === 1 ? "is" : "are"} older than ${age(kinds[0])} and ${k[kinds[0]].length === 1 ? "takes" : "take"} ${keepSize(sum(kinds[0]))}. ${KEEP_WORDS[kinds[0]].goes}`;
  $("#keep-ask-after").textContent = `${full.length ? "This can't be undone. " : ""}From now on ${both ? "each one" : KEEP_WORDS[kinds[0]].later} goes by itself when it gets that old.${full.length ? "" : " That can't be undone."}`;
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
  $("#keep-ask-list").replaceChildren(...(full.length ? kinds : []).map((x) => {
    const g = el("section", "keep-group"); g.dataset.kind = x;
    if (both) {
      const h = el("div", "keep-group-head");
      h.append(el("h3", "", `${KEEP_WORDS[x].head} older than ${age(x)}`), el("p", "", k[x].length ? KEEP_WORDS[x].goes : "None yet."));
      g.append(h);
    }
    const ul = el("ul", "keep-items");
    ul.append(...k[x].map((m) => {
      const li = el("li", "keep-item"), t = el("span", "keep-title", m.title || "Untitled");
      t.title = t.textContent;
      li.append(t, el("span", "keep-date", keepDate(m.created)), el("span", "keep-size", keepSize(m.bytes)));
      return li;
    }));
    g.append(ul);
    return g;
  }));
  $(".upd-ask-icon", box).classList.toggle("warn", full.length > 0);
  go.textContent = full.length ? `Delete ${what}` : "Turn it on";
  $("#keep-ask-no").textContent = full.length ? "Keep them" : "Not now";  // an empty list has nothing to keep
  go.classList.toggle("btn-danger", full.length > 0); go.classList.toggle("btn-primary", !full.length);
  const close = (then) => {
    box.hidden = true; document.removeEventListener("keydown", esc, true);
    $(".shell")?.toggleAttribute("inert", upd.installing);
    $(keepPick[k.asks[0]]).focus();
    then();
  };
  const esc = (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(no); } };
  document.addEventListener("keydown", esc, true);
  go.onclick = () => close(yes);
  $("#keep-ask-no").onclick = () => close(no);
  box.onclick = (e) => { if (e.target === box) close(no); };
  box.hidden = false;
  $(".shell")?.toggleAttribute("inert", true);
  $("#keep-ask-list").scrollTop = 0;
  $("#keep-ask-no").focus();
}
function keepPending(kinds, values) {  // set, but nobody said yes to the list; a kind that has its yes does run
  const on = Object.keys(KEEP).filter((k) => values[KEEP[k]] !== "0");
  $("#keep-pending").hidden = !kinds.length;
  $("#keep-pending-text").textContent = `${kinds.length === on.length ? "Nothing is" : kinds[0] === "audio" ? "No audio is" : "No transcript is"} deleted yet. It starts after your yes to the list.`;
}
async function voicesRow() {
  const v = await api.voices_info().catch(() => ({ count: 0, names: [] }));
  $("#voices-row").hidden = !v.count;
  $("#voices-known").textContent = v.count ? `Knows ${v.count} voice${v.count > 1 ? "s" : ""}: ${v.names.join(", ")}` : "";
  $("#voices-forget").onclick = async () => {
    if (!confirm("Forget every voice Ecoscribe has learned? Names already in transcripts stay.")) return;
    await api.forget_voices(); toast("Voices forgotten."); voicesRow();
  };
}
async function calendarTest() {  // t0u.35: download the link now and say what it found
  const out = $("#cal-result"), b = $("#cal-test");
  b.disabled = true; out.textContent = "Reading the calendar…";
  const r = await api.test_calendar($("#f-calendar").value.trim()).catch(() => ({ ok: false, error: "Couldn't test the link." }));
  b.disabled = false;
  out.textContent = !r.ok ? r.error
    : `Works: ${r.today} event${r.today === 1 ? "" : "s"} today.` + (r.now ? ` Right now: ${r.now}.` : "") + " Save to use it.";
}
async function gcalRow() {  // dictado-k19: sign in to Google Calendar instead of the iCal link
  const st = await api.google_calendar().catch(() => ({ connected: false, client: false }));
  const b = $("#gcal-connect"), out = $("#gcal-result");
  $("#gcal-row").hidden = !st.client && !st.connected;
  b.textContent = st.connected ? "Disconnect" : "Connect";
  b.disabled = false;
  b.onclick = async () => {
    if (st.connected) {
      if (!confirm("Disconnect Google Calendar? Meetings stop taking names and guests from it.")) return;
      await api.disconnect_google(); out.textContent = ""; toast("Google Calendar disconnected."); gcalRow(); return;
    }
    b.disabled = true; out.textContent = "Sign in in the browser window that just opened…";
    const r = await api.connect_google().catch(() => ({ ok: false, error: "Couldn't connect to Google. Try again." }));
    out.textContent = !r.ok ? r.error
      : `Connected: ${r.today} event${r.today === 1 ? "" : "s"} today.` + (r.now ? ` Right now: ${r.now}.` : "");
    gcalRow();
  };
}
function exportRow(v) {  // dictado-yq9: where Download puts transcripts
  $("#export-dir").textContent = v.export_dir; $("#export-dir").title = v.export_dir;
  $("#export-reset").hidden = !!v.export_default;
  const done = (r) => { if (r.ok) { exportRow(r); toast("Downloads now go to " + r.export_dir); } else if (r.error) toast(r.error); };
  $("#export-change").onclick = async () => done(await api.pick_export_dir());
  $("#export-reset").onclick = async () => done(await api.set_export_dir(""));
}
let atRules = [];
async function autotagRows() {  // dictado-fnnr: Settings > Meetings > Auto tags, each rule with ×
  atRules = (await api.autotag_rules().catch(() => ({ rules: [] }))).rules || [];
  atPaint();
}
function atPaint() {  // dictado-ng5i.1: the switch decides the card. Off: one line; rules made earlier stay, greyed and paused
  const rules = atRules, on = $("#f-auto-tags").checked, card = $("#autotags");
  card.classList.toggle("at-on", on);
  card.classList.toggle("at-paused-rules", !on && rules.length > 0);
  $("#at-on-text").hidden = !on; $("#at-off-text").hidden = on;
  $("#at-paused").hidden = on || !rules.length;
  const box = $("#at-rows");
  box.textContent = "";
  $("#at-empty").hidden = !on || rules.length > 0; $("#at-note").hidden = !on || !rules.length;
  for (const rule of rules) {
    const row = document.createElement("div"); row.className = "row at-row";
    const label = document.createElement("span"); label.className = "row-label";
    const what = rule.kind === "title" ? `“${rule.label || rule.match}” meetings` : `People from ${rule.match}`;
    const tag = document.createElement("span"); tag.className = "badge badge-tag"; tag.textContent = rule.tag;
    const arrow = document.createElement("span"); arrow.className = "at-arrow"; arrow.textContent = "→"; arrow.setAttribute("aria-hidden", "true");
    label.append(what, arrow, tag);
    const x = document.createElement("button"); x.type = "button"; x.className = "vc-x"; x.textContent = "×";
    x.title = "Remove this rule"; x.setAttribute("aria-label", `Remove the rule: ${what} get ${rule.tag}`);
    x.onclick = async () => {
      const out = await api.remove_autotag_rule(rule.kind, rule.match, rule.tag).catch(() => ({ ok: false }));
      toast(out.ok ? "Rule removed. The tags it added stay." : "Couldn't remove the rule.");
      autotagRows();
    };
    row.append(label, x); box.append(row);
  }
}
async function claudeRow() {
  const st = await api.claude_app().catch(() => ({ connected: false }));
  const b = $("#claude-connect");
  b.textContent = st.connected ? "Connected" : "Connect";
  b.disabled = st.connected;
  b.onclick = async () => {
    const out = await api.connect_claude_app();
    if (!out.ok) { toast(out.error || "Couldn't connect."); return; }
    toast("Done. Quit and reopen the Claude app, then ask it about your meetings.");
    claudeRow();
  };
}
function holdFits() {  // hold-to-talk needs a lone key: a combo fires on its press
  const combo = ($("#f-hotkey").value || "").includes("+");
  $("#f-hold").disabled = combo;
  if (combo) $("#f-hold").checked = false;
  $("#f-hold-help").textContent = combo ? `Needs a lone key like ${MAC ? "Right Command" : "Right Ctrl"}: a combo can't be held.`
    : "Hold the key while you speak and let go to stop.";
}
const hk = { other: false };  // the setup's key step (sKeyRecord)
function hkName(e) {
  const c = e.code;
  if (/^Key[A-Z]$/.test(c)) return c.slice(3).toLowerCase();
  if (/^Digit\d$/.test(c)) return c.slice(5);
  if (/^F\d{1,2}$/.test(c)) return c.toLowerCase();
  return HK_CODE[c] || c.toLowerCase();
}
// A key picker: click Change, press the keys (dictado-a1d: the dictation key's, reused for Command mode).
// o: label, input, button, hint (elements); idle() the hint at rest; shown() the label at rest;
// check(value) -> {ok, value, label, error}; done(r) the hint after a pick; lone: a lone modifier tap
// counts; chord(): the browser code of a held key that makes "<key>+<letter>" (Command mode's
// dictation key + E), or null; listening() the hint while it listens; words: the button's two texts.
// An empty hint is hidden.
function keyPicker(o) {
  const st = { on: false, other: false, held: new Set() };
  const [rest, busy] = o.words || ["Change", "Cancel"];
  const stop = (msg, bad = false) => {
    st.on = false;
    o.button.textContent = rest;
    o.label.classList.remove("listening");
    o.hint.textContent = msg || o.idle();
    o.hint.classList.toggle("hk-bad", bad);
    o.hint.hidden = !o.hint.textContent;
  };
  const tryIt = async (value) => {
    const r = await o.check(value);
    if (!r.ok) { stop(r.error, true); o.label.textContent = o.shown(); return; }
    o.input.value = r.value;
    o.label.textContent = r.label;
    stop(o.done(r));
    o.after?.();
    dirty();
  };
  o.button.onclick = () => {
    if (st.on) { stop(); o.label.textContent = o.shown(); return; }
    st.on = true; st.other = false; st.held.clear();
    o.button.textContent = busy;
    o.label.textContent = "Press it now…";
    o.label.classList.add("listening");
    o.hint.textContent = o.listening?.() || "Esc cancels.";
    o.hint.classList.remove("hk-bad");
    o.hint.hidden = false;
  };
  document.addEventListener("keydown", (e) => {
    if (!st.on) return;
    e.preventDefault(); e.stopPropagation();
    if (e.code === "Escape" && !e.ctrlKey && !e.altKey && !e.shiftKey && !e.metaKey) { stop(); o.label.textContent = o.shown(); return; }
    const chord = o.chord?.();
    if (HK_MODS.has(e.code) || (chord && e.code === chord)) { st.held.add(e.code); return; }  // wait: a combo or a lone modifier tap
    st.other = true;
    if (chord && st.held.has(chord) && [...st.held].every((c) => c === chord)) { tryIt(`${HK_CODE[chord] || chord.toLowerCase()}+${hkName(e)}`); return; }
    const mods = [e.ctrlKey && "ctrl", e.altKey && "alt", e.shiftKey && "shift", e.metaKey && (MAC ? "cmd" : "win")].filter(Boolean);
    tryIt([...mods, hkName(e)].join("+"));
  }, true);
  document.addEventListener("keyup", (e) => {
    if (!st.on) return;
    e.preventDefault();
    st.held.delete(e.code);
    if (o.lone && HK_MODS.has(e.code) && !st.other) tryIt(hkName(e));  // a lone modifier tap, e.g. Right Ctrl
  }, true);
  return { stop };
}
// Command mode's keys (dictado-a1d): the dictation key + a letter (E), or a combo of its own. Look B
// (picked): the keys sit in the row's sentence with a "change" link; the hint shows only while picking.
const CM_HOW = () => ($("#f-hotkey").value || "").includes("+")
  ? "Press a combo like Ctrl+Shift+E. Esc cancels."
  : `Hold ${hotkeyLabel($("#f-hotkey").value)} and press a letter, or press a combo like Ctrl+Shift+E. Esc cancels.`;
const CM_BAD = "The dictation key is a combo now: change Command mode's keys to a combo too, like Ctrl+Shift+E.";
function cmText() {  // the keys as words, from the form (the dictation key may have changed, unsaved)
  const key = $("#f-command-key").value || "e", dict = $("#f-hotkey").value;
  if (key.includes("+")) return hotkeyLabel(key);
  return dict.includes("+") ? "" : `${hotkeyLabel(dict)} + ${key.toUpperCase()}`;
}
function cmPaint() {
  const t = cmText(), key = $("#f-command-key").value || "e";
  $("#cm-press").textContent = t || "its keys";
  const stop = $("#cm-stop"), k = document.createElement("kbd"); k.className = "cm-key";
  k.textContent = key.includes("+") ? t : hotkeyLabel($("#f-hotkey").value);
  stop.replaceChildren(key.includes("+") ? "press " : "tap ", k, key.includes("+") ? " again" : "");
  const bad = !t;
  $("#cm-hint").textContent = bad ? CM_BAD : "";
  $("#cm-hint").classList.toggle("hk-bad", bad);
  $("#cm-hint").hidden = !bad;
}
// dictado-jq7p: the user's writing style file. The row shows with Command mode on; the file's name, never its text.
const CM_STYLE_NONE = "A text file that says how you write: your tone, the words you use, how you write in each language. "
  + "Claude then rewrites and translates in that style.";
function cmStylePaint() {
  const path = $("#f-command-style-file").value, name = path.split(/[\\/]/).pop();
  const t = $("#cm-style-text");
  if (path) {
    const b = document.createElement("b"); b.textContent = name;
    t.replaceChildren(b, ": Claude (Sonnet) rewrites and translates in this style.");
  } else t.textContent = CM_STYLE_NONE;
  t.title = path;
  $("#cm-style-pick").textContent = path ? "Change" : "Choose file";
  $("#cm-style-open").hidden = $("#cm-style-clear").hidden = !path;
  $("#row-cm-style").hidden = !$("#f-command-mode").checked;
}
function cmStyleSet(path) { $("#f-command-style-file").value = path; cmStylePaint(); dirty(); }
function cmStyleWire() {
  $("#cm-style-pick").onclick = async () => { const r = await api.pick_style_file(); if (r.path) cmStyleSet(r.path); };
  $("#cm-style-clear").onclick = () => cmStyleSet("");
  $("#cm-style-open").onclick = async () => { const r = await api.open_style_file($("#f-command-style-file").value); if (!r.ok) toast(r.error); };
  $("#f-command-mode").addEventListener("change", cmStylePaint);
  $("#f-auto-tags").addEventListener("change", atPaint);  // dictado-ng5i.1: the card follows the switch at once
}
function hkWire() {
  keyPicker({ label: $("#hk-label"), input: $("#f-hotkey"), button: $("#hk-change"), hint: $("#hk-hint"), lone: true,
    idle: () => HK_HINT, shown: () => hotkeyLabel($("#f-hotkey").value), check: (v) => api.check_hotkey(v),
    done: (r) => r.value.includes("+") ? `${r.label}: press it to start and again to stop. Save to apply.` : `${r.label}: tap it on its own. Save to apply.`,
    after: () => { holdFits(); cmPaint(); } });
  keyPicker({ label: $("#cm-press"), input: $("#f-command-key"), button: $("#cm-change"), hint: $("#cm-hint"),
    words: ["change", "cancel"], listening: CM_HOW, idle: () => (cmText() ? "" : CM_BAD), shown: () => cmText() || "its keys", check: (v) => api.check_command_key(v, $("#f-hotkey").value),
    chord: () => { const k = $("#f-hotkey").value || ""; return k.includes("+") ? null : Object.keys(HK_CODE).find((c) => HK_CODE[c] === k) || (k.startsWith("f") ? k.toUpperCase() : null); },
    done: (r) => `${r.label} starts Command mode. Save to apply.`, after: cmPaint });
}

/* ---------------------------------------------------------------- setup (dictado-zpz) */
// The first run, full window: (Mac) permissions, languages, speech models, mic, key, a first
// dictation, a summary. Each step saves what it changed when you leave it.
const S_COMMON = ["en", "sv", "es", "de", "fr", "el", "fi", "it", "pt", "nl", "da", "no"];
const sx = { steps: [], i: 0, cfg: null, langs: [], extra: [], hotkey: "", hold: false, mic: "",
  models: [], want: new Set(), poll: null, permPoll: null, keyRec: false, rerun: false };
const gb = (n) => (n < 1e9 ? `${Math.round(n / 1e6)} MB` : `${(n / 1e9).toFixed(1)} GB`);
const sKey = () => hotkeyLabel(sx.hotkey);

async function openSetup(rerun = false) {  // the first run can't be skipped; Run setup again can be cancelled
  sx.rerun = rerun === true;
  const st = await api.get_settings();
  sx.cfg = st;
  sx.langs = st.values.languages.split(",").filter(Boolean);
  sx.extra = [...(st.values.extra_languages || [])];
  sx.hotkey = st.values.hotkey; sx.hold = !!st.values.hold_to_talk; sx.mic = st.values.mic || "";
  const info = await api.setup_info(sx.langs.join(","));
  sx.steps = $$(".sstep").map((el) => el.dataset.step).filter((k) => k !== "permissions" || info.permissions.length);
  const label = { permissions: "Permissions", languages: "Languages", models: "Speech models", mic: "Microphone", shortcut: "Dictation key", try: "Try it", done: "Done" };
  $("#s-steps").innerHTML = sx.steps.map((k, i) => `<li data-step="${k}"><span class="s-num">${i + 1}</span>${label[k] || k}</li>`).join("");
  $("#s-bars").innerHTML = Array.from({ length: 12 }, (_, i) => `<i style="height:${18 + i * 4}px"></i>`).join("");
  sx.i = Math.max(0, sx.steps.indexOf(params.get("sstep")));  // ?sstep=models: screenshots of one step
  $("#setup").hidden = false;
  await paintSetup();
}

async function paintSetup() {
  const step = sx.steps[sx.i];
  $$(".sstep").forEach((el) => el.classList.toggle("on", el.dataset.step === step));
  $$("#s-steps li").forEach((el, i) => { el.classList.toggle("done", i < sx.i); el.classList.toggle("on", i === sx.i);
    el.querySelector(".s-num").textContent = i < sx.i ? "✓" : String(i + 1); if (i === sx.i) el.setAttribute("aria-current", "step"); else el.removeAttribute("aria-current"); });
  const eb = $(`.sstep[data-step="${step}"] .s-eyebrow`);
  if (eb && step !== "done") eb.textContent = `Step ${sx.i + 1} of ${sx.steps.length - 1}`;
  $("#s-back").style.visibility = sx.i ? "visible" : "hidden";
  $("#s-skip").hidden = !sx.rerun || step === "done";
  $("#s-next").textContent = step === "done" ? "Start using Ecoscribe" : "Continue →";
  $("#s-next").disabled = false;
  clearInterval(sx.permPoll); sx.permPoll = null;
  if (step !== "mic") await micStop();
  if (step === "permissions") { await paintPerms(); sx.permPoll = setInterval(paintPerms, 2000); }
  if (step === "languages") paintLangs();
  if (step === "models") await paintModels();
  if (step === "mic") await paintMic();
  if (step === "shortcut") paintKey();
  if (step === "try") {
    $$(".s-keyname").forEach((el) => (el.textContent = sKey()));
    $("#s-try-sub").innerHTML = (sx.hold ? "Hold " : "Tap ") + `<strong class="s-keyname">${esc(sKey())}</strong>` +
      (sx.hold ? ", say something, and let go." : ", say something, and tap it again.");
    setTimeout(() => $("#s-try-box").focus(), 50);
  }
  if (step === "done") await paintSummary();
}

async function paintPerms() {
  const info = await api.setup_info(sx.langs.join(","));
  if (LINUX) return paintLinuxAccess(info);
  const why = { microphone: "So Ecoscribe can hear you", accessibility: "So it can type into any app",
    input: "So the dictation key works everywhere" };
  $("#s-perms").innerHTML = info.permissions.map((p) => `<div class="s-row">
      <div class="s-row-text"><strong>${esc(p.label)}</strong><span class="muted small">${why[p.key] || ""}</span></div>
      ${p.granted ? '<span class="s-ok">✓ On</span>' : `<button type="button" class="btn btn-ghost btn-sm" data-perm="${esc(p.key)}">${p.ask ? "Allow" : "Open settings"}</button>`}
    </div>`).join("");
  $$("#s-perms [data-perm]").forEach((b) => (b.onclick = async () => { await api.open_permission(b.dataset.perm); paintPerms(); }));
}

// Linux: the dictation key and typing need the keyboard devices (dictado-dbae.15). One Fix it for both, behind the
// system's password prompt; the terminal line folded underneath. After the fix: log out and in.
function paintLinuxAccess(info) {
  const step = $('.sstep[data-step="permissions"]');
  $("#s-title").textContent = "Let Ecoscribe hear the key and type";
  step.querySelector(".s-sub").textContent = "One fix on this computer. Ecoscribe asks for your password once, then you log out and in.";
  step.querySelector(".s-hint").lastChild.textContent = " Already fixed and logged back in? It ticks here by itself.";
  const why = { keyboard: "So the dictation key works in every app", typing: "So it can paste into any app" };
  const first = info.permissions.find((p) => !p.granted);  // one Fix it does both: only on the first missing row
  const action = (p) => p.granted ? '<span class="s-ok">✓ On</span>'
    : p !== first ? '<span class="muted small">Not yet</span>'
    : sx.relogin ? '<span class="s-note">Fixed. Log out and back in to finish.</span>'
    : p.ask ? `<button type="button" class="btn btn-primary btn-sm" data-fix="${esc(p.key)}">Fix it</button>`
    : '<span class="muted small">Not yet</span>';
  $("#s-perms").innerHTML = info.permissions.map((p) => `<div class="s-row">
      <div class="s-row-text"><strong>${esc(p.label)}</strong><span class="muted small">${why[p.key] || ""}</span></div>
      ${action(p)}</div>`).join("");
  $("#s-diy").hidden = !info.fix_command;
  $("#s-cmd").textContent = info.fix_command || "";
  if (!info.permissions.some((p) => p.ask)) $("#s-diy").open = true;  // no password prompt here: the terminal it is
  $("#s-cmd-copy").onclick = async () => { await api.copy_text(info.fix_command); toast("Copied. Paste it in a terminal."); };
  $$("#s-perms [data-fix]").forEach((b) => (b.onclick = async () => {
    b.disabled = true;
    const r = await api.open_permission(b.dataset.fix);
    if (r && r.ok) sx.relogin = true;
    else if (r && !r.cancelled) { $("#s-diy").open = true; toast("That didn't work. The line below does the same."); }
    paintPerms();
  }));
}

function paintLangs() {  // the chosen languages as chips (✕ removes one), and Add a language
  const all = Object.fromEntries([...sx.cfg.options.languages, ...sx.cfg.options.all_languages].map((o) => [o.value, o.label]));
  $("#s-langs").innerHTML = sx.langs.map((c) => `<span class="s-lchip"><span>${esc(all[c] || c)}</span>${sx.langs.length > 1
    ? `<button type="button" class="s-chip-x" data-x="${esc(c)}" aria-label="Remove ${esc(all[c] || c)}">✕</button>` : ""}</span>`).join("");
  $$("#s-langs [data-x]").forEach((b) => (b.onclick = () => { sx.langs = sx.langs.filter((c) => c !== b.dataset.x); paintLangs(); }));
  const rest = Object.entries(all).filter(([c]) => !sx.langs.includes(c));
  const common = S_COMMON.filter((c) => all[c] && !sx.langs.includes(c)).map((c) => [c, all[c]]);
  const opt = ([c, l]) => `<option value="${esc(c)}">${esc(l)}</option>`;
  $("#s-lang-more").innerHTML = '<option value="">Add a language…</option>'
    + (common.length ? `<optgroup label="Common">${common.map(opt).join("")}</optgroup>` : "")
    + `<optgroup label="All languages">${rest.sort((x, y) => x[1].localeCompare(y[1])).map(opt).join("")}</optgroup>`;
  $("#s-lang-more").onchange = (e) => { if (e.target.value) { sx.langs.push(e.target.value); paintLangs(); } };
  $("#s-next").disabled = !sx.langs.length;
}

async function saveLangs() {
  const base = sx.cfg.options.base_languages;
  const extra = [...new Set([...sx.extra, ...sx.langs.filter((c) => !base.includes(c))])];
  const r = await api.save_settings({ extra_languages: extra, languages: sx.langs.join(",") });
  if (r && r.ok) sx.extra = extra;
  return r;
}

async function paintModels() {
  const info = await api.setup_info(sx.langs.join(","));
  sx.models = info.models;
  if (sx.models.some((m) => m.tag)) $("#s-models-hint").textContent = cpuHint(sx.models);
  if (!sx.want.size || ![...sx.want].every((n) => sx.models.some((m) => m.name === n))) sx.want = new Set(sx.models.filter((m) => m.checked !== false).map((m) => m.name));
  sx.models.filter((m) => m.required).forEach((m) => sx.want.add(m.name));
  const p = await api.setup_models_progress();
  renderModels(p);
  if (p.running) watchModels();
}

function renderModels(p) {
  const rows = sx.models.map((m) => {
    const g = (p.models || {})[m.name] || {};
    const ready = m.ready || g.ready;
    const total = g.total || m.size;
    const pct = ready ? 100 : g.done ? Math.min(99, Math.round((100 * g.done) / total)) : 0;
    const going = p.running && g && !ready && sx.want.has(m.name);
    const first = sx.models.find((x) => p.running && (p.models || {})[x.name] && !(p.models[x.name] || {}).ready && sx.want.has(x.name));
    const queued = going && first && first.name !== m.name && !g.done;  // the one after: waits its turn
    const tag = modelTag(m) || "Needed for your languages";
    const state = ready ? "Ready" : queued ? "Waiting…" : going ? (g.done ? `${gb(g.done)} of ${gb(total)}` : "Starting…") : gb(m.size);
    return `<div class="s-row s-model${ready ? " ready" : ""}">
      <input type="checkbox" data-model="${esc(m.name)}" ${sx.want.has(m.name) || ready ? "checked" : ""} ${m.required || ready || p.running ? "disabled" : ""} aria-label="${esc(m.label)}">
      <div class="s-row-text"><strong>${esc(m.label)} <span class="s-tag${m.required ? " req" : ""}">${esc(tag)}</span></strong>
        <span class="muted small">${esc(m.use)}</span>
        <div class="s-progress"><div style="width:${pct}%"></div></div>
        <span class="muted small">${state}</span></div>
      ${ready ? '<span class="s-ok">✓</span>' : ""}
    </div>`;
  });
  $("#s-models").innerHTML = rows.join("");
  $$("#s-models [data-model]").forEach((el) => (el.onchange = () => {
    el.checked ? sx.want.add(el.dataset.model) : sx.want.delete(el.dataset.model); renderModels(p);
  }));
  const todo = sx.models.filter((m) => sx.want.has(m.name) && !(m.ready || (p.models[m.name] || {}).ready));
  const reqReady = sx.models.filter((m) => m.required).every((m) => m.ready || (p.models[m.name] || {}).ready);
  $("#s-download").hidden = !todo.length || p.running;
  $("#s-download").textContent = `Download ${gb(todo.reduce((n, m) => n + m.size, 0))}`;
  $("#s-models-note").textContent = p.error ? `Download stopped: ${p.error}. Check the connection and try again.`
    : p.running ? (reqReady ? "You can go on; the rest keeps downloading." : "Keep this window open while it downloads.")
    : !todo.length ? "All set, nothing to download." : "";
  if (p.error) $("#s-download").textContent = "Try again";
  if (sx.steps[sx.i] === "models") $("#s-next").disabled = !reqReady;
}

function watchModels() {
  clearInterval(sx.poll);
  sx.poll = setInterval(async () => {
    const p = await api.setup_models_progress();
    if (sx.steps[sx.i] === "models") renderModels(p);
    if (!p.running) { clearInterval(sx.poll); sx.poll = null; if (sx.steps[sx.i] === "models") paintModels(); }
  }, 500);
}

async function paintMic() {
  const mics = sx.cfg.options.mics;
  fillSelect($("#s-mic"), mics, sx.mic);
  $("#s-mic").onchange = async () => { sx.mic = $("#s-mic").value; await micStop(); paintMic(); };
  const bars = $$("#s-bars i");
  await micStart(sx.mic, (lvl) => {
    const n = Math.round(Math.min(1, Math.sqrt(lvl) * 2.6) * bars.length);
    bars.forEach((b, i) => b.classList.toggle("on", i < n));
  });
}

function paintKey() {
  $("#s-key").textContent = sKey();
  $$('input[name="s-mode"]').forEach((r) => { r.checked = (r.value === "hold") === sx.hold; r.onchange = () => (sx.hold = r.value === "hold"); });
}

function sKeyRecord() {
  sx.keyRec = !sx.keyRec;
  hk.other = false;
  $("#s-key-change").textContent = sx.keyRec ? "Cancel" : "Change key";
  $("#s-key").textContent = sx.keyRec ? "Press it now…" : sKey();
  $("#s-key").classList.toggle("listening", sx.keyRec);
  $("#s-key-hint").hidden = !sx.keyRec;
  $("#s-key-hint").textContent = "A lone key (Right Ctrl, F13-F24, Pause) or a combo like Ctrl+L. Esc cancels.";
}
async function sKeyTry(v) {
  const r = await api.check_hotkey(v);
  if (!r.ok) { $("#s-key-hint").textContent = r.error; return; }
  sx.hotkey = r.value; sKeyRecord();
}

async function paintSummary() {
  const lab = Object.fromEntries([...sx.cfg.options.languages, ...sx.cfg.options.all_languages].map((o) => [o.value, o.label]));
  const [info, p] = [await api.setup_info(sx.langs.join(",")), await api.setup_models_progress()];
  const ready = info.models.map((m) => (m.ready || (p.models[m.name] || {}).ready ? m.label
    : p.running && p.models[m.name] ? `${m.label} (still downloading)` : "")).filter(Boolean);
  const micLabel = (sx.cfg.options.mics.find((m) => m.value === sx.mic) || {}).label || DEFAULT_MIC;
  const rows = [  // each value is HTML (the keycap): names through esc
    ["Languages", esc(sx.langs.map((c) => lab[c] || c).join(", "))],
    ["Speech models", esc(ready.join(" + ")) || "Download when first needed"],
    ["Dictation key", `${sx.hold ? "Hold" : "Tap"} <kbd class="key">${esc(sKey())}</kbd>`],
    ["Microphone", esc(micLabel)],
  ];
  const off = info.permissions.filter((x) => !x.granted).map((x) => x.label);  // Mac: the key stays dead without them
  if (off.length) rows.push(["Permissions", `Still off: ${esc(off.join(", "))}. Turn them on in System Settings.`, false]);
  $("#s-summary").innerHTML = rows.map(([k, v, ok = true]) => `<div class="s-row"><div class="s-row-text"><strong>${k}</strong><span class="muted small">${v}</span></div>${ok ? '<span class="s-ok">✓</span>' : ""}</div>`).join("");
}

async function leaveStep(step) {  // save what this step changed; false keeps you on it
  if (step === "languages") {
    const r = await saveLangs();
    if (!r || !r.ok) { toast((r && r.error) || "Couldn't save the languages."); return false; }
    sx.want = new Set();
  }
  if (step === "mic") { await micStop(); await api.save_settings({ mic: sx.mic }); }
  if (step === "shortcut") {
    if (sx.keyRec) sKeyRecord();
    const r = await api.save_settings({ hotkey: sx.hotkey, hold_to_talk: sx.hold });
    if (!r || !r.ok) { toast((r && r.error) || "Couldn't save the key."); return false; }
  }
  return true;
}

async function setupNext() {
  const step = sx.steps[sx.i];
  if (step === "done") return closeSetup();
  $("#s-next").disabled = true;
  const ok = await leaveStep(step);
  $("#s-next").disabled = false;
  if (!ok) return;
  sx.i += 1; await paintSetup();
}
async function setupBack() { if (sx.i) { await micStop(); sx.i -= 1; await paintSetup(); } }

async function closeSetup() {
  await micStop();
  clearInterval(sx.permPoll); sx.permPoll = null;
  if (sx.keyRec) sKeyRecord();
  await api.finish_welcome();
  $("#setup").hidden = true;
  show("inicio");
}

function setupWire() {
  $("#s-next").onclick = setupNext;
  $("#s-back").onclick = setupBack;
  $("#s-skip").onclick = closeSetup;
  $("#setup-again").onclick = () => openSetup(true);
  $("#s-download").onclick = async () => {
    const names = sx.models.filter((m) => sx.want.has(m.name)).map((m) => m.name);
    renderModels(await api.setup_models_start(names));
    watchModels();
  };
  $("#s-try-box").addEventListener("input", () => { $("#s-try-ok").hidden = !$("#s-try-box").value.trim(); });
  $("#s-key-change").onclick = sKeyRecord;
  document.addEventListener("keydown", (e) => {
    if (!sx.keyRec) return;
    e.preventDefault(); e.stopPropagation();
    if (e.code === "Escape" && !e.ctrlKey && !e.altKey && !e.shiftKey && !e.metaKey) { sKeyRecord(); return; }
    if (HK_MODS.has(e.code)) return;
    hk.other = true;
    const mods = [e.ctrlKey && "ctrl", e.altKey && "alt", e.shiftKey && "shift", e.metaKey && (MAC ? "cmd" : "win")].filter(Boolean);
    sKeyTry([...mods, hkName(e)].join("+"));
  }, true);
  document.addEventListener("keyup", (e) => {
    if (!sx.keyRec) return;
    e.preventDefault();
    if (HK_MODS.has(e.code) && !hk.other) sKeyTry(hkName(e));
  }, true);
  document.addEventListener("keydown", (e) => {  // Esc leaves only a setup opened from Settings
    if (sx.keyRec || !sx.rerun) return;
    if (e.key === "Escape" && !$("#setup").hidden && sx.steps[sx.i] !== "try") closeSetup();
  });
}

/* ---------------------------------------------------------------- boot */
/* Light or dark (dictado-u9h): index.html's head picks it before the first paint from the last choice; the
   saved one is checked here, and "system" keeps following the OS while the window is open. */
let themeChoice = "system";
function applyTheme(choice, remember = true) {
  if (remember) { themeChoice = choice || "system"; store("ecoscribe.theme", themeChoice); }
  const c = choice || "system";
  const dark = c === "dark" || (c !== "light" && !!window.matchMedia?.("(prefers-color-scheme: dark)").matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  try { api?.window_theme?.(dark)?.catch?.(() => {}); } catch {}
}
async function boot() {
  api = getApi();
  try { applyTheme(params.get("theme") || (await api.get_theme()).theme); } catch { applyTheme(store("ecoscribe.theme") || "system"); }
  window.matchMedia?.("(prefers-color-scheme: dark)").addEventListener?.("change", () => applyTheme(themeChoice, false));
  if (MAC) macify();
  try { const st = await api.get_settings(); R_LANGS = st.options.meet_langs.map((o) => [o.value, o.label]); R_DEFAULT = st.values.meet_lang || ""; } catch {}
  for (const b of $$(".nav-item")) b.onclick = () => { if (b.dataset.page === "reuniones") r.open = null; show(b.dataset.page); };
  try { $("#nav-insights").hidden = !(await api.get_settings()).values.insights; } catch {}
  for (const b of $$("#i-range .seg")) b.onclick = () => { iDays = b.dataset.days || null; renderInsights(); };
  for (const b of $$("#todos-weeks .seg")) b.onclick = () => { todoBack = Number(b.dataset.back) || 0; renderTodos(); };
  $("#i-claude").onclick = async () => {
    const r = await api.insights_for_claude();
    if (r.ok) toast("Copied: paste it into Claude.");
  };
  rWire();
  notesWire();
  hkWire(); cmStyleWire();
  $("#search").addEventListener("input", () => { clearTimeout(searchTimer); searchTimer = setTimeout(renderHistory, 120); });
  for (const b of $$("#h-filter .seg")) b.onclick = () => {
    hKind = b.dataset.kind; $$("#h-filter .seg").forEach((x) => x.classList.toggle("active", x === b)); renderHistory();
  };
  $("#history-clear").onclick = async () => {
    if (!confirm("Clear the whole history? A backup copy is kept in the Ecoscribe folder.")) return;
    await api.clear_history(); renderHistory(); toast("History cleared.");
  };
  const secShow = (k) => {  // Settings in short sections (dictado-6oe.7); the save bar covers them all
    if (k === "models" || k === "help") k = "general";  // the old tabs, now in General (dictado-o955)
    $$("#set-tabs .seg").forEach((b) => b.classList.toggle("active", b.dataset.sec === k));
    $$("#settings .group[data-sec]").forEach((g) => (g.hidden = g.dataset.sec !== k));
    store("ecoscribe.set-sec", k);
  };
  for (const b of $$("#set-tabs .seg")) b.onclick = () => secShow(b.dataset.sec);
  for (const b of $$(".go-link")) b.onclick = (e) => {  // Snippets <-> Voice commands (dictado-pcz)
    e.preventDefault(); e.stopPropagation();
    secShow(b.dataset.go); $(b.dataset.to)?.scrollIntoView?.({ block: "center" });
  };
  secShow(params.get("sec") || store("ecoscribe.set-sec") || "dictation");  // ?sec=words: a screenshot of that section
  window.__secShow = secShow;
  document.addEventListener("click", (e) => {  // a link to a user guide (dictado-2xpp); #os = this platform's part
    const a = e.target.closest?.("[data-guide]");
    if (!a) return;
    e.preventDefault();
    const [page, sec = ""] = a.dataset.guide.split("#");
    api.open_guide(page, sec === "os" ? (MAC ? "mac" : "windows") : sec);
  });
  $("#settings").addEventListener("change", dirty);
  $("#settings").addEventListener("input", (e) => { if (e.target.id === "f-vocabulary" || e.target.id === "f-calendar" || e.target.closest(".snip") || e.target.closest(".rep")) dirty(); });  // savebar while typing words
  $("#settings").addEventListener("submit", (e) => e.preventDefault());
  $("#save").onclick = () => save();
  $("#discard").onclick = renderSettings;
  $("#mic-test").onclick = () => (mic.on ? stopMicTest() : startMicTest());
  $("#f-mic").addEventListener("change", async () => { if (mic.on) { await micStop(); startMicTest(); } });
  setupWire();

  let page = params.get("page");  // demo and screenshots; the real window asks Python (no query: see Api.initial_page)
  if (!page && api.initial_page) { try { page = await api.initial_page(); } catch {} }
  await show(page === "bienvenida" ? "inicio" : page || "inicio");
  const w = await api.get_welcome();
  if (page === "bienvenida" || !w.done) openSetup();
  setInterval(refreshStatus, 1500);
  setInterval(async () => {  // History shows a new dictation while it's open (dictado-sgkj)
    if (current !== "historial" || !api.history_stamp) return;
    const s = await api.history_stamp().catch(() => null);
    const busy = $("#history .h-edit") || $$("#history .h-menu").some((m) => !m.hidden);
    if (s === null || s === hStamp || busy) return;
    const box = $("#history"), top = box.scrollTop;
    await renderHistory();
    box.scrollTop = top;
  }, 2000);
  setInterval(async () => {  // a notice's button asked this open window for a page (Windows; macOS calls show)
    const p = api.take_page ? await api.take_page().catch(() => null) : null;
    if (p && !upd.installing) show(p);
  }, 1000);
  setInterval(rememberPage, 1000);  // a meeting opened or closed inside Meetings
  if (current !== "inicio") updSync();  // dictado-9zeo.1: the pop-up shows over any page (Home asks in renderInicio)
  setInterval(updSync, 3000);
  if (params.get("demo") === "1" && params.get("tried") === "1") setTimeout(() => $("#update-now")?.click(), 300);  // screenshot: Finish the call first (dictado-9zeo.1)
  if (params.get("demo") === "1" && params.get("replaced") === "1") setTimeout(() => $("#r-replace-go")?.click(), 500);  // screenshot (dictado-9lo)
  if (params.get("demo") === "1" && params.get("newopen") === "1") setTimeout(() => $("#new-more")?.click(), 400);  // screenshot (dictado-3zfe)
  if (params.get("demo") === "1" && params.get("showme")) setTimeout(() => document.querySelectorAll(".new-show")[Number(params.get("showme")) - 1]?.click(), 400);  // screenshot (dictado-3zfe)
  if (params.get("demo") === "1" && params.get("more") === "1") setTimeout(() => { const m = $("#r-delete")?.closest("details"); if (m) m.open = true; }, 500);  // screenshot (dictado-8db4)
  if (params.get("demo") === "1" && params.get("slack") === "1") setTimeout(() => $("#r-slack")?.click(), 500);  // screenshot (dictado-pnuy)
  if (params.get("demo") === "1" && params.get("email") === "1") setTimeout(() => $("#r-email")?.click(), 500);  // screenshot (dictado-qxr)
  if (params.get("demo") === "1" && params.get("offer") === "1") setTimeout(() => {  // screenshot: a tag just added offers the series (dictado-fnnr)
    const add = $("#r-tag-add"); add.value = params.get("offertag") || "Customer A";
    add.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
  }, 400);
  if (params.get("demo") === "1" && params.get("rowtag")) setTimeout(() => {  // screenshot: a row's tag box open with text, + Tag shown on the row above (dictado-ng5i.2)
    const rows = $$("#r-list .r-row"), i = rows.findIndex((li) => li.dataset.name === params.get("rowtag"));
    if (i < 0) return;
    (rows[i - 1] || rows[i + 1])?.classList.add("shot-hover");
    rows[i].querySelector(".r-row-tag-add")?.click();
    const input = $(".r-row-tag-input"); if (input) input.value = params.get("rowtagtext") || "Renewal";
  }, 400);
  if (params.get("demo") === "1" && ["1", "on", "off", "paused"].includes(params.get("autotags")) && page === "ajustes") setTimeout(() => $("#at-rows")?.closest(".card")?.scrollIntoView?.({ block: "center" }), 300);  // screenshot
  if (params.get("demo") === "1" && params.get("retrymenu") === "1") setTimeout(() => $(".h-retry button")?.click(), 300);  // screenshot
  if (params.get("demo") === "1" && params.get("models") === "scroll") setTimeout(() => $("#m-rows").scrollIntoView(), 300);  // screenshot
  if (params.get("demo") === "1" && params.get("addlangs")) setTimeout(() => { sx.langs.push(...params.get("addlangs").split(",")); paintLangs(); }, 300);  // screenshot
  if (params.get("demo") === "1" && params.get("keep") === "list") setTimeout(() => {  // screenshot: the list, both kinds (dictado-8db4)
    $("#f-keep-audio").value = "14"; $("#f-keep-transcripts").value = "365"; dirty(); save();
  }, 100);
  if (params.get("demo") === "1" && params.get("dirty") === "1") {  // screenshot of the save bar
    $("#f-sounds").checked = !$("#f-sounds").checked; dirty();
  }
  document.body.dataset.ready = "1";
}

/* macOS wording: the same page, Mac keys and places (uat.5) */
function macify() {
  const set = (sel, html) => { const el = $(sel); if (el) el.innerHTML = html; };
  set("#hero-how", 'Tap <kbd class="key key-wide">⌘</kbd> <span class="key-side">(right Command)</span>, talk, and tap it again. The text appears wherever the cursor is.');
  set("#hk-label", "Right Command");
  set("#hk-hint", HK_HINT);
  for (const el of $$(".tip .keys kbd.key")) if (el.textContent === "Ctrl") el.textContent = "⌘";
  const startup = $("#row-startup .row-label"); if (startup) startup.textContent = "Open at login";
  set("#theme-help", "Match macOS follows the Mac's own setting.");
  const unmute = $("#f-unmute"); if (unmute) unmute.closest("label").hidden = true;  // a PC fix (mics muted at 0)
  for (const el of $$("#page-ajustes .muted")) {  // dictado-p7c: Mac words in Settings
    el.innerHTML = el.innerHTML.replaceAll("this PC", "this Mac").replaceAll("Ctrl+Z", "⌘Z")
      .replace("(or the tray icon: Next dictation in)", "(or the menu bar icon: Dictation language)");
  }
  set("#s-done-sub", "Ecoscribe lives in the menu bar (the mic at the top right) and opens at login. Open this window any time from that menu or from Applications.");
}

if (params.get("demo") === "1") boot();               // screenshots, smoke tests
else if (window.pywebview && window.pywebview.api) boot();
else window.addEventListener("pywebviewready", boot, { once: true });
window.__ecoscribe = { show, openSetup, closeSetup, formValues, dropped: rDropped, openSession, updSync, get api() { return api; } };
