"""Validation for one mark drawn on an image.

Pure: no DB, no Quart, no image. Coordinates are normalised to the image, 0-1
across and down, the same choice canvas_shape makes and for the same reason — a
mark survives any change of resolution, and the SVG overlay can use the stored
numbers directly. Unlike canvas regions, marks may also sit in a blank MARGIN
around the image (drawing an arrow in from outside it), so the accepted range is
-MARGIN .. 1 + MARGIN.

Deliberately NOT folded into canvas_shape: that module's rectangle rules are
load-bearing for cropping (rect_bounds feeds crop_bytes), and growing branches
there to accommodate ink would put the crop path one refactor away from a bug.
Duplicating a six-line _coord is the cheaper mistake.
"""
import json
import math
import re

PEN = "pen"
LINE = "line"
TEXT = "text"
#: A logic-puzzle symbol centred on one point (Masyu circles, a shaded cell, an
#: X to rule a cell out, a Star Battle star...). Drawn by the dashboard from its
#: symbol name, sized like text: a fraction of the image's height.
STAMP = "stamp"
#: Another picture of the same hunt placed on this one (a jigsaw piece): centred
#: on one point, `w` wide as a fraction of this image's width, `ar` the piece's
#: width/height, `rot` degrees. Carries no style; `locked` pins it in place.
PIECE = "piece"
KINDS = (PEN, LINE, TEXT, STAMP, PIECE)
#: MUST match STAMP_SYMBOLS in frontend/src/lib/stamps.ts.
STAMP_SYMBOLS = ("circle-white", "circle-black", "square", "cross", "dot", "star", "tick")

#: A stroke longer than this is refused outright rather than truncated: a
#: silently shortened stroke is a wrong stroke, and the frontend already thins
#: points to ~0.001 apart, so a legitimate drag lands in the low hundreds.
MAX_POINTS = 2000
MAX_TEXT = 500

#: The blank band drawn around the image (and around a board that has grown), as a
#: fraction of the image's width/height on each side. MUST match MARKUP_MARGIN in
#: frontend/src/lib/canvasMath.ts. The editor holds new ink inside the board as it is now
#: plus this band; the server's own limit is MARK_REACH below.
MARGIN = 0.25

#: How far outside the image any mark's coordinates may sit, on each side. A board grows
#: (on screen and in exports) to hold the pieces put beyond its edge, up to this, and ink,
#: text and stamps may be drawn or carried anywhere on it. MUST match MARK_REACH in
#: frontend/src/lib/boardExtent.ts, which holds a drag inside it.
MARK_REACH = 4.0

_COLOUR = re.compile(r"#[0-9a-fA-F]{6}")  # used with fullmatch: "$" lets "\n" through


class MarkupRejected(Exception):
    """A mark was malformed. The message is safe to show a user."""


def _float(value, message):
    """float(value), refusing a JSON integer too big for a float (several
    hundred digits raise OverflowError, which would surface as a 500)."""
    try:
        return float(value)
    except OverflowError:
        raise MarkupRejected(message) from None


def _coord(value, margin=MARK_REACH):
    """One normalised coordinate as a float in 0-1, or up to `margin` outside it.

    bool is excluded explicitly: it is a subclass of int, so a plain numeric
    check would accept True and place a mark at the image's far corner.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise MarkupRejected("Coordinates must be numbers.")
    out = _float(value, f"Coordinates must be between {-margin} and {1 + margin}.")
    if not (-margin <= out <= 1.0 + margin):
        raise MarkupRejected(f"Coordinates must be between {-margin} and {1 + margin}.")
    return out


def _number(value, name, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise MarkupRejected(f"{name} must be a number.")
    out = _float(value, f"{name} is out of range.")
    if not (low <= out <= high):
        raise MarkupRejected(f"{name} is out of range.")
    return out


def _points(raw, least, most, margin=MARK_REACH):
    if not isinstance(raw, list) or not (least <= len(raw) <= most):
        raise MarkupRejected("That mark has the wrong number of points.")
    out = []
    for point in raw:
        if not isinstance(point, (list, tuple)) or len(point) != 2:
            raise MarkupRejected("Each point needs an x and a y.")
        out.append([_coord(point[0], margin), _coord(point[1], margin)])
    return out


def _rotation(value):
    """A finite number of degrees, normalised to (-180, 180]."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise MarkupRejected("Rotation must be a number.")
    out = _float(value, "Rotation is out of range.")
    if not math.isfinite(out):
        raise MarkupRejected("Rotation must be a number.")
    out = (out + 180.0) % 360.0 - 180.0
    return 180.0 if out == -180.0 else out


