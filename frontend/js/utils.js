/* Shared helpers: DOM, escaping, toasts, theme, dates, downloads. */
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

function esc(v) {
  return String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function escRe(s) { return String(s).replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); }

function debounce(fn, ms = 250) {
  let t;
  return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); };
}

function toast(msg, type = "info", ms = 4500) {
  const el = document.createElement("div");
  el.className = "toast " + (type === "error" ? "err" : type === "ok" ? "ok" : "");
  el.textContent = msg;
  $("#toasts").appendChild(el);
  setTimeout(() => el.remove(), ms);
}

/* localStorage can throw (private windows etc.), so always guard it */
const store = {
  get(k, d = null) { try { const v = localStorage.getItem(k); return v === null ? d : v; } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch { /* ignore */ } },
};

const Theme = {
  init() {
    const saved = store.get("trms-theme");
    const pref = window.matchMedia && matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
    this.set(saved || pref, false);
    $("#themeBtn").addEventListener("click", () => this.set(document.documentElement.dataset.theme === "dark" ? "light" : "dark"));
  },
  set(t, save = true) {
    document.documentElement.dataset.theme = t;
    $("#themeBtn").textContent = t === "dark" ? "☀ Light" : "☾ Dark";
    if (save) store.set("trms-theme", t);
  },
};

/* 2026-11-16 -> 16-11-2026 */
function fmtDate(v) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(v || "");
  return m ? `${m[3]}-${m[2]}-${m[1]}` : v;
}

function timeAgo(iso) {
  const t = new Date(iso).getTime();
  if (!t) return "";
  const s = Math.max(0, (Date.now() - t) / 1000);
  if (s < 60) return "just now";
  if (s < 3600) return Math.floor(s / 60) + " min ago";
  if (s < 86400) return Math.floor(s / 3600) + " h ago";
  return Math.floor(s / 86400) + " d ago";
}

function natCompare(a, b) {
  return String(a).localeCompare(String(b), undefined, { numeric: true, sensitivity: "base" });
}

function downloadBlob(blob, filename) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}
