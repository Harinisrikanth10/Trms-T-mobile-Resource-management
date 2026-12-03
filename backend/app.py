"""Start the app:   python app.py     then open  http://127.0.0.1:5000

Serves the JSON API under /api and the frontend folder.
"""
from flask import Flask, jsonify, send_from_directory

import config
import data_loader
import database
from errors import ApiError
from routes import api


def create_app():
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = config.MAX_UPLOAD_MB * 1024 * 1024
    database.ensure_dirs()
    try:
        if not data_loader.ensure_built():
            print("  No Excel files found in", config.SOURCE_DIR, "- upload them in the app.")
    except ApiError as e:
        print("  Could not load the data files:", e.message)
    app.register_blueprint(api)

    @app.errorhandler(413)
    def too_big(_):
        return jsonify(error=f"File is too large (limit {config.MAX_UPLOAD_MB} MB)."), 413

    @app.get("/")
    def index():
        return send_from_directory(config.FRONTEND_DIR, "index.html")

    @app.get("/<path:filename>")
    def assets(filename):
        return send_from_directory(config.FRONTEND_DIR, filename)

    return app


app = create_app()

if __name__ == "__main__":
    print(f"\n  {config.APP_TITLE}\n  Running at http://{config.HOST}:{config.PORT}  (press Ctrl+C to stop)\n")
    app.run(host=config.HOST, port=config.PORT, debug=config.DEBUG)
