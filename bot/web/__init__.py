"""Embedded web dashboard for the puzzle bot.

The dashboard runs inside the bot's asyncio loop so it can read the live
discord.py client (membership, roles, channels) and share the database. It is
entirely optional: unless ``web.enabled`` is true in config.json, ``start_web``
does nothing and the bot behaves exactly as before.
"""
import asyncio
import html
import logging
import os
import re
import secrets
import time
from pathlib import Path

from hypercorn.asyncio import serve
from hypercorn.config import Config as HyperConfig

from bot.core import metrics, usage
from bot.utils import config

logger = logging.getLogger(__name__)

_CSRF_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def _csrf_required(method):
    """True for state-changing HTTP methods (request.method is always upper-case)."""
    return method in _CSRF_METHODS


def _csrf_ok(header_token, cookie_token):
    """Double-submit check: both present and equal (constant-time)."""
    if not header_token or not cookie_token:
        return False
    return secrets.compare_digest(header_token, cookie_token)


def _valid_session_secret(secret):
    """A usable Quart session secret: present, >= 32 chars, not a known placeholder."""
    if not secret or len(secret) < 32:
        return False
    lowered = secret.lower()
    if lowered in {"changeme", "insecure", "secret", "password"}:
        return False
    # The value shipped in config.json.dist is long enough to clear the length gate,
    # so reject it explicitly — otherwise a config copied but never edited starts the
    # dashboard with a publicly known session key (forgeable cookies, incl. admin).
    return lowered != "change-me-to-a-long-random-string"


def _max_body_bytes(attachment_cap: int) -> int:
    """Quart's own body-size guard, in bytes.

    It must sit ABOVE config.web_attachment_max_bytes, not below it: this check
    runs before any route, so a lower value makes the configured attachment cap
    unreachable and turns every large upload into a bare 413 instead of the
    JSON error the API is documented to return. The extra megabyte covers
    multipart boundary and header overhead around the file itself.
    """
    return attachment_cap + 1024 * 1024


def _dist_dir():
    """Resolve the built SPA directory (config override or default frontend/dist)."""
    if config.web_frontend_dist:
        return Path(config.web_frontend_dist)
    return Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"


# The dashboard's client-side routes (frontend/src/App.tsx), each with an
# optional trailing slash. Only these fall back to index.html; keep in step with
# the <Route> list there.
_CLIENT_ROUTES = (
    re.compile(r"privacy/?"),
    re.compile(r"hunts/[A-Za-z0-9_-]+/?"),
    re.compile(r"guilds/\d+/settings/?"),
    re.compile(r"guilds/\d+/teams/?"),
    re.compile(r"guilds/\d+/setup/?"),
    re.compile(r"root/load/?"),
    re.compile(r"admin/hunts/?"),
)


def _is_client_route(path: str) -> bool:
    return any(rx.fullmatch(path) for rx in _CLIENT_ROUTES)


_NOINDEX_META = '<meta name="robots" content="noindex" />'
_EMPTY_ROOT = '<div id="root"></div>'


def _landing_intro() -> str:
    """The landing page's explanation as plain HTML, for inside ``#root``.

    The React login page says the same thing, but only once JavaScript has run.
    A crawler or reviewer reading the raw HTML used to get an empty ``<div>`` on a
    noindexed page that leads to a Discord login -- the shape Safe Browsing flags
    as "Deceptive pages". React replaces this markup when it mounts.
    """
    name = html.escape(str(config.web_site_name or "").strip() or "Puzzbot")
    contact = html.escape(str(config.web_contact or "").strip())
    test = (
        "<p><strong>Test instance.</strong> This is where new features are tried out "
        "before they reach the live team site. Expect things to change or break.</p>"
        if config.web_test_instance else ""
    )
    contact_line = (
        f"<p>Questions about this site? Contact {contact}.</p>" if contact else ""
    )
    return (
        '<main style="max-width:460px;margin:4rem auto;padding:0 16px;'
        'font-family:system-ui,sans-serif;line-height:1.5;text-align:center">'
        f"<h1>{name}</h1>"
        "<p>A private dashboard for puzzle-hunt teams. It works alongside the team's "
        "Puzzbot Discord bot to keep track of a hunt's puzzles, rounds and answers.</p>"
        f"{test}"
        '<p><a href="/api/auth/login?next=%2F">Log in with Discord</a></p>'
        "<p>The button takes you to discord.com to sign in. We never see your Discord "
        "password: Discord only tells us who you are, so we can show the hunts your "
        "team can see.</p>"
        '<p><a href="/privacy">Privacy</a></p>'
        f"{contact_line}"
        "</main>"
    )


