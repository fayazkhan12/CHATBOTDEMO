import axios from "axios";

export const API = `${process.env.REACT_APP_BACKEND_URL}/api`;

export const http = axios.create({ baseURL: API, withCredentials: true });

http.interceptors.request.use((config) => {
  const token = localStorage.getItem("dw_token");
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

// Inside the website's chat popup: when the DestinoWay login the chat holds has run out (the company answers "log in"), ask
// the website for its current access token (embed.js answers "dw:need-token" with setToken / getToken), log in with it and
// send the request once more. A visitor logged in on the website is never asked to log in again in the chat.
const embedded = () => typeof window !== "undefined" && window.parent && window.parent !== window;

export function askWebsiteForLogin(timeoutMs = 8000) {
  if (!embedded()) return Promise.resolve(false);
  return new Promise((resolve) => {
    let done = false;
    const finish = (ok) => {
      if (done) return;
      done = true;
      window.removeEventListener("dw:handoff-done", onDone);
      clearTimeout(timer);
      window.__dwForceHandoff = false;
      resolve(ok);
    };
    const onDone = (e) => finish(!!(e && e.detail && e.detail.ok));
    const timer = setTimeout(() => finish(false), timeoutMs);
    window.addEventListener("dw:handoff-done", onDone);
    window.__dwForceHandoff = true;                 // the same token as before is still sent to the server again
    window.parent.postMessage({ type: "dw:need-token" }, "*");
  });
}

const needsLogin = (res) => {
  const url = String((res && res.config && res.config.url) || "");
  if (url.startsWith("/auth/")) return false;
  if (res && res.status === 401) return true;
  return !!(res && res.data && res.data.available === false && res.data.reason === "login");     // hotel price check
};

http.interceptors.response.use(
  async (res) => {
    if (needsLogin(res) && embedded() && !res.config.__dwRetried && (await askWebsiteForLogin())) {
      return http({ ...res.config, __dwRetried: true });
    }
    return res;
  },
  async (err) => {
    const res = err && err.response;
    if (res && needsLogin(res) && embedded() && !(err.config || {}).__dwRetried && (await askWebsiteForLogin())) {
      return http({ ...err.config, __dwRetried: true });
    }
    throw err;
  },
);

export const loadRazorpay = () =>
  new Promise((resolve) => {
    if (window.Razorpay) return resolve(true);
    const s = document.createElement("script");
    s.src = "https://checkout.razorpay.com/v1/checkout.js";
    s.onload = () => resolve(true);
    s.onerror = () => resolve(false);
    document.body.appendChild(s);
  });
