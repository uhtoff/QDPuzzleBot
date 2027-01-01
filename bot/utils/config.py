import json
import logging
import os

logger = logging.getLogger(__name__)

default_config = {
    "discord_bot_token": "",
    "prefix": "!",
    # MySQL database name (the bot is all-MySQL; see mysql_username/mysql_password).
    "database": "",
    "storage": "mysql",
    "debug": False,
    "debug_host": "127.0.0.1",
    "debug_port": 29781,
    "development": False,
    # Discord's real per-category channel cap is 50; overridable so a test
    # config can exercise category split/overflow without creating 45+ channels.
    "max_channels_per_category": 50,
}

def _own_lines(value) -> "list[str]":
    if not isinstance(value, list):
        return []
    return [line.strip() for line in value if isinstance(line, str) and line.strip()]


def _lines_by_user(raw) -> "dict[int, dict[str, list[str]]]":
    """{Discord user id: {"solve": [...], "backsolve": [...]}} from the config
    value. A person's entry is either an object with those two keys (either
    may be left out), so a backsolve can have lines of its own, or a plain
    list, which is their lines for an ordinary solve only. Anything malformed
    (a key that is not an id, an entry that is neither, a line that is not
    text) is left out with a warning, never raised; a person with no lines at
    all is left out."""
    if not isinstance(raw, dict):
        if raw:
            logger.warning("solve_lines_by_user must be an object of user id -> lines")
        return {}
    result = {}
    for key, value in raw.items():
        if not str(key).isdigit() or not isinstance(value, (list, dict)):
            logger.warning("solve_lines_by_user: entry %r ignored", key)
            continue
        if isinstance(value, list):
            lines = {"solve": _own_lines(value), "backsolve": []}
        else:
            lines = {"solve": _own_lines(value.get("solve")),
                     "backsolve": _own_lines(value.get("backsolve"))}
        if lines["solve"] or lines["backsolve"]:
            result[int(key)] = lines
    return result


