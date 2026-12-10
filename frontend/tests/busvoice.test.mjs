// node tests/busvoice.test.mjs  (copies the two modules next to this file so node can load them as ES modules)
import { copyFileSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
const here = dirname(fileURLToPath(import.meta.url));
const dir = mkdtempSync(join(tmpdir(), "bv-"));
copyFileSync(join(here, "../src/lib/voicecmd.js"), join(dir, "voicecmd.js"));
copyFileSync(join(here, "../src/lib/busvoice.js"), join(dir, "busvoice.js"));
const { writeFileSync } = await import("node:fs");
writeFileSync(join(dir, "package.json"), '{"type":"module"}');
const bv = await import(join(dir, "busvoice.js"));

let fails = 0;
const eq = (a, b, m) => { const A = JSON.stringify(a), B = JSON.stringify(b); if (A !== B) { fails++; console.log("FAIL", m, A, "!=", B); } else console.log("ok", m); };

const seats = [
  { name: "1", fare: 900, available: true, row: 0, col: 0, upper: false, sleeper: false },
  { name: "2", fare: 900, available: true, row: 0, col: 1, upper: false, sleeper: false },
  { name: "3", fare: 900, available: false, row: 0, col: 2, upper: false, sleeper: false },
  { name: "4", fare: 850, available: true, row: 1, col: 0, upper: false, sleeper: false, ladies: true },
  { name: "U1", fare: 1200, available: true, row: 0, col: 0, upper: true, sleeper: true },
  { name: "U2", fare: 1200, available: true, row: 0, col: 1, upper: true, sleeper: true },
  { name: "q", fare: 700, available: true, row: 2, col: 2, upper: false, sleeper: false },
];
eq(bv.seatsFromSpeech("seat 1 aur 2", seats, 2).pick, ["1", "2"], "seat 1 aur 2");
eq(bv.seatsFromSpeech("seat number q", seats, 1).pick, ["q"], "letter seat");
eq(bv.seatsFromSpeech("U1", seats, 1).pick, ["U1"], "upper seat name");
eq(/not available/.test(bv.seatsFromSpeech("seat 3", seats, 1).why), true, "booked seat");
eq(bv.seatsFromSpeech("sabse sasti", seats, 1).pick, ["q"], "cheapest, not the ladies seat");
eq(bv.seatsFromSpeech("upar wali do seats saath", seats, 2).pick, ["U1", "U2"], "upper together");
eq(bv.seatsFromSpeech("koi bhi do", seats, 2).pick, ["1", "2"], "any two, side by side");
eq(bv.seatsFromSpeech("ladies seat", seats, 1).pick, ["4"], "ladies seat when asked");
eq(bv.seatsFromSpeech("window seat", seats, 1).pick.length, 1, "window");
eq(bv.seatsFromSpeech("hello", seats, 1).why, null, "not about seats");

const pts = [{ id: "b1", name: "Koyambedu", time: "21:30" }, { id: "b2", name: "Guindy", time: "22:00", landmark: "Kathipara" }];
eq(bv.pointFromSpeech("pehla", pts), "b1", "first");
eq(bv.pointFromSpeech("number 2", pts), "b2", "number 2");
eq(bv.pointFromSpeech("guindy se", pts), "b2", "by name");
eq(bv.pointFromSpeech("10 baje wala", pts), "b2", "by time");

eq(bv.travellerFromSpeech("Mister Rohit Verma thirty four 34"), { title: "Mr", age: 34, first_name: "Rohit", last_name: "Verma" }, "Mr Rohit Verma 34");
eq(bv.travellerFromSpeech("mera naam Asha Verma hai, 31 saal, madam"), { title: "Mrs", age: 31, first_name: "Asha", last_name: "Verma" }, "Hinglish with madam");
eq(bv.travellerFromSpeech("Priya"), { first_name: "Priya" }, "first name only");
eq(bv.travellerFromSpeech("Mr Karan Shah thirty four"), { title: "Mr", age: 34, first_name: "Karan", last_name: "Shah" }, "spoken age words");

// a whole conversation
const st = { seats, need: 2, picked: [], boarding: pts, dropping: [{ id: "d1", name: "Domlur", time: "06:00" }], boardId: "", dropId: "d1",
             pax: {}, contact: {}, userEmail: "a@b.in", total: 0 };
let booked = false;
const act = { setSeats: (n) => { st.picked = n; st.total = n.length * 900; }, setBoard: (id) => { st.boardId = id; }, setDrop: (id) => { st.dropId = id; },
              setPax: (seat, f) => { st.pax = { ...st.pax, [seat]: { ...(st.pax[seat] || {}), ...f } }; }, setContact: (f) => { st.contact = { ...st.contact, ...f }; },
              book: () => { booked = true; }, back: () => {} };
const g = bv.createBusGuide(() => st, act);
const turn = (t) => { const r = t === null ? g.start() : g.handle(t); console.log("   >", t, "->", r.say); return r.say; };
eq(/Which 2 seats/.test(turn(null)), true, "asks for seats");
eq(/Where will you board/.test(turn("koi bhi do seats")), true, "then boarding");
eq(/Who is on seat 1/.test(turn("pehla")), true, "dropping known -> traveller 1");
eq(/Who is on seat 2/.test(turn("Mister Rohit Verma 34")), true, "traveller 2");
eq(/surname/.test(turn("Missus Asha")), true, "asks the surname");
eq(/How old/.test(turn("Verma")), true, "asks the age");
eq(/mobile/.test(turn("31")), true, "email known -> mobile");
eq(/I've got|ten digit/.test(turn("98765")), true, "partial phone");
eq(/All set: seats 1 and 2, total ₹1,800/.test(turn("9876543210")), true, "summary");
turn("book now");
eq(booked, true, "booked");
eq(st.pax["2"], { title: "Mrs", first_name: "Asha", last_name: "Verma", age: 31 }, "traveller 2 filled");
console.log("FAILS", fails);
