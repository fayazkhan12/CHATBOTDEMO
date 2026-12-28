// A small floating mic for the Detail and Checkout pages.
// Plain DOM so it needs no changes to the page markup.
import { createVoiceEngine, pickDefaultLang } from "./voice";
import { localizeLines, guideLang, guideListenLang } from "./voicelocal";
import { t, stopText } from "./i18n";
import { speak, stopSpeaking, unlockAudio, prefetchSpeech } from "./tts.js";
import { normalizeWords, isSkip, parseName, parsePhone, parseEmail, parseCity, parseAddress, phonePartial, emailPartial, explainCity, explainAddress } from "./voicecmd";

const FLOW_KEY = "dw_voice_flow";

// Set when the user got here by voice, so the next page starts listening by itself.
// markVoiceFlow("reserve") also tells the Detail page to reserve by itself.
export function markVoiceFlow(mode) {
  try {
    window.sessionStorage.setItem(FLOW_KEY, mode === "reserve" ? `reserve@${Date.now()}` : "1");
  } catch (e) { /* ignore */ }
}
function peekVoiceFlow() {
  try { return window.sessionStorage.getItem(FLOW_KEY) === "1"; } catch (e) { return false; }
}
// True once, and only if the reserve request is fresh (so an old one can never book by surprise).
export function takeReserveFlow() {
  try {
    const v = window.sessionStorage.getItem(FLOW_KEY) || "";
    if (v.indexOf("reserve@") !== 0) return false;
    window.sessionStorage.removeItem(FLOW_KEY);
    return Date.now() - Number(v.slice(8)) < 30000;
  } catch (e) { return false; }
}
function clearVoiceFlow() {
  try { window.sessionStorage.removeItem(FLOW_KEY); } catch (e) { /* ignore */ }
}

// Never the same acknowledgement twice in a row: a person does not say "Got it" after every answer.
const lastPick = {};
export function pick(key, list) {
  let i = Math.floor(Math.random() * list.length);
  if (list.length > 1 && i === lastPick[key]) i = (i + 1) % list.length;
  lastPick[key] = i;
  return list[i];
}
const GOT_IT = ["Got it.", "Okay.", "Thanks.", "Perfect.", "Alright."];

const MIC_SVG = '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="2" width="6" height="12" rx="3"/><path d="M5 11a7 7 0 0 0 14 0"/><path d="M12 18v4"/></svg>';

