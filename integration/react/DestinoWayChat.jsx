// DestinoWay chat for a React website.
//
//   import DestinoWayChat from "./DestinoWayChat";
//   <DestinoWayChat accessToken={auth.accessToken} />
//
// Put it once, in the root layout, so the chat button shows on every page. Pass the logged-in customer's DestinoWay
// access token (or nothing when logged out). Everything else (hotel, bus and any service added later, the microphone,
// the spoken replies, the languages) comes with the chat itself, so the website never changes for them.
//
// Props
//   accessToken  string | null   the customer's access token; null/"" logs the chat out
//   src          string          the chat's embed.js (default: live chat)
//   position     "right" | "left"
//   openOnLoad   boolean
//   label        string          button tooltip and screen-reader name
//   onBooking    (b) => void     a booking was confirmed in the chat: { bookingId, service, status }
//
// Also exported:
//   askDestinoWay("Hotels in Jaipur")   open the chat and ask it, e.g. from an "Ask AI" button on a hotel or bus page
import { useEffect, useRef } from "react";

const LIVE = "https://destinoway-chatbot-web.onrender.com/embed.js";

export function askDestinoWay(text) {
  if (typeof window !== "undefined" && window.DestinoWayChat) window.DestinoWayChat.ask(text);
}

export default function DestinoWayChat({ accessToken = null, src = LIVE, position = "right", openOnLoad = false, label, onBooking }) {
  const tokenRef = useRef(accessToken);
  const bookingRef = useRef(onBooking);
  tokenRef.current = accessToken;
  bookingRef.current = onBooking;

  // load embed.js once; the chat asks for the token through getToken whenever it opens
  useEffect(() => {
    window.DestinoWayChatConfig = {
      ...(window.DestinoWayChatConfig || {}),
      getToken: () => tokenRef.current || "",
      onBooking: (b) => { if (typeof bookingRef.current === "function") bookingRef.current(b); },
    };
    if (document.querySelector("script[data-destinoway-chat]")) return;
    const s = document.createElement("script");
    s.src = src;
    s.defer = true;
    s.setAttribute("data-destinoway-chat", "");
    if (position === "left") s.setAttribute("data-position", "left");
    if (openOnLoad) s.setAttribute("data-open", "true");
    if (label) s.setAttribute("data-label", label);
    document.body.appendChild(s);
  }, [src, position, openOnLoad, label]);

  // log in after login and token renewal, log out on logout
  useEffect(() => {
    const chat = window.DestinoWayChat;
    if (!chat) return;            // not loaded yet: getToken hands it over when the chat opens
    if (accessToken) chat.setToken(accessToken);
    else chat.logout();
  }, [accessToken]);

  return null;
}
