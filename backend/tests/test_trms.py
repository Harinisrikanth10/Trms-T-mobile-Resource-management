"""Run from the backend folder:   python -m pytest tests -q"""
import io
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest

import config

SRC = Path(__file__).resolve().parents[1] / "data" / "source"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    data = tmp_path / "data"
    (data / "source").mkdir(parents=True)
    for f in SRC.glob("*.xlsx"):
        shutil.copy(f, data / "source" / f.name)
    monkeypatch.setattr(config, "DATA_DIR", data)
    monkeypatch.setattr(config, "SOURCE_DIR", data / "source")
    monkeypatch.setattr(config, "DB_FILE", data / "trms.db")
    monkeypatch.setattr(config, "META_DB", data / "meta.db")
    from app import create_app
    app = create_app()
    app.testing = True
    return app.test_client()


def search(c, **body):
    r = c.post("/api/search", json=body)
    assert r.status_code == 200, r.get_data(as_text=True)
    return r.get_json()


def test_status_and_counts(client):
    s = client.get("/api/status").get_json()
    assert s["loaded"] and s["as_on"] == "2026-11-16"
    assert s["counts"] == {"mphasis": 588, "client_records": 345, "client_people": 337,
                           "matched": 199, "no_client": 389, "client_only": 138}


def test_meta_columns_match_ui_sheet(client):
    cols = client.get("/api/meta").get_json()["columns"]
    assert [c["label"] for c in cols] == [
        "EMPLOYEE NUMBER", "EMPLOYEE NAME", "DATE OF JOINING", "EMAIL ADDRESS", "EMPLOYEE LOCATION",
        "RESOURCE COUNTRY", "EMPLOYEE TYPE", "RESOURCE ONSITE OFFSHORE", "BILLING RATE", "GRADE",
        "BILLING CLIENT NAME", "END CLIENT", "PROJECT ID", "PROJECT NAME", "EMPLOYEE CATEGORY",
        "PROJECT RELEASE DATE", "SUPERVISOR NAME", "Remarks", "NTID", "FG Status", "CW #", "SOW",
        "Loc Code", "TMO SAP Role", "Tech Skill", "End Date", "TMO FG Manager", "TMO EMAIL"]


def test_search_by_number_ntid_and_name_all_give_same_person(client):
    a = search(client, q="9001583")["rows"]
    b = search(client, q="TEST9001583")["rows"]
    c = search(client, q="test9001583")["rows"]
    assert len(a) == len(b) == len(c) == 1
    r = a[0]
    # Mphasis columns (blue) and client columns (red) both filled for the joined person
    assert r["emp_name"] == "Anaya Bose" and r["project_id"] and r["grade"] and r["supervisor"]
    assert r["ntid"] == "TEST9001583" and r["fg_status"] == "Open" and r["cw"] == "CW3247999"
    assert r["sow"] == "Dev-1" and r["loc_code"] and r["sap_role"] and r["tmo_email"] == "test9001583@example.com"
    assert r["fg_manager"] == "Sample Supervisor 004" and r["end_date"] == "2027-11-10"
    assert r["remarks"] is None and r["source"] == "mphasis"
    assert search(client, q="  anaya   bose ")["mode"] == "exact"


def test_same_name_returns_every_person(client):
    res = search(client, q="Anaya Bose")
    numbers = {r["emp_no"] for r in res["rows"]}
    assert res["mode"] == "exact" and len(numbers) == 9 and "9001583" in numbers and "9002827" in numbers


def test_sow_comes_from_misc_sheet(client):
    rows = search(client, q="Rahul Joshi")["rows"]
    pairs = {(r["cw"], r["sow"]) for r in rows if r["cw"]}
    assert ("CW3247999", "Dev-1") in pairs
    unmapped = [r for r in search(client)["rows"] if r["cw"] in ("CW3208150", "CW3191159")]
    assert unmapped and all(r["sow"] is None and "SOW" in r["remarks"] for r in unmapped)


