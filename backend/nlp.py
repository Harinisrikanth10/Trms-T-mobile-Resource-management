"""Plain-English search for TRMS.

Turns a sentence such as
    "offshore employees in Pune with level 5 or above, billing rate over 50, joined after 2023"
into a list of conditions. Every condition becomes a parameterised SQL fragment, so nothing the
user types is ever pasted into SQL. The words are matched against the values that really exist in
the database (locations, projects, clients, roles ...), so only real values can be understood.

parse() returns None when the sentence has no recognisable condition, and the caller then falls
back to the normal name search.
"""
import difflib
import re
from datetime import date, timedelta

import config

LABEL = {
    "location": "Location", "country": "Country", "emp_type": "Employee type",
    "onsite_offshore": "Onsite/Offshore", "grade": "Level", "billing_client": "Billing client",
    "end_client": "End client", "project_id": "Project ID", "project_name": "Project",
    "emp_category": "Category", "fg_status": "FG status", "sow": "SOW", "sap_role": "SAP role",
    "tech_skill": "Tech skill", "loc_code": "Loc code", "supervisor": "Supervisor",
    "fg_manager": "FG manager", "doj": "Joined", "project_release": "Project release",
    "end_date": "Client end date", "billing_rate": "Billing rate",
}
CATEGORICAL = ["location", "country", "emp_type", "onsite_offshore", "billing_client", "end_client",
               "project_id", "project_name", "emp_category", "fg_status", "sow", "sap_role",
               "tech_skill", "loc_code"]
PEOPLE_FIELDS = ["supervisor", "fg_manager"]

# a word that names a column: it helps pick the right column when a value exists in several
FIELD_CUES = {
    "location": ["location", "city", "based", "located", "place"],
    "country": ["country"],
    "sow": ["sow"],
    "tech_skill": ["skill", "skills"],
    "sap_role": ["role", "designation"],
    "end_client": ["end client"],
    "billing_client": ["billing client"],
    "emp_category": ["category"],
    "emp_type": ["type"],
}

STOP = set("""
show me find list get give display all the of a an who whose which that are is was were with having has have
in at from for to by and or nor employees employee people persons person resources resource staff members
working work works there their whom details detail records record data please how many count total only
also then than on as it its be been being those these them what where when under contract contracts
location city country skill skills role designation sow category type client clients billing end level
levels grade grades rate supervisor manager project projects mphasis tmo t mobile named called name
joined joining released release date dates between before after since not except excluding exclude non
and above below over higher lower more less least most up plus equal equals exactly about around
""".split())

MON = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|"
       r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)")
MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
DATEX = (rf"(?:dateiso\d{{8}}|\d{{1,2}} {MON} \d{{4}}|{MON} \d{{4}}|(?:19|20)\d{{2}}|this (?:year|month)|"
         rf"last (?:year|month)|last \d+ (?:day|week|month|year)s?)")
NUM = r"\d+(?:\.\d+)?"
GT = r"(?:above|over|greater than|more than|higher than|exceeding|bigger than)"
GE = r"(?:at least|minimum|min|not less than|or more)"
LT = r"(?:below|under|less than|lower than|cheaper than|smaller than|fewer than)"
LE = r"(?:at most|maximum|max|up to|not more than|or less)"

DATE_CUES = {
    "doj": r"(?:joined|joining|date of joining|doj|hired|onboarded|started)",
    "project_release": r"(?:project release date|project release|released|release date|releasing|release)",
    "end_date": r"(?:client end date|contract end date|end date|ending|ends|ended|expiring|expires|expire)",
}


class Cond:
    """One understood condition: a label for the user and a parameterised SQL fragment."""
    def __init__(self, label, sql, args=()):
        self.label, self.sql, self.args = label, sql, list(args)


class Parsed:
    def __init__(self):
        self.conds, self.name_terms, self.notes = [], [], []
        self.client_only = False

    def describe(self):
        return {"conditions": [c.label for c in self.conds], "name_terms": self.name_terms, "notes": self.notes}


