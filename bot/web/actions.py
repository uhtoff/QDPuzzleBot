"""Dashboard write-actions (Phase 2).

Writes go through the bot's own store objects on the event-loop thread (NOT the
read pool's worker threads), so they share the bot's connection and stay
serialized with the bot's own command DB calls. Channel/sheet side-effects reuse
the bot's cog logic so a web action behaves exactly like the matching ! command.
"""
import asyncio
import datetime
import functools
import logging
import re
from typing import Any

import discord
import pytz
from googleapiclient.errors import HttpError
from quart import Blueprint, jsonify, request

from .typed_app import bot_app, puzzles_cog

from . import data, events
from bot.web import data as web_data
from .auth import (
    ADMIN_ROLES,
    ORGANISER_ROLE_NAMES,
    ORGANISER_ROLES,
    current_user,
    hunt_visible,
    login_required,
    organiser_tier_bypassed,
    guild_for,
    resolve_membership,
    resolve_member_role_ids,
)
from bot.core import group_link, multi_team, role_gate, setup_emoji, template_link, usage, voice
from bot.core.constants import HEADER_STYLES
from bot.core.team_name import TeamNameTooLong, clean_team_name
from bot.core.refusals import (MINI_REFUSALS, below_minis_message, evidence_target_refusal,
                                priority_refusal)
from bot.core.sheet_location import (DEFAULT_SHEET_MODE, SHEET_MODES, additional_sheet_location,
                                     hunt_sheet_location, mode_uses_folder, spreadsheet_link)
from bot.store import GuildSettingsDb, HuntJsonDb, HuntInviteDb, HuntAccessLogDb, MultiTeamDb
from bot.web import team_access
from bot.utils.urls import page_url_key
from bot.core import sheet_ops
from bot.core.locks import (puzzle_lock, puzzles_lock, convert_lock_ids, with_minis_lock_ids,
                            group_target_lock, group_type_done, hunt_create_lock,
                            hunt_sheet_lock, run_group_locked,
                            GROUP_MISSING, GROUP_BUSY, GROUP_DONE)
from bot.core.answers import (
    MAX_ANSWER_LENGTH, AnswerCountShort, AnswerTooLong, answer_count, is_declared,
    normalize_answer, would_reopen_on_remove,
)
from bot.core.errors import ChannelNameClash, FoldRefused, PriorityRefused, SheetRefreshError
from bot.core.reconcile import PART_ALL, PART_SHEETS, RECONCILE_PARTS
from bot.core.given import (
    MAX_GIVEN_PER_PASTE, GivenOnMini, GivenTooLong, TooManyGiven, duplicates, given_key,
    parse_given, without_duplicates,
)
from bot.core.media_ingest import ingest_image_bytes
from bot.core.media_tiling import run_bounded_image_work, schedule_tiling

logger = logging.getLogger(__name__)

actions_bp = Blueprint("actions", __name__, url_prefix="/api")


_ERROR_SLUG = re.compile(r"\A[a-z][a-z0-9_]{0,63}\Z")


def _channel_clash_mode(body):
    """Create/rename's on_channel_clash from the request: ask first (409
    channel_name_clash), or use the -N name once the user has accepted."""
    return "suffix" if body.get("accept_channel_suffix") is True else "ask"


def _channel_clash_response(exc):
    """409 telling the dashboard which channel name is taken and the -N name it
    would use, so it can ask Accept/Cancel and resend with accept_channel_suffix."""
    return jsonify({"error": "channel_name_clash", "channel": exc.channel_name,
                    "suggested": exc.suggested}), 409


async def _create_puzzle_or_error(cog, guild, hunt_obj, target_group, name, body, where):
    """The web create-puzzle step shared by the board's create and the canvas's
    create-from-region: duplicate check + create under hunt_create_lock, with
    every failure mapped to its response. Returns ``(puzzle, None)`` on success,
    ``(None, response)`` otherwise. (!puzzle does the same steps but prompts in
    Discord outside the lock, so it keeps its own copy.)

    The lock serializes check+create per hunt: create_puzzle takes none itself
    (bot/core is lock-free by convention) and awaits Sheets and Discord for
    seconds, so a double-submit (or two creators) would otherwise both pass the
    duplicate check and each create a same-named puzzle."""
    from bot.core.notifier import DiscordNotifier
    from bot.store import PuzzleJsonDb
    try:
        async with hunt_create_lock(hunt_obj.id):
            if PuzzleJsonDb.check_duplicates_in_hunt(name, hunt_obj.id):
                return None, (jsonify({"error": "duplicate_name"}), 409)
            puzzle = await cog.service.create_puzzle(
                guild, hunt_obj, target_group, name,
                notifier=DiscordNotifier(bot_app().bot),
                on_channel_clash=_channel_clash_mode(body),
            )
    except ChannelNameClash as exc:
        return None, _channel_clash_response(exc)
    except RuntimeError as exc:
        return None, (jsonify({"error": _error_slug(exc)}), 400)
    except (discord.RateLimited, discord.HTTPException) as exc:
        return None, _discord_error_response(exc)
    except HttpError:
        # The sheet is made before the channel: a failure creates nothing.
        logger.exception("%s: sheet creation failed in hunt %s", where, hunt_obj.id)
        return None, (jsonify({"error": "sheet_create_failed"}), 502)
    return puzzle, None


def _mini_refusal(exc):
    """The 409 for a service refusal about minis, or None for any other error."""
    code = str(exc)
    if code not in MINI_REFUSALS:
        return None
    return jsonify({"error": code, "message": MINI_REFUSALS[code]}), 409


def _error_slug(exc):
    """The client-safe rendering of a RuntimeError raised by the service layer.

    bot/core signals every user-facing refusal by raising RuntimeError with a
    machine-readable slug ("already_meta", "no_category_space"); that vocabulary
    is the API contract and the SPA keys on it, so it must pass through intact.
    RuntimeError is a builtin, though, so an *unintended* one from a library
    deep in the call stack reaches the same handler -- and echoing its text
    hands the client internal detail (SQL, paths, driver messages). Anything
    that is not slug-shaped is logged here and reported generically.
    """
    text = str(exc)
    if _ERROR_SLUG.match(text):
        return text
    logger.warning("unexpected RuntimeError surfaced from a web route: %s",
                   text, exc_info=exc)
    return "internal_error"


MAX_NOTE_LEN = 1000

def _display_name(user):
    return user.get("global_name") or user.get("username") or "web user"


def _discord_error_response(exc):
    """Map a Discord HTTP/rate-limit error to a friendly JSON response."""
    if isinstance(exc, discord.RateLimited):
        return jsonify({"error": "discord_rate_limited", "retry_after": int(getattr(exc, "retry_after", 0))}), 429
    return jsonify({"error": "discord_error"}), 502


async def _audit(action, *, puzzle_id=None, hunt_uid=None, detail=None):
    """Best-effort audit log write — never raises."""
    await _audit_as(current_user() or {}, action, puzzle_id=puzzle_id,
                    hunt_uid=hunt_uid, detail=detail)


async def _audit_as(u, action, *, puzzle_id=None, hunt_uid=None, detail=None):
    """_audit for a caller with no request context: *u* is the captured user dict."""
    try:
        await web_data.execute(
            "INSERT INTO audit_log (user_id, username, action, puzzle_id, hunt_uid, detail) "
            "VALUES (%s,%s,%s,%s,%s,%s)",
            (u.get("id"), u.get("username"), action, puzzle_id, hunt_uid, detail),
        )
    except Exception:
        logger.exception("web audit log write failed")


def _board_event(uid, guild_snowflake):
    """Lightweight board-invalidation event; guild_id must be the int snowflake to pass the
    ws_activity membership filter (api.py:171). None snowflake → None (event harmlessly dropped)."""
    return {"type": "board", "uid": uid,
            "guild_id": int(guild_snowflake) if guild_snowflake else None}


def _notify_board(uid, guild_snowflake):
    """Best-effort board push — never raises."""
    try:
        events.publish(_board_event(uid, guild_snowflake))
    except Exception:
        logger.exception("board push failed")


#: Longest client_token echoed back. The dashboard's are "<tab id>:<pending id>".
_CLIENT_TOKEN_MAX = 64


def _notify_markup(uid, guild_snowflake, media_id, change):
    """Best-effort push of one change to one image's marks — never raises.

    Deliberately not a board event: nothing on the board, evidence or image
    lists depends on ink, and a board event makes every dashboard in the hunt
    refetch all of them. It carries the change itself — `{"op": "upsert",
    "mark": ...}` or `{"op": "delete", "mark_id": ...}` — so a watching
    dashboard applies it with no refetch: one per stroke, with several people
    drawing, kept cancelling each viewer's refetch before it could land. Same
    hunt gate as "board" in ws_activity.

    Each change is numbered per image (`seq`, also set on an upserted mark), and
    the number is returned: a dashboard that sees one skipped refetches that
    image, and one holding a mark with a higher number keeps it. Call this
    straight after the write, with no await between, so the numbers follow the
    order the writes happened in.
    """
    seq = events.next_markup_seq(media_id)
    if "mark" in change:
        change["mark"]["seq"] = seq
    try:
        event = _board_event(uid, guild_snowflake)
        event.update(type="markup", media_id=media_id, seq=seq, **change)
        events.publish(event)
    except Exception:
        logger.exception("markup push failed")
    return seq


def _client_token(body):
    """The creating tab's token from a request body, if it is a short string.
    It is echoed to every member watching the hunt, so nothing else passes."""
    token = body.get("client_token")
    if isinstance(token, str) and 0 < len(token) <= _CLIENT_TOKEN_MAX:
        return token
    return None


async def _notify_board_soon(uid, guild_snowflake):
    """Async adapter around `_notify_board` for use as `schedule_tiling`'s
    `after` callback, which awaits whatever it's given. `_notify_board` itself
    stays synchronous so the ordinary (non-tiling) call sites need no extra
    event-loop hop."""
    _notify_board(uid, guild_snowflake)


async def _notify_board_for_hunt_id(hunt_id):
    """`_notify_board`, resolved from a bare hunt id.

    `_crop_region_media` only ever has `media.hunt_id` in scope (it has no
    caller ctx to draw uid/guild_snowflake from -- the old `_push_board`
    resolved the same way, via `HuntJsonDb.get_by_attr(id=hunt_id)`), so this
    keeps that one `schedule_tiling(after=...)` site working the same way.
    """
    from bot.store import HuntJsonDb
    hunt_row = HuntJsonDb.get_by_attr(id=hunt_id)
    if hunt_row is None:
        return
    guilds_map = await data.get_guilds_map()
    guild_snowflake = guilds_map.get(hunt_row.guild_id, {}).get("guild_snowflake")
    _notify_board(hunt_row.uid, guild_snowflake)


async def refresh_pins_for_puzzles(hunt_id, guild_snowflake, puzzle_ids):
    """Best-effort refresh of each puzzle's pinned info message (its Images
    list) after a change to the puzzle's own images or its source evidence
    images. Call AFTER the DB write. Never raises: the write already happened,
    so a Discord or lookup failure here must not fail the request."""
    ids = list(dict.fromkeys(i for i in puzzle_ids if i))
    if not ids:
        return
    try:
        from bot.store import HuntJsonDb, PuzzleJsonDb
        cog = puzzles_cog()
        hunt_obj = HuntJsonDb.get_by_attr(id=hunt_id)
        if cog is None or hunt_obj is None:
            return
        guild = bot_app().bot.get_guild(int(guild_snowflake)) if guild_snowflake else None
        for pid in ids:
            puzzle = PuzzleJsonDb.get_by_attr(id=pid)
            if puzzle is not None:
                await cog.web_refresh_info(guild, hunt_obj, puzzle)
    except Exception:
        logger.exception("could not refresh pinned images for puzzles %s", ids)


async def _resolve_visible_hunt(lookup_coro, not_found_key):
    """Shared core: await lookup_coro, check visibility, return (context, None) or (None, err).

    context has keys: hunt (row), guild_snowflake.
    """
    user = current_user()
    assert user is not None  # every caller is behind @login_required
    hunt = await lookup_coro
    if not hunt:
        return None, (jsonify({"error": not_found_key}), 404)
    membership, roles_by_guild = await resolve_membership(user["id"])
    guilds_map = await data.get_guilds_map()
    if not hunt_visible(hunt, membership, roles_by_guild, guilds_map):
        return None, (jsonify({"error": "forbidden"}), 403)
    guild = guilds_map.get(hunt["guild_id"], {})
    usage.set_current(guild=guild.get("guild_snowflake"), hunt=usage.hunt_row_label(hunt))
    return {"hunt": hunt, "guild_snowflake": guild.get("guild_snowflake")}, None


async def _visible_hunt_for_puzzle(puzzle_id):
    return await _resolve_visible_hunt(data.get_hunt_for_puzzle(puzzle_id), "puzzle_not_found")


async def _visible_hunt_by_uid(uid):
    return await _resolve_visible_hunt(data.get_hunt_by_uid(uid), "hunt_not_found")


async def _visible_hunt_for_tag_group(tag_group_id):
    return await _resolve_visible_hunt(data.get_hunt_for_tag_group(tag_group_id), "round_not_found")


async def _visible_hunt_for_evidence(item_id):
    return await _resolve_visible_hunt(data.get_hunt_for_evidence(item_id), "not_found")


async def _visible_hunt_for_canvas(canvas_id):
    return await _resolve_visible_hunt(data.get_hunt_for_canvas(canvas_id), "canvas_not_found")


async def _route_ctx(resolver, allow_archived=False, tier=None, need_cog=True):
    """(ctx, hunt_obj, cog, guild, err) for the full route prologue: resolve the
    hunt via `resolver` (an already-called `_visible_hunt_for_*` coroutine),
    enforce the archived lock unless `allow_archived`, gate on `tier` (falsy =
    open, truthy = organiser-gated), then -- unless need_cog is False -- load
    the hunt's HuntJsonDb row, the puzzles cog, and its live guild.

    allow_archived=True is the only way to skip the hunt_archived 403 check --
    it exists so a route that must keep working on an archived hunt says so
    at the call site instead of by omission.

    tier is checked for bare truthiness, not compared against a specific
    string: tests/test_web_route_gating.py's AST walker only resolves a gate
    through an `if <param>:` / `if not <param>:` test on one of THIS
    function's own positional-or-keyword parameters (the same trick
    _canvas_ctx's `require_manage` already relies on) -- an `==` comparison,
    or a keyword-only parameter (a bare `*` in the signature), is invisible
    to it and would make every caller resolve identically regardless of what
    was actually passed. Stage 1 only ever calls this with tier="organiser"
    or tier=None, so a bare truthy check is enough; a later stage that folds
    in admin-gated routes will need to extend this dispatch and the walker
    together, not just this function.
    """
    ctx, err = await resolver
    if err:
        return None, None, None, None, err
    assert ctx is not None
    if ctx["hunt"]["archived"] and not allow_archived:
        return None, None, None, None, (jsonify({"error": "hunt_archived"}), 403)
    if tier:
        perm = await require_organiser(ctx["guild_snowflake"])
        if perm is not None:
            return None, None, None, None, perm
    if not need_cog:
        return ctx, None, None, None, None
    from bot.store import HuntJsonDb
    hunt_obj = HuntJsonDb.get_by_attr(id=ctx["hunt"]["id"])
    if hunt_obj is None:
        return None, None, None, None, (jsonify({"error": "hunt_not_found"}), 404)
    cog = puzzles_cog()
    if cog is None:
        return None, None, None, None, (jsonify({"error": "bot_unavailable"}), 503)
    snowflake = ctx["guild_snowflake"]
    guild = bot_app().bot.get_guild(int(snowflake)) if snowflake else None
    return ctx, hunt_obj, cog, guild, None


# --- Notes (any member of the hunt's guild) ---------------------------------

@actions_bp.route("/puzzles/<int:puzzle_id>/notes", methods=["POST"])
@login_required
async def add_note(puzzle_id):
    ctx, hunt_obj, cog, _guild, err = await _route_ctx(_visible_hunt_for_puzzle(puzzle_id))
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None

    body = await request.get_json(silent=True) or {}
    text = (body.get("note") or "").strip()
    if not text:
        return jsonify({"error": "empty_note"}), 400
    text = text[:MAX_NOTE_LEN]

    from bot.store import PuzzleJsonDb

    async with puzzle_lock(puzzle_id):
        puzzle = PuzzleJsonDb.get_by_attr(id=puzzle_id)
        if puzzle is None:
            return jsonify({"error": "puzzle_not_found"}), 404
        who = _display_name(current_user())
        await cog.service.add_note(hunt_obj, puzzle, text, f"{who} (web)")
        # In the background: the Discord round trip must not delay this reply.
        task = asyncio.create_task(cog.service.announce_note(puzzle, text, who))
        _NOTE_TASKS.add(task)
        task.add_done_callback(_NOTE_TASKS.discard)
        await _audit("note", puzzle_id=puzzle.id, hunt_uid=ctx["hunt"]["uid"])
        # board push is emitted by the service (notifier.board_changed)
        return jsonify({"notes": puzzle.notes})


@actions_bp.route("/puzzles/<int:puzzle_id>/notes/<int:index>", methods=["DELETE"])
@login_required
async def erase_note(puzzle_id, index):
    """Erase a note by 1-based index (matching the bot's !erase_note)."""
    ctx, hunt_obj, cog, _guild, err = await _route_ctx(_visible_hunt_for_puzzle(puzzle_id))
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None

    from bot.store import PuzzleJsonDb

    async with puzzle_lock(puzzle_id):
        puzzle = PuzzleJsonDb.get_by_attr(id=puzzle_id)
        if puzzle is None:
            return jsonify({"error": "puzzle_not_found"}), 404
        erased = await cog.service.erase_note(hunt_obj, puzzle, index)
        if not erased:
            return jsonify({"error": "bad_index", "notes": puzzle.notes}), 400
        await _audit("erase_note", puzzle_id=puzzle.id, hunt_uid=ctx["hunt"]["uid"])
        # board push is emitted by the service (notifier.board_changed)
        return jsonify({"notes": puzzle.notes})


# --- Status / priority / type and solve (any member of the hunt's guild) ----

def _priority_refused(exc):
    """400 for a value that is no priority, else 409: the board has moved on."""
    return jsonify({"error": exc.code, "message": priority_refusal(exc)}), (
        400 if exc.code == "bad_priority" else 409)


@actions_bp.route("/puzzles/<int:puzzle_id>", methods=["PATCH"])
@login_required
async def update_puzzle(puzzle_id):
    """Update status / priority / puzzle_type and refresh the pinned info message.
    The priority "follow" goes back to following what the puzzle feeds."""
    ctx, hunt_obj, cog, guild, err = await _route_ctx(_visible_hunt_for_puzzle(puzzle_id))
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None

    body = await request.get_json(silent=True) or {}
    from bot.store import PuzzleJsonDb

    async with puzzle_lock(puzzle_id):
        puzzle = PuzzleJsonDb.get_by_attr(id=puzzle_id)
        if puzzle is None:
            return jsonify({"error": "puzzle_not_found"}), 404

        changed = False
        for web_field, db_field, err_key in [
            ("status", "status", "bad_status"),
            ("priority", "priority", "bad_priority"),
            ("puzzle_type", "puzzle_type", None),
        ]:
            if web_field not in body:
                continue
            value = (body.get(web_field) or "").strip()
            try:
                await cog.service.update_puzzle_field(hunt_obj, puzzle, db_field, value)
            except PriorityRefused as exc:
                return _priority_refused(exc)
            except ValueError:
                return jsonify({"error": err_key or f"bad_{web_field}"}), 400
            changed = True

        if changed:
            await _audit("update_puzzle", puzzle_id=puzzle.id, hunt_uid=ctx["hunt"]["uid"])
            # board push is emitted by the service (notifier.board_changed)
            await cog.web_refresh_info(guild, hunt_obj, puzzle)
    return jsonify({"ok": True})


# --- Additional sheets (any member of the hunt's guild, like !add_sheet) -----

@actions_bp.route("/sheet-templates", methods=["GET"])
@login_required
async def list_sheet_templates():
    """The puzzle templates a sheet can be made from (`!add_template`), the same
    for every hunt; [] on a site that has none."""
    cog = puzzles_cog()
    if cog is None:
        return jsonify({"error": "bot_unavailable"}), 503
    try:
        templates = await cog.service.list_templates()
    except (RuntimeError, HttpError):
        logger.exception("could not read the template workbook")
        return jsonify({"error": "gsheet_unavailable"}), 503
    return jsonify({"templates": [{"id": t.page_id, "name": t.title} for t in templates]})


@actions_bp.route("/puzzles/<int:puzzle_id>/sheets", methods=["POST"])
@login_required
async def add_sheet(puzzle_id):
    """Create an additional working sheet via the bot: a blank one (body
    {"name"}, optional), or a copy of a template (body {"template": its id})."""
    ctx, hunt_obj, cog, guild, err = await _route_ctx(_visible_hunt_for_puzzle(puzzle_id))
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None

    body = await request.get_json(silent=True) or {}
    if "template" in body:
        template = body["template"]
        if not isinstance(template, str) or not template.isdecimal():
            return jsonify({"error": "bad_request"}), 400
        try:
            sheet = await sheet_ops.add_template(
                cog.service, guild, hunt_obj, puzzle_id, template,
                added_by=_display_name(current_user() or {}))
        except RuntimeError as exc:
            return jsonify({"error": _error_slug(exc)}), 409
        await _audit("add_template", puzzle_id=puzzle_id, hunt_uid=ctx["hunt"]["uid"])
        return _added_sheet(hunt_obj, sheet)
    name = (body.get("name") or "").strip()

    from bot.store import PuzzleJsonDb

    async with puzzle_lock(puzzle_id):
        puzzle = PuzzleJsonDb.get_by_attr(id=puzzle_id)
        if puzzle is None:
            return jsonify({"error": "puzzle_not_found"}), 404

        try:
            sheet = await cog.service.add_sheet(
                hunt_obj, puzzle, name, added_by=_display_name(current_user() or {}))
            await _audit("add_sheet", puzzle_id=puzzle.id, hunt_uid=ctx["hunt"]["uid"])
            await cog.web_refresh_info(guild, hunt_obj, puzzle)
        except RuntimeError as exc:
            return jsonify({"error": _error_slug(exc)}), 400
        except (discord.RateLimited, discord.HTTPException) as exc:
            return _discord_error_response(exc)
        return _added_sheet(hunt_obj, sheet)


def _added_sheet(hunt_obj, sheet):
    return jsonify({
        "ok": True,
        "sheet": {"id": sheet.id, "name": sheet.puzzle_name, "page_id": sheet.google_page_id,
                  "url": additional_sheet_location(hunt_obj, sheet).url},
    })


@actions_bp.route("/puzzles/<int:puzzle_id>/sheets/<int:sheet_id>", methods=["DELETE"])
@login_required
async def remove_sheet(puzzle_id, sheet_id):
    """Remove an additional sheet (deletes the Google tab and the DB row)."""
    return await _take_sheet(puzzle_id, sheet_id, "remove_sheet")


@actions_bp.route("/puzzles/<int:puzzle_id>/sheets/<int:sheet_id>/unlink", methods=["POST"])
@login_required
async def unlink_sheet(puzzle_id, sheet_id):
    """Take an additional sheet off the list; its Google tab stays."""
    return await _take_sheet(puzzle_id, sheet_id, "unlink_sheet")


async def _take_sheet(puzzle_id, sheet_id, action):
    """Run *action* (the service method and audit name) on a puzzle's sheet."""
    ctx, hunt_obj, cog, guild, err = await _route_ctx(
        _visible_hunt_for_puzzle(puzzle_id), tier="organiser")
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None

    from bot.store import PuzzleJsonDb

    async with puzzle_lock(puzzle_id):
        puzzle = PuzzleJsonDb.get_by_attr(id=puzzle_id)
        if puzzle is None:
            return jsonify({"error": "puzzle_not_found"}), 404

        try:
            await getattr(cog.service, action)(hunt_obj, puzzle, sheet_id)
            await _audit(action, puzzle_id=puzzle.id, hunt_uid=ctx["hunt"]["uid"])
            await cog.web_refresh_info(guild, hunt_obj, puzzle)
        except RuntimeError as exc:
            if str(exc) == "matching_sheet":
                # The given answers' matching tab goes only with its puzzle.
                return jsonify({"error": "matching_sheet"}), 400
            return jsonify({"error": _error_slug(exc)}), 404
        except (discord.RateLimited, discord.HTTPException) as exc:
            return _discord_error_response(exc)
        return jsonify({"ok": True})


@actions_bp.route("/hunts/<uid>/sheets", methods=["POST"])
@login_required
async def add_hunt_sheet(uid):
    """Create a working sheet belonging to the HUNT rather than to a puzzle.

    Same permission bar as adding one to a puzzle (any authenticated user who can
    see the hunt, while it is unarchived) -- this is ordinary hunt work, not
    administration. The web equivalent of `!add_sheet` in a hunt channel.
    """
    ctx, hunt_obj, cog, _guild, err = await _route_ctx(_visible_hunt_by_uid(uid))
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None

    body = await request.get_json(silent=True) or {}
    name = (body.get("name") or "").strip()

    # The hunt-keyed sheet lock, not puzzle_lock: this write has no puzzle, and
    # it must serialise against a concurrent !add_sheet in the hunt channel,
    # which holds this same lock.
    async with hunt_sheet_lock(ctx["hunt"]["id"]):
        try:
            sheet = await cog.service.add_hunt_sheet(
                hunt_obj, name, added_by=_display_name(current_user() or {}))
            await _audit("add_hunt_sheet", hunt_uid=ctx["hunt"]["uid"])
        except RuntimeError as exc:
            return jsonify({"error": _error_slug(exc)}), 400
        except (discord.RateLimited, discord.HTTPException) as exc:
            return _discord_error_response(exc)
        return jsonify({
            "ok": True,
            "sheet": {"id": sheet.id, "name": sheet.puzzle_name,
                      "page_id": sheet.google_page_id,
                      "url": hunt_sheet_location(hunt_obj, sheet.google_page_id).url},
        })


@actions_bp.route("/hunts/<uid>/sheets/<int:sheet_id>", methods=["DELETE"])
@login_required
async def remove_hunt_sheet(uid, sheet_id):
    """Remove one of the hunt's own working sheets (Google tab and DB row)."""
    return await _take_hunt_sheet(uid, sheet_id, "remove_hunt_sheet")


@actions_bp.route("/hunts/<uid>/sheets/<int:sheet_id>/unlink", methods=["POST"])
@login_required
async def unlink_hunt_sheet(uid, sheet_id):
    """Take one of the hunt's own working sheets off the list; its tab stays."""
    return await _take_hunt_sheet(uid, sheet_id, "unlink_hunt_sheet")


async def _take_hunt_sheet(uid, sheet_id, action):
    """Run *action* (the service method and audit name) on a hunt's sheet."""
    ctx, hunt_obj, cog, guild, err = await _route_ctx(
        _visible_hunt_by_uid(uid), tier="organiser")
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None

    async with hunt_sheet_lock(ctx["hunt"]["id"]):
        try:
            # The service looks the id up among THIS hunt's sheets and raises
            # sheet_not_found otherwise, so a sheet id from another hunt cannot
            # be reached through this route.
            await getattr(cog.service, action)(hunt_obj, sheet_id)
            await _audit(action, hunt_uid=ctx["hunt"]["uid"])
        except RuntimeError as exc:
            return jsonify({"error": _error_slug(exc)}), 404
        except (discord.RateLimited, discord.HTTPException) as exc:
            return _discord_error_response(exc)
        return jsonify({"ok": True})


@actions_bp.route("/hunts/<uid>/unregistered-tabs", methods=["GET"])
@login_required
async def unregistered_tabs(uid):
    """The tabs of the hunt's shared spreadsheets that belong to nothing, with
    the puzzle each one's title names, if any. Reads every such spreadsheet, so
    the dashboard asks only on a click. The list half of `!register_sheet`."""
    ctx, hunt_obj, cog, guild, err = await _route_ctx(
        _visible_hunt_by_uid(uid), tier="organiser")
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None
    try:
        tabs, unread = await cog.service.find_unregistered_tabs(hunt_obj)
    except RuntimeError as exc:
        return jsonify({"error": _error_slug(exc)}), 503
    return jsonify({
        "tabs": [{"spreadsheet_id": t.spreadsheet_id, "page_id": t.page_id, "title": t.title,
                  "place": t.place, "url": t.url, "puzzle_id": t.puzzle_id} for t in tabs],
        "unread": unread,
    })


@actions_bp.route("/hunts/<uid>/unregistered-tabs", methods=["POST"])
@login_required
async def register_tab(uid):
    """Make one such tab a puzzle's sheet, or the hunt's own (`!register_sheet`).

    Body: {"spreadsheet_id", "page_id", "puzzle_id": id or null for the hunt}.
    One tab per request: the dashboard sends its list one after another and
    shows each result as it comes."""
    ctx, hunt_obj, cog, guild, err = await _route_ctx(
        _visible_hunt_by_uid(uid), tier="organiser")
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None
    body = await request.get_json(silent=True) or {}
    spreadsheet_id, page_id = body.get("spreadsheet_id"), str(body.get("page_id") or "")
    puzzle_id = body.get("puzzle_id")
    # A missing puzzle_id is a mistake, not "the hunt": that has to be said (null).
    if (not isinstance(spreadsheet_id, str) or not page_id.isdecimal() or "puzzle_id" not in body
            or not (puzzle_id is None or type(puzzle_id) is int)):
        return jsonify({"error": "bad_request"}), 400
    try:
        done = await sheet_ops.register_tab(
            cog.service, guild, hunt_obj, puzzle_id, spreadsheet_id, page_id,
            added_by=_display_name(current_user() or {}))
    except RuntimeError as exc:
        return jsonify({"error": _error_slug(exc)}), 409
    await _audit("register_tab", puzzle_id=puzzle_id, hunt_uid=ctx["hunt"]["uid"])
    return jsonify({
        "ok": True, "moved": done.moved, "original_left": done.original_left,
        "sheet": {"id": done.sheet.id, "name": done.sheet.puzzle_name, "url": done.url},
    })


