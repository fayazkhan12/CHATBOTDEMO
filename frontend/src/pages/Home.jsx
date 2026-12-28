import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createVoiceEngine, VOICE_LANGS, shouldSendUtterance, pickDefaultLang, saveLang, voiceSupported } from "../lib/voice";
import { resolvePick, hasPickIntent, isStrongReserve } from "../lib/voicecmd";
import { markVoiceFlow } from "../lib/voicedock";
import { useNavigate } from "react-router-dom";
import { Mic, Send, Plane, Hotel, BusFront, Car, Volume2, VolumeX, ArrowRight, RotateCcw, Bike, MapPin, ShoppingBag, ChevronRight, MessageSquarePlus, MessageSquareText } from "lucide-react";
import Mascot from "../components/Mascot";
import FeedbackModal from "../components/FeedbackModal";
import { toast } from "sonner";
import { http } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useChat, setMessages, getChatLang, setChatLang, sendMessage, loadMore as storeLoadMore, retrySearch, clearChat, undoClear, setOwner, noteSelection, selectionFromItem, visibleCards } from "../lib/chatstore";
import { rideUrl } from "../lib/rides";
import { money, clockTime } from "../lib/format";
import { t, stopText, perNightText, stayText } from "../lib/i18n";
import { speak, stopSpeaking as cancelSpeech, unlockAudio, playThinkingCue, prefetchCues, getVoiceGender } from "../lib/tts";

// The language picked at the start: what the mic listens for (voice) and the line the assistant answers with.
const LANG_PICKS = [
  { code: "en", voice: "en-IN", label: "English", line: "Great, let's talk in English. Where would you like to go? Hotels, flights, buses, rides or groceries?" },
  { code: "hi", voice: "hi-IN", label: "\u0939\u093f\u0928\u094d\u0926\u0940", line: "\u0920\u0940\u0915 \u0939\u0948, \u0939\u093f\u0928\u094d\u0926\u0940 \u092e\u0947\u0902 \u092c\u093e\u0924 \u0915\u0930\u0924\u0947 \u0939\u0948\u0902\u0964 \u092c\u0924\u093e\u0907\u090f, \u0915\u0939\u093e\u0901 \u091c\u093e\u0928\u093e \u0939\u0948? \u0939\u094b\u091f\u0932, \u092b\u094d\u0932\u093e\u0907\u091f, \u092c\u0938, \u0915\u0948\u092c \u092f\u093e \u0917\u094d\u0930\u0949\u0938\u0930\u0940?" },
  { code: "hinglish", voice: "en-IN", label: "Hinglish", line: "Theek hai, Hinglish mein baat karte hain. Bataiye, kahan jaana hai? Hotel, flight, bus, cab ya grocery?" },
  { code: "mr", voice: "mr-IN", label: "\u092e\u0930\u093e\u0920\u0940", line: "ठीक आहे, मराठीत बोलूया. सांगा, कुठे जायचं आहे? हॉटेल, फ्लाइट, बस, कॅब की किराणा?" },
  { code: "bn", voice: "bn-IN", label: "বাংলা", line: "ঠিক আছে, বাংলায় কথা বলি। বলুন, কোথায় যেতে চান? হোটেল, ফ্লাইট, বাস, ক্যাব না মুদিখানা?" },
  { code: "ta", voice: "ta-IN", label: "தமிழ்", line: "சரி, தமிழில் பேசலாம். எங்கே போக வேண்டும்? ஹோட்டல், விமானம், பஸ், கேப் அல்லது மளிகை?" },
  { code: "te", voice: "te-IN", label: "తెలుగు", line: "సరే, తెలుగులో మాట్లాడుకుందాం. ఎక్కడికి వెళ్ళాలి? హోటల్, ఫ్లైట్, బస్, క్యాబ్ లేదా కిరాణా?" },
  { code: "gu", voice: "gu-IN", label: "ગુજરાતી", line: "સારું, ગુજરાતીમાં વાત કરીએ. કહો, ક્યાં જવું છે? હોટેલ, ફ્લાઇટ, બસ, કેબ કે કરિયાણું?" },
  { code: "pa", voice: "pa-IN", label: "ਪੰਜਾਬੀ", line: "ਠੀਕ ਹੈ, ਪੰਜਾਬੀ ਵਿੱਚ ਗੱਲ ਕਰਦੇ ਹਾਂ। ਦੱਸੋ, ਕਿੱਥੇ ਜਾਣਾ ਹੈ? ਹੋਟਲ, ਫਲਾਈਟ, ਬੱਸ, ਕੈਬ ਜਾਂ ਕਰਿਆਨਾ?" },
  { code: "kn", voice: "kn-IN", label: "ಕನ್ನಡ", line: "ಸರಿ, ಕನ್ನಡದಲ್ಲಿ ಮಾತನಾಡೋಣ. ಹೇಳಿ, ಎಲ್ಲಿಗೆ ಹೋಗಬೇಕು? ಹೋಟೆಲ್, ಫ್ಲೈಟ್, ಬಸ್, ಕ್ಯಾಬ್ ಅಥವಾ ದಿನಸಿ?" },
  { code: "ml", voice: "ml-IN", label: "മലയാളം", line: "ശരി, മലയാളത്തിൽ സംസാരിക്കാം. പറയൂ, എവിടേക്കാണ് പോകേണ്ടത്? ഹോട്ടൽ, ഫ്ലൈറ്റ്, ബസ്, ക്യാബ് അല്ലെങ്കിൽ പലചരക്ക്?" },
];

