// Reading the assistant's words aloud.
//
// Two voices: a natural one (a speech model on the server, see neuralvoice.js) and the device's own (the browser's speechSynthesis).
// speak() tries the natural voice and falls back to the device voice sentence by sentence, so a quota, a slow network or a blocked
// sound never leaves the visitor in silence. The text is first rewritten the way a person would say it (speech.js).
//
// The reply follows the language of the visitor (Hindi in Devanagari, Tamil in Tamil script, English...). A device voice has to
// match that script: an English voice reading Tamil is silent or garbage. When the device has no voice for the language, nothing
// is spoken (speak() returns false) and the text stays on screen.
import { prepareSpeech, splitForSpeech } from "./speech.js";
import { naturalVoiceAvailable, fetchClip, cachedClip, playClip, stopPlayback, getVoiceGender } from "./neuralvoice.js";

export { unlockAudio, getVoiceGender, setVoiceGender, getVoiceMode, setVoiceMode, naturalVoiceAvailable } from "./neuralvoice.js";

// One voice through a conversation.
// 1. The natural voice is made in larger pieces (each piece is its own recording, and the tone drifts a little between
//    recordings): a reply of up to ~220 characters is one piece, longer ones go in pieces of up to ~320.
// 2. Once the natural voice could not answer (Gemini's limit, a time-out) and the device voice took over, the device voice
//    keeps speaking for the next 5 minutes, instead of the two voices taking turns reply by reply.
export const NATURAL_SPLIT = { whole: 220, first: 140, max: 320 };
const STICKY_DEVICE_MS = 5 * 60 * 1000;
let deviceUntil = 0;
export function naturalVoiceNow() { return naturalVoiceAvailable() && Date.now() >= deviceUntil; }
export function _resetVoiceChoice() { deviceUntil = 0; }

const SCRIPTS = [
  ["hi", /[\u0900-\u097F]/g],   // Devanagari: Hindi, Marathi
  ["bn", /[\u0980-\u09FF]/g],
  ["pa", /[\u0A00-\u0A7F]/g],
  ["gu", /[\u0A80-\u0AFF]/g],
  ["or", /[\u0B00-\u0B7F]/g],
  ["ta", /[\u0B80-\u0BFF]/g],
  ["te", /[\u0C00-\u0C7F]/g],
  ["kn", /[\u0C80-\u0CFF]/g],
  ["ml", /[\u0D00-\u0D7F]/g],
];

const norm = (l) => String(l || "").replace("_", "-").toLowerCase();

// The language a reply is written in: { base: "hi", tag: "hi-IN" }. `preferred` is the visitor's voice language
// (for example "mr-IN"), used to tell Marathi from Hindi because both are written in Devanagari.
export function replyLanguage(text, preferred) {
  const t = String(text || "");
  const latin = (t.match(/[A-Za-z]/g) || []).length;
  let best = null;
  let bestCount = 0;
  for (const [base, rx] of SCRIPTS) {
    const n = (t.match(rx) || []).length;
    if (n > bestCount) { best = base; bestCount = n; }
  }
  if (!best || bestCount <= latin) return { base: "en", tag: "en-IN" };
  if (best === "hi" && norm(preferred).startsWith("mr")) return { base: "mr", tag: "mr-IN" };
  return { base: best, tag: `${best}-IN` };
}

// ---- which installed voice
// Newer "natural" / "online" / Google voices sound like a person; the old desktop ones (David, Zira, Heera...) and the
// novelty voices of Apple devices sound like a machine.
const OLD_DESKTOP = /microsoft (david|zira|mark|hazel|james|george|susan|richard|catherine|heera|hemant|kalpana|ravi|sean|linda)\b/i;
const NOVELTY = /espeak|compact|festival|mbrola|albert|bad news|bahh|bells|boing|bubbles|cellos|deranged|good news|hysterical|junior|pipe organ|trinoids|whisper|zarvox/i;

