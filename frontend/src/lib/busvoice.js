// The voice guide of a live bus page: seats, boarding / dropping point, a traveller per seat, the contact, then reserve.
// Plain functions (no React, no browser APIs), so they are tested with node (tests/busvoice.test.mjs).
//
//   seatsFromSpeech(text, seats, need, picked) -> { pick: [names] } | { why: "what to say back" }
//   pointFromSpeech(text, points)               -> point id | null
//   travellerFromSpeech(text)                   -> { title?, first_name?, last_name?, age? }
//   createBusGuide(get, act)                    -> { start(), handle(text) } -> { say, listen, lang, silenceMs? }

import { normalizeWords, parseEmail, parsePhone, phonePartial, isBackIntent, isReserveIntent } from "./voicecmd.js";

const NUM_WORDS = {
  one: 1, ek: 1, two: 2, do: 2, three: 3, teen: 3, four: 4, char: 4, chaar: 4, five: 5, paanch: 5, panch: 5, six: 6, chhe: 6,
  first: 1, pehla: 1, pehli: 1, pehle: 1, second: 2, dusra: 2, dusri: 2, dusre: 2, doosra: 2, third: 3, teesra: 3, teesri: 3,
  fourth: 4, chautha: 4, chauthi: 4, fifth: 5, last: -1, aakhri: -1, akhri: -1,
};
const COUNT_WORDS = { one: 1, ek: 1, two: 2, do: 2, dono: 2, three: 3, teen: 3, four: 4, char: 4, chaar: 4, five: 5, paanch: 5, six: 6, chhe: 6 };

function low(t) { return normalizeWords(t); }
const has = (t, rx) => rx.test(t);

// ---- seats ----
const ANY = /\b(any|koi bhi|koi si|kuch bhi|aap (?:chun|choose|select|de) ?(?:lo|do|dijiye)?|you (?:choose|pick)|best|achhi|acchi|kahin bhi)\b/;
const CHEAP = /\b(sabse sast[aie]|cheapest|sasti|sasta|kam (?:price|daam|wali))\b/;
const UPPER = /\b(upar|upper|ooper|upar wali|top)\b/;
const LOWER = /\b(neeche|niche|lower|neeche wali|bottom)\b/;
const WINDOW = /\b(window|khidki|khirki)\b/;
const SLEEPER = /\b(sleeper|berth|let ?ke|letne)\b/;
const SEATER = /\b(seater|baith ?ke|baithne)\b/;
const TOGETHER = /\b(saath|sath|together|paas paas|pass pass|ek saath|next to each other|adjacent)\b/;
const LADIES = /\b(ladies|lady|mahila|women|female)\b/;
const CHANGE_SEAT = /\b(change|badal|badlo|doosri|dusri|other|hatao)\b.*\b(seat|seats|seet)\b|\b(seat|seats)\b.*\b(change|badal|badlo|hatao)\b/;

function windowCols(seats) {
  const byDeck = {};
  for (const s of seats) {
    if (!Number.isFinite(s.col)) continue;
    const d = s.upper ? "u" : "l";
    byDeck[d] = byDeck[d] || { min: s.col, max: s.col };
    byDeck[d].min = Math.min(byDeck[d].min, s.col);
    byDeck[d].max = Math.max(byDeck[d].max, s.col);
  }
  return (s) => { const d = byDeck[s.upper ? "u" : "l"]; return !!d && Number.isFinite(s.col) && (s.col === d.min || s.col === d.max); };
}

function adjacent(free, need) {
  // `need` free seats side by side: same deck, same row, consecutive columns (or a block of the seat list in order)
  const rows = {};
  for (const s of free) {
    if (!Number.isFinite(s.row) || !Number.isFinite(s.col)) continue;
    const k = `${s.upper ? "u" : "l"}${s.row}`;
    (rows[k] = rows[k] || []).push(s);
  }
  for (const list of Object.values(rows)) {
    list.sort((a, b) => a.col - b.col);
    for (let i = 0; i + need <= list.length; i += 1) {
      const run = list.slice(i, i + need);
      if (run.every((s, j) => j === 0 || s.col - run[j - 1].col === 1)) return run;
    }
  }
  return null;
}

