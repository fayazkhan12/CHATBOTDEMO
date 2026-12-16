// The mic for places where the browser can not hear by itself: a mobile app's WebView (Android and iPhone),
// Firefox, and other browsers without speech recognition.
// It records the visitor, notices when they stop talking, and sends the recording to the chat server,
// which writes down what was said (POST /api/voice/transcribe). It has the same controls as the browser engine
// in voice.js: start, setPaused, setLang, destroy.

const API = `${(typeof process !== "undefined" && process.env && process.env.REACT_APP_BACKEND_URL) || ""}/api`;

const RATE = 16000;            // what speech needs; also keeps a sentence small (32 KB a second)
const MAX_SECONDS = 25;        // one turn; longer is sent as it is

// The level of the room is measured for the first moments, and speech is anything clearly louder than it.
export function makeVad({ silenceMs = 1100, minSpeechMs = 250 } = {}) {
  let floor = 0.004;
  let warm = 0;
  let speechMs = 0;
  let quietMs = 0;
  let talking = false;
  return {
    // rms of one block, ms the block lasts -> "quiet" | "speech" | "end"
    feed(rms, ms) {
      if (warm < 300) { warm += ms; floor = Math.max(floor * 0.8 + rms * 0.2, 0.002); return "quiet"; }
      const loud = rms > Math.max(0.012, floor * 3);
      if (!talking) {
        if (loud) { speechMs += ms; if (speechMs >= minSpeechMs) { talking = true; quietMs = 0; } }
        else { speechMs = Math.max(0, speechMs - ms); floor = floor * 0.95 + rms * 0.05; }
        return talking ? "speech" : "quiet";
      }
      if (loud) { quietMs = 0; return "speech"; }
      quietMs += ms;
      return quietMs >= silenceMs ? "end" : "speech";
    },
    get talking() { return talking; },
  };
}

// 16-bit mono WAV from float samples at `from` Hz, resampled to RATE.
export function toWav(chunks, from) {
  let n = 0;
  for (const c of chunks) n += c.length;
  const all = new Float32Array(n);
  let o = 0;
  for (const c of chunks) { all.set(c, o); o += c.length; }
  const ratio = from / RATE;
  const len = Math.max(0, Math.floor(all.length / ratio));
  const buf = new ArrayBuffer(44 + len * 2);
  const v = new DataView(buf);
  const w = (p, s) => { for (let i = 0; i < s.length; i += 1) v.setUint8(p + i, s.charCodeAt(i)); };
  w(0, "RIFF"); v.setUint32(4, 36 + len * 2, true); w(8, "WAVE"); w(12, "fmt ");
  v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, RATE, true); v.setUint32(28, RATE * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true);
  w(36, "data"); v.setUint32(40, len * 2, true);
  for (let i = 0; i < len; i += 1) {
    const a = Math.floor(i * ratio);
    const b = Math.min(all.length, Math.floor((i + 1) * ratio));
    let s = 0;
    for (let j = a; j < b; j += 1) s += all[j];
    const x = Math.max(-1, Math.min(1, b > a ? s / (b - a) : all[a] || 0));
    v.setInt16(44 + i * 2, x < 0 ? x * 0x8000 : x * 0x7fff, true);
  }
  return new Blob([buf], { type: "audio/wav" });
}

function audioContextClass() {
  if (typeof window === "undefined") return null;
  return window.AudioContext || window.webkitAudioContext || null;
}

export function recorderSupported() {
  return typeof navigator !== "undefined" && !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia) && !!audioContextClass();
}

async function send(blob, lang) {
  const res = await fetch(`${API}/voice/transcribe?lang=${encodeURIComponent(lang || "en-IN")}`, {
    method: "POST",
    headers: { "Content-Type": "audio/wav" },
    body: blob,
    credentials: "include",
  });
  if (res.status === 503) { const e = new Error("listen"); e.code = "listen"; throw e; }
  if (res.status === 429) { const e = new Error("busy"); e.code = "busy"; throw e; }
  if (!res.ok) { const e = new Error("network"); e.code = "network"; throw e; }
  const j = await res.json();
  return String((j && j.text) || "").trim();
}

