"""Search, filters, filter options and suggestions. All values are passed as SQL parameters."""
import re

import config
import database
import nlp

SELECT_COLS = ", ".join(["source", "client_rank", "client_count"] + config.COLUMN_KEYS)


def _clean(v):
    return " ".join(str(v or "").split())


def _filters(params):
    raw = params.get("filters") or {}
    return {k: _clean(raw.get(k)) for k in config.FILTER_FIELDS if _clean(raw.get(k))}


def _scope(filters, all_client, skip=None):
    """WHERE parts shared by search and filter options."""
    where, args = [], []
    if not all_client:
        where.append("(client_rank IS NULL OR client_rank = 1)")
    for key, value in filters.items():
        if key != skip:
            where.append(f"{config.FILTER_FIELDS[key][0]} = ? COLLATE NOCASE")
            args.append(value)
    return where, args


def _like(s):
    return "%" + s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


ID_LIKE = re.compile(r"(test)?\d+", re.I)        # employee number or NTID: must be typed in full


def _name_pattern(token):
    """Substring match; a '*' inside the word means 'anything here'."""
    esc = token.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return "%" + esc.replace("*", "%") + "%"


def _query(where, args):
    sql = f"SELECT {SELECT_COLS} FROM trms"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY name_key, emp_no, COALESCE(client_rank, 0) LIMIT ?"
    return sql, args + [config.MAX_RESULT_ROWS]


def describe(params):
    """Short label for the search-history list."""
    q = _clean(params.get("q"))
    f = _filters(params)
    parts = [f"{config.FILTER_FIELDS[k][1]}: {v}" for k, v in f.items()]
    if q:
        return " · ".join([q] + parts), "search"
    return " · ".join(parts), "filter"


def run(params):
    q = _clean(params.get("q"))
    qn = q.lower()
    filters = _filters(params)
    all_client = bool(params.get("all_client"))
    where, args = _scope(filters, all_client)
    if filters or not q:
        where.append("source = 'mphasis'")        # filters / browsing only list Mphasis employees

    mode, rows, understood = "all" if not (q or filters) else "filter", [], None
    with database.open_data() as conn:
        if not q:
            sql, a = _query(where, args)
            rows = conn.execute(sql, a).fetchall()
        else:
            exact = where + ["(name_key = ? OR emp_no = ? OR lower(ntid) = ? OR lower(email) = ? OR lower(tmo_email) = ?)"]
            sql, a = _query(exact, args + [qn, q, qn, qn, qn])
            rows = conn.execute(sql, a).fetchall()
            mode = "exact"
            if not rows and not ID_LIKE.fullmatch(q):
                tokens = qn.split()

                def by_name():
                    # Names: every typed word must appear in the name; '*' is a wildcard (e.g. ana*bose)
                    part = where + ["name_key LIKE ? ESCAPE '\\'" for _ in tokens]
                    sql, a = _query(part, args + [_name_pattern(t) for t in tokens])
                    return conn.execute(sql, a).fetchall()

                def by_sentence():
                    # Plain English: "offshore employees in Pune with level 5 or above"
                    nonlocal understood
                    p = nlp.parse(q, conn, (database.get_meta() or {}).get("as_on"))
                    if not p:
                        return None
                    understood = p.describe()
                    w, a2 = nlp.to_sql(p)
                    scope = "source = 'client_only'" if p.client_only else "source = 'mphasis'"
                    base = [x for x in where if x != "source = 'mphasis'"]
                    sql, a = _query(base + [scope] + w, args + a2)
                    return conn.execute(sql, a).fetchall()

                if len(tokens) <= 2:                     # one or two words: most likely a name
                    rows, mode = by_name(), "partial"
                    if not rows:
                        r2 = by_sentence()
                        if r2 is not None:
                            rows, mode = r2, "nlp"
                else:
                    r2 = by_sentence()
                    if r2 is not None:
                        rows, mode = r2, "nlp"
                    else:
                        rows, mode = by_name(), "partial"
    data = [dict(r) for r in rows]

    people = {r["emp_no"] or r["ntid"] for r in data}
    multi = len({r["emp_no"] or r["ntid"] for r in data if r["client_count"] and r["client_count"] > 1})
    n = len(people)
    if not q:
        message = f"Showing {n} employee{'s' if n != 1 else ''}."
    elif not data and ID_LIKE.fullmatch(q):
        message = f"No employee found for '{q}'. Employee number and NTID must be typed in full."
    elif not data and mode == "nlp":
        message = "No employee matches your request. Check what was understood below."
    elif not data:
        message = f"No employee found for '{q}'."
    elif mode == "nlp":
        message = f"Found {n} employee{'s' if n != 1 else ''} matching your request."
    elif mode == "partial":
        message = f"No exact match for '{q}'. Showing {n} similar result{'s' if n != 1 else ''}."
    elif n > 1:
        message = f"{n} employees found for '{q}'."
    else:
        message = f"Found 1 employee for '{q}'."
    if multi and not all_client:
        message += (f" {multi} employee{'s have' if multi != 1 else ' has'} more than one client record; "
                    "the latest is shown (tick 'Show all client records' to see every record).")
    label, kind = describe(params)
    return {
        "rows": data, "count": len(data), "employees": n, "mode": mode, "message": message,
        "projects": len({r["project_id"] for r in data if r["project_id"]}),
        "interpretation": understood, "label": label, "kind": kind, "query": q, "filters_active": bool(filters),
        "params": {"q": q, "filters": filters, "all_client": all_client},
    }


def _natural(s):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", str(s))]


def options(params):
    """Values for each sidebar dropdown, narrowed by the OTHER selected filters (with employee counts)."""
    filters = _filters(params)
    out = {}
    with database.open_data() as conn:
        for key, (col, _label) in config.FILTER_FIELDS.items():
            where, args = _scope(filters, False, skip=key)
            where += ["source = 'mphasis'", f"{col} IS NOT NULL"]
            rows = conn.execute(
                f"SELECT {col} AS v, COUNT(DISTINCT emp_no) AS c FROM trms WHERE {' AND '.join(where)} GROUP BY {col}",
                args,
            ).fetchall()
            out[key] = sorted(({"value": r["v"], "count": r["c"]} for r in rows), key=lambda o: _natural(o["value"]))
    return out


def suggest(q):
    """Name suggestions only. Employee numbers and NTIDs are never suggested."""
    q = _clean(q).lower()
    if not q or ID_LIKE.fullmatch(q):
        return []
    with database.open_data() as conn:
        names = conn.execute(
            "SELECT MIN(emp_name) AS name, COUNT(DISTINCT COALESCE(emp_no, ntid)) AS people FROM trms "
            "WHERE name_key LIKE ? ESCAPE '\\' GROUP BY name_key "
            "ORDER BY (name_key LIKE ? ESCAPE '\\') DESC, name_key LIMIT ?",
            (_name_pattern(q), _name_pattern(q)[1:], config.SUGGEST_LIMIT),
        ).fetchall()
    return [{"type": "name", "value": r["name"], "label": r["name"],
             "sub": f"{r['people']} employees with this name" if r["people"] > 1 else "Employee name"}
            for r in names]
