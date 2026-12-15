// node tests/voicesplit.test.mjs : the natural voice gets larger pieces (fewer recordings, less drift in tone)
import { splitForSpeech } from "../src/lib/speech.js";
import { NATURAL_SPLIT } from "../src/lib/tts.js";
let fails = 0;
const ok = (c, m) => { if (!c) { fails++; console.log("FAIL", m); } };
const short = "Theek hai, Jaipur ke liye 3 hotel mile hain. Pehla Hotel Pearl Palace hai, rating 4.6, kiraya 2400 rupaye. Kaunsa dekhna chahenge?";
ok(splitForSpeech(short, NATURAL_SPLIT).length === 1, "a usual reply is one recording");
ok(splitForSpeech(short).length > 1, "the device voice still speaks it in short pieces");
const long = Array.from({ length: 8 }, (_, i) => `Bus number ${i + 1} leaves at nine in the evening and reaches by six in the morning.`).join(" ");
const parts = splitForSpeech(long, NATURAL_SPLIT);
ok(parts.length >= 2 && parts.length <= 4, `a long reply in a few pieces (${parts.length})`);
ok(parts.every((p) => p.length <= 450), "every piece fits the server's 450 limit");
ok(parts.join(" ").replace(/\s+/g, " ") === long, "nothing lost");
console.log(fails ? `FAILS ${fails}` : "FAILS 0");