export function seatsFromSpeech(text, seats, need, picked = []) {
  const t = low(text);
  const all = Array.isArray(seats) ? seats : [];
  const byName = new Map(all.map((s) => [String(s.name).toLowerCase(), s]));
  // seat names said out loud: "seat 1 aur 2", "4, 5", "seat number q", "U1"
  const raw = String(text || "").toLowerCase().replace(/[,;/]+/g, " ");
  const toks = raw.split(/\s+/).filter(Boolean).map((w) => w.replace(/[^\p{L}\p{N}]/gu, ""));
  const sayingSeat = /\b(seat|seats|seet|number|no|nambar|berth)\b/.test(t);
  const named = [];
  toks.forEach((w, i) => {
    if (!w) return;
    const prev = toks[i - 1] || "";
    const direct = byName.get(w);
    const isNum = /^\d+$/.test(w);
    if (direct && (isNum || /^[a-z]{0,2}\d+[a-z]?$/.test(w) || ["seat", "seats", "number", "no", "berth", "aur", "and"].includes(prev) || sayingSeat && w.length <= 3)) {
      if (!named.includes(direct)) named.push(direct);
    }
  });
  if (named.length) {
    const booked = named.filter((s) => !s.available);
    if (booked.length) {
      const free = all.filter((s) => s.available && !named.includes(s)).slice(0, 3).map((s) => s.name);
      return { why: `Seat ${booked.map((s) => s.name).join(" and ")} ${booked.length === 1 ? "is" : "are"} not available.${free.length ? ` Free seats include ${free.join(", ")}.` : ""}` };
    }
    const keep = picked.filter((n) => !named.some((s) => s.name === n));
    const pick = [...named.map((s) => s.name), ...keep].slice(0, need);
    return { pick };
  }
  // described seats: "koi bhi do", "sabse sasti", "upar wali", "window", "saath wali", "ladies seat"
  const describe = ANY.test(t) || CHEAP.test(t) || UPPER.test(t) || LOWER.test(t) || WINDOW.test(t) || SLEEPER.test(t) || SEATER.test(t) || TOGETHER.test(t) || LADIES.test(t);
  if (!describe) return { why: null };
  let free = all.filter((s) => s.available && s.fare);
  if (!LADIES.test(t)) {
    const notLadies = free.filter((s) => !s.ladies);
    if (notLadies.length >= need) free = notLadies;
  } else {
    free = free.filter((s) => s.ladies);
  }
  if (UPPER.test(t)) free = free.filter((s) => s.upper);
  else if (LOWER.test(t)) free = free.filter((s) => !s.upper);
  if (SLEEPER.test(t)) free = free.filter((s) => s.sleeper);
  else if (SEATER.test(t)) free = free.filter((s) => s.sleeper === false);
  if (WINDOW.test(t)) { const w = windowCols(all); free = free.filter(w); }
  if (free.length < need) return { why: `I couldn't find ${need === 1 ? "a free seat" : `${need} free seats`} like that. Say a seat number, or say any ${need === 1 ? "seat" : `${need} seats`}.` };
  free.sort((a, b) => (a.fare - b.fare) || (Number(a.upper) - Number(b.upper)) || ((a.row ?? 0) - (b.row ?? 0)) || ((a.col ?? 0) - (b.col ?? 0)));
  let pick = null;
  if (need > 1 && (TOGETHER.test(t) || ANY.test(t))) {
    const run = adjacent(free, need);
    if (run) pick = run.map((s) => s.name);
    else if (TOGETHER.test(t)) return { why: `There are no ${need} free seats side by side like that. Say any ${need} seats, or say the seat numbers.` };
  }
  return { pick: pick || free.slice(0, need).map((s) => s.name) };
}

