/* App shell: search box + suggestions, filters, grouping, export, upload, theme. */
const App = {
  meta: null,
  filters: {},
  allClient: false,
  groupTouched: false,
  rows: [],
  sort: null,
  collapsed: new Set(),
  seq: 0,
  sugg: { items: [], idx: -1 },
  mode: "",
  suggestOff: false,     // true after a search was run, until the user types again

  async init() {
    Theme.init();
    Sidebar.init();
    this.bind();
    try {
      this.meta = await Api.meta();
      await this.loadData();
    } catch (e) {
      $("#message").textContent = e.message;
      toast(e.message, "error", 9000);
    }
  },

  /* (re)load everything that depends on the data files */
  async loadData() {
    const status = await Api.status();
    Sidebar.renderData(status);
    $("#asOn").hidden = !status.loaded;
    if (!status.loaded) {
      $("#message").textContent = "No data loaded yet. Upload the Mphasis report and the client extract in the sidebar.";
      $("#tableWrap").innerHTML = '<div class="placeholder">Drop the two Excel files in the sidebar to begin.</div>';
      return;
    }
    $("#asOn b").textContent = fmtDate(status.as_on);
    this.filters = await Sidebar.refresh(this.filters);
    await this.search(false);
    Sidebar.loadHistory();
  },

  params() {
    const filters = {};
    Object.entries(this.filters).forEach(([k, v]) => { if (v) filters[k] = v; });
    return { q: $("#q").value.trim(), filters, all_client: this.allClient };
  },

  async search(record) {
    const my = ++this.seq;
    const wrap = $("#tableWrap");
    wrap.classList.add("loading");
    try {
      const res = await Api.search({ ...this.params(), record });
      if (my !== this.seq) return;
      this.rows = res.rows;
      this.mode = res.mode;
      this.showUnderstood(res.interpretation);
      this.collapsed = new Set();
      const msg = $("#message");
      msg.textContent = res.message;
      msg.classList.toggle("warn", res.count === 0 || res.mode === "partial");
      $("#countPill").innerHTML = `<b>${res.count}</b> record${res.count === 1 ? "" : "s"}`;
      this.draw();
      if (record) Sidebar.loadHistory();
    } catch (e) {
      if (my !== this.seq) return;
      $("#message").textContent = e.message;
      toast(e.message, "error");
    } finally {
      if (my === this.seq) wrap.classList.remove("loading");
    }
  },

  /* "Understood as" chips: shows how a plain-English question was read */
  showUnderstood(info) {
    const box = $("#understood");
    if (!info) { box.hidden = true; box.innerHTML = ""; return; }
    const chips = info.conditions.map((c) => `<span class="chip">${esc(c)}</span>`)
      .concat(info.name_terms.length ? [`<span class="chip name">Name contains ${esc(info.name_terms.join(" "))}</span>`] : []);
    box.innerHTML = '<span class="faint">Understood as:</span>' + chips.join("") +
      info.notes.map((n) => `<span class="note">· ${esc(n)}</span>`).join("");
    box.hidden = false;
  },

  draw() {
    const group = $("#groupChk").checked;
    $("#groupBtns").hidden = !group;
    Table.render($("#tableWrap"), {
      columns: this.meta.columns, rows: this.rows, group, collapsed: this.collapsed, sort: this.sort,
      query: this.mode === "nlp" ? "" : this.params().q,
      onSort: (key) => {
        this.sort = this.sort && this.sort.key === key ? (this.sort.dir === "asc" ? { key, dir: "desc" } : null) : { key, dir: "asc" };
        this.draw();
      },
      onToggle: (g) => { this.collapsed.has(g) ? this.collapsed.delete(g) : this.collapsed.add(g); this.draw(); },
    });
  },

  /* ---------- events ---------- */
  bind() {
    const q = $("#q");
    q.addEventListener("input", () => { this.suggestOff = false; $("#qClear").hidden = !q.value; this.suggestSoon(q.value); });
    q.addEventListener("keydown", (e) => this.onKey(e));
    q.addEventListener("blur", () => setTimeout(() => this.hideSuggest(), 120));
    $("#searchBtn").addEventListener("click", () => { this.hideSuggest(); this.search(true); });
    $$("#examples .ex").forEach((b) => b.addEventListener("click", () => {
      q.value = b.textContent; $("#qClear").hidden = false; this.hideSuggest(); this.search(true);
    }));
    $("#qClear").addEventListener("click", () => { q.value = ""; $("#qClear").hidden = true; this.hideSuggest(); this.search(false); q.focus(); });

    $$("[data-filter]").forEach((sel) => sel.addEventListener("change", () => this.onFilter(sel.dataset.filter, sel.value)));
    $("#clearFilters").addEventListener("click", async () => {
      this.filters = {};
      if (!this.groupTouched) $("#groupChk").checked = false;
      this.filters = await Sidebar.refresh(this.filters);
      this.search(false);
    });
    $("#groupChk").addEventListener("change", () => { this.groupTouched = true; this.draw(); });
    $("#allClientChk").addEventListener("change", (e) => { this.allClient = e.target.checked; this.search(false); });
    $("#expandAll").addEventListener("click", () => { this.collapsed = new Set(); this.draw(); });
    $("#collapseAll").addEventListener("click", () => {
      this.collapsed = new Set(this.rows.map((r) => r.project_id || (r.source === "client_only" ? "__client_only" : "__none")));
      this.draw();
    });

    $("#menuBtn").addEventListener("click", () => $("#side").classList.toggle("open"));
    $("#expBtn").addEventListener("click", (e) => { e.stopPropagation(); $("#expPop").hidden = !$("#expPop").hidden; });
    document.addEventListener("click", (e) => { if (!e.target.closest(".menu-wrap")) $("#expPop").hidden = true; });
    $$("#expPop button").forEach((b) => b.addEventListener("click", () => this.export(b.dataset.fmt)));
    document.addEventListener("keydown", (e) => {
      if (e.key === "/" && !/INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName)) { e.preventDefault(); q.focus(); }
    });

    // drag & drop a file anywhere on the page
    let depth = 0;
    window.addEventListener("dragenter", (e) => { if (e.dataTransfer?.types?.includes("Files")) { depth++; $("#dropOverlay").hidden = false; } });
    window.addEventListener("dragleave", () => { depth = Math.max(0, depth - 1); if (!depth) $("#dropOverlay").hidden = true; });
    window.addEventListener("dragover", (e) => e.preventDefault());
    window.addEventListener("drop", (e) => {
      e.preventDefault(); depth = 0; $("#dropOverlay").hidden = true;
      if (e.dataTransfer?.files?.length) this.uploadFiles([...e.dataTransfer.files]);
    });
  },

  async onFilter(key, value) {
    this.filters = { ...this.filters, [key]: value };
    const hadProject = !!(this.filters.project_id || this.filters.project_name);
    try {
      this.filters = await Sidebar.refresh(this.filters);
    } catch (e) { toast(e.message, "error"); return; }
    const hasProject = !!(this.filters.project_id || this.filters.project_name);
    if (!this.groupTouched && (key === "project_id" || key === "project_name")) $("#groupChk").checked = hasProject;
    this.search(true);
  },

  applyHistory(h) {
    $("#q").value = h.params.q || "";
    $("#qClear").hidden = !$("#q").value;
    this.filters = h.params.filters || {};
    this.allClient = !!h.params.all_client;
    $("#allClientChk").checked = this.allClient;
    if (!this.groupTouched) $("#groupChk").checked = !!(this.filters.project_id || this.filters.project_name);
    Sidebar.refresh(this.filters).then((f) => { this.filters = f; this.search(true); });
    $("#side").classList.remove("open");
  },

  /* ---------- suggestions ---------- */
  suggestSoon: debounce(function (v) { App.fetchSuggest(v); }, 180),

  async fetchSuggest(v) {
    v = v.trim();
    if (!v) { this.hideSuggest(); return; }
    try {
      const { items } = await Api.suggest(v);
      if (this.suggestOff || v !== $("#q").value.trim()) return;
      this.sugg = { items, idx: -1 };
      this.renderSuggest();
    } catch { /* suggestions are optional */ }
  },

  renderSuggest() {
    const ul = $("#suggest");
    if (!this.sugg.items.length) { ul.hidden = true; return; }
    ul.innerHTML = this.sugg.items.map((it, i) =>
      `<li data-i="${i}" class="${i === this.sugg.idx ? "on" : ""}"><span>${esc(it.label)}</span><span class="sub">${esc(it.sub)}</span></li>`).join("");
    ul.hidden = false;
    $$("li", ul).forEach((li) => li.addEventListener("mousedown", (e) => { e.preventDefault(); this.choose(+li.dataset.i); }));
  },

  hideSuggest() { this.suggestOff = true; $("#suggest").hidden = true; this.sugg = { items: [], idx: -1 }; },

  choose(i) {
    const it = this.sugg.items[i];
    if (!it) return;
    $("#q").value = it.value;
    $("#qClear").hidden = false;
    this.hideSuggest();
    this.search(true);
  },

  onKey(e) {
    const s = this.sugg, open = !$("#suggest").hidden;
    if (e.key === "ArrowDown" && open) { e.preventDefault(); s.idx = (s.idx + 1) % s.items.length; this.renderSuggest(); }
    else if (e.key === "ArrowUp" && open) { e.preventDefault(); s.idx = (s.idx - 1 + s.items.length) % s.items.length; this.renderSuggest(); }
    else if (e.key === "Escape") this.hideSuggest();
    else if (e.key === "Enter") {
      e.preventDefault();
      if (open && s.idx >= 0) this.choose(s.idx); else { this.hideSuggest(); this.search(true); }
    }
  },

  /* ---------- export / upload ---------- */
  async export(format) {
    $("#expPop").hidden = true;
    try { await Api.exportFile({ ...this.params(), format }); toast("Export ready", "ok", 2000); }
    catch (e) { toast(e.message, "error"); }
  },

  async uploadFiles(files) {
    if (!files.length) return;
    let ok = 0;
    for (const f of files) {
      try {
        const r = await Api.upload(f);
        ok++;
        toast(`${f.name}: loaded as ${r.recognised_as.join(" + ")}`, "ok", 3500);
      } catch (e) {
        toast(`${f.name}: ${e.message}`, "error", 8000);
      }
    }
    if (ok) {
      this.filters = {};
      try { await this.loadData(); } catch (e) { toast(e.message, "error"); }
    }
  },
};

document.addEventListener("DOMContentLoaded", () => App.init());
