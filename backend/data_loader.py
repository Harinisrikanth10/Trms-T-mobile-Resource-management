"""Reads the Mphasis (MPL) workbook and the client (T-Mobile) extract, joins them and builds trms.db.

Join rule:  Mphasis EMPLOYEE NUMBER  =  client Supplier Reference  (the NTID is TEST + that number)
SOW rule :  client CW #  ->  SOW, taken from the "Misc" sheet

Files are recognised by their CONTENT (not their file name), so any file name works.
When several files of one kind are present, the most recently modified one is used.
"""
import datetime as dt
import json
import os
import re
import sqlite3
from pathlib import Path

import openpyxl

import config
import database
from errors import ApiError

MPH_MAP = {
    "EMPLOYEE NUMBER": "emp_no", "EMPLOYEE NAME": "emp_name", "DATE OF JOINING": "doj",
    "EMAIL ADDRESS": "email", "EMPLOYEE LOCATION": "location", "RESOURCE COUNTRY": "country",
    "EMPLOYEE TYPE": "emp_type", "RESOURCE ONSITE OFFSHORE": "onsite_offshore",
    "BILLING RATE": "billing_rate", "GRADE": "grade", "BILLING CLIENT NAME": "billing_client",
    "END CLIENT": "end_client", "PROJECT ID": "project_id", "PROJECT NAME": "project_name",
    "EMPLOYEE CATEGORY": "emp_category", "PROJECT RELEASE DATE": "project_release",
    "SUPERVISOR NAME": "supervisor",
}
MPH_DATES = {"doj", "project_release"}
MPH_IDS = {"emp_no", "project_id"}

CLIENT_MAP = {
    "FG STATUS": "fg_status", "SUPPLIER REFERENCE": "supplier_ref", "T-MOBILE NETWORK ID (NTID)": "ntid",
    "FIRST NAME": "first", "LAST NAME": "last", "T-MOBILE EMAIL ADDRESS": "tmo_email",
    "LOCATION CODE": "loc_code", "WORKER WORK LOCATION CITY": "work_city", "SAP ROLE": "sap_role",
    "TECHNOLOGY SKILL": "tech_skill", "CW": "cw", "WORKER END DATE": "end_date",
    "PROFILE WORKER: SUPERVISOR": "fg_manager",
}


# --------------------------------------------------------------------------- #
# Cell cleaning
# --------------------------------------------------------------------------- #
def _text(v):
    if v is None:
        return None
    if isinstance(v, (dt.datetime, dt.date)):
        return _date(v)
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    s = str(v).strip()
    return s or None


def _ident(v):
    s = _text(v)
    if s and re.fullmatch(r"\d+\.0+", s):
        s = s.split(".")[0]
    return s


def _date(v):
    if v is None:
        return None
    if isinstance(v, dt.datetime):
        return v.date().isoformat()
    if isinstance(v, dt.date):
        return v.isoformat()
    s = str(v).strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d-%m-%y", "%d.%m.%Y"):
        try:
            return dt.datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            pass
    return s  # unknown format: keep as written


def _num(v):
    if v is None or v == "":
        return None
    try:
        return float(str(v).replace(",", ""))
    except ValueError:
        return None


def _norm_header(c):
    return re.sub(r"\s+", " ", str(c)).strip().upper() if c is not None else ""


def _find_header(rows, required, limit):
    for i, row in enumerate(rows[:limit]):
        idx = {}
        for j, c in enumerate(row):
            h = _norm_header(c)
            if h and h not in idx:
                idx[h] = j
        if required <= idx.keys():
            return i, idx
    return None, None


def _at(row, j):
    return row[j] if j is not None and j < len(row) else None


# --------------------------------------------------------------------------- #
# Sheet parsers
# --------------------------------------------------------------------------- #
def _parse_mphasis(rows):
    hi, idx = _find_header(rows, {"EMPLOYEE NUMBER", "EMPLOYEE NAME", "PROJECT ID"}, 10)
    if hi is None:
        return None
    missing = [h for h in MPH_MAP if h not in idx]
    if missing:
        raise ApiError("The Mphasis sheet is missing these columns: " + ", ".join(missing))
    out = []
    for row in rows[hi + 1:]:
        rec = {}
        for header, key in MPH_MAP.items():
            v = _at(row, idx[header])
            rec[key] = _ident(v) if key in MPH_IDS else _date(v) if key in MPH_DATES else _num(v) if key == "billing_rate" else _text(v)
        if rec["emp_no"] or rec["emp_name"]:
            out.append(rec)
    return out


