// node tests/voicecmd11.test.mjs : picking a card by voice in all 11 languages, and never opening one when the visitor asks
// for something new ("dusra shehar dikhao", "sasta hotel dikhao", "pehle date badlo")
import { resolvePick, isReserveIntent, isBackIntent, hasPickIntent } from "../src/lib/voicecmd.js";
let fails = 0;
const cards = [{ title: "Hotel Nilax", price: 6000 }, { title: "Collection O Hotel Panther", price: 6150 }, { title: "Zostel Jaipur", price: 1200 }];
const opens = (s, want) => {
  const p = resolvePick(s, cards);
  const got = p ? p.title : null;
  if (got !== want) { fails++; console.log("FAIL", JSON.stringify(s), "->", got, "want", want); } else console.log("ok", s, "->", got || "chat");
};
const [A, B, C] = cards.map((c) => c.title);
// asks for something new: the chat answers, no card opens
["pehle check-in date badlo", "dusra shehar dikhao", "koi dusra hotel dikhao", "sasta hotel dikhao", "aur saste dikhao", "show me other hotels",
 "दूसरा शहर दिखाओ", "आणखी हॉटेल दाखवा", "আরও হোটেল দেখাও", "બીજું શહેર બતાવો", "வேறு நகரம் காட்டு", "వేరే నగరం చూపించు", "ಬೇರೆ ನಗರ ತೋರಿಸಿ", "വേറെ നഗരം കാണിക്കൂ",
 "do log hain", "2 raat ke liye"].forEach((s) => opens(s, null));
// picks one of the cards
[["first one", A], ["pehla wala", A], ["doosra wala", B], ["number 2", B], ["last wala", C], ["Zostel", C], ["Zostel wala kholo", C], ["first hotel book karo", A],
 ["sabse sasta wala", C], ["the cheapest one", C], ["पहला वाला", A], ["दूसरा", B],
 ["पहिला", A], ["दुसरा वाला", B], ["शेवटचा", C],                         // Marathi
 ["প্রথমটা", A], ["দ্বিতীয়টা", B], ["শেষেরটা", C], ["সস্তা", C],          // Bengali
 ["પહેલું", A], ["બીજું", B], ["છેલ્લું", C], ["સૌથી સસ્તું", C],          // Gujarati
 ["முதல் ஹோட்டல்", A], ["இரண்டாவது", B], ["கடைசி", C], ["மலிவான ஒன்று", C], ["௨", B],   // Tamil (௨ = 2)
 ["మొదటిది", A], ["రెండవది", B], ["చివరిది", C],                        // Telugu
 ["ಮೊದಲನೆಯದು", A], ["ಎರಡನೇ", B], ["ಕೊನೆಯದು", C],                         // Kannada
 ["ഒന്നാമത്തെ", A], ["രണ്ടാമത്തെ", B], ["അവസാനത്തെ", C],                   // Malayalam
 ["ਪਹਿਲਾ", A]].forEach(([s, w]) => opens(s, w));
// yes and back on a hotel page, in every language
const yes = ["yes", "haan", "हाँ", "हो", "হ্যাঁ", "હા", "ஆம்", "అవును", "ಹೌದು", "അതെ", "ਹਾਂ"];
const back = ["back", "wapas", "वापस", "मागे", "ফিরে", "પાછા", "திரும்ப", "వెనక్కి", "ಹಿಂದೆ", "തിരികെ", "ਵਾਪਸ"];
yes.forEach((w) => { if (!isReserveIntent(w)) { fails++; console.log("FAIL yes", w); } });
back.forEach((w) => { if (!isBackIntent(w)) { fails++; console.log("FAIL back", w); } });
if (isReserveIntent("नको")) { fails++; console.log("FAIL Marathi no is not yes"); }
if (hasPickIntent("dusra hotel dikhao")) { fails++; console.log("FAIL 'show another' is not a pick"); }
console.log(fails ? `FAILS ${fails}` : "FAILS 0");
process.exit(fails ? 1 : 0);
