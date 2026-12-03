"""Download the rows currently on screen as CSV or Excel."""
import csv
import io
import re

import config

_ILLEGAL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
MIMETYPES = {
    "csv": "text/csv; charset=utf-8",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


def _fmt_date(v):
    if isinstance(v, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
        return f"{v[8:10]}-{v[5:7]}-{v[:4]}"
    return v


def table(rows):
    """Header + rows in on-screen order (SL.NO first)."""
    header = ["SL.NO"] + [c[1] for c in config.COLUMNS]
    body = []
    for n, r in enumerate(rows, 1):
        line = [n]
        for key, _label, _group, kind in config.COLUMNS:
            v = r.get(key)
            line.append(_fmt_date(v) if kind == "date" else v)
        body.append(line)
    return header, body


def build(fmt, rows):
    fmt = (fmt or "csv").lower()
    if fmt not in MIMETYPES:
        raise ValueError("Unsupported export format. Use csv or xlsx.")
    header, body = table(rows)
    if fmt == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(header)
        w.writerows(body)
        data = buf.getvalue().encode("utf-8-sig")       # BOM so Excel shows UTF-8 correctly
    else:
        from openpyxl import Workbook

        wb = Workbook(write_only=True)
        ws = wb.create_sheet("TRMS")
        clean = lambda v: _ILLEGAL.sub("", v) if isinstance(v, str) else v
        ws.append(header)
        for line in body:
            ws.append([clean(v) for v in line])
        out = io.BytesIO()
        wb.save(out)
        data = out.getvalue()
    return data, MIMETYPES[fmt], f"TRMS_export.{fmt}"
