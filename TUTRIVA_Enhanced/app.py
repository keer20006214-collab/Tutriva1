
"""TUTRIVA - Find. Connect. Learn.
Run with: python app.py
"""

import os
from flask import Flask, jsonify, request

from config import Config
from db import close_db
from utils import TutrivaJSON


def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)
    app.json = TutrivaJSON(app)
    app.teardown_appcontext(close_db)

    from routes import admin, auth, notifications, public, student, tutor

    for module in (public, auth, student, tutor, admin, notifications):
        app.register_blueprint(module.bp)

    @app.before_request
    def csrf_guard():
        if request.method in ("POST", "PUT", "DELETE") and request.path.startswith("/api/"):
            if request.headers.get("X-Requested-With") != "TUTRIVA":
                return jsonify(ok=False, error="Invalid request."), 400

    @app.after_request
    def security_headers(resp):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "SAMEORIGIN"
        return resp

    @app.errorhandler(404)
    def not_found(e):
        if request.path.startswith("/api/"):
            return jsonify(ok=False, error="Not found."), 404
        from flask import render_template
        return render_template("404.html"), 404

    @app.errorhandler(413)
    def too_big(e):
        return jsonify(ok=False, error="File too large (max 3 MB)."), 413

    @app.errorhandler(500)
    def server_error(e):
        return jsonify(ok=False, error="Something went wrong on the server."), 500

    @app.context_processor
    def inject_globals():
        return {"otp_mode": app.config["OTP_MODE"]}

    return app


app = create_app()

if __name__ == "__main__":
    app.run(
        debug=os.getenv("FLASK_DEBUG", "false").lower() == "true",
        port=5000
    )