// One voice for the whole chat: a woman's. The natural voice is always a woman's (neuralvoice.js); the device voice has to be
// picked by name, because browsers do not say which voices are female. Names that are known women's voices win, names that are
// known men's voices lose; an unknown name (many Android voices) sits in between.
const FEMALE = /\bfemale\b|neerja|swara|heera|kalpana|zira|aria|jenny|sonia|libby|natasha|clara|emma|ava\b|michelle|pallavi|shruti|sapna|sobhana|tanishaa|dhwani|aarohi|vaani|lekha|veena|isha\b|samantha|karen|moira|tessa|fiona|victoria|allison|susan|kate\b|serena|google (हिन्दी|हिंदी|hindi|us english|bangla|বাংলা|தமிழ்|తెలుగు|ಕನ್ನಡ|മലയാളം|ગુજરાતી|ਪੰਜਾਬੀ|मराठी)/i;
const MALE = /\bmale\b|hemant|ravi\b|prabhat|madhur|rishi|david|mark\b|guy\b|ryan|thomas|daniel|alex\b|fred\b|arthur|aaron|valluvar|mohan|gagan|niranjan|manohar|bashkar|midhun|andrew|brian|christopher|eric\b|roger|steffan|william|kunal|aarav|prakash/i;

export function voiceGender(v) {
  const n = `${(v && v.name) || ""} ${(v && v.voiceURI) || ""}`;
  if (/\bmale\b/i.test(n) && !/\bfemale\b/i.test(n)) return "male";
  if (FEMALE.test(n)) return "female";
  if (MALE.test(n)) return "male";
  return "";
}

function score(v) {
  const n = `${v.name || ""} ${v.voiceURI || ""}`;
  let s = 0;
  const g = voiceGender(v);
  if (g === "female") s += 40;          // stronger than every sound-quality hint below
  if (g === "male") s -= 40;
  if (/natural|neural/i.test(n)) s += 10;
  if (/online/i.test(n)) s += 6;
  if (/google/i.test(n)) s += 5;
  if (/premium|enhanced/i.test(n)) s += 4;
  if (v.localService === false) s += 2;
  if (OLD_DESKTOP.test(n) && !/natural|online/i.test(n)) s -= 4;
  if (NOVELTY.test(n)) s -= 10;
  return s;
}
const rank = (v) => -score(v);

// The best installed voice for a language tag, or null. Several tags can be given in order of preference (English).
export function pickVoice(voices, ...tags) {
  const list = Array.isArray(voices) ? voices : [];
  const best = (group) => [...group].sort((a, b) => rank(a) - rank(b))[0];
  const found = [];       // the best voice for each tag, then for each language family, in order of preference
  for (const tag of tags) {
    const want = norm(tag);
    const exact = list.filter((v) => norm(v.lang) === want);
    if (exact.length) found.push(best(exact));
  }
  for (const tag of tags) {
    const base = norm(tag).split("-")[0];
    const family = list.filter((v) => norm(v.lang).split("-")[0] === base);
    if (family.length) found.push(best(family));
  }
  // a woman's voice in a slightly less preferred accent (en-GB instead of en-IN) beats a man's voice: one voice for the whole chat
  return found.find((v) => voiceGender(v) !== "male") || found[0] || null;
}

// The one device voice for English, Hinglish and Hindi, chosen once and then kept, so the accent never changes in a chat.
// A Hindi woman's voice comes first: it reads Hindi and English words alike, with the same Indian accent. Then an Indian
// English woman's voice. A British or American voice only when the device has nothing Indian.
let steadyPick = null;
export function steadyVoice(voices) {
  const list = Array.isArray(voices) ? voices : [];
  if (steadyPick && list.some((v) => v.name === steadyPick.name && v.lang === steadyPick.lang)) return steadyPick;
  const of = (tag, gender) => {
    const want = norm(tag);
    const group = list.filter((v) => (want.includes("-") ? norm(v.lang) === want : norm(v.lang).split("-")[0] === want)
      && (gender === undefined || voiceGender(v) === gender));
    return group.length ? [...group].sort((a, b) => rank(a) - rank(b))[0] : null;
  };
  const pick = of("hi-IN", "female") || of("en-IN", "female") || of("hi-IN", "") || of("en-IN", "")
    || of("en", "female") || of("hi-IN") || of("en-IN") || of("en") || null;
  if (pick) steadyPick = pick;
  return pick;
}
export function resetSteadyVoice() { steadyPick = null; }

export function canSpeak() {
  return typeof window !== "undefined" && "speechSynthesis" in window && typeof window.SpeechSynthesisUtterance !== "undefined";
}