// Labels under the result cards, in the language the user wrote in
const LABELS = {
  en: {
    more: (n) => `Show more (${n} more)`,
    next: "Show next options",
    found: (a, b) => `${a} options found, showing ${b}`,
    closest: (b) => `Nothing in your budget · showing the ${b} closest prices`,
    loading: "Loading...",
  },
  hinglish: {
    more: (n) => `Aur dikhao (${n} aur)`,
    next: "Agle options dikhao",
    found: (a, b) => `${a} options mile, ${b} dikha rahe hain`,
    closest: (b) => `Budget me koi nahi mila · sabse kareeb ${b} dikha rahe hain`,
    loading: "Loading...",
  },
  hi: {
    more: (n) => `\u0914\u0930 \u0926\u093f\u0916\u093e\u0913 (${n} \u0914\u0930)`,
    next: "\u0905\u0917\u0932\u0947 \u0935\u093f\u0915\u0932\u094d\u092a \u0926\u093f\u0916\u093e\u0913",
    found: (a, b) => `${a} \u0935\u093f\u0915\u0932\u094d\u092a \u092e\u093f\u0932\u0947, ${b} \u0926\u093f\u0916\u093e \u0930\u0939\u0947 \u0939\u0948\u0902`,
    closest: (b) => `\u092c\u091c\u091f \u092e\u0947\u0902 \u0915\u094b\u0908 \u0928\u0939\u0940\u0902 \u092e\u093f\u0932\u093e \u00b7 \u0938\u092c\u0938\u0947 \u0915\u0930\u0940\u092c ${b} \u0926\u093f\u0916\u093e \u0930\u0939\u0947 \u0939\u0948\u0902`,
    loading: "\u0932\u094b\u0921 \u0939\u094b \u0930\u0939\u093e \u0939\u0948...",
  },  mr: {
    more: (n) => `आणखी दाखवा (${n} आणखी)`,
    next: "पुढचे पर्याय दाखवा",
    found: (a, b) => `${a} पर्याय मिळाले, ${b} दाखवत आहे`,
    closest: (b) => `बजेटमध्ये एकही नाही · सर्वात जवळचे ${b} दाखवत आहे`,
    loading: "लोड होत आहे...",
  },
  bn: {
    more: (n) => `আরও দেখুন (আরও ${n})`,
    next: "পরের বিকল্প দেখুন",
    found: (a, b) => `${a}টি বিকল্প পাওয়া গেছে, ${b}টি দেখাচ্ছি`,
    closest: (b) => `বাজেটে কিছু নেই · সবচেয়ে কাছের ${b}টি দেখাচ্ছি`,
    loading: "লোড হচ্ছে...",
  },
  pa: {
    more: (n) => `ਹੋਰ ਦਿਖਾਓ (${n} ਹੋਰ)`,
    next: "ਅਗਲੇ ਵਿਕਲਪ ਦਿਖਾਓ",
    found: (a, b) => `${a} ਵਿਕਲਪ ਮਿਲੇ, ${b} ਦਿਖਾ ਰਹੇ ਹਾਂ`,
    closest: (b) => `ਬਜਟ ਵਿੱਚ ਕੋਈ ਨਹੀਂ · ਸਭ ਤੋਂ ਨੇੜੇ ਦੇ ${b} ਦਿਖਾ ਰਹੇ ਹਾਂ`,
    loading: "ਲੋਡ ਹੋ ਰਿਹਾ ਹੈ...",
  },
  gu: {
    more: (n) => `વધુ બતાવો (${n} વધુ)`,
    next: "આગળના વિકલ્પ બતાવો",
    found: (a, b) => `${a} વિકલ્પ મળ્યા, ${b} બતાવીએ છીએ`,
    closest: (b) => `બજેટમાં કોઈ નથી · સૌથી નજીકના ${b} બતાવીએ છીએ`,
    loading: "લોડ થાય છે...",
  },
  ta: {
    more: (n) => `மேலும் காட்டு (இன்னும் ${n})`,
    next: "அடுத்த விருப்பங்களைக் காட்டு",
    found: (a, b) => `${a} விருப்பங்கள் கிடைத்தன, ${b} காட்டப்படுகின்றன`,
    closest: (b) => `பட்ஜெட்டில் எதுவும் இல்லை · நெருக்கமான ${b} காட்டப்படுகின்றன`,
    loading: "ஏற்றுகிறது...",
  },
  te: {
    more: (n) => `మరిన్ని చూపించు (ఇంకా ${n})`,
    next: "తర్వాతి ఎంపికలు చూపించు",
    found: (a, b) => `${a} ఎంపికలు దొరికాయి, ${b} చూపిస్తున్నాం`,
    closest: (b) => `బడ్జెట్‌లో ఏదీ లేదు · దగ్గరి ${b} చూపిస్తున్నాం`,
    loading: "లోడ్ అవుతోంది...",
  },
  kn: {
    more: (n) => `ಇನ್ನಷ್ಟು ತೋರಿಸಿ (ಇನ್ನೂ ${n})`,
    next: "ಮುಂದಿನ ಆಯ್ಕೆಗಳನ್ನು ತೋರಿಸಿ",
    found: (a, b) => `${a} ಆಯ್ಕೆಗಳು ಸಿಕ್ಕಿವೆ, ${b} ತೋರಿಸುತ್ತಿದ್ದೇವೆ`,
    closest: (b) => `ಬಜೆಟ್‌ನಲ್ಲಿ ಯಾವುದೂ ಇಲ್ಲ · ಹತ್ತಿರದ ${b} ತೋರಿಸುತ್ತಿದ್ದೇವೆ`,
    loading: "ಲೋಡ್ ಆಗುತ್ತಿದೆ...",
  },
  ml: {
    more: (n) => `കൂടുതൽ കാണിക്കുക (ഇനിയും ${n})`,
    next: "അടുത്ത ഓപ്ഷനുകൾ കാണിക്കുക",
    found: (a, b) => `${a} ഓപ്ഷനുകൾ കിട്ടി, ${b} കാണിക്കുന്നു`,
    closest: (b) => `ബജറ്റിൽ ഒന്നുമില്ല · ഏറ്റവും അടുത്ത ${b} കാണിക്കുന്നു`,
    loading: "ലോഡ് ചെയ്യുന്നു...",
  },
};

// The line that names the hotel filters that are on
const FILTER_LABEL = { en: "Filters", hinglish: "Filter", hi: "\u092b\u093c\u093f\u0932\u094d\u091f\u0930", mr: "फिल्टर", bn: "ফিল্টার", pa: "ਫਿਲਟਰ", gu: "ફિલ્ટર", ta: "ஃபில்டர்", te: "ఫిల్టర్", kn: "ಫಿಲ್ಟರ್", ml: "ഫിൽട്ടർ" };