# ------------------------------------------------------------------ helpers
def norm(s):
    return " ".join(re.sub(r"[^a-z0-9]+", " ", str(s).lower()).split())


def fmt(d):
    return d.strftime("%d-%m-%Y")


def _in(col, values, neg=False):
    q = ",".join("?" * len(values))
    if neg:
        return f"COALESCE({col}, '') COLLATE NOCASE NOT IN ({q})", list(values)
    return f"{col} COLLATE NOCASE IN ({q})", list(values)


def _like(tok):
    esc = tok.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return "%" + esc.replace("*", "%") + "%"


_vocab_cache = {}


def vocab(conn):
    """Distinct values per column, plus a phrase index built from them (cached until the data changes)."""
    stamp = (str(config.DB_FILE), config.DB_FILE.stat().st_mtime_ns)
    if _vocab_cache.get("stamp") == stamp:
        return _vocab_cache["v"]
    values = {}
    for f in CATEGORICAL + PEOPLE_FIELDS + ["grade"]:       # grade is read by the level rule, not the phrase index
        values[f] = [r[0] for r in conn.execute(f"SELECT DISTINCT {f} FROM trms WHERE {f} IS NOT NULL")]
    phrases = {}                                     # normalised phrase -> {field: [values]}

    def add(phrase, field, value):
        phrases.setdefault(phrase, {}).setdefault(field, [])
        if value not in phrases[phrase][field]:
            phrases[phrase][field].append(value)

    for f in CATEGORICAL:
        for v in values[f]:
            p = norm(v)
            if f == "emp_type" and p == "employee":
                continue                              # the word "employee" is far too common
            if p and (not p.isdigit() or f == "project_id") and p not in STOP:
                add(p, f, v)
            if "(" in str(v):                         # "Premium (+12%)" is also known as "premium"
                a = norm(re.sub(r"\(.*?\)", "", str(v)))
                if a and a not in STOP:
                    add(a, f, v)
    lower = {f: {str(v).lower(): v for v in values[f]} for f in values}

    def syn(phrase, field, *wanted):
        for w in wanted:
            if w.lower() in lower.get(field, {}):
                add(phrase, field, lower[field][w.lower()])

    syn("active", "fg_status", "Open")
    syn("inactive", "fg_status", "Closed")
    syn("on site", "onsite_offshore", "ONSITE")
    syn("off shore", "onsite_offshore", "OFFSHORE")
    for p in ("usa", "us", "america", "states"):
        syn(p, "country", "United States")
    syn("bengaluru", "location", "Bangalore")
    syn("bombay", "location", "Mumbai")
    syn("madras", "location", "Chennai")
    syn("vendor", "emp_type", "Vendor - Sub Contractor")
    syn("direct", "emp_type", "Direct - Sub Contractor")
    for p in ("contractor", "contractors", "sub contractor", "sub contractors", "subcontractor", "subcontractors"):
        syn(p, "emp_type", "Vendor - Sub Contractor", "Direct - Sub Contractor")
    people = {}
    for f in PEOPLE_FIELDS:
        for v in values[f]:
            people.setdefault(norm(v), {}).setdefault(f, []).append(v)
    one_word = {p for p in phrases if " " not in p and len(p) >= 5 and not p.isdigit()}
    v = {"values": values, "phrases": phrases, "people": people, "one_word": one_word}
    _vocab_cache.update(stamp=stamp, v=v)
    return v


