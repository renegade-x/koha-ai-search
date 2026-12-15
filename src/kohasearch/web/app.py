"""Minimal Flask app with the seven screens from Assignment 2.

S1 Search (/), S2 Processing (/search), S3 Results (/results), S4 Librarian review (/review),
S5 Record detail (/record/<id>), S6 Fallback notice (/results when AI failed),
S7 Empty state (/results with nothing to show). Plus /login (role stub) and /admin/ai-log.

Access control is a documented STUB: a reviewer logs in with the REVIEWER_TOKEN value
(or sends it in the X-Reviewer-Token header) and the role is kept in the signed session.
It is not real authentication.
"""

from __future__ import annotations

import hmac
import secrets
from functools import wraps
from urllib.parse import urlencode

from flask import Flask, abort, redirect, render_template, request, session, url_for

from kohasearch.app_factory import Services
from kohasearch.config import get_secret
from kohasearch.review.queue import ReviewError
from kohasearch.rules.validation import ValidationError
from kohasearch.rules.visibility import visibility_reason

FALLBACK_MESSAGES = {
    "ai_disabled": "Related (AI) search is switched off.",
    "provider_unavailable": "The related (AI) search service is not available right now.",
    "timeout": "The related (AI) search took too long.",
    "malformed_response": "The related (AI) search returned an unusable answer.",
    "auth_error": "The related (AI) search service could not be authorised.",
    "index_empty": "The related (AI) search index is empty.",
    "stale_index": "The related (AI) search index is out of date.",
    "provider_error": "The related (AI) search failed.",
}