// What the chat says under its reply while a search is running, and when the search finds nothing
const SEARCH_LABELS = {
  en: {
    wait: (service) => (service === "hotels" ? "Checking live hotel prices. This can take up to a minute." : service === "grocery" ? "Finding your items..." : "Finding the best options..."),
    none: "No options found for these dates and place. Try other dates or another city.",
  },
  hinglish: {
    wait: (service) => (service === "hotels" ? "Live hotel prices check ho rahe hain. Ek minute tak lag sakta hai." : "Sabse achhe options dhoondh rahe hain..."),
    none: "In dates aur jagah ke liye koi option nahi mila. Doosri date ya doosra shehar try karo.",
  },
  hi: {
    wait: (service) => (service === "hotels" ? "\u0932\u093e\u0907\u0935 \u0939\u094b\u091f\u0932 \u0915\u0940 \u0915\u0940\u092e\u0924\u0947\u0902 \u0926\u0947\u0916\u0940 \u091c\u093e \u0930\u0939\u0940 \u0939\u0948\u0902\u0964 \u090f\u0915 \u092e\u093f\u0928\u091f \u0924\u0915 \u0932\u0917 \u0938\u0915\u0924\u093e \u0939\u0948\u0964" : "\u0938\u092c\u0938\u0947 \u0905\u091a\u094d\u091b\u0947 \u0935\u093f\u0915\u0932\u094d\u092a \u0922\u0942\u0901\u0922 \u0930\u0939\u0947 \u0939\u0948\u0902..."),
    none: "\u0907\u0928 \u0924\u093e\u0930\u0940\u0916\u094b\u0902 \u0914\u0930 \u091c\u0917\u0939 \u0915\u0947 \u0932\u093f\u090f \u0915\u094b\u0908 \u0935\u093f\u0915\u0932\u094d\u092a \u0928\u0939\u0940\u0902 \u092e\u093f\u0932\u093e\u0964 \u0926\u0942\u0938\u0930\u0940 \u0924\u093e\u0930\u0940\u0916 \u092f\u093e \u0926\u0942\u0938\u0930\u093e \u0936\u0939\u0930 \u0906\u091c\u093c\u092e\u093e\u090f\u0901\u0964",
  },
  mr: {
    wait: (service) => (service === "hotels" ? "लाइव्ह हॉटेल किमती तपासत आहे. एक मिनिट लागू शकतो." : "सर्वात चांगले पर्याय शोधत आहे..."),
    none: "या तारखा आणि जागेसाठी एकही पर्याय मिळाला नाही. दुसरी तारीख किंवा दुसरं शहर पाहा.",
  },
  bn: {
    wait: (service) => (service === "hotels" ? "লাইভ হোটেলের দাম দেখা হচ্ছে। এক মিনিট পর্যন্ত লাগতে পারে।" : "সেরা বিকল্প খোঁজা হচ্ছে..."),
    none: "এই তারিখ ও জায়গার জন্য কোনো বিকল্প পাওয়া যায়নি। অন্য তারিখ বা অন্য শহর দেখুন।",
  },
  pa: {
    wait: (service) => (service === "hotels" ? "ਲਾਈਵ ਹੋਟਲ ਕੀਮਤਾਂ ਦੇਖੀਆਂ ਜਾ ਰਹੀਆਂ ਹਨ। ਇੱਕ ਮਿੰਟ ਤੱਕ ਲੱਗ ਸਕਦਾ ਹੈ।" : "ਸਭ ਤੋਂ ਵਧੀਆ ਵਿਕਲਪ ਲੱਭ ਰਹੇ ਹਾਂ..."),
    none: "ਇਨ੍ਹਾਂ ਤਾਰੀਖਾਂ ਅਤੇ ਜਗ੍ਹਾ ਲਈ ਕੋਈ ਵਿਕਲਪ ਨਹੀਂ ਮਿਲਿਆ। ਹੋਰ ਤਾਰੀਖ ਜਾਂ ਹੋਰ ਸ਼ਹਿਰ ਦੇਖੋ।",
  },
  gu: {
    wait: (service) => (service === "hotels" ? "લાઇવ હોટેલ ભાવ તપાસીએ છીએ. એક મિનિટ સુધી લાગી શકે." : "શ્રેષ્ઠ વિકલ્પ શોધીએ છીએ..."),
    none: "આ તારીખો અને જગ્યા માટે કોઈ વિકલ્પ ન મળ્યો. બીજી તારીખ કે બીજું શહેર જુઓ.",
  },
  ta: {
    wait: (service) => (service === "hotels" ? "நேரடி ஹோட்டல் விலைகளைப் பார்க்கிறோம். ஒரு நிமிடம் வரை ஆகலாம்." : "சிறந்த விருப்பங்களைத் தேடுகிறோம்..."),
    none: "இந்த தேதிகள் மற்றும் இடத்திற்கு விருப்பம் எதுவும் இல்லை. வேறு தேதி அல்லது வேறு நகரத்தை முயற்சிக்கவும்.",
  },
  te: {
    wait: (service) => (service === "hotels" ? "లైవ్ హోటల్ ధరలు చూస్తున్నాం. ఒక నిమిషం వరకు పట్టవచ్చు." : "ఉత్తమ ఎంపికలు వెతుకుతున్నాం..."),
    none: "ఈ తేదీలు మరియు ప్రదేశానికి ఏ ఎంపికా దొరకలేదు. వేరే తేదీ లేదా వేరే నగరం ప్రయత్నించండి.",
  },
  kn: {
    wait: (service) => (service === "hotels" ? "ಲೈವ್ ಹೋಟೆಲ್ ದರಗಳನ್ನು ನೋಡುತ್ತಿದ್ದೇವೆ. ಒಂದು ನಿಮಿಷದವರೆಗೆ ಆಗಬಹುದು." : "ಉತ್ತಮ ಆಯ್ಕೆಗಳನ್ನು ಹುಡುಕುತ್ತಿದ್ದೇವೆ..."),
    none: "ಈ ದಿನಾಂಕ ಮತ್ತು ಸ್ಥಳಕ್ಕೆ ಯಾವ ಆಯ್ಕೆಯೂ ಸಿಗಲಿಲ್ಲ. ಬೇರೆ ದಿನಾಂಕ ಅಥವಾ ಬೇರೆ ನಗರ ಪ್ರಯತ್ನಿಸಿ.",
  },
  ml: {
    wait: (service) => (service === "hotels" ? "ലൈവ് ഹോട്ടൽ നിരക്കുകൾ നോക്കുന്നു. ഒരു മിനിറ്റ് വരെ എടുക്കാം." : "മികച്ച ഓപ്ഷനുകൾ തിരയുന്നു..."),
    none: "ഈ തീയതികൾക്കും സ്ഥലത്തിനും ഓപ്ഷൻ ഒന്നും കിട്ടിയില്ല. വേറെ തീയതിയോ വേറെ നഗരമോ നോക്കൂ.",
  },
};