# ------------------------------------------------------------------ dates
def _period(text, today):
    """'2024', 'march 2024', '5 mar 2024', 'this year' ... -> (first day, day after the last day)."""
    t = text.strip()
    m = re.fullmatch(r"dateiso(\d{4})(\d{2})(\d{2})", t)
    try:
        if m:
            d = date(int(m[1]), int(m[2]), int(m[3]))
            return d, d + timedelta(days=1)
        m = re.fullmatch(rf"(\d{{1,2}}) ({MON}) (\d{{4}})", t)
        if m:
            d = date(int(m[3]), MONTHS[m[2][:3]], int(m[1]))
            return d, d + timedelta(days=1)
        m = re.fullmatch(rf"({MON}) (\d{{4}})", t)
        if m:
            d = date(int(m[2]), MONTHS[m[1][:3]], 1)
            return d, date(d.year + (d.month == 12), d.month % 12 + 1, 1)
        if re.fullmatch(r"(?:19|20)\d{2}", t):
            return date(int(t), 1, 1), date(int(t) + 1, 1, 1)
        if t in ("this year", "last year"):
            y = today.year - (t == "last year")
            return date(y, 1, 1), date(y + 1, 1, 1)
        if t in ("this month", "last month"):
            y, mo = today.year, today.month - (t == "last month")
            if mo == 0:
                y, mo = y - 1, 12
            return date(y, mo, 1), date(y + (mo == 12), mo % 12 + 1, 1)
        m = re.fullmatch(r"last (\d+) (day|week|month|year)s?", t)
        if m:
            n = int(m[1]) * {"day": 1, "week": 7, "month": 30, "year": 365}[m[2]]
            return today - timedelta(days=n), today + timedelta(days=1)
    except (ValueError, KeyError):
        return None
    return None


def _date_cond(col, op, a, b, today):
    pa = _period(a, today)
    pb = _period(b, today) if b else None
    if not pa or (b and not pb):
        return None
    name = LABEL[col]
    if pb:
        lo, hi = pa[0], pb[1]
        return Cond(f"{name} between {fmt(lo)} and {fmt(hi - timedelta(days=1))}",
                    f"{col} >= ? AND {col} < ?", [lo.isoformat(), hi.isoformat()])
    if op in ("before", "earlier than", "prior to"):
        return Cond(f"{name} before {fmt(pa[0])}", f"{col} < ?", [pa[0].isoformat()])
    if op in ("until", "till"):
        return Cond(f"{name} up to {fmt(pa[1] - timedelta(days=1))}", f"{col} < ?", [pa[1].isoformat()])
    if op in ("after", "later than"):
        return Cond(f"{name} after {fmt(pa[1] - timedelta(days=1))}", f"{col} >= ?", [pa[1].isoformat()])
    if op in ("since", "from"):
        return Cond(f"{name} from {fmt(pa[0])}", f"{col} >= ?", [pa[0].isoformat()])
    if pa[1] - pa[0] == timedelta(days=1):
        return Cond(f"{name} on {fmt(pa[0])}", f"{col} = ?", [pa[0].isoformat()])
    return Cond(f"{name} between {fmt(pa[0])} and {fmt(pa[1] - timedelta(days=1))}",
                f"{col} >= ? AND {col} < ?", [pa[0].isoformat(), pa[1].isoformat()])


