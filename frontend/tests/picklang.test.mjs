// node tests/picklang.test.mjs : the language picked at the start decides every label on screen ("View", not "Dekho")
import { labelLang } from "../src/lib/labellang.js";
let fails = 0;
const eq = (a, b, m) => { if (a !== b) { fails++; console.log("FAIL", m, a, "!=", b); } else console.log("ok", m); };
eq(labelLang("hinglish", "en"), "en", "English picked: Hinglish words keep English labels (View, not Dekho)");
eq(labelLang("en", "hinglish"), "hinglish", "Hinglish picked: English words keep Hinglish labels");
eq(labelLang("en", "hi"), "hi", "Hindi picked: English letters keep Hindi");
eq(labelLang("hinglish", "ta"), "ta", "Tamil picked: Roman letters keep Tamil");
eq(labelLang("ta", "hi"), "ta", "Hindi picked, then Tamil letters: the visitor changed to Tamil");
eq(labelLang("mr", "mr"), "mr", "Marathi stays Marathi");
eq(labelLang("hi", "mr"), "mr", "Marathi picked: Devanagari is Marathi");
console.log(fails ? `FAILS ${fails}` : "FAILS 0");
process.exit(fails ? 1 : 0);