def _parse_client(rows):
    hi, idx = _find_header(rows, {"FG STATUS", "T-MOBILE NETWORK ID (NTID)", "SUPPLIER REFERENCE"}, 15)
    if hi is None:
        return None
    name_col = idx["SUPPLIER REFERENCE"] + 1          # the un-named column holding the full name
    if _norm_header(_at(rows[hi], name_col)):
        name_col = None
    out, as_on = [], None
    for n, row in enumerate(rows):
        if n <= hi:
            continue
        for c in row[:3]:
            m = re.search(r"as of (\d{1,2})/(\d{1,2})/(\d{4})", str(c or ""), re.I)  # US style M/D/YYYY
            if m:
                as_on = dt.date(int(m.group(3)), int(m.group(1)), int(m.group(2))).isoformat()
        rec = {}
        for header, key in CLIENT_MAP.items():
            v = _at(row, idx.get(header))
            rec[key] = _ident(v) if key == "supplier_ref" else _date(v) if key == "end_date" else _text(v)
        if not (rec["supplier_ref"] or rec["ntid"]):
            continue                                   # blank rows and the footer note
        full = " ".join(x for x in (rec["first"], rec["last"]) if x) or _text(_at(row, name_col))
        rec["name"] = full
        out.append(rec)
    return out, as_on


def _parse_misc(rows):
    hi, idx = _find_header(rows, {"CW #", "SOW"}, 30)
    if hi is None:
        return {}
    out = {}
    for row in rows[hi + 1:]:
        cw, sow = _text(_at(row, idx["CW #"])), _text(_at(row, idx["SOW"]))
        if cw and sow:
            out[cw.upper()] = sow
    return out


def analyze(path):
    """Look inside one workbook. Returns {'mphasis': rows|None, 'client': (rows, as_on)|None, 'sow': {cw: sow}}."""
    try:
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    except Exception as e:
        raise ApiError(f"Could not open '{Path(path).name}' as an Excel file: {e}")
    best = {"mphasis": None, "client": None, "sow": {}}
    try:
        for ws in wb.worksheets:
            if ws.title.strip().upper() == "UI":       # the layout sheet, not data
                continue
            rows = [tuple(r) for r in ws.iter_rows(values_only=True)]
            mph = _parse_mphasis(rows)
            if mph and (best["mphasis"] is None or len(mph) > len(best["mphasis"])):
                best["mphasis"] = mph
            cli = _parse_client(rows)
            if cli and (best["client"] is None or len(cli[0]) > len(best["client"][0])):
                best["client"] = cli
            sow = _parse_misc(rows)
            if len(sow) > len(best["sow"]):
                best["sow"] = sow
    finally:
        wb.close()
    return best


# --------------------------------------------------------------------------- #
# Build
# --------------------------------------------------------------------------- #
SCHEMA = """
CREATE TABLE trms (
  id INTEGER PRIMARY KEY, source TEXT, client_rank INTEGER, client_count INTEGER,
  name_key TEXT, search_blob TEXT,
  emp_no TEXT, emp_name TEXT, doj TEXT, email TEXT, location TEXT, country TEXT, emp_type TEXT,
  onsite_offshore TEXT, billing_rate REAL, grade TEXT, billing_client TEXT, end_client TEXT,
  project_id TEXT, project_name TEXT, emp_category TEXT, project_release TEXT, supervisor TEXT,
  remarks TEXT, ntid TEXT, fg_status TEXT, cw TEXT, sow TEXT, loc_code TEXT, sap_role TEXT,
  tech_skill TEXT, end_date TEXT, fg_manager TEXT, tmo_email TEXT
);
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
CREATE INDEX ix_emp ON trms(emp_no); CREATE INDEX ix_ntid ON trms(ntid);
CREATE INDEX ix_name ON trms(name_key); CREATE INDEX ix_proj ON trms(project_id);
"""
CLIENT_KEYS = ["ntid", "fg_status", "cw", "sow", "loc_code", "sap_role", "tech_skill", "end_date", "fg_manager", "tmo_email"]
INSERT_KEYS = ["source", "client_rank", "client_count", "name_key", "search_blob"] + config.COLUMN_KEYS


def _norm_name(s):
    return " ".join(str(s or "").lower().split())


def _rank_clients(client_rows):
    """Group client records by Supplier Reference; best first = Open before Closed, then latest end date."""
    by_ref = {}
    for c in client_rows:
        if c["supplier_ref"]:
            by_ref.setdefault(c["supplier_ref"], []).append(c)
    for lst in by_ref.values():
        lst.sort(key=lambda c: c["end_date"] or "", reverse=True)
        lst.sort(key=lambda c: 0 if (c["fg_status"] or "").lower() == "open" else 1)
    return by_ref


def _remarks(row, as_on):
    notes = []
    if row["source"] == "client_only":
        notes.append("Not found in Mphasis data")
    elif row["client_count"] == 0:
        notes.append("No client record found")
    else:
        if (row["fg_status"] or "").lower() == "closed":
            notes.append("Client record closed")
        elif row["end_date"] and as_on and row["end_date"] < as_on:
            notes.append("Client end date passed")
        if row["cw"] and not row["sow"]:
            notes.append("CW # not in SOW list")
    return "; ".join(notes) or None


