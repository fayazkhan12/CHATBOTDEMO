// The voice guides (bus seats and passengers, the checkout form, a hotel page, other pages) are written in English.
// A visitor who picked another language hears them in it: the lines of a turn are put into that language by the
// chat server (POST /api/voice/localize), once, and kept here and in this browser for the next time.
import { getChatLang } from "./chatstore";
import { pickDefaultLang } from "./voice";

const API = `${(typeof process !== "undefined" && process.env && process.env.REACT_APP_BACKEND_URL) || ""}/api`;
const KEY = "dw_guide_lines";
const mem = new Map();
let loaded = false;

function load() {
  if (loaded) return;
  loaded = true;
  try {
    const saved = JSON.parse(window.localStorage.getItem(KEY) || "{}");
    Object.entries(saved).forEach(([k, v]) => mem.set(k, v));
  } catch (e) { /* ignore */ }
}

function save() {
  try {
    const entries = Array.from(mem.entries()).slice(-400);
    window.localStorage.setItem(KEY, JSON.stringify(Object.fromEntries(entries)));
  } catch (e) { /* ignore */ }
}

// the language the guides speak: the chat's pick, else the mic language ("hi-IN" -> "hi")
export function guideLang() {
  const picked = getChatLang();
  if (picked && picked !== "auto") return picked;
  const v = String(pickDefaultLang() || "en-IN").slice(0, 2).toLowerCase();
  return v || "en";
}

// the mic language for a guide's question: the visitor's own, unless the answer has to be in English letters
// (a name, an email, a phone number, a code), which the booking needs as typed
export function guideListenLang(english) {
  return english ? "en-IN" : pickDefaultLang();
}

const ASK_IN_ENGLISH = "Please say it in English.";

export async function localizeLines(lines, lang = guideLang(), { english = false } = {}) {
  const list = (Array.isArray(lines) ? lines : [lines]).map((x) => String(x || ""));
  if (!lang || lang === "en") return list;
  load();
  // a question whose answer must be in English letters says so in the visitor's language (Hinglish already speaks English)
  const ask = english && lang !== "hinglish" ? [...list, ASK_IN_ENGLISH] : list;
  const missing = Array.from(new Set(ask.filter((x) => x.trim() && !mem.has(`${lang}|${x}`))));
  if (missing.length) {
    try {
      const res = await fetch(`${API}/voice/localize`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ lang, lines: missing.slice(0, 12) }),
      });
      if (res.ok) {
        const data = await res.json();
        (data.lines || []).forEach((dst, i) => { if (dst && dst !== missing[i]) mem.set(`${lang}|${missing[i]}`, dst); });
        save();
      }
    } catch (e) { /* the English line is said instead */ }
  }
  const out = list.map((x) => mem.get(`${lang}|${x}`) || x);
  if (english && lang !== "hinglish") {
    const hint = mem.get(`${lang}|${ASK_IN_ENGLISH}`);
    if (hint) out[out.length - 1] = `${out[out.length - 1]} ${hint}`;
  }
  return out;
}
