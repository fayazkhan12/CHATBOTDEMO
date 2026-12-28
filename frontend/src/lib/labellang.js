// The language of the labels on screen (cards, notes, buttons) when the visitor picked one at the start. The pick wins, as
// on the server: English words in a Hindi chat, or "hai" in an English one, do not move it. Only a message written in another
// script (Tamil letters after picking Hindi) means the visitor changed the language.
const scriptOf = (l) => (l === "en" || l === "hinglish" ? "latin" : l === "hi" || l === "mr" ? "deva" : l);

export function labelLang(lastMessageLang, picked) {
  const s = scriptOf(lastMessageLang || "en");
  return s !== "latin" && s !== scriptOf(picked) ? lastMessageLang : picked;
}