def _landing_html(index_html: str) -> str:
    """index.html as served at ``/``: indexable, with the intro in the markup.

    Every other route keeps ``noindex`` (they are behind login); only the landing
    page should be readable by search engines, so they can see what the site is.
    """
    return (
        index_html
        .replace(_NOINDEX_META, "", 1)
        .replace(_EMPTY_ROOT, f'<div id="root">{_landing_intro()}</div>', 1)
    )


def _register_spa(app):
    """Serve the built SPA so the whole dashboard is a single upstream.

    Real built files are served from disk, and the known client-side routes
    (e.g. /hunts/ABC123) fall back to index.html so they work on refresh.
    Everything else is a 404 — dotfiles, anything with a file extension that
    isn't a real file, and unknown paths. Answering every scanner probe
    (/wp-login.php, /.env, …) with the dashboard and a 200 got the site
    flagged for phishing.
    """
    from quart import abort, send_from_directory

    dist_dir = _dist_dir()
    if not (dist_dir / "index.html").is_file():
        logger.warning("SPA build not found at %s; serving API only. Run `npm run build`.", dist_dir)
        return
    dist_dir = str(dist_dir)

    async def _send_index():
        # index.html must always be revalidated so a rebuild (with new hashed
        # asset names) is picked up immediately. The hashed assets themselves are
        # safe to cache since their filenames change every build.
        resp = await send_from_directory(dist_dir, "index.html")
        resp.headers["Cache-Control"] = "no-cache"
        return resp

    @app.route("/")
    async def spa_index():
        from quart import Response
        index_path = os.path.join(dist_dir, "index.html")
        with open(index_path, encoding="utf-8") as f:
            body = _landing_html(f.read())
        resp = Response(body, content_type="text/html; charset=utf-8")
        resp.headers["Cache-Control"] = "no-cache"
        return resp

    @app.route("/<path:path>")
    async def spa_catchall(path):
        if path.startswith("api/"):
            abort(404)
        segments = path.split("/")
        # Dotfiles and dot-directories (.env, .git/, .well-known/) are never served,
        # even if one ends up in the build output.
        if any(seg.startswith(".") for seg in segments):
            abort(404)
        if os.path.isfile(os.path.join(dist_dir, path)):
            resp = await send_from_directory(dist_dir, path)
            # Unhashed pages and data (the user guide, its search index, the Firefox
            # update manifest) change in place on each deploy, so browsers must
            # revalidate them; hashed assets keep normal caching.
            if path.endswith((".html", ".json")):
                resp.headers["Cache-Control"] = "no-cache"
            return resp
        # A path with a file extension that isn't a real file is a miss, not a
        # client route (a stale hashed asset, wp-login.php, …).
        if "." in segments[-1]:
            abort(404)
        if _is_client_route(path):
            return await _send_index()
        abort(404)


