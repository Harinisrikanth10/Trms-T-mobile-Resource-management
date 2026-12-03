"""All HTTP endpoints (prefix /api)."""
from flask import Blueprint, Response, jsonify, request
from werkzeug.exceptions import HTTPException

import config
import data_loader
import database
import exporter
import search
from errors import ApiError

api = Blueprint("api", __name__, url_prefix="/api")


def _body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ApiError("Expected a JSON body.")
    return data


@api.get("/meta")
def meta():
    """Column layout (used by the frontend to draw the table) and app title."""
    return jsonify(
        title=config.APP_TITLE,
        columns=[{"key": k, "label": l, "group": g, "kind": t} for k, l, g, t in config.COLUMNS],
        filters={k: label for k, (_c, label) in config.FILTER_FIELDS.items()},
        history_limit=config.HISTORY_LIMIT,
    )


@api.get("/status")
def status():
    m = database.get_meta()
    if not m:
        return jsonify(loaded=False)
    return jsonify(loaded=True, as_on=m["as_on"], loaded_at=m["loaded_at"], counts=m["counts"], files=m["files"])


@api.post("/options")
def options():
    b = _body()
    return jsonify(options=search.options(b))


@api.post("/search")
def do_search():
    b = _body()
    res = search.run(b)
    if b.get("record") and res["count"] > 0 and (res["query"] or res["filters_active"]):
        database.add_history(res["label"], res["kind"], res["params"], res["count"])
    return jsonify(res)


@api.get("/suggest")
def suggest():
    return jsonify(items=search.suggest(request.args.get("q", "")))


@api.get("/history")
def history():
    return jsonify(items=database.get_history())


@api.delete("/history")
def history_clear():
    database.clear_history()
    return jsonify(ok=True)


@api.post("/upload")
def upload():
    f = request.files.get("file")
    if not f:
        raise ApiError("No file received.")
    return jsonify(data_loader.save_upload(f))


@api.post("/reload")
def reload_data():
    return jsonify(counts=data_loader.rebuild())


@api.post("/export")
def export():
    b = _body()
    rows = search.run(b)["rows"]
    try:
        payload, mime, filename = exporter.build(b.get("format", "csv"), rows)
    except ValueError as e:
        raise ApiError(str(e))
    return Response(payload, mimetype=mime, headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@api.errorhandler(ApiError)
def on_api_error(e):
    return jsonify(error=e.message), e.status


@api.errorhandler(Exception)
def on_unexpected(e):
    if isinstance(e, HTTPException):
        return jsonify(error=e.description), e.code
    import traceback

    traceback.print_exc()
    return jsonify(error="Something went wrong on the server."), 500
