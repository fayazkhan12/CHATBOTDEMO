import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { http } from "./api";

const AuthContext = createContext(null);

// Websites allowed to log their visitor into the chat popup: DestinoWay's own sites, local development, and any extra origin in
// REACT_APP_EMBED_ORIGINS (comma-separated, e.g. "https://partner.example.com").
export function trustedParent(origin) {
  let u;
  try { u = new URL(origin); } catch (e) { return false; }
  const extra = String(process.env.REACT_APP_EMBED_ORIGINS || "").split(",").map((x) => x.trim().replace(/\/$/, "")).filter(Boolean);
  if (extra.includes(u.origin)) return true;
  if (u.origin === window.location.origin) return true;                 // the chatbot's own test pages
  if (u.protocol === "https:" && (u.hostname === "destinoway.com" || u.hostname.endsWith(".destinoway.com"))) return true;
  return ["localhost", "127.0.0.1"].includes(u.hostname);
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    try {
      const { data } = await http.get("/auth/me");
      setUser(data);
    } catch {
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const loginEmail = async (email, password) => {
    const { data } = await http.post("/auth/login", { email, password });
    localStorage.setItem("dw_token", data.token);
    setUser(data.user);
    return data.user;
  };

  const signupEmail = async (name, email, password) => {
    const { data } = await http.post("/auth/signup", { name, email, password });
    localStorage.setItem("dw_token", data.token);
    setUser(data.user);
    return data.user;
  };

  // OTP login: step 1 sends the code, step 2 verifies it and logs the user in.
  const requestOtp = (channel, identifier) =>
    http.post("/auth/otp/request", { channel, identifier });

  const verifyOtp = async (channel, identifier, code, name) => {
    const { data } = await http.post("/auth/otp/verify", { channel, identifier, code, name });
    localStorage.setItem("dw_token", data.token);
    setUser(data.user);
    return data.user;
  };

  const logout = useCallback(async () => {
    try { await http.post("/auth/logout"); } catch { /* noop */ }
    localStorage.removeItem("dw_token");
    setUser(null);
  }, []);

  // Login handoff: inside the website's chat popup, the website sends its logged-in visitor's DestinoWay access token
  // (embed.js: DestinoWayChat.setToken). The chatbot checks it with the company API and logs the visitor in: no second login.
  const loginWithWebsiteToken = useCallback(async (accessToken) => {
    const { data } = await http.post("/auth/company/handoff", { access_token: accessToken });
    localStorage.setItem("dw_token", data.token);
    setUser(data.user);
    return data.user;
  }, []);

  useEffect(() => {
    if (typeof window === "undefined" || window.parent === window) return undefined;
    let last = "";
    const onMessage = (e) => {
      if (e.source !== window.parent || !trustedParent(e.origin)) return;
      const msg = e.data || {};
      if (msg.type === "dw:token" && typeof msg.token === "string" && msg.token && (msg.token !== last || window.__dwForceHandoff)) {
        last = msg.token;
        const told = (ok) => window.dispatchEvent(new CustomEvent("dw:handoff-done", { detail: { ok } }));
        loginWithWebsiteToken(msg.token).then(() => told(true)).catch(() => { last = ""; told(false); });
      } else if (msg.type === "dw:no-token") {
        window.dispatchEvent(new CustomEvent("dw:handoff-done", { detail: { ok: false } }));      // the website has no login either
      } else if (msg.type === "dw:logout") {
        last = "";
        logout();
      } else if (msg.type === "dw:feedback") {
        // the popup's "Give Feedback" button: the rating opens on the chat page (from a hotel page it goes back there first)
        if (window.location.pathname === "/") window.dispatchEvent(new CustomEvent("dw-feedback"));
        else window.location.assign("/?embed=1&feedback=1");
      } else if (msg.type === "dw:ask" && typeof msg.text === "string" && msg.text.trim()) {
        // the website's "Ask AI" button: the chat asks it (from the chat page; elsewhere it goes there first)
        const text = msg.text.trim().slice(0, 500);
        if (window.location.pathname === "/") window.dispatchEvent(new CustomEvent("dw-ask", { detail: text }));
        else window.location.assign(`/?embed=1&ask=${encodeURIComponent(text)}`);
      }
    };
    window.addEventListener("message", onMessage);
    window.parent.postMessage({ type: "dw:ready" }, "*");      // no data in it: the website answers with the token, if any
    return () => window.removeEventListener("message", onMessage);
  }, [loginWithWebsiteToken, logout]);

  return (
    <AuthContext.Provider value={{ user, loading, refresh, loginEmail, signupEmail, requestOtp, verifyOtp, logout, loginWithWebsiteToken }}>
      {children}
    </AuthContext.Provider>
  );
}

export const useAuth = () => useContext(AuthContext);
