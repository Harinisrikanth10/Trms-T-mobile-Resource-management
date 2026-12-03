# TRMS - T Mobile Resource Management System

Search any employee by **name, employee number or NTID** and see the Mphasis (blue) and
T-Mobile client (red) details together in one table. Filter by project, group by project,
light / dark theme, recent-search history, Excel / CSV export.

Stack: HTML + CSS + JavaScript frontend, Python (Flask) backend, SQLite database.

## Run it on Windows (VS Code)

1. Install Python 3 from https://www.python.org/downloads/ and tick **"Add python.exe to PATH"**.
2. In VS Code: **File > Open Folder** and choose this `trms` folder (the one containing `backend` and `frontend`).
3. Open the terminal (**Ctrl + `**) and run:
   ```
   cd backend
   py -m pip install -r requirements.txt
   py app.py
   ```
   (use `python` instead of `py` if `py` is not found)
4. Open **http://127.0.0.1:5000** in your browser. Press `Ctrl+C` in the terminal to stop.

Shortcut: double-click `run.bat`, or press **F5** in VS Code (uses `.vscode/launch.json`).

## How it works

* The two Excel files in `backend/data/source/` are read automatically when the app starts
  (they are recognised by their content, so file names don't matter):
  * the **Mphasis report** (sheet `Mphasis`, plus the `Misc` sheet with the CW # -> SOW list)
  * the **client extract** (T-Mobile data with the NTID)
* **Join:** Mphasis `EMPLOYEE NUMBER` = client `Supplier Reference` (the NTID is `TEST` + that number).
* **SOW:** looked up from the `Misc` sheet using the client `CW #`.
* **Up to date:** drop a newer Excel file onto the page (sidebar > *Update data*) or replace the files
  in `backend/data/source/` and restart. The newest file of each kind is used. The "As on" date comes
  from the client file's footer line.
* If a person has several client records, the latest one is shown (Open first, then latest end date).
  Tick **Show all client records** to see every one.
* **Remarks** is filled automatically: *No client record found*, *Client record closed*,
  *Client end date passed*, *CW # not in SOW list*, *Not found in Mphasis data*.
* People who exist only in the client file are still found by search and tagged **Client only**.
* Recent searches (last 10) are stored in `backend/data/meta.db`.

## Folders

```
trms/
  run.bat, run.sh          start scripts
  backend/
    app.py                 starts the server
    routes.py              /api endpoints
    data_loader.py         reads the Excel files, joins them, builds trms.db
    search.py              search, filters, suggestions
    database.py            SQLite access + search history
    exporter.py            Excel / CSV export
    config.py              column order, limits, paths
    data/source/           put the two Excel files here
    tests/                 python -m pytest tests -q
  frontend/
    index.html, css/styles.css
    js/ utils, api, table, sidebar, app
```

## Troubleshooting

* `Python was not found` - install Python (step 1), then close and reopen VS Code.
* `No module named flask` - run `py -m pip install -r requirements.txt` inside the `backend` folder.
* Page says it cannot reach the server - the terminal running `app.py` must stay open.
* Port 5000 busy - change `PORT` in `backend/config.py`.

## Plain-English search

Type a question in the search box instead of a name. TRMS reads it, shows what it understood as chips
under the box, and lists only the matching employees. Examples:

- `offshore employees in Pune with level 5 or above`
- `billing rate over 50 not in Chennai`  /  `rate between 30 and 60 onsite`
- `joined after 2023 under supervisor Maya Sinha`  /  `joined between 01-01-2020 and 31-12-2022`
- `open client records ending in 2027`  /  `expired contracts`  /  `contracts ending in the next 60 days`
- `without client record in Bangalore`  /  `no project`  /  `CW # not in SOW list`
- `project TMO billing`  /  `in project 116112`  /  `vendor employees in Texas`  /  `bench`
- `rahul joshi in pune` (a name together with a condition)

Rules: values must exist in the data (locations, projects, clients, roles, ...); small spelling mistakes
are corrected and reported; `not`, `except` and `excluding` turn a condition around; "or" lists several
values of one field; different fields are combined with AND. Sidebar filters still apply on top.
Employee number and NTID are still exact-only, and a plain name is still searched first as a name.
The code is in `backend/nlp.py`; it only builds parameterised SQL, never raw text.
