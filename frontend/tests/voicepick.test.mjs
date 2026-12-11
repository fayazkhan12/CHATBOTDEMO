// node tests/voicepick.test.mjs : the device voice is a woman's whenever the device has one
import { pickVoice, voiceGender, steadyVoice, resetSteadyVoice } from "../src/lib/tts.js";
let fails = 0;
const eq = (got, want, what) => { if (got !== want) { fails++; console.log("FAIL", what, "got", got, "want", want); } };
const V = (name, lang, localService = true) => ({ name, lang, voiceURI: name, localService });
const windows = [V("Microsoft Ravi - English (India)", "en-IN"), V("Microsoft Heera - English (India)", "en-IN"),
  V("Microsoft Hemant - Hindi (India)", "hi-IN"), V("Microsoft Kalpana - Hindi (India)", "hi-IN"), V("Microsoft David - English (United States)", "en-US")];
eq(pickVoice(windows, "en-IN", "en-GB", "en-US", "en").name, "Microsoft Heera - English (India)", "windows english");
eq(pickVoice(windows, "hi-IN", "hi").name, "Microsoft Kalpana - Hindi (India)", "windows hindi");
const chrome = [V("Google UK English Male", "en-GB", false), V("Google UK English Female", "en-GB", false), V("Google US English", "en-US", false),
  V("Google हिन्दी", "hi-IN", false), V("Microsoft Ravi - English (India)", "en-IN")];
eq(pickVoice(chrome, "en-IN", "en-GB", "en-US", "en").name, "Google UK English Female", "male en-IN loses to female en-GB");
eq(pickVoice(chrome, "hi-IN", "hi").name, "Google हिन्दी", "chrome hindi");
const natural = [V("Microsoft Prabhat Online (Natural) - English (India)", "en-IN", false), V("Microsoft Neerja Online (Natural) - English (India)", "en-IN", false)];
eq(pickVoice(natural, "en-IN").name, "Microsoft Neerja Online (Natural) - English (India)", "edge natural");
const onlyMale = [V("Microsoft Hemant - Hindi (India)", "hi-IN")];
eq(pickVoice(onlyMale, "hi-IN", "hi").name, "Microsoft Hemant - Hindi (India)", "only a man's voice: still speaks");
const android = [V("Hindi India", "hi-IN", false)];
eq(pickVoice(android, "hi-IN").name, "Hindi India", "unknown name ok");
eq(voiceGender(V("Google UK English Male", "en-GB")), "male", "male word");
eq(voiceGender(V("Samantha", "en-US")), "female", "apple");
eq(pickVoice([], "en-IN"), null, "no voices");
// one voice for English, Hinglish and Hindi: a Hindi woman's voice first, never a British one while an Indian one exists
resetSteadyVoice();
eq(steadyVoice(chrome).name, "Google हिन्दी", "chrome steady = hindi female");
resetSteadyVoice();
eq(steadyVoice(windows).name, "Microsoft Kalpana - Hindi (India)", "windows steady");
resetSteadyVoice();
const noHindi = [V("Google UK English Female", "en-GB"), V("Microsoft Heera - English (India)", "en-IN")];
eq(steadyVoice(noHindi).name, "Microsoft Heera - English (India)", "indian before british");
eq(steadyVoice([...noHindi, V("Google हिन्दी", "hi-IN")]).name, "Microsoft Heera - English (India)", "kept once chosen");
resetSteadyVoice();
eq(steadyVoice([V("Samantha", "en-US"), V("Daniel", "en-GB")]).name, "Samantha", "nothing indian: a woman");
console.log(fails ? `FAILS ${fails}` : "FAILS 0");
