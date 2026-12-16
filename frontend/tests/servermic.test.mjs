// node tests/servermic.test.mjs : inside a mobile app (WebView) the mic records and the server listens; on a website the browser listens
import { isAppWebView } from "../src/lib/voice.js";
import { makeVad, toWav, createRecorderEngine } from "../src/lib/recorder.js";
let fails = 0;
const eq = (got, want, what) => { if (got !== want) { fails++; console.log("FAIL", what, "got", got, "want", want); } else console.log("ok", what); };
const ua = (s) => ({ userAgent: s });

eq(isAppWebView(ua("Mozilla/5.0 (Linux; Android 14; SM-S918B Build/UP1A; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/131.0 Mobile Safari/537.36"), {}), true, "android webview");
eq(isAppWebView(ua("Mozilla/5.0 (Linux; Android 14; SM-S918B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Mobile Safari/537.36"), {}), false, "android chrome");
eq(isAppWebView(ua("Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148"), {}), true, "iphone app webview");
eq(isAppWebView(ua("Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1"), {}), false, "iphone safari");
eq(isAppWebView(ua("Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) CriOS/131.0 Mobile/15E148 Safari/604.1"), {}), false, "iphone chrome");
eq(isAppWebView(ua("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"), {}), false, "desktop chrome");
eq(isAppWebView(ua("anything"), { ReactNativeWebView: {} }), true, "react native webview");
eq(isAppWebView(ua("anything"), { flutter_inappwebview: {} }), true, "flutter webview");
eq(isAppWebView(ua("Mozilla/5.0 DestinoWayApp/1.0"), {}), true, "app names itself");

// speech detection: room noise, then speech, then a pause
const v = makeVad({ silenceMs: 1000 });
let s = "";
for (let i = 0; i < 10; i++) s = v.feed(0.003, 85);
eq(s, "quiet", "room noise is quiet");
for (let i = 0; i < 5; i++) s = v.feed(0.08, 85);
eq(s, "speech", "loud voice is speech");
for (let i = 0; i < 6; i++) s = v.feed(0.003, 85);
eq(s, "speech", "a short breath keeps the sentence open");
for (let i = 0; i < 8; i++) s = v.feed(0.003, 85);
eq(s, "end", "a pause of a second ends it");
const click = makeVad({});
for (let i = 0; i < 5; i++) click.feed(0.003, 85);
eq(click.feed(0.2, 85), "quiet", "one click is not speech");

// WAV: 1 second at 48 kHz becomes 1 second at 16 kHz, 16-bit mono
const blob = toWav([new Float32Array(48000).fill(0.5)], 48000);
eq(blob.size, 44 + 16000 * 2, "wav size");
const head = new Uint8Array(await blob.arrayBuffer()).slice(0, 4);
eq(String.fromCharCode(...head), "RIFF", "wav header");

// no microphone API (old browser): no engine, the page says "type your message"
eq(createRecorderEngine({ onFinal() {} }), null, "no getUserMedia: no engine");

console.log(fails ? `FAILS ${fails}` : "FAILS 0");
process.exit(fails ? 1 : 0);