// the three examples of the design ("Try saying"): a hotel, a bike ride and a bus
const DESIGN_STARTERS = ["s0", "s3", "s2"];
const QUICK_STARTERS = [
  { key: "s0", label: "Hotels in Jaipur", icon: Hotel },
  { key: "s1", label: "Delhi to Goa flight", icon: Plane },
  { key: "s2", label: "Mumbai to Pune bus", icon: BusFront },
  { key: "s3", label: "Bike ride in Jaipur", icon: Bike },
  { key: "s4", label: "Airport cab Bangalore", icon: Car },
  { key: "s5", label: "Order milk and bread", icon: ShoppingBag },
];

const INR = (n) => money(n);

// The fares for a ride the visitor asked for in the chat. Tapping a vehicle opens the ride screen with it chosen.
function RideQuote({ ride, onOpen, lang }) {
  const shown = ride.options.filter((o) => o.available);
  const wanted = ride.vehicle && ride.vehicle !== "any" ? ride.vehicle : "";
  const list = (wanted
    ? shown.filter((o) => (wanted === "cab" ? ["mini", "sedan", "suv"].includes(o.key) : o.key === wanted))
    : shown
  ).slice(0, 5);
  const rows = list.length ? list : shown.slice(0, 5);
  return (
    <div className="ride-quote" data-testid="chat-ride-quote">
      <div className="ride-quote-route">
        <MapPin size={14} />
        <span title={ride.pickup.name}>{ride.pickup.name}</span>
        <ArrowRight size={13} />
        <span title={ride.drop.name}>{ride.drop.name}</span>
      </div>
      <small className="ride-quote-meta">{ride.distance_km} km · {t(lang, "about", { m: ride.duration_min })}{ride.surge ? ` · ${ride.surge.label}` : ""}{ride.when && ride.when !== "now" ? ` · ${t(lang, "scheduled")}` : ""}</small>
      {rows.length === 0 && <small>{t(lang, "noVehicle")}</small>}
      {rows.map((o) => (
        <button key={o.key} className="ride-quote-row" onClick={() => onOpen(o.key)} data-testid={`chat-ride-${o.key}`}>
          <span className="ride-quote-name">{o.name}<small>{t(lang, "minAway", { m: o.eta_min })} · {t(lang, o.seats > 1 ? "seats" : "seat", { n: o.seats })}</small></span>
          <strong>{INR(o.fare)}</strong>
        </button>
      ))}
      <small className="ride-quote-note">{t(lang, "demoRide")}</small>
      <button className="inline-cta" onClick={() => onOpen(wanted && rows[0] ? rows[0].key : "")} data-testid="chat-ride-open">{t(lang, "chooseBook")} <ArrowRight size={12} /></button>
    </div>
  );
}

// The photo of a result card in the chat. A card without a photo (or with one that does not load) shows a plain placeholder.
const CARD_ICON = { hotel: Hotel, flight: Plane, bus: BusFront, cab: Car };
// a bus or flight card: "21:00 → 06:00 (+1) · 9h 00m"
function tripLine(card) {
  if (card.type !== "bus" && card.type !== "flight") return "";
  const dep = clockTime(card.departure);
  const arr = clockTime(card.arrival);
  if (!dep) return card.duration || "";
  const next = arr && String(card.arrival).slice(0, 10) > String(card.departure).slice(0, 10) ? " (+1)" : "";
  return `${dep}${arr ? ` → ${arr}${next}` : ""}${card.duration ? ` · ${card.duration}` : ""}`;
}

function CardPhoto({ card }) {
  const [broken, setBroken] = useState(false);
  const Icon = CARD_ICON[card.type] || Hotel;
  if (!card.image || broken) return <div className="inline-photo-none" aria-hidden="true"><Icon size={30}/></div>;
  return <img src={card.image} alt={card.title} onError={() => setBroken(true)}/>;
}

// A grocery list from the chat: what was found on the shelf. One tap puts it all in the cart and opens the store.
function GroceryChat({ grocery, onOpen, lang }) {
  const items = grocery.items || [];
  const total = items.reduce((a, i) => a + i.price * i.qty, 0);
  return (
    <div className="ride-quote" data-testid="chat-grocery">
      {items.map((i) => (
        <div className="ride-quote-row" key={i.id} data-testid={`chat-gr-${i.id}`}>
          <span className="ride-quote-name"><span><span aria-hidden="true">{i.emoji}</span> {i.name}</span><small>{i.unit} x {i.qty}</small></span>
          <b>{INR(i.price * i.qty)}</b>
        </div>
      ))}
      {grocery.missing && grocery.missing.length > 0 && <small className="ride-quote-note" data-testid="chat-gr-missing">{t(lang, "notFound")} {grocery.missing.join(", ")}</small>}
      <small className="ride-quote-note">{t(lang, "demoStore")}</small>
      <button className="inline-cta" onClick={() => onOpen(items)} data-testid="chat-gr-open">{items.length ? `${t(lang, "addToCart")} · ${INR(total)}` : t(lang, "browse")} <ArrowRight size={12} /></button>
    </div>
  );
}