def test_latest_client_record_and_all_records(client):
    latest = search(client, q="9000022")["rows"]
    assert len(latest) == 1 and latest[0]["fg_status"] == "Open" and latest[0]["end_date"] == "2027-01-29"
    assert "more than one client record" in search(client, q="9000022")["message"]
    allrows = search(client, q="9000022", all_client=True)["rows"]
    assert [r["fg_status"] for r in allrows] == ["Open", "Closed"]


def test_client_only_people_flagged(client):
    r = search(client, q="9000022")["rows"][0]
    assert r["source"] == "client_only" and r["remarks"] == "Not found in Mphasis data" and r["project_id"] is None


def test_employee_without_client_record_still_listed(client):
    r = search(client, q="9000001")["rows"][0]
    assert r["emp_name"] == "Rahul Joshi" and r["ntid"] is None and r["remarks"] == "No client record found"
    assert r["project_id"] and r["billing_rate"] is not None


def test_partial_and_no_match(client):
    p = search(client, q="joshi")
    assert p["mode"] == "partial" and p["count"] > 5 and "No exact match" in p["message"]
    n = search(client, q="qqqqzzzz")
    assert n["count"] == 0 and "No employee found" in n["message"]


def test_project_filter_and_grouping_data(client):
    opts = client.post("/api/options", json={}).get_json()["options"]
    assert len(opts["project_id"]) == 19
    pid = opts["project_id"][0]["value"]
    res = search(client, filters={"project_id": pid})
    assert res["count"] > 0 and {r["project_id"] for r in res["rows"]} == {pid}
    assert all(r["source"] == "mphasis" for r in res["rows"])
    narrowed = client.post("/api/options", json={"filters": {"project_id": pid}}).get_json()["options"]
    assert len(narrowed["project_name"]) == 1            # id and name are 1:1
    name = narrowed["project_name"][0]["value"]
    assert search(client, filters={"project_name": name})["count"] == res["count"]
    both = search(client, filters={"project_id": pid, "location": opts["location"][0]["value"]})
    assert 0 <= both["count"] <= res["count"]


def test_suggestions_are_names_only(client):
    names = client.get("/api/suggest?q=rahul").get_json()["items"]
    assert names and all(i["type"] == "name" for i in names)
    assert any(i["value"] == "Rahul Joshi" for i in names)
    for q in ("9001", "TEST90015", "test9001583", "9001583"):      # numbers / NTIDs: nothing is suggested
        assert client.get(f"/api/suggest?q={q}").get_json()["items"] == [], q
    assert client.get("/api/suggest?q=").get_json()["items"] == []


def test_employee_number_and_ntid_need_the_full_value(client):
    for q in ("9001", "900158", "TEST90015", "test9001"):
        res = search(client, q=q)
        assert res["count"] == 0, q
        assert "typed in full" in res["message"], q
    assert search(client, q="9001583")["count"] == 1
    assert search(client, q="TEST9001583")["count"] == 1


def test_names_support_partial_words_and_wildcard(client):
    assert search(client, q="Anaya Bose")["mode"] == "exact"
    part = search(client, q="bose anaya")                         # any order, partial
    assert part["mode"] == "partial" and part["count"] >= 9
    wild = search(client, q="ana*bose")
    assert wild["mode"] == "partial" and {r["emp_name"] for r in wild["rows"]} == {"Anaya Bose"}
    assert search(client, q="ana")["count"] > 9


# ---------------------------------------------------------------- plain-English search
def _all_rows(client):
    """Every row of the data, read straight from the database (the oracle for the checks below)."""
    import sqlite3
    c = sqlite3.connect(config.DB_FILE)
    c.row_factory = sqlite3.Row
    return [dict(r) for r in c.execute(
        "SELECT * FROM trms WHERE source='mphasis' AND (client_rank IS NULL OR client_rank=1)")]


def _lvl(r):
    return int(r["grade"].split()[-1]) if r["grade"] else None


def _ids(res):
    return sorted(r["id"] for r in res["rows"]) if res["rows"] and "id" in res["rows"][0] else sorted(
        (r["emp_no"], r["ntid"]) for r in res["rows"])


