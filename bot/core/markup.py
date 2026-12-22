"""Markup on a stored image.

Purely visual: a mark is never linked to a puzzle, never spawns an evidence
row, and is never cropped or OCR'd. That is what keeps this module free of the
region/evidence coupling canvas.py owns — there is nothing here to keep in step
with anything else.

Lock-free by the bot/core convention: callers lock.
"""
import json
import logging

from bot.core.markup_shape import PIECE, TEXT, MarkupRejected, parse_mark, parse_style
from bot.store import MediaJsonDb, MediaMarkupJsonDb

logger = logging.getLogger(__name__)


class MarkNotFound(Exception):
    """No such mark on that image. The message is safe to show a user."""


class MarkLocked(Exception):
    """A locked piece was moved, resized or deleted. Safe to show a user."""


def list_marks(media_id: int) -> list:
    """Every mark on one image, oldest first — SVG paint order is document
    order, so a later mark must draw over an earlier one."""
    return MediaMarkupJsonDb.get_by_media(media_id)


def create_mark(media_id: int, mark, style, hunt_id: int):
    """Validate and store one mark.

    A piece shows another picture, so that picture must be in the same hunt
    (the id is client-supplied) and not this one. It has no style.
    """
    kind, shape, text = parse_mark(mark)
    if kind != PIECE:
        return MediaMarkupJsonDb.create(
            media_id=media_id, kind=kind, shape=shape,
            style=parse_style(style), text=text)
    source_id = json.loads(shape)["media"]
    if source_id == media_id:
        raise MarkupRejected("A picture can't be a piece of itself.")
    source = MediaJsonDb.get_by_id(source_id)
    if source is None or source.hunt_id != hunt_id:
        raise MarkupRejected("That image is not in this hunt.")
    return MediaMarkupJsonDb.create(
        media_id=media_id, kind=kind, shape=shape, style="{}", text=None,
        piece_media_id=source_id)


def _owned(mark_id: int, media_id: int):
    """The mark, if it belongs to that image.

    Checked here and not only in the route: a mark id is client-supplied, and
    this is the one place both ids are in scope.
    """
    existing = MediaMarkupJsonDb.get_by_id(mark_id)
    if existing is None or existing.media_id != media_id:
        raise MarkNotFound("That mark no longer exists.")
    return existing


def update_mark(mark_id: int, media_id: int, style=None, text=None, points=None,
                piece: dict | None = None):
    """Restyle, retext and/or move a mark; for each, None means "unchanged".

    A None `text` must not read as empty: that would wipe a text box every time
    someone changed its colour. New `points` (a move) are validated by the same
    rules as a new mark of the mark's own kind, so a move can't leave the
    margin or turn a one-point text mark into a stroke; a text mark keeps its
    size and text, a stamp its size and symbol.
    """
    existing = _owned(mark_id, media_id)
    if piece is not None and not isinstance(piece, dict):
        raise MarkupRejected("A piece change must be an object.")
    if existing.kind == PIECE:
        return _update_piece(existing, points, piece)
    new_style = existing.style if style is None else parse_style(style)
    if text is not None and not isinstance(text, str):
        raise MarkupRejected("Text must be a string.")
    new_text = existing.text if text is None else text.strip()[:500]
    if existing.kind == TEXT and not new_text:
        raise MarkupRejected("A text box needs some text.")
    shape = None
    if points is not None:
        old = json.loads(existing.shape) if existing.shape else {}
        # Everything but the points carries over (a text mark's or stamp's size,
        # a stamp's symbol), so the move re-validates exactly the stored mark.
        _kind, shape, _text = parse_mark({
            **old, "kind": existing.kind, "points": points, "text": new_text})
    MediaMarkupJsonDb.update(mark_id, style=new_style, text=new_text, shape=shape)
    return MediaMarkupJsonDb.get_by_id(mark_id)


def _piece_shape(existing) -> dict:
    return json.loads(existing.shape) if existing.shape else {}


def _update_piece(existing, points, piece):
    """Move, resize, rotate, lock, unlock or restack (z) a piece; style and text never apply.

    A locked piece accepts only a request that sets locked False (which may
    carry other changes too), so it can't be nudged by a stray drag.
    """
    old = _piece_shape(existing)
    change = piece or {}
    if old.get("locked") and change.get("locked") is not False:
        raise MarkLocked("That piece is locked.")
    merged = {**old, "kind": PIECE}
    for key in ("w", "rot", "locked", "z"):
        if key in change:
            merged[key] = change[key]
    if points is not None:
        merged["points"] = points
    _kind, shape, _text = parse_mark(merged)
    MediaMarkupJsonDb.update(existing.id, style="{}", text=None, shape=shape)
    return MediaMarkupJsonDb.get_by_id(existing.id)


def delete_mark(mark_id: int, media_id: int) -> None:
    existing = _owned(mark_id, media_id)
    if existing.kind == PIECE and _piece_shape(existing).get("locked"):
        raise MarkLocked("That piece is locked.")
    MediaMarkupJsonDb.delete(mark_id)
