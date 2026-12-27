import re
from urllib.parse import quote, urlsplit

from slugify import slugify


def puzzle_url_slug(name: str, sep: str = "-") -> str:
    """Slugify *name* into a URL path segment for a puzzle's hunt-site link.

    Unlike Discord's ``clean_channel_name`` (which passes non-ASCII through
    unchanged so the stored name matches the channel Discord creates), this
    transliterates accents/emoji/em-dashes down to plain ASCII so the URL stays
    web-safe. *sep* is the hunt's configured word separator (``url_sep``).
    """
    return slugify(name, separator=sep)

def spreadsheet_url(sheet_id: str, page_id=None) -> str:
    if sheet_id.startswith("https://"):
        return sheet_id
    if page_id is not None:
        return f"https://docs.google.com/spreadsheets/d/{sheet_id}/edit#gid={page_id}"
    else:
        return f"https://docs.google.com/spreadsheets/d/{sheet_id}"

def normalize_external_url(url: str) -> str:
    """Ensure *url* has a scheme, defaulting to ``https://`` when missing.

    A hunt's own site URL is free-text (typed at !hunt creation or set via the
    dashboard), unlike the Google IDs/URLs above. Discord's masked-link
    markdown (``[text](url)``) silently refuses to render as a link — showing
    the raw brackets instead — unless the URL has a recognised scheme, so a
    bare ``example.com`` breaks every puzzle/hunt link built from it.
    """
    url = url.strip()
    if not url or re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", url):
        return url
    return f"https://{url}"


def sep_or_default(sep: str | None) -> str:
    """A hunt's word separator; only None means "unset" -- an empty string is a real choice."""
    return "-" if sep is None else sep


def guess_puzzle_url(hunt_url: str | None, puzzle_prefix: str | None,
                     url_sep: str, name: str) -> str:
    """The URL a puzzle is *guessed* to live at on its hunt site.

    ``""`` when the hunt has no URL. *url_sep* is passed through unchanged.
    """
    if not hunt_url:
        return ""
    prefix = puzzle_prefix or "puzzle"
    base = normalize_external_url(hunt_url).rstrip("/")
    return f"{base}/{prefix}/{puzzle_url_slug(name, sep=url_sep)}"


def comparable_url(url: str | None) -> str:
    """Normalise *url* for equality checks: no scheme, lowercase host without
    ``www.``, no trailing ``/`` on the path, query and fragment dropped."""
    if not url or not url.strip():
        return ""
    try:
        parts = urlsplit(normalize_external_url(url))
    except ValueError:
        return ""
    host = parts.netloc.rpartition("@")[2].lower()
    if host.startswith("www."):
        host = host[4:]
    return host + parts.path.rstrip("/")


# Characters a browser leaves alone in a path and in a query ("%" so escapes survive).
# A query also escapes "'"; a path also escapes "`", "{", "}" and "?".
_BROWSER_PATH_SAFE = "/%:@!$&'()*+,;=~-._|[]^"
_BROWSER_QUERY_SAFE = "/%:@!$&()*+,;=~-._|[]^?`{}\\"


def page_url_key(url: str | None) -> str:
    """Python twin of the extension's normalisePageUrl (pageKeys.js), for checking
    that a page is exactly a puzzle's stored link the way the extension sees it:
    lowercase scheme and host, default port dropped, trailing ``/`` off the path,
    query kept, fragment dropped. "" for a blank or non-http(s) address.

    The path and query are percent-encoded as a browser's URL parser encodes them
    (a space, an accented letter), because the browser only ever sees that form: a
    link stored as typed ("/café society") is the page "/caf%C3%A9%20society".
    Existing escapes are left as they are. Both sides are pinned by
    ``extension/test/fixtures/page-url-vectors.json``."""
    s = (url or "").strip()
    try:
        parts = urlsplit(s)
        port = parts.port
    except ValueError:
        return ""
    scheme = parts.scheme   # urlsplit lowercases it
    host = parts.hostname or ""
    if scheme not in ("http", "https") or not host:
        return ""
    if ":" in host:
        host = f"[{host}]"
    if port is not None and port != {"http": 80, "https": 443}[scheme]:
        host = f"{host}:{port}"
    path = quote(parts.path.rstrip("/"), safe=_BROWSER_PATH_SAFE)
    query = f"?{quote(parts.query, safe=_BROWSER_QUERY_SAFE)}" if parts.query else ""
    return f"{scheme}://{host}{path}{query}"


def url_is_guess(stored_url: str | None, hunt_url: str | None,
                 puzzle_prefix: str | None, url_sep: str, name: str) -> bool:
    """True when *stored_url* is blank or just the auto-guessed URL (not hand-set)."""
    stored = comparable_url(stored_url)
    return stored == "" or stored == comparable_url(
        guess_puzzle_url(hunt_url, puzzle_prefix, url_sep, name))


def dashboard_base(website_url: str | None) -> str:
    """The dashboard's address, without a trailing slash: a server's own
    ``website_url`` setting, else the one this bot serves (web.frontend_url in
    config.json). "" when neither is set, or neither is a full address: Discord
    rejects a relative link."""
    from bot.utils import config
    for base in (website_url, config.web_frontend_url):
        if base and str(base).startswith(("http://", "https://")):
            return str(base).rstrip("/")
    return ""


def image_link(
    base: str,
    hunt_uid: str,
    puzzle_id: int | None = None,
    media_id: int | None = None,
) -> str | None:
    """Dashboard deep link to a hunt board, optionally opening a puzzle/image.

    Returns ``None`` when *base* (see ``dashboard_base``) is empty.
    """
    if not base:
        return None
    url = f"{base.rstrip('/')}/hunts/{hunt_uid}"
    params = []
    if puzzle_id is not None:
        params.append(f"puzzle={puzzle_id}")
    if media_id is not None:
        params.append(f"image={media_id}")
    if params:
        url += "?" + "&".join(params)
    return url