// ---- boarding / dropping point ----
export function pointFromSpeech(text, points) {
  const list = Array.isArray(points) ? points : [];
  if (!list.length) return null;
  const t = low(text);
  for (const [w, n] of Object.entries(NUM_WORDS)) {
    if (new RegExp(`(^|\\s)${w}(\\s|$)`).test(t)) {
      const p = n === -1 ? list[list.length - 1] : list[n - 1];
      if (p) return p.id;
    }
  }
  const num = t.match(/(?:^|\s)(?:number |no )?(\d{1,2})(?:\s|$)/);
  if (num && !/\d{1,2} ?(?:baje|am|pm|bje)|\d{1,2} \d{2}/.test(t)) {
    const p = list[Number(num[1]) - 1];
    if (p) return p.id;
  }
  const clock = t.match(/(\d{1,2})(?: |:)?(\d{2})?/);
  if (clock && /baje|am|pm|bje|\d{1,2} \d{2}/.test(t)) {
    const hh = String(Number(clock[1]) % 24).padStart(2, "0");
    const mm = clock[2] || "00";
    const p = list.find((x) => String(x.time || "").includes(`${hh}:${mm}`) || String(x.time || "").includes(`${String((Number(clock[1]) + 12) % 24).padStart(2, "0")}:${mm}`));
    if (p) return p.id;
  }
  const words = t.split(" ").filter((w) => w.length >= 3);
  let best = null;
  let score = 0;
  for (const p of list) {
    const name = low(`${p.name} ${p.landmark || ""}`);
    const s = words.filter((w) => name.includes(w)).length;
    if (s > score) { best = p; score = s; }
  }
  return best ? best.id : null;
}

// ---- a traveller: "Mr Rohit Verma, 34" ----
const TITLE_RX = [
  ["Master", /\b(master|bachcha|bacha|beta|son|boy|chhota)\b/],
  ["Mrs", /\b(mrs|missus|misses|shrimati|madam|married)\b/],
  ["Miss", /\b(miss|kumari|beti|daughter|girl)\b/],
  ["Ms", /\b(ms|female|ladki|aurat|mahila|lady|woman)\b/],
  ["Mr", /\b(mr|mister|sir|shri|shree|male|ladka|aadmi|purush|man|bhai|uncle)\b/],
];
const FILLER = new Set(["mera", "meri", "naam", "name", "is", "hai", "hain", "my", "the", "and", "aur", "age", "umar", "umr", "saal", "sal",
  "years", "year", "old", "ka", "ki", "ke", "seat", "pe", "par", "on", "for", "wala", "wali", "traveller", "passenger", "hoon", "hu", "hun",
  "mr", "mrs", "ms", "miss", "mister", "missus", "misses", "master", "shri", "shree", "shrimati", "kumari", "sir", "madam", "male", "female",
  "ladka", "ladki", "aadmi", "aurat", "mahila", "lady", "woman", "man", "boy", "girl", "son", "daughter", "beta", "beti", "bhai", "uncle", "purush", "married"]);

const UNITS = { one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10, eleven: 11, twelve: 12,
  thirteen: 13, fourteen: 14, fifteen: 15, sixteen: 16, seventeen: 17, eighteen: 18, nineteen: 19 };
const TENS = { twenty: 20, thirty: 30, forty: 40, fifty: 50, sixty: 60, seventy: 70, eighty: 80, ninety: 90 };
const NUMBER_WORDS = new Set([...Object.keys(UNITS), ...Object.keys(TENS), "hundred", "ek", "do", "teen", "char", "chaar", "paanch", "chhe",
  "saat", "aath", "nau", "das", "bees", "tees", "chalees", "pachaas", "saath", "sattar", "assi", "nabbe"]);

function spokenAge(t) {
  const m = t.match(/\b(twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)(?: (one|two|three|four|five|six|seven|eight|nine))?\b/);
  if (m) return TENS[m[1]] + (m[2] ? UNITS[m[2]] : 0);
  const u = t.match(/\b(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen)\b(?= ?(?:years|saal|sal|year)\b)/);
  return u ? UNITS[u[1]] : null;
}

