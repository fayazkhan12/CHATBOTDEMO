// Hands-free voice input for DestinoWay.
import { createRecorderEngine, recorderSupported } from "./recorder.js";

// Wraps the browser SpeechRecognition API: stays on, restarts itself,
// sends a message after a short pause, pauses while the bot speaks.

export const VOICE_LANGS = [
  { code: "en-IN", label: "English" },
  { code: "hi-IN", label: "\u0939\u093f\u0928\u094d\u0926\u0940 \u00b7 Hindi" },
  { code: "pa-IN", label: "\u0a2a\u0a70\u0a1c\u0a3e\u0a2c\u0a40 \u00b7 Punjabi" },
  { code: "gu-IN", label: "\u0a97\u0ac1\u0a9c\u0ab0\u0abe\u0aa4\u0ac0 \u00b7 Gujarati" },
  { code: "mr-IN", label: "\u092e\u0930\u093e\u0920\u0940 \u00b7 Marathi" },
  { code: "bn-IN", label: "\u09ac\u09be\u0982\u09b2\u09be \u00b7 Bengali" },
  { code: "ta-IN", label: "\u0ba4\u0bae\u0bbf\u0bb4\u0bcd \u00b7 Tamil" },
  { code: "te-IN", label: "\u0c24\u0c46\u0c32\u0c41\u0c17\u0c41 \u00b7 Telugu" },
  { code: "kn-IN", label: "\u0c95\u0ca8\u0ccd\u0ca8\u0ca1 \u00b7 Kannada" },
  { code: "ml-IN", label: "\u0d2e\u0d32\u0d2f\u0d3e\u0d33\u0d02 \u00b7 Malayalam" },
];

const LANG_KEY = "dw_voice_lang";

export function pickDefaultLang() {
  try {
    const saved = window.localStorage.getItem(LANG_KEY);
    if (saved && VOICE_LANGS.some((l) => l.code === saved)) return saved;
  } catch (e) { /* storage unavailable */ }
  try {
    const prefix = String(window.navigator.language || "").slice(0, 2).toLowerCase();
    const hit = VOICE_LANGS.find((l) => l.code.slice(0, 2) === prefix);
    if (hit) return hit.code;
  } catch (e) { /* ignore */ }
  return "en-IN";
}

export function saveLang(code) {
  try { window.localStorage.setItem(LANG_KEY, code); } catch (e) { /* ignore */ }
}

// Inside a mobile app the chat runs in a WebView. Android's WebView has no speech recognition, and the iPhone's
// (WKWebView) shows webkitSpeechRecognition but it never hears anything. There the server listens instead (recorder.js).
export function isAppWebView(nav, win) {
  const w = win || (typeof window !== "undefined" ? window : {});
  const n = nav || w.navigator || {};
  if (w.ReactNativeWebView || w.flutter_inappwebview || w.webkit?.messageHandlers?.destinoway) return true;
  const ua = String(n.userAgent || "");
  if (/;\s*wv\)/.test(ua) || /DestinoWayApp/i.test(ua)) return true;                    // Android WebView, or the app says so
  if (/(iPhone|iPod|iPad)/i.test(ua) && /AppleWebKit/i.test(ua) && !/Safari\//i.test(ua)) return true;  // iPhone WKWebView
  return false;
}

// "server": always record and let the server listen (?mic=server in the URL, or window.DW_MIC = "server", to test it on a computer)
function micMode() {
  try {
    if (window.DW_MIC === "server" || window.DW_MIC === "browser") return window.DW_MIC;
    const q = new URLSearchParams(window.location.search).get("mic");
    if (q === "server" || q === "browser") return q;
  } catch (e) { /* ignore */ }
  return "";
}

function getSR() {
  if (typeof window === "undefined") return null;
  const mode = micMode();
  if (mode === "server") return null;
  if (mode !== "browser" && isAppWebView()) return null;
  return window.SpeechRecognition || window.webkitSpeechRecognition || null;
}