def create_app(services: Services, reviewer_token: str | None = None) -> Flask:
    """Build the Flask app around ready-made services."""
    app = Flask(__name__)
    app.secret_key = get_secret("FLASK_SECRET_KEY")
    token = reviewer_token if reviewer_token is not None else get_secret("REVIEWER_TOKEN")
    adapter = services.adapter

    def has_role() -> bool:
        header = request.headers.get("X-Reviewer-Token", "")
        if header and hmac.compare_digest(header, token):
            return True
        return session.get("role") in ("reviewer", "admin")

    def require_role(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not has_role():
                services.audit.log_event(
                    "access_denied",
                    path=request.path,
                    method=request.method,
                    required_role="reviewer",
                )
                abort(403)
            return view(*args, **kwargs)

        return wrapped

    def csrf_token() -> str:
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(16)
        return session["csrf"]

    def check_csrf() -> None:
        sent = request.form.get("csrf", "")
        if not sent or not hmac.compare_digest(sent, session.get("csrf", "")):
            abort(400)

    app.jinja_env.globals["csrf_token"] = csrf_token

    @app.get("/")
    def search_form():  # S1
        branches = services.catalog.branches()
        return render_template("search.html", branches=branches, error=None, values={})

    @app.get("/search")
    def processing():  # S2: interstitial that forwards to /results
        query = request.args.get("q", "").strip()
        if not query:  # first (form) check; the adapter validates again
            return render_template(
                "search.html",
                branches=services.catalog.branches(),
                error="Please enter a search term.",
                values=request.args,
            ), 400
        target = url_for("results") + "?" + urlencode(request.args)
        return render_template("processing.html", target=target)

    @app.get("/results")
    def results():  # S3, S6 or S7
        raw = {
            "query": request.args.get("q", ""),
            "method": request.args.get("method") or None,
            "branch": request.args.get("branch") or None,
            "page": request.args.get("page", "1"),
            "standard_only": request.args.get("standard", "0"),
        }
        try:
            result = adapter.search(raw)
        except ValidationError as exc:
            return render_template(
                "search.html",
                branches=services.catalog.branches(),
                error=f"{exc.field}: {exc.message}",
                values=request.args,
            ), 400
        context = {
            "result": result,
            "q": raw["query"],
            "args": request.args,
            "notice": FALLBACK_MESSAGES.get(result.fallback_reason or "", None),
        }
        if not result.items:
            return render_template("empty.html", **context)  # S7 (with S6 notice if fallback)
        return render_template("results.html", **context)  # S3, or S6 when notice is set

    @app.post("/feedback")
    def feedback():
        check_csrf()
        vote = request.form.get("vote", "")
        if vote not in ("useful", "not_useful"):
            abort(400)
        try:
            biblionumber = int(request.form.get("biblionumber", ""))
            services.sidecar.insert_feedback(request.form.get("run_id", ""), biblionumber, vote)
        except (ValueError, KeyError):
            abort(400)
        return redirect(request.form.get("back") or url_for("search_form"))

    @app.get("/record/<int:biblionumber>")
    def record(biblionumber: int):  # S5
        facts = services.catalog.get_visibility_facts([biblionumber]).get(biblionumber)
        if visibility_reason(facts) is not None:
            abort(404)  # hidden records are not shown, even by direct link
        record_data = services.catalog.get_records([biblionumber])[biblionumber]
        items = services.catalog.get_items(biblionumber)
        label = request.args.get("label", "")
        decision = services.sidecar.latest_decision_for_biblio(biblionumber)
        if label.startswith("AI related"):
            why = (
                "Shown because the AI related search found its description similar to your "
                "search. It is a tentative suggestion, not a verified match."
            )
        elif label == "Exact match":
            why = "Shown because your search words appear in its title, author or subjects."
        else:
            why = "Opened directly."
        if decision and decision["outcome"] in ("accepted", "rejected"):
            why += f" A librarian has {decision['outcome']} this record as a related match."
        return render_template(
            "record.html",
            record=record_data,
            items=items,
            why=why,
            back=request.args.get("back", ""),
        )

    @app.route("/login", methods=["GET", "POST"])
    def login():
        error = None
        if request.method == "POST":
            check_csrf()
            sent = request.form.get("token", "")
            if sent and hmac.compare_digest(sent, token):
                session["role"] = "reviewer"
                session["reviewer_id"] = "reviewer-stub"
                return redirect(url_for("review"))
            services.audit.log_event("login_failed", path=request.path)
            error = "Not authorised."
        return render_template("login.html", error=error)

    @app.get("/logout")
    def logout():
        session.clear()
        return redirect(url_for("search_form"))

    @app.get("/review")
    @require_role
    def review():  # S4
        pending = services.review.list_pending()
        return render_template("review.html", pending=pending, message=request.args.get("m"))

    @app.post("/review/<candidate_id>")
    @require_role
    def review_action(candidate_id: str):
        check_csrf()
        action = request.form.get("action", "")
        reviewer = session.get("reviewer_id", "reviewer-header-stub")
        note = request.form.get("note") or None
        queue = services.review
        try:
            if action == "accept":
                queue.accept(candidate_id, reviewer, note)
            elif action == "reject":
                queue.reject(candidate_id, reviewer, note)
            elif action == "edit_note":
                queue.edit_note(candidate_id, reviewer, note or "")
            elif action == "regenerate":
                queue.regenerate(candidate_id, reviewer)
            else:
                abort(400)
        except ReviewError as exc:
            return redirect(url_for("review", m=f"Not saved: {exc}"))
        return redirect(url_for("review", m=f"Saved: {action}"))

    @app.get("/admin/ai-log")
    @require_role
    def ai_log():
        events = services.audit.read_all()[-100:]
        return render_template("ai_log.html", events=list(reversed(events)))

    @app.errorhandler(403)
    def forbidden(_):
        return render_template(
            "message.html",
            title="Access denied",
            text="You need the reviewer or admin role for this page.",
        ), 403

    @app.errorhandler(404)
    def not_found(_):
        return render_template(
            "message.html", title="Not found", text="This record is not available."
        ), 404

    return app


def main() -> None:
    """Run the development server: python -m kohasearch.web.app"""
    from kohasearch.app_factory import build_services
    from kohasearch.config import load_dotenv_file, load_settings
    from kohasearch.logging_setup import setup_logging

    load_dotenv_file()
    settings = load_settings()
    setup_logging(settings.path("paths.app_log"))
    services = build_services(settings)
    cold = services.adapter.warm_up()
    print(f"Model warm-up (cold start) ms: {cold}")
    create_app(services).run(host="127.0.0.1", port=5000, debug=False)


if __name__ == "__main__":
    main()