@actions_bp.route("/puzzles/<int:puzzle_id>/solve", methods=["POST"])
@login_required
async def solve_puzzle(puzzle_id):
    """Mark a puzzle solved / partially solved / change or add solution via the bot.

    Body: {"solution": "...", "mode": "full"|"partial"|"change"|"add",
    "allow_short": bool, "backsolved": bool}.  A full solve below a declared answer count is a 409
    answers_short unless allow_short is set.  Default mode is "full".  mark-complete = frontend sends
    mode:"full", solution:"✅" (no new mode needed).  backsolved (mirrors !backsolve) records a
    full solve with the backsolved status; it means nothing to the other modes.
    """
    ctx, hunt_obj, cog, guild, err = await _route_ctx(_visible_hunt_for_puzzle(puzzle_id))
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None

    body = await request.get_json(silent=True) or {}
    solution = body.get("solution") or ""
    mode = body.get("mode") or "full"
    if not isinstance(mode, str):
        return jsonify({"error": "bad_mode"}), 400
    if not isinstance(solution, str):
        return jsonify({"error": "bad_request"}), 400
    solution = solution.strip()
    mode = mode.strip().lower()
    if mode not in ("full", "partial", "change", "add"):
        return jsonify({"error": "bad_mode"}), 400

    from bot.store import PuzzleJsonDb

    async with puzzle_lock(puzzle_id):
        puzzle = PuzzleJsonDb.get_by_attr(id=puzzle_id)
        if puzzle is None:
            return jsonify({"error": "puzzle_not_found"}), 404

        # State invariants (mirrors !solve/!partial/!change_solution/!add_solution):
        # full/partial refuse an already-solved puzzle (the seam would reopen it);
        # change on an unsolved puzzle with no answers yet falls back to the
        # solve path. add on an unsolved puzzle adds an answer (and solves at
        # the count) -- no partial fallback.
        if mode in ("full", "partial") and puzzle.solved:
            return jsonify({"error": "already_solved"}), 400
        if mode == "change" and not puzzle.solved and answer_count(puzzle) == 0:
            mode = "full"
        # A change only ever replaces, and only a one-answer puzzle's answer
        # (solved or not); with several, the dashboard edits one by id instead.
        if mode == "change" and answer_count(puzzle) > 1:
            return jsonify({"error": "change_needs_one"}), 400

        # Empty-solution guards (mirrors cog's guards per mode).
        if mode == "full" and not solution and not puzzle.solution:
            return jsonify({"error": "empty_solution"}), 400
        if mode in ("partial", "change", "add") and not solution:
            return jsonify({"error": "empty_solution"}), 400

        warning = None
        was_solved = bool(puzzle.solved)
        expected_before, declared_before = puzzle.expected_answers, is_declared(puzzle)
        user = current_user() or {}
        by = _display_name(user)
        try:
            if mode == "full":
                await cog.service.solve(guild, hunt_obj, puzzle, solution, solved_by=by,
                                        allow_short=bool(body.get("allow_short")),
                                        backsolved=bool(body.get("backsolved")),
                                        solver_id=user.get("id"))
            elif mode == "partial":
                await cog.service.add_partial(guild, hunt_obj, puzzle, solution, by=by)
            elif mode == "change":
                await cog.service.change_solution(guild, hunt_obj, puzzle, solution, by=by)
            else:  # add
                await cog.service.add_solution(guild, hunt_obj, puzzle, solution, by=by)
        except AnswerCountShort as exc:
            # Raised before any write, so there is nothing to present or audit.
            return jsonify({"error": "answers_short", "have": exc.have,
                            "expected": exc.expected}), 409
        except AnswerTooLong:
            # Also raised before any write (the seam's length guard).
            return jsonify({"error": "answer_too_long", "max": MAX_ANSWER_LENGTH}), 400
        except SheetRefreshError as exc:
            warning = str(exc)
        except HttpError:
            logger.exception("web solve: sheet update failed for puzzle %s", puzzle.id)
            warning = "A sheet update failed; the change is saved. Use Rebuild to retry."
        except (discord.RateLimited, discord.HTTPException) as exc:
            return _discord_error_response(exc)

        # Present by where the write left the puzzle, as the bang edge does:
        # embed, channel move, the puzzle's pin and a mini's minimeta pin.
        from bot.core.notifier import count_lowered_note
        await cog.service.notifier.answer_written(
            guild, hunt_obj, puzzle, was_solved=was_solved, mode=mode, origin="dashboard",
            note=count_lowered_note(puzzle, expected_before, declared_before)
            if mode == "full" else None)

        await _audit(
            f"solve_{mode}",
            puzzle_id=puzzle.id,
            hunt_uid=ctx["hunt"]["uid"],
            detail=puzzle.solution,
        )
        resp = {"ok": True, "solution": puzzle.solution, "solved": bool(puzzle.solved)}
        if mode == "full" and puzzle.solved and not was_solved:
            # The line the solve was announced with: the solver's own toast ends
            # with it. Everyone else's dashboard gets it on the board push, which
            # names the solver so this one does not show it twice.
            from bot.core.notifier import solve_line
            resp["line"] = solve_line(puzzle)
        if warning:
            resp["warning"] = warning
        return jsonify(resp)


async def _answer_write_route(puzzle_id, audit_name, mode, write, errors=(), precheck=None):
    """Shared body of the per-answer routes: ctx, lock, the service call, then
    present / refresh / audit exactly as solve_puzzle does. `write(cog, guild,
    hunt_obj, puzzle)` performs the service call; `errors` maps exception types
    it may raise to (slug, status) JSON errors, raised before any commit.
    `precheck(puzzle)`, run inside the lock before the write, may return a
    response to send instead, with nothing written."""
    ctx, hunt_obj, cog, guild, err = await _route_ctx(_visible_hunt_for_puzzle(puzzle_id))
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None

    from bot.store import PuzzleJsonDb

    async with puzzle_lock(puzzle_id):
        puzzle = PuzzleJsonDb.get_by_attr(id=puzzle_id)
        if puzzle is None:
            return jsonify({"error": "puzzle_not_found"}), 404
        if precheck is not None:
            early = precheck(puzzle)
            if early is not None:
                return early

        was_solved = bool(puzzle.solved)
        warning = None
        try:
            await write(cog, guild, hunt_obj, puzzle)
        except SheetRefreshError as exc:
            warning = str(exc)
        except HttpError:
            logger.exception("web %s: sheet update failed for puzzle %s", audit_name, puzzle.id)
            warning = "A sheet update failed; the change is saved. Use Rebuild to retry."
        except (discord.RateLimited, discord.HTTPException) as exc:
            return _discord_error_response(exc)
        except tuple(t for t, _ in errors) as exc:
            slug, status = next(v for t, v in errors if isinstance(exc, t))
            return jsonify({"error": slug}), status

        await cog.service.notifier.answer_written(
            guild, hunt_obj, puzzle, was_solved=was_solved, mode=mode, origin="dashboard")
        await _audit(audit_name, puzzle_id=puzzle.id, hunt_uid=ctx["hunt"]["uid"],
                     detail=puzzle.solution)
        resp = {"ok": True, "solution": puzzle.solution, "solved": bool(puzzle.solved)}
        if warning:
            resp["warning"] = warning
        return jsonify(resp)


@actions_bp.route("/puzzles/<int:puzzle_id>/answers/expected", methods=["POST"])
@login_required
async def set_expected_answers(puzzle_id):
    """Set how many answers the puzzle expects (mirrors !answers N).

    Body: {"count": 1..50, "guess": bool}.  guess=true records the count as a
    guess ("?"); meeting a declared count solves, raising it reopens."""
    body = await request.get_json(silent=True) or {}
    count = body.get("count")
    if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= 50:
        return jsonify({"error": "bad_count"}), 400
    confirmed = not bool(body.get("guess"))
    by = _display_name(current_user() or {})

    async def write(cog, guild, hunt_obj, puzzle):
        await cog.service.set_expected_answers(
            guild, hunt_obj, puzzle, count, confirmed=confirmed, by=by)

    return await _answer_write_route(
        puzzle_id, "answers_expected", "answers", write,
        errors=((ValueError, ("bad_count", 400)),))


@actions_bp.route("/puzzles/<int:puzzle_id>/answers/<int:answer_id>", methods=["PATCH"])
@login_required
async def edit_puzzle_answer(puzzle_id, answer_id):
    """Replace one answer's text by id. Body: {"answer": "..."}."""
    body = await request.get_json(silent=True) or {}
    text = body.get("answer")
    text = text.strip() if isinstance(text, str) else ""
    if not text:
        return jsonify({"error": "bad_answer"}), 400

    async def write(cog, guild, hunt_obj, puzzle):
        await cog.service.edit_answer(guild, hunt_obj, puzzle, answer_id, text)

    return await _answer_write_route(
        puzzle_id, "answer_edit", "change", write,
        errors=((LookupError, ("answer_not_found", 404)),
                (AnswerTooLong, ("answer_too_long", 400)),
                (ValueError, ("bad_answer", 400))))


@actions_bp.route("/puzzles/<int:puzzle_id>/answers/<int:answer_id>", methods=["DELETE"])
@login_required
async def remove_puzzle_answer(puzzle_id, answer_id):
    """Remove one answer by id. The count never changes, so removing from a
    solved puzzle reopens it (the response's "solved" says which).

    A take-back that would reopen a solved puzzle needs `confirm_reopen` (JSON
    body {"confirm_reopen": true} or ?confirm_reopen=1); without it the answer
    is 409 {"error": "would_reopen", "answer", "have", "expected"} and nothing
    is written. An unknown answer id skips the check and 404s as before."""
    body = await request.get_json(silent=True)
    confirmed = ((isinstance(body, dict) and body.get("confirm_reopen") is True)
                 or request.args.get("confirm_reopen", "").lower() in ("1", "true"))

    def precheck(puzzle):
        if confirmed or not would_reopen_on_remove(puzzle):
            return None
        text = next((a.answer for a in (puzzle.answers or []) if a.id == answer_id), None)
        if text is None:
            return None
        have = answer_count(puzzle) - 1
        return jsonify({"error": "would_reopen", "answer": text,
                        "have": have, "expected": puzzle.expected_answers}), 409

    async def write(cog, guild, hunt_obj, puzzle):
        await cog.service.remove_answer(guild, hunt_obj, puzzle, answer_id)

    return await _answer_write_route(
        puzzle_id, "answer_remove", "removed", write,
        errors=((LookupError, ("answer_not_found", 404)),), precheck=precheck)


def _audit_detail(text):
    """*text* cut to fit audit_log.detail (VARCHAR(255)), ending in an ellipsis if cut."""
    return text if len(text) <= 255 else text[:254] + "\u2026"


def _given_payload(puzzle, placed_on):
    """The puzzle's given answers in the board payload's item shape, in position order.
    *placed_on* is {answer id: mini puzzle ids} (service.given_placed_on)."""
    rows = sorted(puzzle.given_answers or [], key=lambda a: (a.position, a.id))
    return [{"id": a.id, "answer": a.answer, "position": a.position,
             "feeds_nothing": bool(a.feeds_nothing),
             "placed_on": list(placed_on.get(a.id, []))} for a in rows]


def _given_minis_payload(parent_id, minis):
    """[{"id", "given_expected", "given_expected_confirmed"}] for *minis*, read from
    their hidden groups (null and true for a mini with none). Mini ids only."""
    from bot.store import TagGroupJsonDb

    groups = TagGroupJsonDb.get_given_groups(parent_id) if minis else {}
    out = []
    for m in minis:
        g = groups.get(m.id)
        out.append({"id": m.id,
                    "given_expected": g.expected_feeding_answers if g else None,
                    "given_expected_confirmed": bool(g.expected_feeding_answers_confirmed)
                    if g else True})
    return out


def _given_state(cog, puzzle):
    """The placement routes' response: the given answers with where each is placed,
    and each mini's expected count."""
    return {"given_answers": _given_payload(puzzle, cog.service.given_placed_on(puzzle)),
            "minis": _given_minis_payload(puzzle.id, cog.service.get_minis(puzzle.id))}


async def _given_route(puzzle_id, audit_name, body_fn, *, with_minis=False):
    """Shared body of the given-answer routes: ctx, lock, load, audit. `body_fn(cog,
    hunt_obj, puzzle)` returns (response, detail) or (response, None) when nothing
    was written; it runs inside the puzzle lock on the freshly loaded puzzle. Nothing
    here touches the puzzle's own answers, its solved state, the sheet or Discord."""
    ctx, hunt_obj, cog, guild, err = await _route_ctx(_visible_hunt_for_puzzle(puzzle_id))
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None

    from bot.store import PuzzleJsonDb

    # with_minis: the puzzle's lock and every mini's, in one acquisition.
    async with (puzzles_lock(with_minis_lock_ids(puzzle_id)) if with_minis
                else puzzle_lock(puzzle_id)):
        puzzle = PuzzleJsonDb.get_by_attr(id=puzzle_id)
        if puzzle is None:
            return jsonify({"error": "puzzle_not_found"}), 404
        if puzzle.mini_of:
            return jsonify({"error": "given_on_mini"}), 400
        try:
            response, detail = await body_fn(cog, hunt_obj, puzzle)
        except GivenOnMini:
            return jsonify({"error": "given_on_mini"}), 400
        except LookupError:
            return jsonify({"error": "given_not_found"}), 404
        if detail is not None:
            await _audit(audit_name, puzzle_id=puzzle.id, hunt_uid=ctx["hunt"]["uid"],
                         detail=detail)
        return response


@actions_bp.route("/puzzles/<int:puzzle_id>/given", methods=["POST"])
@login_required
async def add_given(puzzle_id):
    """Add given answers from a paste. Body: {"text": "...", "duplicates":
    "ask" | "all" | "skip"} (default ask: duplicates are a 409 and nothing is
    written; all adds every item typed; skip drops the duplicates)."""
    body = await request.get_json(silent=True) or {}
    text = body.get("text")
    mode = body.get("duplicates", "ask")
    if mode not in ("ask", "all", "skip"):
        return jsonify({"error": "bad_given"}), 400
    try:
        parsed = parse_given(text) if isinstance(text, str) else []
    except GivenTooLong as exc:
        return jsonify({"error": "answer_too_long", "max": MAX_ANSWER_LENGTH,
                        "item": f"{exc.item[:20]}\u2026"}), 400
    except TooManyGiven:
        return jsonify({"error": "too_many_given", "max": MAX_GIVEN_PER_PASTE}), 400
    if not parsed:
        return jsonify({"error": "bad_given"}), 400
    by = _display_name(current_user() or {})

    async def run(cog, hunt_obj, puzzle):
        current = [a.answer for a in puzzle.given_answers or []]
        items = parsed
        if mode == "ask":
            repeats = duplicates(current, parsed)
            if repeats:
                return (jsonify({"error": "given_duplicates", "duplicates": repeats}), 409), None
        elif mode == "skip":
            items = without_duplicates(current, parsed)
            if not items:
                return jsonify({"added": 0, "given_answers": _given_payload(puzzle, cog.service.given_placed_on(puzzle))}), None
        added = await cog.service.add_given_answers(hunt_obj, puzzle, items, by=by)
        return (jsonify({"added": len(added),
                         "given_answers": _given_payload(
                             puzzle, cog.service.given_placed_on(puzzle))}),
                _audit_detail(f"{len(items)}: " + ", ".join(items)))

    return await _given_route(puzzle_id, "given_add", run)


@actions_bp.route("/puzzles/<int:puzzle_id>/given/<int:answer_id>", methods=["PATCH"])
@login_required
async def edit_given(puzzle_id, answer_id):
    """Replace one given answer's text. Body: {"answer": "...", "confirm_duplicate": bool}.
    New text matching ANOTHER given answer is a 409 unless confirm_duplicate is true."""
    body = await request.get_json(silent=True) or {}
    text = body.get("answer")
    if not isinstance(text, str):
        return jsonify({"error": "bad_answer"}), 400
    try:
        new = normalize_answer(text)
    except AnswerTooLong:
        return jsonify({"error": "answer_too_long", "max": MAX_ANSWER_LENGTH}), 400
    if not new:
        return jsonify({"error": "bad_answer"}), 400
    confirmed = body.get("confirm_duplicate") is True

    async def run(cog, hunt_obj, puzzle):
        others = [a.answer for a in puzzle.given_answers or [] if a.id != answer_id]
        if not confirmed and given_key(new) in {given_key(t) for t in others}:
            return (jsonify({"error": "given_duplicate"}), 409), None
        try:
            await cog.service.edit_given_answer(hunt_obj, puzzle, answer_id, new)
        except AnswerTooLong:
            return (jsonify({"error": "answer_too_long", "max": MAX_ANSWER_LENGTH}), 400), None
        except GivenOnMini:
            raise
        except ValueError:
            return (jsonify({"error": "bad_answer"}), 400), None
        return (jsonify({"given_answers": _given_payload(
            puzzle, cog.service.given_placed_on(puzzle))}), _audit_detail(new))

    return await _given_route(puzzle_id, "given_edit", run)


@actions_bp.route("/puzzles/<int:puzzle_id>/given/<int:answer_id>", methods=["DELETE"])
@login_required
async def remove_given(puzzle_id, answer_id):
    """Remove one given answer by id."""
    async def run(cog, hunt_obj, puzzle):
        removed = await cog.service.remove_given_answer(hunt_obj, puzzle, answer_id)
        return (jsonify({"given_answers": _given_payload(
            puzzle, cog.service.given_placed_on(puzzle))}), _audit_detail(removed))

    return await _given_route(puzzle_id, "given_remove", run)


def _given_text(puzzle, answer_id):
    """The text of *puzzle*'s given answer *answer_id*, for the audit line."""
    return next((a.answer for a in puzzle.given_answers or [] if a.id == answer_id),
                str(answer_id))


@actions_bp.route("/puzzles/<int:puzzle_id>/given/<int:answer_id>/placement",
                  methods=["POST"])
@login_required
async def place_given(puzzle_id, answer_id):
    """Place / unplace one given answer on a mini of the puzzle. Ungated, like retag.

    Body: {"mini_id": int, "mode": "add"|"only"|"remove"|"clear"}; "clear" takes
    the answer off every mini and needs no mini_id."""
    body = await request.get_json(silent=True) or {}
    mode = body.get("mode")
    if mode not in ("add", "only", "remove", "clear"):
        return jsonify({"error": "bad_mode"}), 400
    mini_id = body.get("mini_id")
    if mode != "clear" and (isinstance(mini_id, bool) or not isinstance(mini_id, int)):
        return jsonify({"error": "bad_mini"}), 400

    async def run(cog, hunt_obj, puzzle):
        # The service trusts the objects it is handed: the minis are read here,
        # inside the lock, never before it.
        mini = None
        if mode != "clear":
            mini = next((m for m in cog.service.get_minis(puzzle.id) if m.id == mini_id), None)
            if mini is None:
                return (jsonify({"error": "bad_mini"}), 400), None
        text = _given_text(puzzle, answer_id)
        changed = True
        try:
            if mode == "add":
                changed = await cog.service.place_given_answer(
                    hunt_obj, puzzle, mini, answer_id, only=False)
            elif mode == "only":
                changed = await cog.service.place_given_answer(
                    hunt_obj, puzzle, mini, answer_id, only=True)
            elif mode == "remove":
                await cog.service.unplace_given_answer(hunt_obj, puzzle, mini, answer_id)
            else:
                await cog.service.clear_given_placements(hunt_obj, puzzle, answer_id)
        except GivenOnMini:
            raise
        except ValueError as exc:
            slug = "not_placed" if str(exc) == "not placed" else "bad_mini"
            return (jsonify({"error": slug}), 400), None
        detail = f"{mode} {text}" + (f" -> {mini.name}" if mini is not None else "")
        return (jsonify(_given_state(cog, puzzle)),
                _audit_detail(detail) if changed else None)

    return await _given_route(puzzle_id, "given_placement", run, with_minis=True)


@actions_bp.route("/puzzles/<int:puzzle_id>/given/<int:answer_id>/feeds_nothing",
                  methods=["POST"])
@login_required
async def set_given_feeds_nothing(puzzle_id, answer_id):
    """Feeds nothing on/off for one given answer (placing it elsewhere is cleared).
    Body: {"on": bool}."""
    body = await request.get_json(silent=True) or {}
    on = body.get("on")
    if not isinstance(on, bool):
        return jsonify({"error": "bad_request"}), 400

    async def run(cog, hunt_obj, puzzle):
        text = _given_text(puzzle, answer_id)
        await cog.service.set_given_feeds_nothing(hunt_obj, puzzle, answer_id, on)
        return (jsonify(_given_state(cog, puzzle)),
                _audit_detail(f"{'on' if on else 'off'} {text}"))

    return await _given_route(puzzle_id, "given_feeds_nothing", run, with_minis=True)


@actions_bp.route("/puzzles/<int:mini_id>/given_expected", methods=["POST"])
@login_required
async def set_given_expected(mini_id):
    """How many of its parent's given answers a mini expects. Body: {"count":
    1..200 | null, "guess": bool}; null clears, guess true means not confirmed."""
    body = await request.get_json(silent=True) or {}
    if "count" not in body:
        return jsonify({"error": "bad_count", "max": 200}), 400
    count = body["count"]
    if count is not None and (isinstance(count, bool) or not isinstance(count, int)
                              or not 1 <= count <= 200):
        return jsonify({"error": "bad_count", "max": 200}), 400
    confirmed = body.get("guess") is not True

    ctx, hunt_obj, cog, guild, err = await _route_ctx(_visible_hunt_for_puzzle(mini_id))
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None

    from bot.store import PuzzleJsonDb, TagGroupJsonDb

    async with puzzle_lock(mini_id):
        mini = PuzzleJsonDb.get_by_attr(id=mini_id)
        if mini is None:
            return jsonify({"error": "puzzle_not_found"}), 404
        if not mini.mini_of:
            return jsonify({"error": "not_a_mini"}), 400
        try:
            await cog.service.set_given_expected(hunt_obj, mini, count, confirmed=confirmed)
        except ValueError as exc:
            slug = {"not a mini": "not_a_mini", "no given answers": "no_given_answers"
                    }.get(str(exc), "bad_count")
            return jsonify({"error": slug, **({"max": 200} if slug == "bad_count" else {})}), 400
        shown = "cleared" if count is None else f"{count}" + ("" if confirmed else "?")
        await _audit("given_expected", puzzle_id=mini.id, hunt_uid=ctx["hunt"]["uid"],
                     detail=_audit_detail(f"{mini.name}: {shown}"))
        group = TagGroupJsonDb.get_minimeta_group(mini.id)
        return jsonify({
            "given_expected": group.expected_feeding_answers if group else None,
            "given_expected_confirmed": bool(group.expected_feeding_answers_confirmed)
            if group else True})


@actions_bp.route("/puzzles/<int:puzzle_id>/given_matching/rebuild", methods=["POST"])
@login_required
async def rebuild_given_matching(puzzle_id):
    """Rebuild one puzzle's matching tab (the dashboard's `!rebuild_matching` in the
    puzzle's channel). Organiser-only. Takes NO puzzle lock, on purpose: the refresh
    holds a roll-up lock and takes the puzzle's own inside it (bot/core/locks.py).
    Problems the refresh reports are not an error: 200 with them listed."""
    ctx, hunt_obj, cog, _guild, err = await _route_ctx(
        _visible_hunt_for_puzzle(puzzle_id), tier="organiser")
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None

    from bot.store import PuzzleJsonDb

    puzzle = PuzzleJsonDb.get_by_attr(id=puzzle_id)
    if puzzle is None:
        return jsonify({"error": "puzzle_not_found"}), 404
    if puzzle.mini_of or not (puzzle.given_answers
                              or any(sh.given_matching for sh in puzzle.additional_sheets)):
        return jsonify({"error": "no_given_answers"}), 400
    try:
        problems = await cog.service.refresh_given_matching_tab(
            hunt_obj, puzzle, rewrite_header_rows=True)
    except Exception:
        # As rebuild_rollup: a 200 with ok false, so the SPA toasts and can retry.
        logger.exception("rebuild_given_matching failed for puzzle %s", puzzle_id)
        return jsonify({"ok": False, "error": "internal_error"})
    await _audit("given_matching_rebuild", puzzle_id=puzzle.id, hunt_uid=ctx["hunt"]["uid"],
                 detail=_audit_detail(f"{puzzle.name}: "
                                      + (f"{len(problems)} problem{'' if len(problems) == 1 else 's'}"
                                         if problems else "ok")))
    return jsonify({"ok": True, "problems": list(problems)})


class _PlacementError(Exception):
    """A service ValueError mapped to the 400 error slug it should surface as."""

    def __init__(self, slug):
        super().__init__(slug)
        self.slug = slug


async def _placement_write_route(puzzle_id, audit_name, detail, write, errors):
    """Shared body of the placement / feeds-nothing routes. `write(cog, guild,
    hunt_obj, puzzle)` does the service call(s); `errors` maps exception types
    it may raise before any commit to (slug, status). A sheet refresh failure
    after the commit becomes a non-fatal `warning`."""
    ctx, hunt_obj, cog, guild, err = await _route_ctx(_visible_hunt_for_puzzle(puzzle_id))
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None

    from bot.store import PuzzleJsonDb

    async with puzzle_lock(puzzle_id):
        puzzle = PuzzleJsonDb.get_by_attr(id=puzzle_id)
        if puzzle is None:
            return jsonify({"error": "puzzle_not_found"}), 404
        warning = None
        try:
            await write(cog, guild, hunt_obj, puzzle)
        except SheetRefreshError as exc:
            warning = str(exc)
        except HttpError:
            logger.exception("web %s: sheet refresh failed for puzzle %s",
                             audit_name, puzzle.id)
            warning = "A sheet refresh failed; the change is saved. Use Rebuild to retry."
        except (discord.RateLimited, discord.HTTPException) as exc:
            return _discord_error_response(exc)
        except _PlacementError as exc:
            return jsonify({"error": exc.slug}), 400
        except tuple(t for t, _ in errors) as exc:
            slug, status = next(v for t, v in errors if isinstance(exc, t))
            return jsonify({"error": slug}), status

        await _audit(audit_name, puzzle_id=puzzle.id, hunt_uid=ctx["hunt"]["uid"],
                     detail=detail)
        resp: dict[str, Any] = {"ok": True}
        if warning:
            resp["warning"] = warning
        return jsonify(resp)


@actions_bp.route("/puzzles/<int:puzzle_id>/answers/<int:answer_id>/placement",
                  methods=["POST"])
@login_required
async def place_puzzle_answer(puzzle_id, answer_id):
    """Place / unplace one answer on a meta. Ungated, like retag.

    Body: {"group_code": str, "mode": "add"|"only"|"remove"|"clear"}. "clear"
    (no group_code) takes the answer off every effective placement."""
    body = await request.get_json(silent=True) or {}
    mode = body.get("mode")
    if mode not in ("add", "only", "remove", "clear"):
        return jsonify({"error": "bad_mode"}), 400
    group_code = body.get("group_code")
    group_code = group_code.strip() if isinstance(group_code, str) else ""

    from bot.store import TagGroupJsonDb
    from bot.core.placements import effective_placements

    group = None
    if mode != "clear":
        group = TagGroupJsonDb.get_by_attr(group_code=group_code) if group_code else None
        ctx, _h, _c, _g, err = await _route_ctx(
            _visible_hunt_for_puzzle(puzzle_id), need_cog=False)
        if err:
            return err
        assert ctx is not None
        if group is None or group.hunt_id != ctx["hunt"]["id"]:
            return jsonify({"error": "bad_group_code"}), 400

    async def write(cog, guild, hunt_obj, puzzle):
        if mode == "add":
            await cog.service.place_answer(puzzle, group, answer_id, only=False, guild=guild)
        elif mode == "only":
            await cog.service.place_answer(puzzle, group, answer_id, only=True, guild=guild)
        elif mode == "remove":
            await cog.service.unplace_answer(puzzle, group, answer_id, guild=guild)
        else:
            row = next((a for a in puzzle.answers or [] if a.id == answer_id), None)
            if row is None:
                raise LookupError(f"no answer with id {answer_id}")
            # Each unplace commits before its sheet refresh, so one refresh
            # failure must not abort the rest: collect and warn once.
            failed: list[int] = []
            for gid in effective_placements(row, cog.service._eligible(puzzle)):
                g = TagGroupJsonDb.get_by_attr(id=gid)
                if g is not None:
                    try:
                        # Unassigned at the end, so every tag stays: no
                        # untag between the steps.
                        await cog.service.unplace_answer(puzzle, g, answer_id, guild=guild,
                                                         untag_unused=False)
                    except SheetRefreshError as exc:
                        failed.extend(exc.failed_group_ids)
            if failed:
                raise SheetRefreshError(failed_group_ids=sorted(set(failed)))

    async def guarded(cog, guild, hunt_obj, puzzle):
        try:
            await write(cog, guild, hunt_obj, puzzle)
        except ValueError as exc:
            slug = {"no target": "no_target", "mini": "mini_answer",
                    "not placed": "not_placed"}.get(str(exc), "bad_request")
            raise _PlacementError(slug) from exc

    return await _placement_write_route(
        puzzle_id, "answer_placement", f"{mode}:{group_code}:{answer_id}", guarded,
        errors=((LookupError, ("answer_not_found", 404)),))


@actions_bp.route("/puzzles/<int:puzzle_id>/feeds_nothing", methods=["POST"])
@login_required
async def set_puzzle_feeds_nothing(puzzle_id):
    """Feeds nothing on/off for one answer or the whole puzzle. Ungated.

    Body: {"on": bool, "answer_id": int | null}."""
    body = await request.get_json(silent=True) or {}
    on = body.get("on")
    answer_id = body.get("answer_id")
    if not isinstance(on, bool) or (
            answer_id is not None
            and (isinstance(answer_id, bool) or not isinstance(answer_id, int))):
        return jsonify({"error": "bad_request"}), 400

    async def write(cog, guild, hunt_obj, puzzle):
        try:
            await cog.service.set_feeds_nothing(puzzle, answer_id, on, guild=guild)
        except ValueError as exc:
            raise _PlacementError("cannot_on_meta") from exc

    return await _placement_write_route(
        puzzle_id, "feeds_nothing", f"{'on' if on else 'off'}:{answer_id}", write,
        errors=((LookupError, ("answer_not_found", 404)),))


# --- Link a puzzle (any member of the hunt's guild) ------------------------

_SHARE_TASKS: set = set()   # strong refs so a background share isn't garbage-collected
# Note announcements still posting to Discord (held so they are not collected mid-flight).
_NOTE_TASKS: set = set()
_PIN_TASKS: set = set()


async def _share_link_in_background(cog, puzzle, user):
    """Share a hand-set URL with the other teams, auditing each copy as *user*
    (captured before spawning: the request context is gone by now). Never raises."""
    try:
        for sibling_hunt, sibling in await cog.service.share_url_with_teams(puzzle):
            await _audit_as(user, "link_shared", puzzle_id=sibling.id,
                            hunt_uid=sibling_hunt.uid, detail=f"from puzzle {puzzle.id}")
    except Exception:
        logger.exception("background URL share failed for puzzle %s", puzzle.id)


async def _unlink_puzzle(puzzle_id, expected, ctx, hunt_obj, cog, guild):
    """Remove the puzzle's link (the picker's "This isn't its page"): the page then
    matches by key alone. *expected* is the link the picker listed; a link changed
    since is left alone. Blank, as an unset link is stored, and never shared: other
    teams' links are only ever filled."""
    from bot.store import PuzzleJsonDb

    async with puzzle_lock(puzzle_id):
        puzzle = PuzzleJsonDb.get_by_attr(id=puzzle_id)
        if puzzle is None:
            return jsonify({"error": "puzzle_not_found"}), 404
        current = (puzzle.url or "").strip()
        if not current:
            return jsonify({"ok": True})
        if page_url_key(current) != page_url_key(expected):
            return jsonify({"error": "url_changed", "current_url": current}), 409
        sheet_ok = await cog.service.set_puzzle_url(guild, hunt_obj, puzzle, "")
        await _audit("link_cleared", puzzle_id=puzzle.id, hunt_uid=ctx["hunt"]["uid"],
                     detail="unlinked")
        await cog.web_refresh_info(guild, hunt_obj, puzzle)
    return jsonify({"ok": True} if sheet_ok is not False else {"ok": True, "sheet_updated": False})