function deviceCancel() {
  try { if (typeof window !== "undefined" && window.speechSynthesis) window.speechSynthesis.cancel(); } catch (e) { /* ignore */ }
}

// ---- what is being said right now
let current = null;      // the speech in progress: { cancel(), ended }
let engine = "";         // "natural" | "device" | "" (nothing spoken yet)
const GAP_MS = 140;      // the breath between two sentences

export function voiceEngine() { return engine; }

// Speaks the sentences one after the other with the device's own voice. Returns false (after finish(false)) when it can not.
function deviceVoiceFor(lang) {
  if (!canSpeak()) return { ok: false, voice: null };
  let voices = [];
  try { voices = window.speechSynthesis.getVoices() || []; } catch (e) { voices = []; }
  const steady = steadyVoice(voices);
  const voice = (lang.base === "en" || (lang.base === "hi" && steady && /^hi/i.test(steady.lang)))
    ? steady                                       // English, Hinglish and Hindi: the same voice, the same accent, every time
    : pickVoice(voices, lang.tag, lang.base);      // Tamil, Bengali...: only a voice of that language can read the script
  return { ok: !(lang.base !== "en" && voices.length && !voice), voice };
}

// Whether this device has its own voice for the language. A laptop usually has none for Tamil, Punjabi, Malayalam...:
// there only the natural voice can speak, so it is never swapped for the device voice.
export function deviceCanSpeak(lang) {
  return deviceVoiceFor(lang).ok;
}

function runDevice(chunks, lang, preferred, me, finish, started) {
  if (!canSpeak()) { finish(false); return false; }
  const synth = window.speechSynthesis;
  const { ok, voice } = deviceVoiceFor(lang);
  if (!ok) { finish(false); return false; }   // no voice for this language on this device
  let i = 0;
  const next = () => {
    if (me.dead) return;
    if (i >= chunks.length) { finish(true); return; }
    const piece = chunks[i];
    let moved = false;
    const advance = (ok) => {
      if (moved || me.dead) return;
      moved = true;
      clearTimeout(me.guard);
      if (!ok) { finish(false); return; }
      i += 1;
      if (i < chunks.length) me.timer = setTimeout(next, GAP_MS); else next();
    };
    try {
      const u = new window.SpeechSynthesisUtterance(piece);
      if (voice) u.voice = voice;
      u.lang = voice ? voice.lang : lang.tag;
      u.rate = lang.base === "en" ? 1 : 0.95;
      u.pitch = 1;
      u.volume = 1;
      u.onend = () => advance(true);
      u.onerror = () => advance(false);
      me.guard = setTimeout(() => advance(true), 2500 + piece.length * 95);     // some browsers forget to say they are done
      if (i === 0) { synth.cancel(); started("device"); }
      synth.speak(u);
    } catch (e) {
      finish(false);
    }
  };
  next();
  return true;
}

// The same with the natural voice. All the sentences are asked for at once, so the next one is ready when the last ends.
// What can not be played is spoken by the device voice instead, from that sentence on.
function runNatural(chunks, lang, preferred, who, me, finish, started) {
  const jobs = [];
  const ensure = (k) => {
    if (k < chunks.length && !jobs[k]) {
      jobs[k] = fetchClip(chunks[k], { lang: preferred || lang.tag, gender: who, timeoutMs: k === 0 ? 16000 : 20000, signal: me.ctrl ? me.ctrl.signal : undefined });
    }
    return jobs[k];
  };
  let i = 0;
  const device = async (from) => {
    // the next replies stay in this voice for a while (see NATURAL_SPLIT), but only in a language the device can speak
    if (deviceCanSpeak(lang)) deviceUntil = Date.now() + STICKY_DEVICE_MS;
    await waitForCue();                  // a "hmm" that is still playing is not talked over
    if (!me.dead) runDevice(chunks.slice(from), lang, preferred, me, finish, started);
  };
  const step = async () => {
    if (me.dead) return;
    if (i >= chunks.length) { finish(true); return; }
    ensure(i + 1);
    ensure(i + 2);
    let clip = await ensure(i);
    if (me.dead) return;
    // the reply already started in the natural voice: one more try before another voice takes over halfway through the answer
    // in a language the device can not speak (Tamil, Punjabi... on a laptop) there is no other voice: try again too
    if (!clip && (i > 0 || !deviceCanSpeak(lang)) && naturalVoiceAvailable()) {
      clip = await fetchClip(chunks[i], { lang: preferred || lang.tag, gender: who, timeoutMs: 12000, signal: me.ctrl ? me.ctrl.signal : undefined });
      if (me.dead) return;
    }
    if (!clip) { device(i); return; }
    await waitForCue();
    if (me.dead) return;
    me.play = playClip(clip, {
      onStart: () => {
        started("natural");              // announced when the sound really begins: a browser may refuse it
        if (i === 0) setTimeout(() => prefetchCues({ preferred, gender: who }), 1200);      // the natural voice works: get the "hmm" clips ready
      },
      onEnd: (ok) => {
        me.play = null;
        if (me.dead) return;
        if (!ok) { device(i); return; }
        i += 1;
        step();
      },
    });
  };
  ensure(0);
  ensure(1);
  step();
}