export function createRecorderEngine({
  lang,
  onInterim,
  onFinal,
  onStop,
  silenceMs = 1100,
  idleMs = 120000,
  resumeDelayMs = 600,
  once = false,
  transport = send,
}) {
  if (!recorderSupported()) return null;
  const AC = audioContextClass();
  let curLang = lang || "en-IN";
  let destroyed = false;
  let wantOn = false;
  let pausedExt = false;
  let hidden = false;
  let stream = null;
  let ctx = null;
  let node = null;
  let src = null;
  let chunks = [];
  let vad = null;
  let recMs = 0;
  let busy = false;           // a recording is on its way to the server
  let idleTimer = null;
  let resumeTimer = null;
  let netErrors = 0;

  const say = (t) => { try { onInterim && onInterim(t); } catch (e) { /* ignore */ } };

  function armIdle() {
    clearTimeout(idleTimer);
    idleTimer = setTimeout(() => finish("idle"), idleMs);
  }

  function release() {
    try { if (node) { node.onaudioprocess = null; node.disconnect(); } } catch (e) { /* ignore */ }
    try { if (src) src.disconnect(); } catch (e) { /* ignore */ }
    try { if (stream) stream.getTracks().forEach((t) => t.stop()); } catch (e) { /* ignore */ }
    try { if (ctx && ctx.state !== "closed") ctx.close(); } catch (e) { /* ignore */ }
    node = null; src = null; stream = null; ctx = null; chunks = []; vad = null; recMs = 0;
  }

  function teardown() {
    destroyed = true;
    wantOn = false;
    clearTimeout(idleTimer);
    clearTimeout(resumeTimer);
    release();
    if (typeof document !== "undefined") document.removeEventListener("visibilitychange", onVisibility);
  }

  function finish(reason) {
    if (destroyed) return;
    teardown();
    say("");
    try { onStop && onStop(reason); } catch (e) { /* ignore */ }
  }

  async function deliver(list, rate) {
    busy = true;
    say("Understanding...");
    const langNow = curLang;
    let text = "";
    try {
      text = await transport(toWav(list, rate), langNow);
      netErrors = 0;
    } catch (e) {
      busy = false;
      if (destroyed) return;
      if (e && e.code === "listen") { finish("server"); return; }
      netErrors += 1;
      if (netErrors >= 2) { finish("network"); return; }
      say("");
      if (wantOn && !pausedExt && !hidden) open();
      return;
    }
    busy = false;
    if (destroyed) return;
    say("");
    if (text) {
      armIdle();
      try { onFinal && onFinal(text); } catch (e) { /* ignore */ }
      if (once) { finish("done"); return; }
    }
    if (wantOn && !pausedExt && !hidden) open();      // nothing was understood, or keep listening: the next sentence
  }

  function cut() {
    const list = chunks;
    const rate = ctx ? ctx.sampleRate : 48000;
    release();
    if (list.length) deliver(list, rate);
  }

  async function open() {
    if (destroyed || !wantOn || stream || busy) return;
    let s;
    try {
      s = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } });
    } catch (e) {
      const name = e && e.name;
      if (name === "NotAllowedError" || name === "SecurityError") finish("denied");
      else if (name === "NotFoundError" || name === "OverconstrainedError") finish("no-device");
      else finish("unsupported");
      return;
    }
    if (destroyed || !wantOn || pausedExt || hidden) { s.getTracks().forEach((t) => t.stop()); return; }
    stream = s;
    try {
      ctx = new AC();
      if (ctx.state === "suspended") { try { await ctx.resume(); } catch (e) { /* ignore */ } }
      src = ctx.createMediaStreamSource(s);
      node = ctx.createScriptProcessor(4096, 1, 1);
    } catch (e) {
      release();
      finish("unsupported");
      return;
    }
    vad = makeVad({ silenceMs });
    chunks = [];
    recMs = 0;
    const keepMs = 400;                   // a little sound from before the first loud moment, so the first word is not cut
    let before = [];
    say("");
    node.onaudioprocess = (ev) => {
      if (!vad) return;
      const data = ev.inputBuffer.getChannelData(0);
      const copy = new Float32Array(data);
      let sum = 0;
      for (let i = 0; i < copy.length; i += 1) sum += copy[i] * copy[i];
      const rms = Math.sqrt(sum / copy.length);
      const ms = (copy.length / ev.inputBuffer.sampleRate) * 1000;
      const was = vad.talking;
      const state = vad.feed(rms, ms);
      if (!vad.talking) {
        before.push(copy);
        let total = 0;
        for (let i = before.length - 1; i >= 0; i -= 1) { total += (before[i].length / ev.inputBuffer.sampleRate) * 1000; if (total > keepMs) { before = before.slice(i); break; } }
        return;
      }
      if (!was) { chunks = before.slice(); before = []; say("Hearing you..."); armIdle(); }
      chunks.push(copy);
      recMs += ms;
      if (state === "end" || recMs >= MAX_SECONDS * 1000) cut();
    };
    src.connect(node);
    node.connect(ctx.destination);        // a ScriptProcessor runs only while connected; it writes silence
  }

  function applyPause() {
    if (destroyed) return;
    clearTimeout(resumeTimer);
    if (pausedExt || hidden) { release(); say(""); return; }
    resumeTimer = setTimeout(() => { if (wantOn) open(); }, resumeDelayMs);
  }

  function onVisibility() {
    hidden = typeof document !== "undefined" && document.hidden === true;
    applyPause();
  }

  return {
    server: true,
    start() {
      if (destroyed || wantOn) return;
      wantOn = true;
      hidden = typeof document !== "undefined" && document.hidden === true;
      if (typeof document !== "undefined") document.addEventListener("visibilitychange", onVisibility);
      armIdle();
      if (!hidden) open();
    },
    setPaused(p) {
      const next = !!p;
      if (next === pausedExt) return;
      pausedExt = next;
      applyPause();
    },
    setLang(code) { if (code) curLang = code; },
    destroy() { teardown(); say(""); },
  };
}