def test_sentence_with_several_conditions(client):
    res = search(client, q="offshore employees in Pune with level 5 or above")
    want = [r for r in _all_rows(client) if r["onsite_offshore"] == "OFFSHORE" and r["location"] == "Pune"
            and _lvl(r) and _lvl(r) >= 5]
    assert res["mode"] == "nlp" and res["count"] == len(want) > 0
    assert {r["emp_no"] for r in res["rows"]} == {r["emp_no"] for r in want}
    assert set(res["interpretation"]["conditions"]) == {"Level 5 or above", "Onsite/Offshore = OFFSHORE", "Location = Pune"}


def test_sentence_negation_and_numbers(client):
    res = search(client, q="billing rate over 50 not in Chennai")
    want = [r for r in _all_rows(client) if (r["billing_rate"] or 0) > 50 and r["location"] != "Chennai"]
    assert res["count"] == len(want) > 0 and all(r["location"] != "Chennai" and r["billing_rate"] > 50 for r in res["rows"])
    both = search(client, q="not in pune or chennai")
    assert both["count"] == len([r for r in _all_rows(client) if r["location"] not in ("Pune", "Chennai")])
    rng = search(client, q="rate between 30 and 60 onsite")
    assert rng["count"] and all(30 <= r["billing_rate"] <= 60 and r["onsite_offshore"] == "ONSITE" for r in rng["rows"])
    zero = search(client, q="zero billing rate")
    assert zero["count"] == len([r for r in _all_rows(client) if r["billing_rate"] == 0])


def test_sentence_dates_levels_and_client_fields(client):
    a = search(client, q="joined after 2023")
    assert a["count"] == len([r for r in _all_rows(client) if r["doj"] and r["doj"] >= "2024-01-01"]) > 0
    b = search(client, q="joined between 01-01-2020 and 31-12-2022")
    assert b["count"] == len([r for r in _all_rows(client) if r["doj"] and "2020-01-01" <= r["doj"] <= "2022-12-31"])
    c = search(client, q="open client records ending in 2027")
    assert c["count"] == len([r for r in _all_rows(client) if r["fg_status"] == "Open" and (r["end_date"] or "").startswith("2027")]) > 0
    d = search(client, q="grade below 4")
    assert d["count"] == len([r for r in _all_rows(client) if _lvl(r) and _lvl(r) < 4]) > 0
    e = search(client, q="without client record in Pune")
    assert e["count"] == len([r for r in _all_rows(client) if r["ntid"] is None and r["location"] == "Pune"]) > 0
    assert all(r["ntid"] is None and r["remarks"] == "No client record found" for r in e["rows"])


def test_sentence_people_projects_names_and_typos(client):
    both = search(client, q="joined after 2023 under supervisor Maya Sinha")      # "supervisor" after "under"
    assert both["count"] == len([r for r in _all_rows(client) if r["supervisor"] == "Maya Sinha" and r["doj"] >= "2024-01-01"]) > 0
    assert both["interpretation"]["name_terms"] == [] and "Supervisor = Maya Sinha" in both["interpretation"]["conditions"]
    m = search(client, q="fg manager Sample Supervisor 004 in pune")
    assert m["count"] == len([r for r in _all_rows(client) if r["fg_manager"] == "Sample Supervisor 004" and r["location"] == "Pune"])
    s = search(client, q="employees under Maya Sinha")
    assert s["count"] == len([r for r in _all_rows(client) if "Maya Sinha" in (r["supervisor"], r["fg_manager"])]) > 0
    p = search(client, q="in project 116112")
    assert p["count"] == len([r for r in _all_rows(client) if r["project_id"] == "116112"]) > 0
    n = search(client, q="rahul joshi in pune")                      # a name together with a condition
    assert n["count"] > 0 and all(r["emp_name"] == "Rahul Joshi" and r["location"] == "Pune" for r in n["rows"])
    assert n["interpretation"]["name_terms"] == ["rahul", "joshi"]
    t = search(client, q="employees in banglore")                      # spelling mistake
    assert t["count"] == len([r for r in _all_rows(client) if r["location"] == "Bangalore"]) > 0
    assert any("Bangalore" in x for x in t["interpretation"]["conditions"]) and t["interpretation"]["notes"]