const MessageBubble = ({ msg, onOpenCard, onMore, onOpenRide, onOpenGrocery, onRetry, uiLang = "en", lang = msg.lang || uiLang }) => (
  <div className={`chat-row ${msg.role}`} data-testid={`chat-row-${msg.role}`}>
    <div className="chat-avatar-lg">
      {msg.role === "assistant" ? <Mascot size={34} /> : <span>{t(uiLang, "you")}</span>}
    </div>
    <div className="chat-bubble-wrap">
      <div className="chat-bubble-lg">
        {msg.text || <span className="typing-dots"><i/><i/><i/></span>}
      </div>
      {msg.searching && (
        <div className="chat-status" role="status" data-testid="chat-searching">
          <span className="typing-dots"><i/><i/><i/></span>
          <small>{(SEARCH_LABELS[msg.lang] || SEARCH_LABELS.en).wait(msg.searching)}</small>
        </div>
      )}
      {msg.interrupted && !msg.searching && !msg.cards?.length && !msg.ride && (
        <div className="chat-status" data-testid="chat-interrupted">
          <small>{t(lang, "interrupted")}</small>
          <button className="inline-cta" onClick={() => onRetry(msg)} data-testid="chat-search-again"><RotateCcw size={12}/> {t(lang, "searchAgain")}</button>
        </div>
      )}
      {msg.cardsDropped && !msg.cards?.length && msg.search && (
        <div className="chat-status" data-testid="chat-cards-dropped">
          <small>{t(lang, "oldResults")} </small>
          <button className="inline-cta" onClick={() => onRetry(msg)}><RotateCcw size={12}/> {t(lang, "showAgain")}</button>
        </div>
      )}
      {msg.noResults && (
        <div className="chat-status" data-testid="chat-no-results">
          <small>{msg.note || (SEARCH_LABELS[msg.lang] || SEARCH_LABELS.en).none}</small>
        </div>
      )}
      {msg.grocery && <GroceryChat grocery={msg.grocery} onOpen={onOpenGrocery} lang={lang} />}
      {msg.ride && <RideQuote ride={msg.ride} lang={lang} onOpen={(vehicle) => onOpenRide(msg.ride, vehicle)} />}
      {msg.cards?.length > 0 && msg.note && (
        <div className="chat-status" data-testid="chat-search-note"><small>{msg.note}</small></div>
      )}
      {msg.cards?.length > 0 && msg.filters && (
        <div className="chat-status" data-testid="chat-search-filters"><small>{(FILTER_LABEL[msg.lang] || FILTER_LABEL.en)}: {msg.filters}</small></div>
      )}
      {msg.cards?.length > 0 && (
        <div className="inline-cards">
          {msg.cards.slice(0, msg.visible || 3).map(card => (
            <article key={card.id} className="inline-card" onClick={() => onOpenCard(card)} data-testid={`inline-card-${card.id}`}>
              <CardPhoto card={card}/>
              <div className="inline-body">
                <span className="inline-type">{t(lang, card.type)}{card.mode !== "LIVE" && <em className="demo-chip">{t(lang, "demo")}</em>}</span>
                <h4>{card.title}</h4>
                <small>{card.brand}</small>
                {perNightText(lang, card, money) ? <small className="per-night" data-testid="per-night">{perNightText(lang, card, money)}</small> : null}
                {tripLine(card) ? <small className="per-night" data-testid="trip-line">{tripLine(card)}</small> : null}
                {card.type === "bus" && (card.meta || []).length ? <small className="trip-tags">{card.meta.slice(0, 3).join(" · ")}</small> : null}
                <div className="inline-footer">
                  <strong>{money(card.price)}{stayText(lang, card) ? <span className="stay-label" data-testid="stay-total">{stayText(lang, card)}</span> : null}</strong>
                  <button className="inline-cta" data-testid={`inline-book-${card.id}`}>{t(lang, "view")} <ArrowRight size={12}/></button>
                </div>
              </div>
            </article>
          ))}
        </div>
      )}
      {msg.cards?.length > 0 && (
        <div className="cards-more" style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap", marginTop: 10 }}>
          {msg.total > 0 && (
            <small style={{ color: "var(--muted)" }}>
              {msg.widened
                ? (LABELS[msg.lang] || LABELS.en).closest(Math.min(msg.visible || 3, msg.cards.length))
                : (LABELS[msg.lang] || LABELS.en).found(msg.total, Math.min(msg.visible || 3, msg.cards.length))}
            </small>
          )}
          {(msg.cards.length > (msg.visible || 3) || msg.hasMore) && (
            <button className="inline-cta" disabled={!!msg.loadingMore} onClick={() => onMore(msg)} data-testid="show-more">
              {msg.loadingMore
                ? (LABELS[msg.lang] || LABELS.en).loading
                : msg.cards.length > (msg.visible || 3)
                  ? (LABELS[msg.lang] || LABELS.en).more(msg.cards.length - (msg.visible || 3))
                  : (LABELS[msg.lang] || LABELS.en).next}
            </button>
          )}
        </div>
      )}
    </div>
  </div>
);

const MAX_AUTO_TURNS = 25;  // after this many turns in a row by voice, the visitor taps the mic again (silence ends it sooner)

// Does the assistant's reply end by asking the visitor something?
const hasSpeechRecognition = () => typeof window !== "undefined" && voiceSupported();

