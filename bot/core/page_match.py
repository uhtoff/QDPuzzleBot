"""Pure matching for "set a puzzle's URL from its page": which hunt a browser
page belongs to, and how that hunt's puzzles rank against the page."""
import json
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from typing import Collection, Iterable
from urllib.parse import unquote, urlsplit

from bot.utils.urls import (
    comparable_url, normalize_external_url, sep_or_default, url_is_guess,
)

SHARED_HOSTS: frozenset[str] = frozenset({
    "docs.google.com", "drive.google.com", "sheets.google.com",
    "dropbox.com", "dl.dropboxusercontent.com",
    "youtube.com", "youtu.be", "github.com",
    "imgur.com", "i.imgur.com", "discord.com", "cdn.discordapp.com",
})


def host_of(url: str) -> str:
    """Host of *url* (lowercase, no ``www.``); ``""`` if blank or unparseable."""
    # Keeps a non-default port and an IDN host as typed, where the extension's siteOf drops the port and
    # sees punycode: such a site never matches on both sides, which fails harmlessly (no key match).
    return comparable_url(url).partition("/")[0]


@dataclass(frozen=True)
class HuntCandidate:
    uid: str
    name: str
    url: str
    sites: frozenset[str]


def hunt_sites(hunt_url: str, hand_set_urls: Iterable[str]) -> frozenset[str]:
    hosts = {host_of(hunt_url), *(host_of(u) for u in hand_set_urls)}
    return frozenset(h for h in hosts if h and h not in SHARED_HOSTS)


def _hunt_directory(hunt_url: str) -> str:
    """Comparable hunt URL up to and including the last ``/`` of its path.
    A path whose last segment has no ``.`` is itself a directory."""
    c = comparable_url(hunt_url)
    if not c:
        return ""
    host, slash, path = c.partition("/")
    if not slash:
        return host + "/"
    if "." in path.rsplit("/", 1)[-1]:
        return host + "/" + path[: path.rfind("/") + 1] if "/" in path else host + "/"
    return c + "/"


def detect_hunt(page_url: str, hunts: list[HuntCandidate],
                hint_uid: str | None) -> tuple[HuntCandidate | None, list[HuntCandidate]]:
    """Return ``(chosen, tied)``. The hinted hunt is chosen when it lists the page's
    site; otherwise the closest hunt address, then the site, decides, and a tie
    yields ``(None, tied)``."""
    hint = next((h for h in hunts if hint_uid is not None and h.uid == hint_uid), None)

    def resolve(tied: list[HuntCandidate]):
        if hint is not None and hint in tied:
            return hint, tied
        return None, tied

    # The hinted hunt (the one the solver last selected in that window) wins whenever
    # it lists the page's site, even over a hunt whose own address is a closer fit:
    # the extension's matcher decides the same way, so the list follows the chat.
    hinted_host = host_of(page_url)
    if (hint is not None and hinted_host and hinted_host not in SHARED_HOSTS
            and hinted_host in hint.sites):
        return hint, []

    page = comparable_url(page_url)
    if page:
        dirs = [(len(d), h) for h in hunts if (d := _hunt_directory(h.url))
                and (page + "/").startswith(d)]
        if dirs:
            best = max(n for n, _ in dirs)
            top = [h for n, h in dirs if n == best]
            return (top[0], []) if len(top) == 1 else resolve(top)
        host = host_of(page_url)
        if host and host not in SHARED_HOSTS:
            by_host = [h for h in hunts if host in h.sites]
            if len(by_host) == 1:
                return by_host[0], []
            if by_host:
                return resolve(by_host)
    return (hint, []) if hint is not None else (None, [])


@dataclass
class RankedPuzzle:
    id: int
    name: str
    url: str
    url_is_guess: bool
    solved: bool
    sheet_url: str | None
    score: float


def _tokens(text: str) -> set[str]:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return {t for t in re.findall(r"[a-z0-9]+", plain.lower()) if len(t) >= 2}


def page_score(name: str, title: str, page_url: str) -> float:
    """How alike *name* and the page are, 0 to 1: the words they share (the page's
    are its title's and its address's last segment's)."""
    page_tokens = _tokens(title or "") | _tokens(comparable_url(page_url).rpartition("/")[2])
    name_tokens = _tokens(name)
    union = name_tokens | page_tokens
    return len(name_tokens & page_tokens) / len(union) if union else 0.0


