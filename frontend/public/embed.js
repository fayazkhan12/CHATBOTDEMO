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
  var ORANGE = "#E8820C";

  var css = "" +
    ".dw-chat-btn{position:fixed;bottom:20px;" + side + ":20px;z-index:2147483000;width:60px;height:60px;border-radius:50%;" +
    "border:0;background:" + ORANGE + ";color:#fff;cursor:pointer;box-shadow:0 6px 20px rgba(0,0,0,.25);display:flex;" +
    "align-items:center;justify-content:center;transition:transform .15s}" +
    ".dw-chat-btn:hover{transform:scale(1.06)}" +
    ".dw-chat-btn:focus-visible{outline:3px solid #fff;outline-offset:2px}" +
    ".dw-chat-btn svg{width:28px;height:28px}" +
    ".dw-chat-box{position:fixed;bottom:92px;" + side + ":20px;z-index:2147483000;width:400px;height:640px;" +
    "max-height:calc(100vh - 112px);border-radius:16px;overflow:hidden;background:#fff;" +
    "box-shadow:0 12px 40px rgba(0,0,0,.3);display:none;flex-direction:column}" +
    ".dw-chat-box.dw-open{display:flex}" +
    ".dw-chat-head{display:flex;align-items:center;justify-content:space-between;padding:10px 14px;background:" + ORANGE + ";" +
    "color:#fff;font:600 15px/1.2 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}" +
    ".dw-chat-head button{background:transparent;border:0;color:#fff;font-size:22px;line-height:1;cursor:pointer;padding:4px 8px}" +
    ".dw-chat-head a{color:#fff;font-size:12px;opacity:.9;margin-right:6px;text-decoration:underline}" +
    ".dw-chat-box iframe{flex:1;width:100%;border:0;background:#fff}" +
    "@media (max-width:600px){.dw-chat-box{top:0;bottom:0;left:0;right:0;width:auto;height:auto;max-height:none;border-radius:0}" +
    ".dw-chat-box.dw-open~.dw-chat-btn{display:none}}";
  var style = document.createElement("style");
  style.textContent = css;
  document.head.appendChild(style);

  var box = document.createElement("div");
  box.className = "dw-chat-box";
  box.setAttribute("role", "dialog");
  box.setAttribute("aria-label", label);

  var head = document.createElement("div");
  head.className = "dw-chat-head";
  var title = document.createElement("span");
  title.textContent = "DestinoWay AI";
  var tools = document.createElement("span");
  var full = document.createElement("a");
  full.href = origin + "/";
  full.target = "_blank";
  full.rel = "noopener";
  full.textContent = "Open full";
  var close = document.createElement("button");
  close.type = "button";
  close.setAttribute("aria-label", "Close chat");
  close.textContent = "×";
  tools.appendChild(full);
  tools.appendChild(close);
  head.appendChild(title);
  head.appendChild(tools);
  box.appendChild(head);

  var btn = document.createElement("button");
  btn.type = "button";
  btn.className = "dw-chat-btn";
  btn.setAttribute("aria-label", label);
  btn.title = label;
  btn.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>';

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
  function flushAsk() {
    if (pendingAsk && ready) { send({ type: "dw:ask", text: pendingAsk }); pendingAsk = ""; }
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
