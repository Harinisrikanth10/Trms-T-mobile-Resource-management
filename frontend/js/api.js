/* All calls to the Flask backend. Every call throws Error(message) on failure. */
const BASE = location.protocol === "file:" ? "http://127.0.0.1:5000" : "";

const Api = {
  async _fetch(url, opts) {
    let res;
    try {
      res = await fetch(BASE + url, opts);
    } catch {
      throw new Error("Cannot reach the server. Is the app running (python app.py)?");
    }
    if (!res.ok) {
      let msg = `Request failed (${res.status})`;
      try { msg = (await res.json()).error || msg; } catch { /* not json */ }
      throw new Error(msg);
    }
    return res;
  },
  async json(url, body, method = "POST") {
    const res = await this._fetch(url, {
      method,
      headers: body ? { "Content-Type": "application/json" } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    });
    return res.json();
  },
  meta: () => Api.json("/api/meta", null, "GET"),
  status: () => Api.json("/api/status", null, "GET"),
  options: (p) => Api.json("/api/options", p),
  search: (p) => Api.json("/api/search", p),
  suggest: (q) => Api.json("/api/suggest?q=" + encodeURIComponent(q), null, "GET"),
  history: () => Api.json("/api/history", null, "GET"),
  clearHistory: () => Api.json("/api/history", null, "DELETE"),
  upload(file) {
    const fd = new FormData();
    fd.append("file", file);
    return Api._fetch("/api/upload", { method: "POST", body: fd }).then((r) => r.json());
  },
  async exportFile(body) {
    const res = await Api._fetch("/api/export", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    const m = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") || "");
    downloadBlob(await res.blob(), m ? m[1] : "TRMS_export." + body.format);
  },
};