def rank_groups(groups: list[dict], title: str, page_url: str) -> list[dict]:
    """``{id, name, url, solved, score}`` for *groups* (data.get_link_groups rows):
    those with no link first, then the closest name, unsolved, name."""
    out = [{"id": g["id"], "name": g["name"], "url": g["url"], "solved": g["solved"],
            "score": page_score(g["name"], title, page_url)} for g in groups]
    out.sort(key=lambda g: (bool(g["url"]), -g["score"], g["solved"], g["name"].casefold()))
    return out


def puzzle_kind(puzzle: dict) -> "str | None":
    """Which badge the board gives a puzzle (a get_hunt_puzzles dict): its
    ``meta_kind``, "minimeta", or None. The dashboard's getKind (MetaBadge.tsx)."""
    if puzzle.get("is_meta"):
        return puzzle.get("meta_kind") or "meta"
    return "minimeta" if puzzle.get("is_minimeta") else None


def rank_puzzles(puzzles: list[dict], hunt: dict, title: str,
                 page_url: str) -> list[RankedPuzzle]:
    out: list[RankedPuzzle] = []
    for p in puzzles:
        name = p.get("name") or ""
        out.append(RankedPuzzle(
            id=p["id"], name=name, url=p.get("url") or "",
            url_is_guess=url_is_guess(p.get("url"), hunt.get("url"),
                                      hunt.get("puzzle_prefix"),
                                      sep_or_default(hunt.get("url_sep")), name),
            solved=bool(p.get("solved")), sheet_url=p.get("sheet_url"),
            score=page_score(name, title, page_url)))
    out.sort(key=lambda r: (not r.url_is_guess, -r.score, r.solved, r.name.casefold()))
    return out


MIN_KEY_LEN = 4
MIN_KEYED_PUZZLES = 3
MIN_GROUP_MEMBERS = 2
# Words that are a hunt site's furniture, not a puzzle: never a key, however unique in the hunt, unless
# the word is one of that puzzle's own name's (a puzzle called "Index Cards" keeps "index"). One puzzle
# stored as "index.php?f=showPuzzle&id=RMPLV" among PDFs would otherwise own "index" and "showpuzzle",
# and every other page of that script would match it. (Shorter ones - php, htm, pdf - fail MIN_KEY_LEN.)
GENERIC_URL_WORDS = frozenset({
    "html", "index", "showpuzzle", "puzzle", "puzzles", "solution", "solutions",
    "hunt", "page", "view", "show", "print",
})
# Site paths shared by every puzzle's pages: never a key, even for a puzzle whose name holds the word.
# GPH answers at /solve/<slug>, so a puzzle keyed "solve" (its link /puzzles/solve-for-x) matched every
# solve page of the hunt (review 2026-12-08). The extension's GENERIC_SEGMENTS lists it too.
SITE_PATH_WORDS = frozenset({"solve"})


def url_tokens(url: str, *, with_query: bool = True) -> list[str]:
    """Lowercase ASCII alphanumeric tokens of a URL's path (and query), in
    order, duplicates kept. The extension's JS tokeniser must agree exactly;
    both are pinned by ``extension/test/fixtures/url-token-vectors.json``."""
    try:
        parts = urlsplit(normalize_external_url(url))
    except ValueError:
        return []
    text = parts.path
    if with_query and parts.query:
        text += "?" + parts.query
    text = unquote(text, errors="replace")
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return [t for t in re.split(r"[^a-z0-9]+", plain) if t]


@dataclass(frozen=True)
class KeySource:
    id: int
    url: str
    group_ids: frozenset[int]
    is_guess: bool = False
    name: str = ""


@dataclass(frozen=True)
class PageKeys:
    puzzles: dict[int, list[str]]
    groups: dict[int, list[str]]