# ------------------------------------------------------------------ the parser
def parse(q, conn, as_on=None):
    today = date.today()
    try:
        ref = date.fromisoformat(as_on) if as_on else today          # "expired" is judged on the report date
    except ValueError:
        ref = today
    v = vocab(conn)
    out = Parsed()

    s = " " + str(q).lower().replace("’", "'") + " "
    for a, b in ((">=", " at least "), ("<=", " at most "), ("≥", " at least "), ("≤", " at most "),
                 (">", " above "), ("<", " below "), ("=", " equals ")):
        s = s.replace(a, b)
    s = re.sub(r"(\d)\+", r"\1 plus ", s)
    s = re.sub(r"(?<!\d)(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})(?!\d)",
               lambda m: "dateiso%s%02d%02d" % (m[3], int(m[2]), int(m[1])), s)   # dd-mm-yyyy
    s = re.sub(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)", r"dateiso\1\2\3", s)
    s = re.sub(r"[$₹€,;?!\"()]", " ", s)
    s = re.sub(r"\bon[- ]?site\b", "onsite", s)
    s = re.sub(r"\boff[- ]?shore\b", "offshore", s)
    s = re.sub(r"\s+", " ", s)

    def take(m):
        """Remove the matched words so nothing is understood twice."""
        nonlocal s
        s = s[:m.start()] + " " + s[m.end():]

    def search(pattern):
        m = re.search(pattern, s)
        if m:
            take(m)
        return m

    def add(label, sql, args=()):
        out.conds.append(Cond(label, sql, args))

    # ---- who is in scope --------------------------------------------------------------------
    if search(r"\b(?:client[- ]only|not in mphasis|not found in mphasis|only in client|missing (?:in|from) mphasis)\b"):
        out.client_only = True
        out.notes.append("Showing people who are only in the client file")
    if search(r"\b(?:(?:with)?out (?:a |any )?client(?: record| records| data| details)?|no client(?: record| records| data| "
              r"details| link| connection)?|(?:with)?out ntid|no ntid|missing ntid|not linked|unlinked)\b"):
        add("No client record", "ntid IS NULL")
    elif search(r"\b(?:with (?:a )?client (?:record|records|data|details)|(?:has|have|having) (?:a |an )?(?:client (?:record|records)|ntid)|"
                r"with ntid|linked(?: to (?:the )?client)?)\b"):
        add("Has a client record", "ntid IS NOT NULL")
    if search(r"\b(?:(?:with)?out (?:a |any )?project(?: assigned)?|no project(?: assigned)?|unassigned|not assigned to (?:a |any )?project)\b"):
        add("No project assigned", "project_id IS NULL")
    if search(r"\b(?:(?:with)?out (?:a )?sow|no sow|sow (?:is )?missing|missing sow|sow not found|cw(?: #)? not in sow(?: list)?)\b"):
        add("CW # not in SOW list", "cw IS NOT NULL AND sow IS NULL")
    if search(r"\b(?:expired|already ended|has ended|have ended|contract(?:s)? (?:has |have )?ended)\b"):
        add(f"Client end date before {fmt(ref)}", "end_date < ?", [ref.isoformat()])

    # ---- billing rate -----------------------------------------------------------------------
    if search(r"\b(?:zero (?:billing )?rate|(?:billing )?rate (?:is |of )?zero|no billing rate)\b"):
        add("Billing rate = 0", "billing_rate = ?", [0])
    rate = rf"(?:billing rate|bill rate|rate)"
    m = search(rf"\b{rate}\s*(?:is |of |at |was )?(?:between ({NUM}) (?:and|to) ({NUM})|({GT}|{GE}|{LT}|{LE}|equals?|exactly) ({NUM})|({NUM}))\b")
    if m:
        if m[1]:
            lo, hi = sorted((float(m[1]), float(m[2])))
            add(f"Billing rate between {lo:g} and {hi:g}", "billing_rate >= ? AND billing_rate <= ?", [lo, hi])
        else:
            op, n = (m[3] or "equals"), float(m[4] or m[5])
            sym = ("<=" if re.fullmatch(LE, op) else ">=" if re.fullmatch(GE, op) else
                   ">" if re.fullmatch(GT, op) else "<" if re.fullmatch(LT, op) else "=")
            add(f"Billing rate {sym} {n:g}", f"billing_rate {sym} ?", [n])

    # ---- dates ------------------------------------------------------------------------------
    for col, cue in DATE_CUES.items():
        while True:
            m = re.search(rf"\b{cue}\s*(?:on |in |during |of |date )?\s*(?:between ({DATEX}) (?:and|to) ({DATEX})|"
                          rf"(before|earlier than|prior to|until|till|after|later than|since|from|on or after)\s+({DATEX})(?: (?:to|till|until|and) ({DATEX}))?|"
                          rf"({DATEX}))", s)
            if not m:
                break
            if m[1]:
                c = _date_cond(col, "between", m[1], m[2], today)
            elif m[3]:
                c = _date_cond(col, m[3], m[4], m[5] if m[3] in ("from",) else None, today)
            else:
                c = _date_cond(col, "on", m[6], None, today)
            if not c:
                break
            out.conds.append(c)
            take(m)
    m = search(rf"\b(?:next|within (?:the )?next|in (?:the )?next) (\d+) (day|week|month)s?\b")
    if m and "end_date" not in "".join(c.sql for c in out.conds):
        n = int(m[1]) * {"day": 1, "week": 7, "month": 30}[m[2]]
        add(f"Client end date within the next {m[1]} {m[2]}s", "end_date >= ? AND end_date <= ?",
            [ref.isoformat(), (ref + timedelta(days=n)).isoformat()])
    m = re.search(r"\b(more than|over|at least|less than|under|fewer than)\s+(\d+)\s+years?(?: of)?\s+(?:ago|service|tenure|experience|with mphasis)\b", s)
    if m:
        cutoff = ref - timedelta(days=int(m[2]) * 365)
        more = m[1] in ("more than", "over", "at least")
        add(f"Joined {'before' if more else 'after'} {fmt(cutoff)} ({m[1]} {m[2]} years of service)",
            "doj <= ?" if more else "doj >= ?", [cutoff.isoformat()])
        take(m)

    # ---- level / grade ----------------------------------------------------------------------
    grades = {}
    for g in v["values"]["grade"]:
        n = re.search(r"\d+", str(g))
        if n:
            grades[int(n[0])] = g
    LEAD = "between|above|below|over|under|higher than|lower than|greater than|less than|more than|at least|at most"
    m = re.search(rf"\b(?:({LEAD})\s+)?(?:level|grade|lvl)s?\s*(?:({LEAD})\s+)?(\d+(?:\s*(?:,|or|and|to|-)\s*\d+)*)"
                  r"(?:\s*(?:or|and)?\s*(above|higher|up|plus|more|below|lower|less|under))?\b", s)
    if m:
        nums = [int(x) for x in re.findall(r"\d+", m[3])]
        lead, tail = m[1] or m[2], m[4]
        if lead in ("above", "over", "higher than", "greater than", "more than"):
            keep, label = [n for n in grades if n > max(nums)], f"Level above {max(nums)}"
        elif lead in ("below", "under", "lower than", "less than"):
            keep, label = [n for n in grades if n < min(nums)], f"Level below {min(nums)}"
        elif lead == "at least":
            keep, label = [n for n in grades if n >= min(nums)], f"Level {min(nums)} or above"
        elif lead == "at most":
            keep, label = [n for n in grades if n <= max(nums)], f"Level {max(nums)} or below"
        elif tail in ("above", "higher", "up", "plus", "more"):
            keep, label = [n for n in grades if n >= min(nums)], f"Level {min(nums)} or above"
        elif tail in ("below", "lower", "less", "under"):
            keep, label = [n for n in grades if n <= max(nums)], f"Level {max(nums)} or below"
        elif (lead == "between" or re.search(r"\bto\b|-", m[3])) and len(nums) == 2:
            lo, hi = sorted(nums)
            keep, label = [n for n in grades if lo <= n <= hi], f"Level {lo} to {hi}"
        else:
            keep, label = [n for n in grades if n in nums], "Level " + ", ".join(str(n) for n in nums)
        sql, args = _in("grade", [grades[n] for n in sorted(keep)] or ["\x00none"])
        add(label, sql, args)
        take(m)

    # ---- people: supervisor / manager -------------------------------------------------------
    cue_fields = [
        (r"fg manager|tmo manager|client manager", ["fg_manager"]),
        (r"supervisor|supervised by|reporting to|reports to|report to|managed by|led by|manager|under", PEOPLE_FIELDS),
    ]
    SKIP = {"supervisor", "manager", "named", "called", "by", "to", "the", "is"}      # "under supervisor X", "manager is X"
    for cue, fields in cue_fields:
        m = re.search(rf"\b(?:{cue})\s+([a-z][a-z0-9 .'-]*)", s)
        if not m:
            continue
        spans = [w.span() for w in re.finditer(r"\S+", m[1])]
        words = [m[1][x:y] for x, y in spans]
        while words and words[0] in SKIP:
            words, spans = words[1:], spans[1:]
        words, spans = words[:4], spans[:4]
        if not words:
            continue
        done = False
        for n in range(len(words), 0, -1):                       # full name as written in the data
            p = norm(" ".join(words[:n]))
            found = {f: v["people"][p][f] for f in fields if p in v["people"] and f in v["people"][p]}
            if found:
                parts, args = [], []
                for f, vals in found.items():
                    sql, a = _in(f, vals)
                    parts.append(sql)
                    args += a
                add(f"{' or '.join(LABEL[f] for f in found)} = {next(iter(found.values()))[0]}", "(" + " OR ".join(parts) + ")", args)
                s = s[:m.start()] + " " + s[m.start(1) + spans[n - 1][1]:]
                done = True
                break
        if done or not m[0].lstrip().startswith(("supervisor", "manager", "fg manager")):
            continue
        toks = [t for t in words[:2] if t not in STOP and len(t) >= 3]      # part of a name: "supervisor maya"
        if toks:
            like = [" AND ".join(f"{f} LIKE ? ESCAPE '\\'" for _ in toks) for f in fields]
            args = [_like(t) for _ in fields for t in toks]
            sql = "(" + " OR ".join(f"({x})" for x in like) + ")"
            if conn.execute(f"SELECT 1 FROM trms WHERE {sql} LIMIT 1", args).fetchone():
                add(f"{' or '.join(LABEL[f] for f in fields)} contains '{' '.join(toks)}'", sql, args)
                s = s[:m.start()] + " " + s[m.start(1) + spans[len(toks) - 1][1]:]

    # ---- project by id or by words ----------------------------------------------------------
    FILLER = {"the", "a", "an", "of", "in", "and", "or", "for", "with", "who", "are", "is", "at", "to", "by"}
    pid = {str(x).lower(): x for x in v["values"]["project_id"]}
    m = re.search(r"\bprojects?\s+(?:id\s+|number\s+|name\s+)?([a-z0-9][a-z0-9 _-]*)", s)
    if m:
        spans = [w.span() for w in re.finditer(r"\S+", m[1])][:6]
        words = [m[1][a:b] for a, b in spans]
        if words[0] in pid:
            sql, a = _in("project_id", [pid[words[0]]])
            add(f"Project ID = {pid[words[0]]}", sql, a)
            s = s[:m.start(1)] + " " + s[m.start(1) + spans[0][1]:]
        else:
            for n in range(len(words), 0, -1):
                toks = [t for t in words[:n] if t not in FILLER]
                if not toks or (len(toks) == 1 and len(toks[0]) < 3):
                    continue
                where = " AND ".join("project_name LIKE ? ESCAPE '\\'" for _ in toks)
                args = [_like(t) for t in toks]
                if conn.execute(f"SELECT 1 FROM trms WHERE {where} LIMIT 1", args).fetchone():
                    add(f"Project contains '{' '.join(toks)}'", where, args)
                    s = s[:m.start()] + " " + s[m.start(1) + spans[n - 1][1]:]
                    break

    # ---- spelling: replace near-misses of one-word values (so negation still works) ----------
    def fix(m):
        w = m[0]
        if w in STOP or w in v["one_word"] or len(w) < 5 or w.startswith("dateiso") or re.match(MON + "$", w):
            return w
        if conn.execute("SELECT 1 FROM trms WHERE name_key LIKE ? LIMIT 1", ("%" + w + "%",)).fetchone():
            return w                                    # it is part of somebody's name
        close = difflib.get_close_matches(w, v["one_word"], n=1, cutoff=0.8)
        if close:
            out.notes.append(f"Read '{w}' as '{close[0]}'")
            return close[0]
        return w
    s = re.sub(r"\b[a-z]{5,}\b", fix, s)

    # ---- values that exist in the data (longest phrase first) -------------------------------
    t = " " + " ".join(re.sub(r"[^a-z0-9*]+", " ", s).split()) + " "      # '*' is kept: it is the name wildcard
    found = []                                           # (start, end, {field: [values]}, neg, phrase)
    taken = [False] * len(t)
    for phrase in sorted(v["phrases"], key=len, reverse=True):
        for m in re.finditer(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", t):
            if any(taken[m.start():m.end()]):
                continue
            for i in range(m.start(), m.end()):
                taken[i] = True
            fields = dict(v["phrases"][phrase])
            if len(fields) > 1:                          # same value in several columns: use a nearby column word
                near = t[max(0, m.start() - 22):m.end() + 22]
                pick = [f for f in fields for cue in FIELD_CUES.get(f, []) if re.search(rf"\b{cue}\b", near)]
                if pick:
                    fields = {f: fields[f] for f in dict.fromkeys(pick)}
            elif len(fields) == 1:
                f = next(iter(fields))
                near = t[max(0, m.start() - 22):m.end() + 22]
                if f == "project_id" and not re.search(r"\bproject\b", near):
                    continue                             # a bare 6-digit number is not assumed to be a project
            found.append((m.start(), m.end(), fields, phrase))
    found.sort()
    NEG = r"\b(?:not|except|excluding|exclude|other than|outside|apart from|besides|but not|non)\b(?:\s+(?:in|from|at|of|the|a|an|with|under|by|to|for|located|based|working))*\s*$"
    prev_end, prev_neg = None, False
    spans = []
    for start, end, fields, phrase in found:
        gap = t[prev_end:start].strip() if prev_end is not None else None
        neg = bool(re.search(NEG, t[max(0, start - 45):start]))
        if not neg and gap is not None and re.fullmatch(r"(?:(?:or|and|nor)\s*)+", gap + " ") and prev_neg:
            neg = True                                   # "not in pune or chennai" keeps the "not"
        prev_end, prev_neg = end, neg
        spans.append((start, end))
        groups = {}
        for f, vals in fields.items():
            groups.setdefault(f, []).extend(vals)
        out.conds.append(("cat", groups, neg))

    # merge the values of the same column ("pune or chennai" -> one IN list)
    merged, cats = [], {}
    for c in out.conds:
        if isinstance(c, tuple):
            _, groups, neg = c
            key = (tuple(sorted(groups)), neg)
            if key in cats:
                for f in groups:
                    cats[key][1][f] = list(dict.fromkeys(cats[key][1][f] + groups[f]))
            else:
                cats[key] = ["cat", {f: list(vals) for f, vals in groups.items()}, neg]
                merged.append(cats[key])
        else:
            merged.append(c)
    final = []
    for c in merged:
        if isinstance(c, list):
            _, groups, neg = c
            parts, args = [], []
            for f, vals in groups.items():
                sql, a = _in(f, vals, neg)
                parts.append(sql)
                args += a
            label_f = (" or " if not neg else " and ").join(LABEL[f] for f in groups)
            shown = ", ".join(str(x) for vals in groups.values() for x in dict.fromkeys(vals))
            final.append(Cond(f"{label_f} {'≠' if neg else '='} {shown}",
                              "(" + (" AND " if neg else " OR ").join(parts) + ")", args))
        else:
            final.append(c)
    out.conds = final

    # ---- whatever is left over is treated as part of a name ---------------------------------
    rest = list(t)
    for a, b in spans:
        for i in range(a, b):
            rest[i] = " "
    leftovers = [w for w in "".join(rest).split() if w not in STOP and not w.startswith("dateiso")
                 and re.search(r"[a-z*]", w) and not (w.isdigit())]
    leftovers = [w for w in leftovers if not re.fullmatch(MON, w)]
    out.name_terms = leftovers
    if not out.conds:
        return None
    return out


def to_sql(parsed):
    """WHERE fragments + arguments for every understood condition and name word."""
    where, args = [], []
    for c in parsed.conds:
        where.append("(" + c.sql + ")")
        args += c.args
    for tok in parsed.name_terms:
        where.append("name_key LIKE ? ESCAPE '\\'")
        args.append(_like(tok))
    return where, args