export function travellerFromSpeech(text) {
  const t = low(text);
  const out = {};
  for (const [title, rx] of TITLE_RX) { if (rx.test(t)) { out.title = title; break; } }
  const nums = (t.match(/\b\d{1,3}\b/g) || []).map(Number).filter((n) => n >= 1 && n <= 110);
  if (nums.length) out.age = nums[nums.length - 1];
  else { const a = spokenAge(t); if (a) out.age = a; }
  if (out.title === "Master" && out.age && out.age >= 18) out.title = "Mr";
  const words = t.split(" ").filter((w) => w && !/\d/.test(w) && !FILLER.has(w) && !NUMBER_WORDS.has(w) && /^\p{L}+$/u.test(w));
  if (words.length) {
    const cap = (w) => w.charAt(0).toUpperCase() + w.slice(1);
    out.first_name = cap(words[0]);
    if (words.length > 1) out.last_name = words.slice(1, 3).map(cap).join(" ");
  }
  return out;
}

// ---- the guide ----
// seats, boarding points and "book now" are heard in the visitor's own language; a passenger's name, the email and the
// phone number in English letters (english: true), as the ticket needs them
const say = (text, listen = true, extra = {}) => ({ say: text, listen, ...extra });
const sayEn = (text, listen = true, extra = {}) => say(text, listen, { english: true, ...extra });
const money = (n) => `₹${Math.round(Number(n) || 0).toLocaleString("en-IN")}`;
const spokenPoint = (p, i) => `${i + 1}, ${p.name}${p.time ? ` at ${p.time}` : ""}`;