@actions_bp.route("/puzzles/<int:puzzle_id>/link", methods=["POST"])
@login_required
async def set_puzzle_link(puzzle_id):
    """Set the puzzle link URL, via the bot (mirrors !link). No role gate."""
    ctx, hunt_obj, cog, guild, err = await _route_ctx(_visible_hunt_for_puzzle(puzzle_id))
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None

    body = await request.get_json(silent=True) or {}
    url = (body.get("url") or "").strip()
    # The extension sends the URL its picker listed; only a string counts as present.
    raw_expected = body.get("expected_url")
    expected = raw_expected.strip() if isinstance(raw_expected, str) else None
    if "unlink" in body:
        if body["unlink"] is not True or not expected:
            return jsonify({"error": "bad_request"}), 400
        return await _unlink_puzzle(puzzle_id, expected, ctx, hunt_obj, cog, guild)
    # A move: the page is exactly other puzzles' link, and the solver confirmed
    # clearing it there. Checked against the stored rows inside all the locks.
    raw_clear = body.get("clear_puzzle_ids")
    clear_ids: list[int] = []
    if raw_clear is not None:
        if (not isinstance(raw_clear, list) or not raw_clear
                or any(isinstance(i, bool) or not isinstance(i, int) for i in raw_clear)):
            return jsonify({"error": "bad_request"}), 400
        if body.get("confirm_move") is not True:
            return jsonify({"error": "move_not_confirmed"}), 409
        clear_ids = list(dict.fromkeys(raw_clear))

    from bot.store import PuzzleJsonDb

    lock = puzzles_lock([puzzle_id, *clear_ids]) if clear_ids else puzzle_lock(puzzle_id)
    async with lock:
        puzzle = PuzzleJsonDb.get_by_attr(id=puzzle_id)
        if puzzle is None:
            return jsonify({"error": "puzzle_not_found"}), 404

        already = False
        if expected is not None:
            current = puzzle.url or ""
            already = current.strip() == url
            if not already and current.strip() != expected:
                return jsonify({"error": "url_changed", "current_url": current}), 409

        # Each holder must still hold this page by the extension's own exact match.
        # The refusal echoes the id it was sent and nothing about that puzzle: ids are
        # global, so it may be in a hunt (on any server) this caller cannot see.
        page_key = page_url_key(url)
        others = []
        for clear_id in clear_ids:
            other = PuzzleJsonDb.get_by_attr(id=clear_id)
            other_url = (other.url or "") if other is not None else ""
            if (other is None or other.id == puzzle.id or other.hunt_id != puzzle.hunt_id
                    or not page_key or page_url_key(other_url) != page_key):
                return jsonify({"error": "move_changed", "puzzle_id": clear_id}), 409
            others.append(other)

        if already:
            # Already stored: no audit/share, but re-push the sheet cell, which
            # an earlier failed write may have left stale.
            sheet_ok = await cog.service.push_puzzle_url_to_sheet(hunt_obj, puzzle)
        else:
            sheet_ok = await cog.service.set_puzzle_url(guild, hunt_obj, puzzle, url)
            await _audit("link", puzzle_id=puzzle.id, hunt_uid=ctx["hunt"]["uid"])
            await cog.web_refresh_info(guild, hunt_obj, puzzle)

        for other in others:
            # Blank, as an unset link is stored. Not shared: other teams' links are
            # only ever filled, never removed. A failed sheet write there is reported
            # with the destination's: the links are stored, a sheet cell is stale.
            if await cog.service.set_puzzle_url(guild, hunt_obj, other, "") is False:
                sheet_ok = False
            await _audit("link_cleared", puzzle_id=other.id, hunt_uid=ctx["hunt"]["uid"],
                         detail=f"moved to puzzle {puzzle.id}")
            await cog.web_refresh_info(guild, hunt_obj, other)

    if already:
        return jsonify({"ok": True} if sheet_ok is not False else {"ok": True, "sheet_updated": False})

    # Outside the lock: sharing takes each sibling's own lock, one at a time.
    # In the background: other teams' Sheets/Discord work must not delay this reply.
    user = current_user() or {}
    task = asyncio.create_task(_share_link_in_background(cog, puzzle, user))
    _SHARE_TASKS.add(task)
    task.add_done_callback(_SHARE_TASKS.discard)

    # The link IS stored; only the sheet cell is stale when its write failed.
    return jsonify({"ok": True} if sheet_ok is not False else {"ok": True, "sheet_updated": False})


# --- Link a group (any member of the hunt's guild) --------------------------

_GROUP_LINK_STATUS = {"round_not_found": 404, "bad_url": 400}   # the rest are 409


def _group_link_refusal(outcome):
    """The (response, status) for a refused group_link write. A group named in a
    move is echoed by the id sent and nothing else: ids are global, so it may be
    in a hunt this caller cannot see. page_taken only ever names this hunt's."""
    body: dict[str, Any] = {"error": outcome.error}
    if outcome.error == "url_changed":
        body["current_url"] = outcome.current_url
    elif outcome.error == "move_changed":
        body["group_id"] = outcome.group_ids[0]
    elif outcome.error == "page_taken":
        body["group_ids"] = list(outcome.group_ids)
    return jsonify(body), _GROUP_LINK_STATUS.get(outcome.error, 409)


def _refresh_group_pins(cog, group_ids):
    """The groups' chats link their page from the pin. Discord is slow, so the
    reply does not wait for it."""
    task = asyncio.create_task(cog.service.refresh_group_pins(group_ids))
    _PIN_TASKS.add(task)
    task.add_done_callback(_PIN_TASKS.discard)


@actions_bp.route("/groups/<int:group_id>/link", methods=["POST"])
@login_required
async def set_group_link(group_id):
    """Set, move or unlink a group's own page, from the chat extension or the
    board. The body is set_puzzle_link's, with clear_group_ids for a move. No role gate."""
    ctx, _hunt_obj, cog, _guild, err = await _route_ctx(_visible_hunt_for_tag_group(group_id))
    if err:
        return err
    assert ctx is not None
    uid = ctx["hunt"]["uid"]

    body = await request.get_json(silent=True)
    if not isinstance(body, dict):
        body = {}
    raw_expected = body.get("expected_url")
    expected = raw_expected.strip() if isinstance(raw_expected, str) else None

    if "unlink" in body:
        if body["unlink"] is not True or not expected:
            return jsonify({"error": "bad_request"}), 400
        outcome = group_link.unlink(group_id, expected)
        if outcome.error:
            return _group_link_refusal(outcome)
        if outcome.changed:
            await _audit("group_link_cleared", hunt_uid=uid, detail=f"group {group_id}: unlinked")
            _notify_board(uid, ctx["guild_snowflake"])
            _refresh_group_pins(cog, [group_id])
        return jsonify({"ok": True})

    url = body.get("url")
    if not isinstance(url, str):
        return jsonify({"error": "bad_url"}), 400
    raw_clear = body.get("clear_group_ids")
    clear_ids: list[int] = []
    if raw_clear is not None:
        if (not isinstance(raw_clear, list) or not raw_clear
                or any(isinstance(i, bool) or not isinstance(i, int) for i in raw_clear)):
            return jsonify({"error": "bad_request"}), 400
        if body.get("confirm_move") is not True:
            return jsonify({"error": "move_not_confirmed"}), 409
        clear_ids = list(dict.fromkeys(raw_clear))

    outcome = group_link.set_link(group_id, url.strip(), expected=expected, clear_ids=clear_ids)
    if outcome.error:
        return _group_link_refusal(outcome)
    if outcome.changed:
        await _audit("group_link", hunt_uid=uid, detail=f"group {group_id}")
    for other_id in outcome.group_ids:
        await _audit("group_link_cleared", hunt_uid=uid,
                     detail=f"group {other_id}: moved to group {group_id}")
    if outcome.changed or outcome.group_ids:
        # The extension reloads its page table when a board changes.
        _notify_board(uid, ctx["guild_snowflake"])
    pins = [group_id, *outcome.group_ids] if outcome.changed or outcome.group_ids else []
    if outcome.changed:
        for other_hunt, theirs in group_link.share(group_id):
            pins.append(theirs.id)
            await _audit("group_link_shared", hunt_uid=other_hunt.uid,
                         detail=f"group {theirs.id}: from group {group_id}")
            await _notify_board_for_hunt_id(other_hunt.id)
    if pins:
        _refresh_group_pins(cog, pins)
    return jsonify({"ok": True})


# --- Voice channels ---------------------------------------------------------

@actions_bp.route("/puzzles/<int:puzzle_id>/voice", methods=["POST"])
@login_required
async def create_puzzle_voice(puzzle_id):
    """Create (or return) the puzzle's voice channel, as !voice does. Any hunt
    member who can see the puzzle; no role gate."""
    ctx, hunt_obj, cog, guild, err = await _route_ctx(_visible_hunt_for_puzzle(puzzle_id))
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None
    if guild is None:
        return jsonify({"error": "bot_unavailable"}), 503

    from bot.store import PuzzleJsonDb

    puzzle = PuzzleJsonDb.get_by_attr(id=puzzle_id)
    if puzzle is None:
        return jsonify({"error": "puzzle_not_found"}), 404
    try:
        channel, created = await voice.create_puzzle_voice(guild, hunt_obj, puzzle)
    except voice.VoiceError as exc:
        return jsonify({"error": exc.code}), 409
    except (discord.RateLimited, discord.HTTPException) as exc:
        return _discord_error_response(exc)
    if created:
        await _audit("voice", puzzle_id=puzzle.id, hunt_uid=ctx["hunt"]["uid"])
        _notify_board(ctx["hunt"]["uid"], ctx["guild_snowflake"])
        await voice.refresh_pin(bot_app().bot, guild, hunt_obj, puzzle)
    return jsonify({
        "ok": True,
        "voice_channel_id": str(channel.id),
        "voice_url": voice.voice_url(int(ctx["guild_snowflake"]), channel.id),
        "created": created,
        "move_members": voice.can_move_members(guild, hunt_obj),
    })


@actions_bp.route("/hunts/<uid>/voice-cleanup", methods=["POST"])
@login_required
async def post_hunt_voice_cleanup(uid):
    """Remove every puzzle voice channel of the hunt, as !voice_cleanup does.
    Admin only. Can take 15 s+ when channels are occupied (they get a warning)."""
    ctx, hunt_obj, _cog, guild, err = await _route_ctx(_visible_hunt_by_uid(uid))
    if err:
        return err
    assert ctx is not None and hunt_obj is not None
    perm = await require_admin(ctx["guild_snowflake"])
    if perm:
        return perm
    if guild is None:
        return jsonify({"error": "bot_unavailable"}), 503

    try:
        removed = await voice.cleanup_hunt(guild, hunt_obj, bot=bot_app().bot)
    except (discord.RateLimited, discord.HTTPException) as exc:
        return _discord_error_response(exc)
    await _audit("voice_cleanup", hunt_uid=uid, detail=f"removed={len(removed)}")
    _notify_board(ctx["hunt"]["uid"], ctx["guild_snowflake"])
    return jsonify({"ok": True, "removed": removed})


# --- Delete minis (organiser+) --------------------------------------------

@actions_bp.route("/puzzles/<int:puzzle_id>/minis", methods=["DELETE"])
@login_required
async def delete_minis_of_puzzle(puzzle_id):
    """Delete every mini of a puzzle (mirrors !delete_minis). Organiser-gated,
    puzzle-locked, audited, board pushed."""
    ctx, hunt_obj, cog, guild, err = await _route_ctx(
        _visible_hunt_for_puzzle(puzzle_id), tier="organiser")
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None

    from bot.store import PuzzleJsonDb

    # The puzzle's lock and every mini's, in one acquisition: whatever deletes a
    # mini holds its lock (locks.with_minis_lock_ids).
    async with puzzles_lock(with_minis_lock_ids(puzzle_id)):
        puzzle = PuzzleJsonDb.get_by_attr(id=puzzle_id)
        if puzzle is None:
            return jsonify({"error": "puzzle_not_found"}), 404

        try:
            deleted = await cog.service.delete_minis(guild, hunt_obj, puzzle)
        # SheetRefreshError subclasses RuntimeError, so it must be caught first --
        # otherwise a stale-sheet warning would be misreported as no_minis.
        except SheetRefreshError as exc:
            await _audit("delete_minis", puzzle_id=puzzle.id, hunt_uid=ctx["hunt"]["uid"])
            await cog.web_refresh_info(guild, hunt_obj, puzzle)
            return jsonify({"ok": True, "deleted": exc.deleted or 0, "warning": str(exc)})
        except RuntimeError as exc:
            if str(exc) == "no_minis":
                return jsonify({"error": "no_minis"}), 400
            raise
        except (discord.RateLimited, discord.HTTPException) as exc:
            return _discord_error_response(exc)

        await _audit("delete_minis", puzzle_id=puzzle.id, hunt_uid=ctx["hunt"]["uid"])
        await cog.web_refresh_info(guild, hunt_obj, puzzle)

    return jsonify({"ok": True, "deleted": deleted})


# --- Convert puzzle to meta (organiser+) ----------------------------------

@actions_bp.route("/puzzles/<int:puzzle_id>/convert-to-meta", methods=["POST"])
@login_required
async def convert_to_meta(puzzle_id):
    """Convert an existing feeder puzzle into a metapuzzle, via the bot (mirrors !ctm)."""
    ctx, hunt_obj, cog, guild, err = await _route_ctx(
        _visible_hunt_for_puzzle(puzzle_id), tier="organiser")
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None

    from bot.store import PuzzleJsonDb

    # Same single sorted acquisition as the other convert routes (H5). This route
    # promotes a bare puzzle, so the set is normally just the puzzle itself — but it
    # is resolved the same way so the promote path can never become the odd one out.
    async with puzzles_lock(convert_lock_ids(puzzle_id=puzzle_id)):
        puzzle = PuzzleJsonDb.get_by_attr(id=puzzle_id)
        if puzzle is None:
            return jsonify({"error": "puzzle_not_found"}), 404

        if puzzle.is_target:
            return jsonify({"error": "already_meta"}), 400

        warning = None
        try:
            tag_group, _summary = await cog.service.convert_to_type(
                guild, hunt_obj, puzzle, "Metapuzzle"
            )
        # SheetRefreshError subclasses RuntimeError, so it must be caught first
        # or the warning path is dead and sheet failures 500.
        except (HttpError, SheetRefreshError):
            logger.exception("convert_to_meta: sheet update failed for puzzle %s", puzzle_id)
            warning = "A sheet update failed; the change is saved. Use Rebuild to retry."
        except (discord.RateLimited, discord.HTTPException) as exc:
            return _discord_error_response(exc)
        except RuntimeError as exc:
            if str(exc) == "already_meta":
                return jsonify({"error": "already_meta"}), 400
            refusal = _mini_refusal(exc)
            if refusal is not None:
                return refusal
            raise

        await _audit("convert_to_meta", puzzle_id=puzzle.id, hunt_uid=ctx["hunt"]["uid"])

    resp: dict[str, Any] = {"ok": True}
    if warning:
        resp["warning"] = warning
    return jsonify(resp)


# --- Rename a puzzle (organiser+) -----------------------------------------

@actions_bp.route("/puzzles/<int:puzzle_id>/rename", methods=["POST"])
@login_required
async def rename_puzzle(puzzle_id):
    """Rename a puzzle, via the bot (mirrors !rename). Organiser+ only."""
    ctx, hunt_obj, cog, guild, err = await _route_ctx(
        _visible_hunt_for_puzzle(puzzle_id), tier="organiser")
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None

    body = await request.get_json(silent=True) or {}
    new_name = (body.get("name") or "").strip()
    if not new_name:
        return jsonify({"error": "empty_name"}), 400

    from bot.store import PuzzleJsonDb

    # Duplicate check — match bang behaviour: reject on clash, but exclude the
    # puzzle being renamed so it never clashes with itself.
    if PuzzleJsonDb.check_duplicates_in_hunt(new_name, ctx["hunt"]["id"], exclude_puzzle_id=puzzle_id):
        return jsonify({"error": "duplicate_name"}), 400
    # A mini only has to differ from the other minis of its puzzle.
    renamed = PuzzleJsonDb.get_by_attr(id=puzzle_id)
    rename_cog = puzzles_cog()
    if (renamed is not None and renamed.mini_of and rename_cog is not None
            and rename_cog.service.mini_name_taken(renamed.mini_of, new_name, exclude_id=puzzle_id)):
        return jsonify({"error": "mini_exists", "message": MINI_REFUSALS["mini_exists"]}), 409

    async with puzzle_lock(puzzle_id):
        puzzle = PuzzleJsonDb.get_by_attr(id=puzzle_id)
        if puzzle is None:
            return jsonify({"error": "puzzle_not_found"}), 404

        warning = None
        try:
            await cog.service.rename_puzzle(guild, hunt_obj, puzzle, new_name,
                                            on_channel_clash=_channel_clash_mode(body))
        except ChannelNameClash as exc:
            return _channel_clash_response(exc)
        except SheetRefreshError as exc:
            warning = str(exc)

        await _audit("rename", puzzle_id=puzzle.id, hunt_uid=ctx["hunt"]["uid"])

    resp: dict[str, Any] = {"ok": True}
    if warning:
        resp["warning"] = warning
    return jsonify(resp)


# --- Shared helper for organiser-gated actions (used by retag/create next) ---

async def require_organiser(guild_snowflake, roles=ORGANISER_ROLES):
    """Return None if the user holds an allowed role in the guild (or the
    Organiser tier is bypassed for this guild), else an error tuple."""
    user = current_user()
    assert user is not None  # every calling route is behind @login_required
    role_ids = await resolve_member_role_ids(user["id"], guild_snowflake)
    if role_ids is None:
        return jsonify({"error": "forbidden"}), 403
    if organiser_tier_bypassed(guild_snowflake, roles):
        usage.set_guild(guild_snowflake)
        return None
    guild = guild_for(guild_snowflake)
    if guild is None:
        return jsonify({"error": "forbidden"}), 403
    if not role_gate.member_holds_tier(role_ids, guild, roles):
        return jsonify({"error": "insufficient_role"}), 403
    usage.set_guild(guild_snowflake)
    return None


async def require_admin(guild_snowflake):
    """Shorthand for require_organiser with ADMIN_ROLES (just forwards)."""
    return await require_organiser(guild_snowflake, roles=ADMIN_ROLES)


# --- Hunt create / delete (admin only) ------------------------------------

_CREATE_HUNT_REQUIRED = {"guild_id", "name", "url", "start_timestamp"}
_CREATE_HUNT_OPTIONAL = {"end_timestamp", "username", "password", "role_name", "create_solved_sheet",
                         "confirm_existing_role", "sheet_mode", "voice_per_puzzle",
                         "header_style", "team_name", "shared_unassigned_sheet"}


def _bad_team_name(value) -> bool:
    """True unless *value* is null or a string clean_team_name accepts."""
    if value is None:
        return False
    if not isinstance(value, str):
        return True
    try:
        clean_team_name(value)
    except TeamNameTooLong:
        return True
    return False


_BAD_TEAM_NAME = {"error": "bad_value", "field": "team_name"}


def _valid_timestamp(ts) -> bool:
    """A JSON number usable as a UNIX timestamp (not a bool, not out of range)."""
    if isinstance(ts, bool) or not isinstance(ts, (int, float)):
        return False
    try:
        datetime.datetime.fromtimestamp(ts, tz=pytz.UTC)
    except (OverflowError, OSError, ValueError):
        return False
    return True


def _end_timestamp_error(end_ts, start_ts):
    """None if ``end_ts`` is acceptable: None (no end date) or a valid timestamp
    after ``start_ts`` (when the hunt has a start). Else the 400 error code."""
    if end_ts is None:
        return None
    if not _valid_timestamp(end_ts):
        return "bad_end_timestamp"
    if start_ts and end_ts <= start_ts:
        return "end_before_start"
    return None


@actions_bp.route("/hunts", methods=["POST"])
@login_required
async def create_hunt():
    """Create a new hunt. Admin only. Returns the new hunt uid."""
    body = await request.get_json(silent=True) or {}

    missing = _CREATE_HUNT_REQUIRED - set(body.keys())
    if missing:
        return jsonify({"error": "missing_keys", "required": sorted(missing)}), 400
    extra = set(body.keys()) - _CREATE_HUNT_REQUIRED - _CREATE_HUNT_OPTIONAL
    if extra:
        return jsonify({"error": "bad_keys", "unknown": sorted(extra)}), 400
    if body.get("sheet_mode", "files") not in SHEET_MODES:
        return jsonify({"error": "bad_sheet_mode"}), 400
    if "voice_per_puzzle" in body and not isinstance(body["voice_per_puzzle"], bool):
        return jsonify({"error": "bad_value", "field": "voice_per_puzzle"}), 400
    if "shared_unassigned_sheet" in body and not isinstance(body["shared_unassigned_sheet"], bool):
        return jsonify({"error": "bad_value", "field": "shared_unassigned_sheet"}), 400
    if "header_style" in body and body["header_style"] not in HEADER_STYLES:
        return jsonify({"error": "bad_header_style"}), 400
    if _bad_team_name(body.get("team_name")):
        return jsonify(_BAD_TEAM_NAME), 400
    start_timestamp = body["start_timestamp"]
    if not _valid_timestamp(start_timestamp):
        return jsonify({"error": "bad_start_timestamp"}), 400
    end_error = _end_timestamp_error(body.get("end_timestamp"), start_timestamp)
    if end_error:
        return jsonify({"error": end_error}), 400

    guild_id = body["guild_id"]
    guilds_map = await data.get_guilds_map()
    guild_info = guilds_map.get(guild_id)
    if guild_info is None:
        return jsonify({"error": "guild_not_found"}), 404
    guild_snowflake = guild_info["guild_snowflake"]

    perm = await require_admin(guild_snowflake)
    if perm:
        return perm

    bot = bot_app().bot
    cog = puzzles_cog()
    if cog is None:
        return jsonify({"error": "bot_unavailable"}), 503
    guild = bot.get_guild(int(guild_snowflake)) if guild_snowflake else None
    if guild is None:
        return jsonify({"error": "guild_unavailable"}), 503

    user = current_user()
    assert user is not None  # @login_required
    creator = guild.get_member(int(user["id"]))
    if creator is None:
        try:
            creator = await guild.fetch_member(int(user["id"]))
        except discord.HTTPException:
            creator = None

    fields = {k: v for k, v in body.items() if k in _CREATE_HUNT_OPTIONAL}
    try:
        new_hunt = await cog.service.create_hunt(
            guild,
            name=body["name"],
            url=body["url"],
            start_timestamp=body["start_timestamp"],
            guild_id=guild_id,
            creator=creator,
            **fields,
        )
    except RuntimeError as exc:
        if "hunt_exists" in str(exc):
            return jsonify({"error": "hunt_exists"}), 409
        if str(exc) == "files_mode_no_solved_sheet":
            return jsonify({"error": "files_mode_no_solved_sheet"}), 409
        if "existing_role_confirm" in str(exc):
            role_name = body.get("role_name")
            return jsonify({
                "needs_confirm": "existing_role",
                "message": (f"Role '{role_name}' already exists. Normally each team "
                            f"gets its own role per hunt — reuse it and add you to it?"),
            }), 200
        raise
    except (discord.RateLimited, discord.HTTPException) as exc:
        return _discord_error_response(exc)

    # Post + pin the welcome message in the new hunt channel (parity with !newhunt).
    # Routed through DiscordNotifier.welcome — the same seam every other
    # welcome/pin flow uses — so a future change to welcome/pin semantics reaches
    # both bang and web hunt creation together (#81). Best-effort: welcome() never
    # raises, so a Discord hiccup can't fail hunt creation, which already committed.
    channel = guild.get_channel(new_hunt.channel_id) if new_hunt.channel_id else None
    if channel is not None:
        from bot.core.notifier import DiscordNotifier
        await DiscordNotifier(bot).welcome(guild, new_hunt, channel=channel)

    await _audit("create_hunt", hunt_uid=new_hunt.uid)
    resp = {"uid": new_hunt.uid}
    if body.get("role_name") and not new_hunt.role_id:
        resp["warning"] = "role_not_applied"
    reminder = role_gate.organiser_reminder(guild, markdown=False)
    if reminder:
        resp["organiser_reminder"] = reminder
    return jsonify(resp)


# --- Hunt settings (admin only) --------------------------------------------

_SETTINGS_KEYS = {"url", "start_timestamp", "end_timestamp", "username", "password", "url_sep", "puzzle_prefix",
                  "voice_per_puzzle", "header_style", "team_name", "shared_unassigned_sheet"}


@actions_bp.route("/hunts/<uid>/settings", methods=["PATCH"])
@login_required
async def patch_hunt_settings(uid):
    """Update whitelisted per-hunt settings. Admin only."""
    ctx, _hunt_obj, _cog, _guild, err = await _route_ctx(
        _visible_hunt_by_uid(uid), need_cog=False)
    if err:
        return err
    assert ctx is not None
    perm = await require_admin(ctx["guild_snowflake"])
    if perm:
        return perm

    body = await request.get_json(silent=True) or {}
    extra = set(body.keys()) - _SETTINGS_KEYS
    if extra:
        return jsonify({"error": "bad_keys", "unknown": sorted(extra)}), 400
    request_keys = set(body.keys())
    if _bad_team_name(body.get("team_name")):
        return jsonify(_BAD_TEAM_NAME), 400

    from bot.store import HuntJsonDb

    hunt_obj = HuntJsonDb.get_by_attr(id=ctx["hunt"]["id"])
    if hunt_obj is None:
        return jsonify({"error": "hunt_not_found"}), 404

    cog = puzzles_cog()
    if cog is None:
        return jsonify({"error": "bot_unavailable"}), 503

    # voice_per_puzzle is its own narrow UPDATE (not a HuntData commit), applied
    # after the generic commit so a stale commit cannot overwrite it.
    voice_on = body.pop("voice_per_puzzle", None)
    if "voice_per_puzzle" in request_keys and not isinstance(voice_on, bool):
        return jsonify({"error": "bad_value", "field": "voice_per_puzzle"}), 400
    # shared_unassigned_sheet likewise (where a groups hunt keeps ungrouped puzzles).
    shared_sheet = body.pop("shared_unassigned_sheet", None)
    if "shared_unassigned_sheet" in request_keys and not isinstance(shared_sheet, bool):
        return jsonify({"error": "bad_value", "field": "shared_unassigned_sheet"}), 400
    # header_style likewise: its own narrow UPDATE, after the generic commit.
    style = body.pop("header_style", None)
    if "header_style" in request_keys and style not in HEADER_STYLES:
        return jsonify({"error": "bad_value", "field": "header_style"}), 400

    # end_timestamp: null clears it (no end date); a number must fall after the
    # start the hunt will have once this patch applies.
    if "end_timestamp" in request_keys:
        start_after = body.get("start_timestamp", hunt_obj.start_timestamp)
        end_error = _end_timestamp_error(body["end_timestamp"], start_after)
        if end_error:
            return jsonify({"error": end_error}), 400
    elif "start_timestamp" in request_keys and hunt_obj.end_timestamp is not None:
        end_error = _end_timestamp_error(hunt_obj.end_timestamp, body["start_timestamp"])
        if end_error:
            return jsonify({"error": end_error}), 400

    await cog.service.update_hunt_settings(hunt_obj, **body)
    if voice_on is not None:
        hunt_obj.voice_per_puzzle = voice_on
        HuntJsonDb.set_voice_per_puzzle(hunt_obj.id, voice_on)
    if style is not None:
        hunt_obj.header_style = style
        HuntJsonDb.set_header_style(hunt_obj.id, style)
    if shared_sheet is not None:
        hunt_obj.shared_unassigned_sheet = shared_sheet
        HuntJsonDb.set_shared_unassigned_sheet(hunt_obj.id, shared_sheet)
    guild = bot_app().bot.get_guild(int(ctx["guild_snowflake"])) if ctx["guild_snowflake"] else None
    if guild is not None:
        await cog.service.notifier.refresh_info(guild, hunt_obj)
    await _audit("hunt_settings", hunt_uid=uid)
    return jsonify({"ok": True})


@actions_bp.route("/hunts/<uid>/canvas", methods=["PATCH"])
@login_required
async def patch_hunt_canvas(uid):
    """Show or hide the hunt's Canvas view: body {"enabled": bool}. Organiser
    level (like !canvas on/off), not admin; turning it off keeps the canvases."""
    ctx, _hunt_obj, _cog, _guild, err = await _route_ctx(
        _visible_hunt_by_uid(uid), tier="organiser", need_cog=False)
    if err:
        return err
    assert ctx is not None
    body = await request.get_json(silent=True) or {}
    enabled = body.get("enabled")
    if set(body.keys()) != {"enabled"} or not isinstance(enabled, bool):
        return jsonify({"error": "bad_value", "field": "enabled"}), 400

    from bot.store import HuntJsonDb

    await asyncio.to_thread(HuntJsonDb.set_canvas_enabled, ctx["hunt"]["id"], enabled)
    await _audit("hunt_canvas", hunt_uid=uid, detail=f"canvas_enabled={enabled}")
    return jsonify({"ok": True, "canvas_enabled": enabled})


@actions_bp.route("/hunts/<uid>/role", methods=["POST"])
@login_required
async def set_hunt_role(uid):
    """Gate an open hunt behind a team role. Admin only. Returns
    {"ok": True, "failed_categories": [...]}, or a needs_confirm prompt when the
    role already exists."""
    ctx, _hunt_obj, _cog, _guild, err = await _route_ctx(
        _visible_hunt_by_uid(uid), need_cog=False)
    if err:
        return err
    assert ctx is not None
    perm = await require_admin(ctx["guild_snowflake"])
    if perm:
        return perm

    body = await request.get_json(silent=True) or {}
    role_id = str(body.get("role_id") or "")
    role_name = (body.get("role_name") or "").strip()
    if not role_name and not role_id:
        return jsonify({"error": "missing_role_name"}), 400
    confirm_existing = bool(body.get("confirm_existing_role"))

    from bot.store import HuntJsonDb
    hunt_obj = HuntJsonDb.get_by_attr(id=ctx["hunt"]["id"])
    if hunt_obj is None:
        return jsonify({"error": "hunt_not_found"}), 404
    cog = puzzles_cog()
    if cog is None:
        return jsonify({"error": "bot_unavailable"}), 503
    guild = bot_app().bot.get_guild(int(ctx["guild_snowflake"])) if ctx["guild_snowflake"] else None
    if guild is None:
        return jsonify({"error": "guild_unavailable"}), 503

    user = current_user()
    assert user is not None  # @login_required
    requester = guild.get_member(int(user["id"]))
    if requester is None:
        try:
            requester = await guild.fetch_member(int(user["id"]))
        except discord.HTTPException:
            requester = None

    if role_id:
        # Picked from the list: an existing role, gated hunt or not.
        if requester is None:
            return jsonify({"error": "not_a_member"}), 403
        failed, refused = await regate_from_body(cog, guild, hunt_obj, role_id, requester)
        if refused is not None:
            return refused
        _notify_board(uid, ctx["guild_snowflake"])
        await _audit("set_hunt_role", hunt_uid=uid, detail=f"role_id={role_id}")
        return jsonify({"ok": True, "failed_categories": failed})

    try:
        failed = await cog.service.set_hunt_role(
            guild, hunt_obj, role_name=role_name,
            requester=requester, confirm_existing_role=confirm_existing,
        )
    except RuntimeError as exc:
        s = str(exc)
        if "already_gated" in s:
            return jsonify({"error": "already_gated"}), 409
        if s == "role_is_admin":
            return jsonify({"error": "role_is_admin"}), 422
        if "existing_role_confirm" in s:
            return jsonify({
                "needs_confirm": "existing_role",
                "message": (f"Role '{role_name}' already exists. Normally each team "
                            f"gets its own role per hunt — reuse it and add you to it?"),
            }), 200
        if "role_not_applied" in s:
            return jsonify({"error": "role_not_applied"}), 422
        raise
    except (discord.RateLimited, discord.HTTPException) as exc:
        return _discord_error_response(exc)

    await _audit("set_hunt_role", hunt_uid=uid, detail=role_name)
    return jsonify({"ok": True, "failed_categories": failed})