// Speaks `text` (or a list of lines, each made on its own so a line that comes again, "Got it.", is already in memory).
// Returns false (and calls onEnd(false) at once) when nothing can be spoken: empty text, no speech support, or a
// language this device has no voice for. Otherwise true. onEnd(spoken) is called once, even if the browser forgets to report the end.
// onStart(engine) is called when the first sound begins (and again if the other voice has to take over). gender: "female" | "male" (the natural voice; default: the visitor's choice).
export function speak(text, { onEnd, onStart, preferred, gender } = {}) {
  if (current) current.cancel();
  const me = { dead: false, ended: false, sounding: false, play: null, timer: null, guard: null, ctrl: typeof window !== "undefined" && typeof window.AbortController === "function" ? new window.AbortController() : null };
  const finish = (spoken) => {
    if (me.ended) return;
    me.ended = true;
    me.dead = true;
    clearTimeout(me.timer);
    clearTimeout(me.guard);
    if (current === me) current = null;
    if (onEnd) onEnd(spoken !== false);
  };
  me.cancel = () => {
    if (me.ended) return;
    me.dead = true;
    if (me.ctrl) { try { me.ctrl.abort(); } catch (e) { /* ignore */ } }
    if (me.play) me.play.stop();
    deviceCancel();
    finish(false);
  };
  let announced = "";
  const started = (kind) => {
    me.sounding = true;
    if (announced === kind) return;     // said once per voice: natural, and device if it has to take over
    announced = kind;
    engine = kind;
    if (onStart) { try { onStart(kind); } catch (e) { /* ignore */ } }
  };

  const lines = (Array.isArray(text) ? text : [text]).map(prepareSpeech).filter(Boolean);
  const body = lines.join(" ");
  if (!body) { finish(false); return false; }
  const lang = replyLanguage(body, preferred);
  current = me;
  if (naturalVoiceNow() || (naturalVoiceAvailable() && !deviceCanSpeak(lang))) {
    const pieces = lines.reduce((all, line) => all.concat(splitForSpeech(line, NATURAL_SPLIT)), []);
    runNatural(pieces, lang, preferred, gender || getVoiceGender(), me, finish, started);
    return true;
  }
  const chunks = lines.reduce((all, line) => all.concat(splitForSpeech(line)), []);
  return runDevice(chunks, lang, preferred, me, finish, started);
}

export function stopSpeaking() {
  if (current) current.cancel();
  if (cue.playing) stopPlayback();
  deviceCancel();
}

// Gets the sound of lines that will be needed soon (the next question of a form) ready while the visitor is still answering.
export function prefetchSpeech(texts, { preferred, gender } = {}) {
  if (!naturalVoiceAvailable()) return;
  const who = gender || getVoiceGender();
  (Array.isArray(texts) ? texts : [texts]).forEach((text) => {
    const line = prepareSpeech(text);
    if (!line) return;
    const lang = replyLanguage(line, preferred);
    splitForSpeech(line, NATURAL_SPLIT).slice(0, 2).forEach((piece) => { fetchClip(piece, { lang: preferred || lang.tag, gender: who, timeoutMs: 20000, shared: true }); });
  });
}

