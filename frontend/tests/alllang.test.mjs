// node tests/alllang.test.mjs : in Tamil, Punjabi, Malayalam... the bot never goes quiet - a laptop has no voice for these
// languages, so the natural voice keeps speaking them; the "hmm" is in the same language
let fails = 0;
const eq = (got, want, what) => { if (got !== want) { fails++; console.log("FAIL", what, "got", got, "want", want); } else console.log("ok", what); };

const V = (name, lang) => ({ name, lang, voiceURI: name, localService: true });
let voices = [V("Microsoft Heera - English (India)", "en-IN"), V("Microsoft Kalpana - Hindi (India)", "hi-IN"), V("Google UK English Female", "en-GB")];
globalThis.window = {
  speechSynthesis: { getVoices: () => voices, speak() {}, cancel() {} },
  SpeechSynthesisUtterance: function () {},
  localStorage: { getItem: () => null, setItem() {} },
  navigator: { userAgent: "Chrome" },
};
const { deviceCanSpeak, replyLanguage } = await import("../src/lib/tts.js");

eq(deviceCanSpeak(replyLanguage("Which city?", "en-IN")), true, "laptop: English has a voice");
eq(deviceCanSpeak(replyLanguage("कौन सा शहर?", "hi-IN")), true, "laptop: Hindi has a voice");
for (const [lang, text, tag] of [["Tamil", "எந்த நகரம்?", "ta-IN"], ["Punjabi", "ਕਿਹੜਾ ਸ਼ਹਿਰ?", "pa-IN"], ["Malayalam", "ഏത് നഗരം?", "ml-IN"],
  ["Bengali", "কোন শহর?", "bn-IN"], ["Telugu", "ఏ నగరం?", "te-IN"], ["Kannada", "ಯಾವ ನಗರ?", "kn-IN"], ["Gujarati", "કયું શહેર?", "gu-IN"]]) {
  eq(deviceCanSpeak(replyLanguage(text, tag)), false, `laptop: no ${lang} voice, so the natural voice is kept`);
}
voices = voices.concat([V("Google தமிழ்", "ta-IN")]);
eq(deviceCanSpeak(replyLanguage("எந்த நகரம்?", "ta-IN")), true, "a phone with a Tamil voice can take over");
eq(replyLanguage("कोणत्या शहरात?", "mr-IN").base, "mr", "Marathi told from Hindi by the pick");

console.log(fails ? `FAILS ${fails}` : "FAILS 0");
process.exit(fails ? 1 : 0);