def role_choices(cog, guild, hunt_obj) -> list[dict]:
    """The team-role picker's rows. ``members`` counts people, not bots."""
    return [{"id": str(r.id), "name": r.name,
             "members": sum(1 for m in r.members if not m.bot)}
            for r in cog.service.gating_role_choices(guild, hunt_obj)]


async def regate_from_body(cog, guild, hunt_obj, role_id: str, actor):
    """(failed category names, None), or (None, refusal response)."""
    if not role_id.isdigit():
        return None, (jsonify({"error": "role_not_found"}), 404)
    try:
        return await cog.service.regate_hunt(guild, hunt_obj, role_id=int(role_id),
                                             actor=actor), None
    except RuntimeError as exc:
        codes = {"hunt_archived": 403, "role_not_found": 404, "role_not_allowed": 422,
                 "role_is_admin": 422, "role_empty": 422}
        if str(exc) not in codes:
            raise
        return None, (jsonify({"error": str(exc)}), codes[str(exc)])
    except (discord.RateLimited, discord.HTTPException) as exc:
        return None, _discord_error_response(exc)


@actions_bp.route("/hunts/<uid>/roles")
@login_required
async def get_hunt_roles(uid):
    """The server's roles a hunt can be moved to. Admin only."""
    ctx, hunt_obj, cog, guild, err = await _route_ctx(
        _visible_hunt_by_uid(uid), allow_archived=True)
    if err:
        return err
    assert ctx is not None and cog is not None
    perm = await require_admin(ctx["guild_snowflake"])
    if perm:
        return perm
    if guild is None:
        return jsonify({"error": "guild_unavailable"}), 503
    return jsonify({"roles": role_choices(cog, guild, hunt_obj)})


# --- Hunt archive actions (admin only) -------------------------------------

@actions_bp.route("/hunts/<uid>/archive", methods=["POST"])
@login_required
async def post_hunt_archive(uid):
    """Toggle hunt archived state. Admin only."""
    ctx, _hunt_obj, _cog, _guild, err = await _route_ctx(
        _visible_hunt_by_uid(uid), allow_archived=True, need_cog=False)
    if err:
        return err
    assert ctx is not None
    perm = await require_admin(ctx["guild_snowflake"])
    if perm:
        return perm

    from bot.store import HuntJsonDb

    hunt_obj = HuntJsonDb.get_by_attr(id=ctx["hunt"]["id"])
    if hunt_obj is None:
        return jsonify({"error": "hunt_not_found"}), 404
    return await set_archived(hunt_obj, ctx["guild_snowflake"], uid)


async def set_archived(hunt_obj, guild_snowflake, uid):
    """Archive or unarchive from the request body. The caller has authorised it."""
    from bot.store import HuntJsonDb

    body = await request.get_json(silent=True) or {}
    # "archived" key is optional; default to True (archive on POST without body).
    archived = body.get("archived", True)

    if bool(archived) and not hunt_obj.archived and getattr(hunt_obj, "roster_role_id", 0):
        # A team hunt's server is meant to be emptied into the hub, not frozen in place.
        return jsonify({"error": "use_hub_archive"}), 409

    hunt_obj.archived = bool(archived)
    HuntJsonDb.commit(hunt_obj)
    _notify_board(hunt_obj.uid, guild_snowflake)
    await _audit("hunt_archive", hunt_uid=uid, detail=f"archived={bool(archived)}")
    return jsonify({"ok": True, "archived": bool(archived)})


@actions_bp.route("/hunts/<uid>/complete", methods=["POST"])
@login_required
async def post_hunt_complete(uid):
    """Mark this team's hunt finished (or not), as !hunt_complete does. Admin only."""
    ctx, _hunt_obj, _cog, _guild, err = await _route_ctx(
        _visible_hunt_by_uid(uid), allow_archived=True, need_cog=False)
    if err:
        return err
    assert ctx is not None
    perm = await require_admin(ctx["guild_snowflake"])
    if perm:
        return perm

    from bot.store import HuntJsonDb

    body = await request.get_json(silent=True)
    if not isinstance((body or {}).get("complete"), bool):
        return jsonify({"error": "bad_value", "field": "complete"}), 400
    hunt_obj = HuntJsonDb.get_by_attr(id=ctx["hunt"]["id"])
    if hunt_obj is None:
        return jsonify({"error": "hunt_not_found"}), 404
    resp, done = await _complete_response(hunt_obj, body)
    if done is not None:
        _notify_board(ctx["hunt"]["uid"], ctx["guild_snowflake"])
        await _audit("hunt_complete", hunt_uid=uid,
                     detail=f"complete={done[0]} changed={done[1]}")
    return resp


# Strong references to in-flight archive tasks, so they aren't garbage-collected.
_ARCHIVE_TASKS: set = set()
# Running collect-sheets tasks, held so they are not garbage-collected mid-run.
_SHEET_TASKS: set = set()


@actions_bp.route("/hunts/<uid>/archive-to-hub", methods=["POST"])
@login_required
async def post_hunt_archive_to_hub(uid):
    """Archive a team hunt onto its hub, as !archive_hunt_to_hub does. Admin
    only; the user must also be an admin on the hub. Runs in the background."""
    ctx, hunt_obj, cog, guild, err = await _route_ctx(_visible_hunt_by_uid(uid))
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None
    perm = await require_admin(ctx["guild_snowflake"])
    if perm:
        return perm
    return await start_hub_archive(hunt_obj, guild, cog, uid)


async def start_hub_archive(hunt_obj, guild, cog, uid):
    """Start archiving a team hunt to its hub; the body names the hunt to
    confirm. The caller has authorised it; being a hub admin is checked here."""
    from bot.core import hub_channel, hunt_archive, role_panel
    from bot.core.hub_archive_run import RUNNING_HUB_ARCHIVES, run_archive_to_hub

    if not getattr(hunt_obj, "roster_role_id", 0):
        return jsonify({"error": "not_a_team_hunt"}), 400
    roster = role_panel.find_roster_role(bot_app().bot, hunt_obj.roster_role_id)
    if roster is None:
        return jsonify({"error": "hub_role_missing"}), 409

    body = await request.get_json(silent=True) or {}
    if body.get("confirm_name") != hunt_obj.name:
        return jsonify({"error": "confirm_mismatch"}), 400
    if hunt_obj.id in RUNNING_HUB_ARCHIVES:
        return jsonify({"error": "archive_running"}), 409
    if guild is None:
        return jsonify({"error": "bot_unavailable"}), 503

    user_id = int((current_user() or {}).get("id") or 0)
    invoker = guild.get_member(user_id)
    if invoker is None:
        try:
            invoker = await guild.fetch_member(user_id)
        except discord.NotFound:
            invoker = None
        except discord.HTTPException:
            return jsonify({"error": "discord_unavailable"}), 503
    if invoker is None:
        return jsonify({"error": "not_a_member"}), 403
    try:
        hub, hub_row = await hunt_archive.resolve_hub(bot_app().bot, roster.guild.id, guild, invoker)
    except hunt_archive.HubUnavailable as e:
        return jsonify({"error": "hub_unavailable", "message": str(e)}), 403

    admin_channel, _reason = hub_channel.find(hub)
    # Re-check with no await before the add: the awaits above let a second POST in.
    if hunt_obj.id in RUNNING_HUB_ARCHIVES:
        return jsonify({"error": "archive_running"}), 409
    RUNNING_HUB_ARCHIVES.add(hunt_obj.id)

    async def _run():
        try:
            await run_archive_to_hub(bot_app().bot, cog.service, guild, hunt_obj, invoker,
                                     hub, hub_row, status_channel=admin_channel)
        finally:
            RUNNING_HUB_ARCHIVES.discard(hunt_obj.id)

    task = asyncio.create_task(_run())
    _ARCHIVE_TASKS.add(task)
    task.add_done_callback(_ARCHIVE_TASKS.discard)
    await _audit("hunt_archive_to_hub", hunt_uid=uid, detail=f"hub={hub.id}")
    return jsonify({"started": True,
                    "progress_channel": admin_channel.name if admin_channel is not None else None}), 202


@actions_bp.route("/hunts/<uid>/solved-sheet", methods=["POST"])
@login_required
async def post_hunt_solved_sheet(uid):
    """Create the hunt's solved puzzles Google Sheet (one-way). Admin only."""
    ctx, _hunt_obj, _cog, _guild, err = await _route_ctx(
        _visible_hunt_by_uid(uid), need_cog=False)
    if err:
        return err
    assert ctx is not None
    perm = await require_admin(ctx["guild_snowflake"])
    if perm:
        return perm

    from bot.store import HuntJsonDb

    hunt_obj = HuntJsonDb.get_by_attr(id=ctx["hunt"]["id"])
    if hunt_obj is None:
        return jsonify({"error": "hunt_not_found"}), 404

    cog = puzzles_cog()
    if cog is None:
        return jsonify({"error": "bot_unavailable"}), 503

    # One seam with !use_solved_sheet (C7); the lock is held here, at the edge,
    # so the check and the create are one critical section. Unlocked, two
    # invocations both passed the check and created two Drive spreadsheets.
    try:
        async with hunt_sheet_lock(hunt_obj.id):
            sheet_id = await cog.service.create_hunt_solved_sheet(hunt_obj)
    except RuntimeError as exc:
        slug = str(exc)
        if slug in ("solved_sheet_exists", "files_mode_no_solved_sheet"):
            return jsonify({"error": slug}), 409
        if slug == "gsheet_unavailable":
            return jsonify({"error": slug}), 503
        logger.exception("web solved sheet creation failed for hunt %s", hunt_obj.id)
        return jsonify({"error": "sheet_creation_failed"}), 500
    except Exception:
        logger.exception("web solved sheet creation failed for hunt %s", hunt_obj.id)
        return jsonify({"error": "sheet_creation_failed"}), 500

    await _audit("hunt_solved_sheet", hunt_uid=uid)
    return jsonify({"ok": True, "solved_sheet_id": sheet_id})


@actions_bp.route("/hunts/<uid>/sheet-mode", methods=["PATCH"])
@login_required
async def patch_hunt_sheet_mode(uid):
    """Change the hunt's sheet mode: "tabs", "files" or "groups". Allowed at any
    time: with puzzles in the hunt nothing that exists moves. Admin only, like
    the solved-sheet route."""
    ctx, _hunt_obj, _cog, _guild, err = await _route_ctx(
        _visible_hunt_by_uid(uid), need_cog=False)
    if err:
        return err
    assert ctx is not None
    perm = await require_admin(ctx["guild_snowflake"])
    if perm:
        return perm

    body = await request.get_json(silent=True) or {}
    mode = body.get("sheet_mode")
    if mode not in SHEET_MODES:
        return jsonify({"error": "bad_sheet_mode"}), 400

    from bot.store import HuntJsonDb

    hunt_obj = HuntJsonDb.get_by_attr(id=ctx["hunt"]["id"])
    if hunt_obj is None:
        return jsonify({"error": "hunt_not_found"}), 404
    cog = puzzles_cog()
    if cog is None:
        return jsonify({"error": "bot_unavailable"}), 503

    # Same parent the hunt-creation path uses; "" / unset means the Drive root.
    settings = GuildSettingsDb.get(int(ctx["guild_snowflake"]))
    parent_id = (getattr(settings, "drive_parent_id", "") or None)
    try:
        async with hunt_sheet_lock(hunt_obj.id):
            await cog.service.set_sheet_mode(hunt_obj, mode, guild_parent_id=parent_id)
    except RuntimeError as exc:
        slug = str(exc)
        if slug in ("sheet_mode_locked", "files_mode_no_solved_sheet"):
            return jsonify({"error": slug}), 409
        if slug == "bad_sheet_mode":
            return jsonify({"error": slug}), 400
        if slug == "gsheet_unavailable":
            return jsonify({"error": slug}), 503
        logger.exception("web sheet-mode switch failed for hunt %s", hunt_obj.id)
        return jsonify({"error": "sheet_mode_failed"}), 500
    except Exception:
        logger.exception("web sheet-mode switch failed for hunt %s", hunt_obj.id)
        return jsonify({"error": "sheet_mode_failed"}), 500

    # Same re-pin as !sheet_mode: the welcome gains/loses the Drive folder link.
    guild = bot_app().bot.get_guild(int(ctx["guild_snowflake"])) if ctx["guild_snowflake"] else None
    if guild is not None:
        await cog.service.notifier.refresh_info(guild, hunt_obj)
    await _audit("hunt_sheet_mode", hunt_uid=uid, detail=f"sheet_mode={mode}")
    return jsonify({"ok": True, "sheet_mode": mode})


# --- Retag puzzles between metas (organiser only) ---------------------------

@actions_bp.route("/puzzles/<int:puzzle_id>/meta", methods=["POST"])
@login_required
async def retag_puzzle(puzzle_id):
    """Move/add/remove a puzzle to/from a metapuzzle, via the bot's own logic.

    Body: {"group_code": "ABC123", "mode": "move"|"add"|"remove"}. "move" also
    relocates the Discord channel to the meta's category (mirrors !move_to_meta).
    """
    ctx, _hunt_obj, _cog, _guild, err = await _route_ctx(
        _visible_hunt_for_puzzle(puzzle_id), need_cog=False)
    if err:
        return err
    assert ctx is not None
    # Ungated: tagging is a Tag-area operation, open on the bang edge
    # (!feeds / !informs / !remove_from) so a solver can tidy a meta's
    # membership without an organiser around. Reaching here already means
    # a logged-in guild member who passes hunt_visible.
    body = await request.get_json(silent=True) or {}
    group_code = body.get("group_code") or ""
    mode = body.get("mode") or "move"
    if not isinstance(mode, str) or mode not in ("move", "add", "remove", "clear"):
        return jsonify({"error": "bad_mode"}), 400
    if not isinstance(group_code, str):
        return jsonify({"error": "bad_request"}), 400
    group_code = group_code.strip()

    explicit_edge = body.get("edge")
    # 'target' is system-assigned and normally not user-selectable, but the dashboard
    # needs it to turn a deliberate self-feed back OFF (restore the target self-edge,
    # not 'none' — see commit 2e1c9e9). It is guarded below to the group's own target.
    if explicit_edge is not None and explicit_edge not in ("feeds", "informs", "none", "target"):
        return jsonify({"error": "bad_edge"}), 400
    only = bool(body.get("only", False))

    from bot.store import HuntJsonDb, PuzzleJsonDb, TagGroupJsonDb
    from bot.core.puzzle_service import default_edge_for_group

    # "clear" unassigns from ALL metas, so it carries no group_code to validate.
    target_group = TagGroupJsonDb.get_by_attr(group_code=group_code)
    if mode != "clear" and (target_group is None or target_group.hunt_id != ctx["hunt"]["id"]):
        return jsonify({"error": "bad_group_code"}), 400

    # Default edge maintains the target group's status quo (bare group -> none,
    # capstone -> informs, fed meta -> feeds); an explicit edge overrides it.
    edge = explicit_edge or (default_edge_for_group(target_group) if target_group else "feeds")
    # Locks only the puzzle being retagged (keyed on puzzle_id), matching the bang
    # !move_to_meta decorator — a concurrent write to the meta puzzle itself is not
    # serialized against this retag, which is consistent with current behaviour.
    async with puzzle_lock(puzzle_id):
        puzzle = PuzzleJsonDb.get_by_attr(id=puzzle_id)
        if puzzle is None:
            return jsonify({"error": "puzzle_not_found"}), 404
        # 'target' is only meaningful as a group's OWN target self-edge (used to clear
        # a self-feed). Reject it for any ordinary membership so it stays system-owned.
        if explicit_edge == "target" and (
            target_group is None or target_group.target_puzzle_id != puzzle.id
        ):
            return jsonify({"error": "bad_edge"}), 400
        if mode == "remove":
            assert target_group is not None  # guaranteed by the bad_group_code check above
            if puzzle.id == target_group.target_puzzle_id:
                return jsonify({"error": "cannot_remove_own_meta"}), 400
        if mode == "clear" and puzzle.is_target:
            # A metapuzzle can't be unassigned (mirrors "move", which never clears
            # a metapuzzle's tags — doing so would orphan its round).
            return jsonify({"error": "cannot_unassign_meta"}), 400

        bot = bot_app().bot
        cog = puzzles_cog()
        if cog is None:
            return jsonify({"error": "bot_unavailable"}), 503
        snowflake = ctx["guild_snowflake"]
        guild = bot.get_guild(int(snowflake)) if snowflake else None

        warning = None
        try:
            if mode == "move":
                # move → add+only with the group's default edge (status quo)
                await cog.service.tag_edge_only(puzzle, target_group, edge, guild)
            elif mode == "add" and only:
                await cog.service.tag_edge_only(puzzle, target_group, edge, guild)
            elif mode == "add":
                # A first meta brings the channel in, as a drag does (user, 2026-12-15).
                await cog.service.tag_with_edge(puzzle, target_group, edge, guild=guild,
                                                move_channel=True)
            elif mode == "remove":
                await cog.service.untag_from(puzzle, target_group, edge=explicit_edge,
                                             guild=guild, rehome=True)
            elif mode == "clear":
                left = []
                try:
                    for gid in list(puzzle.tags):
                        g = TagGroupJsonDb.get_by_attr(id=gid)
                        if g is not None:
                            # The Feeds line is written once, after the loop.
                            left.append(g)
                            await cog.service.untag_from(puzzle, g, refresh_headers=False,
                                                         guild=guild)
                finally:
                    # The channel leaves the categories of the groups it left:
                    # once, even when a sheet refresh cut the loop short.
                    await cog.service.leave_dropped_groups(
                        guild, puzzle, [g for g in left if g.id not in puzzle.tags])
        except (discord.RateLimited, discord.HTTPException) as exc:
            return _discord_error_response(exc)
        except SheetRefreshError as exc:
            # The tag mutation already committed and the stale meta(s) are badged;
            # surface a non-fatal toast so the user can Rebuild.
            warning = str(exc)
        except HttpError:
            # The tag mutation already committed; a Sheets refresh hiccup is
            # best-effort and must not fail the retag (mirrors the old web path).
            # Unexpected (non-Sheets) errors propagate to a 500 rather than being
            # masked as success.
            logger.exception("retag: sheet refresh failed for puzzle %s", puzzle.id)
            warning = "A sheet refresh failed; the change is saved. Use Rebuild to retry."
        except RuntimeError as exc:
            # After SheetRefreshError (a RuntimeError), which is caught above.
            refusal = _mini_refusal(exc)
            if refusal is None:
                raise
            return refusal
        hunt_obj = HuntJsonDb.get_by_attr(id=ctx["hunt"]["id"])
        if mode == "clear":
            # Every untag above skipped its own write; one now (never raises).
            await cog.service.refresh_header_links(hunt_obj, [puzzle], reload=True)
        await _audit("retag", puzzle_id=puzzle.id, hunt_uid=ctx["hunt"]["uid"], detail=group_code)
        resp: dict[str, Any] = {"ok": True}
        if warning:
            resp["warning"] = warning
        return jsonify(resp)


# --- Convert a metapuzzle back to a feeder (organiser only, destructive) -----

@actions_bp.route("/puzzles/<int:puzzle_id>/convert-to-feeder/preview", methods=["GET"])
@login_required
async def convert_to_feeder_preview(puzzle_id):
    """Read-only preview for the convert confirm dialog: how many feeders (and
    which) demoting this metapuzzle would orphan by deleting its round, and
    whether people have posted in the group's general chat, which goes too."""
    ctx, _hunt_obj, _cog, guild, err = await _route_ctx(
        _visible_hunt_for_puzzle(puzzle_id), tier="organiser", need_cog=False)
    if err:
        return err
    assert ctx is not None

    from bot.store import PuzzleJsonDb, TagGroupJsonDb

    puzzle = PuzzleJsonDb.get_by_attr(id=puzzle_id)
    if puzzle is None:
        return jsonify({"error": "puzzle_not_found"}), 404
    if not puzzle.is_target:
        return jsonify({"error": "not_a_metapuzzle"}), 400

    cog = puzzles_cog()
    if cog is None:
        return jsonify({"error": "bot_unavailable"}), 503
    orphans = cog.service.feeders_orphaned_by_convert(puzzle)
    group = TagGroupJsonDb.get_by_attr(target_puzzle_id=puzzle_id)
    return jsonify({
        "chat_used": group is not None and await cog.service.group_chat_used(guild, group),
        "orphan_count": len(orphans),
        "orphan_feeders": [{"id": p.id, "name": p.name} for p in orphans],
    })


@actions_bp.route("/puzzles/<int:puzzle_id>/convert-to-feeder", methods=["POST"])
@login_required
async def convert_to_feeder(puzzle_id):
    """Demote a metapuzzle back to a feeder via the bot's own service logic.

    Destructive: deletes the puzzle's meta round, orphaning every feeder tagged to
    it (the frontend confirms against the preview count first). Mirrors the solve
    family's edge wrapper — organiser-gated, group-locked, audited, board pushed —
    and treats a Sheets failure as a non-fatal warning (the demotion is committed)."""
    ctx, hunt_obj, cog, guild, err = await _route_ctx(
        _visible_hunt_for_puzzle(puzzle_id), tier="organiser")
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None

    from bot.store import PuzzleJsonDb

    # Target + every member, in ONE sorted acquisition (H5), like the other convert
    # edges and delete_round. This demote is group-wide even though it never reaches
    # bulk_re_edge: TagGroupJsonDb.delete drops the group's rows in `tags` too, so a
    # member's in-flight commit would re-INSERT its edge against the deleted group
    # (#27) — an FK violation, not merely a lost update. Nothing on
    # PuzzleService.convert_to_puzzle's path takes a puzzle lock, so this single
    # acquisition cannot nest.
    async with puzzles_lock(convert_lock_ids(puzzle_id=puzzle_id)):
        puzzle = PuzzleJsonDb.get_by_attr(id=puzzle_id)
        if puzzle is None:
            return jsonify({"error": "puzzle_not_found"}), 404
        if not puzzle.is_target:
            return jsonify({"error": "not_a_metapuzzle"}), 400

        orphaned = None
        warning = None
        unfinished: list[str] = []
        try:
            orphaned = await cog.service.convert_to_puzzle(
                guild, hunt_obj, puzzle, warnings=unfinished)
        except (discord.RateLimited, discord.HTTPException) as exc:
            return _discord_error_response(exc)
        except SheetRefreshError as exc:
            warning = str(exc)
        except HttpError:
            logger.exception("web convert_to_feeder: sheet revert failed for puzzle %s", puzzle.id)
            warning = "A sheet update failed; the change is saved. Use Rebuild to retry."

        await _audit("convert_to_feeder", puzzle_id=puzzle.id, hunt_uid=ctx["hunt"]["uid"])
        resp: dict[str, Any] = {"ok": True}
        if orphaned is not None:
            resp["orphaned"] = orphaned
        if warning:
            unfinished.insert(0, warning)
        if unfinished:
            resp["warning"] = " ".join(unfinished)
        return jsonify(resp)


# --- Convert endpoints for capstone, group, runaround ----------------------

def _convert_to_type_handler(puzzle_id, new_type, error_if_not_meta: bool | None = True):
    """Shared handler for convert-to-capstone/group/runaround.

    error_if_not_meta: True = metas only, False = non-metas only, None = any
    state — convert_to_type promotes a bare puzzle in place (solved or not),
    same as the bang commands."""
    async def handler():
        from bot.store import HuntJsonDb, PuzzleJsonDb

        ctx, err = await _visible_hunt_for_puzzle(puzzle_id)
        if err:
            return err
        assert ctx is not None
        if ctx["hunt"]["archived"]:
            return jsonify({"error": "hunt_archived"}), 403
        perm = await require_organiser(ctx["guild_snowflake"])
        if perm:
            return perm

        # Target + every member, in ONE sorted acquisition (H5): convert_to_type ->
        # bulk_re_edge mutates every member, and taking the target here and the
        # members deeper would invert the order delete/archive acquires them in.
        async with puzzles_lock(convert_lock_ids(puzzle_id=puzzle_id)):
            puzzle = PuzzleJsonDb.get_by_attr(id=puzzle_id)
            if puzzle is None:
                return jsonify({"error": "puzzle_not_found"}), 404

            if error_if_not_meta is True and not puzzle.is_target:
                return jsonify({"error": "not_a_metapuzzle"}), 400
            if error_if_not_meta is False and puzzle.is_target:
                return jsonify({"error": "already_a_metapuzzle"}), 400

            hunt_obj = HuntJsonDb.get_by_attr(id=ctx["hunt"]["id"])
            cog = puzzles_cog()
            if cog is None:
                return jsonify({"error": "bot_unavailable"}), 503
            snowflake = ctx["guild_snowflake"]
            guild = bot_app().bot.get_guild(int(snowflake)) if snowflake else None

            warning = None
            summary = None  # stays None if convert_to_type raises before returning
            try:
                tag_group, summary = await cog.service.convert_to_type(
                    guild, hunt_obj, puzzle, new_type
                )
            # SheetRefreshError subclasses RuntimeError, so it must be caught first —
            # otherwise a stale-sheet warning would be misreported as a 400 error.
            except SheetRefreshError as exc:
                warning = str(exc)
            except RuntimeError as exc:
                # After SheetRefreshError (a RuntimeError), which is caught above.
                refusal = _mini_refusal(exc)
                if refusal is not None:
                    return refusal
                return jsonify({"error": _error_slug(exc)}), 400
            except (discord.RateLimited, discord.HTTPException) as exc:
                return _discord_error_response(exc)
            except HttpError:
                logger.exception("convert_to_%s: sheet update failed for puzzle %s", new_type.lower(), puzzle.id)
                warning = "A sheet update failed; the change is saved. Use Rebuild to retry."

            await _audit(f"convert_to_{new_type.lower()}", puzzle_id=puzzle.id, hunt_uid=ctx["hunt"]["uid"])
            resp: dict[str, Any] = {"ok": True, "summary": summary}
            if warning:
                resp["warning"] = warning
            return jsonify(resp)

    return handler


@actions_bp.route("/puzzles/<int:puzzle_id>/convert-to-capstone", methods=["POST"])
@login_required
async def convert_to_capstone(puzzle_id):
    """Convert a puzzle to a capstone (informs edge).

    A metapuzzle changes group type and flips all feeder edges to informs; a
    regular puzzle (solved or not) is promoted in place straight to capstone.
    Mirrors the !convert_to_capstone bang command."""
    handler = _convert_to_type_handler(puzzle_id, "Capstone", error_if_not_meta=None)
    return await handler()


@actions_bp.route("/puzzles/<int:puzzle_id>/convert-to-runaround", methods=["POST"])
@login_required
async def convert_to_runaround_puzzle(puzzle_id):
    """Convert a puzzle to a runaround (subtree source mode).

    A metapuzzle changes group type and source mode without changing
    membership edges; a regular puzzle (solved or not) is promoted in place.
    Mirrors the !convert_to_runaround bang command."""
    handler = _convert_to_type_handler(puzzle_id, "Runaround", error_if_not_meta=None)
    return await handler()


@actions_bp.route("/puzzles/<int:puzzle_id>/convert-to-group", methods=["POST"])
@login_required
async def convert_to_group(puzzle_id):
    """Convert a metapuzzle to a group (none edges), keeping it there as an
    ordinary puzzle; the group's change-type route is the one that can delete it.

    Changes the group type and flips all feeder edges to none."""
    handler = _convert_to_type_handler(puzzle_id, "Group", error_if_not_meta=True)
    return await handler()


@actions_bp.route("/puzzles/<int:puzzle_id>/convert-to-metapuzzle", methods=["POST"])
@login_required
async def convert_to_metapuzzle(puzzle_id):
    """Convert an existing target (capstone/runaround/group) back to a plain
    Metapuzzle (feeds edge, round source mode).

    Unlike convert-to-meta (which promotes a bare feeder into a new group), this
    retypes a puzzle that is already a target. Mirrors the !convert_to_metapuzzle
    bang command."""
    handler = _convert_to_type_handler(puzzle_id, "Metapuzzle", error_if_not_meta=True)
    return await handler()


@actions_bp.route("/puzzles/<int:puzzle_id>/convert-to-puzzle", methods=["POST"])
@login_required
async def convert_to_puzzle(puzzle_id):
    """Demote a metapuzzle back to a regular puzzle. Alias of convert-to-feeder,
    kept for backward compat. Delegates entirely to convert_to_feeder so the two
    routes can't drift (HttpError handling, orphaned-feeder count, and the
    refresh/audit-on-warning behaviour stay identical)."""
    return await convert_to_feeder(puzzle_id)


# --- Delete a puzzle (organiser only) ----------------------------------------

@actions_bp.route("/puzzles/<int:puzzle_id>", methods=["DELETE"])
@login_required
async def delete_puzzle(puzzle_id):
    """Permanently delete a puzzle: DB record, sheet tab, Discord channel, and
    meta sheet refresh. Organiser-gated, puzzle-locked, audited, board pushed.
    A sheet-refresh failure is a non-fatal warning (deletion is committed)."""
    ctx, hunt_obj, cog, guild, err = await _route_ctx(
        _visible_hunt_for_puzzle(puzzle_id), tier="organiser")
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None

    from bot.store import PuzzleJsonDb

    # Its minis are deleted with it, so their locks are held too, in the one
    # acquisition (locks.with_minis_lock_ids); a puzzle with none: just its own.
    async with puzzles_lock(with_minis_lock_ids(puzzle_id)):
        puzzle = PuzzleJsonDb.get_by_attr(id=puzzle_id)
        if puzzle is None:
            return jsonify({"error": "puzzle_not_found"}), 404

        warning = None
        try:
            await cog.service.delete_puzzle(guild, hunt_obj, puzzle)
        except ValueError:
            # Target puzzles cannot be deleted as ordinary puzzles (would orphan
            # the owning tag_group's target_puzzle_id).
            return jsonify({"error": "cannot_delete_target"}), 400
        except SheetRefreshError as exc:
            warning = str(exc)
        except (discord.RateLimited, discord.HTTPException) as exc:
            return _discord_error_response(exc)

        await _audit("delete_puzzle", puzzle_id=puzzle_id, hunt_uid=ctx["hunt"]["uid"])
        if puzzle.mini_of:
            # The mini list lives on the PARENT's pinned info (as delete_mini refreshes it).
            parent = PuzzleJsonDb.get_by_attr(id=puzzle.mini_of)
            if parent is not None:
                await cog.web_refresh_info(guild, hunt_obj, parent)
        resp: dict[str, Any] = {"ok": True}
        if warning:
            resp["warning"] = warning
        return jsonify(resp)


# --- Delete a hunt (admin only) -----------------------------------------------