// getConfig() -> { onStart(), onText(text), maxTurns }
// A turn is { say?: string, listen?: boolean, lang?: string }.
function createDock(getConfig) {

  const root = document.createElement("div");
  root.className = "vdock";
  root.setAttribute("role", "region");
  root.setAttribute("aria-label", "Voice assistant");
  const note = document.createElement("div");
  note.className = "vdock-note";
  note.setAttribute("role", "status");
  note.hidden = true;
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "vdock-btn";
  btn.setAttribute("aria-label", "Voice assistant: tap and speak");
  btn.setAttribute("aria-pressed", "false");
  btn.innerHTML = MIC_SVG;
  root.appendChild(note);
  root.appendChild(btn);
  document.body.appendChild(root);

  let alive = true;
  let active = false;
  let engine = null;
  let turns = 0;
  let runId = 0;
  let timer = null;
  let speakTimer = null;

  // Prompts are spoken and the asked field is outlined, so no bubble covers the form.
  // Only real problems (mic blocked, no device...) show a short message.
  let toastTimer = null;
  const setNote = () => {};
  const toast = (t) => {
    clearTimeout(toastTimer);
    note.textContent = t || "";
    note.hidden = !t;
    if (t) toastTimer = setTimeout(() => { note.hidden = true; }, 6000);
  };
  const setListening = (on) => {
    btn.classList.toggle("listening", on);
    btn.setAttribute("aria-pressed", on ? "true" : "false");
  };

  function stopEngine() {
    if (engine) { const e = engine; engine = null; e.destroy(); }
    setListening(false);
  }

  function stopAll(msg) {
    runId += 1;
    active = false;
    clearTimeout(timer);
    clearTimeout(speakTimer);
    stopSpeaking();
    stopEngine();
    setNote(msg || "");
  }

  // The dock talks with the same voice as the chat (natural when it is on, the device's own otherwise).
  // `text` is a line or a list of lines ("Thanks." and the next question), each made on its own so it can come from memory.
  function say(text, cb, id) {
    let done = false;
    const fin = () => {
      if (done) return;
      done = true;
      clearTimeout(speakTimer);
      if (alive && id === runId) cb();
    };
    speakTimer = setTimeout(fin, 40000);        // speak() ends by itself; this only guards a voice that got stuck
    try {
      speak(text, { preferred: pickDefaultLang(), onEnd: fin });
    } catch (e) {
      fin();
    }
  }

  function runTurn(turn, id) {
    if (!alive || id !== runId) return;
    if (!turn) { active = false; return; }
    const next = () => {
      // the mic hears the visitor's language; a name, email, phone or code is heard in English letters (turn.english)
      const lang = turn.english ? guideListenLang(true) : (turn.lang && turn.lang !== "en-IN" ? turn.lang : guideListenLang(false));
      if (turn.listen) timer = setTimeout(() => listen(lang, id, turn.silenceMs), 300);
      else active = false;
    };
    if (turn.say) {
      const lang = guideLang();
      const english = !!turn.english && !!turn.listen;
      if (lang === "en") {
        setNote(turn.say);
        say(turn.parts || turn.say, next, id);
        if (turn.prefetch) prefetchSpeech(turn.prefetch, { preferred: pickDefaultLang() });      // the next question is made while the visitor answers
        return;
      }
      // the visitor's language: the lines are put into it first (kept after the first time), then said
      const lines = turn.parts ? [].concat(turn.parts) : [turn.say];
      localizeLines(lines, lang, { english }).then((own) => {
        if (!alive || id !== runId) return;
        setNote(own.join(" "));
        say(turn.parts ? own : own.join(" "), next, id);
      });
      if (turn.prefetch) {
        localizeLines([].concat(turn.prefetch), lang).then((own) => prefetchSpeech(own, { preferred: pickDefaultLang() }));
      }
    } else next();
  }

  function listen(lang, id, silenceMs) {
    if (!alive || id !== runId || engine) return;
    const cfg = getConfig() || {};
    if (turns >= (cfg.maxTurns || 14)) {
      active = false;
      setNote(t(guideLang(), "voiceEnded"));
      return;
    }
    turns += 1;
    let eng = null;
    eng = createVoiceEngine({
      lang: lang || pickDefaultLang(),
      once: true,
      idleMs: 12000,
      silenceMs: silenceMs || 1100,
      onInterim: (t) => { if (t) setNote(`\u201c${t}\u201d`); },
      onFinal: (text) => {
        const c = getConfig() || {};
        let turn = null;
        try {
          turn = c.onText ? c.onText(text) : null;
        } catch (e) {
          turn = { say: "Sorry, something went wrong. Could you try that again?", listen: false };      // said in the visitor's language
        }
        runTurn(turn, id);
      },
      onStop: (reason) => {
        if (engine !== eng) return;
        engine = null;
        setListening(false);
        if (reason === "idle") { active = false; }
        else if (reason && reason !== "done") { active = false; toast(stopText(guideLang(), reason)); }
      },
    });
    if (!eng) { active = false; toast(stopText(guideLang(), "unsupported")); return; }
    engine = eng;
    setListening(true);
    eng.start();
  }

  function start() {
    unlockAudio();             // this is a tap: the voice may talk from now on, also when nobody is tapping (Safari, iPhone)
    stopAll("");
    const id = runId;
    active = true;
    turns = 0;
    const cfg = getConfig() || {};
    let turn = { listen: true };
    try { if (cfg.onStart) turn = cfg.onStart(); } catch (e) { /* keep default */ }
    runTurn(turn, id);
  }

  btn.addEventListener("click", () => { if (active) stopAll(""); else start(); });

  let flowTimer = null;
  // Called whenever the page (or its voice owner) changes.
  function changed() {
    stopAll("");
    clearTimeout(flowTimer);
    if (peekVoiceFlow()) {
      flowTimer = setTimeout(() => { if (alive) { clearVoiceFlow(); start(); } }, 800);
    }
  }

  return {
    start,
    changed,
    destroy() {
      alive = false;
      clearTimeout(flowTimer);
      clearTimeout(toastTimer);
      stopAll("");
      if (root.parentNode) root.parentNode.removeChild(root);
    },
  };
}