def derive_keys(hunt_url: str, sites: frozenset[str], puzzles: list[KeySource],
                group_targets: dict[int, int | None]) -> PageKeys:
    """Tokens that single out one puzzle (or one target-bearing group) by URL.

    Only hand-set URLs yield keys or count towards the threshold; guessed URLs
    still feed ``all_toks``, so they can block a token but never be one."""
    hunt_path = set(url_tokens(hunt_url, with_query=False))
    hand_set = [p for p in puzzles
                if not p.is_guess and p.url.strip() and host_of(p.url) in sites]
    if len({p.id for p in hand_set}) < MIN_KEYED_PUZZLES:
        return PageKeys({}, {})
    all_toks = {p.id: set(url_tokens(p.url)) for p in puzzles}
    usable = {p.id: all_toks[p.id] for p in hand_set}

    def ok(t: str, own_words: Collection[str] = ()) -> bool:
        if t in SITE_PATH_WORDS or (t in GENERIC_URL_WORDS and t not in own_words):
            return False
        return len(t) >= MIN_KEY_LEN and t not in hunt_path

    names = {p.id: _tokens(p.name) for p in puzzles}
    # A link is only "unique" against its own site's other links: the lone link on a site would own
    # every word of its address, folders included ("island10"), and match every page under them.
    site_of = {p.id: host_of(p.url) for p in puzzles if p.id in usable}
    on_site = Counter(site_of.values())
    # How many puzzles hold each token (guessed links included: they block a token, never key it).
    holders = Counter(t for toks in all_toks.values() for t in toks)
    puzzle_keys: dict[int, list[str]] = {}
    for pid, toks in usable.items():
        if on_site[site_of[pid]] < MIN_KEYED_PUZZLES:
            continue
        keys = sorted(t for t in toks if ok(t, names[pid]) and holders[t] == 1)
        if keys:
            puzzle_keys[pid] = keys

    # Per group: its hand-set members on a site, and how many of its puzzles hold each token.
    # A token is the group's own when every such member has it and no puzzle outside the group does.
    members: dict[int, list[int]] = {}
    in_group: dict[int, Counter[str]] = {}
    total: Counter[str] = Counter()
    for p in puzzles:
        toks = all_toks[p.id]
        total.update(toks)
        for gid in p.group_ids:
            in_group.setdefault(gid, Counter()).update(toks)
            if p.id in usable:
                members.setdefault(gid, []).append(p.id)
    candidates: dict[int, set[str]] = {}
    for gid, target in group_targets.items():
        mine = members.get(gid, [])
        if not target or len(mine) < MIN_GROUP_MEMBERS:
            continue
        held = in_group[gid]
        cand = {t for t in set.intersection(*(usable[m] for m in mine))
                if ok(t) and total[t] == held[t]}
        if cand:
            candidates[gid] = cand

    claimed = Counter(t for cand in candidates.values() for t in cand)
    group_keys: dict[int, list[str]] = {}
    for gid, cand in candidates.items():
        keys = sorted(t for t in cand if claimed[t] == 1)
        if keys:
            group_keys[gid] = keys
    return PageKeys(puzzle_keys, group_keys)


def hand_set_urls(hunt: dict, rows: Iterable[dict]) -> list[str]:
    """URLs of *rows* (``{name, url}``) that are non-blank and not guessed."""
    return [r["url"] for r in rows
            if (r["url"] or "").strip()
            and not url_is_guess(r["url"], hunt["url"], hunt.get("puzzle_prefix"),
                                 sep_or_default(hunt.get("url_sep")), r["name"])]


FEEDBACK_ACTIONS = frozenset({"show_here", "make_page"})

_AUDIT_DETAIL_MAX = 255  # audit_log.detail is VARCHAR(255) (migration 006)


def feedback_detail(page_url: str, title: str, matched: dict | None, action: str) -> str:
    """Compact JSON for an audit row, fitted to the 255-char ``detail`` column."""
    kept: dict | None = None
    if isinstance(matched, dict):
        kept = {}
        if isinstance(matched.get("kind"), str):
            kept["kind"] = matched["kind"][:16]
        for k in ("puzzle_id", "group_id"):
            v = matched.get(k)
            if isinstance(v, int) and not isinstance(v, bool) and abs(v) < 2**31:
                kept[k] = v
        if "key" in matched:
            key = matched["key"]
            kept["key"] = key[:64] if isinstance(key, str) else None

    def fit(m: dict | None) -> str | None:
        def dump(t: str, u: str) -> str:
            return json.dumps({"page_url": u, "title": t, "matched": m, "action": action},
                              separators=(",", ":"))

        out = dump(title, page_url)
        if len(out) <= _AUDIT_DETAIL_MAX:
            return out
        out = dump("", page_url)
        if len(out) <= _AUDIT_DETAIL_MAX:
            return out
        # Cut the URL by the overshoot, then re-check (JSON escapes can add width).
        cut = len(page_url) - (len(out) - _AUDIT_DETAIL_MAX)
        while cut > 0:
            out = dump("", page_url[:cut])
            if len(out) <= _AUDIT_DETAIL_MAX:
                return out
            cut -= max(1, len(out) - _AUDIT_DETAIL_MAX)
        out = dump("", "")
        return out if len(out) <= _AUDIT_DETAIL_MAX else None

    # Last resort: drop `matched` entirely (escaped keys can be 6x wider than they look).
    return fit(kept) or fit(None) or ""