@actions_bp.route("/hunts/<uid>", methods=["DELETE"])
@login_required
async def delete_hunt(uid):
    """Permanently delete a hunt: all puzzle DB records, sheet tabs + files, Discord
    channels, categories, and the hunt DB record. Admin only. No archived lockout.
    Returns failed_channels alongside ok:true so the caller can surface what remains."""
    # Deliberately no archived 403 guard — admins must be able to delete archived hunts.
    ctx, _hunt_obj, _cog, _guild, err = await _route_ctx(
        _visible_hunt_by_uid(uid), allow_archived=True, need_cog=False)
    if err:
        return err
    assert ctx is not None
    perm = await require_admin(ctx["guild_snowflake"])
    if perm:
        return perm

    from bot.store import HuntJsonDb

    hunt_obj = HuntJsonDb.get_by_attr(id=ctx["hunt"]["id"])
    if hunt_obj is None:
        return jsonify({"error": "hunt_not_found"}), 404

    cog = puzzles_cog()
    if cog is None:
        return jsonify({"error": "bot_unavailable"}), 503
    snowflake = ctx["guild_snowflake"]
    guild = bot_app().bot.get_guild(int(snowflake)) if snowflake else None

    failed, refused = await run_delete_hunt(hunt_obj, guild, cog, uid)
    if refused is not None:
        return refused
    resp: dict[str, Any] = {"ok": True}
    if failed:
        resp["failed_channels"] = failed
    return jsonify(resp)


async def run_delete_hunt(hunt_obj, guild, cog, uid):
    """(names that would not delete, None), or (None, refusal response). The
    caller has authorised it."""
    from bot.store import PuzzleJsonDb

    member_puzzle_ids = [p.id for p in PuzzleJsonDb.get_all_from_hunt(hunt_obj.id)]

    try:
        async with puzzles_lock(member_puzzle_ids):
            failed = await cog.service.delete_hunt(guild, hunt_obj)
    except (discord.RateLimited, discord.HTTPException) as exc:
        return None, _discord_error_response(exc)

    await _audit("delete_hunt", hunt_uid=uid,
                 detail=f"name={hunt_obj.name}")
    return failed, None


# --- Delete a round (organiser only) -----------------------------------------

@actions_bp.route("/tag_groups/<int:tag_group_id>", methods=["DELETE"])
@login_required
async def delete_tag_group(tag_group_id):
    """Delete a tag group. Body `keep_puzzles` (default true): keep every
    member puzzle's DB record/sheet/channel, deleting only the round's own
    target puzzle (or dedicated chat channel, for a target-less Group round)
    and relocating kept puzzles' channels into the hunt's general category;
    pass false to delete every member puzzle's DB record, sheet tab, and
    Discord channel too. Either way the group's Discord category and DB
    record are always deleted. Per-puzzle/channel failures are isolated.
    Returns failed_channels (names whose Discord channel could not be
    deleted or relocated) alongside ok:true so the caller can surface what
    remains. Body `expected_target_id` (required, int or null) is the target
    the dialog showed; if the group's target differs under the lock the reply
    is 409 target_changed and nothing is deleted. Organiser-gated, audited,
    board pushed."""
    ctx, hunt_obj, cog, guild, err = await _route_ctx(
        _visible_hunt_for_tag_group(tag_group_id), tier="organiser")
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None

    from bot.store import TagGroupJsonDb

    tag_group = TagGroupJsonDb.get_by_attr(id=tag_group_id)
    if tag_group is None:
        return jsonify({"error": "round_not_found"}), 404

    body = await request.get_json(silent=True) or {}
    keep_puzzles = bool(body.get("keep_puzzles", True))
    # The target the delete dialog showed (null: none), required like
    # make-target's: a target that changed after the dialog opened is already
    # in the read above, so comparing against that read would let it through.
    if "expected_target_id" not in body:
        return jsonify({"error": "invalid_expected_target_id"}), 400
    expected_target_id = body.get("expected_target_id")
    if expected_target_id is not None and (
            not isinstance(expected_target_id, int) or isinstance(expected_target_id, bool)):
        return jsonify({"error": "invalid_expected_target_id"}), 400

    confirmed_target = expected_target_id or 0

    async def _delete(fresh):
        # Under the group's locks (members + target + group_lock), on the group
        # re-read after the wait (G3): a make-target swap or promote that held
        # the locks first changed the target, and deleting with the copy read
        # above would delete the old target and orphan the new one.
        if (fresh.target_puzzle_id or 0) != confirmed_target:
            return "target_changed"
        return await cog.service.delete_round(
            guild, hunt_obj, fresh, keep_puzzles=keep_puzzles)

    try:
        failed_channels = await run_group_locked(tag_group_id, _delete, initial=tag_group)
    except (discord.RateLimited, discord.HTTPException) as exc:
        return _discord_error_response(exc)
    if failed_channels is GROUP_MISSING:
        return jsonify({"error": "round_not_found"}), 404
    if failed_channels is GROUP_BUSY:
        return jsonify({"error": "group_busy"}), 409
    if failed_channels == "target_changed":
        return jsonify({"error": "target_changed"}), 409

    await _audit("delete_round", hunt_uid=ctx["hunt"]["uid"],
                 detail=f"tag_group_id={tag_group_id} name={tag_group.name}")
    resp: dict[str, Any] = {"ok": True}
    if failed_channels:
        resp["failed_channels"] = failed_channels
    return jsonify(resp)


@actions_bp.route("/tag_groups/<int:tag_group_id>/rename", methods=["POST"])
@login_required
async def rename_tag_group(tag_group_id):
    """Rename a tag group + its Discord container(s), via the bot (mirrors
    !rename_group). GROUP ONLY — never renames the target puzzle. Organiser+ only."""
    ctx, hunt_obj, cog, guild, err = await _route_ctx(
        _visible_hunt_for_tag_group(tag_group_id), tier="organiser")
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None

    body = await request.get_json(silent=True) or {}
    new_name = (body.get("name") or "").strip()
    if not new_name:
        return jsonify({"error": "empty_name"}), 400

    from bot.store import TagGroupJsonDb

    if TagGroupJsonDb.check_duplicates_in_hunt(
            new_name, hunt_obj, exclude_group_id=tag_group_id):
        return jsonify({"error": "duplicate_name"}), 400

    tag_group = TagGroupJsonDb.get_by_attr(id=tag_group_id)
    if tag_group is None:
        return jsonify({"error": "round_not_found"}), 404

    try:
        await cog.service.rename_group(guild, hunt_obj, tag_group, new_name)
    except (discord.RateLimited, discord.HTTPException) as exc:
        return _discord_error_response(exc)

    await _audit("rename_group", hunt_uid=ctx["hunt"]["uid"],
                 detail=f"tag_group_id={tag_group_id} name={new_name}")
    return jsonify({"ok": True})


@actions_bp.route("/tag_groups/<int:tag_group_id>/priority", methods=["POST"])
@login_required
async def set_group_priority(tag_group_id):
    """Set a group's priority: its target's, or a plain group's own (mirrors
    !priority in its general chat). Body: {"priority": one of PRIORITIES, or
    "follow"}. Open to any hunt member, as a puzzle's is."""
    ctx, hunt_obj, cog, guild, err = await _route_ctx(
        _visible_hunt_for_tag_group(tag_group_id))
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None

    body = await request.get_json(silent=True)
    value = body.get("priority") if isinstance(body, dict) else None
    if not isinstance(value, str):
        return jsonify({"error": "bad_priority"}), 400

    try:
        async with group_target_lock(tag_group_id) as tag_group:
            if tag_group is None:
                return jsonify({"error": "round_not_found"}), 404
            await cog.service.set_group_priority(hunt_obj, tag_group, value)
    except PriorityRefused as exc:
        return _priority_refused(exc)
    await _audit("group_priority", hunt_uid=ctx["hunt"]["uid"],
                 detail=f"tag_group_id={tag_group_id} priority={value.strip().lower()}")
    return jsonify({"ok": True})


@actions_bp.route("/tag_groups/<int:tag_group_id>/expected_feeding_answers", methods=["POST"])
@login_required
async def set_expected_feeding_answers(tag_group_id):
    """Set how many answers a metapuzzle expects to be fed (mirrors !feeders N).

    Body: {"count": 1..50 | null, "guess": bool}. count=null clears it
    (unknown); guess=true records a non-null count as a guess ("?"). Open to
    any hunt member — matching is a whole-team job."""
    ctx, hunt_obj, cog, guild, err = await _route_ctx(
        _visible_hunt_for_tag_group(tag_group_id))
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None

    body = await request.get_json(silent=True)
    if not isinstance(body, dict) or "count" not in body:
        # null is meaningful here (clear), so an absent key must not mean it.
        return jsonify({"error": "bad_count"}), 400
    count = body["count"]
    if count is not None and (
            isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= 50):
        return jsonify({"error": "bad_count"}), 400
    guess = bool(body.get("guess")) and count is not None

    from bot.store import TagGroupJsonDb

    tag_group = TagGroupJsonDb.get_by_attr(id=tag_group_id)
    if tag_group is None:
        return jsonify({"error": "round_not_found"}), 404

    try:
        await cog.service.set_expected_feeding_answers(
            hunt_obj, tag_group, count, confirmed=not guess,
            by=_display_name(current_user() or {}))
    except ValueError as exc:
        if str(exc) == "below_minis":
            return jsonify({
                "error": "below_minis",
                "message": below_minis_message(
                    cog.service.group_mini_total(hunt_obj, tag_group)),
            }), 409
        return jsonify({"error": "not_a_metapuzzle"}), 400
    except (discord.RateLimited, discord.HTTPException) as exc:
        return _discord_error_response(exc)

    await _audit("expected_feeding_answers", hunt_uid=ctx["hunt"]["uid"],
                 detail=f"tag_group_id={tag_group_id} count={count}{'?' if guess else ''}")
    return jsonify({"ok": True})


@actions_bp.route("/tag_groups/<int:tag_group_id>/change-type", methods=["POST"])
@login_required
async def change_group_type(tag_group_id):
    """Change a tag group's type (Metapuzzle/Capstone/Runaround/Group), keyed on
    the group. Organiser-gated (matches delete/rename). Group-menu equivalent of
    the puzzle-keyed convert bang commands.

    Body {"type": "<label>", "on_target"?: "keep"|"delete",
    "expected_target_id"?: int, "kept_puzzle_id"?: int, "new_target"?: bool}.
    A plain group that gets a type with a target takes the member the preview
    offered ("kept") as that target; "new_target" asks for a new puzzle
    instead, "kept_puzzle_id" names the one the dialog showed, and with neither
    the offered one is used. A choice that no longer applies is 409
    choice_changed and nothing changes. When a plain group got its target, the
    reply's "target" is {"id", "name", "new"}: the puzzle used, and whether it
    was made for this. "on_target" is what happens to the group's target
    when it becomes a plain Group: kept as an ordinary puzzle (the default), or
    deleted. "delete" must name the puzzle the dialog showed: when that is no
    longer the target, 409 target_changed and nothing changes. The reply has
    "deleted" (whether the puzzle went) only when a delete was tried."""
    from bot.core.puzzle_service import GROUP_TYPES, GROUP_TYPE_INPUT_ALIASES
    ctx, hunt_obj, cog, guild, err = await _route_ctx(
        _visible_hunt_for_tag_group(tag_group_id), tier="organiser")
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None

    body = await request.get_json(silent=True) or {}
    raw_type = body.get("type") or ""
    new_type = GROUP_TYPE_INPUT_ALIASES.get(raw_type, raw_type)
    if new_type not in GROUP_TYPES:
        return jsonify({"error": "invalid_type"}), 400
    on_target = body.get("on_target", "keep")
    if on_target not in ("keep", "delete"):
        return jsonify({"error": "invalid_on_target"}), 400
    deleting = new_type == "Group" and on_target == "delete"
    expected_target_id = body.get("expected_target_id")
    if deleting and (not isinstance(expected_target_id, int)
                     or isinstance(expected_target_id, bool)):
        return jsonify({"error": "invalid_expected_target_id"}), 400
    kept_puzzle_id = body.get("kept_puzzle_id")
    if kept_puzzle_id is not None and (not isinstance(kept_puzzle_id, int)
                                       or isinstance(kept_puzzle_id, bool)):
        return jsonify({"error": "invalid_kept_puzzle_id"}), 400
    new_target = body.get("new_target", False)
    if not isinstance(new_target, bool) or (new_target and kept_puzzle_id is not None):
        return jsonify({"error": "invalid_new_target"}), 400
    choice: dict[str, Any] = {}
    if kept_puzzle_id is not None:
        choice["kept_puzzle_id"] = kept_puzzle_id
    if new_target:
        choice["new_target"] = True

    from bot.store import PuzzleJsonDb, TagGroupJsonDb
    tag_group = TagGroupJsonDb.get_by_attr(id=tag_group_id)
    if tag_group is None:
        return jsonify({"error": "round_not_found"}), 404

    warning = None
    deleted = deleting   # a clean return means it went
    summary = None  # stays None if convert_tag_group_type raises SheetRefreshError
    # A plain group that gets a target: the group as converted, and who was in it
    # before, so the reply can name the puzzle used and say whether it is new.
    promoted: Any = None
    members_before: set[int] = set()
    already: Any = None   # the group as last read under the lock, for GROUP_DONE

    def _done(group):
        nonlocal already
        already = group
        return group_type_done(group, new_type)

    async def _convert(fresh):
        # Runs under the group's locks on the re-read group: a second click on
        # "Metapuzzle" must see what the first left, not promote from a stale copy.
        nonlocal summary, promoted
        if deleting and fresh.target_puzzle_id != expected_target_id:
            return "target_changed"
        if new_type != "Group" and not fresh.target_puzzle_id:
            promoted = fresh
            members_before.update(
                p.id for p in PuzzleJsonDb.get_all_from_tag_group(fresh.id))
        _group, summary = await cog.service.convert_tag_group_type(
            guild, hunt_obj, fresh, new_type, on_target=on_target, **choice)

    try:
        # Target + every member, in ONE sorted acquisition (H5), matching the
        # puzzle-keyed convert routes and the delete/archive edges.
        # convert_tag_group_type -> convert_to_type -> bulk_re_edge mutates every
        # member and takes no lock of its own, so this is the only acquisition.
        outcome = await run_group_locked(
            tag_group_id, _convert, initial=tag_group, target_minis=deleting,
            done=_done)
        if outcome is GROUP_MISSING:
            return jsonify({"error": "round_not_found"}), 404
        if outcome is GROUP_BUSY:
            return jsonify({"error": "group_busy"}), 409
        # A group already plain has no target left to delete.
        if outcome == "target_changed" or (outcome is GROUP_DONE and deleting):
            return jsonify({"error": "target_changed"}), 409
        if outcome is GROUP_DONE:
            target_id = already.target_puzzle_id
            # Someone else got there first: no new puzzle was made for this
            # request, and theirs may not be the one chosen.
            if new_target or (kept_puzzle_id is not None and target_id != kept_puzzle_id):
                return jsonify({"error": "choice_changed"}), 409
            resp: dict[str, Any] = {"ok": True, "summary": f"no change (already {new_type})"}
            target = PuzzleJsonDb.get_by_attr(id=target_id) if target_id else None
            if target is not None:
                resp["target"] = {"id": target.id, "name": target.name, "new": False}
            return jsonify(resp)
    # SheetRefreshError subclasses RuntimeError, so it must be caught first —
    # otherwise a stale-sheet warning would be misreported as a 400 error.
    except SheetRefreshError as exc:
        warning = str(exc)
        deleted = exc.old_target_deletion is not None and exc.old_target_deletion.deleted
    except RuntimeError as exc:
        status = 409 if str(exc) == "choice_changed" else 400
        return jsonify({"error": _error_slug(exc)}), status
    except (discord.RateLimited, discord.HTTPException) as exc:
        return _discord_error_response(exc)
    except HttpError:
        deleted = False   # raised before the delete, which is the last step
        # refresh_target re-raises the RAW Sheets error, so this route needs the
        # same catch its puzzle-keyed twin has: by the time a render fails the
        # retype is already committed, and a 500 here would both misreport a
        # saved mutation and skip the @pushes_board push (M7).
        logger.exception("change_group_type: sheet update failed for group %s",
                         tag_group_id)
        warning = "A sheet update failed; the change is saved. Use Rebuild to retry."

    await _audit("change_group_type", hunt_uid=ctx["hunt"]["uid"],
                 detail=f"tag_group_id={tag_group_id} type={new_type}"
                        + (f" on_target=delete puzzle_id={expected_target_id}"
                           if deleting else ""))
    resp = {"ok": True, "summary": summary}
    if warning:
        resp["warning"] = warning
    if promoted is not None and promoted.target_puzzle_id:
        target = PuzzleJsonDb.get_by_attr(id=promoted.target_puzzle_id)
        if target is not None:
            resp["target"] = {"id": target.id, "name": target.name,
                              "new": target.id not in members_before}
    if deleting:
        resp["deleted"] = deleted
    return jsonify(resp)


@actions_bp.route("/tag_groups/<int:tag_group_id>/change-type/preview", methods=["GET"])
@login_required
async def change_group_type_preview(tag_group_id):
    """Read-only facts for the Change type dialog. To a plain Group: its target,
    whether that may be deleted, and whether people have posted in its chat
    (looked up only when it may be deleted). From one: "kept", the member that
    would become the target (PuzzleService.kept_target_for), or null."""
    _ctx, _hunt, cog, guild, err = await _route_ctx(
        _visible_hunt_for_tag_group(tag_group_id), tier="organiser")
    if err:
        return err
    assert cog is not None

    from bot.store import PuzzleJsonDb, TagGroupJsonDb
    tag_group = TagGroupJsonDb.get_by_attr(id=tag_group_id)
    if tag_group is None:
        return jsonify({"error": "round_not_found"}), 404
    target = (PuzzleJsonDb.get_by_attr(id=tag_group.target_puzzle_id)
              if tag_group.target_puzzle_id else None)
    can_delete = target is not None and cog.service.can_delete_target(guild, tag_group)
    kept = None if tag_group.target_puzzle_id else cog.service.kept_target_for(tag_group)
    return jsonify({
        "kept": {"id": kept.id, "name": kept.name} if kept is not None else None,
        "target": {"id": target.id, "name": target.name} if target is not None else None,
        "can_delete": can_delete,
        "target_chat_used": can_delete and await cog.service.target_chat_used(guild, target),
    })


@actions_bp.route("/tag_groups/<int:tag_group_id>/make-target", methods=["POST"])
@login_required
async def make_group_target(tag_group_id):
    """Make a member puzzle its group's target (dashboard twin of !make_target).
    Organiser-gated. Body {"puzzle_id": int, "type"?: label, "old_target"?:
    "keep"|"remove"|"delete", "expected_target_id"?: int|null}: a bare Group
    needs "type"; a group that already has a target swaps it out, and
    "old_target" says whether the old target stays a member, leaves the group,
    or is deleted (channel, sheet and record; the modal confirms it).
    "expected_target_id" is the target the modal showed (null: none); when sent
    and the group's target has since changed, the choice is stale and nothing is
    done (409 target_changed). When the delete ran, the reply carries "deleted"
    (bool) and "delete_note" (the sentence to show; a failure says how to
    retry)."""
    from bot.core.puzzle_service import GROUP_TYPE_INPUT_ALIASES
    ctx, hunt_obj, cog, guild, err = await _route_ctx(
        _visible_hunt_for_tag_group(tag_group_id), tier="organiser")
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None

    body = await request.get_json(silent=True) or {}
    puzzle_id = body.get("puzzle_id")
    if not isinstance(puzzle_id, int) or isinstance(puzzle_id, bool):
        return jsonify({"error": "invalid_puzzle_id"}), 400
    old_target = body.get("old_target", "keep")
    if old_target not in ("keep", "remove", "delete"):
        return jsonify({"error": "invalid_old_target"}), 400
    raw_type = body.get("type")
    new_type = GROUP_TYPE_INPUT_ALIASES.get(raw_type, raw_type) if raw_type else None
    # Required (null: the modal showed no target): the dashboard always sends
    # it, and the stale-choice guard below only works when it is present.
    if "expected_target_id" not in body:
        return jsonify({"error": "invalid_expected_target_id"}), 400
    expected_target_id = body.get("expected_target_id")
    if expected_target_id is not None and (
            not isinstance(expected_target_id, int) or isinstance(expected_target_id, bool)):
        return jsonify({"error": "invalid_expected_target_id"}), 400

    from bot.store import PuzzleJsonDb, TagGroupJsonDb
    tag_group = TagGroupJsonDb.get_by_attr(id=tag_group_id)
    if tag_group is None:
        return jsonify({"error": "round_not_found"}), 404

    warning = None
    summary = None  # stays None if make_group_target raises SheetRefreshError
    deletion = None  # the old target's delete outcome ("delete" only)

    async def _make(fresh):
        # Under the group's locks, on the re-read group AND a re-read puzzle: a
        # second click must see what the first left (-> already_target), not
        # promote from a stale copy.
        nonlocal summary, deletion
        # The target moved on while the user was choosing (the bang twin's
        # guard): a stale choice must not swap out a puzzle they never saw.
        if (fresh.target_puzzle_id or 0) != (expected_target_id or 0):
            return "target_changed"
        current = PuzzleJsonDb.get_by_attr(id=puzzle_id)
        if current is None:
            return "puzzle_missing"
        _group, summary, deletion = await cog.service.make_group_target(
            guild, hunt_obj, fresh, current, new_type=new_type, old_target=old_target)
        return "ok"

    try:
        outcome = await run_group_locked(
            tag_group_id, _make, extra_ids=frozenset({puzzle_id}), initial=tag_group,
            target_minis=old_target == "delete")
        if outcome is GROUP_MISSING:
            return jsonify({"error": "round_not_found"}), 404
        if outcome is GROUP_BUSY:
            return jsonify({"error": "group_busy"}), 409
        if outcome == "puzzle_missing":
            return jsonify({"error": "puzzle_not_found"}), 404
        if outcome == "target_changed":
            return jsonify({"error": "target_changed"}), 409
    # SheetRefreshError subclasses RuntimeError, so it must be caught first: the
    # change is committed, only a sheet is stale.
    except SheetRefreshError as exc:
        warning = str(exc)
        deletion = exc.old_target_deletion
    except RuntimeError as exc:
        return jsonify({"error": _error_slug(exc)}), 400
    except (discord.RateLimited, discord.HTTPException) as exc:
        return _discord_error_response(exc)
    except HttpError:
        logger.exception("make_group_target: sheet update failed for group %s",
                         tag_group_id)
        warning = "A sheet update failed; the change is saved. Use Rebuild to retry."

    await _audit("make_group_target", hunt_uid=ctx["hunt"]["uid"],
                 detail=f"tag_group_id={tag_group_id} puzzle_id={puzzle_id} "
                        f"old_target={old_target}")
    resp: dict[str, Any] = {"ok": True, "summary": summary}
    if warning:
        resp["warning"] = warning
    # Only when the delete ran: whether the old target really went, and the
    # sentence to show (a failure says how to retry).
    if deletion is not None:
        resp["deleted"] = deletion.deleted
        resp["delete_note"] = deletion.note
    return jsonify(resp)


# --- Give a meta its own Discord category / fold it back (organiser only) ----
#
# Dashboard twins of !extract_target_to_category and !consolidate_to (user,
# 2026-11-20: reverses the earlier bang-only call, because a Discord-only
# command was hard to find). Both share the service seams with the bang
# commands; the previews exist so the confirm modals can say exactly what moves.

async def _category_route_ctx(tag_group_id):
    """(ctx, hunt, cog, guild, meta, err) for the category routes: organiser
    tier, a live guild (these only move Discord channels), and a group that has
    a target — extract/fold only apply to metas/capstones/runarounds."""
    ctx, hunt_obj, cog, guild, err = await _route_ctx(
        _visible_hunt_for_tag_group(tag_group_id), tier="organiser")
    if err:
        return None, None, None, None, None, err
    if guild is None:
        return None, None, None, None, None, (jsonify({"error": "guild_unavailable"}), 503)

    from bot.store import TagGroupJsonDb

    meta = TagGroupJsonDb.get_by_attr(id=tag_group_id)
    if meta is None:
        return None, None, None, None, None, (jsonify({"error": "round_not_found"}), 404)
    if not meta.has_target:
        return None, None, None, None, None, (jsonify({"error": "not_a_meta"}), 400)
    return ctx, hunt_obj, cog, guild, meta, None


@actions_bp.route("/tag_groups/<int:tag_group_id>/extract-category/preview", methods=["GET"])
@login_required
async def extract_category_preview(tag_group_id):
    """Read-only preview for the extract confirm modal: which puzzles would move
    into the new category, which stay behind, and how many category slots the
    server has left. `own_category` is checked against the live guild."""
    _ctx, hunt_obj, cog, guild, meta, err = await _category_route_ctx(tag_group_id)
    if err:
        return err
    assert hunt_obj is not None and cog is not None and meta is not None

    from bot.core import category_layout
    from bot.store import PuzzleJsonDb

    try:
        moving = cog.service.extract_candidates(hunt_obj, meta)
    except RuntimeError as exc:
        return jsonify({"error": _error_slug(exc)}), 400
    moving_ids = {p.id for p in moving}
    staying = [p for p in PuzzleJsonDb.get_all_from_tag_group(meta.id)
               if p.id not in moving_ids]
    return jsonify({
        "own_category": category_layout.primary_category(guild, meta) is not None,
        "free_category_slots": cog.service.free_category_slots(guild),
        "moving": [{"id": p.id, "name": p.name} for p in moving],
        "staying": [{"id": p.id, "name": p.name} for p in staying],
    })


@actions_bp.route("/tag_groups/<int:tag_group_id>/extract-category", methods=["POST"])
@login_required
async def extract_category(tag_group_id):
    """Give this meta its own Discord category (mirrors !extract_target_to_category):
    its target and exclusive feeders move into a new category cloned from the
    hunt's template. Refusals come back as 400 slugs (already_own_category,
    no_category_space, no_template_category, no_target_puzzle)."""
    ctx, hunt_obj, cog, guild, meta, err = await _category_route_ctx(tag_group_id)
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None and meta is not None

    unfinished: list[str] = []
    try:
        async with puzzles_lock([meta.target_puzzle_id]):
            category = await cog.service.extract_target_to_category(
                guild, hunt_obj, meta, warnings=unfinished)
    except RuntimeError as exc:
        return jsonify({"error": _error_slug(exc)}), 400
    except (discord.RateLimited, discord.HTTPException) as exc:
        return _discord_error_response(exc)

    await _audit("extract_target_to_category", hunt_uid=ctx["hunt"]["uid"],
                 detail=f"tag_group_id={tag_group_id} category={category.name}")
    # 13 December rule 1's offer, accepted in the dialog: a file of its own
    # too, when its sheet is in a file it shares with another group. Its link
    # changes, so it is only ever done when asked. A refusal does not undo the
    # category: it comes back beside the success.
    own_file = None
    body = await request.get_json(silent=True) or {}
    if body.get("own_file") is True and (
            cog.service.groups_sharing_file(hunt_obj, meta)
            or cog.service.target_is_a_hunt_tab(hunt_obj, meta) is True):
        from bot.core import sheet_ops
        from bot.core.refusals import sheet_move_refusal

        result = await sheet_ops.group_own_file(cog.service, hunt_obj, tag_group_id)
        own_file = ({"ok": True, "url": result.get("url")} if result["ok"] else
                    {"ok": False, "error": result["reason"],
                     "message": sheet_move_refusal(result["reason"])})
    reply = {"ok": True, "category_name": category.name}
    if own_file is not None:
        reply["own_file"] = own_file
    if unfinished:
        reply["warning"] = " ".join(unfinished)
    return jsonify(reply)


@actions_bp.route("/tag_groups/<int:tag_group_id>/consolidate", methods=["POST"])
@login_required
async def consolidate_category(tag_group_id):
    """Fold this meta into another group's category (mirrors !consolidate_to).
    Body {"destination_tag_group_id": int, "force": bool}. Without force, a fold
    that would push the destination past its soft limit is refused with 409
    would_overflow so the modal can ask again (the bang command's force retry)."""
    ctx, hunt_obj, cog, guild, meta, err = await _category_route_ctx(tag_group_id)
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None and meta is not None

    body = await request.get_json(silent=True) or {}
    try:
        dest_id = int(body.get("destination_tag_group_id") or 0)
    except (TypeError, ValueError):
        dest_id = 0
    force = bool(body.get("force", False))
    move_placed = bool(body.get("move_placed_sheets", False))

    from bot.store import TagGroupJsonDb

    dest = TagGroupJsonDb.get_by_attr(id=dest_id) if dest_id else None
    if dest is None or dest.hunt_id != meta.hunt_id:
        return jsonify({"error": "bad_destination"}), 400
    if dest.id == meta.id:
        return jsonify({"error": "same_group"}), 400

    unfinished: list[str] = []
    try:
        async with puzzles_lock([meta.target_puzzle_id]):
            await cog.service.consolidate_to(
                guild, hunt_obj, meta, dest, force=force, warnings=unfinished)
    except FoldRefused as exc:
        return jsonify({"error": str(exc), "message": exc.message}), 400
    except RuntimeError as exc:
        if str(exc) == "would_overflow":
            return jsonify({"error": "would_overflow"}), 409
        return jsonify({"error": _error_slug(exc)}), 400
    except (discord.RateLimited, discord.HTTPException) as exc:
        return _discord_error_response(exc)

    await _audit("consolidate_to", hunt_uid=ctx["hunt"]["uid"],
                 detail=f"tag_group_id={tag_group_id} destination={dest.id} force={force}")
    # The sheets follow where the destination has a file (13 December rule 5).
    # In the background, as collect-sheets: a big group takes minutes. The
    # summary goes to the hunt's general channel.
    sheets = len(cog.service.fold_sheet_candidates(
        hunt_obj, meta, dest, move_placed=move_placed))
    if sheets:
        from bot.core import sheet_ops
        from bot.core.refusals import fold_sheets_summary

        async def _run():
            try:
                result = await sheet_ops.fold_sheets(
                    cog.service, hunt_obj, tag_group_id, dest.id, move_placed=move_placed)
            except Exception:
                logger.exception("consolidate: carrying sheets of group %s failed",
                                 tag_group_id)
                result = {"ok": False, "reason": "error"}
            send = getattr(guild.get_channel(hunt_obj.channel_id)
                           if guild is not None and hunt_obj.channel_id else None,
                           "send", None)
            text = fold_sheets_summary(result)
            if send is not None and text:
                try:
                    await send(text, allowed_mentions=discord.AllowedMentions.none())
                except Exception:
                    logger.exception("consolidate: could not post the sheets summary")

        task = asyncio.create_task(_run())
        _SHEET_TASKS.add(task)
        task.add_done_callback(_SHEET_TASKS.discard)
    reply = {"ok": True, "destination_name": dest.name, "sheets": sheets}
    if unfinished:
        reply["warning"] = " ".join(unfinished)
    return jsonify(reply)


# --- The deliberate sheet moves (organiser only; sheet engine stage 4) --------
#
# Dashboard twins of !move_sheet_to, !own_file and !collect_sheets. The locked
# runs are bot/core/sheet_ops.py, the same functions the bang commands call, so
# a control and its command hold the same puzzle locks. These routes hold none.

def _sheet_move_refused(result):
    from bot.core.refusals import sheet_move_refusal
    return jsonify({"error": result["reason"],
                    "message": sheet_move_refusal(result["reason"]),
                    "file_made": bool(result.get("file_made"))}), 400