export function voiceSupported() {
  return !!getSR() || recorderSupported();
}

// Phones and tablets. Their recognisers behave differently from desktop Chrome:
//  - Android Chrome in continuous mode repeats what was already said in every new result ("mujhe mujhe jaipur mujhe jaipur hotel")
//  - iPhone / iPad Safari has no real continuous mode, and may refuse to start again without a tap
// so on a phone one sentence is one recognition session, and the session ends by itself when the visitor stops talking.
export function isMobileDevice(nav) {
  const n = nav || (typeof window !== "undefined" ? window.navigator : null);
  if (!n) return false;
  const ua = String(n.userAgent || "");
  if (/Android|iPhone|iPad|iPod|Mobile/i.test(ua)) return true;
  return /Macintosh/i.test(ua) && Number(n.maxTouchPoints || 0) > 1;        // iPadOS says it is a Mac
}

// The text of a result list. A piece that repeats the text before it (Android) replaces it instead of being added to it.
export function joinResults(pieces) {
  let acc = "";
  for (const raw of pieces) {
    const p = String(raw || "").trim();
    if (!p) continue;
    const a = acc.toLowerCase();
    const q = p.toLowerCase();
    if (!acc) acc = p;
    else if (q.startsWith(a)) acc = p;                // "mujhe jaipur" then "mujhe jaipur me hotel"
    else if (a.endsWith(q) || a.includes(q)) continue; // the same words again
    else acc = `${acc} ${p}`;
  }
  return acc;
}

// Set once the microphone has really worked on this page: a later refusal is then the browser wanting a tap, not a blocked mic.
let micWorked = false;

const STOP_MESSAGES = {
  denied: "Microphone access is blocked. Allow the microphone in your browser settings, or type your message.",
  "no-device": "No microphone was found on this device.",
  network: "Voice recognition lost its connection. Check your internet and try again.",
  idle: "I did not hear anything, so the mic turned off. Tap it and speak again.",
  tap: "Tap the mic to answer.",
  done: "",
  unstable: "Voice input keeps disconnecting on this device. Please type your message, or try Chrome.",
  lang: "This language is not available for voice in this browser. Pick another language.",
  unsupported: "Voice input is not supported here. Please type your message.",
  server: "Voice is busy right now. Please type your message, or try again in a minute.",
};

export function describeStop(reason) {
  return Object.prototype.hasOwnProperty.call(STOP_MESSAGES, reason) ? STOP_MESSAGES[reason] : "Voice mode stopped.";
}

// ---- deciding whether a spoken sentence is worth sending ----

const FILLERS = new Set([
  "hmm", "hm", "mm", "um", "umm", "uh", "uhh", "ah", "oh", "er", "huh",
  "haan", "han", "hanji", "accha", "acha", "achha", "theek", "thik", "ok", "okay",
  "yes", "no", "nahi", "nahin", "na", "ha", "so", "and", "the", "a",
]);

// One-word replies that make sense only while a conversation is going on.
const REPLY_WORDS = new Set([
  "yes", "no", "haan", "han", "nahi", "nahin", "ok", "okay", "theek", "thik",
  "confirm", "cancel", "done", "stop", "first", "second", "third", "cheapest",
  "pehla", "dusra", "doosra", "teesra", "sasta", "sabse", "one", "two", "three",
  "ek", "do", "teen",
  "\u0939\u093e\u0901", "\u0939\u093e\u0902", "\u0928\u0939\u0940\u0902", "\u0920\u0940\u0915",
  "\u0913\u0915\u0947", "\u092a\u0939\u0932\u093e", "\u0926\u0942\u0938\u0930\u093e",
  "\u0924\u0940\u0938\u0930\u093e",
  "\u0a39\u0a3e\u0a02", "\u0a28\u0a39\u0a40\u0a02", "\u0a2a\u0a39\u0a3f\u0a32\u0a3e",
  "\u0a26\u0a42\u0a1c\u0a3e", "\u0a24\u0a40\u0a1c\u0a3e",
]);