class Config:
    def __init__(self, filename="config.json"):
        self.filename = filename
        self.config = {}
        if not os.path.isfile(filename):
            with open(filename, "w") as file:
                json.dump(default_config, file)
        with open(filename) as file:
            self.config = json.load(file)
        self.prefix = self.config.get("prefix", default_config.get("prefix"))
        self.token = self.config.get("discord_bot_token", default_config.get("discord_bot_token"))
        # Read before the config.json fallback below; the env var wins so a
        # container can point at a different database without a config edit.
        self.database = os.getenv("DB_DSN")
        self.master_spreadsheet = self.config.get("master_spreadsheet", None)
        # Optional: the workbook whose visible tabs are the puzzle templates
        # (bot/core/sheet_templates.py). Unset: no templates are offered.
        self.template_spreadsheet = self.config.get("template_spreadsheet", None)
        self.puzzle_cell_name = self.config.get("puzzle_cell_name", None)
        self.puzzle_cell_solution = self.config.get("puzzle_cell_solution", None)
        self.puzzle_cell_progress = self.config.get("puzzle_cell_progress", None)
        # Optional: minutes a solved tab waits before moving to the solved
        # spreadsheet (bot/core/sheet_moves.py; default 15). The test site sets a
        # short one for hand-testing.
        self.solve_move_delay_minutes = self.config.get("solve_move_delay_minutes", None)
        self.stub_minutes = self.config.get("stub_minutes", None)
        self.storage = self.config.get("storage", default_config.get("storage"))
        if self.storage == "mysql":
            self.mysql_username = self.config.get("mysql_username", None)
            self.mysql_password = self.config.get("mysql_password", None)
        # Optional web dashboard config. When absent or disabled, the bot runs
        # exactly as before and no web server is started.
        web = self.config.get("web", {}) or {}
        self.web_enabled = bool(web.get("enabled", False))
        self.web_host = web.get("host", "127.0.0.1")
        self.web_port = int(web.get("port", 8099))
        self.web_session_secret = web.get("session_secret", "")
        self.web_oauth_client_id = web.get("oauth_client_id", "")
        self.web_oauth_client_secret = web.get("oauth_client_secret", "")
        self.web_oauth_redirect_uri = web.get("oauth_redirect_uri", "")
        # Optional Google OAuth 2.0 Web Client for linking a user's Google
        # account (openid + email only) so Puzzbot can share hunt sheets with
        # them for named cursors. Feature stays hidden/inactive when blank.
        self.web_google_oauth_client_id = web.get("google_oauth_client_id", "")
        self.web_google_oauth_client_secret = web.get("google_oauth_client_secret", "")
        self.web_google_oauth_redirect_uri = web.get("google_oauth_redirect_uri", "")
        # Where the SPA is served from; used to build post-login redirects.
        self.web_frontend_url = web.get("frontend_url", "")
        # Path to the built SPA (frontend/dist). Empty -> default alongside repo.
        self.web_frontend_dist = web.get("frontend_dist", "")
        # Message bridge (Discord -> web). Off by default so capture ships dark.
        self.web_bridge_enabled = bool(web.get("bridge_enabled", False))
        # Root dir for downloaded attachment bytes. Required when bridge is on.
        self.web_archive_media_dir = web.get("archive_media_dir", "")
        # Reject attachments larger than this (bytes). Default 25 MB (Discord free cap).
        self.web_attachment_max_bytes = int(web.get("attachment_max_bytes", 26214400))
        # What the logged-out landing page says about this instance (served by
        # /api/auth/site). A bare unexplained "Log in with Discord" page reads as
        # phishing, so each instance names itself; the test one says it's a test.
        self.web_site_name = web.get("site_name", "Puzzbot")
        self.web_test_instance = bool(web.get("test_instance", False))
        self.web_contact = web.get("contact", "")
        # Browser-extension origins (chrome-extension://<id>) allowed to open the
        # activity websocket in addition to the dashboard's own origin.
        ext_origins = web.get("extension_origins", [])
        self.web_extension_origins = (
            [o for o in ext_origins if isinstance(o, str)]
            if isinstance(ext_origins, list) else []
        )
        # Discord user ids allowed to see the root load-monitoring data. JSON may
        # hold strings or ints; unparseable entries are ignored.
        root_ids = web.get("root_user_ids", [])
        parsed_ids: set[int] = set()
        for raw in root_ids if isinstance(root_ids, list) else []:
            try:
                parsed_ids.add(int(raw))
            except (TypeError, ValueError):
                continue
        self.web_root_user_ids: frozenset[int] = frozenset(parsed_ids)
        # Optional Prometheus metrics endpoint. Off by default.
        metrics = self.config.get("metrics", {}) or {}
        self.metrics_enabled = bool(metrics.get("enabled", False))
        self.metrics_port = int(metrics.get("port", 9101))
        self.metrics_instance = str(metrics.get("instance", "dev"))
        self.metrics_prometheus_url = str(metrics.get("prometheus_url", "http://127.0.0.1:9090"))
        if not self.metrics_enabled and "metrics" in web:
            # A first install nested it here and metrics silently stayed off.
            logger.warning("metrics block found inside web; it must be top-level")
        if not self.database:
            self.database = self.config.get("database", default_config.get("database"))
        self.debug = self.config.get("debug", default_config.get("debug"))
        # Remote-debugger endpoint, only consulted when debug is true (run.py).
        # Loopback by default: the previous hardcoded LAN address was one
        # developer's IDE and meant nothing on any other machine.
        self.debug_host = self.config.get("debug_host", default_config.get("debug_host"))
        self.debug_port = int(self.config.get("debug_port", default_config.get("debug_port")))
        self.development = self.config.get("development", default_config.get("development"))
        self.max_channels_per_category = int(self.config.get(
            "max_channels_per_category", default_config.get("max_channels_per_category")))
        # Solve lines for particular people (bot/core/solve_lines.py):
        # {"<Discord user id>": {"solve": ["line", ...], "backsolve": ["line", ...]}},
        # or a plain list for ordinary solves only. Empty by default: nobody.
        self.solve_lines_by_user = _lines_by_user(self.config.get("solve_lines_by_user"))

    @property
    def web_google_oauth_enabled(self) -> bool:
        """True when all three Google OAuth web settings are configured."""
        return bool(
            self.web_google_oauth_client_id
            and self.web_google_oauth_client_secret
            and self.web_google_oauth_redirect_uri
        )
