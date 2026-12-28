/*
 * DestinoWay chatbot popup.
 * Put one line on any page:
 *   <script src="https://<chatbot-web>/embed.js" defer></script>
 * Optional attributes on the script tag:
 *   data-position="left"   button on the bottom-left instead of bottom-right
 *   data-open="true"       open the chat when the page loads
 *   data-label="Chat with us"
 *
 * Login handoff (the visitor is already logged in on the website, so the chat does not ask again):
 *   DestinoWayChat.setToken(accessToken)   after login, and again whenever the website renews the access token
 *   DestinoWayChat.logout()                when the visitor logs out of the website
 * or let the chat ask for it whenever it needs it:
 *   window.DestinoWayChatConfig = { getToken: function () { return localStorage.getItem("accessToken"); } };  // may return a Promise
 * Only the ACCESS token is passed, never the refresh token.
 *
 * More:
 *   DestinoWayChat.ask("Hotels in Jaipur")  opens the chat and asks it (an "Ask AI" button on a hotel or bus page)
 *   window.DestinoWayChatConfig.onBooking = function (b) { ... }   called when a booking is confirmed in the chat:
 *     b = { bookingId, service, status }; also sent as the window event "destinoway:booking"
 */
(function () {
  if (window.__destinoWayChat) return;
  window.__destinoWayChat = true;

  var script = document.currentScript || (function () {
    var all = document.getElementsByTagName("script");
    for (var i = all.length - 1; i >= 0; i--) {
      if (/\/embed\.js(\?|$)/.test(all[i].src)) return all[i];
    }
    return null;
  })();
  var origin = script ? new URL(script.src, location.href).origin : location.origin;
  var left = script && script.getAttribute("data-position") === "left";
  var openNow = script && script.getAttribute("data-open") === "true";
  var label = (script && script.getAttribute("data-label")) || "Chat with DestinoWay";
  var side = left ? "left" : "right";
  var BRAND = "#BA611E";
  var ICON_X = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M18 6 6 18M6 6l12 12"/></svg>';
  var ICON_BACK = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M19 12H5M12 19l-7-7 7-7"/></svg>';
  var ICON_GROW = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 3h6v6M9 21H3v-6M21 3l-7 7M3 21l7-7"/></svg>';
  var ICON_SHRINK = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 14h6v6M20 10h-6V4M14 10l7-7M3 21l7-7"/></svg>';
  var ICON_CHAT = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>';

  // the design (Figma "Ai minimize ui" / "Ai maximize ui" / mobile): a white bar with the logo, "Give Feedback",
  // full screen or small window, and close; on a phone: back, "Give Feedback", close
  var css = "" +
    ".dw-chat-btn{position:fixed;bottom:20px;" + side + ":20px;z-index:2147483000;width:64px;height:64px;border-radius:50%;" +
    "border:0;padding:0;background:#fff;color:" + BRAND + ";cursor:pointer;box-shadow:0 6px 20px rgba(30,27,75,.25);display:flex;" +
    "align-items:center;justify-content:center;transition:transform .15s;overflow:hidden}" +
    ".dw-chat-btn:hover{transform:scale(1.06)}" +
    ".dw-chat-btn:focus-visible{outline:3px solid " + BRAND + ";outline-offset:2px}" +
    ".dw-chat-btn img{width:100%;height:100%;object-fit:cover}" +
    ".dw-chat-btn svg{width:28px;height:28px}" +
    ".dw-chat-box{position:fixed;bottom:96px;" + side + ":20px;z-index:2147483000;width:406px;height:640px;" +
    "max-height:calc(100vh - 116px);border-radius:16px;overflow:hidden;background:#FEF2E7;" +
    "box-shadow:0 12px 40px rgba(30,27,75,.28);display:none;flex-direction:column}" +
    ".dw-chat-box.dw-open{display:flex}" +
    ".dw-chat-box.dw-max~.dw-chat-btn{display:none}" +
    ".dw-chat-box.dw-max{top:0;bottom:0;left:0;right:0;width:auto;height:auto;max-height:none;border-radius:0}" +
    ".dw-chat-head{display:flex;align-items:center;gap:10px;padding:0 14px;height:57px;flex:none;background:#fff;" +
    "border-bottom:1px solid #F1E4D8;font:500 14px/1 Roboto,system-ui,-apple-system,Segoe UI,sans-serif}" +
    ".dw-chat-box.dw-max .dw-chat-head{height:60px;padding:0 clamp(16px,6vw,86px)}" +
    ".dw-chat-logo{display:flex;align-items:center;gap:6px;flex:1;min-width:0;text-decoration:none;" +
    "font:800 17px/1 Jost,Roboto,system-ui,sans-serif;letter-spacing:.06em;color:#1E1B4B}" +
    ".dw-chat-logo img{width:24px;height:24px}" +
    ".dw-chat-logo b{color:#E8A31C;font-weight:800}" +
    ".dw-chat-fb{height:32px;padding:0 16px;border:0;border-radius:8px;background:" + BRAND + ";color:#fff;cursor:pointer;" +
    "font:500 14px Roboto,system-ui,sans-serif;white-space:nowrap}" +
    ".dw-chat-fb:hover{background:#A0521A}" +
    ".dw-chat-box.dw-max .dw-chat-fb{position:absolute;left:50%;transform:translateX(-50%)}" +
    ".dw-chat-tools{display:flex;align-items:center;gap:10px;flex:none}" +
    ".dw-chat-icon{width:34px;height:34px;border:0;border-radius:50%;background:transparent;color:#1E1B4B;cursor:pointer;" +
    "display:grid;place-items:center;padding:0}" +
    ".dw-chat-icon svg{width:20px;height:20px}" +
    ".dw-chat-icon.dw-x{background:#ECECF2}" +
    ".dw-chat-icon:hover{background:#F2F2F6}" +
    ".dw-chat-back{display:none}" +
    ".dw-chat-box iframe{flex:1;width:100%;border:0;background:#fff}" +
    "@media (max-width:600px){.dw-chat-box,.dw-chat-box.dw-max{top:0;bottom:0;left:0;right:0;width:auto;height:auto;max-height:none;border-radius:0}" +
    ".dw-chat-box.dw-open~.dw-chat-btn{display:none}" +
    ".dw-chat-head{justify-content:space-between;height:61px}.dw-chat-logo,.dw-chat-grow{display:none}" +
    ".dw-chat-back{display:grid;width:44px;height:44px;border:1px solid #ECECF2;background:#fff}" +
    ".dw-chat-icon.dw-x{width:44px;height:44px;border:1px solid #ECECF2;background:#fff}" +
    ".dw-chat-fb{height:40px;border-radius:999px;padding:0 20px}}";
  var style = document.createElement("style");
  style.textContent = css;
  document.head.appendChild(style);

  var box = document.createElement("div");
  box.className = "dw-chat-box";
  box.setAttribute("role", "dialog");
  box.setAttribute("aria-label", label);

  function iconButton(cls, html, aria) {
    var b = document.createElement("button");
    b.type = "button";
    b.className = "dw-chat-icon " + cls;
    b.innerHTML = html;
    b.setAttribute("aria-label", aria);
    b.title = aria;
    return b;
  }
  var head = document.createElement("div");
  head.className = "dw-chat-head";
  var back = iconButton("dw-chat-back", ICON_BACK, "Back");
  var logo = document.createElement("a");
  logo.className = "dw-chat-logo";
  logo.href = origin + "/";
  logo.target = "_blank";
  logo.rel = "noopener";
  logo.innerHTML = '<img src="' + origin + '/logo-mark.png" alt=""><span>DESTINO<b>W</b>AY</span>';
  var feedback = document.createElement("button");
  feedback.type = "button";
  feedback.className = "dw-chat-fb";
  feedback.textContent = "Give Feedback";
  var tools = document.createElement("span");
  tools.className = "dw-chat-tools";
  var grow = iconButton("dw-chat-grow", ICON_GROW, "Full screen");
  var close = iconButton("dw-x", ICON_X, "Close chat");
  tools.appendChild(grow);
  tools.appendChild(close);
  head.appendChild(back);
  head.appendChild(logo);
  head.appendChild(feedback);
  head.appendChild(tools);
  box.appendChild(head);

  var btn = document.createElement("button");
  btn.type = "button";
  btn.className = "dw-chat-btn";
  btn.setAttribute("aria-label", label);
  btn.title = label;
  // the design's Destino AI robot; the chat bubble icon if the picture does not load
  var face = document.createElement("img");
  face.alt = "";
  face.src = origin + "/destino/launcher.png";
  face.onerror = function () { btn.innerHTML = ICON_CHAT; btn.style.background = BRAND; btn.style.color = "#fff"; };
  btn.appendChild(face);

  var frame = null;
  var ready = false;          // the chat inside the popup has loaded and asked for the login
  var token = "";

  function send(msg) {
    if (frame && ready && frame.contentWindow) frame.contentWindow.postMessage(msg, origin);
  }
  // asked = the chat needs a login now: say "no login" at once instead of leaving it waiting
  function sendToken(asked) {
    var cfg = window.DestinoWayChatConfig || {};
    var none = function () { if (asked) send({ type: "dw:no-token" }); };
    if (typeof cfg.getToken === "function") {
      Promise.resolve().then(function () { return cfg.getToken(); }).then(function (t) {
        if (typeof t === "string" && t) { token = t.replace(/^Bearer\s+/i, ""); send({ type: "dw:token", token: token }); }
        else none();
      }).catch(none);
    } else if (token) {
      send({ type: "dw:token", token: token });
    } else none();
  }
  window.addEventListener("message", function (e) {
    if (!frame || e.source !== frame.contentWindow || e.origin !== origin) return;
    var t = e.data && e.data.type;
    if (t === "dw:ready") { ready = true; sendToken(); flushAsk(); }
    else if (t === "dw:need-token") sendToken(true);
    else if (t === "dw:booking") {
      var b = { bookingId: String(e.data.bookingId || ""), service: String(e.data.service || ""), status: String(e.data.status || "") };
      var cfg = window.DestinoWayChatConfig || {};
      try { if (typeof cfg.onBooking === "function") cfg.onBooking(b); } catch (err) { /* the website's own handler */ }
      try { window.dispatchEvent(new CustomEvent("destinoway:booking", { detail: b })); } catch (err) { /* old browser */ }
    }
  });

  var pendingAsk = "";
  var pendingFeedback = false;
  function flushAsk() {
    if (pendingAsk && ready) { send({ type: "dw:ask", text: pendingAsk }); pendingAsk = ""; }
    if (pendingFeedback && ready) { send({ type: "dw:feedback" }); pendingFeedback = false; }
  }

  function open() {
    if (!frame) {
      frame = document.createElement("iframe");
      frame.src = origin + "/?embed=1";
      frame.title = label;
      // Voice search needs the microphone inside the popup.
      frame.allow = "microphone; clipboard-write; geolocation";
      box.appendChild(frame);
    }
    box.classList.add("dw-open");
    btn.setAttribute("aria-expanded", "true");
    if (ready) sendToken();       // the newest token each time the chat opens (the chat skips one it already has)
  }
  function hide() {
    box.classList.remove("dw-open");
    btn.setAttribute("aria-expanded", "false");
    btn.focus();
  }
  btn.addEventListener("click", function () {
    box.classList.contains("dw-open") ? hide() : open();
  });
  close.addEventListener("click", hide);
  back.addEventListener("click", hide);
  grow.addEventListener("click", function () {
    var big = !box.classList.contains("dw-max");
    box.classList.toggle("dw-max", big);
    grow.innerHTML = big ? ICON_SHRINK : ICON_GROW;
    var tip = big ? "Small window" : "Full screen";
    grow.setAttribute("aria-label", tip);
    grow.title = tip;
  });
  feedback.addEventListener("click", function () {
    if (!box.classList.contains("dw-open")) open();
    if (ready) send({ type: "dw:feedback" });
    else pendingFeedback = true;
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && box.classList.contains("dw-open")) hide();
  });

  function mount() {
    document.body.appendChild(box);
    document.body.appendChild(btn);
    if (openNow) open();
  }
  if (document.body) mount();
  else document.addEventListener("DOMContentLoaded", mount);

  window.DestinoWayChat = {
    open: open,
    close: hide,
    feedback: function () { feedback.click(); },
    setToken: function (t) {
      token = typeof t === "string" ? t.replace(/^Bearer\s+/i, "") : "";
      if (token) send({ type: "dw:token", token: token });
    },
    logout: function () { token = ""; send({ type: "dw:logout" }); },
    ask: function (text) {
      pendingAsk = String(text || "").slice(0, 500).trim();
      open();
      flushAsk();
    },
  };
})();