def create_app(bot):
    """Build the Quart app. Imported lazily so the bot does not hard-depend on Quart."""
    from quart import g, jsonify, request, session

    from .typed_app import BotQuart
    from .auth import auth_bp
    from .google_auth import google_auth_bp
    from .api import api_bp
    from .actions import actions_bp
    from .hunt_admin import hunt_admin_bp
    from .load import load_bp

    app = BotQuart(__name__)
    app.secret_key = config.web_session_secret
    app.config.update(
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=config.web_oauth_redirect_uri.startswith("https://"),
        MAX_CONTENT_LENGTH=_max_body_bytes(config.web_attachment_max_bytes),
    )
    # Make the live bot reachable from request handlers.
    app.bot = bot

    app.register_blueprint(auth_bp)
    app.register_blueprint(google_auth_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(actions_bp)
    app.register_blueprint(load_bp)
    app.register_blueprint(hunt_admin_bp)
    _register_spa(app)

    # Phase B: register WebNotifier as a board-push sink on the service's composite.
    from bot.web.notifier import WebNotifier
    cog = bot.get_cog("Puzzles")
    if cog is not None:
        cog.service.notifier.add_sink(WebNotifier())

    @app.before_request
    async def _metrics_start():
        g._metrics_t0 = time.monotonic()

    @app.after_request
    async def _metrics_count(resp):
        # Labels are the ids the handler put in the usage context after the hunt
        # resolved and visibility passed; unknown/forbidden ids leave "none".
        try:
            guild, hunt = usage.current_labels()
            rule = request.url_rule
            route = rule.rule if rule is not None else "unmatched"
            metrics.WEB_REQUESTS.labels(guild, hunt, route, str(resp.status_code)).inc()
            t0 = g.get("_metrics_t0")
            if t0 is not None:
                metrics.WEB_REQUEST_SECONDS.labels(route).observe(time.monotonic() - t0)
        except Exception:
            logger.warning("web metrics failed", exc_info=True)
        return resp

    @app.after_request
    async def _set_csrf_cookie(resp):
        # Mirror the session-bound token into a JS-readable cookie so the SPA can
        # echo it back in the header. The cookie is a *transport* for the token,
        # not the thing we validate against -- see _csrf_guard.
        token = session.get("csrf_token")
        if token and request.cookies.get("csrf_token") != token:
            resp.set_cookie(
                "csrf_token",
                token,
                samesite="Lax",
                secure=config.web_oauth_redirect_uri.startswith("https://"),
                httponly=False,
            )
        return resp

    @app.before_request
    async def _csrf_guard():
        # The token is bound to the signed session, not merely double-submitted.
        # Comparing the header against the *cookie* trusts whatever cookie the
        # browser sends, and a sibling host (evil.example.test) can both set a
        # csrf_token cookie for the parent domain and know its value -- so it
        # could satisfy header == cookie from off-site. It cannot forge the
        # session, so comparing against the session closes that path.
        token = session.get("csrf_token")
        if not token:
            token = secrets.token_urlsafe(32)
            session["csrf_token"] = token
        if request.path.startswith("/api/") and _csrf_required(request.method):
            if not _csrf_ok(request.headers.get("X-CSRF-Token"), token):
                return jsonify({"error": "csrf"}), 403

    return app


def _hypercorn_config(host: str, port: int) -> HyperConfig:
    """Mirror Quart.run_task's Hypercorn config, except that the access and error
    logs go to Python loggers (and so to the root logger's rotating discord.log)
    instead of stdout, where they would pile up in bot.log until a restart."""
    config_ = HyperConfig()
    config_.access_log_format = "%(h)s %(r)s %(s)s %(b)s %(D)s"
    config_.accesslog = logging.getLogger("hypercorn.access")
    config_.errorlog = logging.getLogger("hypercorn.error")
    if host.startswith("unix:") or host.startswith("fd:"):
        config_.bind = [host]
    else:
        config_.bind = [f"{host}:{port}"]
    return config_


async def start_web(bot):
    """Start the web server as a background task on the bot's event loop."""
    if not config.web_enabled:
        logger.info("Web dashboard disabled (web.enabled is false); not starting.")
        return None
    if not _valid_session_secret(config.web_session_secret):
        logger.error(
            "Web dashboard enabled but web.session_secret is weak or missing; refusing to start."
        )
        return None
    try:
        app = create_app(bot)
    except Exception:
        logger.exception("Failed to build web app; dashboard will not start.")
        return None

    logger.info("Starting web dashboard on %s:%s", config.web_host, config.web_port)
    # Provide our own shutdown_trigger so hypercorn does NOT install signal
    # handlers. Otherwise it intercepts SIGTERM/SIGINT for a "graceful" web
    # shutdown and the bot process stops responding to plain `kill` — the
    # default (terminate on SIGTERM) is what we want. The event is kept on the
    # bot only to prevent garbage collection.
    bot._web_shutdown = asyncio.Event()

    async def _wait_shutdown() -> None:
        await bot._web_shutdown.wait()

    task = asyncio.create_task(
        serve(
            app,
            _hypercorn_config(config.web_host, config.web_port),
            shutdown_trigger=_wait_shutdown,
        ),
        name="web-dashboard",
    )
    task.add_done_callback(_log_web_task_failure)
    return task


def _log_web_task_failure(task: asyncio.Task) -> None:
    """Surface a crash in the background web-dashboard task.

    Without this, a hypercorn startup failure (e.g. port already bound) is
    silently swallowed — the bot keeps running with the dashboard down and
    nothing in the logs to say why."""
    if task.cancelled():
        return
    exc = task.exception()
    if exc is not None:
        logger.error("Web dashboard task failed; dashboard is down.", exc_info=exc)
