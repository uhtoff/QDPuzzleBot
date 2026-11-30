"""Pure matching for "set a puzzle's URL from its page": which hunt a browser
page belongs to, and how that hunt's puzzles rank against the page."""
import re
import unicodedata
from dataclasses import dataclass
from typing import Iterable

from bot.utils.urls import comparable_url, sep_or_default, url_is_guess

SHARED_HOSTS: frozenset[str] = frozenset({
    "docs.google.com", "drive.google.com", "sheets.google.com",
    "dropbox.com", "dl.dropboxusercontent.com",
    "youtube.com", "youtu.be", "github.com",
    "imgur.com", "i.imgur.com", "discord.com", "cdn.discordapp.com",
})


def host_of(url: str) -> str:
    """Host of *url* (lowercase, no ``www.``); ``""`` if blank or unparseable."""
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
    """Return ``(chosen, tied)``. A tie yields ``(None, tied)`` unless the hint
    is among the tied hunts."""
    hint = next((h for h in hunts if hint_uid is not None and h.uid == hint_uid), None)

    def resolve(tied: list[HuntCandidate]):
        if hint is not None and hint in tied:
            return hint, tied
        return None, tied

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


def rank_puzzles(puzzles: list[dict], hunt: dict, title: str,
                 page_url: str) -> list[RankedPuzzle]:
    last_segment = comparable_url(page_url).rpartition("/")[2]
    page_tokens = _tokens(title or "") | _tokens(last_segment)
    out: list[RankedPuzzle] = []
    for p in puzzles:
        name = p.get("name") or ""
        name_tokens = _tokens(name)
        union = name_tokens | page_tokens
        score = len(name_tokens & page_tokens) / len(union) if union else 0.0
        out.append(RankedPuzzle(
            id=p["id"], name=name, url=p.get("url") or "",
            url_is_guess=url_is_guess(p.get("url"), hunt.get("url"),
                                      hunt.get("puzzle_prefix"),
                                      sep_or_default(hunt.get("url_sep")), name),
            solved=bool(p.get("solved")), sheet_url=p.get("sheet_url"),
            score=score))
    out.sort(key=lambda r: (not r.url_is_guess, -r.score, r.solved, r.name.casefold()))
    return out