// get() -> { seats, need, picked, boarding, dropping, boardId, dropId, pax, contact, userEmail, ready }
// act   -> { setSeats(names), setBoard(id), setDrop(id), setPax(seat, fields), setContact(fields), book(), back() }
export function createBusGuide(get, act) {
  let step = "seats";
  let seatIdx = 0;
  let local = {};
  const S = () => ({ ...get(), ...local });

  function next() {
    const s = S();
    if ((s.picked || []).length !== s.need) { step = "seats"; return say(`Which ${s.need === 1 ? "seat" : `${s.need} seats`} would you like? Say the seat ${s.need === 1 ? "number" : "numbers"}, or say any ${s.need === 1 ? "seat" : `${s.need} seats`}, cheapest, window, or upper.`); }
    if ((s.boarding || []).length > 1 && !s.boardId) {
      step = "board";
      return say(`Where will you board? ${s.boarding.slice(0, 4).map(spokenPoint).join(". ")}. Say the number or the place.`);
    }
    if ((s.dropping || []).length > 1 && !s.dropId) {
      step = "drop";
      return say(`And where do you get off? ${s.dropping.slice(0, 4).map(spokenPoint).join(". ")}.`);
    }
    for (let i = 0; i < s.picked.length; i += 1) {
      const seat = s.picked[i];
      const p = (s.pax || {})[seat] || {};
      if (!p.first_name || !p.last_name || !p.age || !p.title) {
        step = "pax";
        seatIdx = i;
        if (!p.first_name) return sayEn(`Who is on seat ${seat}? Say the title, full name and age, like Mister Rohit Verma, thirty four.`, true, { silenceMs: 2600 });
        if (!p.last_name) return sayEn(`And ${p.first_name}'s surname?`);
        if (!p.age) return sayEn(`How old is ${p.first_name}?`);
        return sayEn(`Is ${p.first_name} a Mister, Miss or Missus?`);
      }
    }
    const c = s.contact || {};
    if (!c.email && !s.userEmail) { step = "email"; return sayEn("Which email should the ticket go to? Say at the rate and dot where needed.", true, { silenceMs: 3200 }); }
    if (!c.phone) { step = "phone"; return sayEn("And a mobile number for the ticket? Digit by digit is fine.", true, { silenceMs: 3200 }); }
    step = "confirm";
    return say(`All set: ${s.picked.length === 1 ? "seat" : "seats"} ${s.picked.join(" and ")}, total ${money(s.total)}. Say book now to reserve, or say change seat.`);
  }

  function handle(text) {
    const t = low(text);
    if (!t) return say("Sorry, I didn't catch that.");
    const backSaid = /\b(go back|back|wapas|vapas|peeche|piche)\b/.test(t) || (step !== "pax" && step !== "email" && step !== "phone" && /[^\u0000-\u007f]/.test(text) && isBackIntent(text));
    if (backSaid && step !== "pax") { act.back(); return say("Okay, going back.", false); }
    if (step !== "seats" && CHANGE_SEAT.test(t)) { local = { ...local, picked: [] }; act.setSeats([]); return next(); }
    if (step === "confirm" || /\b(book now|reserve now|book karo|book kar do|reserve karo)\b/.test(t)) {
      if (/\b(book|reserve|haan|han|yes|confirm|kar do|kardo|karo|ok|okay)\b/.test(t) || isReserveIntent(text)) { act.book(); return say("Reserving your seats now.", false); }
    }
    const s = S();
    if (step === "seats") {
      const r = seatsFromSpeech(text, s.seats, s.need, s.picked || []);
      if (r.pick && r.pick.length) {
        local = { ...local, picked: r.pick };
        act.setSeats(r.pick);
        if (r.pick.length < s.need) return say(`Got seat ${r.pick.join(" and ")}. ${s.need - r.pick.length === 1 ? "One more seat" : `${s.need - r.pick.length} more seats`}?`);
        const n = next();
        return { ...n, say: `Seat ${r.pick.join(" and ")}. ${n.say}` };
      }
      return say(r.why || `Say the seat ${s.need === 1 ? "number" : "numbers"}, or say any ${s.need === 1 ? "seat" : `${s.need} seats`}.`);
    }
    if (step === "board" || step === "drop") {
      const list = step === "board" ? s.boarding : s.dropping;
      const id = pointFromSpeech(text, list);
      if (!id) return say("Sorry, which one? Say the number, like one or two.");
      const p = list.find((x) => x.id === id);
      if (step === "board") { local = { ...local, boardId: id }; act.setBoard(id); } else { local = { ...local, dropId: id }; act.setDrop(id); }
      const n = next();
      return { ...n, say: `${p ? p.name : "Done"}. ${n.say}` };
    }
    if (step === "pax") {
      const seat = s.picked[seatIdx];
      const before = (s.pax || {})[seat] || {};
      const got = travellerFromSpeech(text);
      const merged = { ...before };
      if (!before.first_name) Object.assign(merged, got);
      else if (!before.last_name && got.first_name) merged.last_name = [got.first_name, got.last_name].filter(Boolean).join(" ");
      else { if (got.age && !before.age) merged.age = got.age; if (got.title && !before.title) merged.title = got.title; }
      const seatInfo = (s.seats || []).find((x) => x.name === seat) || {};
      if (seatInfo.ladies && (merged.title === "Mr" || merged.title === "Master")) {
        return say(`Seat ${seat} is for ladies, so it can't be for a Mister. Say change seat, or give a lady's name for it.`);
      }
      local = { ...local, pax: { ...(s.pax || {}), [seat]: merged } };
      act.setPax(seat, merged);
      return next();
    }
    if (step === "email") {
      const e = parseEmail(text);
      if (!e) return say("I couldn't get a valid email. Try again, like name at the rate gmail dot com.", true, { silenceMs: 3200 });
      local = { ...local, contact: { ...(s.contact || {}), email: e } };
      act.setContact({ email: e });
      return next();
    }
    if (step === "phone") {
      const p = parsePhone(text);
      if (!p) return say(phonePartial(text) || "That doesn't look like a ten digit mobile number. Say it again, digit by digit.", true, { silenceMs: 3200 });
      local = { ...local, contact: { ...(s.contact || {}), phone: p } };
      act.setContact({ phone: p });
      return next();
    }
    return next();
  }

  // while a name, the email or the phone number is asked, every follow-up question is heard in English letters too
  const inEnglish = (turn) => (turn && turn.listen && (step === "pax" || step === "email" || step === "phone") ? { ...turn, english: true } : turn);
  return {
    start() { local = {}; return inEnglish(next()); },
    handle: (text) => inEnglish(handle(text)),
  };
}
