/* The results table: blue Mphasis columns, red client columns, optional grouping by project. */
const Table = {
  BAND: { mph: "MPHASIS DATA", cli: "CLIENT DATA · T-MOBILE", rem: "NOTES" },

  /* o: { columns, rows, group, collapsed:Set, sort:{key,dir}|null, query, onSort(key), onToggle(groupKey) } */
  render(wrap, o) {
    if (!o.rows.length) {
      wrap.innerHTML = '<div class="placeholder">No matching employees.</div>';
      return;
    }
    const cols = [{ key: "sl", label: "SL.NO", group: "mph", kind: "sl" }, ...o.columns];
    const colCount = cols.length;

    // coloured band above the headers: runs of columns that share a group
    const bands = [];
    cols.forEach((c) => {
      const last = bands[bands.length - 1];
      if (last && last.group === c.group) last.span++; else bands.push({ group: c.group, span: 1 });
    });
    const bandRow = bands.map((b) => `<th class="${b.group}" colspan="${b.span}">${this.BAND[b.group]}</th>`).join("");
    const headRow = cols.map((c) => {
      const arrow = o.sort && o.sort.key === c.key ? `<span class="arr">${o.sort.dir === "desc" ? "▼" : "▲"}</span>` : "";
      return `<th class="${c.group} ${this.sticky(c.key)}" data-key="${c.key}">${esc(c.label)}${arrow}</th>`;
    }).join("");

    const rows = this.sorted(o.rows, o.sort, o.columns);
    let body = "", n = 0;
    const re = o.query ? new RegExp("(" + o.query.split(/\s+/).filter(Boolean).map(escRe).join("|") + ")", "ig") : null;

    const rowHtml = (r) => {
      n++;
      const cells = cols.map((c) => {
        const cls = [c.group === "cli" ? "cli" : "", c.kind === "num" ? "num" : "", this.sticky(c.key)].filter(Boolean).join(" ");
        const val = c.key === "sl" ? n : this.cell(c, r, re);
        return `<td class="${cls}">${val}</td>`;
      }).join("");
      return `<tr class="${r.source === "client_only" ? "clientonly" : ""}">${cells}</tr>`;
    };

    if (o.group) {
      const groups = new Map();
      rows.forEach((r) => {
        const key = r.project_id || (r.source === "client_only" ? "__client_only" : "__none");
        if (!groups.has(key)) groups.set(key, { key, id: r.project_id, name: r.project_name, rows: [] });
        groups.get(key).rows.push(r);
      });
      const list = [...groups.values()].sort((a, b) => natCompare(a.name || "~", b.name || "~"));
      list.forEach((g) => {
        const open = !o.collapsed.has(g.key);
        const people = new Set(g.rows.map((r) => r.emp_no || r.ntid)).size;
        const title = g.name || (g.key === "__client_only" ? "Client records not in Mphasis data" : "No project assigned");
        body += `<tr class="grp" data-g="${esc(g.key)}"><td colspan="${colCount}"><div class="gh">` +
          `<span class="tw">${open ? "▾" : "▸"}</span><span>${esc(title)}</span>` +
          (g.id ? `<span class="gid">ID ${esc(g.id)}</span>` : "") +
          `<span class="badge b2">${people} employee${people === 1 ? "" : "s"}</span></div></td></tr>`;
        if (open) g.rows.forEach((r) => { body += rowHtml(r); });
      });
    } else {
      rows.forEach((r) => { body += rowHtml(r); });
    }

    wrap.innerHTML = `<table class="trms"><thead><tr class="band">${bandRow}</tr><tr class="heads">${headRow}</tr></thead><tbody>${body}</tbody></table>`;
    $$("th[data-key]", wrap).forEach((th) => th.addEventListener("click", () => o.onSort(th.dataset.key)));
    $$("tr.grp", wrap).forEach((tr) => tr.addEventListener("click", () => o.onToggle(tr.dataset.g)));
  },

  sticky(key) { return key === "sl" ? "s1" : key === "emp_no" ? "s2" : key === "emp_name" ? "s3" : ""; },

  cell(c, r, re) {
    const v = r[c.key];
    if (v === null || v === undefined || v === "") return "";   // no value (e.g. no client record): leave the cell blank
    if (c.kind === "date") return esc(fmtDate(v));
    if (c.kind === "num") return Number(v).toFixed(2);
    if (c.key === "fg_status") return `<span class="badge ${/^open$/i.test(v) ? "ok" : "bad"}">${esc(v)}</span>`;
    if (c.key === "onsite_offshore") return `<span class="badge ${/^onsite$/i.test(v) ? "ok" : "b2"}">${esc(v)}</span>`;
    if (c.key === "remarks") return `<span class="rmk">${esc(v)}</span>`;
    let t = esc(v);
    if (re && ["emp_name", "emp_no", "ntid"].includes(c.key)) t = t.replace(re, "<mark>$1</mark>");
    if (c.key === "emp_name" && r.source === "client_only") t += '<span class="tag">Client only</span>';
    return t;
  },

  sorted(rows, sort, columns) {
    if (!sort) return rows;
    const col = columns.find((c) => c.key === sort.key);
    const dir = sort.dir === "desc" ? -1 : 1;
    return [...rows].sort((a, b) => {
      const x = a[sort.key], y = b[sort.key];
      if (x == null || x === "") return 1;
      if (y == null || y === "") return -1;
      return (col && col.kind === "num" ? x - y : natCompare(x, y)) * dir;
    });
  },
};