const GREETINGS = new Set([
  "hello", "hi", "hey", "namaste", "namaskar",
  "\u0928\u092e\u0938\u094d\u0924\u0947",
]);

// Sounds the recogniser hears when nobody said anything useful.
const NOISE = new Set(["hmm", "hm", "mm", "mmm", "um", "umm", "uh", "uhh", "ah", "aah", "oh", "er", "huh", "so", "and", "the", "a", "ha", "na"]);

export function normalizeUtterance(text) {
  return String(text || "")
    .replace(/[\u0964\u0965.,!?;:"']+/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

// active = a real conversation is already going on (not just the greeting).
// The visitor tapped the mic on purpose, so a single real word is an answer: a city ("Jaipur"), a number ("2"),
// a service ("hotels"). Only noise is dropped, and "yes / no / ok / first" count only when something was asked.
export function shouldSendUtterance(text, active) {
  const t = normalizeUtterance(text);
  if (!t || t.length > 500) return false;
  const words = t.toLowerCase().split(" ");
  if (words.length === 1) {
    const w = words[0];
    if (NOISE.has(w)) return false;
    if (GREETINGS.has(w)) return true;
    if (REPLY_WORDS.has(w)) return !!active;
    return w.length >= 2 || /\d/.test(w);
  }
  if (words.every((w) => NOISE.has(w))) return false;
  if (!active && words.every((w) => FILLERS.has(w))) return false;
  return true;
}

// ---- the engine ----

export function createVoiceEngine({
  lang,
  onInterim,
  onFinal,
  onStop,
  silenceMs = 1100,       // how long a pause ends what the visitor said: about the pause a person waits before answering
  idleMs = 120000,
  resumeDelayMs = 600,
  once = false,
  mobile = isMobileDevice(),
}) {
  const SR = getSR();
  if (!SR) return createRecorderEngine({ lang, onInterim, onFinal, onStop, silenceMs, idleMs, resumeDelayMs, once });
  const single = !!(once && mobile);      // one sentence per session (see isMobileDevice)

  let curLang = lang || "en-IN";
  let wantOn = false;
  let destroyed = false;
  let pausedExt = false;
  let hidden = false;
  let paused = false;
  let rec = null;
  let seen = 0;
  let base = 0;
  let lastText = "";
  let quickEnds = 0;
  let netErrors = 0;
  let startedAt = 0;
  let captureRetries = 0;
  let silenceTimer = null;
  let idleTimer = null;
  let restartTimer = null;
  let resumeTimer = null;

  const emitInterim = (t) => { try { onInterim && onInterim(t); } catch (e) { /* ignore */ } };

  function clearAll() {
    clearTimeout(silenceTimer);
    clearTimeout(idleTimer);
    clearTimeout(restartTimer);
    clearTimeout(resumeTimer);
  }

  function armIdle() {
    clearTimeout(idleTimer);
    idleTimer = setTimeout(() => finish("idle"), idleMs);
  }

  function flush() {
    clearTimeout(silenceTimer);
    const t = lastText.trim();
    lastText = "";
    base = seen;
    emitInterim("");
    if (t) {
      try { onFinal && onFinal(t); } catch (e) { /* ignore */ }
      if (once) finish("done");
    }
  }

  function dropRec() {
    const r = rec;
    rec = null;
    if (r) {
      r.onresult = null; r.onerror = null; r.onend = null; r.onaudiostart = null;
      try { r.abort(); } catch (e) { /* ignore */ }
    }
  }

  function teardown() {
    destroyed = true;
    wantOn = false;
    clearAll();
    dropRec();
    lastText = "";
    if (typeof document !== "undefined") document.removeEventListener("visibilitychange", onVisibility);
  }

  function finish(reason) {
    if (destroyed) return;
    teardown();
    emitInterim("");
    try { onStop && onStop(reason); } catch (e) { /* ignore */ }
  }

  function startRec() {
    if (destroyed || !wantOn || paused || rec) return;
    const r = new SR();
    rec = r;
    r.lang = curLang;
    r.continuous = !single;
    r.interimResults = true;
    r.maxAlternatives = 1;
    seen = 0;
    base = 0;

    r.onresult = (e) => {
      if (r !== rec) return;
      netErrors = 0;
      armIdle();
      micWorked = true;
      captureRetries = 0;
      const pieces = [];
      let final = e.results.length > 0;
      for (let i = base; i < e.results.length; i += 1) {
        pieces.push(e.results[i][0].transcript);
        if (!e.results[i].isFinal) final = false;
      }
      seen = e.results.length;
      lastText = joinResults(pieces);
      emitInterim(lastText);
      clearTimeout(silenceTimer);
      if (!lastText) return;
      // On a phone the recogniser itself decides that the sentence is over: send it at once, a short wait only for a late word.
      silenceTimer = setTimeout(flush, single && final ? 250 : silenceMs);
    };

    r.onaudiostart = () => { if (r === rec) micWorked = true; };

    r.onerror = (e) => {
      if (r !== rec) return;
      const code = e && e.error;
      if (code === "not-allowed" || code === "service-not-allowed") finish(micWorked ? "tap" : "denied");
      else if (code === "audio-capture") {
        // a phone that has just played the reply may need a moment before the mic is free again
        if (micWorked && captureRetries < 2) { captureRetries += 1; return; }
        finish(micWorked ? "tap" : "no-device");
      }
      else if (code === "language-not-supported") finish("lang");
      else if (code === "network") {
        netErrors += 1;
        if (netErrors >= 3) finish("network");
      }
      // no-speech / aborted: onend restarts the session
    };

    r.onend = () => {
      if (r !== rec) return;
      rec = null;
      if (lastText) flush();
      if (destroyed || !wantOn || paused) return;
      const lived = Date.now() - startedAt;
      quickEnds = lived < 1000 ? quickEnds + 1 : 0;
      if (quickEnds >= 5) { finish("unstable"); return; }
      const wait = captureRetries ? 600 : Math.min(250 * (quickEnds + 1), 1500);
      restartTimer = setTimeout(startRec, wait);
    };

    startedAt = Date.now();
    try {
      r.start();
    } catch (e) {
      rec = null;
      if (e && e.name === "NotAllowedError") { finish(micWorked ? "tap" : "denied"); return; }
      restartTimer = setTimeout(startRec, 500);
    }
  }

  function applyPause() {
    if (destroyed) return;
    clearTimeout(resumeTimer);
    const want = pausedExt || hidden;
    if (want) {
      paused = true;
      clearTimeout(silenceTimer);
      lastText = "";
      emitInterim("");
      dropRec();
    } else if (paused) {
      resumeTimer = setTimeout(() => {
        paused = false;
        startRec();
      }, resumeDelayMs);
    }
  }

  function onVisibility() {
    hidden = typeof document !== "undefined" && document.hidden === true;
    applyPause();
  }

  return {
    start() {
      if (destroyed || wantOn) return;
      wantOn = true;
      hidden = typeof document !== "undefined" && document.hidden === true;
      if (typeof document !== "undefined") document.addEventListener("visibilitychange", onVisibility);
      armIdle();
      if (hidden) { paused = true; return; }
      startRec();
    },
    setPaused(p) {
      pausedExt = !!p;
      applyPause();
    },
    setLang(code) {
      if (destroyed || !code || code === curLang) return;
      curLang = code;
      if (rec) {
        if (lastText) flush();
        dropRec();
        quickEnds = 0;
        if (wantOn && !paused) startRec();
      }
    },
    destroy() {
      teardown();
      emitInterim("");
    },
  };
}