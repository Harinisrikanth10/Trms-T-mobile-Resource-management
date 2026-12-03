/* Left sidebar: recent searches, filters (project, client, location, level) and data files. */
const Sidebar = {
  FILTER_KEYS: ["project_id", "project_name", "end_client", "location", "grade"],

  init() {
    $("#clearHistory").addEventListener("click", async () => { await Api.clearHistory(); this.loadHistory(); });
    $("#fileInput").addEventListener("change", (e) => { App.uploadFiles([...e.target.files]); e.target.value = ""; });
  },

  /* ---------- filters ---------- */
  selectEl(key) { return $("#f-" + key); },

  setFilters(filters) {
    this.FILTER_KEYS.forEach((k) => { this.selectEl(k).dataset.want = filters[k] || ""; });
  },

  /* Fill every dropdown from /api/options. Each list is narrowed by the other selected filters. */
  async refresh(filters) {
    const { options } = await Api.options({ filters });
    this.FILTER_KEYS.forEach((k) => {
      const sel = this.selectEl(k);
      const want = filters[k] || "";
      const list = options[k];
      sel.innerHTML = '<option value="">ALL</option>' +
        list.map((o) => `<option value="${esc(o.value)}">${esc(o.value)} (${o.count})</option>`).join("");
      if (want && !list.some((o) => o.value.toLowerCase() === want.toLowerCase())) {
        sel.insertAdjacentHTML("beforeend", `<option value="${esc(want)}">${esc(want)} (0)</option>`);
      }
      const match = list.find((o) => o.value.toLowerCase() === want.toLowerCase());
      sel.value = match ? match.value : want;
      sel.classList.toggle("active", !!sel.value);
    });
    // Project ID and Project Name are 1:1, so selecting one fills the other
    const out = { ...filters };
    if (filters.project_id && !filters.project_name && options.project_name.length === 1) out.project_name = options.project_name[0].value;
    if (filters.project_name && !filters.project_id && options.project_id.length === 1) out.project_id = options.project_id[0].value;
    if (out.project_id !== filters.project_id || out.project_name !== filters.project_name) {
      this.selectEl("project_id").value = out.project_id || "";
      this.selectEl("project_name").value = out.project_name || "";
    }
    const n = Object.values(out).filter(Boolean).length;
    $("#filterCount").textContent = n ? `(${n})` : "";
    return out;
  },

  /* ---------- history ---------- */
  async loadHistory() {
    try {
      const { items } = await Api.history();
      const box = $("#historyList");
      if (!items.length) { box.innerHTML = '<div class="none">Your last searches appear here.</div>'; return; }
      box.innerHTML = items.map((h, i) =>
        `<button data-i="${i}" title="${esc(h.label)}"><span class="hi">${h.kind === "filter" ? "▦" : "🔍"}</span>` +
        `<span class="ht">${esc(h.label)}<span class="hs">${h.result_count} result${h.result_count === 1 ? "" : "s"} · ${esc(timeAgo(h.created_at))}</span></span></button>`).join("");
      $$("button", box).forEach((b) => b.addEventListener("click", () => App.applyHistory(items[+b.dataset.i])));
    } catch { /* history is optional */ }
  },

  /* ---------- data files panel ---------- */
  renderData(status) {
    const box = $("#dataInfo");
    if (!status.loaded) {
      box.innerHTML = "No data loaded yet. Drop the Mphasis report and the client extract below.";
      return;
    }
    const c = status.counts, f = status.files;
    box.innerHTML =
      `<b>${c.mphasis}</b> Mphasis employees<br>` +
      `<b>${c.client_records}</b> client records · <b>${c.matched}</b> matched<br>` +
      `<b>${c.no_client}</b> without a client record<br>` +
      `<b>${c.client_only}</b> client people not in Mphasis<br>` +
      `<span title="${esc(f.mphasis)}">MPL: ${esc(f.mphasis)}</span><br>` +
      `<span title="${esc(f.client || "")}">Client: ${esc(f.client || "none")}</span>`;
  },
};
