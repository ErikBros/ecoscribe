// jsdom smoke test of the Ecoscribe window in demo mode: every page renders and the
// main interactions work. Run from WSL: node tests/ui/smoke.mjs
import fs from "fs";
import path from "path";
import { fileURLToPath, pathToFileURL } from "url";

const here = path.dirname(fileURLToPath(import.meta.url));
const web = path.resolve(here, "../../ecoscribe/web");
// jsdom: ECOSCRIBE_JSDOM (path to jsdom/lib/api.js) if set, else Node's normal lookup from this folder up
// (a node_modules here, in the repo, or in any parent folder), else the global install.
async function loadJsdom() {
  if (process.env.ECOSCRIBE_JSDOM) return import(pathToFileURL(process.env.ECOSCRIBE_JSDOM).href);
  const { createRequire } = await import("module");
  for (const base of [import.meta.url, pathToFileURL(path.join(process.env.NODE_PATH || "", "x")).href]) {
    try { return import(pathToFileURL(createRequire(base).resolve("jsdom")).href); } catch {}
  }
  try {
    const { execSync } = await import("child_process");
    const root = execSync("npm root -g").toString().trim();
    return import(pathToFileURL(createRequire(path.join(root, "x")).resolve("jsdom")).href);
  } catch {}
  throw new Error("jsdom not found: npm install jsdom (here or globally) or set ECOSCRIBE_JSDOM");
}
const { JSDOM } = await loadJsdom();
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let failed = 0;
const check = (cond, msg) => { if (!cond) { failed++; console.log("FAIL", msg); } else console.log("ok  ", msg); };

async function load(query) {
  const html = fs.readFileSync(path.join(web, "index.html"), "utf8").replace('<script src="app.js"></script>', "");
  const dom = new JSDOM(html, { url: `file:///x/index.html?demo=1&${query}`, runScripts: "outside-only", pretendToBeVisual: true });
  const { window } = dom;
  window.confirm = () => true;
  const errors = [];
  window.addEventListener("error", (e) => errors.push(e.message));
  window.eval(fs.readFileSync(path.join(web, "app.js"), "utf8"));
  for (let i = 0; i < 50 && window.document.body.dataset.ready !== "1"; i++) await sleep(20);
  return { window, doc: window.document, errors };
}