// ---- a short "hmm, one second" while a slow answer is on its way ----
// People fill a pause with a word; a silent phone line makes you wonder if anyone is there. The natural voice needs a few seconds to
// make a sentence, so the cue is played while the answer is thought of and while it is turned into sound. It is played only when the
// natural voice is on and the clip is ready (one is fetched at the first tap on the mic, the others after the first natural reply),
// not on every answer, and never over speech.
const CUES = {
  en: ["Hmm, one second.", "Okay, let me check.", "Sure, just a moment."],
  hi: ["हम्म, एक सेकंड।", "ठीक है, बस एक मिनट।", "जी, बस एक पल।"],
  mr: ["हम्म, एक सेकंद.", "ठीक आहे, बघते.", "हो, एक मिनिट."],
  bn: ["হুম, এক সেকেন্ড।", "ঠিক আছে, দেখছি।", "হ্যাঁ, এক মিনিট।"],
  pa: ["ਹੰਮ, ਇੱਕ ਸਕਿੰਟ।", "ਠੀਕ ਹੈ, ਦੇਖਦੀ ਹਾਂ।", "ਜੀ, ਬੱਸ ਇੱਕ ਮਿੰਟ।"],
  gu: ["હમ્મ, એક સેકન્ડ.", "સારું, જોઉં છું.", "હા, બસ એક મિનિટ."],
  ta: ["ம்ம், ஒரு நொடி.", "சரி, பார்க்கிறேன்.", "ஆம், ஒரு நிமிடம்."],
  te: ["హ్మ్, ఒక్క సెకను.", "సరే, చూస్తున్నాను.", "అవును, ఒక్క నిమిషం."],
  kn: ["ಹ್ಮ್, ಒಂದು ಸೆಕೆಂಡ್.", "ಸರಿ, ನೋಡುತ್ತೇನೆ.", "ಹೌದು, ಒಂದು ನಿಮಿಷ."],
  ml: ["ഹ്മ്, ഒരു സെക്കൻഡ്.", "ശരി, നോക്കട്ടെ.", "അതെ, ഒരു മിനിറ്റ്."],
};
// the "hmm" is in the visitor's language: Hindi, Marathi, Tamil...; English (and Hinglish, which listens as en-IN) otherwise
const cueSet = (preferred) => { const b = norm(preferred).slice(0, 2); return CUES[b] ? b : "en"; };
const cueLang = (set) => `${set}-IN`;
const cue = { playing: false, done: Promise.resolve(), release: () => {}, last: -1, cool: 0 };

function waitForCue() {
  if (!cue.playing) return Promise.resolve();
  return Promise.race([cue.done, new Promise((resolve) => setTimeout(resolve, 3500))]);
}

// Gets the clips ready (again, if the memory dropped one). A request that is already on its way is joined, not repeated.
// `count`: only the first few (the first tap on the mic asks for one, so the first answer does not queue behind them).
export function prefetchCues({ preferred, gender, count = CUES.en.length } = {}) {
  if (!naturalVoiceAvailable()) return;
  const set = cueSet(preferred);
  const who = gender || getVoiceGender();
  CUES[set].slice(0, count).forEach((text) => {
    if (cachedClip(text, { lang: cueLang(set), gender: who })) return;
    fetchClip(text, { lang: cueLang(set), gender: who, timeoutMs: 20000, shared: true });
  });
}

export function playThinkingCue({ preferred, gender } = {}) {
  if (!naturalVoiceNow() || cue.playing || (current && current.sounding)) return false;
  if (cue.cool > 0) { cue.cool -= 1; return false; }
  const set = cueSet(preferred);
  const who = gender || getVoiceGender();
  const all = CUES[set].map((text, i) => ({ i, blob: cachedClip(text, { lang: cueLang(set), gender: who }) }));
  if (all.some((o) => !o.blob)) prefetchCues({ preferred, gender: who });          // one was dropped from memory: get it back for next time
  const ready = all.filter((o) => o.blob && o.i !== cue.last);
  if (!ready.length) return false;
  const pick = ready[Math.floor(Math.random() * ready.length)];
  cue.last = pick.i;
  cue.cool = 1;                        // at most every other answer: a person does not say "hmm" every time
  cue.playing = true;
  cue.done = new Promise((resolve) => { cue.release = resolve; });
  playClip(pick.blob, { onEnd: () => { cue.playing = false; cue.release(); } });
  return true;
}