def _make_row(source, m, c, rank, count, sow_map, as_on):
    row = {k: None for k in config.COLUMN_KEYS}
    row.update(source=source, client_rank=rank, client_count=count)
    if m:
        row.update({k: m[k] for k in MPH_MAP.values()})
    if c:
        row.update({k: c[k] for k in ("ntid", "fg_status", "cw", "loc_code", "sap_role", "tech_skill",
                                      "end_date", "fg_manager", "tmo_email")})
        row["sow"] = sow_map.get((c["cw"] or "").upper())
        if not m:                                       # client-only person: show their name and number
            row["emp_no"], row["emp_name"] = c["supplier_ref"], c["name"]
    name = row["emp_name"] if m or not c else c["name"]
    row["name_key"] = _norm_name(name)
    row["search_blob"] = " ".join(str(row[k] or "").lower() for k in ("emp_name", "emp_no", "ntid", "email", "tmo_email"))
    row["remarks"] = _remarks(row, as_on)
    return row


def build_database(mph_rows, client_rows, sow_map, as_on, files):
    by_ref = _rank_clients(client_rows)
    mph_numbers = {m["emp_no"] for m in mph_rows if m["emp_no"]}
    rows, matched = [], 0
    for m in mph_rows:
        clients = by_ref.get(m["emp_no"], []) if m["emp_no"] else []
        if not clients:
            rows.append(_make_row("mphasis", m, None, None, 0, sow_map, as_on))
            continue
        matched += 1
        for rank, c in enumerate(clients, 1):
            rows.append(_make_row("mphasis", m, c, rank, len(clients), sow_map, as_on))
    client_only = [(ref, lst) for ref, lst in by_ref.items() if ref not in mph_numbers]
    for _ref, lst in client_only:
        for rank, c in enumerate(lst, 1):
            rows.append(_make_row("client_only", None, c, rank, len(lst), sow_map, as_on))

    counts = {
        "mphasis": len(mph_rows), "client_records": len(client_rows), "client_people": len(by_ref),
        "matched": matched, "no_client": len(mph_rows) - matched, "client_only": len(client_only),
    }
    tmp = config.DB_FILE.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    conn = sqlite3.connect(tmp)
    try:
        conn.executescript(SCHEMA)
        conn.executemany(
            f"INSERT INTO trms({','.join(INSERT_KEYS)}) VALUES ({','.join('?' * len(INSERT_KEYS))})",
            [[r[k] for k in INSERT_KEYS] for r in rows],
        )
        meta = {
            "as_on": as_on or dt.date.today().isoformat(),
            "loaded_at": dt.datetime.now().isoformat(timespec="seconds"),
            "counts": json.dumps(counts), "files": json.dumps(files),
        }
        conn.executemany("INSERT INTO meta VALUES (?,?)", meta.items())
        conn.commit()
    finally:
        conn.close()
    os.replace(tmp, config.DB_FILE)
    return counts


def source_files():
    database.ensure_dirs()
    files = [p for p in config.SOURCE_DIR.iterdir()
             if p.suffix.lower() in (".xlsx", ".xlsm") and not p.name.startswith("~$")]
    return sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)


def rebuild():
    """Rebuild trms.db from every Excel file in the source folder."""
    mph = cli = None
    sow_map, sow_file = {}, None
    for p in source_files():
        a = analyze(p)
        if a["mphasis"] and not mph:
            mph = (p, a["mphasis"])
        if a["client"] and not cli:
            cli = (p, a["client"])
        if a["sow"] and not sow_map:
            sow_map, sow_file = a["sow"], p
    if not mph:
        raise ApiError("No Mphasis (MPL) report found. Add it to backend/data/source or upload it in the app.", 409)
    client_rows, as_on = (cli[1] if cli else ([], None))
    files = {"mphasis": mph[0].name, "client": cli[0].name if cli else None,
             "sow": sow_file.name if sow_file else None}
    if not as_on:
        as_on = dt.date.fromtimestamp((cli or mph)[0].stat().st_mtime).isoformat()
    return build_database(mph[1], client_rows, sow_map, as_on, files)


def ensure_built():
    """Called at start-up: build the database if it is missing or older than the Excel files."""
    files = source_files()
    if not files:
        return False
    if config.DB_FILE.exists() and config.DB_FILE.stat().st_mtime >= max(p.stat().st_mtime for p in files):
        return True
    rebuild()
    return True


def save_upload(file_storage):
    """Save an uploaded Excel file into the source folder, check it, and rebuild."""
    from werkzeug.utils import secure_filename

    database.ensure_dirs()
    name = file_storage.filename or ""
    if Path(name).suffix.lower() not in (".xlsx", ".xlsm"):
        raise ApiError("Please upload an Excel file (.xlsx).")
    target = config.SOURCE_DIR / (secure_filename(name) or "upload.xlsx")
    tmp = config.SOURCE_DIR / ("~$upload_" + target.name)
    file_storage.save(tmp)
    try:
        a = analyze(tmp)
        if not a["mphasis"] and not a["client"]:
            raise ApiError("This file doesn't look like the Mphasis (MPL) report or the client extract.")
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)
    kinds = [k for k, v in (("Mphasis report", a["mphasis"]), ("client extract", a["client"])) if v]
    counts = rebuild()
    return {"file": target.name, "recognised_as": kinds, "counts": counts}
