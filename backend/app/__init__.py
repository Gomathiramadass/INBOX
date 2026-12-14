"""Flask app factory."""
from __future__ import annotations

from flask import Flask, jsonify, send_from_directory
from .config import Config
from .extensions import init_extensions, scheduler
from .services.audit import log_action
import os
from .cli import (
    seed as seed_command,
    seed_demo as seed_demo_command,
    seed_test_users as seed_test_users_command,
    backfill_bodies_cmd,
    recompute_summaries_cmd,
)


def create_app(config: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.from_object(Config)
    if config:
        app.config.update(config)
    Config.validate()

    app.cli.add_command(seed_command)
    app.cli.add_command(seed_demo_command)
    app.cli.add_command(seed_test_users_command)
    app.cli.add_command(backfill_bodies_cmd)
    app.cli.add_command(recompute_summaries_cmd)

    init_extensions(app)

    # Blueprints — registered under /api/v1
    from .api import auth, accounts, mail, drafts, tasks, schedule, insights, settings

    app.register_blueprint(auth.bp, url_prefix="/api/v1/auth")
    for bp in (
        accounts.bp,
        mail.bp,
        drafts.bp,
        tasks.bp,
        schedule.bp,
        insights.bp,
        settings.bp,
    ):
        app.register_blueprint(bp, url_prefix="/api/v1")

    # Consistent JSON error shape
    @app.errorhandler(404)
    def not_found(e):
        return jsonify({"error": {"code": "not_found", "message": "Not found."}}), 404

    # Flask-JWT-Extended installs its own handlers with a `{"msg": ...}` body.
    # Re-register the two the UI needs to understand, using the shared shape.
    from flask_jwt_extended.exceptions import CSRFError, NoAuthorizationError

    @app.errorhandler(CSRFError)
    def csrf_error(e):
        return (
            jsonify(
                {
                    "error": {
                        "code": "csrf_failed",
                        "message": "Your security token is missing or out of date.",
                    }
                }
            ),
            401,
        )

    @app.errorhandler(NoAuthorizationError)
    def no_authorization(e):
        return (
            jsonify(
                {
                    "error": {
                        "code": "unauthorized",
                        "message": "Sign in to continue.",
                    }
                }
            ),
            401,
        )

    @app.get("/api/v1/")
    def api_root():
        return jsonify({
            "name": "InboxPilot API",
            "version": "1.0",
            "endpoints": {
                "auth": [
                    "GET  /api/v1/auth/config",
                    "POST /api/v1/auth/register",
                    "POST /api/v1/auth/login",
                    "POST /api/v1/auth/logout",
                    "GET  /api/v1/auth/me",
                ],
                "settings": [
                    "GET  /api/v1/settings",
                    "PATCH /api/v1/settings",
                    "POST /api/v1/settings/export",
                    "DELETE /api/v1/settings/data",
                ],
                "mail": [
                    "GET  /api/v1/mail",
                    "GET  /api/v1/mail/<id>",
                    "POST /api/v1/mail/<id>/reclassify",
                    "POST /api/v1/mail/<id>/archive",
                    "POST /api/v1/mail/<id>/snooze",
                    "POST /api/v1/mail/undo",
                    "GET  /api/v1/mail/stream",
                ],
                "drafts": [
                    "POST /api/v1/mail/<id>/drafts",
                    "GET  /api/v1/drafts/<id>",
                    "PATCH /api/v1/drafts/<id>",
                    "POST /api/v1/drafts/<id>/send",
                    "POST /api/v1/drafts/<id>/undo",
                ],
                "tasks": [
                    "GET  /api/v1/tasks",
                    "POST /api/v1/tasks",
                    "PATCH /api/v1/tasks/<id>",
                    "POST /api/v1/tasks/<id>/accept",
                    "DELETE /api/v1/tasks/<id>",
                ],
                "schedule": [
                    "POST /api/v1/mail/<id>/slots",
                    "POST /api/v1/slots/<id>/send-options",
                    "POST /api/v1/slots/<id>/confirm",
                ],
                "insights": [
                    "GET  /api/v1/insights",
                ],
                "digest": [
                    "GET  /api/v1/digest",
                ],
                "reminders": [
                    "GET  /api/v1/reminders",
                ],
                "jobs": [
                    "GET  /api/v1/jobs/<id>",
                ],
                "activity": [
                    "GET  /api/v1/activity",
                ],
            },
            "note": "All routes except /auth/register and /auth/login require the httpOnly auth cookie.",
        }), 200

    @app.errorhandler(405)
    def method_not_allowed(e):
        return (
            jsonify({"error": {"code": "method_not_allowed", "message": "Method not allowed."}}),
            405,
        )

    @app.errorhandler(500)
    def server_error(e):
        return (
            jsonify(
                {"error": {"code": "server_error", "message": "Something went wrong on the server."}}
            ),
            500,
        )

    # Serve the single-file frontend from the same origin so httpOnly cookies work
    _frontend_dir = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))

    @app.get("/")
    def serve_frontend():
        response = send_from_directory(_frontend_dir, "InboxPilot.html")
        # Single-file frontend is updated in place during local development;
        # never let the browser keep an older login/settings/connect bundle.
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
        return response

    @app.teardown_appcontext
    def shutdown_session(exception=None):
        from .extensions import db

        db.session.remove()

    return app