export default function Home() {
  const navigate = useNavigate();
  const uiLRef = useRef("en");
  const embedded = typeof window !== "undefined" && window.parent !== window;
  const [feedbackOpen, setFeedbackOpen] = useState(false);
  const closeFeedback = useCallback(() => setFeedbackOpen(false), []);
  const chatSession = useMemo(() => {
    try {
      const k = "dw_chat_session";
      const v = sessionStorage.getItem(k) || Math.random().toString(36).slice(2, 12);
      sessionStorage.setItem(k, v);
      return v;
    } catch (e) { return ""; }
  }, []);
  useEffect(() => {
    if (embedded) document.documentElement.classList.add("dw-embed");
    const open = () => setFeedbackOpen(true);       // the website popup's "Give Feedback" (embed.js -> dw:feedback)
    window.addEventListener("dw-feedback", open);
    if (new URLSearchParams(window.location.search).get("feedback") === "1") {
      window.history.replaceState(null, "", window.location.pathname + (embedded ? "?embed=1" : ""));
      open();
    }
    return () => window.removeEventListener("dw-feedback", open);
  }, [embedded]);               // the picked language, for lines set from callbacks (mic notes)
  const { user, loading: authLoading } = useAuth();
  const chat = useChat();
  const messages = chat.messages;
  const sending = chat.sending;
  const [text, setText] = useState("");
  const [listening, setListening] = useState(false);
  const [speakingReply, setSpeakingReply] = useState(false);
  const [voiceOutput, setVoiceOutput] = useState(true);
  const [engine, setEngine] = useState("");                      // which voice spoke last: "natural" | "device"
  const endRef = useRef(null);
  const firstScroll = useRef(true);
  const voiceModeRef = useRef(false); // true for current send if invoked via mic
  const openCardRef = useRef(null);
  const voiceSessionRef = useRef(false);   // the visitor started voice mode and has not stopped it
  const autoTurnsRef = useRef(0);          // how many times the mic opened by itself after a question
  const speakIdRef = useRef(0);            // only the newest spoken reply may open the mic again
  const startListeningRef = useRef(null);
  const voiceLangRef = useRef("en-IN");

  // the chat belongs to one person: a different account (or logging out) starts a clean chat.
  // Wait until we know who is logged in, or a reload would look like a logout.
  useEffect(() => {
    if (authLoading) return;
    setOwner(user ? (user.user_id || user.email || "user") : "guest");
  }, [user, authLoading]);

  // warm up voices list on mount
  useEffect(() => { window.speechSynthesis?.getVoices(); }, []);
  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: firstScroll.current ? "auto" : "smooth" });
    firstScroll.current = false;
  }, [messages]);

  const openCard = (card) => {
    http.post("/travel/cache", [card]).catch(() => {});
    const service = card.type === "flight" ? "flights" : card.type === "hotel" ? "hotels" : card.type === "bus" ? "buses" : "cabs";
    noteSelection(selectionFromItem(card, "viewed"));
    navigate(`/detail/${service}/${encodeURIComponent(card.id)}`);
  };

  openCardRef.current = openCard;

  const openGrocery = (items) => navigate(items.length ? `/grocery?add=${items.map((i) => `${i.id}:${i.qty}`).join(",")}` : "/grocery");
  const openRide = (ride, vehicle) => navigate(rideUrl({ pickup: ride.pickup, drop: ride.drop, vehicle, when: ride.when }));

  const loadMore = (msg) => storeLoadMore(msg.id);
  const retry = (msg) => retrySearch(msg.id);

  const newChat = () => {
    speakIdRef.current += 1;
    voiceSessionRef.current = false;
    cancelSpeech();
    if (clearChat()) {
      toast(t(uiL, "newChatDone"), { action: { label: t(uiL, "undo"), onClick: () => undoClear() }, duration: 6000 });
    }
  };

  const send = useCallback(async (preset, { fromVoice = false } = {}) => {
    const t = (preset ?? text).trim();
    if (!t || sending) return;
    voiceModeRef.current = fromVoice;
    if (voiceOutput) unlockAudio();      // the tap or Enter that sends lets the browser play the spoken reply that follows
    setText("");
    const gender = getVoiceGender();
    // the answer takes a moment (the model thinks, then the natural voice makes the sound): a short "hmm, one second" instead of
    // a silent line. The first sound of the answer, whichever voice it is, ends the wait.
    const cueTimer = fromVoice && voiceOutput ? setTimeout(() => playThinkingCue({ preferred: voiceLangRef.current, gender }), 900) : null;
    // the reply is spoken the moment it is final, not after the (slow) hotel search that follows it
    const hear = (clean) => {
      // with the voice on (the speaker button), every reply is spoken in the chat's language: typed, tapped or said
      if (!(voiceOutput && clean)) { clearTimeout(cueTimer); return; }
      const id = speakIdRef.current + 1;
      speakIdRef.current = id;
      setSpeakingReply(true);
      speak(clean, {
        preferred: voiceLangRef.current,
        gender,
        onStart: (kind) => { clearTimeout(cueTimer); setEngine(kind); },
        onEnd: (spoken) => {
          clearTimeout(cueTimer);
          if (id !== speakIdRef.current) return;      // a newer reply, the Stop button or the mic took over
          setSpeakingReply(false);
          // voice mode is a conversation: after every spoken reply the mic opens again (12 s of silence ends it)
          if (spoken && voiceSessionRef.current) listenAgain();
        },
      });
    };
    const out = await sendMessage(t, { userName: user?.name || null, voice: voiceOutput ? gender : null, onReply: hear });
    if (!out || out.pick) clearTimeout(cueTimer);        // nothing to wait for (a card was picked, or the chat was busy)
    if (out && out.pick) {          // "open the second one", typed
      openCardRef.current(out.pick);
    }
    voiceModeRef.current = false;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [text, sending, user, voiceOutput]);

  // The website's "Ask AI" button (embed.js: DestinoWayChat.ask): asked here as if typed, from a message or an ?ask= link
  useEffect(() => {
    const onAsk = (e) => { if (e && e.detail) sendRef.current(String(e.detail)); };
    window.addEventListener("dw-ask", onAsk);
    const q = new URLSearchParams(window.location.search).get("ask");
    if (q) {
      window.history.replaceState(null, "", window.location.pathname + (window.location.search.includes("embed=1") ? "?embed=1" : ""));
      setTimeout(() => sendRef.current(q.slice(0, 500)), 300);
    }
    return () => window.removeEventListener("dw-ask", onAsk);
  }, []);

  // ---- hands-free voice mode ----
  const [voiceLang, setVoiceLang] = useState(pickDefaultLang);
  voiceLangRef.current = voiceLang;
  const [interim, setInterim] = useState("");
  const [voiceNote, setVoiceNote] = useState("");
  const voiceRef = useRef(null);
  const sendRef = useRef(null);
  const sendingRef = useRef(false);
  const chatActiveRef = useRef(false);
  const pendingVoice = useRef("");
  sendRef.current = send;
  sendingRef.current = sending;
  chatActiveRef.current = messages.length > 1;
  const lastCardsRef = useRef([]);
  lastCardsRef.current = visibleCards(messages);

  const onVoiceFinal = useCallback((said) => {
    if (!shouldSendUtterance(said, chatActiveRef.current)) {
      setVoiceNote(t(uiLRef.current, "didNotCatch"));
      return;
    }
    const pick = resolvePick(said, lastCardsRef.current);
    if (pick) {
      markVoiceFlow(isStrongReserve(said) ? "reserve" : undefined);
      openCardRef.current(pick);
      return;
    }
    if (lastCardsRef.current.length && hasPickIntent(said)) {
      setVoiceNote(t(uiLRef.current, "whichOne"));
      return;
    }
    if (sendingRef.current) {
      pendingVoice.current = `${pendingVoice.current} ${said}`.trim();
      return;
    }
    sendRef.current(said, { fromVoice: true });
  }, []);

  useEffect(() => {
    if (!sending && pendingVoice.current) {
      const queued = pendingVoice.current;
      pendingVoice.current = "";
      sendRef.current(queued, { fromVoice: true });
    }
  }, [sending]);

  const stopVoice = useCallback((reason) => {
    if (voiceRef.current) voiceRef.current.destroy();
    voiceRef.current = null;
    if (reason !== "done") { pendingVoice.current = ""; voiceSessionRef.current = false; }   // silence, errors and the stop button end voice mode
    setListening(false);
    setInterim("");
    if (reason !== "done") setVoiceNote(reason ? stopText(uiLRef.current, reason) : "");
  }, []);

  const startListening = useCallback(() => {
    setVoiceNote("");
    const eng = createVoiceEngine({
      lang: voiceLangRef.current,
      onInterim: setInterim,
      onFinal: onVoiceFinal,
      onStop: stopVoice,
      once: true,
      idleMs: 12000,
    });
    if (!eng) { voiceSessionRef.current = false; setVoiceNote(stopText(uiLRef.current, "unsupported")); return; }
    voiceRef.current = eng;
    eng.start();
    setListening(true);
  }, [onVoiceFinal, stopVoice]);
  startListeningRef.current = startListening;

  // The assistant just asked something by voice and finished speaking: open the mic for the answer.
  const listenAgain = useCallback(() => {
    if (!voiceSessionRef.current || voiceRef.current) return;
    if (autoTurnsRef.current >= MAX_AUTO_TURNS) { voiceSessionRef.current = false; return; }
    autoTurnsRef.current += 1;
    setTimeout(() => {      // a short pause, so the end of the spoken question is not heard as the answer
      if (voiceSessionRef.current && !voiceRef.current && !sendingRef.current && startListeningRef.current) startListeningRef.current();
    }, 300);
  }, []);

  const toggleVoice = () => {
    unlockAudio();                        // this tap lets the voice talk later without another tap (Safari, iPhone)
    if (listening) { voiceSessionRef.current = false; stopVoice(); return; }
    if (voiceOutput) prefetchCues({ preferred: voiceLangRef.current, gender: getVoiceGender(), count: 1 });   // the first "hmm" is ready before the first answer
    cancelSpeech();                       // tapping the mic while the assistant talks: it stops and listens
    speakIdRef.current += 1;
    setSpeakingReply(false);
    voiceSessionRef.current = true;
    autoTurnsRef.current = 0;
    startListening();
  };

  const changeVoiceLang = (code) => {
    setVoiceLang(code);
    voiceLangRef.current = code;
    saveLang(code);
    if (voiceRef.current) voiceRef.current.setLang(code);
  };

  // do not listen while the bot is speaking (it would hear itself)
  useEffect(() => {
    if (voiceRef.current) voiceRef.current.setPaused(speakingReply);
  }, [speakingReply]);

  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => () => { voiceSessionRef.current = false; speakIdRef.current += 1; cancelSpeech(); if (voiceRef.current) voiceRef.current.destroy(); }, []);

  const stopSpeaking = () => {
    speakIdRef.current += 1;              // the reply that was being spoken must not open the mic when it is cut short
    voiceSessionRef.current = false;
    cancelSpeech();
    setSpeakingReply(false);
  };

  const [chatLang, setChatLangState] = useState(getChatLang);
  const uiL = chatLang || "en";                 // every line on this screen is in the picked language
  uiLRef.current = uiL;
  // the mic recording on the server's side says "Hearing you..." / "Understanding...": shown in the chat's language
  const interimText = (v) => (v === "Hearing you..." ? t(uiL, "hearing") : v === "Understanding..." ? t(uiL, "understanding") : v);
  // the visitor picks a language: the mic listens for it, and the answer (on screen and spoken) is in it
  const pickLanguage = (pick) => {
    setChatLang(pick.code);
    setChatLangState(pick.code);
    changeVoiceLang(pick.voice);
    setMessages((list) => [...list, { id: `lang-${Date.now()}`, role: "assistant", text: pick.line }]);
    // the conversation starts here: the assistant asks where to go (in the picked language), then listens for the answer
    unlockAudio();
    cancelSpeech();
    if (voiceRef.current) { voiceRef.current.destroy(); voiceRef.current = null; setListening(false); }
    const id = speakIdRef.current + 1;
    speakIdRef.current = id;
    voiceSessionRef.current = !!hasSpeechRecognition();
    autoTurnsRef.current = 0;
    if (!voiceOutput) { if (voiceSessionRef.current) startListeningRef.current(); return; }
    if (voiceSessionRef.current) prefetchCues({ preferred: pick.voice, gender: getVoiceGender(), count: 1 });
    setSpeakingReply(true);
    speak(pick.line, {
      preferred: pick.voice, gender: getVoiceGender(),
      onStart: (kind) => setEngine(kind),
      onEnd: (spoken) => {
        if (id !== speakIdRef.current) return;
        setSpeakingReply(false);
        if (voiceSessionRef.current) {
          if (spoken) listenAgain(); else startListeningRef.current();
        }
      },
    });
  };

  const pickedOnly = messages.length === 2 && String(messages[1].id || "").startsWith("lang-");
  const showStarters = messages.length <= 1 || pickedOnly;
  const showLangs = messages.length <= 1;

  return (
    <div className={embedded ? "agent-page destino embedded" : "agent-page destino"} data-testid="agent-page">
      <div className="agent-header">
        <div className="agent-identity">
          <Mascot size={44} className="agent-avatar-img" />
          <div>
            <div className="agent-name">Destino AI</div>
            <div className="agent-status">
              <span className="voice-who" data-testid="voice-status" title={voiceOutput && engine ? t(uiL, engine === "natural" ? "naturalVoice" : "deviceVoice") : ""}>
                {t(uiL, "assistantSub")}
              </span>
            </div>
          </div>
        </div>
        <div className="agent-actions">
          {!embedded && (
            <button className="dw-feedback-btn" onClick={() => setFeedbackOpen(true)} data-testid="give-feedback">
              <MessageSquareText size={14}/> <span>{t(uiL, "giveFeedback")}</span>
            </button>
          )}
          <button className="new-chat-btn" onClick={newChat} title={t(uiL, "newChatTitle")} data-testid="new-chat">
            <MessageSquarePlus size={15}/> <span className="new-chat-label">{t(uiL, "newChat")}</span>
          </button>
          <button
            className={voiceOutput ? "speaker-btn on" : "speaker-btn"}
            title={t(uiL, voiceOutput ? "voiceOn" : "voiceOff")}
            aria-pressed={voiceOutput}
            onClick={() => { setVoiceOutput(v => !v); if (voiceOutput) stopSpeaking(); }}
            data-testid="toggle-voice-output"
          >
            {voiceOutput ? <Volume2 size={18}/> : <VolumeX size={18}/>}
          </button>
          {speakingReply && (
            <button className="new-chat-btn" onClick={stopSpeaking} data-testid="stop-speaking">{t(uiL, "stop")}</button>
          )}
        </div>
      </div>

      <div className="agent-messages" data-testid="agent-messages">
        <MapPin className="agent-watermark" aria-hidden="true" />
        {messages.map((m) => (
          <MessageBubble key={m.id} msg={m} onOpenCard={openCard} onMore={loadMore} onOpenRide={openRide} onOpenGrocery={openGrocery} onRetry={retry} uiLang={uiL}/>
        ))}
        <div ref={endRef}/>
      </div>

      {showLangs && (
        <div className="agent-starters lang-picks" data-testid="lang-picks">
          <div className="starter-label">Choose your language</div>
          <div className="starter-chips">
            {LANG_PICKS.map((l) => (
              <button key={l.code} onClick={() => pickLanguage(l)} aria-pressed={(chatLang || "en") === l.code} data-testid={`lang-${l.code}`}>
                {l.label}
              </button>
            ))}
          </div>
        </div>
      )}

      {showStarters && (
        <div className="agent-starters">
          <div className="starter-label">{t(uiL, "trySaying")}</div>
          <div className="starter-cards">
            {QUICK_STARTERS.filter((s) => DESIGN_STARTERS.includes(s.key))
              .sort((a, b) => DESIGN_STARTERS.indexOf(a.key) - DESIGN_STARTERS.indexOf(b.key))
              .map((s) => {
                const Icon = s.icon;
                const i = QUICK_STARTERS.indexOf(s);
                return (
                  <button key={s.key} onClick={() => send(t(uiL, s.key))} data-testid={`starter-${i}`}>
                    <Icon size={18} className="starter-icon"/> <span>{t(uiL, s.key)}</span> <ChevronRight size={16} className="starter-go"/>
                  </button>
                );
              })}
          </div>
        </div>
      )}

      <form
        className="agent-compose"
        onSubmit={(e) => { e.preventDefault(); send(undefined, { fromVoice: false }); }}
      >
        <button
          type="button"
          className={listening ? "icon-btn listening" : "icon-btn"}
          onClick={toggleVoice}
          aria-label={t(uiL, "voiceInput")}
          data-testid="voice-mic-btn"
          title={t(uiL, listening ? "stopListening" : "tapSpeak")}
        >
          <Mic size={18}/>
        </button>
        <select
          className="voice-lang"
          value={voiceLang}
          onChange={(e) => {
            const code = e.target.value;
            changeVoiceLang(code);
            // the mic language chosen here is the chat's language too (Hinglish stays Hinglish when English is chosen for the mic)
            const lang = code.split("-")[0];
            if (!(lang === "en" && chatLang === "hinglish")) { setChatLang(lang); setChatLangState(lang); }
          }}
          aria-label={t(uiL, "voiceLanguage")}
          data-testid="voice-lang"
        >
          {VOICE_LANGS.map((l) => (
            <option key={l.code} value={l.code}>{l.label}</option>
          ))}
        </select>
        <input
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder={listening ? (interimText(interim) || t(uiL, "listening")) : sending ? t(uiL, "thinking") : t(uiL, "placeholder")}
          autoFocus
          data-testid="agent-input"
        />
        <button type="submit" className="icon-btn primary send-btn" aria-label={t(uiL, "send")} disabled={sending || !text.trim()} data-testid="agent-send">
          <Send size={18}/>
        </button>
      </form>

      {listening && (
        <div className="voice-live" role="status">
          <span className="voice-dot" /> {t(uiL, "liveBar")}
        </div>
      )}
      {voiceNote && <div className="voice-note" role="status">{voiceNote}</div>}
      <FeedbackModal open={feedbackOpen} onClose={closeFeedback} lang={uiL} session={chatSession} />

    </div>
  );
}