{ // ajustes: your words (market deep dive 2026-10-05)
  const { window, doc } = await load("page=ajustes");
  const v = doc.querySelector("#f-vocabulary");
  check(v && v.value === "Göteborg\npyannote", "Your words shows the saved list");
  check(doc.querySelector("#f-voice-commands") && !doc.querySelector("#f-voice-commands").checked, "voice commands off by default");
  check(doc.querySelector("#f-screen-names")?.checked === true, "names on your screen on by default");
  check(doc.querySelector("#f-hold") && !doc.querySelector("#f-hold").checked && !doc.querySelector("#f-hold").disabled, "hold to talk off by default, available for Right Ctrl");
  v.value = "Göteborg\npyannote\n  Kristineberg  \n"; v.dispatchEvent(new window.Event("input", { bubbles: true }));
  check(!doc.querySelector("#savebar").hidden, "typing a word shows the savebar");
  let sent = null;
  const api = window.__ecoscribe.api, orig = api.save_settings;
  api.save_settings = async (x) => { sent = x; return orig(x); };
  doc.querySelector("#save").click(); await sleep(100);
  check(sent && sent.vocabulary === "Göteborg\npyannote\nKristineberg" && Object.keys(sent).length === 1, "saves only the word list, trimmed: " + JSON.stringify(sent));
}
{ // ajustes: Check for new versions (dictado-cjk), on by default; one New versions menu (dictado-o955)
  const { window, doc } = await load("page=ajustes");
  const sw = doc.querySelector("#f-update-check"), menu = doc.querySelector("#f-updates");
  check(sw?.checked === true && menu.value === "tell", "Check for new versions is on by default: the menu says Tell me");
  menu.value = "off"; menu.dispatchEvent(new window.Event("change", { bubbles: true }));
  let sent = null;
  const api = window.__ecoscribe.api, orig = api.save_settings;
  api.save_settings = async (x) => { sent = x; return orig(x); };
  doc.querySelector("#save").click(); await sleep(100);
  check(sent && sent.update_check === false && Object.keys(sent).length === 1, "turning it off saves only that: " + JSON.stringify(sent));
}
{ // ajustes: Replace, heard -> write (dictado-b7u)
  const { window, doc } = await load("page=ajustes");
  const rows = () => [...doc.querySelectorAll("#reps .rep")];
  check(rows().length === 1 && rows()[0].querySelector(".rep-heard").value === "poll request"
    && rows()[0].querySelector(".rep-write").value === "pull request", "Replace shows the saved pair");
  doc.querySelector("#rep-add").click();
  const r = rows()[1];
  r.querySelector(".rep-heard").value = "eco scribe"; r.querySelector(".rep-write").value = "Ecoscribe";
  r.querySelector(".rep-write").dispatchEvent(new window.Event("input", { bubbles: true }));
  check(!doc.querySelector("#savebar").hidden, "typing a replacement shows the savebar");
  let sent = null;
  const api = window.__ecoscribe.api, orig = api.save_settings;
  api.save_settings = async (x) => { sent = x; return orig(x); };
  doc.querySelector("#save").click(); await sleep(100);
  check(sent && JSON.stringify(sent.replacements) === JSON.stringify([{ heard: "poll request", write: "pull request" }, { heard: "eco scribe", write: "Ecoscribe" }])
    && Object.keys(sent).length === 1, "saves the replacements: " + JSON.stringify(sent));
}
{ // dark mode and Settings > Appearance (dictado-u9h)
  const { window, doc, errors } = await load("page=ajustes&theme=dark");
  const root = doc.documentElement, sel = doc.querySelector("#f-theme");
  check(root.dataset.theme === "dark" && sel?.value === "dark" && sel.options.length === 3, "theme=dark: the page is dark and Appearance says Dark");
  sel.value = "light"; sel.dispatchEvent(new window.Event("change", { bubbles: true }));
  check(root.dataset.theme === "light" && !doc.querySelector("#savebar").hidden, "picking Light previews it at once, with the save bar");
  let sent = null;
  const api = window.__ecoscribe.api, orig = api.save_settings;
  api.save_settings = async (x) => { sent = x; return orig(x); };
  doc.querySelector("#save").click(); await sleep(100);
  check(sent && sent.theme === "light" && Object.keys(sent).length === 1 && doc.querySelector("#toast").textContent === "Saved." && !errors.length,
        "saves only the theme, no restart: " + JSON.stringify(sent) + " / " + doc.querySelector("#toast").textContent);
}
{ // ajustes: Style per app (dictado-h0m, dictado-lrm): three named choices per kind of app, and what a sentence becomes
  const { window, doc, errors } = await load("page=ajustes");
  const rows = () => [...doc.querySelectorAll("#st-rows .st-row")];
  const segs = (i) => [...rows()[i].querySelectorAll(".st-looks .seg")], on = (i) => rows()[i].querySelector('.seg[aria-checked="true"]');
  const out = (i) => rows()[i].querySelector(".st-out").textContent, vcOf = (i) => rows()[i].querySelector(".st-vc input");
  const sw = doc.querySelector("#f-per-app");
  check(sw && !sw.checked && rows().length === 4 && doc.querySelector("#st-wrap").classList.contains("off")
    && rows().every((r) => [...r.querySelectorAll("button, input")].every((i) => i.disabled)), "Style per app: off by default, four rows, greyed out");
  check(segs(1).map((b) => b.textContent).join("|") === "Normal|No full stop|Lower case" && on(0).textContent === "Lower case"
    && out(0) === "check the logs first" && out(3) === "Check the logs first.", "each row names its choices and shows what a sentence becomes");
  sw.checked = true; sw.dispatchEvent(new window.Event("change", { bubbles: true }));
  check(!segs(1)[0].disabled && vcOf(1).disabled && rows()[1].querySelector(".st-vc span").textContent === "Voice commands (off in Words)",
    "on: the choices work; a greyed voice commands switch says why");
  segs(1)[0].click();
  check(on(1).textContent === "Normal" && out(1) === "Check the logs first.", "picking Normal shows the full stop come back");
  let sent = null;
  const api = window.__ecoscribe.api, orig = api.save_settings;
  api.save_settings = async (x) => { sent = x; return orig(x); };
  doc.querySelector("#save").click(); await sleep(100);
  const chat = sent && sent.app_styles.find((r) => r.kind === "chat");
  check(sent && sent.per_app_styles === true && chat.full_stop === true && chat.capital === true && typeof chat.commands === "boolean"
    && Object.keys(sent).length === 2 && !errors.length, "saves the switch and the choices: " + JSON.stringify(sent));
}
{ // ajustes: voice memory (t0u.32)
  const { window, doc } = await load("page=ajustes");
  await sleep(50);
  check(doc.querySelector("#f-voice-memory")?.checked === true, "remember voices on by default");
  check(!doc.querySelector("#voices-row").hidden && doc.querySelector("#voices-known").textContent === "Knows 2 voices: Ana, Tom", "known voices listed");
  doc.querySelector("#voices-forget").click(); await sleep(100);
  check(doc.querySelector("#voices-row").hidden, "forget all voices empties the list");
}
{ // "Command mode is off" box > Open Settings: Settings at the With Claude card, lit (dictado-1b7)
  const { doc, errors } = await load("page=ajustes/claude");
  await sleep(50);
  const card = doc.querySelector('[data-card="claude"]');
  check(!doc.querySelector("#page-ajustes").hidden && card && card.classList.contains("card-lit") && !errors.length,
        "ajustes/claude: Settings open at the With Claude card, which lights up");
}
{ // ajustes: Claude app (t0u.31)
  const { window, doc } = await load("page=ajustes");
  await sleep(50);
  const b = doc.querySelector("#claude-connect");
  check(b && b.textContent === "Connect" && !b.disabled, "Claude app: Connect offered");
  b.click(); await sleep(100);
  check(b.textContent === "Connected" && b.disabled, "Claude app: connected after the click");
}
{ // ajustes: where downloads go (dictado-yq9)
  const { doc } = await load("page=ajustes");
  await sleep(50);
  check(doc.querySelector("#export-dir").textContent === "C:/x/Downloads" && doc.querySelector("#export-reset").hidden, "downloads: the Downloads folder by default");
  doc.querySelector("#export-change").click(); await sleep(80);
  check(doc.querySelector("#export-dir").textContent === "D:/Transcripts" && !doc.querySelector("#export-reset").hidden, "downloads: a picked folder, with a way back");
  doc.querySelector("#export-reset").click(); await sleep(80);
  check(doc.querySelector("#export-dir").textContent === "C:/x/Downloads" && doc.querySelector("#export-reset").hidden, "downloads: back to Downloads");
}
{ // ajustes: Google Calendar sign-in (dictado-k19)
  const { window, doc } = await load("page=ajustes");
  await sleep(50);
  const b = doc.querySelector("#gcal-connect");
  check(!doc.querySelector("#gcal-row").hidden && b.textContent === "Connect", "Google Calendar: Connect offered");
  b.click(); await sleep(150);
  check(doc.querySelector("#gcal-result").textContent === "Connected: 3 events today. Right now: Weekly sync."
    && b.textContent === "Disconnect", "Google Calendar: connected, says what it found");
  window.confirm = () => true;
  b.click(); await sleep(150);
  check(b.textContent === "Connect" && !window.__gcal, "Google Calendar: disconnect");
}
{ // ajustes: snippets (t0u.29)
  const { window, doc } = await load("page=ajustes");
  check(doc.querySelectorAll(".snip").length === 1 && doc.querySelector(".snip-trigger").value === "my email", "saved snippet shown");
  doc.querySelector("#snip-add").click();
  const rows = doc.querySelectorAll(".snip");
  rows[1].querySelector(".snip-trigger").value = "  My  Signature ";
  rows[1].querySelector(".snip-text").value = "Best,\nAlex";
  rows[1].querySelector(".snip-text").dispatchEvent(new window.Event("input", { bubbles: true }));
  check(!doc.querySelector("#savebar").hidden, "a new snippet shows the savebar");
  let sent = null;
  const api = window.__ecoscribe.api, orig = api.save_settings;
  api.save_settings = async (x) => { sent = x; return orig(x); };
  doc.querySelector("#save").click(); await sleep(100);
  check(sent && Object.keys(sent).length === 1 && sent.snippets?.[1]?.trigger === "my signature" && sent.snippets[1].text === "Best,\nAlex",
        "saves the snippets: " + JSON.stringify(sent));
  rows[0].querySelector(".snip-del").click();
  check(doc.querySelectorAll(".snip").length === 1, "remove drops the row");
}
{ // inicio: the dictation languages, read-only (dictado-bvf: set them in Settings)
  const { doc } = await load("page=inicio");
  check(doc.querySelector("#fact-lang").textContent === "English", "Home shows the dictation language: " + doc.querySelector("#fact-lang").textContent);
}
{ // ajustes: speakers toggle follows the add-on (t0u.22)
  const on = await load("page=ajustes");
  check(!on.doc.querySelector("#f-speakers").disabled && on.doc.querySelector("#f-speakers").checked, "speakers toggle on with the add-on");
  const off = await load("page=ajustes&addon=0");
  check(off.doc.querySelector("#f-speakers").disabled && /isn't installed/.test(off.doc.querySelector("#f-speakers-help").textContent), "no add-on: toggle off and says why");
}
{ // insights (dictado-3je): off by default, a Settings switch adds the tab
  const off = await load("page=inicio");
  check(off.doc.querySelector("#nav-insights").hidden, "Insights tab hidden by default");
  check(off.doc.querySelector("#f-insights") && !off.doc.querySelector("#f-insights").checked, "Insights switch off by default");
  const { window, doc, errors } = await load("page=insights&insights=1");
  await sleep(50);
  check(!doc.querySelector("#nav-insights").hidden && !doc.querySelector("#page-insights").hidden, "Insights tab shown when switched on");
  check(doc.querySelector("#i-saved").textContent === "3 h 22 min", "time saved: " + doc.querySelector("#i-saved").textContent);
  check(!doc.querySelector("#i-week").hidden && doc.querySelector("#i-week-text").textContent.includes("2.2 → 1.8"), "this week: hedges went down (dictado-6oe.6)");
  check(doc.querySelectorAll("#i-hours path.bar").length > 5 && doc.querySelectorAll("#i-days .tick").length === 3, "hour and day charts drawn");
  check(doc.querySelectorAll("#i-langs .i-hbar").length === 4 && doc.querySelector("#i-langs .i-hbar-name").textContent === "English", "languages by name");
  check([...doc.querySelectorAll("#i-apps .i-hbar-name")].some((e) => e.textContent === "Snipping Tool"), "a program name reads as words (dictado-d4h)");
  const wpm = doc.querySelector("#i-wpm"), saved0 = doc.querySelector("#i-saved").textContent;
  check(wpm && wpm.value === "40", "typing speed shows 40 until set (dictado-d8e)");
  wpm.value = "80"; wpm.dispatchEvent(new window.Event("change", { bubbles: true })); await sleep(80);
  check(window.__wpm === 80 && doc.querySelector("#i-wpm").value === "80" && doc.querySelector("#i-saved-how").textContent.includes("type at 80"), "a new typing speed is saved and used");
  check(/ words · \d+%$/.test(doc.querySelector("#i-langs .i-hbar-val").textContent)
    && / dictations?$/.test(doc.querySelector("#i-apps .i-hbar-val").textContent), "languages count words, apps dictations (dictado-7qo)");
  check(/^The highlighted bar is your busiest hour, \d\d:00-\d\d:00\.$/.test(doc.querySelector("#i-hours-note").textContent), "the dark hour is explained (dictado-7qo)");
  check(doc.querySelector("#i-habits").textContent.includes("3.1"), "filler words per 100");
  check(doc.querySelector("#i-clarity").textContent === "91%" && doc.querySelector("#i-clarity-empty").hidden
    && doc.querySelectorAll("#i-clarity-weeks path.bar").length === 4, "clarity: score and the weeks that have one (9jc.1)");
  check(doc.querySelectorAll("#i-unsure .i-chip").length === 4 && doc.querySelector("#i-unsure .i-chip").title === "Unsure 4 of the 6 times you said it", "words it wasn't sure of, per language");
  check(doc.querySelector("#i-hedges").textContent === "2.4" && doc.querySelectorAll("#i-markers-weeks path.bar").length === 5
    && doc.querySelectorAll("#i-top-hedges .i-chip").length === 3, "hedges and fillers in messages to people (9jc.3)");
  check(doc.querySelectorAll("#i-pace-rows .i-habit").length === 2 && doc.querySelector("#i-pace-rows .i-habit-num").textContent === "148"
    && doc.querySelectorAll("#i-pace-hist path.bar:not(.dim)").length === 3, "pace to people and to AI apps, the 130-160 band marked (9jc.4)");
  const meetRow = doc.querySelector("#i-meet-list tbody tr");
  check(doc.querySelector("#i-meet-share").textContent === "41%" && doc.querySelectorAll("#i-meet-list tbody tr").length === 4
    && meetRow.querySelector(".i-table-name span").textContent === "Weekly planning with the product team"
    && [...meetRow.querySelectorAll("td.num")].map((td) => td.textContent).join("|") === "0|6|1.4"
    && doc.querySelector("#i-meet-how").textContent.startsWith("From 4 recorded meetings"), "meetings: share, long turns, questions, hedges per meeting, whole names (9jc.5, 9bl.3)");
  check(doc.querySelector("#i-markers-how").textContent.includes("Hedges soften what you say"), "what a hedge is, under the number (9bl.1)");
  const ticks = [...doc.querySelectorAll("#i-markers-weeks .tick")].map((t) => t.textContent);
  check(ticks.length === 6 && ticks[5] === "This week" && /^\d+ \w+$/.test(ticks[0]), "weekly chart: from the first week with data, every week labelled (9bl.5): " + ticks.join(", "));
  const hit = doc.querySelectorAll("#i-markers-weeks rect.hit")[4];
  hit.dispatchEvent(new window.Event("focus"));
  const tipLines = [...doc.querySelector("#i-tip").children].map((e) => e.textContent);
  check(/^Week of /.test(tipLines[0]) && tipLines[1] === "2.2 hedges per 100 words" && tipLines[2] === "1.1 filler words per 100 words", "tooltip: the week first, one value per line (9bl.2): " + tipLines.join(" / "));
  hit.dispatchEvent(new window.Event("blur"));
  check(doc.querySelector("#i-suggest li .i-suggest-word").textContent.includes("probably Ecoscribe"), "words to add say what they are (9bl.4)");
  const add = doc.querySelector("#i-suggest li button");
  add.click(); await sleep(30);
  check(window.__added === "Ecoscribe" && doc.querySelectorAll("#i-suggest li").length === 2, "Add puts the suggested spelling in Your words");
  doc.querySelector('#i-range .seg[data-days="7"]').click(); await sleep(30);
  check(doc.querySelector('#i-range .seg[data-days="7"]').getAttribute("aria-checked") === "true" && doc.querySelector("#i-words").textContent === "3,540", "7 days range");
  check(errors.length === 0, "no errors on Insights: " + errors.join("; "));
}
{ // inicio
  const { doc, errors } = await load("page=inicio");
  check(doc.body.dataset.ready === "1", "boots in demo mode");
  check(!doc.querySelector("#page-inicio").hidden, "inicio visible");
  check(doc.querySelector("#hero-title").textContent === "Ready to dictate", "hero says ready");
  check(doc.querySelector("#fact-mic").textContent === "Anker PowerConf C20", "mic name prettified");
  check(doc.querySelector("#stat-today").textContent === "152", "today stat");
  check(doc.querySelector("#last-text").textContent.startsWith("Can you check"), "last dictation shown");
  check(doc.querySelector(".nav-item.active").dataset.page === "inicio", "nav highlights inicio");
  check(doc.querySelector("#setup").hidden, "no setup when done");
  check(doc.querySelector("#update-note").hidden, "no new-version notice when there's none");
  check(errors.length === 0, "no JS errors: " + errors.join("; "));
}
{ // dictado-2xpp: each Settings section ends with its guide; General's Help card opens all guides and this platform's troubleshooting
  const { window, doc, errors } = await load("page=ajustes&sec=meetings");
  await sleep(50);
  const shown = [...doc.querySelectorAll(".guide-foot")].filter((p) => !p.hidden);
  check(shown.length === 1 && /Meetings guide/.test(shown[0].textContent), "the Meetings section ends with its guide");
  shown[0].querySelector("a").click(); await sleep(20);
  check(window.__guide === "meetings", "the link opens the Meetings guide");
  window.__secShow("help"); await sleep(20);  // an old tab name lands on General (dictado-o955)
  check(doc.querySelector('#set-tabs .seg.active').dataset.sec === "general", "the old Help tab opens General");
  doc.querySelector('[data-guide="troubleshooting#os"]').click(); await sleep(20);
  check(window.__guide === "troubleshooting#windows", "Troubleshooting opens this platform's part");
  check(errors.length === 0, "no JS errors: " + errors.join("; "));
}
{ // dictado-cjk: a newer version is out
  const { window, doc, errors } = await load("page=inicio&update=1");
  await sleep(50);
  const note = doc.querySelector("#update-note");
  check(!note.hidden && doc.querySelector("#update-title").textContent === "Ecoscribe 1.18.0 is out", "Home says a newer version is out");
  check(/You have \d+\.\d+/.test(doc.querySelector("#update-sub").textContent), "and which one you have");
  doc.querySelector("#update-get").click(); await sleep(20);
  check(window.__updOpened === true, "Download opens the release page");
  doc.querySelector("#update-x").click(); await sleep(50);
  check(note.hidden && window.__updDismissed === "1.18.0", "× hides it for that version");
  check(errors.length === 0, "no JS errors with the update notice: " + errors.join("; "));
}
{ // dictado-owyk: the notice names what the new version brings; after an update Home says what's new, once
  const { doc: up } = await load("page=inicio&update=1");
  await sleep(50);
  check(/^New: Share in Slack, Meetings in another language and Voice commands\. You have \d+\.\d+/.test(up.querySelector("#update-sub").textContent),
    "the update notice names the new features");
  const { doc: plain } = await load("page=inicio&update=1&hl=0");
  await sleep(50);
  check(/Your settings and history stay/.test(plain.querySelector("#update-sub").textContent), "no highlights: the old line");
  check((await load("page=inicio")).doc.querySelector("#new-card").hidden, "no update: no What's new card");
  const { window, doc, errors } = await load("page=inicio&new=1");
  await sleep(50);
  const card = doc.querySelector("#new-card");
  check(!card.hidden && doc.querySelector("#new-title").textContent === "New in 1.28:", "after an update Home says what's new");
  check(doc.querySelector("#new-line").textContent.startsWith("Tags on meetings · What's new on Home · Share in Slack"), "one line names the new features");
  const more = doc.querySelector("#new-more");
  check(!more.hidden && !card.classList.contains("open"), "closed at first, with See what's new");
  more.click(); await sleep(20);
  check(card.classList.contains("open") && more.textContent === "Show less", "See what's new opens the list");
  const items = [...doc.querySelectorAll("#new-list li")];
  check(items.length === 6 && items[2].querySelector("strong").textContent === "Share in Slack" && /Markdown file/.test(items[2].textContent),
    "each line: its title, then what it does");
  const go = items[0].querySelector(".new-show");  // dictado-3zfe: Show me opens the screen and points at the spot
  check(go && go.textContent === "Show me" && items[0].querySelector(".mini-map") && !items[2].querySelector(".new-show"),
    "a line with a place has Show me (and its map); a line without one doesn't");
  go.click(); await sleep(150);
  check(!doc.querySelector("#page-reuniones").hidden && doc.querySelector(".spot-ring") && doc.querySelector(".spot-tip")?.textContent === "Click a tag to see only those meetings.",
    "Show me opens Meetings and rings the tag chips with what to do");
  doc.dispatchEvent(new window.KeyboardEvent("keydown", { key: "Escape" })); await sleep(20);
  check(!doc.querySelector(".spot-ring") && !doc.querySelector(".spot-tip"), "any key or click takes the ring away");
  doc.querySelector("#new-more").click(); await sleep(20);  // a Settings card: Show me opens its tab (dictado-fnnr)
  [...doc.querySelectorAll("#new-list li")][5].querySelector(".new-show").click(); await sleep(200);
  for (let i = 0; i < 40 && !doc.querySelector(".spot-tip"); i++) await sleep(50);  // Settings loads first: slower on a busy PC
  check(!doc.querySelector("#page-ajustes").hidden && !doc.querySelector("#autotags").closest("[hidden]")
    && /Turn auto tags on here/.test(doc.querySelector(".spot-tip")?.textContent || ""), "Show me opens Settings on the Auto tags card");
  check(doc.querySelector(".spot-ring") && doc.querySelector("#at-head")?.contains(doc.querySelector("#f-auto-tags")),
    "and rings the switch row (dictado-ng5i.1: auto tags are off until turned on)");
  doc.dispatchEvent(new window.KeyboardEvent("keydown", { key: "Escape" })); await sleep(20);
  doc.querySelector("#new-more").click(); await sleep(20);  // dictado-9zeo.4: a spot the page redraws after Show me picked it
  doc.querySelector("#new-list li .new-show").click(); await sleep(150);
  const spot = doc.querySelector("#r-tags"), redrawn = spot.cloneNode(true);
  redrawn.getBoundingClientRect = () => ({ left: 100, top: 200, right: 500, bottom: 260, width: 400, height: 60 });
  spot.replaceWith(redrawn); window.dispatchEvent(new window.Event("scroll")); await sleep(20);
  check(doc.querySelector(".spot-ring")?.style.left === "94px" && doc.querySelector(".spot-ring")?.style.top === "194px",
    "a spot the page redrew: the ring finds the new one instead of following the old one off screen");
  doc.dispatchEvent(new window.KeyboardEvent("keydown", { key: "Escape" })); await sleep(20);
  const { window: w2, doc: d2 } = await load("page=inicio&new=1&tags=0");
  await sleep(50);
  d2.querySelector("#new-more").click(); d2.querySelector(".new-show").click(); await sleep(150);
  check(/add a tag under its title/.test(d2.querySelector(".spot-tip")?.textContent || ""), "no tags yet: it points at a meeting and says how to add one");
  w2.close?.();
  doc.querySelector("#new-all").click(); await sleep(20);
  check(window.__notesOpened === true, "All release notes opens the release page");
  doc.querySelector("#new-x").click(); await sleep(50);
  check(card.hidden && window.__newDismissed === true, "× closes it for good");
  check(errors.length === 0, "no JS errors with What's new: " + errors.join("; "));
}
{ // dictado-7e1: the GPU part downloading / failed shows in the engine fact
  const { doc } = await load("page=inicio&gpurt=downloading");
  check(doc.querySelector("#fact-engine").textContent === "CPU · getting GPU 44%"
    && doc.querySelector("#fact-engine").title === "Downloading the GPU part once: 214 MB of 476 MB", "GPU part download progress");
  const f = (await load("page=inicio&gpurt=failed")).doc;
  check(f.querySelector("#fact-engine").textContent === "CPU · GPU download failed" && f.querySelector("#fact-engine").title.includes("no connection"),
    "GPU part download failed, why in the tooltip");
  check(doc.querySelector("#fact-engine") && (await load("page=inicio")).doc.querySelector("#fact-engine").textContent === "GPU · fast", "GPU as before");
}
{ // dictado-nmo, 9zeo.1: Install now on Home, then the steps it goes through
  const { window, doc, errors } = await load("page=inicio&update=1");
  await sleep(50);
  const now = doc.querySelector("#update-now"), get = doc.querySelector("#update-get");
  check(!now.hidden && !now.disabled && now.textContent === "Install now" && !get.hidden, "the row offers Install now next to Download");
  check(!doc.querySelector("#update-idle"), "no Install when idle button any more");
  now.click(); await sleep(50);
  check(window.__updNow === "1.18.0" && get.hidden, "Install now asks for that version; Download goes");
  check(doc.querySelector("#update-sub").textContent === "Downloading, 42%. It installs as soon as it's here.",
    "after the press the download says it installs as soon as it's here: " + doc.querySelector("#update-sub").textContent);
  check(doc.querySelector("#upd-installing").hidden, "no Installing screen while it still downloads");
  const { doc: dl } = await load("page=inicio&update=dl");
  await sleep(50);
  check(dl.querySelector("#update-sub").textContent === "Downloading, 42%.", "downloading by itself: the percentage, no install sentence");
  check(!dl.querySelector("#update-now").hidden, "and Install now, to install as soon as it's here");
  const { doc: err } = await load("page=inicio&update=dlerr");
  await sleep(50);
  const es = err.querySelector("#update-sub").textContent;
  check(/^The download stopped: no connection to GitHub\. Trying again at \d\d:\d\d\.$/.test(es) && !/%/.test(es),
    "a stopped download says why and when it tries again, no percentage: " + es);
  check(!err.querySelector("#update-now").hidden, "Install now tries again at once");
  for (const [q, re, nowShown, getShown] of [["ready", /is ready to install/, true, false], ["failed", /is out/, false, true]]) {
    const { doc: d } = await load("page=inicio&update=" + q);
    await sleep(50);
    check(re.test(d.querySelector("#update-title").textContent), q + ": the title says so");
    check(d.querySelector("#update-now").hidden === !nowShown && d.querySelector("#update-get").hidden === !getShown, q + ": the right buttons");
  }
  const { doc: mac } = await load("page=inicio&update=1&mac=1");
  await sleep(50);
  check(!mac.querySelector("#update-now").hidden && !mac.querySelector("#update-get").hidden, "the Mac offers Install now too");
  for (const q of ["1", "dl", "ready", "failed", "ask", "call", "dlerr", "installing", "pressed", "installbusy", "quitdl", "quitbusy", "stopped"]) {
    const { doc: d } = await load("page=inicio&update=" + q);
    await sleep(50);
    const text = [d.querySelector("#update-note"), d.querySelector("#upd-ask"), d.querySelector("#upd-installing")].map((e) => e.textContent).join(" ");
    check(!/step away|never during a call|when idle|or quit|quit ecoscribe/i.test(text), q + ": no text about stepping away, idle, calls or quitting");
  }
  check(errors.length === 0, "no JS errors with Install now: " + errors.join("; "));
}
{ // dictado-9zeo.1: the demo states behind the screenshots say what they should
  for (const [q, sel, re] of [
    ["pressed", "#update-sub", /^Downloading, 42%\. It installs as soon as it's here\.$/],
    ["installbusy", "#upd-installing-sub", /^Ecoscribe finishes what it's working on first, then installs and opens again by itself\.$/],
    ["quitdl", "#update-sub", /^Ecoscribe closed before the download finished; it goes on now\. Downloading, 42%\.$/],
    ["quitbusy", "#update-sub", /^It wasn't installed when Ecoscribe closed, because something was still running\. /],
  ]) {
    const { doc: d } = await load("page=inicio&update=" + q);
    await sleep(50);
    check(re.test(d.querySelector(sel).textContent), q + ": " + d.querySelector(sel).textContent);
  }
  const { doc: st, window: sw } = await load("page=inicio&state=stopped&update=stopped&tried=1");
  await sleep(400);
  check(st.querySelector("#toast").textContent === "Ecoscribe isn't running. Start it, then press Install now." && !st.querySelector("#toast").hidden
    && st.querySelector("#upd-installing").hidden && sw.__updTried === "1.18.0", "Install now with the app stopped says so; no Installing screen");
  const { doc: auto } = await load("page=ajustes&sec=general&auto=1");
  await sleep(50);
  const m = auto.querySelector("#f-updates");
  check(m.value === "auto" && m.selectedOptions[0].textContent === "Download by itself", "Settings shows Download by itself when it's on");
}
{ // dictado-9zeo.1: the pop-up when the download is done; Later leaves Install now on Home
  const { window, doc, errors } = await load("page=inicio&update=ask");
  await sleep(50);
  const ask = doc.querySelector("#upd-ask");
  check(!ask.hidden && doc.querySelector("#upd-ask-title").textContent === "Install Ecoscribe 1.18.0 now?", "the pop-up asks to install the version");
  const btns = [...ask.querySelectorAll("button")].map((b) => b.textContent);
  check(btns.join("|") === "Later|Install now" && doc.querySelector("#upd-ask-now").classList.contains("btn-primary"), "two buttons, Install now the primary: " + btns);
  check(!/call|step away|idle|quit/i.test(ask.textContent), "no text about calls, stepping away or quitting: " + ask.textContent);
  doc.querySelector("#upd-ask-later").click(); await sleep(50);
  check(ask.hidden && window.__updLater === "1.18.0", "Later closes it for that version");
  const now = doc.querySelector("#update-now");
  check(!now.hidden && !now.disabled && now.textContent === "Install now", "Home keeps an Install now button");
  await window.__ecoscribe.updSync();
  check(ask.hidden, "and it doesn't come back");
  check(errors.length === 0, "no JS errors with the pop-up: " + errors.join("; "));
}
{ // dictado-9zeo.1: the pop-up over Settings with unsaved changes: the page and the changes stay
  const { doc } = await load("page=ajustes&dirty=1&update=ask");
  await sleep(80);
  check(!doc.querySelector("#upd-ask").hidden, "the pop-up shows over Settings");
  check(!doc.querySelector("#page-ajustes").hidden && !doc.querySelector("#savebar").hidden, "Settings stays open with its unsaved change");
}
{ // dictado-9zeo.1: a call recording: no pop-up over it; Install now says Finish the call first, then it's offered again
  const { window, doc } = await load("page=inicio&update=call");
  await sleep(50);
  const ask = doc.querySelector("#upd-ask"), h = doc.querySelector("#update-now");
  check(ask.hidden, "no pop-up while a call records");
  check(!h.disabled && h.textContent === "Install now", "Home keeps Install now; before the press it's enabled");
  h.click(); await sleep(50);
  check(h.disabled && h.textContent === "Finish the call first" && window.__updTried === "1.18.0" && !window.__updNow,
    "pressed during a call: the button says Finish the call first and nothing installs");
  check(doc.querySelector("#upd-installing").hidden && ask.hidden, "no Installing screen, no pop-up");
  window.__updCallOver = true;
  await window.__ecoscribe.updSync(); await sleep(20);
  const b = doc.querySelector("#upd-ask-now");
  check(!ask.hidden && !b.disabled && b.textContent === "Install now", "the call ended: the pop-up offers Install now");
  check(!h.disabled && h.textContent === "Install now", "and Home's button is back");
  b.click(); await sleep(50);
  check(window.__updNow === "1.18.0" && !doc.querySelector("#upd-installing").hidden, "and it works");
}
{ // dictado-9zeo.1: Install now shows the Installing screen; nothing in the window can be used
  const { window, doc, errors } = await load("page=inicio&update=ask");
  await sleep(50);
  doc.querySelector("#upd-ask-now").click(); await sleep(50);
  const o = doc.querySelector("#upd-installing");
  check(!o.hidden && doc.querySelector("#upd-ask").hidden, "the Installing screen replaces the pop-up");
  check(doc.querySelector("#upd-installing-title").textContent === "Installing Ecoscribe 1.18.0"
    && /Ecoscribe opens again by itself when it's done\./.test(o.textContent) && o.querySelector(".upd-bar"), "it says what happens, with a bar");
  check(o.querySelectorAll("button, a, input, select").length === 0, "no buttons");
  let reached = 0;
  doc.addEventListener("keydown", () => reached++); doc.addEventListener("click", () => reached++);
  for (const key of ["Escape", "Enter", "a"]) doc.body.dispatchEvent(new window.KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }));
  const nav = doc.querySelector('.side [data-page="ajustes"]') || doc.querySelector(".side button, .side a");
  nav?.click(); await sleep(50);
  check(reached === 0, "Esc, keys and clicks never reach the window under it");
  check(!doc.querySelector("#page-inicio").hidden && doc.querySelector("#page-ajustes").hidden, "a click on the sidebar changes nothing");
  check(!o.hidden, "the screen stays up");
  const css = fs.readFileSync(path.join(web, "app.css"), "utf8");
  const z = (sel) => Number((css.match(new RegExp(sel.replace(".", "\\.") + "\\s*\\{[^}]*z-index:\\s*(\\d+)")) || [])[1] || 0);
  const others = [".setup", ".spot-ring", ".spot-tip", ".i-tip", ".toast", ".upd-ask", ".r-drop", ".menu-pop"].map(z);
  check(z(".upd-installing") > Math.max(...others), "it lies above every other layer: " + z(".upd-installing") + " > " + Math.max(...others));
  window.__updForce = { install: "installing", waiting: "busy" };  // a file job goes first
  await window.__ecoscribe.updSync(); await sleep(20);
  check(/finishes what it's working on first/.test(o.textContent) && !o.hidden, "a job first: the screen says it waits for it");
  window.__updForce = { install: "ready" };  // the install couldn't start: Home is back
  await window.__ecoscribe.updSync(); await sleep(20);
  check(o.hidden, "the screen leaves when the app reports ready again");
  window.__updForce = { install: "installing" };
  await window.__ecoscribe.updSync();
  window.__updForce = { install: "failed" };
  await window.__ecoscribe.updSync(); await sleep(20);
  check(o.hidden && /didn't install/.test(doc.querySelector("#update-sub").textContent), "and when it reports failed");
  check(errors.length === 0, "no JS errors with the Installing screen: " + errors.join("; "));
  const { doc: opened } = await load("page=historial&update=installing");
  await sleep(50);
  check(!opened.querySelector("#upd-installing").hidden, "a window opened while it installs shows the screen at once");
}
{ // Settings > New versions: Download by itself (dictado-nmo, 9zeo.1), off by default
  const { window, doc } = await load("page=ajustes");
  const sw = doc.querySelector("#f-auto-update"), menu = doc.querySelector("#f-updates");
  check(sw?.checked === false && menu.querySelector("[value=auto]")?.textContent === "Download by itself", "Download by itself is in the menu and off");
  check(doc.querySelector("#updates-help").textContent === "Nothing of yours is sent.", "its help says nothing of yours is sent");
  menu.value = "auto"; menu.dispatchEvent(new window.Event("change", { bubbles: true }));
  let sent = null;
  const api = window.__ecoscribe.api, orig = api.save_settings;
  api.save_settings = async (x) => { sent = x; return orig(x); };
  doc.querySelector("#save").click(); await sleep(100);
  check(sent && sent.auto_update === true && Object.keys(sent).length === 1, "turning it on saves only that: " + JSON.stringify(sent));
  const { doc: mac } = await load("page=ajustes&mac=1");
  check(!!mac.querySelector("#f-updates [value=auto]"), "the Mac has Download by itself too (dictado-6gr)");
}
{ // stopped
  const { doc } = await load("page=inicio&state=stopped");
  check(doc.querySelector("#hero-actions button")?.textContent === "Start Ecoscribe", "stopped offers start button");
  check(doc.querySelector(".side-facts").hidden && !doc.querySelector("#side-off").hidden,
    "stopped shows no stale facts, and says why");
}
{ // dictado-sgkj: History shows a new dictation while it's open, no page switch
  const { window, doc } = await load("page=historial");
  await sleep(50);
  const api = window.__ecoscribe.api, get = api.get_history;
  api.history_stamp = async () => "new";
  api.get_history = async (l, q) => { const h = await get(l, q); return { ...h, items: [{ id: "x1", ts: "2099-01-01T09:00:00", text: "A brand new dictation." }, ...h.items] }; };
  await sleep(2300);
  check(doc.querySelector("#history .h-text")?.textContent === "A brand new dictation.", "the new dictation is at the top by itself");
}
{ // dictado-rtpi: a long dictation shows its first lines, with Show all / Show less
  const { doc } = await load("page=historial&longdict=1");
  await sleep(50);
  const long = doc.querySelector('#history .h-item[data-id="dl1"]'), more = long?.querySelector(".h-more");
  check(long?.querySelector(".h-text").classList.contains("h-clamp") && more?.textContent === "Show all", "the long one is clamped, with Show all");
  check(doc.querySelectorAll("#history .h-more").length === 1, "the short ones have no toggle");
  more.click();
  check(!long.querySelector(".h-text").classList.contains("h-clamp") && more.textContent === "Show less", "Show all opens it, Show less closes it");
}
{ // historial + search
  const { window, doc } = await load("page=historial");
  check(doc.querySelectorAll(".h-item:not(.h-meeting)").length === 5, "history lists 5 dictations");
  check(doc.querySelectorAll(".h-meeting").length === 5, "and the 5 meeting transcripts");
  const done = [...doc.querySelectorAll(".h-meeting")].find((li) => li.textContent.includes("Planering"));
  check(done && [...done.querySelectorAll("button")].map((b) => b.textContent).join(",") === "Open,Download .md", "a finished meeting: Open + Download .md");
  done.querySelectorAll("button")[1].click(); await sleep(80);
  const tb = doc.querySelector("#toast .toast-btn");
  check(doc.querySelector("#toast").textContent.startsWith("In Downloads: t.md") && tb && tb.textContent === "Open folder", "a download says where, with Open folder (dictado-yq9)");
  tb.click(); await sleep(30);
  check(window.__revealed === "C:/x/Downloads/t.md" && doc.querySelector("#toast").hidden, "Open folder shows the file");
  done.querySelector("button").click(); await sleep(200);
  check(!doc.querySelector("#page-reuniones").hidden && !doc.querySelector("#r-detail-view").hidden, "Open jumps to the transcript");
  doc.querySelector('.nav-item[data-page="historial"]').click(); await sleep(150);
  check(doc.querySelector("#page-historial .h-tag-dark")?.textContent.startsWith("Not pasted"), "not-pasted chip");
  check(doc.querySelectorAll("#history .h-group").length >= 1, "History: a card per day (dictado-6oe.5)");
  doc.querySelector('#h-filter [data-kind="meet"]').click(); await sleep(150);
  check([...doc.querySelectorAll("#history .h-item")].every((li) => li.classList.contains("h-meeting")), "the Meetings filter shows only meetings");
  doc.querySelector('#h-filter [data-kind="all"]').click(); await sleep(150);
  const s = doc.querySelector("#search");
  s.value = "climbing"; s.dispatchEvent(new window.Event("input"));
  await sleep(250);
  check(doc.querySelectorAll(".h-item").length === 1, "search filters");
  s.value = "zzz"; s.dispatchEvent(new window.Event("input"));
  await sleep(250);
  check(!doc.querySelector("#history-empty").hidden && doc.querySelector("#history-empty-text").textContent.includes("zzz"), "empty search state");
  s.value = ""; s.dispatchEvent(new window.Event("input")); await sleep(250);
  doc.querySelector("#history-clear").click(); await sleep(100);
  check(doc.querySelectorAll(".h-item:not(.h-meeting)").length === 0 && doc.querySelectorAll(".h-meeting").length === 5, "clear history removes dictations, keeps meetings");
}
{ // ajustes
  const { window, doc } = await load("page=ajustes");
  check(doc.querySelector("#f-hotkey").value === "rctrl" && doc.querySelector("#hk-label").textContent === "Right Ctrl", "hotkey loaded");
  const key = (type, code, mods = {}) => doc.dispatchEvent(new window.KeyboardEvent(type, { code, bubbles: true, cancelable: true, ...mods }));
  doc.querySelector("#hk-change").click();
  check(doc.querySelector("#hk-label").textContent === "Press it now…", "recorder listens");
  key("keydown", "ControlLeft", { ctrlKey: true }); key("keydown", "KeyL", { ctrlKey: true }); await sleep(50);
  check(doc.querySelector("#f-hotkey").value === "ctrl+l" && doc.querySelector("#hk-label").textContent === "Ctrl+L", "recorder takes a combo");
  check(!doc.querySelector("#savebar").hidden, "a new shortcut marks the form dirty");
  doc.querySelector("#hk-change").click();
  key("keydown", "ControlLeft", { ctrlKey: true }); key("keydown", "KeyC", { ctrlKey: true }); await sleep(50);
  check(doc.querySelector("#f-hotkey").value === "ctrl+l" && doc.querySelector("#hk-hint").classList.contains("hk-bad"), "a taken combo is refused with the reason");
  doc.querySelector("#hk-change").click();
  key("keydown", "ControlRight", { ctrlKey: true }); key("keyup", "ControlRight"); await sleep(50);
  check(doc.querySelector("#f-hotkey").value === "rctrl" && doc.querySelector("#hk-label").textContent === "Right Ctrl", "recorder takes a lone Right Ctrl tap");
  check(doc.querySelector("#f-mic").selectedOptions[0].textContent.includes("Anker"), "mic selected");
  check(doc.querySelector("#savebar").hidden, "no savebar before changes");
  const sounds = doc.querySelector("#f-sounds");
  sounds.checked = false; sounds.dispatchEvent(new window.Event("change", { bubbles: true }));
  check(!doc.querySelector("#savebar").hidden, "savebar appears on change");
  sounds.checked = true; sounds.dispatchEvent(new window.Event("change", { bubbles: true }));
  check(doc.querySelector("#savebar").hidden, "savebar hides when change undone");
  // languages as add-ons (dictado-ehs): only English shows by default (dictado-607), Spanish added from the picker
  check([...doc.querySelectorAll("#f-languages input")].map((i) => i.value).join(",") === "en", "only English by default, no Swedish");
  check(!doc.querySelector("#f-languages .lang-x"), "English can't be removed");
  const vcCols = () => [...doc.querySelectorAll("#vc-head th")].map((t) => t.textContent).join(",");
  check(vcCols() === "What it does,English" && !doc.querySelector("#vc-help").textContent.includes("Spanish")
    && !doc.querySelector("#vc-rows").textContent.includes("ny rad"), "voice commands: English only: " + vcCols());
  check([...doc.querySelectorAll("#sc-head th")].map((t) => t.textContent).join(",") === "What it does,English", "self-correction phrases: English only");
  check([...doc.querySelectorAll("#f-meet-lang option")].map((o) => o.value).join(",") === "en,auto", "meeting language: English or Detect");
  const add = doc.querySelector("#lang-add");
  check([...add.options].some((o) => o.value === "es") && [...add.options].some((o) => o.value === "sv"), "the picker offers Spanish and Swedish alike");
  add.value = "es"; add.dispatchEvent(new window.Event("change", { bubbles: true }));
  const es = doc.querySelector('#f-languages input[value="es"]');
  check(es && es.checked && doc.querySelector("#f-languages .lang-x"), "Spanish added, ticked, removable");
  check(vcCols() === "What it does,English,Spanish" && doc.querySelector("#vc-help").textContent.includes('Spanish works too: "nueva línea", "envíalo".'),
    "voice commands follow: Spanish column and example");
  check(!doc.querySelector("#savebar").hidden, "language change marks dirty");
  let sent = null;
  const api = window.__ecoscribe.api;
  const orig = api.save_settings;
  api.save_settings = async (v) => { sent = v; return orig(v); };
  doc.querySelector("#save").click(); await sleep(100);
  check(sent && sent.languages === "en,es" && JSON.stringify(sent.extra_languages) === '["es"]' && Object.keys(sent).length === 2,
        "saves the added language and the ticks: " + JSON.stringify(sent));
  check(doc.querySelector("#savebar").hidden && !doc.querySelector("#toast").hidden, "saved: bar gone, toast shown");
  doc.querySelector("#mic-test").click(); await sleep(300);
  check(doc.querySelector("#mic-test").textContent === "Stop" && parseFloat(doc.querySelector("#meter-fill").style.width) > 0, "mic test moves the meter");
  doc.querySelector('.nav-item[data-page="inicio"]').click(); await sleep(100);
  check(doc.querySelector("#mic-test").textContent === "Test", "leaving ajustes stops the mic test");
  // races: count open tests through the fake api
  let open = 0;
  const a2 = window.__ecoscribe.api;
  const s0 = a2.mic_test_start, s1 = a2.mic_test_stop;
  a2.mic_test_start = async (d) => { await sleep(60); open = 1; return s0(d); };
  a2.mic_test_stop = async () => { open = 0; return s1(); };
  doc.querySelector('.nav-item[data-page="ajustes"]').click(); await sleep(150);
  const b = doc.querySelector("#mic-test");
  b.click(); b.click(); await sleep(250);          // double click: start then stop
  check(open === 0 && b.textContent === "Test", "double click leaves no mic open");
  b.click(); await sleep(10);
  doc.querySelector('.nav-item[data-page="historial"]').click(); await sleep(300);  // leave mid-start
  check(open === 0, "leaving during a start leaves no mic open");
}
{ // reuniones: list, live, done, drop, deep link
  const { window, doc, errors } = await load("page=reuniones");
  check(!doc.querySelector("#page-reuniones").hidden, "reuniones visible");
  check(doc.querySelectorAll(".r-row").length === 5, "list shows 5 sessions");
  check(doc.querySelector(".r-row .r-chip").textContent === "Recording", "first row is the recording one");
  check([...doc.querySelectorAll(".r-chip")].some((c) => c.textContent === "Transcribing 42 %"), "job shows its percent");
  check(!doc.querySelector("#r-now").hidden && doc.querySelector("#r-start").disabled, "banner while recording, start disabled");
  { // a meeting that is saving leaves Record meeting on: the next call starts, the save finishes after
    const api = window.__ecoscribe.api, ls = api.list_sessions;
    api.list_sessions = async (q, tag) => { const out = await ls(q, tag);
      return { ...out, state: { ...out.state, meeting: { name: "2026-10-05_1400_retro", app: "chrome", lang: "sv", started: "2026-10-05T14:00:00", status: "stopping" } } }; };
    await sleep(1300);
    check(doc.querySelector("#r-now-title").textContent === "Saving the meeting" && !doc.querySelector("#r-start").disabled,
      "saving banner, Record meeting stays on");
    const later = doc.querySelector("#r-now-stop");
    check(!later.hidden && later.textContent === "Finish later", "saving banner offers Finish later");
    later.click(); await sleep(100);
    check(window.__savedLater === 1 && doc.querySelector("#toast").textContent.includes("when the PC is idle"),
      "Finish later puts the save off and says when it runs");
    api.list_sessions = ls; await sleep(1300);
    check(doc.querySelector("#r-start").disabled && doc.querySelector("#r-now-stop").textContent === "Stop",
      "recording again: start disabled, the button stops");
  }
  check(doc.querySelector("#r-lang").options.length === 2 && doc.querySelector("#r-lang").value === "en", "meeting languages: only the user's English, and Detect (dictado-607)");
  const s = doc.querySelector("#r-search");
  s.value = "planering"; s.dispatchEvent(new window.Event("input")); await sleep(250);
  check(doc.querySelectorAll(".r-row").length === 1, "search filters sessions");
  s.value = ""; s.dispatchEvent(new window.Event("input")); await sleep(250);
  doc.querySelector(".r-row").click(); await sleep(150);
  check(!doc.querySelector("#r-detail-view").hidden && doc.querySelector("#r-list-view").hidden, "one click opens the session");
  check(!doc.querySelector("#r-d-live-actions").hidden && doc.querySelector("#r-d-stop").textContent === "Stop", "Stop visible while recording");
  const sel = doc.querySelector("#r-d-lang");
  check(sel.value === "sv" && sel.options.length === 3, "live view shows the meeting language, even one outside the user's list");
  sel.value = "en"; sel.dispatchEvent(new window.Event("change")); await sleep(100);
  check(window.__lang === "en" && doc.querySelector("#toast").textContent.includes("English"), "switching the language mid-meeting");
  const first = doc.querySelectorAll(".r-seg").length;
  const firstNode = doc.querySelector(".r-seg");
  await sleep(1150);
  check(doc.querySelectorAll(".r-seg").length > first && doc.querySelector(".r-seg") === firstNode, "live poll appends without re-rendering old lines");
  { // t0u.19: reading back while it records must not yank the list to the bottom
    const list = doc.querySelector("#r-segs");
    Object.defineProperty(list, "scrollHeight", { configurable: true, get: () => 2000 });
    Object.defineProperty(list, "clientHeight", { configurable: true, get: () => 400 });
    list.scrollTop = 300;  // scrolled up
    const n = doc.querySelectorAll(".r-seg").length;
    await sleep(1150);
    check(doc.querySelectorAll(".r-seg").length > n && list.scrollTop === 300, "scrolled up: a new live line keeps the scroll");
    check(!doc.querySelector("#r-jump").hidden, "scrolled up: 'Jump to latest' shows");
    doc.querySelector("#r-jump").click();
    check(list.scrollTop === 2000 && doc.querySelector("#r-jump").hidden, "'Jump to latest' goes to the bottom and hides");
  }
  doc.querySelector("#r-back").click(); await sleep(150);
  check(!doc.querySelector("#r-list-view").hidden, "back to the list");
  [...doc.querySelectorAll(".r-row")].find((li) => li.dataset.name === "2026-10-05_0915_planering").click(); await sleep(150);
  check(!doc.querySelector("#r-d-done-actions").hidden && doc.querySelectorAll(".r-seg").length === 4, "done session: transcript + actions");
  check(doc.querySelector('.r-who[data-who="Others"]') !== null, "speaker labels shown");
  check(doc.querySelector("#r-copy-summary")?.textContent.startsWith("Copy a summary prompt"), "done session offers a summary prompt (in the Copy menu)");
  check(doc.querySelectorAll("#r-d-done-actions > .btn, #r-d-done-actions > details").length === 3, "three actions: Copy ▾, Share ▾, ··· (dictado-6oe.4, dictado-pnuy)");
  check(doc.querySelectorAll("#r-list .r-day").length >= 1, "the list is grouped by day");
  { // t0u.22: several remote speakers, named and renamed
    doc.querySelector("#r-back").click(); await sleep(150);
    [...doc.querySelectorAll(".r-row")].find((li) => li.dataset.name === "2026-10-04_1600_kund").click(); await sleep(150);
    const whos = () => [...doc.querySelectorAll(".r-who")].map((w) => w.textContent);
    check(JSON.stringify(whos()) === JSON.stringify(["Me", "Speaker 1", "Ana", "Speaker 3", "Me"]), "speakers shown, a named one by its name: " + whos());
    const w = [...doc.querySelectorAll(".r-who-edit")].find((x) => x.dataset.label === "Speaker 1");
    w.click();
    const inp = w.querySelector("input");
    check(inp && inp.value === "Speaker 1", "click a label: an input with the current name");
    inp.value = "Leo"; inp.dispatchEvent(new window.KeyboardEvent("keydown", { key: "Enter" })); await sleep(50);
    check(window.__renamed?.[0] === "Speaker 1" && window.__renamed?.[1] === "Leo" && whos()[1] === "Leo", "Enter saves and relabels");
  }
  const drop = new window.Event("drop", { bubbles: true, cancelable: true });
  drop.dataTransfer = { files: [{ name: "pod.mp3", path: "C:\\x\\pod.mp3" }], types: ["Files"] };
  doc.dispatchEvent(drop); await sleep(100);
  check(JSON.stringify(window.__imported) === JSON.stringify(["C:\\x\\pod.mp3"]), "drop imports the file paths");
  check(errors.length === 0, "no JS errors on reuniones: " + errors.join("; "));
  const deep = await load("page=reuniones/2026-10-04_1600_kund");
  await sleep(150);
  check(!deep.doc.querySelector("#r-detail-view").hidden && deep.doc.querySelector("#r-d-title").value === "Client call", "deep link opens a session");
}
{ // dictado-4vms: tags. Chips above the list filter in one click, with the search box; the meeting's page edits them
  const { window, doc, errors } = await load("page=reuniones");
  const chips = () => [...doc.querySelectorAll("#r-tags .r-tag")];
  const label = (c) => c.childNodes[0].textContent;
  const rows = () => [...doc.querySelectorAll(".r-row")].map((li) => li.dataset.name);
  check(!doc.querySelector("#r-tags").hidden && JSON.stringify(chips().map(label)) === JSON.stringify(["All", "Customer A", "Weekly ops", "Hiring"]),
    "tag chips: All, then by count and name: " + chips().map(label));
  check(chips()[1].querySelector("b").textContent === "2" && chips()[0].getAttribute("aria-pressed") === "true", "each chip counts its meetings; All starts active");
  check([...doc.querySelectorAll('.r-row[data-name="2026-10-05_0915_planering"] .badge-tag')].map((b) => b.textContent).join() === "Weekly ops,Hiring",
    "a row shows its tags as badges");
  chips()[2].click(); await sleep(150);
  check(JSON.stringify(rows()) === JSON.stringify(["2026-10-05_1400_retro", "2026-10-05_0915_planering"]) && chips()[2].getAttribute("aria-pressed") === "true"
    && chips()[0].getAttribute("aria-pressed") === "false", "one click on Weekly ops: only its meetings, the chip lit");
  const s = doc.querySelector("#r-search");
  s.value = "retro"; s.dispatchEvent(new window.Event("input")); await sleep(250);
  check(JSON.stringify(rows()) === JSON.stringify(["2026-10-05_1400_retro"]), "the tag and the search box filter together");
  s.value = ""; s.dispatchEvent(new window.Event("input")); await sleep(250);
  chips()[2].click(); await sleep(150);
  check(rows().length === 5 && chips()[0].getAttribute("aria-pressed") === "true", "a second click on the lit chip shows all again");
  s.value = "customer"; s.dispatchEvent(new window.Event("input")); await sleep(250);
  check(JSON.stringify(rows()) === JSON.stringify(["2026-10-04_1600_kund", "2026-10-03_1000_fallo"]), "the search box finds a tag");
  s.value = ""; s.dispatchEvent(new window.Event("input")); await sleep(250);
  [...doc.querySelectorAll(".r-row")].find((li) => li.dataset.name === "2026-10-04_1600_kund").click(); await sleep(200);
  const mine = () => [...doc.querySelectorAll("#r-d-taglist .r-d-tag")].map((c) => c.firstChild.textContent);
  check(JSON.stringify(mine()) === JSON.stringify(["Customer A"]), "the meeting's page shows its tags");
  const known = [...doc.querySelectorAll("#r-tag-known option")].map((o) => o.value);
  check(JSON.stringify(known) === JSON.stringify(["Weekly ops", "Hiring"]), "Add tag suggests the tags in use it doesn't have: " + known);
  const add = doc.querySelector("#r-tag-add");
  add.value = "  weekly   OPS "; add.dispatchEvent(new window.KeyboardEvent("keydown", { key: "Enter", bubbles: true })); await sleep(100);
  check(JSON.stringify(mine()) === JSON.stringify(["Customer A", "Weekly ops"]) && add.value === "", "Enter adds a tag, in the spelling another meeting has");
  doc.querySelector('#r-d-taglist .vc-x[aria-label="Remove the tag Customer A"]').click(); await sleep(100);
  check(JSON.stringify(window.__tags) === JSON.stringify(["Weekly ops"]) && JSON.stringify(mine()) === JSON.stringify(["Weekly ops"]), "× removes a tag");
  doc.querySelector("#r-back").click(); await sleep(150);
  check(chips().find((c) => label(c) === "Weekly ops")?.querySelector("b").textContent === "3", "back on the list the chips count again");
  check(errors.length === 0, "no JS errors with tags: " + errors.join("; "));
  const none = await load("page=reuniones&tags=0");
  check(none.doc.querySelector("#r-tags").hidden, "no meeting has a tag: no chip row");
}
{ // dictado-fnnr: auto tags. A tag added to a calendar meeting offers the series; a customer tag is suggested from the guests' domain
  const { window, doc, errors } = await load("page=reuniones/2026-10-04_1600_kund&tags=0&autotags=on");
  await sleep(300);
  const offer = doc.querySelector("#r-tag-offer"), sug = doc.querySelector("#r-tag-suggest");
  const mine = () => [...doc.querySelectorAll("#r-d-taglist .r-d-tag")].map((c) => c.firstChild.textContent);
  check(offer.hidden, "no offer before a tag is added");
  check(!sug.hidden && doc.querySelector("#r-tag-suggest-add").textContent === "+ Add Customer A", "the guests' company is suggested as a dashed chip: + Add Customer A");
  const add = doc.querySelector("#r-tag-add");
  add.value = "Renewal"; add.dispatchEvent(new window.KeyboardEvent("keydown", { key: "Enter", bubbles: true })); await sleep(100);
  check(!offer.hidden && doc.querySelector("#r-tag-offer-text").textContent === "Tag every “Customer A weekly” meeting with Renewal? Also tags the earlier one.",
    "adding a tag offers the series, with how many earlier ones: " + doc.querySelector("#r-tag-offer-text").textContent);
  doc.querySelector("#r-tag-offer-no").click(); await sleep(100);
  check(offer.hidden && JSON.stringify(window.__atDismissed) === JSON.stringify(["title|customer a weekly|renewal"]), "No hides it and remembers it for that tag and title");
  doc.querySelector('#r-d-taglist .vc-x[aria-label="Remove the tag Renewal"]').click(); await sleep(100);
  add.value = "Renewal"; add.dispatchEvent(new window.KeyboardEvent("keydown", { key: "Enter", bubbles: true })); await sleep(100);
  check(offer.hidden, "after No, the same tag on the same series isn't offered again");
  add.value = "Roadmap"; add.dispatchEvent(new window.KeyboardEvent("keydown", { key: "Enter", bubbles: true })); await sleep(100);
  check(!offer.hidden && /with Roadmap\?/.test(offer.textContent), "another tag is offered");
  doc.querySelector('#r-d-taglist .vc-x[aria-label="Remove the tag Roadmap"]').click(); await sleep(100);
  check(offer.hidden, "removing the offered tag hides the offer");
  add.value = "Roadmap"; add.dispatchEvent(new window.KeyboardEvent("keydown", { key: "Enter", bubbles: true })); await sleep(100);
  doc.querySelector("#r-tag-offer-yes").click(); await sleep(150);
  const rule = (window.__atRules || [])[0];
  check(offer.hidden && rule?.kind === "title" && rule.match === "customer a weekly" && rule.tag === "Roadmap", "Yes makes a title rule");
  check(/Tagged 1 earlier meeting too/.test(doc.querySelector("#toast").textContent), "and says how many earlier meetings it tagged: " + doc.querySelector("#toast").textContent);
  doc.querySelector("#r-tag-suggest-add").click(); await sleep(150);
  check(sug.hidden && JSON.stringify(mine()) === JSON.stringify(["Renewal", "Roadmap", "Customer A"]) && window.__atRules[1]?.match === "customer-a.example",
    "clicking the suggestion adds the tag and makes a domain rule: " + mine());
  check(/Added Customer A here and to 1 other meeting with people from customer-a.example/.test(doc.querySelector("#toast").textContent), "and says where else it went");
  doc.querySelector("#r-back").click(); await sleep(200);
  const badges = [...doc.querySelectorAll('.r-row[data-name="2026-10-03_1000_fallo"] .badge-tag')].map((b) => b.textContent);
  check(JSON.stringify(badges) === JSON.stringify(["Roadmap", "Customer A"]), "the earlier meeting of the series got both: " + badges);
  check(errors.length === 0, "no JS errors with auto tags: " + errors.join("; "));
  const x = await load("page=reuniones/2026-10-04_1600_kund&tags=0&autotags=on");
  await sleep(300);
  x.doc.querySelector("#r-tag-suggest-x").click(); await sleep(1300);
  check(x.doc.querySelector("#r-tag-suggest").hidden && JSON.stringify(x.window.__atDismissed) === JSON.stringify(["domain|customer-a.example"]),
    "× dismisses the suggestion for that domain, and the next poll keeps it hidden");
  const own = await load("page=reuniones/2026-10-05_0915_planering&tags=0&autotags=on");
  await sleep(300);
  check(own.doc.querySelector("#r-tag-suggest").hidden, "only the user's own company in the call: no suggestion");
  const shot = await load("page=reuniones/2026-10-04_1600_kund&tags=0&autotags=on&offer=1");
  await sleep(700);
  check(!shot.doc.querySelector("#r-tag-offer").hidden && shot.doc.querySelector("#r-tag-suggest").hidden, "?offer=1 shows the offer (the screenshot)");
}
{ // dictado-fnnr: Settings > Meetings > Auto tags lists the rules, each with ×
  const { window, doc, errors } = await load("page=ajustes&sec=meetings&autotags=1");
  await sleep(200);
  const rows = () => [...doc.querySelectorAll("#at-rows .at-row .row-label")].map((l) => l.textContent);
  check(JSON.stringify(rows()) === JSON.stringify(["“Weekly ops” meetings→Weekly ops", "People from customer-a.example→Customer A"]) && doc.querySelector("#at-empty").hidden
    && !doc.querySelector("#at-note").hidden, "two rules, one row each: " + rows());
  doc.querySelector('#at-rows .vc-x[aria-label^="Remove the rule: People from customer-a.example"]').click(); await sleep(150);
  check(JSON.stringify(rows()) === JSON.stringify(["“Weekly ops” meetings→Weekly ops"]) && /tags it added stay/.test(doc.querySelector("#toast").textContent), "× removes a rule");
  doc.querySelector("#at-rows .vc-x").click(); await sleep(150);
  check(rows().length === 0 && !doc.querySelector("#at-empty").hidden && doc.querySelector("#at-note").hidden, "no rules: one line says how they're made");
  check(doc.querySelector("#savebar").hidden, "removing a rule needs no Save");
  check(errors.length === 0, "no JS errors in Auto tags: " + errors.join("; "));
}
{ // dictado-ng5i.1: auto tags are opt-in. Off by default: the card is one line plus the switch, and no rule runs
  const { window, doc, errors } = await load("page=ajustes&sec=meetings");
  await sleep(200);
  const sw = doc.querySelector("#f-auto-tags"), card = doc.querySelector("#autotags");
  const shown = (sel) => { const el = doc.querySelector(sel); return !!el && !el.closest("[hidden]"); };
  check(sw && sw.checked === false && sw.closest("#at-head"), "Auto tags: a switch on the card's title row, off by default");
  check(shown("#at-off-text") && /^Off\./.test(doc.querySelector("#at-off-text").textContent) && !shown("#at-on-text")
    && !shown("#at-empty") && !shown("#at-note") && !shown("#at-paused") && doc.querySelectorAll("#at-rows .at-row").length === 0,
    "off with no rules: one short line, no explanation, no empty text, no note");
  sw.click(); await sleep(50);
  check(sw.checked && shown("#at-on-text") && !shown("#at-off-text") && shown("#at-empty") && card.classList.contains("at-on"),
    "flipping it on shows today's card at once, without a reload");
  check(!doc.querySelector("#savebar").hidden, "and shows the save bar");
  let sent = null;
  const api = window.__ecoscribe.api, orig = api.save_settings;
  api.save_settings = async (x) => { sent = x; return orig(x); };
  doc.querySelector("#save").click(); await sleep(150);
  check(sent && sent.auto_tags === true && Object.keys(sent).length === 1, "Save sends the switch: " + JSON.stringify(sent));
  check(doc.querySelector("#toast").textContent === "Saved.", "it needs no restart: " + doc.querySelector("#toast").textContent);
  const back = await load("page=ajustes&sec=meetings&autotags=on");
  await sleep(200);
  check(back.doc.querySelector("#f-auto-tags").checked && !back.doc.querySelector("#at-on-text").closest("[hidden]"), "?autotags=on: switched on, no rules");
  check(errors.length === 0, "no JS errors with the auto tags switch: " + errors.join("; "));
}
{ // dictado-ng5i.1: off with rules made earlier: listed greyed under a paused line, × still removes one
  const { window, doc, errors } = await load("page=ajustes&sec=meetings&autotags=paused");
  await sleep(200);
  const rows = () => [...doc.querySelectorAll("#at-rows .at-row")];
  const shown = (sel) => { const el = doc.querySelector(sel); return !!el && !el.closest("[hidden]"); };
  check(!doc.querySelector("#f-auto-tags").checked && rows().length === 2 && doc.querySelector("#autotags").classList.contains("at-paused-rules"),
    "the two rules stay listed while off, greyed");
  check(shown("#at-paused") && /Paused while auto tags are off\. Your rules and tags are kept\./.test(doc.querySelector("#at-paused").textContent)
    && !shown("#at-note") && !shown("#at-empty") && !shown("#at-on-text"), "with one muted line saying they are paused and kept");
  rows()[1].querySelector(".vc-x").click(); await sleep(150);
  check(rows().length === 1 && /tags it added stay/.test(doc.querySelector("#toast").textContent), "× still removes a paused rule");
  rows()[0].querySelector(".vc-x").click(); await sleep(150);
  check(rows().length === 0 && !shown("#at-paused") && !doc.querySelector("#autotags").classList.contains("at-paused-rules"), "the last one gone: back to one line");
  check(errors.length === 0, "no JS errors with paused rules: " + errors.join("; "));
}
{ // dictado-ng5i.1: a meeting page while auto tags are off: no dashed suggestion, no offer after adding a tag; manual tags work
  const { window, doc, errors } = await load("page=reuniones/2026-10-04_1600_kund&tags=0");
  await sleep(300);
  const mine = () => [...doc.querySelectorAll("#r-d-taglist .r-d-tag")].map((c) => c.firstChild.textContent);
  check(doc.querySelector("#r-tag-suggest").hidden, "off: no + Add Customer A chip");
  const add = doc.querySelector("#r-tag-add");
  add.value = "Renewal"; add.dispatchEvent(new window.KeyboardEvent("keydown", { key: "Enter", bubbles: true })); await sleep(100);
  check(doc.querySelector("#r-tag-offer").hidden && JSON.stringify(mine()) === JSON.stringify(["Renewal"]), "off: the tag is added by hand, no series offer");
  doc.querySelector('#r-d-taglist .vc-x[aria-label="Remove the tag Renewal"]').click(); await sleep(100);
  check(mine().length === 0, "off: removing a tag by hand works");
  await sleep(1200);
  check(doc.querySelector("#r-tag-suggest").hidden, "off: the next poll shows no suggestion either");
  const shot = await load("page=reuniones/2026-10-04_1600_kund&tags=0&offer=1");
  await sleep(700);
  check(shot.doc.querySelector("#r-tag-offer").hidden && shot.doc.querySelector("#r-tag-suggest").hidden, "off with ?offer=1: no offer line (the screenshot)");
  check(errors.length === 0, "no JS errors on a meeting with auto tags off: " + errors.join("; "));
}
{ // dictado-ng5i.2: tag a meeting straight from the Meetings list. Each row has + Tag; Enter saves, Escape or leaving closes
  const { window, doc, errors } = await load("page=reuniones");
  const api = window.__ecoscribe.api;
  const row = (n) => doc.querySelector(`.r-row[data-name="${n}"]`);
  const chips = () => [...doc.querySelectorAll("#r-tags .r-tag")];
  const label = (c) => c.childNodes[0].textContent;
  const count = (t) => chips().find((c) => label(c) === t)?.querySelector("b").textContent ?? "none";
  const badges = (n) => [...(row(n)?.querySelectorAll(".badge-tag") || [])].map((b) => b.textContent);
  const opts = () => [...doc.querySelectorAll("#r-row-tag-known option")].map((o) => o.value);
  const input = () => doc.querySelector(".r-row-tag-input");
  const inputs = () => doc.querySelectorAll(".r-row-tag-input").length;
  const key = (el, k) => el?.dispatchEvent(new window.KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true }));
  const type = (el, v) => { if (!el) return; el.value = v; el.setSelectionRange(v.length, v.length); el.dispatchEvent(new window.Event("input", { bubbles: true })); };
  const open = (n) => row(n)?.querySelector(".r-row-tag-add")?.click();
  const closed = () => doc.querySelector("#r-detail-view").hidden;
  const KUND = "2026-10-04_1600_kund", PLAN = "2026-10-05_0915_planering";
  const items = (await api.list_sessions("", "")).items;
  const lacking = items.filter((x) => { const b = row(x.name)?.querySelector(".r-row-tag-add");
    return !(b && b.tagName === "BUTTON" && b.type === "button" && b.tabIndex >= 0 && !b.disabled && b.textContent === "+ Tag"
      && b.getAttribute("aria-label") === `Add a tag to ${x.title}`); }).map((x) => x.name);
  check(items.length === 5 && lacking.length === 0, `every row has a + Tag button (aria-label "Add a tag to <title>"), statuses ${items.map((x) => x.status).join(", ")}; missing on: ${lacking}`);
  open(KUND); await sleep(50);
  check(closed() && input() && doc.activeElement === input() && row(KUND).contains(input()) && !row(KUND).querySelector(".r-row-tag-add"),
    "clicking + Tag on Client call opens a focused input on that row, the meeting stays closed");
  check(input()?.maxLength === 40 && input()?.placeholder === "Tag" && input()?.getAttribute("list") === "r-row-tag-known"
    && input()?.getAttribute("aria-label") === "Add a tag to Client call", "the input: placeholder Tag, 40 characters at most, the row's suggestions");
  check(JSON.stringify(opts()) === JSON.stringify(["Weekly ops", "Hiring"]), "it suggests the tags in use the row lacks, as the meeting page does: " + opts());
  open(PLAN); await sleep(50);
  check(inputs() === 1 && row(PLAN).contains(input()) && row(KUND).querySelector(".r-row-tag-add") && JSON.stringify(opts()) === JSON.stringify(["Customer A"]),
    "opening a second row closes the first: one input, on Planering vecka 41, suggesting " + opts());
  const before = count("Customer A");
  type(input(), "customer a"); key(input(), "Enter"); await sleep(150);
  check(JSON.stringify(window.__tags) === JSON.stringify(["Weekly ops", "Hiring", "Customer A"]),
    "Planering vecka 41, typed 'customer a': saved in another meeting's spelling: " + JSON.stringify(window.__tags));
  check(inputs() === 0 && badges(PLAN).at(-1) === "Customer A" && closed(),
    "Enter closes the input, the row shows the Customer A badge at once, the meeting stays closed: " + badges(PLAN));
  check(before === "2" && count("Customer A") === "3", `the Customer A chip counts it at once: ${before} -> ${count("Customer A")}`);
  check(doc.activeElement === row(PLAN), "after Enter the keyboard stays on the row just tagged");
  chips().find((c) => label(c) === "Customer A").click(); await sleep(150);
  const hBefore = count("Hiring");
  open(KUND); await sleep(50); type(input(), "hiring"); key(input(), "Enter"); await sleep(150);
  check(row(KUND) && badges(KUND).at(-1) === "Hiring" && count("Hiring") === "2" && hBefore === "1" && closed() && inputs() === 0,
    `with the Customer A chip picked: Client call, typed 'hiring': row stays, badge Hiring, Hiring chip ${hBefore} -> ${count("Hiring")}`);
  chips()[0].click(); await sleep(150);
  const s = doc.querySelector("#r-search");
  s.value = "client"; s.dispatchEvent(new window.Event("input")); await sleep(250);
  const wBefore = count("Weekly ops");
  open(KUND); await sleep(50); type(input(), "weekly OPS"); key(input(), "Enter"); await sleep(150);
  check(row(KUND) && badges(KUND).at(-1) === "Weekly ops" && wBefore === "2" && count("Weekly ops") === "3" && closed(),
    `with 'client' in the search box: Client call, typed 'weekly OPS': row stays, badge Weekly ops, chip ${wBefore} -> ${count("Weekly ops")}`);
  open(KUND); await sleep(50);
  let el = input(); type(el, "abc"); await sleep(1300);
  check(el && input() === el && el.value === "abc" && doc.activeElement === el && el.selectionStart === 3 && row(KUND)?.contains(el),
    "with text in the search box, the open input survives the 1-second repaint: text, focus and caret kept");
  key(el, "Escape"); await sleep(50);
  s.value = ""; s.dispatchEvent(new window.Event("input")); await sleep(250);
  open(PLAN); await sleep(50);
  el = input(); type(el, "abc"); await sleep(1300);
  check(el && input() === el && el.value === "abc" && doc.activeElement === el && el.selectionStart === 3 && row(PLAN)?.contains(el),
    "the open input survives the 1-second repaint: text, focus and caret kept");
  let saved = JSON.stringify(window.__tags);
  row("2026-10-05_1130_podcast").dataset.mark = "1";
  key(el, "Escape"); await sleep(50);
  check(el && inputs() === 0 && JSON.stringify(window.__tags) === saved && row(PLAN).querySelector(".r-row-tag-add") && closed(), "Escape closes it and saves nothing");
  await sleep(1300);
  check(!doc.querySelector(".r-row[data-mark]") && row("2026-10-05_1130_podcast"), "once closed, the list repaints every second again (a marked row was rebuilt)");
  open(PLAN); await sleep(50); type(input(), "Draft"); let was = !!input(); input()?.blur(); await sleep(50);
  check(was && inputs() === 0 && JSON.stringify(window.__tags) === saved && !badges(PLAN).includes("Draft"), "leaving the input with text typed closes it and saves nothing");
  open(PLAN); await sleep(50); was = !!input(); input()?.blur(); await sleep(50);
  check(was && inputs() === 0 && JSON.stringify(window.__tags) === saved, "leaving the empty input closes it and saves nothing");
  const orig = api.set_tags;
  api.set_tags = async () => ({ ok: false, error: "x" });
  open(PLAN); await sleep(50); type(input(), "Boom"); key(input(), "Enter"); await sleep(150);
  check(doc.querySelector("#toast").textContent === "x" && !doc.querySelector("#toast").hidden && input()?.value === "Boom" && row(PLAN).contains(input()),
    "a failed save shows the error in a toast and keeps the input open with the text");
  api.set_tags = orig;
  key(input(), "Escape"); await sleep(50);
  row(KUND).click(); await sleep(250);
  const mine = [...doc.querySelectorAll("#r-d-taglist .r-d-tag")].map((c) => c.firstChild.textContent);
  check(!closed() && JSON.stringify(mine) === JSON.stringify(["Customer A", "Hiring", "Weekly ops"]), "the meeting's page shows the tags saved from the list: " + mine);
  check(errors.length === 0, "no JS errors tagging from the list: " + errors.join("; "));
  const ten = await load("page=reuniones"), TEN = ["Weekly ops", "Hiring", "T3", "T4", "T5", "T6", "T7", "T8", "T9", "T10"];
  await ten.window.__ecoscribe.api.set_tags(PLAN, TEN); await sleep(1300);
  const tenRow = ten.doc.querySelector(`.r-row[data-name="${PLAN}"]`);
  check(tenRow.querySelectorAll(".badge-tag").length === 10 && !tenRow.querySelector(".r-row-tag-add") && ten.doc.querySelectorAll(".r-row .r-row-tag-add").length === 4,
    "a row with 10 tags (Planering vecka 41, made with set_tags) has no + Tag; the other 4 rows keep theirs");
  for (const q of ["page=reuniones&tags=0", "page=reuniones&tags=0&autotags=on"]) {
    const x = await load(q), xr = (n) => x.doc.querySelector(`.r-row[data-name="${n}"]`);
    const xo = () => [...x.doc.querySelectorAll("#r-row-tag-known option")].map((o) => o.value);
    check(x.doc.querySelector("#r-tags").hidden, `${q}: no tag yet, no chip row`);
    xr(KUND).querySelector(".r-row-tag-add")?.click(); await sleep(50);
    check(x.doc.querySelector(".r-row-tag-input") && xo().length === 0, `${q}: Client call's input suggests nothing (no tag in use, no domain suggestion): ${xo()}`);
    const xi = x.doc.querySelector(".r-row-tag-input");
    if (xi) xi.value = "Renewal"; xi?.dispatchEvent(new x.window.KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true })); await sleep(150);
    const xc = [...x.doc.querySelectorAll("#r-tags .r-tag")];
    check(!x.doc.querySelector("#r-tags").hidden && JSON.stringify(xc.map((c) => c.childNodes[0].textContent)) === JSON.stringify(["All", "Renewal"])
      && xc[1].querySelector("b").textContent === "1" && JSON.stringify([...xr(KUND).querySelectorAll(".badge-tag")].map((b) => b.textContent)) === '["Renewal"]',
      `${q}: the first tag saved from a row shows the chip row at once: All, Renewal 1`);
    check(xi && x.doc.querySelector("#r-tag-offer").hidden && !x.doc.querySelector('#r-list [class*="suggest"], #r-list .r-tag-offer')
      && ![...x.doc.querySelectorAll("#r-list *")].some((e) => /^\+ Add /.test(e.textContent) || /Tag every/.test(e.textContent)),
      `${q}: no series offer and no dashed suggestion on the list`);
    xr(PLAN).querySelector(".r-row-tag-add")?.click(); await sleep(50);
    check(JSON.stringify(xo()) === '["Renewal"]', `${q}: another row suggests only the tag in use, never Customer A: ${xo()}`);
    check(x.errors.length === 0, `${q}: no JS errors: ` + x.errors.join("; "));
  }
  const shot = await load("page=reuniones&rowtag=2026-10-04_1600_kund");
  await sleep(1500);
  const si = shot.doc.querySelector(".r-row-tag-input"), above = shot.doc.querySelector(`.r-row[data-name="${PLAN}"]`);
  check(si && si.closest(".r-row")?.dataset.name === KUND && si.value === "Renewal" && shot.doc.activeElement === si
    && above.classList.contains("shot-hover") && above.querySelector(".r-row-tag-add") && shot.errors.length === 0,
    "?rowtag= opens that row's tag box with text and shows + Tag on the row above (the screenshot)");
}
{ // t0u.30: notes during a call, kept while the live view polls
  const { window, doc } = await load("page=reuniones/2026-10-05_1400_retro");
  await sleep(200);
  const box = doc.querySelector("#r-notes-text");
  check(box && box.value.startsWith("- Is the export date firm?"), "live session shows its saved notes");
  box.value += "\n- budget"; box.dispatchEvent(new window.Event("input", { bubbles: true }));
  await sleep(900);
  check(window.__notes?.["2026-10-05_1400_retro"]?.endsWith("- budget") && doc.querySelector("#r-notes-state").textContent === "Saved.", "typing saves the notes");
  check(box.value.endsWith("- budget"), "a live poll doesn't overwrite the notes");
}
{ // dictado-e3mn: a transcription that waits for the graphics card says so; any other queued one waits its turn
  const { window, doc, errors } = await load("page=reuniones");
  const api = window.__ecoscribe.api, orig = api.get_session;
  const queued = (waits) => { api.get_session = async (n) => { const out = await orig(n); return { ...out, session: { ...out.session, status: "queued", pct: 0, waits } }; }; };
  queued("gpu");
  await window.__ecoscribe.openSession("2026-10-05_1130_podcast"); await sleep(100);
  check(!doc.querySelector("#r-d-progress").hidden && doc.querySelector("#r-d-progress-text").textContent === "Queued: starts when the graphics card is free.",
    "a transcription waiting for the graphics card says it starts when it is free");
  queued(null);
  await window.__ecoscribe.openSession("2026-10-05_1130_podcast"); await sleep(100);
  check(doc.querySelector("#r-d-progress-text").textContent === "Queued: starts when the previous one finishes." && errors.length === 0,
    "any other queued transcription keeps its line");
}
{ // dictado-7t38: a PC without an NVIDIA card needs the small model; the GPU two start unticked
  const { window, doc } = await load("page=bienvenida&welcome=1&sstep=models&nogpu=1");
  await sleep(200);
  const rows = doc.querySelectorAll("#s-models .s-row");
  const box = (i) => rows[i].querySelector("[data-model]");
  check(rows.length === 3 && rows[0].textContent.includes("For this computer") && rows[0].textContent.includes("Needed on this computer"),
    "no GPU: the small model is listed first, needed on this computer");
  check(box(0).checked && box(0).disabled && !box(1).checked && !box(2).checked, "only the small model is ticked; the GPU models are optional");
  check(doc.querySelector("#s-download").textContent.includes("484 MB"), "download offers only the small model (484 MB)");
  check(doc.querySelector("#s-models-hint").textContent.includes("no NVIDIA graphics card") && rows[1].textContent.includes("Optional"),
    "the hint and tags say the GPU models are optional here");
}
{ // dictado-4w7f.5: Swedish ticked on a PC without a graphics card offers KB-Whisper small, unticked
  const { doc } = await load("page=bienvenida&welcome=1&sstep=models&nogpu=1&langs=en,sv");
  await sleep(200);
  const rows = doc.querySelectorAll("#s-models .s-row");
  const kb = rows[3]?.querySelector("[data-model]");
  check(rows.length === 4 && rows[3].textContent.includes("Swedish on this computer") && rows[3].textContent.includes("Optional")
    && kb && !kb.checked && !kb.disabled, "Swedish on the processor: KB-Whisper small is a fourth, unticked choice");
  check(doc.querySelector("#s-download").textContent.includes("484 MB"), "the download still offers only the small model");
  const hint = doc.querySelector("#s-models-hint").textContent;
  check(hint.includes("Fast and Most accurate are optional") && !hint.includes("other two"), "the hint names the two meeting models");
  const s = await load("page=ajustes&sec=models&nogpu=1&langs=en,sv");
  await sleep(200);
  const row = [...s.doc.querySelectorAll("#m-rows .m-row")].find((r) => r.textContent.includes("Swedish on this computer"));
  check(row && row.querySelector('[data-get="KBLab/kb-whisper-small"]') && row.textContent.includes("can't write English"),
    "Settings > Speech models offers it with a Download button and says it can't write English");
  const en = await load("page=ajustes&sec=models&nogpu=1");
  await sleep(200);
  check(!en.doc.querySelector("#m-rows").textContent.includes("Swedish on this computer"), "without Swedish it isn't offered");
}
{ // dictado-4w7f.5 round 2: Swedish alone with KB-Whisper small downloaded: its row is the one in use
  const { doc } = await load("page=ajustes&sec=models&nogpu=1&langs=sv&kb=ready");
  await sleep(200);
  const rows = [...doc.querySelectorAll("#m-rows .m-row")];
  const kb = rows.find((r) => r.textContent.includes("Swedish on this computer"));
  const std = rows.find((r) => r.textContent.includes("For this computer"));
  check(kb && kb.textContent.includes("In use") && kb.querySelector('[data-del="KBLab/kb-whisper-small"]')
    && std && !std.textContent.includes("In use"), "Swedish alone, KB-Whisper small downloaded: it shows In use, the standard one doesn't");
}
{ // dictado-5d6y: a card too small for the big models gets the same three rows, with its own reason
  const { doc } = await load("page=bienvenida&welcome=1&sstep=models&nogpu=small");
  await sleep(200);
  const rows = doc.querySelectorAll("#s-models .s-row");
  const hint = doc.querySelector("#s-models-hint").textContent;
  check(rows.length === 3 && hint.startsWith("This computer's graphics card has 2 GB") && !hint.includes("no NVIDIA"),
    "small card: the hint names the card's memory, not a missing card");
  check(rows[1].textContent.includes("slow on this computer"), "small card: the GPU rows say slow on this computer");
}
{ // setup (dictado-zpz): every step on Windows, then the summary
  const { window, doc } = await load("page=bienvenida&welcome=1");
  const on = () => doc.querySelector(".sstep.on")?.dataset.step;
  const next = doc.querySelector("#s-next");
  check(!doc.querySelector("#setup").hidden, "setup opens on first run");
  check(on() === "languages", "Windows skips the permissions step");
  check(doc.querySelectorAll("#s-steps li").length === 6, "the side panel lists every step (dictado-6oe.8)");
  check(doc.querySelectorAll("#s-langs .s-lchip").length === 1 && doc.querySelector("#s-langs").textContent.includes("English")
    && !doc.querySelector("#s-langs [data-x]"), "starts with English only, which can't be removed");
  check(doc.querySelector("#s-skip").hidden, "the first run can't be skipped");
  const add = doc.querySelector("#s-lang-more");
  add.value = "sv"; add.dispatchEvent(new window.Event("change")); await sleep(20);
  add.value = "el"; add.dispatchEvent(new window.Event("change")); await sleep(20);
  check(doc.querySelectorAll("#s-langs .s-lchip").length === 3, "Add a language adds chips");
  doc.querySelector('#s-langs [data-x="el"]').click(); await sleep(20);
  check(doc.querySelectorAll("#s-langs .s-lchip").length === 2 && !doc.querySelector("#s-langs").textContent.includes("Greek"), "✕ removes one");
  doc.dispatchEvent(new window.KeyboardEvent("keydown", { key: "Escape" })); await sleep(50);
  check(!doc.querySelector("#setup").hidden, "Esc doesn't skip the first run");
  next.click(); await sleep(150);
  check(on() === "models", "languages -> models");
  const rows = doc.querySelectorAll("#s-models .s-row");
  check(rows.length === 2 && rows[1].textContent.includes("Needed for your languages"), "Swedish makes the accurate model required");
  check(rows[0].textContent.includes("Recommended"), "the other model is recommended");
  check(next.disabled, "can't go on before the required model is there");
  check(doc.querySelector("#s-download").textContent.includes("4.7 GB"), "download offers both models (4.7 GB)");
  doc.querySelector("#s-download").click();
  for (let i = 0; i < 150 && next.disabled; i++) await sleep(100);  // the demo download takes ~4 s: don't race it
  check(!next.disabled && doc.querySelectorAll("#s-models .s-model.ready").length === 2, "both models download, then Continue");
  next.click(); await sleep(250);
  check(on() === "mic" && doc.querySelector("#s-mic").options.length > 1, "mic step lists the mics");
  await sleep(400);
  check(doc.querySelectorAll("#s-bars i.on").length > 0, "mic bars light up");
  next.click(); await sleep(150);
  check(on() === "shortcut" && doc.querySelector("#s-key").textContent === "Right Ctrl", "key step shows the key");
  doc.querySelector('input[name="s-mode"][value="hold"]').click();
  next.click(); await sleep(150);
  check(on() === "try" && doc.querySelector("#s-try-sub").textContent.startsWith("Hold Right Ctrl"), "try step uses the chosen mode");
  const box = doc.querySelector("#s-try-box");
  box.value = "Testing one two three."; box.dispatchEvent(new window.Event("input", { bubbles: true }));
  check(!doc.querySelector("#s-try-ok").hidden, "text in the box says it works");
  next.click(); await sleep(150);
  const sum = doc.querySelector("#s-summary").textContent;
  check(on() === "done" && sum.includes("Swedish") && sum.includes("Hold") && sum.includes("Most accurate"), "summary lists languages, key and models");
  check(next.textContent === "Start using Ecoscribe", "last button");
  next.click(); await sleep(150);
  check(doc.querySelector("#setup").hidden && !doc.querySelector("#page-inicio").hidden, "setup closes to Home");
  doc.querySelector("#setup-again").click(); await sleep(200);
  check(!doc.querySelector("#setup").hidden && on() === "languages", "Run setup again reopens it");
  check(!doc.querySelector("#s-skip").hidden && doc.querySelector("#s-skip").textContent === "Cancel", "a rerun can be cancelled");
  doc.querySelector("#s-skip").click(); await sleep(100);
  check(doc.querySelector("#setup").hidden, "Cancel closes the rerun");
}
{ // setup on the Mac starts with the permissions
  const { window, doc } = await load("page=bienvenida&welcome=1&mac=1");
  check(doc.querySelector(".sstep.on")?.dataset.step === "permissions", "Mac starts with permissions");
  check(doc.querySelectorAll("#s-perms .s-row").length === 3 && doc.querySelector("#s-perms").textContent.includes("✓ On"), "three permissions, granted ones ticked");
  doc.querySelector("#s-perms [data-perm]").click(); await sleep(20);
  check(window.__perm === "accessibility", "Open settings opens that pane");
  check(doc.querySelector("#s-done-sub").textContent.includes("menu bar"), "Mac wording on the last step");
  check(doc.querySelector("#s-skip").hidden, "no skipping on the Mac's first run either");
}
{ // setup on Linux without keyboard access (dictado-dbae.15): one Fix it, the terminal line folded
  const { window, doc } = await load("page=bienvenida&welcome=1&linux=1&access=0");
  check(doc.querySelector(".sstep.on")?.dataset.step === "permissions", "Linux without access starts with keyboard access");
  check(doc.querySelectorAll("#s-perms .s-row").length === 2 && doc.querySelectorAll("#s-perms [data-fix]").length === 1, "two rows, one Fix it");
  check(doc.querySelector("#s-title").textContent.includes("hear the key"), "Linux wording");
  check(!doc.querySelector("#s-diy").hidden && !doc.querySelector("#s-diy").open && doc.querySelector("#s-cmd").textContent.includes("usermod"), "terminal line folded");
  doc.querySelector("#s-perms [data-fix]").click(); await sleep(50);
  check(window.__perm === "keyboard" && doc.querySelector("#s-perms").textContent.includes("Log out"), "Fix it runs the fix, then says to log out and in");
}
{ // setup on Linux with keyboard access skips the step
  const { doc } = await load("page=bienvenida&welcome=1&linux=1");
  check(doc.querySelector(".sstep.on")?.dataset.step === "languages", "Linux with access starts with languages");
}
{ // Home tips (dictado-3vj): one that applies, x hides it for good
  const { window, doc } = await load("page=inicio");
  await sleep(200);
  const box = doc.querySelector("#home-tip"), first = box.dataset.tip;
  check(!box.hidden && first && doc.querySelector("#home-tip-text").textContent.startsWith("Tip"), "a tip shows: " + first);
  check(first !== "snippets", "a tip already acted on is skipped (snippets are set up in the demo)" );
  box.querySelector("#home-tip-x").click(); await sleep(100);
  check(box.hidden || box.dataset.tip !== first, "x hides that tip");
  let saved = null; try { saved = window.localStorage.getItem("ecoscribe.tips.hidden"); } catch { /* no storage on file:// in jsdom */ }
  check(saved === null || JSON.parse(saved).includes(first), "and remembers it where storage works");
}
{ // History > Retry (dictado-a2r)
  const { window, doc } = await load("page=historial");
  await sleep(200);
  const items = [...doc.querySelectorAll("#history .h-item")].filter((li) => !li.classList.contains("h-meeting"));
  check(items[0].querySelector(".h-retry") && !items[2].querySelector(".h-retry"), "Retry only where the audio is kept");
  items[0].querySelector(".h-retry button").click(); await sleep(150);
  const opts = [...items[0].querySelectorAll(".h-menu-item")].map((b) => b.textContent);
  check(opts[0] === "Again, detect the language" && opts.includes("Again, in English"), "the menu offers detect + each language");
  items[0].querySelectorAll(".h-menu-item")[0].click(); await sleep(150);
  check(items[0].querySelector(".h-text").textContent.startsWith("Could you"), "the new text replaces the old one");
  check(!doc.querySelector("#toast").hidden && doc.querySelector("#toast").textContent.includes("copied"), "says it's copied");
}
{ // a dictation the engine failed on: its recording waits for Retry (dictado-las5)
  const { window, doc } = await load("page=historial&failed=1");
  await sleep(200);
  const first = () => [...doc.querySelectorAll("#history .h-item")].filter((li) => !li.classList.contains("h-meeting"))[0];
  const btns = () => [...first().querySelectorAll(".h-btns > button, .h-retry > button")].map((b) => b.textContent);
  check(first().querySelector(".h-text").textContent.includes("press Retry"), "it says the recording is kept");
  check(btns().join() === "Retry ▾,Delete" && !first().querySelector(".h-tag-dark"), "only Retry and Delete: there is no text to copy, fix or paste");
  first().querySelector(".h-retry button").click(); await sleep(150);
  first().querySelectorAll(".h-menu-item")[0].click(); await sleep(250);
  check(first().querySelector(".h-text").textContent.startsWith("The meeting room") && btns().join() === "Retry ▾,Copy,Edit,Delete", "after Retry it is a line like the others");
}
{ // ...and Home never shows it: there is no text to copy
  const { doc } = await load("failed=1");
  await sleep(200);
  check([...doc.querySelectorAll("#recent-list .last-text")].every((p) => p.textContent.trim()), "no empty line under the latest dictations");
}
{ // History > Delete with Undo (dictado-vfo)
  const { window, doc } = await load("page=historial&undo_ms=200");
  await sleep(200);
  const dicts = () => [...doc.querySelectorAll("#history .h-item")].filter((li) => !li.classList.contains("h-meeting"));
  const before = dicts().length, first = dicts()[0];
  first.querySelector(".h-del").click(); await sleep(30);
  check(first.hidden && doc.querySelector("#toast .toast-btn").textContent === "Undo", "Delete hides the row and offers Undo");
  doc.querySelector("#toast .toast-btn").click(); await sleep(300);
  check(!first.hidden && !window.__deletedDictation, "Undo brings it back, nothing deleted");
  first.querySelector(".h-del").click(); await sleep(450);
  check(window.__deletedDictation && dicts().length === before - 1, "without Undo it's deleted for good");
}
{ // Settings > Speech models (dictado-z4q)
  const { window, doc } = await load("page=ajustes");
  await sleep(250);
  const rows = doc.querySelectorAll("#m-rows .m-row");
  check(rows.length === 2 && rows[0].textContent.includes("In use") && rows[0].textContent.includes("on this computer"), "models listed, the one in use on disk");
  check(rows[1].textContent.includes("Not downloaded") && rows[1].querySelector("[data-get]"), "the other can be downloaded");
  rows[1].querySelector("[data-get]").click();
  for (let i = 0; i < 40 && !doc.querySelector("#m-rows [data-del='Systran/faster-whisper-large-v3']"); i++) await sleep(100);
  check(doc.querySelector("#m-rows [data-del='Systran/faster-whisper-large-v3']"), "download runs to Ready, then it can be deleted");
  doc.querySelector("#m-rows [data-del='large-v3-turbo']").click(); await sleep(200);
  check(window.__deleted === "large-v3-turbo" && doc.querySelector("#toast").textContent.includes("free"), "delete frees the space");
}
{ // Meetings > Email to participants (dictado-fnw)
  const { window, doc } = await load("page=reuniones/2026-10-05_0915_planering");
  await sleep(300);
  const b = doc.querySelector("#r-email");
  check(b && !doc.querySelector("#r-d-done-actions").hidden, "a finished meeting offers Email to participants");
  b.click(); await sleep(150);
  check(window.__emailed === "2026-10-05_0915_planering" && doc.querySelector("#toast").textContent.includes("to 2 people")
    && doc.querySelector("#toast").textContent.includes("paste it in"), "opens a draft to the participants, says to paste");
  const ng = await load("page=reuniones/2026-10-05_0915_planering&noguests=1");
  await sleep(300);
  ng.doc.querySelector("#r-email").click(); await sleep(150);
  const t = ng.doc.querySelector("#toast").textContent;
  check(ng.window.__emailHow === "" && t.startsWith("Transcript copied. Google Calendar is open on") && t.includes("Email guests"),
    "no invite: Google Calendar on that day, the steps in the toast");
}
{ // Meetings > Share in Slack (dictado-pnuy): the .md copied as a file, Slack opens
  const { window, doc } = await load("page=reuniones/2026-10-05_0915_planering");
  await sleep(300);
  const b = doc.querySelector("#r-slack");
  check(b && b.closest("#r-d-done-actions details") && b.closest("details").querySelector("#r-email"), "a finished meeting offers Share in Slack, in the Share menu with Email");
  b.click(); await sleep(150);
  const t = doc.querySelector("#toast").textContent;
  check(window.__slacked === "2026-10-05_0915_planering" && t.includes("copied as a file") && t.includes("Ctrl+V"),
    "copies the file, says to paste it in the chat");
}
{ // dictado-607: a user with Swedish and Spanish sees both, Swedish removable like an added one
  const { window, doc } = await load("page=ajustes&langs=en,sv,es");
  await sleep(200);
  check([...doc.querySelectorAll("#f-languages input")].map((i) => i.value).join(",") === "en,sv,es", "ticked Swedish shows");
  check([...doc.querySelectorAll("#vc-head th")].map((t) => t.textContent).join(",") === "What it does,English,Swedish,Spanish", "both columns");
  check(doc.querySelector("#vc-help").textContent.includes("Swedish and Spanish work too"), "both in the help line");
  doc.querySelector('#f-languages input[value="sv"]').closest("label").querySelector(".lang-x").click(); await sleep(20);
  check(!doc.querySelector('#f-languages input[value="sv"]') && [...doc.querySelector("#lang-add").options].some((o) => o.value === "sv"),
    "removed Swedish goes back to the picker");
  let sent = null;
  const api = window.__ecoscribe.api, orig = api.save_settings;
  api.save_settings = async (v) => { sent = v; return orig(v); };
  doc.querySelector("#save").click(); await sleep(100);
  check(sent && sent.languages === "en,es" && !("extra_languages" in sent), "saves the ticks without Swedish: " + JSON.stringify(sent));
}
{ // dictado-f9wr: English-only dictation, Swedish added for meetings: a list of its own, and the pickers follow the save
  const { window, doc } = await load("page=ajustes&sec=meetings");
  await sleep(200);
  const opts = (sel) => [...doc.querySelectorAll(`${sel} option`)].map((o) => o.value).join(",");
  const chips = () => [...doc.querySelectorAll("#f-meet-langs .lang-check")].map((c) => c.firstChild.textContent).join(",");
  const pick = (code) => { const s = doc.querySelector("#meet-lang-add"); s.value = code; s.dispatchEvent(new window.Event("change", { bubbles: true })); };
  const drop = (name) => doc.querySelector(`#f-meet-langs [aria-label="Remove ${name}"]`).click();
  let sent = null, page = null;
  const api = window.__ecoscribe.api, orig = api.save_settings;
  api.save_settings = async (v, fromSettings) => { sent = v; page = fromSettings; return orig(v); };
  const save = async () => { doc.querySelector("#save").click(); await sleep(100); };
  check(!doc.querySelector("#f-meet-langs").closest(".group").hidden && chips() === "English", "meeting languages: only English at first");
  check(!doc.querySelector("#f-meet-langs .lang-x"), "the last meeting language can't be removed");
  check(doc.querySelector("#savebar").hidden, "drawing the meeting languages changes nothing");
  pick("sv");
  check(chips() === "English,Swedish" && opts("#f-meet-lang") === "en,sv,en,sv,auto" && doc.querySelector("#f-meet-lang").value === "en",
    "Swedish joins the list and the default's choices: " + opts("#f-meet-lang"));
  check(![...doc.querySelector("#meet-lang-add").options].some((o) => o.value === "sv"), "and leaves the picker");
  check([...doc.querySelectorAll("#f-languages input")].map((i) => i.value).join(",") === "en", "dictation stays English only");
  await save();
  check(JSON.stringify(sent) === '{"meet_langs":["en","sv"]}' && page === true, "saves only the meeting languages: " + JSON.stringify(sent));
  check(opts("#r-lang") === "en,sv,en,sv,auto" && opts("#r-d-lang") === opts("#r-lang") && doc.querySelector("#r-lang").value === "en",
    "the Meetings page offers Swedish at once: " + opts("#r-lang"));
  const def = doc.querySelector("#f-meet-lang");
  def.value = "sv"; def.dispatchEvent(new window.Event("change", { bubbles: true }));
  drop("Swedish");
  check(chips() === "English" && def.value === "en", "removing the default moves it to one still in the list");
  pick("sv"); pick("es");
  check([...def.options].map((o) => o.textContent).join("|") === "English|Swedish|Spanish|Mixed: EN · SV · ES|Detect", "three languages: named like the call box");
  def.value = "en,sv,es"; drop("Spanish");
  check(def.value === "en,sv", "a mix keeps what is left of it");
  drop("English");
  check(chips() === "Swedish" && def.value === "sv", "English can go too");
  const add = doc.querySelector("#lang-add");
  add.value = "de"; add.dispatchEvent(new window.Event("change", { bubbles: true }));
  check(chips() === "Swedish" && opts("#f-meet-lang") === "sv,auto", "a dictation language added stays out of the meeting list");
  await save();
  check(sent.languages === "en,de" && JSON.stringify(sent.meet_langs) === '["sv"]' && sent.meet_lang === "sv"
    && opts("#r-lang") === "sv,auto" && doc.querySelector("#r-lang").value === "sv", "both lists saved, each its own: " + JSON.stringify(sent));
}
{ // dictado-pcz: Snippets and Voice commands say how they differ; side by side on Words (dictado-o955)
  const { doc } = await load("page=ajustes&sec=words");
  await sleep(200);
  const snipHead = doc.querySelector("#snips-card .group-head").textContent;
  const vcCard = doc.querySelector("#row-voice-commands").closest(".group");
  check(snipHead.includes("Say a name, get saved text.") && vcCard.textContent.includes("Say a phrase, get an action."), "one line on each says what it is");
  check(!vcCard.hidden && !doc.querySelector("#snips-card").hidden, "both on the Words tab");
}
{ // dictado-o955: one On-screen pill menu sets the pill and live text switches
  const { window, doc } = await load("page=ajustes");
  await sleep(50);
  const menu = doc.querySelector("#f-pill");
  check(menu.value === "live", "pill on with live text by default");
  menu.value = "off"; menu.dispatchEvent(new window.Event("change", { bubbles: true }));
  let sent = null;
  const api = window.__ecoscribe.api, orig = api.save_settings;
  api.save_settings = async (x) => { sent = x; return orig(x); };
  doc.querySelector("#save").click(); await sleep(100);
  check(sent && sent.overlay === false && Object.keys(sent).length === 1, "Off saves only the pill switch: " + JSON.stringify(sent));
  check(["dictation", "words", "meetings", "general"].join() === [...doc.querySelectorAll("#set-tabs .seg")].map((b) => b.dataset.sec).join(), "four tabs");
}
{ // dictado-67v: the voice command phrases are the user's to change, per language, with Reset
  const { window, doc } = await load("page=ajustes");
  await sleep(200);
  const heads = () => [...doc.querySelectorAll("#vc-list thead th")].map((t) => t.textContent).join(",");
  const chips = (key) => [...doc.querySelectorAll(`.vc-add[data-key="${key}"][data-lang="en"]`)].flatMap((i) =>
    [...i.parentElement.querySelectorAll(".vc-chip")].map((c) => c.firstChild.textContent));
  check(heads() === "What it does,English", "columns: English and the user's languages: " + heads());
  check(chips("line").join(",") === "new line" && doc.querySelector("#vc-reset-all").hidden, "built-in phrases, nothing to reset");
  check(chips("tab").join(",") === "next field,press tab" && chips("undo").join(",") === "undo that"
    && doc.querySelector("#vc-help").textContent.includes('"next field" presses Tab. "Undo that" on its own'),
    "dictado-dy55: Tab and Undo listed, and in the help line");
  const add = (key, text) => { const i = doc.querySelector(`.vc-add[data-key="${key}"][data-lang="en"]`); i.value = text;
    i.dispatchEvent(new window.KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true })); };
  add("line", "  Next Line! ");
  check(chips("line").join(",") === "new line,next line" && !doc.querySelector("#vc-reset-all").hidden
    && doc.querySelector('.vc-add[data-key="line"]').parentElement.querySelector(".vc-reset"), "a phrase added, cleaned; Reset offered");
  check(!doc.querySelector("#savebar").hidden, "an added phrase offers Save");
  add("line", "send it");
  check(chips("line").join(",") === "new line,next line" && doc.querySelector("#toast").textContent.includes("already Press Enter"),
    "a phrase of another command is refused with the reason");
  doc.querySelector('.vc-add[data-key="enter"]').parentElement.querySelector(".vc-x").click(); await sleep(20);
  check(chips("enter").join(",") === "press enter", "× removes a phrase");
  let sent = null;
  const api = window.__ecoscribe.api, orig = api.save_settings;
  api.save_settings = async (v) => { sent = v; return orig(v); };
  doc.querySelector("#save").click(); await sleep(100);
  check(sent && JSON.stringify(sent.voice_phrases) === '{"line":{"en":["new line","next line"]},"enter":{"en":["press enter"]}}'
    && Object.keys(sent).length === 1, "saves only what differs: " + JSON.stringify(sent));
  doc.querySelector("#vc-reset-all").click(); await sleep(20);
  check(chips("line").join(",") === "new line" && chips("enter").join(",") === "send it,press enter" && doc.querySelector("#vc-reset-all").hidden,
    "Back to the built-in phrases resets every cell");
  const sv = await load("page=ajustes&vp=1");
  await sleep(200);
  check([...sv.doc.querySelectorAll('.vc-add[data-key="enter"][data-lang="en"]')][0].parentElement.textContent.includes("ship it"), "saved phrases show on load");
}
{ // dictado-gee5: pick the languages voice commands work in
  const { window, doc } = await load("page=ajustes&langs=en,es&styles=1");
  await sleep(200);
  const heads = () => [...doc.querySelectorAll("#vc-head th")].map((t) => t.textContent).join(",");
  const boxes = () => [...doc.querySelectorAll("#vc-langs input")];
  check(!doc.querySelector("#row-vc-langs").hidden && boxes().map((i) => i.value + (i.checked ? "+" : "-")).join(",") === "en+,es+",
    "a box per language, all ticked by default: " + boxes().map((i) => i.value).join(","));
  check(heads() === "What it does,English,Spanish", "both columns at first: " + heads());
  const en = boxes().find((i) => i.value === "en");
  en.checked = false; en.dispatchEvent(new window.Event("change", { bubbles: true })); await sleep(20);
  check(heads() === "What it does,Spanish" && doc.querySelector("#vc-help").textContent.startsWith("Say a phrase in Spanish"),
    "English unticked: its column goes, the help line names Spanish: " + heads());
  check(!doc.querySelector("#savebar").hidden, "a language change offers Save");
  const es = boxes().find((i) => i.value === "es");
  es.checked = false; es.dispatchEvent(new window.Event("change", { bubbles: true })); await sleep(20);
  check(boxes().find((i) => i.value === "es").checked, "the last ticked language stays ticked");
  let sent = null;
  const api = window.__ecoscribe.api, orig = api.save_settings;
  api.save_settings = async (v) => { sent = v; return orig(v); };
  doc.querySelector("#save").click(); await sleep(100);
  check(sent && JSON.stringify(sent.voice_langs) === '["es"]', "saves the ticked languages: " + JSON.stringify(sent));
  const one = await load("page=ajustes");
  await sleep(200);
  check(one.doc.querySelector("#row-vc-langs").hidden, "one language: nothing to choose, the row is hidden");
  const back = await load("page=ajustes&langs=en,es&vl=es");
  await sleep(200);
  check([...back.doc.querySelectorAll("#vc-langs input")].map((i) => i.value + (i.checked ? "+" : "-")).join(",") === "en-,es+",
    "saved languages show on load");
}
{ // dictado-a1d: Command mode by that name, with keys the user picks (the dictation key's picker)
  const { window, doc } = await load("page=ajustes");
  await sleep(200);
  const key = (type, code, mods = {}) => doc.dispatchEvent(new window.KeyboardEvent(type, { code, bubbles: true, cancelable: true, ...mods }));
  check(doc.querySelector("#row-command-mode .row-label").textContent === "Command mode", "the row is called Command mode");
  check(doc.querySelector("#row-command-mode #cm-change")?.textContent === "change" && !doc.querySelector("#row-command-keys")
    && doc.querySelector("#cm-hint").hidden, "look B: the keys and a change link inside the sentence, no extra row, no hint at rest");
  check(doc.querySelector("#cm-press").textContent === "Right Ctrl + E"
    && doc.querySelector("#cm-stop").textContent === "tap Right Ctrl", "default keys: Right Ctrl + E, then tap Right Ctrl");
  doc.querySelector("#cm-change").click();
  check(doc.querySelector("#cm-press").textContent === "Press it now…" && doc.querySelector("#cm-change").textContent === "cancel"
    && !doc.querySelector("#cm-hint").hidden && doc.querySelector("#cm-hint").textContent.startsWith("Hold Right Ctrl and press a letter")
    && !doc.querySelector("#f-command-mode").checked, "the picker listens in the sentence, says how, and leaves the switch alone");
  key("keydown", "ControlRight", { ctrlKey: true }); key("keydown", "KeyK", { ctrlKey: true }); await sleep(50);
  key("keyup", "KeyK", { ctrlKey: true }); key("keyup", "ControlRight"); await sleep(20);
  check(doc.querySelector("#f-command-key").value === "k" && doc.querySelector("#cm-press").textContent === "Right Ctrl + K"
    && doc.querySelector("#cm-change").textContent === "change", "holding Right Ctrl and pressing K picks Right Ctrl + K");
  check(!doc.querySelector("#savebar").hidden, "a new pick offers Save");
  doc.querySelector("#cm-change").click();
  key("keydown", "ControlRight", { ctrlKey: true }); key("keydown", "KeyL", { ctrlKey: true }); await sleep(50);
  key("keyup", "KeyL", { ctrlKey: true }); key("keyup", "ControlRight"); await sleep(20);
  check(doc.querySelector("#f-command-key").value === "k" && doc.querySelector("#cm-hint").classList.contains("hk-bad")
    && !doc.querySelector("#cm-hint").hidden && doc.querySelector("#cm-press").textContent === "Right Ctrl + K", "Right Ctrl + L (next language) is refused with the reason");
  doc.querySelector("#cm-change").click();
  key("keydown", "ControlLeft", { ctrlKey: true }); key("keydown", "ShiftLeft", { ctrlKey: true, shiftKey: true });
  key("keydown", "KeyE", { ctrlKey: true, shiftKey: true }); await sleep(50);
  check(doc.querySelector("#f-command-key").value === "ctrl+shift+e" && doc.querySelector("#cm-stop").textContent === "press Ctrl+Shift+E again",
    "a combo of its own: Ctrl+Shift+E, pressed again to stop");
  let sent = null;
  const api = window.__ecoscribe.api, orig = api.save_settings;
  api.save_settings = async (v) => { sent = v; return orig(v); };
  doc.querySelector("#save").click(); await sleep(100);
  check(sent && sent.command_key === "ctrl+shift+e" && Object.keys(sent).length === 1, "saves only the keys: " + JSON.stringify(sent));
}
{ // Settings > the two switches that use Claude (dictado-bd6)
  const { doc } = await load("page=ajustes");
  await sleep(200);
  check(doc.querySelector("#f-self-corrections") && doc.querySelector("#f-command-mode") && !doc.querySelector("#row-command-mode").hidden, "self-corrections and command mode have switches");
  check(doc.querySelectorAll("#sc-rows tr").length === 2 && doc.querySelector("#sc-rows").textContent.includes("scratch that"), "the phrases are listed");
  check(doc.querySelector("#cm-press").textContent === "Right Ctrl + E", "command mode names its keys (the dictation key + E)");
  doc.querySelector("#f-command-mode").click(); await sleep(50);
  check(!doc.querySelector("#savebar").hidden, "turning one on offers Save");
  const mac = await load("page=ajustes&mac=1");
  await sleep(200);
  check(!mac.doc.querySelector("#cm-block").hidden, "the Mac has command mode too (dictado-waw)");
  check(/\+ E$/.test(mac.doc.querySelector("#cm-press").textContent) && mac.doc.querySelector("#row-command-mode").textContent.includes("⌘Z"),
        "with the Mac's keys: " + mac.doc.querySelector("#cm-press").textContent);
}
{ // Command mode: your writing style file (dictado-jq7p)
  const { window, doc } = await load("page=ajustes");
  check(doc.querySelector("#row-cm-style").hidden, "the style row waits for Command mode to be on");
  doc.querySelector("#f-command-mode").click(); await sleep(50);
  check(!doc.querySelector("#row-cm-style").hidden && doc.querySelector("#cm-style-pick").textContent === "Choose file"
        && doc.querySelector("#cm-style-open").hidden, "on: Choose file, nothing to open yet");
  doc.querySelector("#cm-style-pick").click(); await sleep(50);
  check(doc.querySelector("#cm-style-text b")?.textContent === "writing-style.md" && !doc.querySelector("#cm-style-clear").hidden
        && doc.querySelector("#cm-style-pick").textContent === "Change", "a picked file shows its name, Open and Remove");
  doc.querySelector("#cm-style-open").click(); await sleep(50);
  check(window.__styleOpened === "C:/Users/you/Documents/writing-style.md", "Open opens that file");
  let sent = null;
  const api = window.__ecoscribe.api, orig = api.save_settings;
  api.save_settings = async (x) => { sent = x; return orig(x); };
  doc.querySelector("#save").click(); await sleep(100);
  check(sent && sent.command_style_file === "C:/Users/you/Documents/writing-style.md" && sent.command_mode === true,
        "Save sends the file with the switch: " + JSON.stringify(sent));
  doc.querySelector("#cm-style-clear").click(); await sleep(50);
  check(doc.querySelector("#cm-style-pick").textContent === "Choose file" && !doc.querySelector("#savebar").hidden, "Remove clears it and offers Save");
}
{ // History > Edit, and learn the fixed name (dictado-1ph)
  const { window, doc } = await load("page=historial");
  await sleep(200);
  const li = doc.querySelector('#history .h-item[data-id="d1b"]');
  li.querySelector(".h-edit-btn").click();
  const box = li.querySelector(".h-edit");
  check(box && li.querySelector(".h-text").hidden, "Edit opens the text in a box");
  box.value = "Send the draft to Quintavelle before lunch, she has the numbers.";
  [...li.querySelectorAll(".h-edit-bar button")].find((b) => b.textContent === "Save").click(); await sleep(100);
  check(window.__edited?.includes("Quintavelle") && li.querySelector(".h-text").textContent.includes("Quintavelle") && !li.querySelector(".h-edit"), "Save keeps the new text");
  const chip = li.querySelector(".h-learn .h-learn-chip");
  check(chip && chip.textContent === "+ Quintavelle", "the fixed name is offered");
  chip.click(); await sleep(50);
  check(JSON.stringify(window.__learned) === JSON.stringify(["word", "Quintavelle", ""]) && chip.classList.contains("done"), "a click learns it");
  li.querySelector(".h-edit-btn").click();
  li.querySelector(".h-edit").dispatchEvent(new window.KeyboardEvent("keydown", { key: "Escape" }));
  check(!li.querySelector(".h-edit") && !li.querySelector(".h-text").hidden, "Escape cancels");
}
{ // Meetings > the checked summary above the transcript (dictado-nl5)
  const { doc } = await load("page=reuniones/2026-10-05_0915_planering");
  await sleep(300);
  const box = doc.querySelector("#r-summary");
  check(box && !box.hidden && doc.querySelector("#r-sum-check").textContent === "2 of 3 points found in the call", "a done summary shows, with how many points were found");
  const miss = [...doc.querySelectorAll("#r-sum-lists li.unchecked")];
  check(miss.length === 1 && miss[0].querySelector(".r-sum-miss")?.textContent === "Not found in the call", "the point not found in the call is marked");
  const at = doc.querySelector("#r-sum-lists .r-sum-at");
  at.click(); await sleep(50);
  check(doc.querySelector("#r-segs .r-seg-hit") !== null, "a point's time jumps to that line of the transcript");
  const writing = await load("page=reuniones/2026-10-04_1600_kund");
  await sleep(300);
  check(!writing.doc.querySelector("#r-summary").hidden && writing.doc.querySelector("#r-sum-text").textContent.startsWith("Writing the summary"), "a summary being written says so");
  const none = await load("page=reuniones/2026-10-05_1130_podcast");
  await sleep(300);
  check(none.doc.querySelector("#r-summary").hidden, "no summary: no card");
}
{ // Settings in sections (dictado-6oe.7)
  const { window, doc } = await load("page=ajustes");
  await sleep(150);
  const vis = () => [...doc.querySelectorAll("#settings .group")].filter((g) => !g.hidden).map((g) => g.dataset.sec);
  check(vis().length > 0 && vis().every((k) => k === "dictation"), "Settings opens on one section");
  doc.querySelector('#set-tabs [data-sec="meetings"]').click(); await sleep(50);
  check(vis().length > 0 && vis().every((k) => k === "meetings"), "a tab shows only its section");
}
{ // Meetings > apply the Replace list to a saved transcript, and Undo (dictado-9lo)
  const { window, doc, errors } = await load("page=reuniones/2026-10-04_1600_kund");
  await sleep(300);
  const box = doc.querySelector("#r-replace"), title = () => doc.querySelector("#r-replace-title").textContent;
  const texts = () => [...doc.querySelectorAll("#r-segs .r-text")].map((p) => p.textContent).join(" | ");
  check(box && !box.hidden && title() === "2 places match your Replace list", "a transcript with matches offers the Replace list, with the count");
  check(doc.querySelector("#r-replace-detail").textContent === "poll request → pull request", "it names the pair");
  check(texts().includes("one more poll request") && !doc.querySelector("#r-replace-go").hidden, "nothing changes before Apply");
  doc.querySelector("#r-replace-go").click(); await sleep(200);
  check(window.__replaced === 2 && !texts().includes("poll request") && texts().includes("one more pull request"), "Apply changes the lines");
  check(title() === "Changed 2 places with your Replace list" && !doc.querySelector("#r-replace-undo").hidden
    && doc.querySelector("#r-replace-go").hidden, "then says what it changed, with Undo");
  doc.querySelector("#r-replace-undo").click(); await sleep(200);
  check(texts().includes("one more poll request") && doc.querySelector("#toast").textContent.startsWith("Undone"), "Undo puts the text back");
  check(!box.hidden && title().startsWith("2 places match"), "and offers it again");
  doc.querySelector("#r-replace-later").click();
  check(box.hidden, "Not now hides it");
  check(errors.length === 0, "no JS errors: " + errors.join("; "));
  const none = await load("page=reuniones/2026-10-05_0915_planering");
  await sleep(300);
  check(none.doc.querySelector("#r-replace").hidden, "nothing matches: no offer");
}
{ // Home > your own to-dos from the week's call summaries, by person (dictado-xuu)
  const { window, doc } = await load("page=inicio");
  await sleep(200);
  const box = doc.querySelector("#todos");
  const people = () => [...doc.querySelectorAll(".todo-person strong")].map((e) => e.textContent);
  check(box && !box.hidden && people().join("|") === "Ana|Mia and Leo|Tom", "the week's to-dos show, one column per person: " + people());
  check(doc.querySelector("#todos-sub").textContent.startsWith("6 of 7 still to do · from 4 calls"), "it says how many are left: " + doc.querySelector("#todos-sub").textContent);
  check(doc.querySelector(".todo.unchecked .r-sum-miss")?.textContent === "Not found in the call", "a to-do whose words weren't found is marked");
  const box2 = [...doc.querySelectorAll(".todo-tick input")].find((c) => !c.checked);
  box2.checked = true; box2.dispatchEvent(new window.Event("change", { bubbles: true }));
  await sleep(150);
  check(window.__todoDone && window.__todoDone[1] === true && doc.querySelector("#todos-sub").textContent.startsWith("5 of 7"), "a tick saves and counts it done");
  doc.querySelector('#todos-weeks [data-back="1"]').click(); await sleep(150);
  check(doc.querySelector("#todos-title").textContent === "Your to-dos last week" && people().join("|") === "Tom", "Last week shows last week's list");
  doc.querySelector(".todo-from").click(); await sleep(200);
  check(!doc.querySelector("#page-reuniones").hidden, "a to-do's call opens on the Meetings page");
  const lit = await load("page=inicio/todos");
  await sleep(200);
  check(lit.doc.querySelector("#todos").classList.contains("card-lit"), "the Sunday notice's Open lands on the card, lit up");
  const none = await load("page=inicio&todos=0");
  await sleep(200);
  check(!none.doc.querySelector("#todos").hidden && !none.doc.querySelector("#todos-empty").hidden
    && none.doc.querySelector("#todos-empty").textContent.startsWith("None yet this week"), "no to-dos yet: the card says what will show up");
}
{ // dictado-s1a: what the meeting records, live, and a warning with a switch when a source hears nothing
  const ok = await load("page=reuniones/2026-10-05_1400_retro");
  await sleep(300);
  const box = ok.doc.querySelector("#r-src");
  check(!box.hidden && ok.doc.querySelector("#r-src-warn").hidden, "both sources shown, no warning while they hear something");
  check(box.querySelector('[data-src="mic"]').title === "You: Microphone (Jabra Evolve2 65) · hearing you", "the mic's device and state on hover");
  check(box.parentElement.id === "r-d-live-actions", "look C: small meters in the Stop row");
  const bad = await load("page=reuniones/2026-10-05_1400_retro&src=mic");
  await sleep(300);
  const warn = bad.doc.querySelector("#r-src-warn");
  check(!warn.hidden && warn.textContent.includes("hears nothing from your mic") && warn.textContent.includes("Teams uses Microphone (Jabra Evolve2 65)"),
    "a silent mic with the call on another one: the warning says both");
  check(bad.doc.querySelector('[data-src="mic"]').classList.contains("bad") && bad.doc.querySelector('[data-src="mic"]').title.endsWith("silent 1:35"),
    "the silent row says for how long");
  bad.doc.querySelector("#r-src-fix").click(); await sleep(50);
  check(JSON.stringify(bad.window.__srcSwitched) === '["mic","Microphone (Jabra Evolve2 65)"]' && bad.doc.querySelector("#toast").textContent.includes("from now on"),
    "the button records the call's mic from now on");
  bad.doc.querySelector("#r-src-x").click(); await sleep(50);
  check(warn.hidden && bad.doc.querySelector('[data-src="mic"]').classList.contains("bad"), "the × hides the warning; the row still says it's silent");
  const done = await load("page=reuniones/2026-10-05_0915_planering");
  await sleep(300);
  check(done.doc.querySelector("#r-src").hidden && done.doc.querySelector("#r-src-warn").hidden, "a finished meeting shows neither");
}
{ // dictado-gvai: a decision page from tools/before_after.py shows what happened to each choice after the read-back
  const { execFileSync } = await import("child_process");
  const py = 'import sys; sys.path.insert(0, "tools"); import before_after as b; '
    + 'sys.stdout.buffer.write(b.build("Pill", "look-test", ["Calm", "Bold", "Plain"], {}, [980], True).encode())';
  let page = null;
  for (const exe of ["python3", "python"]) {
    try { page = execFileSync(exe, ["-c", py], { cwd: path.resolve(here, "../.."), stdio: ["ignore", "pipe", "ignore"] }).toString("utf8"); break; } catch {}
  }
  const open = (html) => {
    const dom = new JSDOM(html, { runScripts: "dangerously", pretendToBeVisual: true });
    return dom.window.document.querySelector("#outcome");
  };
  if (!page) { check(false, "tools/before_after.py builds a page (needs python3 or python)"); page = ""; }
  check(open(page)?.hidden, "a decision page before the read-back has no What happened panel");
  const read = page.replace('{ id: "calm", title: "Calm" },', '{ id: "calm", title: "Calm", done: "Shipped in 1.0.0." },');
  const oc = open(read), lines = [...oc.querySelectorAll("p")];
  check(!oc.hidden && lines.length === 3, "after the read-back: one line per choice");
  check(lines[0].className === "done" && lines[0].textContent === "CalmShipped in 1.0.0.", "a choice with a done line shows it");
  check(lines[1].className === "open" && lines[1].textContent === "BoldOpen.", "a choice without one shows Open");
}
{ // Settings > Meetings > Never record (dictado-p49p.3): apps and title words as chips, saved with the rest
  const { window, doc, errors } = await load("page=ajustes&sec=meetings");
  for (let i = 0; i < 40 && !doc.querySelector("#nr-apps .vc-chip"); i++) await sleep(25);
  const chips = (id) => [...doc.querySelectorAll(`${id} .vc-chip`)].map((c) => c.firstChild.textContent);
  check(JSON.stringify(chips("#nr-apps")) === '["Signal","WhatsApp"]' && JSON.stringify(chips("#nr-words")) === '["Practice"]',
    "Never record shows the saved apps by name and the title words");
  check(doc.querySelector("#nr-apps-empty").hidden, "no 'None' line while apps are listed");
  const sel = doc.querySelector("#nr-app-add");
  check(![...sel.options].some((o) => o.value === "signal") && [...sel.options].some((o) => o.value === "zoom"),
    "Add an app offers only the apps not on the list");
  sel.value = "zoom"; sel.dispatchEvent(new window.Event("change", { bubbles: true })); await sleep(10);
  check(chips("#nr-apps").includes("Zoom") && !doc.querySelector("#savebar").hidden, "picking an app adds its chip and shows Save");
  const inp = doc.querySelector("#nr-word-in");
  inp.value = "  my   page "; doc.querySelector("#nr-word-add").click(); await sleep(10);
  inp.value = "PRACTICE"; inp.dispatchEvent(new window.KeyboardEvent("keydown", { key: "Enter" })); await sleep(10);
  check(JSON.stringify(chips("#nr-words")) === '["Practice","my page"]' && inp.value === "", "Add trims a word and skips a repeat");
  doc.querySelector('#nr-apps .vc-chip .vc-x[aria-label="Remove Signal"]').click(); await sleep(10);
  check(JSON.stringify(chips("#nr-apps")) === '["WhatsApp","Zoom"]', "× removes a chip");
  doc.querySelector("#save").click(); await sleep(50);
  check(doc.querySelector("#savebar").hidden && errors.length === 0, "Save takes the lists with no errors");
  const none = await load("page=ajustes&sec=meetings&never=0");
  for (let i = 0; i < 40 && none.doc.querySelector("#nr-apps-empty").hidden; i++) await sleep(25);
  check(!none.doc.querySelector("#nr-apps-empty").hidden && !none.doc.querySelector("#nr-words .vc-chip"), "an empty list says None");
}
{ // Settings > Meetings > How long meetings are kept (dictado-8db4): two pickers, Forever unless the user picks
  const { window, doc, errors } = await load("page=ajustes&sec=meetings&keep=0");
  for (let i = 0; i < 40 && !doc.querySelector("#f-keep-audio option"); i++) await sleep(25);
  const a = doc.querySelector("#f-keep-audio"), t = doc.querySelector("#f-keep-transcripts");
  const labels = (sel) => [...sel.options].map((o) => o.textContent).join("|");
  check(labels(a) === "Forever|7 days|14 days|30 days|90 days|180 days|1 year" && labels(t) === labels(a),
    "the audio and the transcripts picker offer the same seven keep times: " + labels(a));
  check(a.selectedOptions[0].textContent === "Forever" && t.selectedOptions[0].textContent === "Forever", "Forever is chosen by default for both");
  check(a.closest(".card") === t.closest(".card") && a.closest(".card").dataset.sec === "meetings"
    && a.closest(".card").querySelector("h3").textContent === "How long meetings are kept", "both pickers sit in one card in Meetings");
  check(doc.querySelector("#keep-pending").hidden, "no line about a missing yes while both are Forever");
  check(doc.querySelector("#savebar").hidden && errors.length === 0, "opening the page leaves nothing to save");
  const set = await load("page=ajustes&sec=meetings");
  await sleep(200);
  check(set.doc.querySelector("#f-keep-audio").value === "14" && set.doc.querySelector("#f-keep-transcripts").value === "0"
    && set.doc.querySelector("#keep-pending").hidden, "a keep time with its yes shows in the picker, without the line");
  const wait = await load("page=ajustes&sec=meetings&keep=pending");
  await sleep(200);
  const line = wait.doc.querySelector("#keep-pending");
  check(!line.hidden && /nothing is deleted yet/i.test(line.textContent) && line.querySelector("button").textContent === "See the list",
    "days without a yes: one line says nothing is deleted yet, with a button for the list: " + line.textContent.trim());
}
{ // Settings > Meetings > Remember voices > Not in these apps (dictado-8db4): the Never record chips, its own list
  const { window, doc, errors } = await load("page=ajustes&sec=meetings");
  for (let i = 0; i < 40 && !doc.querySelector("#nv-apps .vc-chip"); i++) await sleep(25);
  const chips = (id) => [...doc.querySelectorAll(`${id} .vc-chip`)].map((c) => c.firstChild.textContent).join("|");
  const pick = async (id, v) => { const s = doc.querySelector(id); s.value = v; s.dispatchEvent(new window.Event("change", { bubbles: true })); await sleep(10); };
  const never = chips("#nr-apps");
  check(chips("#nv-apps") === "Discord" && doc.querySelector("#nv-apps-empty").hidden, "Not in these apps shows its saved app by name: " + chips("#nv-apps"));
  const all = (id, chosen) => [...[...doc.querySelector(id).options].filter((o) => o.value).map((o) => o.textContent), ...chosen.split("|")].sort().join("|");
  check(all("#nv-app-add", chips("#nv-apps")) === all("#nr-app-add", never), "it has the same app names as Never record");
  check(doc.querySelector("#nv-apps .vc-chip").className === doc.querySelector("#nr-apps .vc-chip").className
    && doc.querySelector('#nv-apps .vc-x[aria-label="Remove Discord"]'), "the same chips and × as Never record");
  await pick("#nv-app-add", "zoom");
  check(chips("#nv-apps") === "Discord|Zoom" && chips("#nr-apps") === never && !doc.querySelector("#savebar").hidden,
    "adding an app here leaves Never record as it was and shows Save");
  await pick("#nr-app-add", "teams");
  check(chips("#nv-apps") === "Discord|Zoom" && chips("#nr-apps") === never + "|Teams", "adding one to Never record leaves this list as it was");
  doc.querySelector('#nr-apps .vc-x[aria-label="Remove Teams"]').click(); await sleep(10);
  doc.querySelector('#nv-apps .vc-x[aria-label="Remove Discord"]').click(); await sleep(10);
  check(chips("#nv-apps") === "Zoom" && chips("#nr-apps") === never, "× here removes only this list's app");
  let sent = null;
  const api = window.__ecoscribe.api, orig = api.save_settings;
  api.save_settings = async (x) => { sent = x; return { ...(await orig(x)), restarting: false }; };
  doc.querySelector("#save").click(); await sleep(60);
  check(JSON.stringify(sent) === '{"no_voice_apps":["zoom"]}', "Save sends only this list: " + JSON.stringify(sent));
  check(doc.querySelector("#toast").textContent === "Saved." && errors.length === 0, "it saves without a restart: " + doc.querySelector("#toast").textContent);
  const none = await load("page=ajustes&sec=meetings&never=0");
  for (let i = 0; i < 40 && none.doc.querySelector("#nv-apps-empty").hidden; i++) await sleep(25);
  check(!none.doc.querySelector("#nv-apps-empty").hidden && !none.doc.querySelector("#nv-apps .vc-chip"), "an empty list says None");
}
{ // Settings > Meetings: the list and the yes (dictado-8db4). Nothing is saved, and nothing goes, until the red button
  const open = async (query, audio, transcripts, before) => {
    const x = await load(`page=ajustes&sec=meetings&${query}`);
    const { window, doc } = x, api = window.__ecoscribe.api, orig = api.save_settings;
    for (let i = 0; i < 40 && !doc.querySelector("#f-keep-audio option"); i++) await sleep(25);
    x.sent = [];
    api.save_settings = async (v) => { x.sent.push(JSON.parse(JSON.stringify(v))); return orig(v); };
    x.pick = (id, v) => { const s = doc.querySelector(id); s.value = v; s.dispatchEvent(new window.Event("change", { bubbles: true })); };
    before?.(x);
    if (audio) x.pick("#f-keep-audio", audio);
    if (transcripts) x.pick("#f-keep-transcripts", transcripts);
    x.press = async (id) => { doc.querySelector(id).click(); await sleep(60); };
    x.ask = doc.querySelector("#keep-ask"); x.text = () => x.ask.textContent.replace(/\s+/g, " ").trim();
    x.rows = (kind) => [...doc.querySelectorAll(`#keep-ask-list [data-kind="${kind}"] .keep-item`)];
    if (audio || transcripts) await x.press("#save");
    return x;
  };
  const size = (b) => (b < 1e9 ? `${Math.round(b / 1e6)} MB` : `${(b / 1e9).toFixed(1)} GB`);
  {
    const { window, doc, sent, ask, rows, press, text, errors } = await open("keep=0", "14");
    check(!ask.hidden && doc.querySelectorAll('[role="dialog"]:not([hidden])').length === 1, "saving a first keep time opens one pop-up");
    check(sent.length === 1 && !("keep_ok" in sent[0]) && !doc.querySelector("#savebar").hidden, "the save without a yes saved nothing");
    const want = await window.__ecoscribe.api.keep_preview("14", "0"), n = want.audio.length, total = want.audio.reduce((s, m) => s + m.bytes, 0);
    check(n > 3 && doc.querySelector("#keep-ask-sub").textContent.startsWith(`${n} recordings are older than 14 days and take ${size(total)}.`),
      "a plain sentence with the count and the size: " + doc.querySelector("#keep-ask-sub").textContent);
    check(/can't be undone/.test(text()) && /From now on.*by itself when it gets that old/.test(text()), "it says it can't be undone and that later ones go by themselves");
    const got = rows("audio");
    check(got.length === n && got.every((el, i) => el.querySelector(".keep-title").textContent === want.audio[i].title
      && el.querySelector(".keep-date").textContent.includes(String(new Date(want.audio[i].created).getFullYear())) && el.querySelector(".keep-size").textContent === size(want.audio[i].bytes)),
      "every item with its title, date and size: " + got[0].textContent.replace(/\s+/g, " "));
    check(want.audio.every((m, i) => !i || want.audio[i - 1].created <= m.created), "the newest is last");
    const yes = doc.querySelector("#keep-ask-yes");
    check(yes.textContent === `Delete ${n} recordings` && yes.classList.contains("btn-danger"), "a red button says what it deletes and how many: " + yes.textContent);
    check(doc.activeElement === doc.querySelector("#keep-ask-no") && doc.activeElement.textContent === "Keep them", "Keep them has the focus");
    check(!doc.querySelector("#keep-ask-list").contains(yes) && !doc.querySelector("#keep-ask-list").contains(doc.activeElement), "the buttons sit outside the part that scrolls");
    await press("#keep-ask-yes");
    check(sent.length === 2 && JSON.stringify(sent[1].keep_ok) === JSON.stringify(want.yes) && want.yes.audio === 14 && sent[1].keep_audio_days === "14",
      "the red button sends the yes, for the days the list showed: " + JSON.stringify(sent[1]));
    check(ask.hidden && doc.querySelector("#savebar").hidden && doc.querySelector("#keep-pending").hidden && doc.querySelector("#f-keep-audio").value === "14", "then the keep time is saved and the pop-up is gone");
    check(!/restart/.test(doc.querySelector("#toast").textContent) && errors.length === 0, "no restart, no errors: " + doc.querySelector("#toast").textContent);
  }
  for (const [how, act] of [["Keep them", (x) => x.doc.querySelector("#keep-ask-no").click()],
    ["Escape", (x) => x.doc.activeElement.dispatchEvent(new x.window.KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true }))],
    ["a click outside", (x) => x.ask.dispatchEvent(new x.window.MouseEvent("click", { bubbles: true }))]]) {
    const x = await open("keep=0", "14", "", ({ doc, window }) => {
      const v = doc.querySelector("#f-my-name"); v.value = "Alex"; v.dispatchEvent(new window.Event("change", { bubbles: true }));
    });
    x.doc.querySelector(".upd-ask-box.keep-ask-box").click();
    check(!x.ask.hidden, "a click inside the pop-up leaves it open");
    act(x); await sleep(40);
    check(x.ask.hidden && x.sent.length === 1 && !x.sent.some((s) => "keep_ok" in s), `${how} deletes nothing: no yes is sent`);
    check(x.doc.querySelector("#f-keep-audio").value === "0", `${how} puts the picker back`);
    check(x.doc.querySelector("#f-my-name").value === "Alex" && !x.doc.querySelector("#savebar").hidden, `${how} keeps the other unsaved changes`);
    await x.press("#save");
    check(x.sent.length === 2 && JSON.stringify(x.sent[1]) === '{"my_name":"Alex"}', `after ${how}, Save sends only the other change: ` + JSON.stringify(x.sent[1]));
  }
  {
    const { doc, sent, rows, press, text } = await open("keep=0&old=0", "14");
    const yes = doc.querySelector("#keep-ask-yes");
    check(/^Nothing is that old yet/.test(doc.querySelector("#keep-ask-title").textContent) && rows("audio").length === 0, "with nothing due the pop-up says so");
    check(doc.querySelector("#keep-ask-no").textContent === "Not now", "with nothing to keep, the other button says Not now");
    check(!/delete/i.test(yes.textContent) && !yes.classList.contains("btn-danger"), "its button doesn't claim to delete anything now: " + yes.textContent);
    check(/can't be undone/.test(text()) && /From now on/.test(text()) && doc.activeElement.id === "keep-ask-no", "it still says what happens from now on");
    await press("#keep-ask-yes");
    check(sent[1]?.keep_ok?.audio === 14, "the empty list's button sends its yes");
  }
  {
    const { window, doc, sent, rows, press } = await open("keep=0", "14", "365");
    const want = await window.__ecoscribe.api.keep_preview("14", "365"), a = want.audio.length, m = want.transcripts.length;
    const heads = [...doc.querySelectorAll("#keep-ask-list h3")].map((h) => h.textContent);
    check(doc.querySelectorAll('[role="dialog"]:not([hidden])').length === 1 && heads.length === 2 && rows("audio").length === a && rows("transcripts").length === m && a && m,
      "both keep times at once: one pop-up with two headed groups: " + heads.join("|"));
    check(/The whole meeting goes/.test(doc.querySelector('#keep-ask-list [data-kind="transcripts"]').textContent)
      && !/The whole meeting goes/.test(doc.querySelector('#keep-ask-list [data-kind="audio"]').textContent), "the transcripts group says the whole meeting goes");
    check(doc.querySelector("#keep-ask-yes").textContent === `Delete ${m} meetings and ${a} recordings`, "the button counts both: " + doc.querySelector("#keep-ask-yes").textContent);
    await press("#keep-ask-yes");
    check(sent[1].keep_ok.audio === 14 && sent[1].keep_ok.transcripts === 365, "one press says yes to both");
  }
  {
    const { doc, rows, window } = await open("keep=0", "14", "", ({ window }) => {
      const api = window.__ecoscribe.api, orig = api.save_settings;
      api.save_settings = async (v) => { const r = await orig(v); if (r.keep) { r.keep.audio = r.keep.audio.slice(0, 1); r.keep.audio[0].title = '<img src=x onerror="window.__ran=1"><b>Bold</b>'; } return r; };
    });
    check(rows("audio")[0].querySelector(".keep-title").textContent === '<img src=x onerror="window.__ran=1"><b>Bold</b>' && !doc.querySelector("#keep-ask img, #keep-ask b") && !window.__ran,
      "a title with HTML in it shows as typed");
    check(doc.querySelector("#keep-ask-yes").textContent === "Delete 1 recording" && /^1 recording is older/.test(doc.querySelector("#keep-ask-sub").textContent), "one is one: " + doc.querySelector("#keep-ask-sub").textContent);
  }
  {
    const x = await open("keep=pending");
    await x.press("#keep-see");
    check(!x.ask.hidden && x.rows("audio").length > 0 && x.sent.length === 0, "See the list opens the list for the days already set");
    await x.press("#keep-ask-no");
    check(x.ask.hidden && !x.doc.querySelector("#keep-pending").hidden && x.sent.length === 0 && x.doc.querySelector("#f-keep-audio").value === "14", "Keep them there leaves it waiting");
    await x.press("#keep-see"); await x.press("#keep-ask-yes");
    check(x.sent.length === 1 && x.sent[0].keep_ok.audio === 14 && x.doc.querySelector("#keep-pending").hidden, "the yes there takes the line away: " + JSON.stringify(x.sent[0]));
  }
  {
    const longer = await open("", "30");
    check(longer.ask.hidden && longer.sent.length === 1 && longer.doc.querySelector("#savebar").hidden, "a longer keep time saves without a question");
    const off = await open("", "0");
    check(off.ask.hidden && off.doc.querySelector("#savebar").hidden, "Forever saves without a question");
    const shorter = await open("", "7");
    check(!shorter.ask.hidden && /older than 7 days/.test(shorter.text()), "a shorter one asks");
    const shot = await load("page=ajustes&sec=meetings&keep=list"); await sleep(300);
    check(!shot.doc.querySelector("#keep-ask").hidden && shot.doc.querySelectorAll(".keep-item").length === 12, "keep=list opens the pop-up for a screenshot");
  }
}
{ // the meeting page (dictado-8db4): voices from this meeting, the line about deleted audio, Delete's question
  const M = "page=reuniones/2026-10-05_0915_planering";
  const open = async (query) => {
    const x = await load(query); await sleep(200);
    x.item = x.doc.querySelector("#r-voices"); x.gone = x.doc.querySelector("#r-d-gone");
    x.reopen = async (name = "2026-10-05_0915_planering") => { await x.window.__ecoscribe.show("reuniones"); await x.window.__ecoscribe.show("reuniones/" + name); await sleep(120); };
    return x;
  };
  {
    const { window, doc, item, reopen, errors } = await open(M);
    const menu = item.closest("details");
    check(menu.contains(doc.querySelector("#r-delete")) && item.querySelector(".menu-text").textContent === "Remember voices from this meeting", "the ··· menu has Remember voices from this meeting");
    check(item.getAttribute("role") === "checkbox" && item.getAttribute("aria-checked") === "true" && !item.disabled && doc.querySelector("#r-voices-why").hidden, "it is ticked and can be pressed while voices are remembered");
    let sent = null;
    const api = window.__ecoscribe.api, orig = api.set_session_voices;
    api.set_session_voices = async (...a) => { sent = a; return orig(...a); };
    item.click(); await sleep(60);
    check(JSON.stringify(sent) === '["2026-10-05_0915_planering",false]' && item.getAttribute("aria-checked") === "false", "pressing it saves it off: " + JSON.stringify(sent));
    await reopen();
    check(doc.querySelector("#r-voices").getAttribute("aria-checked") === "false" && !doc.querySelector("#r-voices").disabled, "still off after the page is opened again");
    await reopen("2026-10-04_1600_kund");
    check(doc.querySelector("#r-voices").getAttribute("aria-checked") === "true", "another meeting keeps its own");
    await reopen(); doc.querySelector("#r-voices").click(); await sleep(60);
    check(JSON.stringify(sent) === '["2026-10-05_0915_planering",true]' && doc.querySelector("#r-voices").getAttribute("aria-checked") === "true" && errors.length === 0, "pressing it again turns it on");
    api.set_session_voices = async () => ({ ok: false, error: "It's off in Settings › Meetings." });
    doc.querySelector("#r-voices").click(); await sleep(60);
    check(doc.querySelector("#r-voices").getAttribute("aria-checked") === "true" && /off in Settings/.test(doc.querySelector("#toast").textContent), "a save that failed says so and leaves the tick");
  }
  for (const [q, why] of [["voices=all", "Remember voices is off in Settings"], ["voices=app", "Off for this app in Settings"]]) {
    const { doc, item } = await open(`${M}&${q}`);
    check(item.disabled && item.getAttribute("aria-checked") === "false" && !doc.querySelector("#r-voices-why").hidden && doc.querySelector("#r-voices-why").textContent === why,
      `${q}: it can't be pressed and says why: ` + doc.querySelector("#r-voices-why").textContent);
  }
  {
    const { window, doc, gone } = await open(`${M}&audio=deleted`);
    check(!gone.hidden && /^Audio deleted on \d+ \w+ \d{4}, as set in Settings\.$/.test(gone.textContent), "audio a keep time deleted: one line with the date: " + gone.textContent);
    let asked = ""; window.confirm = (t) => { asked = t; return false; };
    doc.querySelector("#r-delete").click(); await sleep(60);
    check(asked === "Delete this transcript? This can't be undone.", "Delete doesn't mention audio that isn't there: " + asked);
  }
  {
    const none = await open(`${M}&audio=none`);
    check(none.gone.hidden, "no audio for another reason: nothing is said");
    const { window, doc, gone } = await open(M);
    let asked = ""; window.confirm = (t) => { asked = t; return false; };
    doc.querySelector("#r-delete").click(); await sleep(60);
    check(gone.hidden && asked === "Delete this transcript and its audio? This can't be undone.", "with audio there is no line, and Delete mentions it: " + asked);
    const api = window.__ecoscribe.api, orig = api.get_session;  // it goes while the page is open
    api.get_session = async (n) => { const o = await orig(n); return { ...o, session: { ...o.session, audio: false, audio_removed: "2026-10-20T10:00:00" } }; };
    doc.querySelector("#r-delete").click(); await sleep(60);
    check(asked === "Delete this transcript? This can't be undone." && !gone.hidden, "audio that went while the page was open: the question and the line follow");
  }
  for (const [what, q] of [["a live meeting", "page=reuniones/2026-10-05_1400_retro&rec=1&audio=deleted"], ["a file being written down", "page=reuniones/2026-10-05_1130_podcast&audio=deleted"], ["a failed one", "page=reuniones/2026-10-03_1000_fallo&audio=deleted"]]) {
    const { gone, doc } = await open(q);
    check(gone.hidden && !doc.querySelector("#r-detail-view").hidden, `${what} says nothing about audio`);
  }
}
{ // Linux: a select opens a list drawn in the page (dictado-bbjb); Windows and the Mac keep the native one
  const { window, doc, errors } = await load("page=ajustes&sec=meetings&linux=1");
  for (let i = 0; i < 40 && !doc.querySelector("#f-meet-mode option"); i++) await sleep(25);
  const sel = doc.querySelector("#f-meet-mode");
  let changed = 0; sel.addEventListener("change", () => changed++);
  sel.dispatchEvent(new window.MouseEvent("mousedown", { bubbles: true, cancelable: true }));
  const menu = doc.querySelector(".sel-menu");
  check(menu && [...menu.querySelectorAll(".sel-opt")].map((o) => o.textContent).join("|") === "Ask|Start by itself|Don't detect"
    && menu.querySelector(".sel-opt.cur").textContent === "Ask", "a click on a select opens the page's own list, the current one marked");
  menu.querySelectorAll(".sel-opt")[2].click(); await sleep(10);
  check(!doc.querySelector(".sel-menu") && sel.value === "off" && changed === 1 && !doc.querySelector("#savebar").hidden,
    "picking an option sets the select, fires change once and closes the list");
  sel.focus(); sel.dispatchEvent(new window.KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
  doc.dispatchEvent(new window.KeyboardEvent("keydown", { key: "ArrowUp", bubbles: true }));
  doc.dispatchEvent(new window.KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
  check(sel.value === "auto" && changed === 2 && !doc.querySelector(".sel-menu"), "the keys work: Enter opens, arrows move, Enter picks");
  sel.dispatchEvent(new window.MouseEvent("mousedown", { bubbles: true, cancelable: true }));
  doc.body.dispatchEvent(new window.MouseEvent("mousedown", { bubbles: true, cancelable: true }));
  check(!doc.querySelector(".sel-menu") && sel.value === "auto", "a click outside closes it with nothing changed");
  check(errors.length === 0, "no errors");
  const win = await load("page=ajustes&sec=meetings");
  for (let i = 0; i < 40 && !win.doc.querySelector("#f-meet-mode option"); i++) await sleep(25);
  win.doc.querySelector("#f-meet-mode").dispatchEvent(new win.window.MouseEvent("mousedown", { bubbles: true, cancelable: true }));
  check(!win.doc.querySelector(".sel-menu"), "not on Linux: the native list, no page list");
}
{ // dictado-uwga: the window tells Python the page it shows, so a Linux install reopens it there
  const { window, errors } = await load("page=reuniones");
  for (let i = 0; i < 60 && !window.__remembered; i++) await sleep(25);
  check(window.__remembered === "reuniones", "remembers Meetings: " + window.__remembered);
  await window.__ecoscribe.openSession("2026-10-05_1130_podcast"); await sleep(1100);
  check(window.__remembered === "reuniones/2026-10-05_1130_podcast", "an open meeting is remembered as that meeting: " + window.__remembered);
  window.document.querySelector("#r-back").click(); await sleep(1100);
  check(window.__remembered === "reuniones", "back to the list: Meetings again: " + window.__remembered);
  await window.__ecoscribe.show("ajustes");
  check(window.__remembered === "ajustes", "Settings at once: " + window.__remembered);
  check(errors.length === 0, "no errors");
}
{ // dictado-gb25: the app isn't running: the Meetings page shows no live card from it, and offers Start
  const { window, doc, errors } = await load("page=reuniones&state=stopped");
  for (let i = 0; i < 60 && (doc.querySelector("#r-off")?.hidden ?? true); i++) await sleep(25);
  const off = doc.querySelector("#r-off");
  check(doc.querySelector("#r-now").hidden && !!off && !off.hidden, "stopped: no Recording card, the stopped card instead");
  check(doc.querySelector("#r-off-title")?.textContent === "Ecoscribe isn't running"
    && doc.querySelector("#r-off-line")?.textContent === "Start it to finish saving the meeting.", "the stopped card says it, and that a meeting waits: " + doc.querySelector("#r-off-line")?.textContent);
  check(!!off && !off.querySelector(".r-now-wave, .r-rec-dot, #r-now-stop, #r-now-open"), "the stopped card has no waveform, red dot, Watch live or Stop");
  check(doc.querySelector("#r-start").disabled && doc.querySelector("#r-start").title === "Start Ecoscribe first", "Record meeting is off while stopped, and says why");
  const b = doc.querySelector("#r-off-start");
  check(b?.textContent === "Start Ecoscribe" && !b.disabled, "the stopped card offers Start Ecoscribe");
  b?.click(); await sleep(50);
  check(window.__started === 1 && b.disabled && doc.querySelector("#toast").textContent === "Starting Ecoscribe…", "Start Ecoscribe starts the app, once");
  check(errors.length === 0, "no errors");
  const quiet = await load("page=reuniones&state=stopped&rec=0");
  const api = quiet.window.__ecoscribe.api, list = api.list_sessions;
  api.list_sessions = async (q, t) => { const o = await list(q, t); return { ...o, state: { ...o.state, left: false } }; };
  await sleep(1100);
  check(quiet.doc.querySelector("#r-off-line")?.textContent === "Start it to record meetings. Your meetings are kept.",
    "nothing mid-way: the card says the meetings are kept: " + quiet.doc.querySelector("#r-off-line")?.textContent);
  const run = await load("page=reuniones");
  for (let i = 0; i < 60 && run.doc.querySelector("#r-now").hidden; i++) await sleep(25);
  check(!run.doc.querySelector("#r-now").hidden && (run.doc.querySelector("#r-off")?.hidden ?? true)
    && run.doc.querySelector("#r-now-title").textContent === "Recording" && run.doc.querySelector("#r-start").title === "",
    "running: the Recording card as before, no stopped card");
}
{ // dictado-gb25: meetings left mid-way read Paused while the app isn't running; their page has no live controls
  const { doc, errors } = await load("page=reuniones&state=stopped");
  for (let i = 0; i < 60 && !doc.querySelector("#r-list .r-row"); i++) await sleep(25);
  const chipOf = (name) => doc.querySelector(`#r-list .r-row[data-name="${name}"] .r-chip`);
  const rec = chipOf("2026-10-05_1400_retro"), file = chipOf("2026-10-05_1130_podcast");
  check(rec?.textContent === "Paused" && file?.textContent === "Paused", "the recording meeting and the running file read Paused: " + rec?.textContent + " / " + file?.textContent);
  check(rec?.title === "Ecoscribe isn't running. It goes on when Ecoscribe starts.", "Paused says why on hover");
  check(![...doc.querySelectorAll("#r-list .r-chip")].some((c) => /Recording|Saving|Transcribing/.test(c.textContent)), "no row reads Recording, Saving or Transcribing");
  check(chipOf("2026-10-03_1000_fallo")?.textContent === "Failed", "a failed meeting keeps its chip");
  check(errors.length === 0, "no errors");
  const page = await load("page=reuniones/2026-10-05_1400_retro&state=stopped");
  for (let i = 0; i < 80 && !page.doc.querySelector("#r-segs li"); i++) await sleep(25);
  const pd = page.doc, shown = (sel) => !!pd.querySelector(sel) && !pd.querySelector(sel).hidden;
  check(pd.querySelector("#r-d-status").textContent === "Paused", "the open meeting reads Paused: " + pd.querySelector("#r-d-status").textContent);
  check(!shown("#r-d-live-actions") && !shown("#r-src") && !shown("#r-d-progress"), "a paused meeting has no Stop, language picker, sources or progress");
  check(shown("#r-d-paused") && /^Paused: Ecoscribe isn't running\. It goes on when Ecoscribe starts\.$/.test(pd.querySelector("#r-d-paused .r-live-note")?.textContent || "")
    && pd.querySelector("#r-d-paused-start")?.textContent === "Start Ecoscribe", "the paused line says it and offers Start Ecoscribe");
  check(pd.querySelectorAll("#r-segs li").length > 0, "the text already written stays readable");
  pd.querySelector("#r-d-paused-start")?.click(); await sleep(50);
  check(page.window.__started === 1 && pd.querySelector("#r-d-paused-start").disabled, "Start Ecoscribe on the paused page starts the app");
  const file2 = await load("page=reuniones/2026-10-05_1130_podcast&state=stopped");
  for (let i = 0; i < 60 && (file2.doc.querySelector("#r-d-paused")?.hidden ?? true); i++) await sleep(25);
  check(!(file2.doc.querySelector("#r-d-paused")?.hidden ?? true) && file2.doc.querySelector("#r-d-progress").hidden, "a paused file shows the paused line, no moving percentage");
  check(page.errors.length === 0 && file2.errors.length === 0, "no errors");
}
{ // dictado-gb25: the sidebar's Stopped card offers Start on History, Settings and Insights; Home keeps its hero button
  const shownBtn = (d) => { const x = d.querySelector("#side-start"); return !!x && !x.hidden && x.textContent === "Start Ecoscribe"; };
  for (const q of ["page=historial", "page=ajustes", "page=insights&insights=1"]) {
    const { window, doc, errors } = await load(q + "&state=stopped");
    for (let i = 0; i < 60 && !shownBtn(doc); i++) await sleep(25);
    check(shownBtn(doc), `${q} stopped: the sidebar offers Start Ecoscribe`);
    doc.querySelector("#side-start")?.click(); await sleep(50);
    check(window.__started === 1 && doc.querySelector("#side-start")?.disabled === true, `${q}: the sidebar's Start starts the app`);
    const run = await load(q);
    await sleep(200);
    check(!shownBtn(run.doc), `${q} running: no Start button in the sidebar`);
    check(errors.length === 0 && run.errors.length === 0, "no errors");
  }
  const { window: hw, doc: home } = await load("page=inicio&state=stopped");
  await sleep(200);
  check(!shownBtn(home) && home.querySelector("#hero-actions button")?.textContent === "Start Ecoscribe", "Home: the hero's Start only, as before");
  await hw.__ecoscribe.show("historial");
  check(shownBtn(home), "leaving Home for History shows the sidebar's Start at once");
}
{ // dictado-gb25: an open window follows the app stopping and starting again within 3 s, without reopening
  const until = async (f) => { for (let i = 0; i < 60 && !f(); i++) await sleep(50); return f(); };  // 3 s at most
  const vis = (d, sel) => !!d.querySelector(sel) && !d.querySelector(sel).hidden;
  const recChip = (d) => d.querySelector('#r-list .r-row[data-name="2026-10-05_1400_retro"] .r-chip')?.textContent;
  for (const search of [false, true]) {
    const { window, doc, errors } = await load("page=reuniones");
    await until(() => vis(doc, "#r-now"));
    const where = search ? "with the search box focused" : "on the list";
    if (search) { doc.querySelector("#r-search").focus(); check(doc.activeElement === doc.querySelector("#r-search"), "the search box has focus"); }
    window.__demoState = "stopped";
    check(await until(() => !vis(doc, "#r-now") && vis(doc, "#r-off") && recChip(doc) === "Paused"),
      `${where}: the app stops, the live card goes and the stopped card shows, rows Paused: ` + recChip(doc));
    window.__demoState = "ready";
    check(await until(() => vis(doc, "#r-now") && !vis(doc, "#r-off") && recChip(doc) === "Recording"),
      `${where}: the app is back, the live card returns and Paused goes: ` + recChip(doc));
    check(errors.length === 0, "no errors");
  }
  const { window, doc, errors } = await load("page=reuniones/2026-10-05_1400_retro");
  await until(() => vis(doc, "#r-d-live-actions"));
  window.__demoState = "stopped";
  check(await until(() => vis(doc, "#r-d-paused") && !vis(doc, "#r-d-live-actions") && doc.querySelector("#r-d-status").textContent === "Paused"),
    "on the open meeting: the app stops, the page turns Paused with no Stop");
  window.__demoState = "ready";
  check(await until(() => !vis(doc, "#r-d-paused") && vis(doc, "#r-d-live-actions") && doc.querySelector("#r-d-status").textContent === "Recording"),
    "on the open meeting: the app is back, Stop and Recording return");
  check(errors.length === 0, "no errors");
}
{ // dictado-gb25: with the search box focused the list is searched again only when the app stops or starts, not every second
  const until = async (f) => { for (let i = 0; i < 60 && !f(); i++) await sleep(50); return f(); };
  const { window, doc, errors } = await load("page=reuniones");
  await until(() => !doc.querySelector("#r-now").hidden);
  doc.querySelector("#r-search").focus();
  const api = window.__ecoscribe.api, list = api.list_sessions;
  let calls = 0;
  api.list_sessions = async (q, t) => { calls += 1; return list(q, t); };
  await sleep(2300);
  check(calls === 0, "search box focused, nothing changed: the meetings aren't searched again: " + calls);
  window.__demoState = "stopped";
  await until(() => !doc.querySelector("#r-off").hidden);
  await sleep(1200);
  check(calls === 1, "the app stops: the rows are read once: " + calls);
  check(errors.length === 0, "no errors");
}
{ // dictado-gb25: a row's tag box is open: the list isn't rebuilt, but the live card and the chips still follow the app
  const until = async (f) => { for (let i = 0; i < 60 && !f(); i++) await sleep(50); return f(); };
  const { window, doc, errors } = await load("page=reuniones");
  await until(() => doc.querySelector("#r-list .r-row") && !doc.querySelector("#r-now").hidden);
  const add = doc.querySelector("#r-list .r-row .r-row-tag-add");
  add?.click(); await sleep(50);
  const box = doc.activeElement;
  check(box?.tagName === "INPUT" && !!box.closest("#r-list"), "a row's tag box is open and has focus");
  box.value = "pla";
  const recChip = () => doc.querySelector('#r-list .r-row[data-name="2026-10-05_1400_retro"] .r-chip')?.textContent;
  window.__demoState = "stopped";
  check(await until(() => doc.querySelector("#r-now").hidden && !doc.querySelector("#r-off").hidden && recChip() === "Paused"),
    "tag box open: the app stops, the live card goes and the stopped card shows, rows Paused: " + recChip());
  check(box.isConnected && doc.activeElement === box && box.value === "pla", "the open tag box keeps its text and focus");
  check(errors.length === 0, "no errors");
}
{ // dictado-gb25: a start that never comes up: every Start Ecoscribe button can be pressed again after 10 s
  for (const [q, sel] of [["page=reuniones", "#r-off-start"], ["page=reuniones/2026-10-05_1400_retro", "#r-d-paused-start"], ["page=historial", "#side-start"]]) {
    const { window, doc, errors } = await load(q + "&state=stopped");
    const b = doc.querySelector(sel);
    for (let i = 0; i < 60 && b.closest("[hidden]"); i++) await sleep(25);
    const real = window.setTimeout, late = [];
    window.setTimeout = (f, ms, ...a) => (ms === 10000 ? late.push(f) : real(f, ms, ...a));
    b.click(); await sleep(50);
    check(b.disabled && late.length === 1, `${sel}: off right after the press`);
    late.forEach((f) => f());
    check(!b.disabled, `${sel}: still stopped 10 s later, it can be pressed again`);
    window.setTimeout = real;
    check(errors.length === 0, "no errors");
  }
}
{ // dictado-9zeo.6: a device, model, language or key name is text in the page, whatever characters it has
  const { window, doc, errors } = await load("page=inicio");
  const odd = (n) => `${n} <img src=x onerror="window.__ran=1">" &amp; '<b>`;
  const api = window.__ecoscribe.api, get = api.get_settings, info = api.setup_info;
  const mic = odd("Mic");
  api.get_settings = async () => {
    const s = await get();
    s.options.mics = [{ value: "", label: odd("Default") }, { value: mic, label: mic }];
    s.options.all_languages = [...s.options.all_languages, { value: 'x"y', label: odd("Lang") }];
    s.values.languages += ',x"y'; s.values.hotkey = "f13+<img src=x onerror=1>";
    return s;
  };
  const model = { name: odd("m"), label: odd("Model"), use: odd("Use"), tag: odd("Tag"), size: 1e9, required: false, ready: true, disk: 1e9 };
  api.setup_info = async (l) => ({ ...(await info(l)), models: [model, { ...model, name: "n2", ready: false, checked: false }],
    permissions: [{ key: odd("key"), label: odd("Perm"), granted: false, ask: true }] });
  api.models_info = async () => ({ models: [model, { ...model, name: odd("m2"), ready: false }] });
  api.setup_models_progress = async () => ({ models: {}, running: false, error: odd("Error") });
  const marks = () => doc.querySelectorAll("[onerror]").length + doc.querySelectorAll("#s-mic b, #s-summary b, #s-perms b, #s-models b, #s-langs b, #m-rows b").length;
  const next = doc.querySelector("#s-next"), on = () => doc.querySelector(".sstep.on")?.dataset.step;
  const go = async (step) => { for (let i = 0; i < 80 && on() !== step; i++) { if (!next.disabled) next.click(); await sleep(50); } await sleep(50); };
  await window.__ecoscribe.openSetup(true);
  check(on() === "permissions" && doc.querySelector("#s-perms strong").textContent === odd("Perm"), "a permission's name shows as typed");
  check(doc.querySelector("#s-perms [data-perm]").dataset.perm === odd("key"), "its button keeps the exact key");
  await go("languages");
  check([...doc.querySelectorAll("#s-langs .s-lchip span")].some((e) => e.textContent === odd("Lang")), "a language's name shows as typed");
  check([...doc.querySelectorAll("#s-langs [data-x]")].some((b) => b.dataset.x === 'x"y'), "its remove button keeps the exact code");
  await go("models");
  check(doc.querySelector("#s-models strong").textContent.startsWith(odd("Model")) && doc.querySelector("#s-models [data-model]").dataset.model === odd("m")
    && doc.querySelector("#s-models .s-tag").textContent === odd("Tag"), "a model's name shows as typed, its box keeps the exact one");
  await go("mic");
  const sel = doc.querySelector("#s-mic");
  check(sel.options.length === 2 && sel.options[1].textContent === mic && sel.options[1].value === mic, "a mic's name shows as typed: " + sel.options[1]?.textContent);
  sel.value = mic; sel.dispatchEvent(new window.Event("change")); await sleep(50);
  check(sel.value === mic, "the mic can be picked");
  let sent = {};
  const save = api.save_settings;
  api.save_settings = async (x) => { Object.assign(sent, x); return save(x); };
  await go("shortcut");
  check(sent.mic === mic, "picking it saves the exact name: " + JSON.stringify(sent));
  await go("try");
  check(doc.querySelector("#s-try-sub .s-keyname").textContent === doc.querySelector("#s-key").textContent && !doc.querySelector("#s-try-sub img"), "the key's name is text in the try step");
  await go("done");
  const sum = doc.querySelector("#s-summary").textContent;
  check(on() === "done" && [mic, odd("Lang"), odd("Model"), odd("Perm")].every((t) => sum.includes(t)), "the summary shows every name as typed");
  check(doc.querySelectorAll("#s-summary kbd.key").length === 1, "the summary keeps its keycap");
  check(marks() === 0, "no name became part of the page's own code (setup)");
  window.__ecoscribe.closeSetup?.();
  await window.__ecoscribe.show("ajustes/models"); await sleep(200);
  const row = doc.querySelector("#m-rows .m-row");
  check(row && row.querySelector(".row-label").textContent.startsWith(odd("Model")) && row.querySelector("[data-del]").dataset.del === odd("m")
    && doc.querySelector("#m-rows .m-err").textContent.includes(odd("Error")), "Speech models shows names and errors as typed");
  check(marks() === 0 && !window.__ran, "no name became part of the page's own code (settings)");
  check(errors.length === 0, "no errors: " + errors.join("; "));
}
console.log(failed ? `\n${failed} FAILED` : "\nall ok");
process.exit(failed ? 1 : 0);