def parse_mark(payload) -> tuple[str, str, str | None]:
    """Validate a mark and return (kind, shape JSON ready to store, text).

    Text travels back separately because it lives in its own column, where it
    can be searched and edited without rewriting the geometry.
    """
    if not isinstance(payload, dict):
        raise MarkupRejected("A mark must be an object.")
    kind = payload.get("kind")
    if kind not in KINDS:
        raise MarkupRejected(f"Kind must be one of: {', '.join(KINDS)}.")
    if kind == TEXT:
        points = _points(payload.get("points"), 1, 1)
        size = _number(payload.get("size"), "Text size", 0.001, 1.0)
        raw = payload.get("text")
        text = raw.strip()[:MAX_TEXT] if isinstance(raw, str) else ""
        if not text:
            raise MarkupRejected("A text box needs some text.")
        return kind, json.dumps({"points": points, "size": size}), text
    if kind == PIECE:
        points = _points(payload.get("points"), 1, 1)
        media = payload.get("media")
        if isinstance(media, bool) or not isinstance(media, int) or media < 1:
            raise MarkupRejected("A piece needs the picture it shows.")
        locked = payload.get("locked", False)
        if not isinstance(locked, bool):
            raise MarkupRejected("Locked must be true or false.")
        shape = {
            "points": points, "media": media,
            "w": _number(payload.get("w"), "Piece width", 0.005, 2.0),
            "ar": _number(payload.get("ar"), "Piece shape", 0.01, 100.0),
            "rot": _rotation(payload.get("rot")), "locked": locked}
        # Optional stacking order among pieces; absent means stored order.
        if payload.get("z") is not None:
            shape["z"] = _number(payload["z"], "Piece order", -1e9, 1e9)
        return kind, json.dumps(shape), None
    if kind == STAMP:
        points = _points(payload.get("points"), 1, 1)
        size = _number(payload.get("size"), "Stamp size", 0.001, 1.0)
        symbol = payload.get("symbol")
        if symbol not in STAMP_SYMBOLS:
            raise MarkupRejected(f"Symbol must be one of: {', '.join(STAMP_SYMBOLS)}.")
        return kind, json.dumps({"points": points, "size": size, "symbol": symbol}), None
    least, most = (2, 2) if kind == LINE else (2, MAX_POINTS)
    points = _points(payload.get("points"), least, most)
    # A stray click produces a run of identical points; it would store as an
    # invisible mark that still has to be found and erased.
    if all(p == points[0] for p in points):
        raise MarkupRejected("That mark has no length.")
    return kind, json.dumps({"points": points}), None


def parse_style(payload) -> str:
    """Validate a mark's style and return it as JSON ready to store.

    The colour is echoed straight into an SVG attribute, so it is matched
    against a strict six-digit hex pattern rather than trusted.
    """
    if not isinstance(payload, dict):
        raise MarkupRejected("A style must be an object.")
    colour = payload.get("colour")
    if not isinstance(colour, str) or not _COLOUR.fullmatch(colour):
        raise MarkupRejected("Colour must be a hex value like #e03131.")
    return json.dumps({
        "colour": colour.lower(),
        "width": _number(payload.get("width", 0.004), "Width", 0.0005, 0.2),
        "opacity": _number(payload.get("opacity", 1), "Opacity", 0.05, 1.0),
        "arrow": bool(payload.get("arrow", False)),
    })