// One shared dock for the whole app. A page can register its own commands with a higher
// priority; the app-wide commands (priority 0) are used when no page has its own.
const owners = [];
let sharedDock = null;

function topConfig() {
  let best = null;
  for (const o of owners) if (!best || o.priority >= best.priority) best = o;
  return best ? best.getConfig() : null;
}

export function mountDock(getConfig, priority = 1) {
  if (typeof document === "undefined") return { destroy() {}, start() {} };
  const owner = { getConfig, priority };
  owners.push(owner);
  if (!sharedDock) sharedDock = createDock(topConfig);
  sharedDock.changed();
  return {
    start() { if (sharedDock) sharedDock.start(); },
    destroy() {
      const i = owners.indexOf(owner);
      if (i >= 0) owners.splice(i, 1);
      if (!sharedDock) return;
      if (!owners.length) { sharedDock.destroy(); sharedDock = null; } else sharedDock.changed();
    },
  };
}

export function routeChanged() {
  if (sharedDock) sharedDock.changed();
}

// ---- guided form filling ----

export const CHECKOUT_VOICE_FIELDS = [
  { key: "name", ask: "What's your full name?", retry: "Sorry, I didn't catch that. Could you say your full name again?", parse: parseName, words: ["name", "naam"] },
  { key: "phone", ask: "And your mobile number? Take your time, digit by digit.", retry: "Hmm, that doesn't look like a ten digit mobile number. Could you say it again, digit by digit?", parse: parsePhone, dictation: true, partial: phonePartial, words: ["phone", "mobile", "number", "contact"] },
  { key: "email", ask: "What's your email address? Say at the rate and dot where needed.", retry: "I couldn't get a valid email. Could you try again? For example, name at the rate gmail dot com.", parse: parseEmail, dictation: true, partial: emailPartial, words: ["email", "mail"] },
  { key: "city", ask: "Which city are you in? Or just say skip.", retry: "Which city? Or say skip.", parse: parseCity, explain: explainCity, optional: true, words: ["city", "shehar"] },
  { key: "address", ask: "And your address? You can say skip if you like.", retry: "Could you say the address again? Or say skip.", parse: parseAddress, explain: explainAddress, dictation: true, optional: true, words: ["address", "pata"] },
];

export function highlightPay() {
  try {
    const b = document.querySelector('[data-testid="pay-btn"]');
    if (!b) return;
    b.classList.add("pay-attn");
    if (b.scrollIntoView) b.scrollIntoView({ behavior: "smooth", block: "center" });
    setTimeout(() => b.classList.remove("pay-attn"), 9000);
  } catch (e) { /* ignore */ }
}

// getOpts() -> { fields, onValue(key, value), onDone(), doneText, editText }
const FIELD_RX = {
  name: /name|naam/,
  phone: /phone|mobile|tel|contact/,
  email: /mail/,
  city: /city|shehar/,
  address: /address|pata|street/,
};

function guessField(key) {
  const rx = FIELD_RX[key];
  if (!rx) return null;
  const nodes = document.querySelectorAll("input, textarea");
  for (const el of nodes) {
    if (el.closest && el.closest(".vdock")) continue;
    let label = "";
    try { if (el.labels && el.labels[0]) label = el.labels[0].textContent; } catch (e) { /* ignore */ }
    const s = [el.type, el.name, el.id, el.getAttribute("data-testid"), el.placeholder, el.getAttribute("aria-label"), label].join(" ").toLowerCase();
    if (key === "name" && /mail|user/.test(s)) continue;
    if (rx.test(s)) return el;
  }
  return null;
}

// Outlines the field being asked about, so the screen shows where the answer goes.
function markField(f) {
  try {
    document.querySelectorAll(".vfield-attn").forEach((n) => n.classList.remove("vfield-attn"));
    if (!f) return;
    const el = f.el || guessField(f.key);
    if (!el) return;
    el.classList.add("vfield-attn");
    if (el.scrollIntoView) el.scrollIntoView({ behavior: "smooth", block: "center" });
  } catch (e) { /* ignore */ }
}