@actions_bp.route("/puzzles/<int:puzzle_id>/sheet/move", methods=["POST"])
@login_required
async def move_sheet_into_group(puzzle_id):
    """Move this puzzle's sheet into a group's file (mirrors !move_sheet_to).
    Body {"tag_group_id": int}. Its link changes; the reply carries the new one.
    Refusals come back as 400 slugs with a sentence in `message`."""
    ctx, hunt_obj, cog, _guild, err = await _route_ctx(
        _visible_hunt_for_puzzle(puzzle_id), tier="organiser")
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None
    body = await request.get_json(silent=True) or {}
    try:
        group_id = int(body.get("tag_group_id") or 0)
    except (TypeError, ValueError):
        group_id = 0
    if not group_id:
        return jsonify({"error": "bad_group"}), 400

    from bot.core import sheet_ops

    result = await sheet_ops.move_into_group(cog.service, hunt_obj, puzzle_id, group_id)
    if not result["ok"]:
        return _sheet_move_refused(result)
    await _audit("move_sheet_to", hunt_uid=ctx["hunt"]["uid"],
                 detail=f"puzzle_id={puzzle_id} tag_group_id={group_id}")
    return jsonify({"ok": True, "url": result.get("url"), "group": result.get("group"),
                    "file_made": bool(result.get("file_made"))})


@actions_bp.route("/puzzles/<int:puzzle_id>/sheet/own", methods=["POST"])
@login_required
async def give_sheet_own_file(puzzle_id):
    """Give this puzzle a file of its own again (mirrors !own_file)."""
    ctx, hunt_obj, cog, _guild, err = await _route_ctx(
        _visible_hunt_for_puzzle(puzzle_id), tier="organiser")
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None

    from bot.core import sheet_ops

    result = await sheet_ops.own_file_again(cog.service, hunt_obj, puzzle_id)
    if not result["ok"]:
        return _sheet_move_refused(result)
    await _audit("own_file", hunt_uid=ctx["hunt"]["uid"], detail=f"puzzle_id={puzzle_id}")
    return jsonify({"ok": True, "url": result.get("url")})


def _collect_summary(result) -> str:
    """What a finished collect says in the hunt's general channel."""
    from bot.core.refusals import sheet_move_refusal
    if not result["ok"]:
        return f":x: The group's sheets were not collected. {sheet_move_refusal(result['reason'])}"
    n = len(result["moved"])
    lines = [f":white_check_mark: Collected {n} sheet{'s' if n != 1 else ''} into "
             f"**{result['group']}**'s file: {result['file_url']}"]
    lines.extend(f":warning: **{f['name']}** was not moved. {sheet_move_refusal(f['reason'])}"
                 for f in result["failed"])
    return "\n".join(lines)


@actions_bp.route("/tag_groups/<int:tag_group_id>/collect-sheets", methods=["POST"])
@login_required
async def collect_group_sheets(tag_group_id):
    """Put every puzzle of this group into the group's one spreadsheet (mirrors
    !collect_sheets). A group of thirty takes minutes, so it runs in the
    background: this replies 202 with how many sheets will move, the board
    follows each one as it lands, and the summary (with anything that did not
    move) is posted in the hunt's general channel. Running it again picks up
    whatever a restart left behind."""
    ctx, hunt_obj, cog, guild, err = await _route_ctx(
        _visible_hunt_for_tag_group(tag_group_id), tier="organiser")
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None

    from bot.core import sheet_ops
    from bot.store import TagGroupJsonDb

    group = TagGroupJsonDb.get_by_attr(id=tag_group_id)
    if group is None:
        return jsonify({"error": "round_not_found"}), 404
    count = len(cog.service.collect_candidates(hunt_obj, group))

    async def _run():
        try:
            result = await sheet_ops.collect_group(cog.service, hunt_obj, tag_group_id)
        except Exception:
            logger.exception("collect-sheets: group %s failed", tag_group_id)
            result = {"ok": False, "reason": "error"}
        channel = guild.get_channel(hunt_obj.channel_id) \
            if guild is not None and hunt_obj.channel_id else None
        # A hunt's general channel is a text channel; anything else cannot be
        # posted to.
        send = getattr(channel, "send", None)
        if send is not None:
            try:
                await send(_collect_summary(result),
                           allowed_mentions=discord.AllowedMentions.none())
            except Exception:
                logger.exception("collect-sheets: could not post the summary for group %s",
                                 tag_group_id)

    task = asyncio.create_task(_run())
    _SHEET_TASKS.add(task)
    task.add_done_callback(_SHEET_TASKS.discard)
    await _audit("collect_sheets", hunt_uid=ctx["hunt"]["uid"],
                 detail=f"tag_group_id={tag_group_id} sheets={count}")
    return jsonify({"ok": True, "started": True, "sheets": count,
                    "group": group.name}), 202


# --- Guild settings (admin only) ---------------------------------------------

# Whitelisted `guilds` columns the dashboard may write. Deliberately excludes
# guild_id/guild_name/id: those mirror Discord and are maintained by the join
# handler, not by hand.
_GUILD_SETTINGS_KEYS = {
    "discord_bot_channel", "drive_parent_id",
    "discord_use_voice_channels", "website_url", "template_link",
    "multi_team_category", "archive_category",
}
_GUILD_ROLE_KEYS = {"admin_role_ids", "organiser_role_ids"}
# A hub's emoji for its team servers (bot/core/setup_emoji.py): the pinned names
# as a list, and the fill number. Web equivalent of !set_setup_emoji /
# !set_setup_emoji_fill / !show_setup_emoji.
_GUILD_EMOJI_KEYS = {"setup_emoji", "setup_emoji_fill"}


def _role_ids_out(raw):
    """A stored comma-separated id column as a list of STRINGS.

    Every Discord id leaves this module as a string: snowflakes are 64-bit and
    exceed JavaScript's safe integer range, so a JSON number silently loses
    precision in the browser.
    """
    return [part.strip() for part in str(raw or "").split(",") if part.strip()]


async def _guild_settings_ctx(guild_id):
    """Resolve (guild_row, guild, settings) for an admin-gated guild route, or an
    error tuple. `guild_id` is the `guilds.id` row id the /api/guilds list uses,
    not the Discord snowflake."""
    guilds_map = await web_data.get_guilds_map()
    row = guilds_map.get(guild_id)
    if row is None:
        return None, (jsonify({"error": "guild_not_found"}), 404)
    snowflake = row["guild_snowflake"]
    perm = await require_admin(snowflake)
    if perm:
        return None, perm
    guild = bot_app().bot.get_guild(int(snowflake)) if snowflake else None
    if guild is None:
        return None, (jsonify({"error": "bot_unavailable"}), 503)
    settings = GuildSettingsDb.get(snowflake)
    if settings is None:
        return None, (jsonify({"error": "guild_not_found"}), 404)
    return (row, guild, settings), None


# --- Team-server setup (owner or Admin tier there, or a hub admin) ----------

async def _team_setup_ctx(guild_id):
    """Resolve (guild_row, guild, actor, requester) for the setup routes, or an
    error tuple.

    Not require_admin: a freshly cloned server's owner usually holds no `mod`
    yet, so the gate is !setup_server's own -- the server's owner, or anyone
    holding the Admin tier there. Then *actor* is that member and *requester*
    is None.

    Failing that, a hub admin who isn't (an admin) in the server may still set
    it up -- setup is often done from the generic account while the mod is
    logged in to the dashboard as themselves. Then *actor* is the server's
    owner (it seeds the team role) and *requester* is the dashboard user;
    the routes must still check _hub_eligible for each hub, so only a hub the
    owner owns or is an admin of can be used."""
    from bot.core import role_gate
    guilds_map = await web_data.get_guilds_map()
    row = guilds_map.get(guild_id)
    if row is None:
        return None, (jsonify({"error": "guild_not_found"}), 404)
    snowflake = row["guild_snowflake"]
    guild = bot_app().bot.get_guild(int(snowflake)) if snowflake else None
    if guild is None:
        return None, (jsonify({"error": "bot_unavailable"}), 503)
    user_id = int((current_user() or {}).get("id") or 0)
    try:
        member = await _guild_member(guild, user_id)
    except discord.HTTPException:
        return None, (jsonify({"error": "discord_unavailable"}), 503)
    if member is not None and (member.id == guild.owner_id or role_gate.member_holds_tier(
            {r.id for r in member.roles}, guild, ADMIN_ROLES)):
        return (row, guild, member, None), None
    refusal = (jsonify({"error": "not_a_member" if member is None else "not_admin"}), 403)
    try:
        owner = await _guild_member(guild, guild.owner_id)
    except discord.HTTPException:
        return None, (jsonify({"error": "discord_unavailable"}), 503)
    if owner is None:
        return None, refusal
    requester = discord.Object(id=user_id)
    for hub in _candidate_hubs(bot_app().bot, guild):
        if await _hub_eligible(hub, user_id, guild, owner_must_be_there=True):
            return (row, guild, owner, requester), None
    return None, refusal


def _candidate_hubs(bot, guild):
    """The bot's servers that *guild* could be set up under: not itself, not a
    team server already set up, and not one running a team hunt."""
    for hub in bot.guilds:
        if hub.id == guild.id:
            continue
        hub_settings = GuildSettingsDb.get(hub.id)
        if hub_settings is None or hub_settings.setup_complete_time is not None:
            continue
        if HuntJsonDb.live_team_hunt_for_guild(hub.id) is not None:
            continue
        yield hub


async def _guild_member(guild, user_id):
    """*user_id*'s Member on *guild*, or None. HTTPException propagates."""
    member = guild.get_member(user_id)
    if member is None:
        try:
            member = await guild.fetch_member(user_id)
        except discord.NotFound:
            member = None
    return member


async def _hub_eligible(hub, user_id, guild, *, owner_must_be_there):
    """Whether *user_id* may set *guild* up under *hub*: they hold the Admin
    tier there and, when *owner_must_be_there* (a requester outside *guild*),
    the server's owner owns *hub* or holds its Admin tier too. A Discord error counts as no."""
    from bot.core import hunt_archive, role_gate
    try:
        hub_user = await hunt_archive.hub_member(hub, user_id)
        if hub_user is None or not role_gate.member_holds_tier(
                {r.id for r in hub_user.roles}, hub, ADMIN_ROLES):
            return False
        if owner_must_be_there:
            return await hunt_archive.owner_runs_hub(hub, guild)
    except discord.HTTPException:
        return False
    return True


@actions_bp.route("/guilds/<int:guild_id>/setup", methods=["GET"])
@login_required
async def get_guild_setup(guild_id):
    """What the setup page needs: template problems, a prefill from a partly
    finished setup, and the hubs the viewer may set this server up under."""
    from bot.core import role_gate, role_panel, server_setup
    resolved, err = await _team_setup_ctx(guild_id)
    if err:
        return err
    assert resolved is not None
    _row, guild, member, requester = resolved
    user_id = (requester or member).id
    bot = bot_app().bot
    settings = GuildSettingsDb.get(guild.id)
    if settings is None:
        return jsonify({"error": "guild_not_found"}), 404

    hubs = []
    for hub in _candidate_hubs(bot, guild):
        if not await _hub_eligible(hub, user_id, guild,
                                   owner_must_be_there=requester is not None):
            continue
        admin_ids = role_gate.tier_role_ids(hub, ADMIN_ROLES)
        roles = sorted(
            (r for r in hub.roles
             if not r.is_default() and not r.managed and r.id not in admin_ids
             and r.name not in ORGANISER_ROLE_NAMES),
            key=lambda r: r.position, reverse=True)
        hubs.append({"id": str(hub.id), "name": hub.name,
                     "roles": [{"id": str(r.id), "name": r.name} for r in roles],
                     "multi_team_hunts": [
                         {"id": m["id"], "name": m["name"], "team_count": int(m["team_count"]),
                          "url": m.get("url") or "", "start_timestamp": m.get("start_timestamp")}
                         for m in MultiTeamDb.running_for_hub(hub.id)]})

    existing = None
    hunt = HuntJsonDb.get_by_attr(guild_id=guild_id)
    if hunt is not None:
        mt = MultiTeamDb.for_hunt(hunt.id)
        roster = (role_panel.find_roster_role(bot, hunt.roster_role_id)
                  if hunt.roster_role_id else None)
        existing = {
            "hub_id": str(roster.guild.id) if roster is not None else None,
            "roster_role_id": str(hunt.roster_role_id) if hunt.roster_role_id else None,
            "hunt_name": hunt.name,
            "hunt_url": hunt.url,
            "multi_team": ({"id": mt["multi_team_id"], "name": mt["name"]}
                           if mt is not None else None),
        }
    done = settings.setup_complete_time
    return jsonify({
        "template_problems": server_setup.template_problems(guild, settings),
        "already_set_up": done.isoformat() if done is not None else None,
        "existing": existing,
        "hunt_uid": hunt.uid if hunt is not None else None,
        "hubs": hubs,
    })


_SETUP_REQUIRED = {"hub_id", "roster_role_id", "hunt_name", "hunt_url"}
_SETUP_OPTIONAL = {"start_timestamp", "username", "password", "create_solved_sheet",
                   "send_invites", "sheet_mode", "multi_team", "team_name"}