def test_sentence_combines_with_sidebar_filters_and_safe(client):
    res = search(client, q="offshore", filters={"location": "Pune"})
    assert res["count"] == len([r for r in _all_rows(client) if r["location"] == "Pune" and r["onsite_offshore"] == "OFFSHORE"])
    before = len(_all_rows(client))
    evil = search(client, q="pune'; DROP TABLE trms; --")
    assert evil["count"] >= 0 and len(_all_rows(client)) == before
    junk = search(client, q="xyzzy plugh frobnicate")
    assert junk["count"] == 0 and junk["interpretation"] is None


def test_sentence_does_not_break_the_name_and_id_rules(client):
    assert search(client, q="Anaya Bose")["mode"] == "exact"
    assert search(client, q="bose anaya")["mode"] == "partial"
    assert search(client, q="9001")["count"] == 0 and search(client, q="TEST90015")["count"] == 0
    assert search(client, q="9001583")["count"] == 1


def test_history_keeps_last_10_and_moves_repeats_to_top(client):
    for i in range(12):
        search(client, q=f"900000{i}" if i < 10 else f"90000{i}0", record=True)
    items = client.get("/api/history").get_json()["items"]
    assert len(items) <= 10
    first = items[-1]["label"]
    search(client, q=first, record=True)
    items = client.get("/api/history").get_json()["items"]
    assert items[0]["label"] == first and len({i["label"] for i in items}) == len(items)
    search(client, q="zzzzqqqq", record=True)           # no results: not remembered
    assert all(i["label"] != "zzzzqqqq" for i in client.get("/api/history").get_json()["items"])
    client.delete("/api/history")
    assert client.get("/api/history").get_json()["items"] == []


def test_filter_search_is_recorded_with_label(client):
    search(client, filters={"project_id": "119017"}, record=True)
    h = client.get("/api/history").get_json()["items"][0]
    assert h["kind"] == "filter" and "119017" in h["label"] and h["params"]["filters"] == {"project_id": "119017"}


def test_export(client):
    r = client.post("/api/export", json={"q": "9001583", "format": "csv"})
    text = r.data.decode("utf-8-sig").splitlines()
    assert r.status_code == 200 and text[0].startswith("SL.NO,EMPLOYEE NUMBER") and "TEST9001583" in text[1]
    assert "10-11-2027" in text[1]                       # dates are written DD-MM-YYYY
    r = client.post("/api/export", json={"filters": {"project_id": "119017"}, "format": "xlsx"})
    assert r.data[:2] == b"PK"
    assert client.post("/api/export", json={"format": "pdf"}).status_code == 400


def test_upload_replaces_data_and_rejects_bad_files(client):
    f = next(SRC.glob("Full Extract*.xlsx"))
    r = client.post("/api/upload", data={"file": (io.BytesIO(f.read_bytes()), "client new.xlsx")}, content_type="multipart/form-data")
    assert r.status_code == 200 and r.get_json()["recognised_as"] == ["client extract"]
    assert client.get("/api/status").get_json()["counts"]["mphasis"] == 588
    bad = client.post("/api/upload", data={"file": (io.BytesIO(b"hello"), "x.xlsx")}, content_type="multipart/form-data")
    assert bad.status_code == 400
    assert client.post("/api/upload", data={"file": (io.BytesIO(b"x"), "x.txt")}, content_type="multipart/form-data").status_code == 400


def test_no_data_state(tmp_path, monkeypatch):
    data = tmp_path / "data"
    (data / "source").mkdir(parents=True)
    monkeypatch.setattr(config, "DATA_DIR", data)
    monkeypatch.setattr(config, "SOURCE_DIR", data / "source")
    monkeypatch.setattr(config, "DB_FILE", data / "trms.db")
    monkeypatch.setattr(config, "META_DB", data / "meta.db")
    from app import create_app
    c = create_app().test_client()
    assert c.get("/api/status").get_json() == {"loaded": False}
    assert c.post("/api/search", json={"q": "x"}).status_code == 409


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
