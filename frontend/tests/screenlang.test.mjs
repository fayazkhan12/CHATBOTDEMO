// node tests/screenlang.test.mjs : every line of the chat screen exists in all 11 languages, with the same blanks to fill
import { t, UI_LANGS, stopText, perNightText, stayText } from "../src/lib/i18n.js";
let fails = 0;
const eq = (got, want, what) => { if (got !== want) { fails++; console.log("FAIL", what, "got", got, "want", want); } };
const src = await import("fs").then((fs) => fs.readFileSync(new URL("../src/lib/i18n.js", import.meta.url), "utf8"));
const enKeys = [...src.slice(src.indexOf("const EN = {"), src.indexOf("const UI = {")).matchAll(/(?:^|[\s,{])"?([a-zA-Z0-9.-]+)"?:\s*"/g)].map((m) => m[1]).filter((k) => t("en", k) !== k);
eq(UI_LANGS.length, 11, "eleven languages");
const blanks = (s) => (s.match(/\{[a-z]\}/g) || []).sort().join(",");
for (const lang of UI_LANGS) {
  for (const k of enKeys) {
    const own = t(lang, k);
    if (lang !== "en" && lang !== "hinglish" && own === t("en", k) && !["demo", "aiAssistant", "seat", "seats", "bus", "cab", "hotel", "flight"].includes(k)) {
      fails++; console.log("FAIL", lang, k, "is still English");
    }
    eq(blanks(own), blanks(t("en", k)), `${lang} ${k} blanks`);
  }
}
eq(t("ta", "minAway", { m: 4 }), "4 நிமிட தூரம்", "fills the blank");
eq(stopText("pa", "idle").includes("ਮਾਈਕ"), true, "mic note in Punjabi");
eq(stopText("ml", "weird"), t("ml", "stop.other"), "unknown reason: a general line");
const money = (n) => `₹${Math.round(n)}`;
eq(perNightText("hi", { type: "hotel", nights: 2, rooms: 1, price: 4000 }, money), "₹2000 प्रति रात", "per night in Hindi");
eq(stayText("bn", { type: "hotel", nights: 3, rooms: 1 }), "মোট, 3 রাত", "stay in Bengali");
eq(stayText("en", { type: "hotel", nights: 1, rooms: 1 }), "", "one night one room: nothing");
console.log(`checked ${enKeys.length} lines x ${UI_LANGS.length} languages`);
console.log(fails ? `FAILS ${fails}` : "FAILS 0");
process.exit(fails ? 1 : 0);