def _snowflake_field(value):
    """An id sent as a string or an int, or None if it is neither."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


@actions_bp.route("/guilds/<int:guild_id>/setup", methods=["POST"])
@login_required
async def post_guild_setup(guild_id):
    """Run !setup_server's flow from the dashboard. A refusal or a stopped setup
    is a normal 200 outcome (`ok: false`); re-posting finishes a partial one."""
    from bot.core import server_setup, team_invites
    body = await request.get_json(silent=True) or {}
    missing = _SETUP_REQUIRED - set(body.keys())
    if missing:
        return jsonify({"error": "missing_keys", "required": sorted(missing)}), 400
    extra = set(body.keys()) - _SETUP_REQUIRED - _SETUP_OPTIONAL
    if extra:
        return jsonify({"error": "bad_keys", "unknown": sorted(extra)}), 400
    hub_id = _snowflake_field(body["hub_id"])
    roster_role_id = _snowflake_field(body["roster_role_id"])
    if hub_id is None:
        return jsonify({"error": "bad_value", "field": "hub_id"}), 400
    if roster_role_id is None:
        return jsonify({"error": "bad_value", "field": "roster_role_id"}), 400
    for key in ("hunt_name", "hunt_url", "username", "password"):
        value = body.get(key, "")
        if not isinstance(value, str) or (key in _SETUP_REQUIRED and not value.strip()):
            return jsonify({"error": "bad_value", "field": key}), 400
    raw_start = body.get("start_timestamp", 0)
    if isinstance(raw_start, bool) or not isinstance(raw_start, (int, float)):
        return jsonify({"error": "bad_value", "field": "start_timestamp"}), 400
    try:
        datetime.datetime.fromtimestamp(raw_start, tz=pytz.UTC)
        start_timestamp = int(raw_start)
    except (OverflowError, OSError, ValueError):
        return jsonify({"error": "bad_value", "field": "start_timestamp"}), 400
    for key in ("create_solved_sheet", "send_invites", "multi_team"):
        if not isinstance(body.get(key, False), bool):
            return jsonify({"error": "bad_value", "field": key}), 400
    sheet_mode = body.get("sheet_mode", DEFAULT_SHEET_MODE)
    if sheet_mode not in SHEET_MODES:
        return jsonify({"error": "bad_sheet_mode"}), 400
    if mode_uses_folder(sheet_mode) and body.get("create_solved_sheet", False):
        return jsonify({"error": "files_mode_no_solved_sheet"}), 409
    if _bad_team_name(body.get("team_name")):
        return jsonify(_BAD_TEAM_NAME), 400

    resolved, err = await _team_setup_ctx(guild_id)
    if err:
        return err
    assert resolved is not None
    _row, guild, member, requester = resolved
    if requester is not None:
        hub = next((h for h in _candidate_hubs(bot_app().bot, guild) if h.id == hub_id), None)
        if hub is None or not await _hub_eligible(hub, requester.id, guild,
                                                  owner_must_be_there=True):
            return jsonify({"error": "not_admin"}), 403
    cog = puzzles_cog()
    if cog is None:
        return jsonify({"error": "bot_unavailable"}), 503
    bot = bot_app().bot

    outcome = await server_setup.perform_setup(
        bot, cog.service, guild, member, hub_id, roster_role_id,
        body["hunt_name"], body["hunt_url"],
        start_timestamp=start_timestamp, username=body.get("username", ""),
        password=body.get("password", ""),
        create_solved_sheet=body.get("create_solved_sheet", False),
        sheet_mode=sheet_mode, multi_team=body.get("multi_team", False),
        team_name=body.get("team_name"),
        invites_by_dashboard=bool(body.get("send_invites")), via_dashboard=True,
        requester=requester)

    invites = None
    if outcome.ok and outcome.hunt is not None and body.get("send_invites"):
        # Paced, so it can take minutes: longer than this request may.
        team_invites.schedule_send(bot, guild, outcome.hunt)
        invites = ("Invites are going out now, one every couple of seconds. The report will "
                   "be posted in #bot-commands.")

    hunt_uid = outcome.hunt.uid if outcome.hunt is not None else None
    await _audit("setup_server", hunt_uid=hunt_uid,
                 detail=f"guild_id={guild_id} hub={hub_id} ok={outcome.ok}")
    return jsonify({"ok": outcome.ok, "lines": outcome.lines,
                    "error": outcome.error or None, "hunt_uid": hunt_uid,
                    "invites": invites})


def _team_hunt_out(hub, hunt, snowflake, bot, *, count=False):
    """The list/detail summary of one team hunt, plus the team guild when the bot
    can see it (running hunts only; an archived hunt's row lives on the hub)."""
    team_guild = (None if hunt.archived or snowflake is None
                  else bot.get_guild(int(snowflake)))
    here = None
    if count and team_guild is not None:
        here = sum(1 for m in team_guild.members if not m.bot)
    roster = hub.get_role(int(hunt.roster_role_id))
    out = {
        "uid": hunt.uid,
        "name": hunt.name,
        "team": hunt.team_name or (roster.name if roster else None),
        "archived": bool(hunt.archived),
        "team_server": team_guild.name if team_guild is not None else None,
        "on_server_count": here,
        "invited_waiting_count": 0,
        "multi_team": None,
    }
    mt = MultiTeamDb.for_hunt(hunt.id)
    if mt is not None:
        out["multi_team"] = {"id": mt["multi_team_id"], "name": mt["name"],
                             "completed": mt["completed_time"] is not None,
                             "archived": mt["archived_time"] is not None}
    return out, team_guild


async def _complete_response(hunt_obj, body):
    """Validate {"complete": bool}, run multi_team.set_complete and shape the reply
    (shared by the team-server and hub routes). Returns (response, complete)."""
    complete = (body or {}).get("complete")
    if not isinstance(complete, bool):
        return (jsonify({"error": "bad_value", "field": "complete"}), 400), None
    try:
        outcome = await multi_team.set_complete(bot_app().bot, hunt_obj, complete)
    except multi_team.MultiTeamRefused as exc:
        return (jsonify({"error": "refused", "message": str(exc)}), 409), None
    except Exception:
        logger.exception("set_complete(%s) failed for hunt %s", complete, hunt_obj.id)
        return (jsonify({"error": "hub_update_failed"}), 502), None
    return (jsonify({"ok": True, "changed": outcome.changed,
                     "message": outcome.message}), 200), (complete, outcome.changed)


@actions_bp.route("/guilds/<int:guild_id>/team-hunts", methods=["GET"])
@login_required
async def list_team_hunts(guild_id):
    """The hub's team hunts, running first. Admin only (as Server settings)."""
    resolved, err = await _guild_settings_ctx(guild_id)
    if err:
        return err
    assert resolved is not None
    _row, hub, _settings = resolved
    bot = bot_app().bot
    hunts = []
    team_rows = team_access.hub_team_hunts(hub, HuntJsonDb.team_hunts())
    invites = HuntInviteDb.for_hunts([h.id for h, _ in team_rows])
    for hunt, snowflake in team_rows:
        out, team_guild = _team_hunt_out(hub, hunt, snowflake, bot, count=True)
        here_ids = ({m.id for m in team_guild.members}
                    if team_guild is not None else set())
        out["invited_waiting_count"] = len(
            team_access.waiting(invites.get(hunt.id, []), here_ids))
        hunts.append(out)
    return jsonify({"hunts": hunts})


@actions_bp.route("/guilds/<int:guild_id>/team-hunts/<uid>", methods=["GET"])
@login_required
async def get_team_hunt(guild_id, uid):
    """One team hunt's access: on the server now, invited-not-arrived, history."""
    resolved, err = await _guild_settings_ctx(guild_id)
    if err:
        return err
    assert resolved is not None
    _row, hub, _settings = resolved
    bot = bot_app().bot
    hunt = HuntJsonDb.get_by_attr(uid=uid)
    if (hunt is None or not hunt.roster_role_id
            or hub.get_role(int(hunt.roster_role_id)) is None):
        return jsonify({"error": "hunt_not_found"}), 404
    snowflake = HuntJsonDb.guild_snowflake_for_hunt(hunt.id)
    out, team_guild = _team_hunt_out(hub, hunt, snowflake, bot)

    def name_of(user_id):
        for g in (hub, team_guild):
            m = g.get_member(user_id) if g is not None else None
            if m is not None:
                return m.display_name
        return None

    on_server = None
    team_role_missing = False
    if team_guild is not None:
        on_server = team_access.members_now(team_guild, hunt)
        team_role_missing = (not hunt.role_id
                             or team_guild.get_role(int(hunt.role_id)) is None)
    here_ids = {int(m["user_id"]) for m in on_server or []}
    waiting = team_access.waiting(HuntInviteDb.for_hunt(hunt.id), here_ids)
    for w in waiting:
        w["name"] = name_of(int(w["user_id"])) or w["user_id"]
    out["invited_waiting_count"] = len(waiting)
    if on_server is not None:
        out["on_server_count"] = len(on_server)
    return jsonify({
        "hunt": out,
        "bot_on_server": team_guild is not None,
        "team_role_missing": team_role_missing,
        "on_server": on_server,
        "invited_waiting": waiting,
        "history": team_access.history(HuntAccessLogDb.for_hunt(hunt.id), name_of),
    })


@actions_bp.route("/guilds/<int:guild_id>/team-hunts/<uid>/complete", methods=["POST"])
@login_required
async def post_team_hunt_complete(guild_id, uid):
    """Mark a team hunt finished (or not) from the hub. Admin only (as Server settings)."""
    resolved, err = await _guild_settings_ctx(guild_id)
    if err:
        return err
    assert resolved is not None
    _row, hub, _settings = resolved
    hunt = HuntJsonDb.get_by_attr(uid=uid)
    if (hunt is None or not hunt.roster_role_id
            or hub.get_role(int(hunt.roster_role_id)) is None):
        return jsonify({"error": "hunt_not_found"}), 404
    body = await request.get_json(silent=True)
    resp, done = await _complete_response(hunt, body)
    if done is not None:
        await _audit("hunt_complete", hunt_uid=hunt.uid,
                     detail=f"complete={done[0]} changed={done[1]}")
    return resp


@actions_bp.route("/guilds/<int:guild_id>/multi-team/<int:mt_id>/archive", methods=["POST"])
@login_required
async def post_multi_team_archive(guild_id, mt_id):
    """Archive a multi-team hunt's hub channels now, as !archive_multi_team does.
    Admin only (as Server settings). Runs in the background and posts its summary
    to the hub admin channel."""
    resolved, err = await _guild_settings_ctx(guild_id)
    if err:
        return err
    assert resolved is not None
    _row, hub, _settings = resolved
    mt = MultiTeamDb.get(mt_id)
    if mt is None or int(mt["hub_guild_id"]) != hub.id or mt["archived_time"] is not None:
        return jsonify({"error": "multi_team_not_found"}), 404
    body = await request.get_json(silent=True) or {}
    if body.get("confirm_name") != mt["name"]:
        return jsonify({"error": "confirm_mismatch"}), 400
    try:
        multi_team.ensure_no_teams_playing(mt_id)
    except multi_team.MultiTeamRefused as exc:
        return jsonify({"error": "teams_still_playing", "message": str(exc)}), 409

    from bot.core import hub_channel

    async def _run():
        summary = await multi_team.archive_multi_team(bot_app().bot, hub, mt_id)
        await hub_channel.post(hub, summary, allowed_mentions=discord.AllowedMentions.none())

    task = asyncio.create_task(_run())
    _ARCHIVE_TASKS.add(task)
    task.add_done_callback(_ARCHIVE_TASKS.discard)
    await _audit("multi_team_archive", detail=f"hub={hub.id} multi_team={mt_id}")
    return jsonify({"ok": True, "started": True}), 202


@actions_bp.route("/guilds/<int:guild_id>/settings", methods=["GET"])
@login_required
async def get_guild_settings(guild_id):
    """This guild's settings, its available roles, and each authorisation tier's
    state. Admin only — the same tier the equivalent bang commands need."""
    resolved, err = await _guild_settings_ctx(guild_id)
    if err:
        return err
    assert resolved is not None
    row, guild, settings = resolved

    user = current_user()
    assert user is not None  # @login_required
    your_role_ids = await resolve_member_role_ids(user["id"], row["guild_snowflake"])

    tiers = {}
    for key, names in (("admin", ADMIN_ROLES), ("organiser", ORGANISER_ROLE_NAMES)):
        tiers[key] = {
            "pinned": role_gate.tier_is_pinned(guild, names),
            "role_ids": sorted(str(i) for i in role_gate.tier_role_ids(guild, names)),
        }

    return jsonify({
        "guild": {
            "id": guild_id,
            "guild_snowflake": str(row["guild_snowflake"]),
            "guild_name": row["guild_name"],
        },
        "settings": {
            **{key: getattr(settings, key, None) for key in _GUILD_SETTINGS_KEYS},
            **{key: _role_ids_out(getattr(settings, key, None))
               for key in _GUILD_ROLE_KEYS},
            "setup_emoji": setup_emoji.names(settings),
            "setup_emoji_fill": setup_emoji.fill(settings),
        },
        "tiers": tiers,
        "roles": [{"id": str(r.id), "name": r.name} for r in guild.roles],
        # Suggestions for multi_team_category, in channel-list order.
        "categories": [c.name for c in sorted(guild.categories, key=lambda c: c.position)],
        # This server's custom emoji names: what setup_emoji may pin.
        "emoji": sorted({e.name for e in guild.emojis}, key=str.casefold),
        # A team server linked to a hub (!copy_emoji's own test): the page
        # offers "Copy emoji from the hub" only then.
        "can_copy_emoji": HuntJsonDb.live_team_hunt_for_guild(guild.id) is not None,
        "your_role_ids": sorted(str(i) for i in (your_role_ids or ())),
    })


@actions_bp.route("/guilds/<int:guild_id>/settings", methods=["PATCH"])
@login_required
async def patch_guild_settings(guild_id):
    """Update whitelisted guild settings, including the authorisation role ids.
    Admin only. Web equivalent of !update_settings + !set_admin_roles /
    !set_organiser_roles."""
    resolved, err = await _guild_settings_ctx(guild_id)
    if err:
        return err
    assert resolved is not None
    row, guild, settings = resolved

    body = await request.get_json(silent=True) or {}
    extra = set(body.keys()) - _GUILD_SETTINGS_KEYS - _GUILD_ROLE_KEYS - _GUILD_EMOJI_KEYS
    if extra:
        return jsonify({"error": "bad_keys", "unknown": sorted(extra)}), 400

    # The pinned emoji: a list of names, each an emoji this server has, as
    # !set_setup_emoji insists ([] clears it). The fill: 0 to 50.
    pinned = None
    if "setup_emoji" in body:
        raw = body["setup_emoji"]
        if not isinstance(raw, list) or not all(isinstance(n, str) for n in raw):
            return jsonify({"error": "bad_value", "field": "setup_emoji"}), 400
        pinned = setup_emoji.parse(", ".join(raw))
        unknown = setup_emoji.missing(guild, pinned)
        if unknown:
            return jsonify({"error": "unknown_emoji", "field": "setup_emoji",
                            "names": unknown}), 400
    fill = None
    if "setup_emoji_fill" in body:
        fill = setup_emoji.parse_fill(body["setup_emoji_fill"])
        if fill is None or isinstance(body["setup_emoji_fill"], str):
            return jsonify({"error": "bad_value", "field": "setup_emoji_fill"}), 400

    guild_role_ids = {r.id for r in guild.roles}
    parsed_roles = {}
    for key in _GUILD_ROLE_KEYS & set(body.keys()):
        value = body[key]
        if not isinstance(value, list):
            return jsonify({"error": "bad_value", "field": key}), 400
        try:
            ids = [int(str(v).strip()) for v in value if str(v).strip()]
        except ValueError:
            return jsonify({"error": "bad_value", "field": key}), 400
        # A role id from another server would gate the tier on something nobody
        # here can hold — an unrecoverable lockout for the admin tier.
        foreign = [i for i in ids if i not in guild_role_ids]
        if foreign:
            return jsonify({"error": "unknown_role",
                            "field": key,
                            "role_ids": [str(i) for i in foreign]}), 400
        parsed_roles[key] = ids

    # The template link is stored canonically; "" clears it.
    if "template_link" in body:
        raw = body["template_link"]
        if not isinstance(raw, str):
            return jsonify({"error": "bad_value", "field": "template_link"}), 400
        if raw.strip():
            canonical = template_link.normalise(raw)
            if canonical is None:
                return jsonify({"error": "bad_value", "field": "template_link"}), 400
            body["template_link"] = canonical
        else:
            body["template_link"] = ""

    # Category names (made if missing; "" = top level): where a hub puts its
    # multi-team hunts' channels, and where any server puts archive channels.
    for key in ("multi_team_category", "archive_category"):
        if key in body:
            raw = body[key]
            if not isinstance(raw, str) or len(raw.strip()) > 100:
                return jsonify({"error": "bad_value", "field": key}), 400
            body[key] = raw.strip()

    # Mirrors !set_admin_roles: pinning admin ids the caller does not hold leaves
    # nobody able to undo it. An EMPTY list is the documented revert-to-names
    # escape hatch, not a lockout.
    admin_ids = parsed_roles.get("admin_role_ids")
    if admin_ids:
        user = current_user()
        assert user is not None  # @login_required
        your_role_ids = await resolve_member_role_ids(user["id"], row["guild_snowflake"])
        if not (set(your_role_ids or ()) & set(admin_ids)):
            return jsonify({"error": "would_lock_you_out"}), 400

    # Load-modify-save: GuildSettingsDb.commit writes EVERY column, so building a
    # fresh row here would blank whatever this request didn't send.
    for key in _GUILD_SETTINGS_KEYS & set(body.keys()):
        setattr(settings, key, body[key])
    for key, ids in parsed_roles.items():
        setattr(settings, key, ",".join(str(i) for i in ids))
    if pinned is not None:
        settings.setup_emoji = setup_emoji.stored(pinned)
    if fill is not None:
        settings.setup_emoji_fill = fill
    GuildSettingsDb.commit(settings)

    await _audit("guild_settings", detail=f"guild_id={guild_id} keys={sorted(body)}")
    return jsonify({"ok": True})


@actions_bp.route("/guilds/<int:guild_id>/copy-emoji", methods=["POST"])
@login_required
async def post_guild_copy_emoji(guild_id):
    """Copy the hub's emoji to this team server again. Web equivalent of
    !copy_emoji, for the same servers (one linked to a hub by a running team
    hunt) and the Admin tier there. The copy runs in the background, as setup's
    does, and its summary is posted in the server's #bot-commands: Discord's
    emoji rate limit must never hold up this reply."""
    from bot.core import role_panel, server_setup
    resolved, err = await _guild_settings_ctx(guild_id)
    if err:
        return err
    assert resolved is not None
    _row, guild, _settings = resolved

    hunt = HuntJsonDb.live_team_hunt_for_guild(guild.id)
    if hunt is None:
        return jsonify({"error": "not_linked_to_hub"}), 409
    bot = bot_app().bot
    roster = role_panel.find_roster_role(bot, hunt.roster_role_id)
    hub = roster.guild if roster is not None else None
    hub_row = GuildSettingsDb.get(hub.id) if hub is not None else None
    if hub is None or hub_row is None:
        return jsonify({"error": "hub_unavailable", "message": (
            f"The bot can't find the hub for {hunt.name}: its hub role has been "
            "deleted, or the bot is no longer on the hub.")}), 503
    channel = discord.utils.get(guild.text_channels, name=server_setup.BOT_CHANNEL)
    if channel is None:
        return jsonify({"error": "no_bot_channel"}), 409
    # Checked here, before scheduling: a second copy would only post a second
    # summary, saying the first is still running.
    if setup_emoji.copying(guild.id):
        return jsonify({"error": "already_copying",
                        "message": setup_emoji.ALREADY_COPYING}), 409

    setup_emoji.schedule_copy(bot, hub, guild, hub_row, channel)
    await _audit("copy_emoji", detail=f"guild_id={guild_id} hub={hub.id}")
    return jsonify({"ok": True, "started": True, "hub": hub.name,
                    "channel": channel.name}), 202


# --- Reconcile (organiser only) ----------------------------------------------

@actions_bp.route("/hunts/<uid>/reconcile", methods=["POST"])
@login_required
async def reconcile(uid):
    """Run the reconcile workflow for a hunt.

    Query param `mode`:
      report       — dry-run only; returns actions+orphans, nothing is applied.
      apply        — apply non-destructive fixes (channel create/rename, tab create).
      apply-orphans — also delete orphan Discord channels/tabs (requires explicit
                      `confirmed_orphans` body field listing all orphan names).

    Query param `part` (optional; default `all`, both halves):
      discord      — channels and categories only; no Google Sheets or Drive call.
      sheets       — tabs, files and the apply-step refreshes only; no Discord change.
    It limits the orphan delete the same way.

    Returns {ok, part, actions, orphan_channels, orphan_tabs, stray_files,
    deleted, failed, kept_channels, kept_tabs, in_use_unknown, failures}.
    orphan_channels, orphan_tabs: what is still there. stray_files (files hunts)
    are reported only, never deleted. failed: how many the orphan delete could
    not delete. kept_channels, kept_tabs: how many of each it left because they
    belong to something now; in_use_unknown: it stopped because that could not
    be read.
    """
    ctx, hunt_obj, cog, guild, err = await _route_ctx(
        _visible_hunt_by_uid(uid), tier="organiser")
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None

    mode = request.args.get("mode", "report")
    if mode not in ("report", "apply", "apply-orphans"):
        return jsonify({"error": "invalid_mode", "valid": ["report", "apply", "apply-orphans"]}), 400
    part = request.args.get("part", PART_ALL)
    if part not in RECONCILE_PARTS:
        return jsonify({"error": "invalid_part", "valid": list(RECONCILE_PARTS)}), 400
    # A Sheets-only run never reads the guild (reconcile, delete_orphans), so
    # it still works while the bot cannot see the server.
    if guild is None and part != PART_SHEETS:
        return jsonify({"error": "guild_unavailable"}), 503

    body = await request.get_json(silent=True) or {}

    apply = mode in ("apply", "apply-orphans")
    report = await cog.service.reconcile(guild, hunt_obj, apply=apply, part=part)

    deleted = failed = 0
    if mode == "apply-orphans":
        confirmed = set(body.get("confirmed_orphans") or [])
        report_orphan_names = {name for _, name in report.orphan_channels} | \
                              {title for _, title in report.orphan_tabs}
        if not confirmed >= report_orphan_names:
            return jsonify({
                "error": "orphan_confirmation_mismatch",
                "expected": sorted(report_orphan_names),
            }), 400
        deleted, failed = await cog.service.delete_orphans(
            guild, hunt_obj, report, part=part)

    await _audit("reconcile", hunt_uid=uid,
                 detail=f"mode={mode}" + ("" if part == PART_ALL else f" part={part}"))
    return jsonify({
        "ok": True,
        "part": part,
        "actions": [{"kind": a.kind, "target": a.target, "detail": a.detail}
                    for a in report.actions],
        "orphan_channels": [{"id": cid, "name": name}
                            for cid, name in report.orphan_channels],
        "orphan_tabs": [{"id": sid, "title": title}
                        for sid, title in report.orphan_tabs],
        # Files hunts: files in the hunt's folders matching no puzzle --
        # reported, never deleted (not part of apply-orphans).
        "stray_files": [{"id": fid, "name": name, "url": spreadsheet_link(fid)}
                        for fid, name in report.stray_files],
        "failures": [{"target": t, "error": e} for t, e in report.failures],
        "deleted": deleted,
        "failed": failed,
        "kept_channels": len(report.in_use_channels),
        "kept_tabs": len(report.in_use_tabs),
        "in_use_unknown": report.in_use_unknown,
    })


# --- Media sweeper (organiser only) ------------------------------------------
#
# The bang-command pair is !media_stats / !media_sweep; both edges call the same
# bot/core/media_gc functions, so the numbers cannot drift apart.

async def _media_gc_ctx(uid):
    """(hunt_id, err) for a hunt whose media the current user may sweep."""
    ctx, err = await _visible_hunt_by_uid(uid)
    if err:
        return None, err
    assert ctx is not None
    if ctx["hunt"]["archived"]:
        return None, (jsonify({"error": "hunt_archived"}), 403)
    perm = await require_organiser(ctx["guild_snowflake"])
    if perm:
        return None, perm
    return ctx["hunt"]["id"], None


@actions_bp.route("/hunts/<uid>/media/stats", methods=["GET"])
@login_required
async def media_stats(uid):
    """Count this hunt's orphaned media. Report only — mutates nothing."""
    from bot.core import media_gc
    hunt_id, err = await _media_gc_ctx(uid)
    if err:
        return err
    assert hunt_id is not None
    orphans = media_gc.orphaned_media(hunt_id)
    return jsonify({
        "count": len(orphans),
        # A floor, not a total: media.size covers the original image only, never
        # its tile pyramid. The panel says "at least" for the same reason.
        "bytes": sum(m.size or 0 for m in orphans),
    })


@actions_bp.route("/hunts/<uid>/media/sweep", methods=["POST"])
@login_required
async def media_sweep(uid):
    """Delete this hunt's orphaned media, their files and their tiles."""
    from bot.core import media_gc
    hunt_id, err = await _media_gc_ctx(uid)
    if err:
        return err
    assert hunt_id is not None
    # sweep() is synchronous filesystem teardown — an rmtree per row, and one
    # pyramid alone is ~940 files. Run it off the loop the Discord gateway
    # shares, as the tiling and crop paths already do.
    stats = await asyncio.to_thread(media_gc.sweep, hunt_id)
    await _audit("sweep_media", hunt_uid=uid,
                 detail=f"count={stats.count} bytes={stats.bytes_freed}")
    return jsonify({"ok": True, "count": stats.count, "bytes": stats.bytes_freed})


# --- Rebuild a meta roll-up sheet (organiser only) --------------------------

@actions_bp.route("/rollups/<int:tag_group_id>/rebuild", methods=["POST"])
@login_required
async def rebuild_rollup(tag_group_id):
    """Rebuild one meta group's roll-up sheet, clearing its stale badge on success.
    Keyed on tag_group_id (a rollup is per group); organiser-gated via the group's hunt.
    Serialization is handled inside refresh_target's per-group rollup lock."""
    ctx, hunt_obj, cog, _guild, err = await _route_ctx(
        _visible_hunt_for_tag_group(tag_group_id), tier="organiser")
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None

    from bot.store import TagGroupJsonDb

    target_group = TagGroupJsonDb.get_by_attr(id=tag_group_id)
    if target_group is None:
        return jsonify({"error": "round_not_found"}), 404

    try:
        await cog.service.refresh_target(hunt_obj, target_group)
    except (discord.RateLimited, discord.HTTPException) as exc:
        return _discord_error_response(exc)
    except Exception:
        # refresh_target has already re-badged last_ok=0; report the failure so the
        # SPA can toast and leave the badge in place for another retry.
        logger.exception("rebuild: refresh failed for group %s", tag_group_id)
        return jsonify({"ok": False, "error": "internal_error"})
    await _audit("rebuild_rollup", hunt_uid=ctx["hunt"]["uid"], detail=str(tag_group_id))
    _notify_board(ctx["hunt"]["uid"], ctx.get("guild_snowflake"))
    return jsonify({"ok": True})


# --- Create puzzles and metas (member-accessible, non-archived hunt required) ---


@actions_bp.route("/hunts/<uid>/puzzles", methods=["POST"])
@login_required
async def create_puzzle(uid):
    """Create a puzzle (channel + sheet) via the bot.

    An empty ``meta_code`` creates an *unassigned* puzzle (no meta tag); the
    channel lands in the hunt category (see PuzzleService.create_puzzle).
    """
    ctx, hunt_obj, cog, guild, err = await _route_ctx(_visible_hunt_by_uid(uid))
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None
    body = await request.get_json(silent=True) or {}
    name = (body.get("name") or "").strip()
    group_code = (body.get("group_code") or "").strip()
    if not name:
        return jsonify({"error": "empty_name"}), 400

    from bot.store import TagGroupJsonDb

    target_group = None
    if group_code:
        target_group = TagGroupJsonDb.get_by_attr(group_code=group_code)
        if target_group is None or target_group.hunt_id != hunt_obj.id:
            return jsonify({"error": "bad_group_code"}), 400
    puzzle, failed = await _create_puzzle_or_error(
        cog, guild, hunt_obj, target_group, name, body, "create_puzzle")
    if failed is not None:
        return failed
    assert puzzle is not None  # no failure response means the puzzle was made
    await _audit("create_puzzle", puzzle_id=puzzle.id, hunt_uid=uid, detail=name)
    return jsonify({"ok": True, "puzzle_id": puzzle.id, "name": puzzle.name})


@actions_bp.route("/hunts/<uid>/metas", methods=["POST"])
@login_required
async def create_meta(uid):
    """Create a new metapuzzle/group (category + meta channel), via the bot (like !mp)."""
    # Creating a tag group is an organiser action, matching !round and the rest
    # of the group lifecycle (rename/delete/retype). Creating a PUZZLE stays open
    # -- see POST /hunts/<uid>/puzzles, deliberately ungated.
    ctx, hunt_obj, cog, guild, err = await _route_ctx(
        _visible_hunt_by_uid(uid), tier="organiser")
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None

    body = await request.get_json(silent=True) or {}
    name = (body.get("name") or "").strip()
    if not name:
        return jsonify({"error": "empty_name"}), 400

    group_type = (body.get("type") or "Metapuzzle").strip()
    from bot.core.puzzle_service import TYPE_DEFAULTS, GROUP_TYPE_INPUT_ALIASES
    if group_type not in TYPE_DEFAULTS and group_type not in GROUP_TYPE_INPUT_ALIASES:
        return jsonify({"error": "bad_type"}), 400

    # Optional: the group whose spreadsheet the new target's sheet goes into
    # (as `!mp Name sheet=<group>`). Absent or null: a sheet of its own.
    sheet_group = None
    if body.get("sheet_tag_group_id") is not None:
        from bot.store import TagGroupJsonDb
        try:
            sheet_group = TagGroupJsonDb.get_by_attr(id=int(body["sheet_tag_group_id"]))
        except (TypeError, ValueError):
            sheet_group = None
        if sheet_group is None or sheet_group.hunt_id != hunt_obj.id:
            return jsonify({"error": "bad_sheet_group"}), 400

    # create_tag_group's notifier needs the bot object itself, not just the guild.
    bot = bot_app().bot
    try:
        from bot.core.notifier import DiscordNotifier
        from bot.core.puzzle_service import default_source_mode_for, meta_puzzle_name_for
        meta_puzzle_name = meta_puzzle_name_for(group_type, name)
        stored_type = GROUP_TYPE_INPUT_ALIASES.get(group_type, group_type)
        # Same per-hunt create lock as create_puzzle: create_tag_group runs its own
        # duplicate check internally, so the whole call must be the critical section
        # (and it serializes against concurrent puzzle-creates in the hunt too).
        async with hunt_create_lock(hunt_obj.id):
            new_round, puzzle = await cog.service.create_tag_group(
                guild, hunt_obj, name,
                notifier=DiscordNotifier(bot),
                meta_puzzle_name=meta_puzzle_name,
                round_type=stored_type,
                sheet_group=sheet_group,
            )
        # Post-create: some types override the column's source_mode default.
        source_mode = default_source_mode_for(stored_type)
        if source_mode:
            await cog.service.set_source_mode(hunt_obj, new_round, source_mode)
    except RuntimeError as exc:
        return jsonify({"error": _error_slug(exc)}), 400
    except (discord.RateLimited, discord.HTTPException) as exc:
        return _discord_error_response(exc)
    except HttpError:
        # The meta's sheet is made before its channel; create_tag_group rolls
        # the group back, so a failure creates nothing.
        logger.exception("create_meta: sheet creation failed in hunt %s", uid)
        return jsonify({"error": "sheet_create_failed"}), 502
    await _audit("create_meta", puzzle_id=getattr(puzzle, "id", None), hunt_uid=uid, detail=new_round.group_code)
    return jsonify({"ok": True, "tag_group_id": new_round.id, "group_code": new_round.group_code})


# --- Minimeta mini-puzzle creation (organiser only) --------------------------

@actions_bp.route("/puzzles/<int:puzzle_id>/minis", methods=["POST"])
@login_required
async def create_mini(puzzle_id):
    """Create a mini-puzzle (Discord thread) under a minimeta puzzle."""
    ctx, hunt_obj, cog, guild, err = await _route_ctx(_visible_hunt_for_puzzle(puzzle_id))
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None
    # Ungated: adding a mini is a Create-area operation, open on the bang edge
    # (!add_mini). Deleting one stays organiser.
    body = await request.get_json(silent=True) or {}
    name = (body.get("name") or "").strip()
    if not name:
        return jsonify({"error": "empty_name"}), 400

    from bot.store import PuzzleJsonDb

    async with puzzle_lock(puzzle_id):
        minimeta = PuzzleJsonDb.get_by_attr(id=puzzle_id)
        if minimeta is None:
            return jsonify({"error": "puzzle_not_found"}), 404

        try:
            mini = await cog.service.create_mini(guild, hunt_obj, minimeta, name)
        except RuntimeError as exc:
            refusal = _mini_refusal(exc)
            if refusal is not None:
                return refusal
            return jsonify({"error": _error_slug(exc)}), 400
        except (discord.RateLimited, discord.HTTPException) as exc:
            return _discord_error_response(exc)
        except HttpError:
            logger.exception("create_mini: sheet creation failed under puzzle %s", puzzle_id)
            return jsonify({"error": "sheet_create_failed"}), 502
        await _audit("create_mini", puzzle_id=puzzle_id, hunt_uid=ctx["hunt"]["uid"], detail=name)
        # The new mini shows in the PARENT minimeta's pinned mini-list; refresh that
        # pin from the web edge too (the bang !add_mini path calls info(update=True)).
        await cog.web_refresh_info(guild, hunt_obj, minimeta)
        return jsonify({
            "ok": True,
            "mini_id": mini.id,
            "name": mini.name,
            "channel_id": str(mini.channel_id) if mini.channel_id else None,
        })


# --- Delete one mini-puzzle (organiser only) ---------------------------------

@actions_bp.route("/puzzles/<int:puzzle_id>/minis/<int:mini_id>", methods=["DELETE"])
@login_required
async def delete_mini(puzzle_id, mini_id):
    """Delete a single mini-puzzle under a minimeta: thread, sheet tab, DB row, and
    a re-render of the parent's rollup Table (mirrors !delete_mini). Organiser-gated,
    locked on the MINI (the parent's lock is only for adding one), audited,
    board pushed.

    Nested under the parent so the pairing is checked, not assumed: a mini_id that
    is not this minimeta's child is a 404 rather than a back door onto the generic
    puzzle-delete route.
    """
    ctx, hunt_obj, cog, guild, err = await _route_ctx(
        _visible_hunt_for_puzzle(puzzle_id), tier="organiser")
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None

    from bot.store import PuzzleJsonDb

    # The MINI's lock, as `!delete_mini` and every answer write to it hold:
    # whatever changes or deletes a mini holds that mini's lock (user, 2026-12-13).
    async with puzzle_lock(mini_id):
        mini = PuzzleJsonDb.get_by_attr(id=mini_id)
        if mini is None or mini.mini_of != puzzle_id:
            return jsonify({"error": "mini_not_found"}), 404

        name = mini.name
        warning = None
        try:
            minimeta = await cog.service.delete_mini(guild, hunt_obj, mini)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        except SheetRefreshError as exc:
            # Deletion is already committed — surface as a warning, not a failure.
            warning = str(exc)
            minimeta = PuzzleJsonDb.get_by_attr(id=puzzle_id)
        except (discord.RateLimited, discord.HTTPException) as exc:
            return _discord_error_response(exc)

        await _audit("delete_mini", puzzle_id=mini_id, hunt_uid=ctx["hunt"]["uid"], detail=name)
        # The mini list lives on the PARENT's pinned info (as !delete_mini refreshes it).
        if minimeta is not None:
            await cog.web_refresh_info(guild, hunt_obj, minimeta)
        resp: dict[str, Any] = {"ok": True}
        if warning:
            resp["warning"] = warning
        return jsonify(resp)


# --- Unsolve a puzzle (any member of the hunt's guild) -----------------------

@actions_bp.route("/puzzles/<int:puzzle_id>/unsolve", methods=["POST"])
@login_required
async def unsolve_puzzle(puzzle_id):
    """Mark a solved puzzle unsolved via the bot."""
    ctx, hunt_obj, cog, guild, err = await _route_ctx(_visible_hunt_for_puzzle(puzzle_id))
    if err:
        return err
    assert ctx is not None and hunt_obj is not None and cog is not None

    from bot.store import PuzzleJsonDb

    async with puzzle_lock(puzzle_id):
        puzzle = PuzzleJsonDb.get_by_attr(id=puzzle_id)
        if puzzle is None:
            return jsonify({"error": "puzzle_not_found"}), 404
        if not puzzle.solved and not puzzle.solution:
            return jsonify({"error": "not_solved"}), 400

        # Capture before service.unsolve clears it, for the channel message.
        prev_solution = puzzle.solution or ""
        was_solved = bool(puzzle.solved)
        warning = None
        try:
            await cog.service.unsolve(guild, hunt_obj, puzzle)
        except SheetRefreshError as exc:
            # The unsolve is committed; only a meta sheet went stale. Mirrors the
            # solve sibling. Without this the newly-reporting service (M27) would
            # 500 on an operation that in fact succeeded.
            warning = str(exc)
        except (discord.RateLimited, discord.HTTPException) as exc:
            return _discord_error_response(exc)
        await cog.service.notifier.answer_written(
            guild, hunt_obj, puzzle, was_solved=was_solved, mode="unsolved",
            origin="dashboard", prev_solution=prev_solution)
        await _audit("unsolve", puzzle_id=puzzle.id, hunt_uid=ctx["hunt"]["uid"])

        if warning:
            return jsonify({"ok": True, "warning": warning})
        return jsonify({"ok": True})


@actions_bp.route("/evidence/<int:item_id>", methods=["PATCH"])
@login_required
async def update_evidence(item_id):
    ctx, _hunt_obj, _cog, _guild, err = await _route_ctx(
        _visible_hunt_for_evidence(item_id), need_cog=False)
    if err:
        return err
    assert ctx is not None

    from bot.store import EvidenceJsonDb, HuntJsonDb, PuzzleJsonDb
    body = await request.get_json() or {}
    old = EvidenceJsonDb.get_by_id(item_id)
    if old is None:
        return jsonify({"error": "not_found"}), 404

    # A non-null target must belong to the same hunt as the evidence item, so
    # evidence can't be cross-linked into another hunt's puzzle.
    if body.get("target_puzzle_id") is not None:
        target = PuzzleJsonDb.get_by_attr(id=body["target_puzzle_id"])
        if target is None or target.hunt_id != old.hunt_id:
            return jsonify({"error": "cross_hunt_target"}), 400
        # Only a NEW assignment is refused: a clue already pointing at a mini
        # (or a mini's clue already on its parent) stays editable as it is.
        if body["target_puzzle_id"] != old.target_puzzle_id:
            source = (PuzzleJsonDb.get_by_attr(id=old.source_puzzle_id)
                      if old.source_puzzle_id else None)
            code = evidence_target_refusal(source, target)
            if code is not None:
                return jsonify({"error": code, "message": MINI_REFUSALS[code]}), 409

    # JSON true/false/null only: `1`, `"yes"` etc. are refused (and `1 == True`
    # in Python, so this is an identity check, not a membership test). Checked
    # before any write so a bad value cannot leave a half-applied edit.
    if "used" in body and not any(body["used"] is ok for ok in (True, False, None)):
        return jsonify({"error": "bad_used"}), 400

    item = old
    # Marking used changes nothing the sheet or pins show, so a body that carries
    # only `used` skips those refreshes (still notifies the board, below).
    used_only = set(body) == {"used"}

    # Apply note edit if provided
    note = (body.get("note") or "").strip()
    if note:
        item = EvidenceJsonDb.update_note(item_id, note) or item

    # Apply an image swap if the key is present (value may be None to detach).
    # The media must already exist and belong to THIS item's hunt: the id comes
    # from the client, and without the check an item could be pointed at another
    # hunt's private upload — the media route itself is hunt-visibility gated,
    # so this is the only place that would leak.
    if "media_id" in body:
        new_media_id = body.get("media_id")
        if new_media_id is not None:
            _media, err = _require_hunt_media(new_media_id, old.hunt_id)
            if err:
                return err
        item = EvidenceJsonDb.update_media(item_id, new_media_id) or item

    if "used" in body:
        item = EvidenceJsonDb.set_used(item_id, body["used"]) or item

    # Apply target reassignment if the key is present (value may be None to clear)
    cog = puzzles_cog()
    hunt_obj = HuntJsonDb.get_by_attr(id=item.hunt_id)
    target_changed = "target_puzzle_id" in body
    if target_changed:
        old_target = old.target_puzzle_id
        target_puzzle_id = body.get("target_puzzle_id")
        item = EvidenceJsonDb.set_target(item_id, target_puzzle_id) or item
        if cog is not None and hunt_obj is not None:
            if item.target_puzzle_id:
                asyncio.create_task(cog.service.link_informs_for_evidence_safe(
                    hunt_obj, item.source_puzzle_id, item.target_puzzle_id))
            if old_target and old_target != item.target_puzzle_id:
                asyncio.create_task(cog.service.unlink_informs_for_evidence_safe(
                    hunt_obj, item.source_puzzle_id, old_target))
                # The old target loses this contribution row — refresh it too.
                asyncio.create_task(cog.service.refresh_target_for_puzzle(hunt_obj, old_target))
            if item.target_puzzle_id:
                asyncio.create_task(cog.service.refresh_target_for_puzzle(hunt_obj, item.target_puzzle_id))

    if cog is not None and hunt_obj is not None and not used_only:
        # A note-only edit must still refresh the current target so the edited
        # text shows in its contribution table (target unchanged here).
        if not target_changed and item.target_puzzle_id:
            asyncio.create_task(cog.service.refresh_target_for_puzzle(hunt_obj, item.target_puzzle_id))
        asyncio.create_task(cog.service.refresh_evidence_safe(hunt_obj))

    # Unconditional, and deliberately not left to the service: the only push
    # this route ever had came from the @pushes_board tag_with_edge/untag_from
    # behind link/unlink_informs_for_evidence_safe, which run ONLY when an
    # informs edge moves. A note edit, a media swap, or a target change on an
    # item with no edge is board-visible (HuntBoard.tsx invalidates
    # ["evidence", uid] on every board event) and pushed nothing. When an edge
    # DOES move both fire; the duplicate is harmless — a board event carries no
    # payload, so a second one is one more cache invalidation of the same keys,
    # which react-query collapses into the refetch already in flight.
    _notify_board(ctx["hunt"]["uid"], ctx["guild_snowflake"])
    # The source puzzle's pin lists its source evidence images (label = note),
    # so an image swap or a note edit on an item that has/had an image changes
    # it. A target-only change does not: the pin follows the SOURCE.
    if (item.source_puzzle_id and (old.media_id or item.media_id)
            and not used_only and ("media_id" in body or note)):
        await refresh_pins_for_puzzles(old.hunt_id, ctx["guild_snowflake"],
                                       [item.source_puzzle_id])
    await _audit("update_evidence", puzzle_id=item.source_puzzle_id, hunt_uid=ctx["hunt"]["uid"])
    return jsonify({"id": item.id, "target_puzzle_id": item.target_puzzle_id,
                    "note": item.note, "media_id": item.media_id,
                    "used": item.used})


@actions_bp.route("/evidence/<int:item_id>", methods=["DELETE"])
@login_required
async def delete_evidence(item_id):
    ctx, _hunt_obj, _cog, _guild, err = await _route_ctx(
        _visible_hunt_for_evidence(item_id), need_cog=False)
    if err:
        return err
    assert ctx is not None

    from bot.store import EvidenceJsonDb, HuntJsonDb
    old = EvidenceJsonDb.get_by_id(item_id)
    if old is None:
        return jsonify({"error": "not_found"}), 404

    hunt_obj = HuntJsonDb.get_by_attr(id=old.hunt_id)
    if hunt_obj is None:
        return jsonify({"error": "not_found"}), 404

    EvidenceJsonDb.delete(item_id)

    cog = puzzles_cog()
    if cog is not None:
        if old.target_puzzle_id:
            # Mirror the reassignment cleanup: drop the auto-added informs edge if
            # no routed evidence remains, and refresh the (old) target's table.
            asyncio.create_task(cog.service.unlink_informs_for_evidence_safe(
                hunt_obj, old.source_puzzle_id, old.target_puzzle_id))
            asyncio.create_task(cog.service.refresh_target_for_puzzle(
                hunt_obj, old.target_puzzle_id))
        asyncio.create_task(cog.service.refresh_evidence_safe(hunt_obj))

    # Same gap as update_evidence: deleting an item with no target runs no
    # decorated service call at all, so without this the row vanishes from the
    # DB and stays on every open Evidence panel.
    _notify_board(ctx["hunt"]["uid"], ctx["guild_snowflake"])
    if old.media_id and old.source_puzzle_id:
        await refresh_pins_for_puzzles(old.hunt_id, ctx["guild_snowflake"],
                                       [old.source_puzzle_id])
    await _audit("delete_evidence", hunt_uid=hunt_obj.uid)
    return jsonify({"ok": True})


# --- Canvases and regions ---------------------------------------------------
#
# Two different permission bars, deliberately. Creating or deleting a canvas is
# organiser-level: it uploads or destroys a shared image everyone works on.
# Drawing, linking and editing REGIONS is open to any member who can see the
# hunt, exactly like logging evidence — everyone marks the picture up during a
# hunt, and gating that would defeat the point of the feature.

async def _canvas_ctx(canvas_id, require_manage=False):
    """(ctx, canvas_row, err) for a canvas the current user may act on."""
    from bot.store import CanvasJsonDb
    ctx, err = await _visible_hunt_for_canvas(canvas_id)
    if err:
        return None, None, err
    assert ctx is not None
    if ctx["hunt"]["archived"]:
        return None, None, (jsonify({"error": "hunt_archived"}), 403)
    if require_manage:
        perm = await require_organiser(ctx["guild_snowflake"])
        if perm is not None:
            return None, None, perm
    canvas_row = CanvasJsonDb.get_by_id(canvas_id)
    if canvas_row is None:
        return None, None, (jsonify({"error": "canvas_not_found"}), 404)
    return ctx, canvas_row, None


def _require_hunt_media(media_id, hunt_id):
    """(media, err) -- the media must exist and belong to `hunt_id`.

    The media id always comes from the client, and without this a request
    could point at another hunt's private upload: a canvas serving that
    hunt's bytes to anyone who can see this one, an evidence item or puzzle
    image citing it, or an /api/evidence POST attributing it to the wrong
    hunt. Same check, three call sites -- unified on one error key,
    `cross_hunt_media`.
    """
    from bot.store import MediaJsonDb
    media = MediaJsonDb.get_by_id(media_id)
    if media is None or media.hunt_id != hunt_id:
        return None, (jsonify({"error": "cross_hunt_media"}), 400)
    return media, None


def _require_hunt_puzzle(puzzle_id, hunt_id):
    """(puzzle, err) -- the puzzle must exist and belong to `hunt_id`.

    A region's link target arrives in the request body, so without this a
    region on this hunt's canvas could be pointed at another hunt's -- another
    GUILD's -- puzzle. An informs link is not merely cosmetic: it writes a real
    evidence_items row against the target, so an unchecked id lands a
    contribution, and a crop of this hunt's picture, inside a hunt the caller
    cannot see. Same object-scoping bar `_require_hunt_media` sets for the ids
    beside it -- one error key, `cross_hunt_puzzle`.
    """
    from bot.store import PuzzleJsonDb
    puzzle = PuzzleJsonDb.get_by_attr(id=puzzle_id)
    if puzzle is None or puzzle.hunt_id != hunt_id:
        return None, (jsonify({"error": "cross_hunt_puzzle"}), 400)
    return puzzle, None


async def _media_ctx(media_id):
    """(ctx, media_row, err) for an image the current user may mark up.

    The hunt comes from the media row rather than the URL, which is what stops
    a media id from another hunt being acted on under this hunt's visibility
    check — the same shape /api/media/<id> uses to serve the bytes.

    Marking up is NOT organiser-gated: it is the same bar as logging evidence,
    because marking up the picture is what everyone does during a hunt.
    """
    from bot.store import HuntJsonDb, MediaJsonDb
    media = MediaJsonDb.get_by_id(media_id)
    if media is None:
        return None, None, (jsonify({"error": "media_not_found"}), 404)
    hunt_row = HuntJsonDb.get_by_attr(id=media.hunt_id)
    if hunt_row is None:
        return None, None, (jsonify({"error": "media_not_found"}), 404)
    ctx, err = await _visible_hunt_by_uid(hunt_row.uid)
    if err:
        return None, None, err
    assert ctx is not None
    if ctx["hunt"]["archived"]:
        return None, None, (jsonify({"error": "hunt_archived"}), 403)
    return ctx, media, None


async def _region_crop_media_id(canvas_row, existing, shape):
    """The media id a region should point at after a (re)link.

    Reuses the existing crop whenever it already carries markup, instead of
    regenerating one underneath it. Ink is drawn on one specific image, so a
    fresh crop leaves every mark pointing at nothing it was drawn against -- and
    the orphaned media row is swept by the GC 24 hours later, taking its
    media_markup rows with it via CASCADE. The loss is silent and permanent.

    update_region has guarded this since the canvas work landed;
    create_puzzle_from_region performed the same link change through the same
    canvas_service.update_region and did not (M11). One helper so the third
    caller cannot drift again.
    """
    from bot.core import markup
    if existing is not None and existing.crop_media_id and markup.list_marks(existing.crop_media_id):
        return existing.crop_media_id
    return await _crop_region_media(canvas_row, shape)


async def _crop_region_media(canvas_row, shape):
    """Crop `shape`'s rect out of the canvas's original image and save it as
    its own media row, so an informs-region's evidence carries the actual
    picture rather than a text-only reference.

    Crops the canvas media's ORIGINAL (untiled) source file, not the tile
    pyramid — that isn't a single re-openable image. Runs the decode+crop off
    the event loop, the same reason media_tiling.tile_media does: PNG has no
    partial/strip decode in libvips, so cropping any size out of a large sheet
    still means a full decode, up to the same peak memory B1 already accepts
    for the pyramid. This only runs on an explicit informs-link action (rare),
    not per-tile-request, so the cost is bounded.

    Never raises: a crop is a convenience layered on top of the evidence row,
    not a precondition for it — same "never raises" contract as tile_media, so
    a failure here degrades to a text-only evidence row rather than blocking
    the region write.
    """
    from bot.core.canvas_shape import rect_bounds
    from bot.core.image_tiler import crop_bytes
    from bot.core.message_media import media_root
    from bot.store import MediaJsonDb
    media = MediaJsonDb.get_by_id(canvas_row.media_id)
    if media is None:
        return None
    try:
        rect = rect_bounds(shape)
        # width/height come back from crop_bytes too, but ingest_image_bytes
        # now re-probes them itself, so they go unused here. Bounded by the same
        # semaphore as tiling: a crop is a full decode of the source sheet and
        # contends for the same memory.
        png, _, _ = await run_bounded_image_work(
            crop_bytes, media_root() / media.path, rect)
        crop = ingest_image_bytes(
            hunt_id=media.hunt_id, filename="region-crop.png", raw=png,
            origin="canvas_crop", db=MediaJsonDb,
            # Server-generated bytes, not an upload: the byte cap is a hostile-
            # input control, and a large region re-encodes to lossless PNG well
            # past it — which silently produced a region with no image. The
            # pixel ceiling still applies.
            enforce_size_limit=False)
        if crop.tile_status == "pending":
            schedule_tiling(crop, MediaJsonDb,
                             after=functools.partial(_notify_board_for_hunt_id, media.hunt_id))
        return crop.id
    except Exception:
        logger.exception("could not crop region evidence for canvas media %s",
                         canvas_row.media_id)
        return None


@actions_bp.route("/hunts/<uid>/canvases", methods=["POST"])
@login_required
async def create_canvas(uid):
    from bot.store import CanvasJsonDb
    ctx, _hunt_obj, _cog, _guild, err = await _route_ctx(
        _visible_hunt_by_uid(uid), tier="organiser", need_cog=False)
    if err:
        return err
    assert ctx is not None
    body = await request.get_json(silent=True) or {}
    media_id = body.get("media_id")
    if not media_id:
        return jsonify({"error": "media_id required"}), 400
    try:
        media_id = int(media_id)
    except (TypeError, ValueError):
        # Client-supplied: a bad id is a 400, not an uncaught ValueError -> 500.
        return jsonify({"error": "bad_media_id"}), 400
    media, err = _require_hunt_media(media_id, ctx["hunt"]["id"])
    if err:
        return err
    assert media is not None  # the (media, None) branch
    row = CanvasJsonDb.create(
        hunt_id=ctx["hunt"]["id"], media_id=media.id,
        name=(body.get("name") or "").strip()[:255],
        note=(body.get("note") or None))
    _notify_board(ctx["hunt"]["uid"], ctx["guild_snowflake"])
    await _audit("create_canvas", hunt_uid=ctx["hunt"]["uid"])
    return jsonify(web_data.canvas_to_json(row, [], media)), 201


@actions_bp.route("/canvases/<int:canvas_id>", methods=["PATCH"])
@login_required
async def update_canvas(canvas_id):
    from bot.store import CanvasJsonDb, CanvasRegionJsonDb, MediaJsonDb
    ctx, canvas_row, err = await _canvas_ctx(canvas_id, require_manage=True)
    if err:
        return err
    assert ctx is not None and canvas_row is not None
    body = await request.get_json(silent=True) or {}
    name = (body.get("name") if "name" in body else canvas_row.name) or ""
    note = body.get("note") if "note" in body else canvas_row.note
    CanvasJsonDb.update(canvas_id, name=name.strip()[:255], note=note or None)
    row = CanvasJsonDb.get_by_id(canvas_id)
    assert row is not None
    _notify_board(ctx["hunt"]["uid"], ctx["guild_snowflake"])
    await _audit("update_canvas", hunt_uid=ctx["hunt"]["uid"])
    return jsonify(web_data.canvas_to_json(
        row, CanvasRegionJsonDb.get_by_canvas(canvas_id),
        MediaJsonDb.get_by_id(row.media_id)))


@actions_bp.route("/canvases/<int:canvas_id>", methods=["DELETE"])
@login_required
async def delete_canvas(canvas_id):
    """Delete a canvas, its regions, their evidence rows, and its tiles.

    B1 deliberately left tile sweeping to whoever added the first delete path,
    because `media` rows only ever cascaded from `hunts` before now. This is that
    path: without the rmtree, deleting canvases would leak a 9.6 MB pyramid every
    time.
    """
    import shutil
    from bot.core.image_tiler import tiles_relpath
    from bot.core.message_media import media_root
    from bot.store import CanvasJsonDb, MediaJsonDb, PuzzleImageJsonDb
    ctx, canvas_row, err = await _canvas_ctx(canvas_id, require_manage=True)
    if err:
        return err
    assert ctx is not None and canvas_row is not None
    media = MediaJsonDb.get_by_id(canvas_row.media_id)
    # The cascade below drops region-sourced puzzle_images rows, so collect the
    # affected puzzles first; their pins are refreshed once the delete commits.
    pin_puzzle_ids = PuzzleImageJsonDb.puzzle_ids_for_canvas(canvas_id)
    # Regions and their evidence rows go by FK cascade from hunt_canvases.
    CanvasJsonDb.delete(canvas_id)
    await refresh_pins_for_puzzles(ctx["hunt"]["id"], ctx["guild_snowflake"], pin_puzzle_ids)
    if media is not None:
        tiles = media_root() / tiles_relpath(media.hunt_id, media.id)
        # Best effort: a failure here leaks disk, which is far better than
        # refusing the delete and leaving a canvas nobody can remove.
        try:
            shutil.rmtree(tiles, ignore_errors=True)
        except Exception:
            logger.exception("could not remove tiles for media %s", media.id)
        if media.tile_status == "ready":
            # The pyramid we just removed is gone, but the row still believes
            # it is 'ready' — that combination is what left retile_canvas's
            # state machine refusing to help (a 'ready' row is a 409, on the
            # theory that rebuilding a good pyramid is pure cost). Reset to
            # 'pending', the same value a fresh upload gets when it needs
            # tiling, so the row and the pyramid agree again and a later
            # retile (or a new canvas built on the same media) can rebuild it.
            # 'none' rows are left alone: that image was never a tiling
            # candidate, and flipping it to 'pending' would misrepresent it as
            # one. Best effort, matching the rmtree above: a failure here
            # leaves a stale 'ready' row, which is recoverable by hand and far
            # better than turning a successful delete into a 500.
            try:
                MediaJsonDb.update_tiles(media.id, "pending", 0)
            except Exception:
                logger.exception("could not reset tile status for media %s", media.id)
    _notify_board(ctx["hunt"]["uid"], ctx["guild_snowflake"])
    await _audit("delete_canvas", hunt_uid=ctx["hunt"]["uid"])
    return jsonify({"ok": True})


@actions_bp.route("/canvases/<int:canvas_id>/retile", methods=["POST"])
@login_required
async def retile_canvas(canvas_id):
    """Re-run tiling for a canvas stuck 'pending' or 'failed'.

    'pending' is retileable, not just 'failed': the status is only ever cleared
    by the in-process task that set it, so if the process died mid-build the row
    stays pending forever with nothing left to finish it, and the panel sits on
    "Preparing image" for good.

    Not organiser-gated — the same bar as ocr-preview: a stuck canvas blocks
    everyone hunting, and retiling changes no content.
    """
    from bot.store import MediaJsonDb
    ctx, canvas_row, err = await _canvas_ctx(canvas_id)
    if err:
        return err
    assert ctx is not None and canvas_row is not None
    media = MediaJsonDb.get_by_id(canvas_row.media_id)
    # 'ready' is excluded because rebuilding a good pyramid is pure cost, and
    # 'none' because that image was never a tiling candidate.
    if media is None or media.tile_status not in ("pending", "failed"):
        return jsonify({"error": "not_retileable"}), 409
    # Schedule BEFORE flipping the row: a 'pending' row may still have a live
    # build behind it (this route accepts 'pending' precisely because it cannot
    # tell a dead build from a live one), and schedule_tiling is what knows.
    # Resetting tile_levels first would otherwise discard a good pyramid's
    # metadata on behalf of a build that was never started.
    if not schedule_tiling(media, MediaJsonDb,
                           after=functools.partial(_notify_board_soon,
                                                   ctx["hunt"]["uid"],
                                                   ctx["guild_snowflake"])):
        return jsonify({"error": "already_tiling", "tile_status": "pending"}), 409
    MediaJsonDb.update_tiles(media.id, "pending", 0)
    _notify_board(ctx["hunt"]["uid"], ctx["guild_snowflake"])
    await _audit("retile_canvas", hunt_uid=ctx["hunt"]["uid"])
    return jsonify({"ok": True, "tile_status": "pending"}), 202


@actions_bp.route("/canvases/<int:canvas_id>/regions", methods=["POST"])
@login_required
async def create_region(canvas_id):
    from bot.core import canvas as canvas_service
    from bot.core.canvas_shape import ShapeRejected
    ctx, canvas_row, err = await _canvas_ctx(canvas_id)
    if err:
        return err
    assert ctx is not None and canvas_row is not None
    body = await request.get_json(silent=True) or {}
    shape, role, puzzle_id = body.get("shape"), body.get("role"), body.get("puzzle_id")
    # Before the crop, not after: a request that is about to be refused should
    # not pay for a decode of the canvas original.
    if puzzle_id is not None:
        _puzzle, err = _require_hunt_puzzle(puzzle_id, ctx["hunt"]["id"])
        if err:
            return err
    media_id = None
    if role in (canvas_service.INFORMS, canvas_service.LOCATES) and puzzle_id is not None:
        media_id = await _crop_region_media(canvas_row, shape)
    try:
        region = canvas_service.create_region(
            canvas_id=canvas_id, hunt_id=ctx["hunt"]["id"], shape=shape,
            label=(body.get("label") or "").strip()[:255],
            note=(body.get("note") or None),
            puzzle_id=puzzle_id, role=role, media_id=media_id)
    except (ShapeRejected, canvas_service.RegionRejected) as exc:
        return jsonify({"error": str(exc)}), 400
    except RuntimeError as exc:
        refusal = _mini_refusal(exc)
        if refusal is None:
            raise
        return refusal
    _notify_board(ctx["hunt"]["uid"], ctx["guild_snowflake"])
    # Only a locates link adds a puzzle_images row; an informs region's
    # evidence has no source puzzle, so it never reaches a pin.
    await refresh_pins_for_puzzles(
        ctx["hunt"]["id"], ctx["guild_snowflake"],
        [puzzle_id] if role == canvas_service.LOCATES else [])
    await _audit("create_region", hunt_uid=ctx["hunt"]["uid"])
    return jsonify(web_data.region_to_json(region)), 201


@actions_bp.route("/canvases/<int:canvas_id>/regions/<int:region_id>",
                  methods=["PATCH"])
@login_required
async def update_region(canvas_id, region_id):
    from bot.core import canvas as canvas_service
    from bot.core.canvas_shape import ShapeRejected
    from bot.store import CanvasRegionJsonDb
    ctx, canvas_row, err = await _canvas_ctx(canvas_id)
    if err:
        return err
    assert ctx is not None and canvas_row is not None
    existing = CanvasRegionJsonDb.get_by_id(region_id)
    # Checking the parent explicitly: without it, a region id from another hunt's
    # canvas would be edited under this hunt's visibility check.
    if existing is None or existing.canvas_id != canvas_id:
        return jsonify({"error": "region_not_found"}), 404
    body = await request.get_json(silent=True) or {}
    import json as _json
    shape = body["shape"] if "shape" in body else _json.loads(existing.shape)
    label = (body.get("label") if "label" in body else existing.label) or ""
    note = body.get("note") if "note" in body else existing.note
    puzzle_id = body.get("puzzle_id") if "puzzle_id" in body else existing.puzzle_id
    role = body.get("role") if "role" in body else existing.role
    # The effective id, not only a body-supplied one: a link already stored is
    # re-asserted by every PATCH that keeps it, and clearing a bad one still
    # works because that sends puzzle_id null and skips the check entirely.
    if puzzle_id is not None:
        _puzzle, err = _require_hunt_puzzle(puzzle_id, ctx["hunt"]["id"])
        if err:
            return err
    link_changed = (existing.puzzle_id != puzzle_id or existing.role != role)
    media_id = None
    if (link_changed and role in (canvas_service.INFORMS, canvas_service.LOCATES)
            and puzzle_id is not None):
        # Nothing in the UI can change a region's shape today, but PATCH accepts
        # one, so this path is real. See _region_crop_media_id for why an inked
        # crop is reused rather than regenerated.
        media_id = await _region_crop_media_id(canvas_row, existing, shape)
    try:
        region = canvas_service.update_region(
            region_id=region_id, hunt_id=ctx["hunt"]["id"], shape=shape,
            label=label.strip()[:255], note=note or None,
            puzzle_id=puzzle_id, role=role, media_id=media_id)
    except (ShapeRejected, canvas_service.RegionRejected) as exc:
        return jsonify({"error": str(exc)}), 400
    except RuntimeError as exc:
        refusal = _mini_refusal(exc)
        if refusal is None:
            raise
        return refusal
    _notify_board(ctx["hunt"]["uid"], ctx["guild_snowflake"])
    if link_changed:
        # Old puzzle may lose its locates image, the new one may gain one.
        await refresh_pins_for_puzzles(
            ctx["hunt"]["id"], ctx["guild_snowflake"],
            [existing.puzzle_id if existing.role == canvas_service.LOCATES else None,
             puzzle_id if role == canvas_service.LOCATES else None])
    await _audit("update_region", hunt_uid=ctx["hunt"]["uid"])
    assert region is not None
    return jsonify(web_data.region_to_json(region))


@actions_bp.route("/canvases/<int:canvas_id>/regions/<int:region_id>",
                  methods=["DELETE"])
@login_required
async def delete_region(canvas_id, region_id):
    from bot.core import canvas as canvas_service
    from bot.store import CanvasRegionJsonDb
    ctx, canvas_row, err = await _canvas_ctx(canvas_id)
    if err:
        return err
    assert ctx is not None and canvas_row is not None
    existing = CanvasRegionJsonDb.get_by_id(region_id)
    if existing is None or existing.canvas_id != canvas_id:
        return jsonify({"error": "region_not_found"}), 404
    canvas_service.delete_region(region_id)
    _notify_board(ctx["hunt"]["uid"], ctx["guild_snowflake"])
    if existing.role == canvas_service.LOCATES:
        await refresh_pins_for_puzzles(ctx["hunt"]["id"], ctx["guild_snowflake"],
                                       [existing.puzzle_id])
    await _audit("delete_region", hunt_uid=ctx["hunt"]["uid"])
    return jsonify({"ok": True})


@actions_bp.route("/media/<int:media_id>/markup", methods=["POST"])
@login_required
async def create_mark(media_id):
    from bot.core import markup as markup_service
    from bot.core.markup_shape import MarkupRejected
    ctx, media, err = await _media_ctx(media_id)
    if err:
        return err
    assert ctx is not None and media is not None
    body = await request.get_json(silent=True) or {}
    try:
        mark = markup_service.create_mark(
            media_id=media_id, mark=body.get("mark"), style=body.get("style"),
            hunt_id=ctx["hunt"]["id"])
    except MarkupRejected as exc:
        return jsonify({"error": str(exc)}), 400
    saved = web_data.mark_to_json(mark)
    change = {"op": "upsert", "mark": saved}
    token = _client_token(body)
    if token is not None:
        change["client_token"] = token
    _notify_markup(ctx["hunt"]["uid"], ctx["guild_snowflake"], media_id, change)
    await _audit("create_mark", hunt_uid=ctx["hunt"]["uid"])
    return jsonify(saved), 201


CAPTION_LIMIT = 1000


@actions_bp.route("/media/<int:media_id>", methods=["PATCH"])
@login_required
async def update_media_caption(media_id):
    """Set or clear a picture's caption (Discord markdown). Same bar as marking it
    up; every puzzle showing the picture gets its pinned Images list refreshed."""
    from bot.store import MediaJsonDb
    ctx, media, err = await _media_ctx(media_id)
    if err:
        return err
    assert ctx is not None and media is not None
    body = await request.get_json(silent=True) or {}
    raw = body.get("caption")
    if not isinstance(raw, str):
        return jsonify({"error": "bad_value", "field": "caption"}), 400
    caption = raw.strip() or None
    if caption is not None and len(caption) > CAPTION_LIMIT:
        return jsonify({"error": "caption_too_long", "limit": CAPTION_LIMIT}), 400
    MediaJsonDb.update_caption(media_id, caption)
    await refresh_pins_for_puzzles(ctx["hunt"]["id"], ctx["guild_snowflake"],
                                   MediaJsonDb.puzzle_ids_using(media_id))
    _notify_board(ctx["hunt"]["uid"], ctx["guild_snowflake"])
    await _audit("update_media_caption", hunt_uid=ctx["hunt"]["uid"],
                 detail=f"media_id={media_id}")
    return jsonify({"id": media_id, "caption": caption})


@actions_bp.route("/media/<int:media_id>/markup/<int:mark_id>", methods=["PATCH"])
@login_required
async def update_mark(media_id, mark_id):
    from bot.core import markup as markup_service
    from bot.core.markup_shape import MarkupRejected
    ctx, media, err = await _media_ctx(media_id)
    if err:
        return err
    assert ctx is not None and media is not None
    body = await request.get_json(silent=True) or {}
    try:
        mark = markup_service.update_mark(
            mark_id=mark_id, media_id=media_id,
            style=body.get("style"), text=body.get("text"), points=body.get("points"),
            piece=body.get("piece"))
    except markup_service.MarkNotFound as exc:
        return jsonify({"error": str(exc)}), 404
    except markup_service.MarkLocked as exc:
        return jsonify({"error": str(exc)}), 409
    except MarkupRejected as exc:
        return jsonify({"error": str(exc)}), 400
    saved = web_data.mark_to_json(mark)
    _notify_markup(ctx["hunt"]["uid"], ctx["guild_snowflake"], media_id,
                   {"op": "upsert", "mark": saved})
    # Markup is open to any member who can see the hunt, and this edits ink that
    # may be someone else's -- audited for the same reason create_mark is.
    await _audit("update_mark", hunt_uid=ctx["hunt"]["uid"])
    return jsonify(saved)


@actions_bp.route("/media/<int:media_id>/markup/<int:mark_id>", methods=["DELETE"])
@login_required
async def delete_mark(media_id, mark_id):
    from bot.core import markup as markup_service
    ctx, media, err = await _media_ctx(media_id)
    if err:
        return err
    assert ctx is not None and media is not None
    try:
        markup_service.delete_mark(mark_id=mark_id, media_id=media_id)
    except markup_service.MarkNotFound as exc:
        return jsonify({"error": str(exc)}), 404
    except markup_service.MarkLocked as exc:
        return jsonify({"error": str(exc)}), 409
    _notify_markup(ctx["hunt"]["uid"], ctx["guild_snowflake"], media_id,
                   {"op": "delete", "mark_id": mark_id})
    # Erasing another member's ink was the one markup action that left no trail.
    await _audit("delete_mark", hunt_uid=ctx["hunt"]["uid"])
    return jsonify({"ok": True})


# --- Puzzle images (any member of the hunt's guild, like logging evidence) --
#
# A puzzle's ordered strip of images: canvas `locates` crops plus direct
# uploads. Same permission bar as notes/evidence — any member who can see an
# unarchived hunt, not organiser-gated.

@actions_bp.route("/puzzles/<int:puzzle_id>/images", methods=["GET"])
@login_required
async def get_puzzle_images(puzzle_id):
    ctx, _hunt_obj, _cog, _guild, err = await _route_ctx(
        _visible_hunt_for_puzzle(puzzle_id), allow_archived=True, need_cog=False)
    if err:
        return err
    assert ctx is not None

    from bot.core import puzzle_images
    from bot.store import MediaJsonDb
    images = puzzle_images.list_images(puzzle_id)
    captions = MediaJsonDb.captions(i.media_id for i in images) if images else {}
    return jsonify([web_data.puzzle_image_to_json(i, captions.get(i.media_id))
                    for i in images])


@actions_bp.route("/puzzles/<int:puzzle_id>/images", methods=["POST"])
@login_required
async def add_puzzle_image(puzzle_id):
    ctx, _hunt_obj, _cog, _guild, err = await _route_ctx(
        _visible_hunt_for_puzzle(puzzle_id), need_cog=False)
    if err:
        return err
    assert ctx is not None

    from bot.core import puzzle_images
    from bot.store import PuzzleJsonDb
    body = await request.get_json(silent=True) or {}
    media_id = body.get("media_id")
    if not media_id:
        return jsonify({"error": "media_id required"}), 400

    puzzle = PuzzleJsonDb.get_by_attr(id=puzzle_id)
    if puzzle is None:
        return jsonify({"error": "puzzle_not_found"}), 404

    # The media must belong to the same hunt as the puzzle, so a client-supplied
    # id can't cross-link another hunt's private upload onto this puzzle's
    # strip — same guard update_evidence carries for its image swap.
    _media, err = _require_hunt_media(media_id, puzzle.hunt_id)
    if err:
        return err

    image = puzzle_images.attach_upload(puzzle_id, media_id)
    _notify_board(ctx["hunt"]["uid"], ctx["guild_snowflake"])
    await refresh_pins_for_puzzles(puzzle.hunt_id, ctx["guild_snowflake"], [puzzle_id])
    await _audit("add_puzzle_image", puzzle_id=puzzle_id, hunt_uid=ctx["hunt"]["uid"])
    return jsonify(web_data.puzzle_image_to_json(image)), 201


@actions_bp.route("/puzzles/<int:puzzle_id>/images", methods=["PATCH"])
@login_required
async def reorder_puzzle_images(puzzle_id):
    ctx, _hunt_obj, _cog, _guild, err = await _route_ctx(
        _visible_hunt_for_puzzle(puzzle_id), need_cog=False)
    if err:
        return err
    assert ctx is not None

    from bot.core import puzzle_images
    body = await request.get_json(silent=True) or {}
    ordered_ids = body.get("ordered_ids") or []
    try:
        puzzle_images.reorder(puzzle_id, ordered_ids)
    except puzzle_images.ImageNotFound as exc:
        return jsonify({"error": str(exc)}), 404
    except puzzle_images.BadReorder as exc:
        # 400, not 404: every id named does exist and is owned — the list
        # itself is malformed, which is a client bug rather than a stale id.
        return jsonify({"error": str(exc)}), 400

    _notify_board(ctx["hunt"]["uid"], ctx["guild_snowflake"])
    await refresh_pins_for_puzzles(ctx["hunt"]["id"], ctx["guild_snowflake"], [puzzle_id])
    await _audit("reorder_puzzle_images", puzzle_id=puzzle_id, hunt_uid=ctx["hunt"]["uid"])
    return jsonify({"ok": True})


@actions_bp.route("/puzzles/<int:puzzle_id>/images/<int:image_id>", methods=["DELETE"])
@login_required
async def delete_puzzle_image(puzzle_id, image_id):
    ctx, _hunt_obj, _cog, _guild, err = await _route_ctx(
        _visible_hunt_for_puzzle(puzzle_id), need_cog=False)
    if err:
        return err
    assert ctx is not None

    from bot.core import puzzle_images
    try:
        puzzle_images.detach(image_id, puzzle_id)
    except puzzle_images.ImageNotFound as exc:
        return jsonify({"error": str(exc)}), 404

    _notify_board(ctx["hunt"]["uid"], ctx["guild_snowflake"])
    await refresh_pins_for_puzzles(ctx["hunt"]["id"], ctx["guild_snowflake"], [puzzle_id])
    await _audit("delete_puzzle_image", puzzle_id=puzzle_id, hunt_uid=ctx["hunt"]["uid"])
    return jsonify({"ok": True})


@actions_bp.route("/canvases/<int:canvas_id>/regions/<int:region_id>/create-puzzle",
                  methods=["POST"])
@login_required
async def create_puzzle_from_region(canvas_id, region_id):
    """Create a puzzle from a drawn region, then link the region to it.

    Delegates to the SAME PuzzleService.create_puzzle the board's create button
    uses — Discord channel, sheet tab, tagged into the chosen round — so there is
    no duplicate creation logic and no "half-real puzzle" concept.

    Permission is the create path's, not the looser region-drawing bar: making a
    channel and a sheet tab is not the same act as drawing a box. It is not
    organiser-gated, because creating a puzzle from the board is not either.

    Locking mirrors the /hunts/<uid>/puzzles route exactly: hunt_create_lock
    around check+create, because create_puzzle does NOT take that lock itself
    (bot/core is lock-free by convention and callers lock). Taking a second,
    different lock here would be the documented self-deadlock shape.
    """
    from bot.core import canvas as canvas_service
    from bot.core.canvas_shape import ShapeRejected
    from bot.store import CanvasRegionJsonDb, HuntJsonDb, TagGroupJsonDb
    ctx, canvas_row, err = await _canvas_ctx(canvas_id)
    if err:
        return err
    assert ctx is not None and canvas_row is not None
    existing = CanvasRegionJsonDb.get_by_id(region_id)
    if existing is None or existing.canvas_id != canvas_id:
        return jsonify({"error": "region_not_found"}), 404

    body = await request.get_json(silent=True) or {}
    name = (body.get("name") or "").strip()
    # Informs, not locates, when the client says nothing. A locates region is
    # geometry and nothing else — it produces no crop, no evidence row and
    # nothing the puzzle itself can see — so defaulting to it quietly threw away
    # the part of the picture the user had just drawn a box around. Informs
    # keeps that crop as evidence against the puzzle, which is recoverable;
    # picking locates on purpose is not lossy in the same way.
    role = body.get("role") or canvas_service.INFORMS
    if not name:
        return jsonify({"error": "empty_name"}), 400
    if role not in canvas_service.ROLES:
        return jsonify({"error": "bad_role"}), 400

    hunt_obj = HuntJsonDb.get_by_attr(id=ctx["hunt"]["id"])
    assert hunt_obj is not None  # row exists: the visible-hunt check just passed
    target_group = None
    if body.get("round_id"):
        try:
            round_id = int(body["round_id"])
        except (TypeError, ValueError):
            # Client-supplied: a bad id is the same 400 as an unknown one, not
            # an uncaught ValueError surfacing as a 500.
            return jsonify({"error": "bad_round"}), 400
        target_group = TagGroupJsonDb.get_by_attr(id=round_id)
        if target_group is None or target_group.hunt_id != hunt_obj.id:
            return jsonify({"error": "bad_round"}), 400

    bot = bot_app().bot
    cog = puzzles_cog()
    if cog is None:
        return jsonify({"error": "bot_unavailable"}), 503
    guild = bot.get_guild(int(ctx["guild_snowflake"])) if ctx["guild_snowflake"] else None
    puzzle, failed = await _create_puzzle_or_error(
        cog, guild, hunt_obj, target_group, name, body, "create_puzzle_from_region")
    if failed is not None:
        return failed
    assert puzzle is not None  # no failure response means the puzzle was made

    # Link only after the puzzle really exists: a failed create must leave the
    # region exactly as it was, not pointing at a puzzle that was never made.
    import json as _json
    shape = _json.loads(existing.shape)
    link_changed = (existing.puzzle_id != puzzle.id or existing.role != role)
    media_id = None
    if link_changed and role in (canvas_service.INFORMS, canvas_service.LOCATES):
        # Same guard as update_region: promoting a region to a puzzle must not
        # destroy a member's annotations on its crop (M11).
        media_id = await _region_crop_media_id(canvas_row, existing, shape)
    try:
        region = canvas_service.update_region(
            region_id=region_id, hunt_id=hunt_obj.id,
            shape=shape, label=existing.label,
            note=existing.note, puzzle_id=puzzle.id, role=role, media_id=media_id)
    except (ShapeRejected, canvas_service.RegionRejected) as exc:
        return jsonify({"error": str(exc)}), 400

    _notify_board(hunt_obj.uid, ctx["guild_snowflake"])
    if role == canvas_service.LOCATES:
        await refresh_pins_for_puzzles(hunt_obj.id, ctx["guild_snowflake"], [puzzle.id])
    await _audit("create_puzzle_from_region", puzzle_id=puzzle.id,
                 hunt_uid=hunt_obj.uid, detail=name)
    assert region is not None
    return jsonify(web_data.region_to_json(region)), 201


def _crop_and_extract_text(src, rect):
    """Compose crop + OCR in one executor hop.

    Two separate run_in_executor calls (crop, then OCR) would be two
    thread-pool round trips for one interactive click, for no benefit --
    both steps are CPU-bound and happen back to back regardless.
    """
    from bot.core.image_tiler import crop_bytes
    from bot.core.ocr import extract_text
    png, _, _ = crop_bytes(src, rect)
    return extract_text(png)


@actions_bp.route("/canvases/<int:canvas_id>/ocr-preview", methods=["POST"])
@login_required
async def ocr_canvas_region(canvas_id):
    """Extract text from a region's rect, without saving anything.

    Unlike _crop_region_media, failures here ARE surfaced to the caller: the
    whole point of this route is handing the user something back, so a silent
    failure would just look broken. Nothing is written to MediaJsonDb or
    EvidenceJsonDb here -- this is a preview, called before the region is ever
    submitted; the real (persisted) crop still only happens through the
    existing create_region/update_region/create_puzzle_from_region routes.
    """
    from bot.core.canvas_shape import ShapeRejected, rect_bounds
    from bot.core.message_media import media_root
    from bot.store import MediaJsonDb
    ctx, canvas_row, err = await _canvas_ctx(canvas_id)
    if err:
        return err
    assert ctx is not None and canvas_row is not None
    body = await request.get_json(silent=True) or {}
    try:
        rect = rect_bounds(body.get("shape"))
    except ShapeRejected as exc:
        return jsonify({"error": str(exc)}), 400
    media = MediaJsonDb.get_by_id(canvas_row.media_id)
    if media is None:
        return jsonify({"error": "canvas_missing_media"}), 400
    try:
        # Cropping a region decodes the whole sheet, so this contends for the
        # same memory as a pyramid build -- the bound _crop_region_media already
        # uses, which this route bypassed via the default executor (M10).
        text = await run_bounded_image_work(
            _crop_and_extract_text, media_root() / media.path, rect)
    except Exception:
        logger.exception("OCR failed for canvas media %s", media.id)
        return jsonify({"error": "ocr_failed"}), 500
    return jsonify({"text": text})
