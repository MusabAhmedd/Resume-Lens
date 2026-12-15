import logging
from threading import BoundedSemaphore
from typing import Any

from flask import Flask, Response, request
from werkzeug.middleware.proxy_fix import ProxyFix

from app.blueprints.api import api
from app.blueprints.ui import ui
from app.config import Config
from app.services.chains import Reviewer, create_gemini_model, create_model
from app.services.report import RateLimit, ReportStore


def create_app(overrides: dict[str, Any] | None = None) -> Flask:
    app = Flask(__name__)
    app.config.from_object(Config)
    app.config.update(Config.provider())
    if overrides is not None:
        app.config.update(overrides)
    if app.config["TRUST_PROXY"]:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=0)
    groq_key = app.config["GROQ_API_KEY"]
    gemini_key = app.config["GEMINI_API_KEY"]
    reviewer = app.config.get("REVIEWER")
    if reviewer is None and (groq_key or gemini_key):
        reviewer = Reviewer(
            create_model(groq_key, app.config["OPENAI_CHAT_MODEL"]) if groq_key else None,
            gemini_model=(
                create_gemini_model(gemini_key, app.config["GEMINI_CHAT_MODEL"])
                if gemini_key
                else None
            ),
            budget=32,
        )
    app.extensions["reviewer"] = reviewer
    logging.basicConfig(
        level=logging.WARNING, format="%(asctime)s %(levelname)s %(name)s %(message)s"
    )
    logging.getLogger("app.services.chains").setLevel(logging.INFO)
    app.extensions["reports"] = ReportStore(app.config["REPORT_TTL"], app.config["REPORT_LIMIT"])
    app.extensions["eval_slot"] = BoundedSemaphore(1)
    app.extensions["eval_limit"] = RateLimit(
        app.config["EVAL_PER_MIN"], app.config["EVAL_GLOBAL_PER_MIN"]
    )
    app.extensions["demo_limit"] = RateLimit(12, 48)
    app.extensions["pdf_limit"] = RateLimit(20, 60)
    app.register_blueprint(api)
    app.register_blueprint(ui)

    @app.after_request
    def security_headers(response: Response) -> Response:
        if not request.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = (
            "camera=(), microphone=(), geolocation=(), payment=()"
        )
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; "
            "script-src 'self'; style-src 'self'; img-src 'self' data:; form-action 'self'"
        )
        if request.endpoint == "ui.docs":
            response.headers["Content-Security-Policy"] = response.headers[
                "Content-Security-Policy"
            ].replace("style-src 'self'", "style-src 'self' 'unsafe-inline'")
        return response

    return app