export function createFormGuide(getOpts) {
  let idx = 0;
  let fails = 0;
  let buf = "";
  let partials = 0;
  const fields = () => getOpts().fields;
  const DONE = () => getOpts().doneText || "That's everything. Please check the details on the screen, and tap Pay when you're ready.";
  const EDIT = () => getOpts().editText || "Everything's filled in. Say change, and the field name, to edit something, or tap Pay when you're ready.";
  // Phone numbers, emails and addresses come with pauses, so wait longer before cutting in.
  // `parts`: the same words as separate lines, so "Thanks." (always the same few words) and each question are cached on their own;
  // `prefetch`: lines that will be needed next, made while the visitor is answering.
  const T = (say, listen, extra) => {
    const f = fields()[idx];
    return { say, listen, lang: "en-IN", english: true, silenceMs: listen && f && f.dictation ? 3200 : undefined, ...(extra || {}) };
  };
  const askAt = (n) => { const x = fields()[n]; return x ? [x.ask] : []; };

  function advance(got) {
    const f = fields();
    if (idx >= f.length) {
      const o = getOpts();
      if (o.onDone) o.onDone();
      return T(DONE(), false);
    }
    const ack = got ? pick("got", GOT_IT) : "";
    const ask = f[idx].ask;
    return T(`${ack ? ack + " " : ""}${ask}`, true, { parts: ack ? [ack, ask] : [ask], prefetch: askAt(idx + 1) });
  }

  const inner = {
    start() {
      const f = fields();
      buf = ""; partials = 0;
      if (idx >= f.length) return T(EDIT(), true);
      const opening = idx === 0 ? "Sure, let's fill in your details." : "";
      const ask = f[idx].ask;
      return T(`${opening ? opening + " " : ""}${ask}`, true, { parts: opening ? [opening, ask] : [ask], prefetch: [...askAt(idx + 1), ...GOT_IT] });
    },
    handle(text) {
      const raw = String(text || "");
      const t = normalizeWords(raw);
      const f = fields();
      if (/\b(stop|cancel|exit|quit|band|ruko)\b/.test(t)) { buf = ""; return T("Okay, I've stopped. Tap the mic whenever you want to carry on.", false); }
      if (/\b(pay|payment|paisa|bhugtan)\b/.test(t)) return T("I'll leave the payment to you. Tap the Pay button when you're ready.", false);
      if (/\b(change|edit|correct|badlo|badal|galat|wrong)\b/.test(t)) {
        const j = f.findIndex((x) => x.words.some((w) => t.split(" ").includes(w)));
        if (j >= 0) { idx = j; fails = 0; buf = ""; partials = 0; return T(f[j].ask, true); }
      }
      if (/\b(repeat|again|dobara|once more)\b/.test(t) && idx < f.length) { buf = ""; partials = 0; return T(f[idx].ask, true); }
      if (idx >= f.length) return T(EDIT(), false);
      const cur = f[idx];
      if (cur.optional && isSkip(t)) { idx += 1; fails = 0; buf = ""; partials = 0; return advance(false); }
      const joined = cur.dictation ? `${buf} ${raw}`.trim() : raw;
      const v = cur.parse(joined);
      if (v == null) {
        if (cur.dictation && cur.partial && partials < 4) {
          const hint = cur.partial(joined);
          if (hint) { buf = joined; partials += 1; return T(hint, true); }
        }
        buf = ""; partials = 0;
        fails += 1;
        if (fails >= 3) {
          fails = 0;
          idx += 1;
          if (idx >= f.length) return T("Sorry, I'm not catching that. Could you type it in, and then tap the button?", false);
          return T("Sorry, I'm having trouble hearing that one. Could you type it in? Then tap the mic and we'll carry on.", false);
        }
        return T((cur.explain && cur.explain(joined)) || cur.retry, true);
      }
      buf = ""; partials = 0;
      getOpts().onValue(cur.key, v);
      idx += 1;
      fails = 0;
      return advance(true);
    },
  };

  const mark = () => {
    const f = fields();
    markField(idx < f.length ? f[idx] : null);
  };
  return {
    start() { const r = inner.start(); mark(); return r; },
    handle(text) { const r = inner.handle(text); mark(); return r; },
  };
}
