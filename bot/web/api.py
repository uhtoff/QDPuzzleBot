"""Dashboard read API and live-activity WebSocket."""
import asyncio
import contextlib
import json
import logging
import re
import time
from typing import Any
from types import SimpleNamespace

import discord
from quart import Blueprint, jsonify, make_response, request, send_file, session, websocket

from .typed_app import bot_app, puzzles_cog

from . import data, events, unread, ws_ticket
from .auth import (
    ADMIN_ROLES,
    current_user,
    get_or_fetch_member,
    hunt_visible,
    login_required,
    resolve_membership,
    user_can_manage,
)
from bot.core import sheet_presence
from bot.core import channel_relay, drive_sharing, page_match, role_gate, role_panel, usage
from bot.store import HuntJsonDb, MultiTeamDb
from bot.core.sheet_location import (SheetLocation, drive_folder_link, file_kind,
                                      lookup_sheet_mode, puzzle_location, spreadsheet_link)
from bot.utils import config
from bot.utils.urls import sep_or_default, url_is_guess
from bot.core.role_gate import organiser_gate_active

logger = logging.getLogger(__name__)

api_bp = Blueprint("api", __name__, url_prefix="/api")

# How often the live-activity WebSocket re-checks that the connected user still
# belongs to a guild (so a kick/role-change ends the stream within this window).
_WS_AUTH_REFRESH_SECONDS = 60
# Idle wait between server pings. Chrome keeps an extension service worker alive
# while websocket messages flow (116+), so the socket must never go quiet.
_WS_PING_SECONDS = 20


def _sheet_base(sheet_id):
    return f"https://docs.google.com/spreadsheets/d/{sheet_id}/edit#gid=" if sheet_id else None


async def _maybe_schedule_hunt_share(user_id: int, hunt: dict) -> None:
    """Lazy first-load fallback: if *user_id* has linked a Google account and
    any Drive target of active *hunt* is not yet recorded as shared with their
    current email, schedule a non-blocking Drive share. Runs on every board
    poll, so a settled answer is memoised in drive_sharing (no DB at all on a
    hit) and a share that is backing off after a failure is not rescheduled.
    Never fails the caller."""
    if not config.web_google_oauth_enabled:
        return
    targets = drive_sharing.hunt_share_targets(hunt)
    if not targets:
        return
    hunt_id = int(hunt["id"])
    if drive_sharing.share_check_settled(user_id, hunt_id, targets):
        return
    try:
        link = await data.get_user_google_link(user_id)
        if link is None:
            drive_sharing.remember_share_check(user_id, hunt_id, None, targets)
            return
        shared = await data.get_user_shared_files(user_id, targets)
        email = str(link["google_email"])
        missing = [fid for fid in targets if shared.get(fid) != email]
        if not missing:
            drive_sharing.remember_share_check(user_id, hunt_id, email, targets)
            return
        if all(drive_sharing.is_share_cooled_down(fid, user_id, email) for fid in missing):
            return
        drive_sharing.schedule_ensure_user_hunt_shared(bot_app().bot, hunt, user_id)
    except Exception:
        logger.warning(
            "Lazy Drive share check failed for hunt %s user %s",
            hunt.get("id"), user_id, exc_info=True,
        )


@api_bp.route("/guilds")
@login_required
async def list_guilds():
    """Return the guilds the current user belongs to.
    Pass ?admin=1 to restrict to guilds where the user holds an admin role."""
    user = current_user()
    assert user is not None  # @login_required
    admin_only = request.args.get("admin") == "1"
    membership, _ = await resolve_membership(user["id"])
    guilds_map = await data.get_guilds_map()
    result = []
    for guild_id, info in guilds_map.items():
        snowflake = info["guild_snowflake"]
        if snowflake not in membership:
            continue
        can_administer = await user_can_manage(user["id"], snowflake, roles=ADMIN_ROLES)
        if admin_only and not can_administer:
            continue
        # Only the ADMIN tier's pinned state travels here, for the dashboard's
        # "not pinned" banner. An unpinned ORGANISER tier is a legitimate steady
        # state (the small-team convenience, M9), and nagging about it would train
        # people to ignore the banner that matters.
        guild = bot_app().bot.get_guild(int(snowflake)) if snowflake else None
        # The New hunt form's suggested team name: this server's last one. A sync
        # DB read, so on a worker thread rather than holding up the event loop.
        suggestion = await asyncio.to_thread(HuntJsonDb.latest_team_name, guild_id)
        result.append({
            "id": guild_id,
            "guild_snowflake": str(snowflake) if snowflake else None,
            "guild_name": info["guild_name"],
            "can_administer": can_administer,
            # The server's "voice channel for every puzzle" default, which the
            # New hunt form starts its checkbox from (as !hunt and setup use it).
            "voice_per_puzzle_default": bool(info.get("use_voice_channels")),
            "team_name_suggestion": suggestion,
            "admin_tier_pinned": (
                role_gate.tier_is_pinned(guild, ADMIN_ROLES) if guild is not None
                else True   # unresolvable guild: stay quiet rather than cry wolf
            ),
        })
    return jsonify({"guilds": result})


@api_bp.route("/hunts")
@login_required
async def list_hunts():
    """Hunts visible to the current user, split into active and archived (old)."""
    user = current_user()
    assert user is not None  # @login_required
    membership, roles_by_guild = await resolve_membership(user["id"])
    guilds_map = await data.get_guilds_map()
    hunts = await data.get_all_hunts()

    visible = [h for h in hunts if hunt_visible(h, membership, roles_by_guild, guilds_map)]
    # Counted only for the hunts this person can see: a hidden hunt's size is not theirs to learn.
    progress = await data.get_hunt_progress([h["id"] for h in visible])
    active, archived = [], []
    for hunt in visible:
        payload = data.hunt_to_json(hunt, guilds_map, progress.get(hunt["id"], (0, 0)))
        (archived if hunt["archived"] else active).append(payload)
    return jsonify({"active": active, "archived": archived})


def _team_labeller(rows: list[dict], guilds_map: dict):
    """A hunt's team label: its team name when set; otherwise the guild name, or
    the gating role's name where two or more of *rows* share a guild."""
    guild_counts: dict = {}
    for h in rows:
        guild_counts[h["guild_id"]] = guild_counts.get(h["guild_id"], 0) + 1

    def _team(h) -> str | None:
        if h.get("team_name"):
            return h["team_name"]
        info = guilds_map.get(h["guild_id"], {})
        name = info.get("guild_name")
        if guild_counts.get(h["guild_id"], 0) < 2:
            return name
        snowflake = info.get("guild_snowflake")
        bot = getattr(bot_app(), "bot", None)  # absent before the bot is attached
        guild = bot.get_guild(int(snowflake)) if bot is not None and snowflake else None
        role = guild.get_role(h["role_id"]) if guild is not None and h.get("role_id") else None
        return role.name if role is not None else name

    return _team


@api_bp.route("/page-match", methods=["GET", "POST"])
@login_required
async def page_match_route():
    """Which hunt a browser page is for, and that hunt's puzzles ranked against it."""
    user = current_user()
    assert user is not None  # @login_required
    # POST (JSON body) is the 1.4.1 extension; GET (query) keeps old 1.4.0 copies working.
    if request.method == "POST":
        params = await request.get_json(silent=True)
        if not isinstance(params, dict):
            params = {}
    else:
        params = request.args
    page_url = params.get("url") or ""
    if not isinstance(page_url, str) or not page_url.lower().startswith(("http://", "https://")):
        return jsonify({"error": "bad_url"}), 400
    raw_title = params.get("title")
    title = raw_title if isinstance(raw_title, str) else ""
    raw_explicit = params.get("hunt_uid")
    explicit_uid = raw_explicit if isinstance(raw_explicit, str) and raw_explicit else None
    raw_hint = params.get("hint_uid")
    hint_uid = raw_hint if isinstance(raw_hint, str) and raw_hint else None

    membership, roles_by_guild = await resolve_membership(user["id"])
    guilds_map = await data.get_guilds_map()
    rows = [h for h in await data.get_all_hunts()
            if not h["archived"] and hunt_visible(h, membership, roles_by_guild, guilds_map)]
    by_uid = {h["uid"]: h for h in rows}
    groups_by_hunt = _by_hunt(await data.get_link_groups([h["id"] for h in rows]))
    if hint_uid not in by_uid:
        hint_uid = None

    chosen_row = None
    tied: list = []
    if explicit_uid is not None:
        chosen_row = by_uid.get(explicit_uid)
        if chosen_row is None:
            return jsonify({"error": "not_found"}), 404
    else:
        rows_by_id = {h["id"]: h for h in rows}
        url_rows: dict[int, list[dict]] = {}
        for r in await data.get_puzzle_urls_for_hunts([h["id"] for h in rows]):
            url_rows.setdefault(r["hunt_id"], []).append(r)
        hand_set = {hid: page_match.hand_set_urls(rows_by_id[hid], rs)
                    for hid, rs in url_rows.items()}
        cands = [page_match.HuntCandidate(
            h["uid"], h["name"], h["url"] or "",
            page_match.hunt_sites(h["url"] or "", hand_set.get(h["id"], [])
                                  + [g["url"] for g in groups_by_hunt.get(h["id"], [])]))
            for h in rows]
        chosen, tied_c = page_match.detect_hunt(page_url, cands, hint_uid)
        chosen_row = by_uid[chosen.uid] if chosen else None
        tied = [by_uid[c.uid] for c in tied_c]

    tied_uids = {h["uid"] for h in tied}
    rest = sorted((h for h in rows if h["uid"] not in tied_uids),
                  key=lambda h: h["name"].casefold())
    ordered = tied + rest

    _team = _team_labeller(ordered, guilds_map)

    candidates = [{"uid": h["uid"], "name": h["name"], "team": _team(h)} for h in ordered]

    puzzles: list = []
    groups: list = []
    if chosen_row is not None:
        hunt_groups = groups_by_hunt.get(chosen_row["id"], [])
        snowflake = guilds_map.get(chosen_row["guild_id"], {}).get("guild_snowflake")
        hunt_puzzles = await data.get_hunt_puzzles(chosen_row, snowflake)
        kinds = {p["id"]: page_match.puzzle_kind(p) for p in hunt_puzzles}
        # A group's kind is its target's: the extension colours its badge by it.
        targets = {g["id"]: g["target_puzzle_id"] for g in hunt_groups}
        groups = [{**g, "kind": kinds.get(targets[g["id"]])}
                  for g in page_match.rank_groups(hunt_groups, title, page_url)]
        ranked = page_match.rank_puzzles(hunt_puzzles, chosen_row, title, page_url)
        puzzles = [{"id": r.id, "name": r.name, "url": r.url,
                    "url_is_guess": r.url_is_guess, "solved": r.solved,
                    "sheet_url": r.sheet_url, "score": r.score,
                    "kind": kinds[r.id]} for r in ranked]
    return jsonify({
        "hunt": ({"uid": chosen_row["uid"], "name": chosen_row["name"],
                 "team": _team(chosen_row)} if chosen_row else None),
        "candidates": candidates,
        "puzzles": puzzles,
        "groups": groups,
    })


def _by_hunt(rows):
    """{hunt_id: its rows}, in the order given."""
    out: dict[int, list[dict]] = {}
    for r in rows:
        out.setdefault(r["hunt_id"], []).append(r)
    return out


@api_bp.route("/page-keys")
@login_required
async def page_keys_route():
    """Every visible, unarchived hunt's sites and the URL tokens that single out
    its puzzles and target groups, for the extension's chat on any page. Every
    group is listed with its own page (``url``), plain ones and empty ones too;
    1.8.0 skips a group whose target it cannot find."""
    user = current_user()
    assert user is not None  # @login_required
    membership, roles_by_guild = await resolve_membership(user["id"])
    guilds_map = await data.get_guilds_map()
    rows = [h for h in await data.get_all_hunts()
            if not h["archived"] and hunt_visible(h, membership, roles_by_guild, guilds_map)]
    puzzle_rows, tag_rows = await data.get_page_key_rows(rows)
    pz_by_hunt = _by_hunt(puzzle_rows)
    tags_by_hunt = _by_hunt(tag_rows)
    groups_by_hunt = _by_hunt(await data.get_link_groups([h["id"] for h in rows]))
    team = _team_labeller(rows, guilds_map)

    hunts = []
    for h in rows:
        pzs = pz_by_hunt.get(h["id"], [])
        tags = tags_by_hunt.get(h["id"], [])
        groups = groups_by_hunt.get(h["id"], [])
        kinds = data.target_kinds(tags)
        group_ids: dict[int, set[int]] = {}
        for t in tags:
            group_ids.setdefault(t["puzzle_id"], set()).add(t["group_id"])
        guess = {p["id"]: url_is_guess(
            p["url"], h["url"], h.get("puzzle_prefix"),
            sep_or_default(h.get("url_sep")), p["name"]) for p in pzs}
        # The hand-set links, as page_match.hand_set_urls picks them, from the one guess pass,
        # and the groups' own.
        sites = page_match.hunt_sites(h["url"] or "", [
            p["url"] for p in pzs if (p["url"] or "").strip() and not guess[p["id"]]]
            + [g["url"] for g in groups])
        keys = page_match.derive_keys(
            h["url"] or "", sites,
            [page_match.KeySource(p["id"], p["url"] or "",
                                  frozenset(group_ids.get(p["id"], ())), guess[p["id"]],
                                  p["name"] or "")
             for p in pzs],
            {g["id"]: g["target_puzzle_id"] for g in groups})
        hunts.append({
            "uid": h["uid"], "name": h["name"], "team": team(h),
            "sites": sorted(sites),
            "puzzles": [{"id": p["id"], "name": p["name"], "sheet_url": p["sheet_url"],
                         "url": p["url"] or "", "url_is_guess": guess[p["id"]],
                         "solved": p["solved"], "keys": keys.puzzles.get(p["id"], [])}
                        for p in pzs],
            "groups": [{"id": g["id"], "name": g["name"], "url": g["url"],
                        "target_puzzle_id": g["target_puzzle_id"],
                        "kind": kinds.get(g["target_puzzle_id"]),
                        "keys": keys.groups.get(g["id"], [])}
                       for g in groups],
        })
    return jsonify({"hunts": hunts})


@api_bp.route("/page-feedback", methods=["POST"])
@login_required
async def page_feedback_route():
    """Audit-only log of a page-match correction made in the extension."""
    from bot.web.actions import _audit
    body = await request.get_json(silent=True)
    if not isinstance(body, dict):
        body = {}
    page_url = body.get("page_url")
    if not isinstance(page_url, str) or not page_url.lower().startswith(("http://", "https://")):
        return jsonify({"error": "bad_url"}), 400
    action = body.get("action")
    if not isinstance(action, str) or action not in page_match.FEEDBACK_ACTIONS:
        return jsonify({"error": "bad_action"}), 400
    chosen = body.get("chosen_puzzle_id")
    if not isinstance(chosen, int) or isinstance(chosen, bool):
        return jsonify({"error": "bad_puzzle"}), 400
    title = body.get("title")
    hunt_uid = body.get("hunt_uid")
    await _audit(
        "page_match_feedback", puzzle_id=chosen,
        hunt_uid=hunt_uid[:64] if isinstance(hunt_uid, str) else None,
        detail=page_match.feedback_detail(
            page_url, title if isinstance(title, str) else "", body.get("matched"), action))
    return jsonify({"ok": True})


async def _load_visible_hunt(uid):
    """Return (hunt_row, guild_info) if the current user may see it, else (None, status)."""
    user = current_user()
    assert user is not None  # every caller is behind @login_required
    hunt = await data.get_hunt_by_uid(uid)
    if not hunt:
        return None, 404
    membership, roles_by_guild = await resolve_membership(user["id"])
    guilds_map = await data.get_guilds_map()
    if not hunt_visible(hunt, membership, roles_by_guild, guilds_map):
        return None, 403
    guild_info = guilds_map.get(hunt["guild_id"], {})
    usage.set_current(guild=guild_info.get("guild_snowflake"), hunt=usage.hunt_row_label(hunt))
    return hunt, guild_info


@api_bp.route("/hunts/<uid>")
@login_required
async def hunt_detail(uid):
    user = current_user()
    assert user is not None  # @login_required
    hunt, guild_or_status = await _load_visible_hunt(uid)
    if hunt is None:
        assert isinstance(guild_or_status, int)  # the (None, status) branch
        return jsonify({"error": "not_found_or_forbidden"}), guild_or_status
    assert isinstance(guild_or_status, dict)  # the (hunt, guild_info) branch

    await _maybe_schedule_hunt_share(int(user["id"]), hunt)

    guild_snowflake = guild_or_status.get("guild_snowflake")
    puzzles = await data.get_hunt_puzzles(hunt, guild_snowflake)
    rollups = await data.get_rollups_by_tag_group(hunt["id"])
    all_groups = await data.get_all_tag_groups(hunt["id"])
    hunt_sheets = await data.get_hunt_sheets(hunt)
    # Before the board is built: its groups hold these same puzzle dicts.
    data.attach_group_files(puzzles, all_groups)
    data.attach_priorities(puzzles, all_groups)
    board = data.build_board(puzzles, rollups, all_groups)
    solved = sum(1 for p in puzzles if p["solved"])
    # Archived hunts are read-only even for organisers.
    can_manage = (not hunt["archived"]) and await user_can_manage(user["id"], guild_snowflake)
    can_administer = await user_can_manage(user["id"], guild_snowflake, roles=ADMIN_ROLES)
    _guild = bot_app().bot.get_guild(int(guild_snowflake)) if guild_snowflake else None
    # Fail safe: an unresolvable guild is treated as gated (organiser_gate_active
    # True), never as a bypass.
    gate_active = organiser_gate_active(_guild) if _guild is not None else True
    # Gating status: a non-zero role_id means the hunt is gated to a team role.
    # Resolve the role's name (best-effort) so the dashboard can show it.
    gating_role_id = hunt.get("role_id") or 0
    gating_role_name = None
    if gating_role_id and _guild is not None:
        _role = _guild.get_role(gating_role_id)
        if _role is not None:
            gating_role_name = _role.name
    from bot.core.puzzle_service import CREATE_META_TYPES
    mt = MultiTeamDb.for_hunt(hunt["id"])
    # The team's name is its hub role's (every team in a multi-team hunt shares
    # the hunt name); None if the bot can no longer see that role.
    roster = (role_panel.find_roster_role(bot_app().bot, hunt["roster_role_id"])
              if mt is not None and hunt.get("roster_role_id") else None)
    # Where this team finished (None until it has) of how many: the board's
    # "Complete · 3rd of 5" badge. Names stay in the team's congrats message.
    from bot.core.multi_team import finish_place
    place, team_count = (finish_place(MultiTeamDb.members(mt["multi_team_id"]), hunt["id"])
                         if mt is not None else (None, 0))
    return jsonify({
        "hunt": {
            "uid": hunt["uid"],
            "name": hunt["name"],
            "team_name": hunt.get("team_name"),
            "url": hunt["url"],
            "archived": bool(hunt["archived"]),
            "is_gated": bool(gating_role_id),
            # A team hunt (tied to a hub role); the role id itself stays server-side.
            "is_team_hunt": bool(hunt.get("roster_role_id")),
            # Set when the hunt is one team of a multi-team hunt on a hub.
            "multi_team": ({"name": mt["name"], "completed": mt["completed_time"] is not None,
                            "archived": mt["archived_time"] is not None,
                            "team": hunt.get("team_name") or (
                                roster.name if roster is not None else None),
                            "place": place, "team_count": team_count}
                           if mt is not None else None),
            "role_name": gating_role_name,
            "guild_snowflake": str(guild_snowflake) if guild_snowflake else None,
            "sheet_base_url": _sheet_base(hunt["google_sheet_id"]),
            "solved_sheet_base_url": _sheet_base(hunt["solved_sheet_id"]),
            "sheet_url": spreadsheet_link(hunt["google_sheet_id"]),
            "solved_sheet_url": spreadsheet_link(hunt["solved_sheet_id"]),
            # The Meta Matching tab in the hunt's spreadsheet; None until the bot makes it.
            "matching_sheet_url": SheetLocation(
                hunt["google_sheet_id"], hunt.get("matching_sheet_page_id")).url,
            "sheet_mode": hunt.get("sheet_mode") or "tabs",
            "drive_folder_url": drive_folder_link(hunt.get("drive_folder_id")),
            # The general channel, so the dashboard can name Discord links into it.
            "channel_id": str(hunt["channel_id"]) if hunt.get("channel_id") else None,
            "can_manage": can_manage,
            "can_administer": can_administer,
            "organiser_gate_active": gate_active,
            "start_timestamp": hunt.get("start_timestamp"),
            "end_timestamp": hunt.get("end_timestamp"),
            "username": hunt.get("username") or "",
            "password": hunt.get("password") or "",
            "url_sep": sep_or_default(hunt.get("url_sep")),
            "puzzle_prefix": hunt.get("puzzle_prefix") or "puzzle",
            **data.voice_fields(guild_snowflake, hunt.get("voice_channel_id")),
            "voice_per_puzzle": bool(hunt.get("voice_per_puzzle")),
            # In a groups hunt: ungrouped puzzles share the hunt's spreadsheet
            # (the default) or get a file each.
            "shared_unassigned_sheet": hunt.get("shared_unassigned_sheet") is None
            or bool(hunt.get("shared_unassigned_sheet")),
            "header_style": hunt.get("header_style") or "full",
            "canvas_enabled": bool(hunt.get("canvas_enabled")),
        },
        "summary": {"total": len(puzzles), "solved": solved},
        "board": board,
        "hunt_sheets": hunt_sheets,
        "meta_types": list(CREATE_META_TYPES),
    })


@api_bp.route("/puzzles/by-sheet")
@login_required
async def puzzle_by_sheet():
    """Which puzzle does this Google Sheets URL belong to? (chat extension)"""
    user = current_user()
    assert user is not None
    not_found = (jsonify({"error": "not_found_or_forbidden"}), 404)
    spreadsheet = (request.args.get("spreadsheet") or "").strip()
    if not spreadsheet:
        return not_found
    gid = request.args.get("gid", type=int)  # non-integer -> None (absent)
    found = await data.find_puzzle_by_sheet(spreadsheet, gid)
    moved_to = None
    if found is None and request.args.get("moved") == "1":
        # Opt-in (extension 1.8+): an address a tab has left is answered with
        # the puzzle and where its tab is now, so the extension can send the
        # browser tab on. Tried before the hunt-sheet fallback: an old tab of
        # the hunt's own spreadsheet would otherwise answer with the general
        # chat. Older copies omit the flag and get what they always did.
        found = await data.find_moved_sheet(spreadsheet, gid)
        moved_to = None if found is None else found["moved_to"]
    if found is None and request.args.get("hunt_sheets") == "1":
        # Opt-in (extension 1.3+): the hunt's own spreadsheet on a tab that is no
        # puzzle's (Reference, Meta Matching) answers with the hunt's general
        # chat, so the extension can reuse that tab. Older copies omit the flag
        # and keep getting the 404.
        hunts = await data.find_hunts_by_sheet(spreadsheet)
        if not hunts:
            return not_found
        membership, roles_by_guild = await resolve_membership(user["id"])
        guilds_map = await data.get_guilds_map()
        hunt = next((h for h in hunts if hunt_visible(h, membership, roles_by_guild, guilds_map)),
                    None)
        if hunt is None:
            return not_found
        await _maybe_schedule_hunt_share(int(user["id"]), hunt)
        return _hunt_chat_reply(hunt, guilds_map.get(hunt["guild_id"], {}).get("guild_snowflake"),
                                hunt_sheet=True)
    return await _puzzle_chat_reply(user, found, moved_to=moved_to)


@api_bp.route("/puzzles/<int:puzzle_id>/chat")
@login_required
async def puzzle_chat(puzzle_id):
    """The puzzle open in a dashboard drawer, in the by-sheet lookup's shape, so
    the chat extension's panel can follow the drawer (the board's ?puzzle=)."""
    user = current_user()
    assert user is not None
    return await _puzzle_chat_reply(user, await data.find_puzzle_by_id(puzzle_id))


@api_bp.route("/groups/<int:group_id>/chat")
@login_required
async def group_chat_route(group_id):
    """What a group's own page shows: its general chat or, when it has none, its
    target's chat (that puzzle's own reply, so a post goes to the chat on screen)."""
    user = current_user()
    assert user is not None
    not_found = (jsonify({"error": "not_found_or_forbidden"}), 404)
    found = await data.find_group_by_id(group_id)
    if found is None:
        return not_found
    group, hunt = found["group"], found["hunt"]
    membership, roles_by_guild = await resolve_membership(user["id"])
    guilds_map = await data.get_guilds_map()
    if not hunt_visible(hunt, membership, roles_by_guild, guilds_map):
        return not_found
    if not group["chat_channel_id"] and group["target_puzzle_id"]:
        target = await data.find_puzzle_by_id(group["target_puzzle_id"])
        if target is not None:
            return await _puzzle_chat_reply(user, target, group_id=group_id)
    await _maybe_schedule_hunt_share(int(user["id"]), hunt)
    return _general_chat_reply(
        hunt, guilds_map.get(hunt["guild_id"], {}).get("guild_snowflake"),
        name=group["name"] or "", channel_id=group["chat_channel_id"],
        page_url=group["url"] or None, group_id=group_id, group_chat=True)


def _hunt_sheet_url(hunt):
    """The hunt's Reference TAB, for the extension's header. None until the bot has
    found the tab: a link to the spreadsheet alone could land on a puzzle's tab."""
    return SheetLocation(hunt.get("google_sheet_id") or "",
                         hunt.get("reference_sheet_page_id")).url


async def _puzzle_chat_reply(user, found, *, moved_to=None, **extra):
    """The extension's puzzle-chat reply for a lookup result, or the 404 shared
    by unknown and hidden puzzles (don't reveal which). *moved_to*: the address
    asked for is an old one, and this is the link to the tab's current place
    (top-level ``moved`` and ``moved_to``). *extra*: more keys for the puzzle."""
    not_found = (jsonify({"error": "not_found_or_forbidden"}), 404)
    if found is None:
        return not_found
    puzzle, hunt = found["puzzle"], found["hunt"]
    membership, roles_by_guild = await resolve_membership(user["id"])
    guilds_map = await data.get_guilds_map()
    if not hunt_visible(hunt, membership, roles_by_guild, guilds_map):
        return not_found
    await _maybe_schedule_hunt_share(int(user["id"]), hunt)
    guild_snowflake = guilds_map.get(hunt["guild_id"], {}).get("guild_snowflake")
    channel_id = puzzle["channel_id"]
    return jsonify({
        "puzzle": {
            "id": puzzle["id"],
            "name": puzzle["name"],
            "solved": bool(puzzle["solved"]),
            "channel_id": str(channel_id) if channel_id else None,
            "discord_url": (f"https://discord.com/channels/{guild_snowflake}/{channel_id}"
                            if guild_snowflake and channel_id else None),
            "sheet_url": puzzle_location(data._hunt_sheets_view(hunt), SimpleNamespace(
                google_sheet_id=puzzle["google_sheet_id"],
                on_solved_sheet=bool(puzzle["on_solved_sheet"]),
                google_page_id=puzzle["google_page_id"])).url,
            "page_url": puzzle.get("url") or None,
            "hunt_uid": hunt["uid"],
            "hunt_archived": bool(hunt["archived"]),
            # How the extension matches a browser tab to THIS puzzle, not the
            # hunt's mode: "files" when its spreadsheet holds only this puzzle,
            # "tabs" when it shares one (sheet_location.lookup_sheet_mode). So a
            # hunt holding both kinds needs no extension change.
            "sheet_mode": lookup_sheet_mode(found.get("file_kind") or file_kind(
                data._hunt_sheets_view(hunt), SimpleNamespace(
                    google_sheet_id=puzzle["google_sheet_id"],
                    on_solved_sheet=bool(puzzle["on_solved_sheet"])))),
            "hunt_sheet_url": _hunt_sheet_url(hunt),
            **extra,
            # The extension's Close solved may close the last tab of the solved
            # spreadsheet, never of the hunt's live one (tabs hunts).
            "on_solved_sheet": bool(puzzle["on_solved_sheet"]),
        },
        "bridge_enabled": bool(config.web_bridge_enabled),
        **({"moved": True, "moved_to": moved_to} if moved_to else {}),
    })


@api_bp.route("/hunts/<uid>/chat")
@login_required
async def hunt_chat(uid):
    """The hunt's general channel, in the by-sheet lookup's shape, for the chat
    extension's panel while the hunt board is open on the dashboard. Not a
    puzzle: no id, never solved, no sheet."""
    hunt, guild_or_status = await _load_visible_hunt(uid)
    if hunt is None:
        # 404 for hidden as well as missing: don't reveal which.
        return jsonify({"error": "not_found_or_forbidden"}), 404
    assert isinstance(guild_or_status, dict)  # the (hunt, guild_info) branch
    return _hunt_chat_reply(hunt, guild_or_status.get("guild_snowflake"))


def _hunt_chat_reply(hunt, guild_snowflake, **extra):
    """The hunt's general channel, plus any *extra* keys (``hunt_sheet``)."""
    return _general_chat_reply(hunt, guild_snowflake, name=hunt["name"],
                               channel_id=hunt.get("channel_id"), hunt_chat=True, **extra)


def _general_chat_reply(hunt, guild_snowflake, *, name, channel_id, page_url=None, **extra):
    """A general chat, the hunt's or a group's, in the extension's puzzle-chat
    shape: no id, never solved, no sheet. *extra* says whose it is."""
    return jsonify({
        "puzzle": {
            "id": None,
            "name": f"{name} (general)",
            "solved": False,
            "channel_id": str(channel_id) if channel_id else None,
            "discord_url": (f"https://discord.com/channels/{guild_snowflake}/{channel_id}"
                            if guild_snowflake and channel_id else None),
            "sheet_url": None,
            "page_url": page_url,
            "hunt_uid": hunt["uid"],
            "hunt_archived": bool(hunt["archived"]),
            "sheet_mode": None,
            "hunt_sheet_url": _hunt_sheet_url(hunt),
            **extra,
        },
        "bridge_enabled": bool(config.web_bridge_enabled),
    })


@api_bp.route("/hunts/<uid>/unread", methods=["POST"])
@login_required
async def hunt_unread(uid):
    """Which of the hunt's chats have messages newer than the extension's read
    markers, for its unread list. Read-only: a POST only because the markers can
    outgrow a query string. Read state itself stays in the extension."""
    user = current_user()
    assert user is not None
    hunt, guild_or_status = await _load_visible_hunt(uid)
    if hunt is None:
        # 404 for hidden as well as missing: don't reveal which.
        return jsonify({"error": "not_found_or_forbidden"}), 404
    assert isinstance(guild_or_status, dict)  # the (hunt, guild_info) branch
    parsed = unread.parse_markers(await request.get_json(silent=True))
    if parsed is None:
        return jsonify({"error": "bad_markers"}), 400
    baseline, read = parsed
    guild_snowflake = guild_or_status.get("guild_snowflake")
    puzzles = await data.get_hunt_puzzles(hunt, guild_snowflake)
    groups = await data.get_group_chats(hunt["id"])
    ids = ([int(hunt["channel_id"])] if hunt.get("channel_id") else []) + [
        int(g["chat_channel_id"]) for g in groups] + [
        int(p["channel_id"]) for p in puzzles
        if p.get("channel_id") and not p.get("mini_of")]
    own = await data.get_own_last_message_ids(ids, int(user["id"]), baseline)
    markers = unread.effective_markers(ids, baseline, read, own)
    counts = await data.get_unread_counts(markers)
    lasts = await data.get_messages_by_ids([c["last_id"] for c in counts.values()])
    return jsonify({"channels": unread.build_channels(
        hunt, puzzles, guild_snowflake, markers, counts, lasts,
        solve_markers=unread.effective_markers(ids, baseline, read, {}), groups=groups),
        # A string: a Discord id outgrows a JS number. The extension uses it to
        # treat the user's own live messages as read, as `own` does here.
        "self_id": str(user["id"]),
        # The panel names the hunt when it shows this list on a tab outside it.
        "hunt_name": hunt["name"],
        "hunt_sheet_url": _hunt_sheet_url(hunt),
        # This server's clock. Read markers are made in the extension but judged
        # here (against message ids and solve times), so it corrects its own
        # clock by this rather than trusting the machine it runs on.
        "server_time_ms": int(time.time() * 1000)})


@api_bp.route("/channels/<int:channel_id>/messages")
@login_required
async def channel_messages(channel_id):
    user = current_user()
    assert user is not None
    membership, roles_by_guild = await resolve_membership(user["id"])
    if not await _channel_messages_visible(channel_id, membership, roles_by_guild):
        return jsonify({"error": "not_found_or_forbidden"}), 404
    before = request.args.get("before", type=int)
    limit = request.args.get("limit", default=50, type=int)
    messages = await data.get_channel_messages(channel_id, before=before, limit=limit)
    return jsonify({"messages": messages})


async def _member_channel_gate(user, channel_id: int, hunt, *,
                               allow_thread: bool = False,
                               require_attach: bool = False) -> tuple[Any, Any]:
    """The Discord-side gate for posting into a channel as `user`.

    Returns (channel, member) when the member may post there, else a ready
    (response, status) pair. A relay webhook ignores Discord permissions, so
    the guild/channel/member lookup, the timeout and view_channel +
    send_messages are all enforced here. Shared by every route that posts
    on a member's behalf.

    With `allow_thread`, `channel_id` may name a thread (a mini puzzle's
    channel): it is resolved with get_channel_or_thread and gated as Discord
    gates a thread — view_channel plus send_messages_in_threads, both from
    Thread.permissions_for (the parent's permissions, adjusted). A locked
    thread also needs manage_threads, as in Discord.

    With `require_attach` (a post carrying a file), attach_files is needed too."""
    guilds_map = await data.get_guilds_map()
    snowflake = guilds_map.get(hunt["guild_id"], {}).get("guild_snowflake")
    guild = bot_app().bot.get_guild(int(snowflake)) if snowflake else None
    if guild is None:
        channel = None
    elif allow_thread:
        channel = guild.get_channel_or_thread(channel_id)
    else:
        channel = guild.get_channel(channel_id)
    member = await get_or_fetch_member(guild, int(user["id"])) if channel is not None else None
    if guild is None or channel is None or member is None:
        return jsonify({"error": "not_found_or_forbidden"}), 404

    is_thread = isinstance(channel, discord.Thread)
    try:
        perms = channel.permissions_for(member)
    except discord.ClientException:
        # Thread.permissions_for raises when the parent channel is not cached.
        return jsonify({"error": "not_found_or_forbidden"}), 404
    can_send = perms.send_messages_in_threads if is_thread else perms.send_messages
    if member.is_timed_out() or not (perms.view_channel and can_send):
        return jsonify({"error": "forbidden"}), 403
    if is_thread and channel.locked and not perms.manage_threads:
        return jsonify({"error": "forbidden"}), 403
    if require_attach and not perms.attach_files:
        return jsonify({"error": "forbidden"}), 403
    return channel, member


@api_bp.route("/channels/<int:channel_id>/messages", methods=["POST"])
@login_required
async def post_channel_message(channel_id):
    """Reply into a puzzle channel, hunt general channel or group chat as the
    logged-in member, via a relay webhook.

    A webhook ignores Discord permissions, so every gate is enforced here."""
    body = await request.get_json(silent=True)
    content = body.get("content") if isinstance(body, dict) else None
    if not isinstance(content, str):
        return jsonify({"error": "empty"}), 400
    content = content.strip()
    if not content:
        return jsonify({"error": "empty"}), 400
    if len(content) > 2000:
        return jsonify({"error": "too_long"}), 400
    if content.startswith("!"):
        return jsonify({"error": "command"}), 400

    user = current_user()
    assert user is not None
    membership, roles_by_guild = await resolve_membership(user["id"])
    hunt = await data.get_hunt_by_channel_id(channel_id)
    guilds_map = await data.get_guilds_map()
    if hunt is None or not hunt_visible(hunt, membership, roles_by_guild, guilds_map):
        return jsonify({"error": "not_found_or_forbidden"}), 404
    if hunt["archived"]:
        return jsonify({"error": "archived"}), 403

    gated = await _member_channel_gate(user, channel_id, hunt)
    if isinstance(gated[1], int):
        return gated
    channel, member = gated

    try:
        message_id = await channel_relay.send_as(channel, member, content)
    except discord.HTTPException:
        logger.exception("relay send failed for channel %s", channel_id)
        return jsonify({"error": "send_failed"}), 502
    return jsonify({"id": str(message_id)}), 201


_POST_MAX_BYTES = 10 * 1024 * 1024
_POST_EXT = {"image/png": "png", "image/jpeg": "jpg"}


async def _post_target(hunt, media_id, form):
    """Resolve and check (channel_id, puzzle_id, slug_name, link_puzzle_id)
    for a media post. The client's ids are untrusted: every one must belong
    to `hunt`, and the media must really be on the named puzzle/evidence.
    Returns (None, (response, status)) on any mismatch.

    link_puzzle_id is the dashboard link's puzzle param: None (the
    image-only form) for a mini puzzle, which is not in the board's puzzle
    list, so ?puzzle=<mini> would show "That puzzle no longer exists"."""
    from bot.store import EvidenceJsonDb, PuzzleImageJsonDb, PuzzleJsonDb
    bad = (None, (jsonify({"error": "not_on_puzzle"}), 404))
    raw_p, raw_e = form.get("puzzle_id"), form.get("evidence_id")
    if (raw_p is None) == (raw_e is None):
        return None, (jsonify({"error": "bad_target"}), 400)
    try:
        target_id = int(raw_p if raw_p is not None else raw_e)
    except ValueError:
        return None, (jsonify({"error": "bad_target"}), 400)

    def _own_puzzle(pid):
        puzzle = PuzzleJsonDb.get_by_attr(id=pid)
        return puzzle if puzzle is not None and puzzle.hunt_id == hunt["id"] else None

    def _found(puzzle):
        link_id = None if puzzle.mini_of is not None else puzzle.id
        return (puzzle.channel_id, puzzle.id, puzzle.name, link_id), None

    if raw_p is not None:
        puzzle = _own_puzzle(target_id)
        if puzzle is None:
            return bad
        on_puzzle = {i.media_id for i in PuzzleImageJsonDb.get_by_puzzle(puzzle.id)}
        on_puzzle |= {e.media_id for e in EvidenceJsonDb.get_image_evidence_for_puzzle(puzzle.id)}
        if media_id not in on_puzzle:
            return bad
        return _found(puzzle)

    evidence = EvidenceJsonDb.get_by_id(target_id)
    if evidence is None or evidence.hunt_id != hunt["id"] or evidence.media_id != media_id:
        return bad
    if evidence.source_puzzle_id is None:
        return (hunt["channel_id"], None, hunt["name"], None), None
    puzzle = _own_puzzle(evidence.source_puzzle_id)
    if puzzle is None:
        return bad
    return _found(puzzle)


@api_bp.route("/media/<int:media_id>/post", methods=["POST"])
@login_required
async def post_media_to_channel(media_id):
    """Post a marked-up snapshot of an image, plus a dashboard link, into the
    puzzle's Discord channel as the logged-in member. Posts on the user's
    behalf, so every gate of post_channel_message applies."""
    from bot.core.media_store import MediaRejected, validate_image_bytes
    from bot.store import HuntJsonDb, MediaJsonDb
    from bot.utils import urls
    from bot.web.actions import _audit
    user = current_user()
    assert user is not None
    form = await request.form
    files = await request.files
    upload = files.get("file")
    if upload is None:
        return jsonify({"error": "file required"}), 400
    if (form.get("puzzle_id") is None) == (form.get("evidence_id") is None):
        return jsonify({"error": "bad_target"}), 400

    media = MediaJsonDb.get_by_id(media_id)
    hunt_row = HuntJsonDb.get_by_attr(id=media.hunt_id) if media is not None else None
    if media is None or hunt_row is None:
        # Same answer as a hidden hunt, so media ids cannot be probed.
        return jsonify({"error": "not_found_or_forbidden"}), 404
    hunt, guild_info = await _load_visible_hunt(hunt_row.uid)
    if hunt is None:
        return jsonify({"error": "not_found_or_forbidden"}), 404
    assert isinstance(guild_info, dict)
    if hunt["archived"]:
        return jsonify({"error": "archived"}), 403

    target, err = await _post_target(hunt, media_id, form)
    if err is not None:
        return err
    assert target is not None
    channel_id, target_puzzle_id, slug_name, link_puzzle_id = target
    if not channel_id:
        # hunts.channel_id / puzzles.channel_id can be unset: nowhere to post.
        return jsonify({"error": "not_found_or_forbidden"}), 404

    gated = await _member_channel_gate(user, int(channel_id), hunt, allow_thread=True,
                                       require_attach=True)
    if isinstance(gated[1], int):
        return gated
    channel, member = gated

    raw = upload.read(_POST_MAX_BYTES + 1)
    try:
        if len(raw) > _POST_MAX_BYTES:
            raise MediaRejected("too large")
        content_type = validate_image_bytes(raw, enforce_size_limit=False)
        if content_type not in _POST_EXT:
            raise MediaRejected("not png/jpeg")
    except MediaRejected:
        return jsonify({"error": "bad_image"}), 400

    text = (form.get("content") or "").strip()
    if text.startswith("!"):
        return jsonify({"error": "command"}), 400
    # Room for the "\n\n[Open in dashboard](<link>)" suffix inside Discord's 2000.
    # The angle brackets stop Discord unfurling the link into a site preview card.
    if len(text) > 1500:
        return jsonify({"error": "too_long"}), 400
    link = urls.image_link(urls.dashboard_base(guild_info.get("website_url")), hunt["uid"],
                           link_puzzle_id, media_id)
    if link:
        text = (text + "\n\n" if text else "") + f"[Open in dashboard](<{link}>)"
    if len(text) > 2000:
        return jsonify({"error": "too_long"}), 400

    slug = urls.puzzle_url_slug(slug_name or "image", sep_or_default(hunt.get("url_sep"))) or "image"
    filename = f"{slug}-markup.{_POST_EXT[content_type]}"
    try:
        message_id = await channel_relay.send_as(channel, member, text, raw, filename)
    except discord.HTTPException:
        logger.exception("relay image post failed for media %s", media_id)
        return jsonify({"error": "send_failed"}), 502
    await _audit("post_image", puzzle_id=target_puzzle_id, hunt_uid=hunt["uid"],
                 detail=f"media={media_id} channel={channel_id} message={message_id}")
    return jsonify({"id": str(message_id)}), 201


@api_bp.route("/attachments/<int:attachment_id>")
@login_required
async def attachment_bytes(attachment_id):
    user = current_user()
    assert user is not None
    att = await data.get_attachment_with_channel(attachment_id)
    if att is None or att["download_status"] != 1 or not att["local_path"]:
        return jsonify({"error": "not_found"}), 404
    membership, roles_by_guild = await resolve_membership(user["id"])
    if not await _channel_messages_visible(att["channel_id"], membership, roles_by_guild):
        return jsonify({"error": "forbidden"}), 403
    from bot.core.message_media import media_root
    path = (media_root() / att["local_path"]).resolve()
    root = media_root().resolve()
    if root not in path.parents:            # defense in depth vs path traversal
        return jsonify({"error": "not_found"}), 404
    content_type = att["content_type"] or "application/octet-stream"
    # Only allowlisted raster types render inline; everything else is a download,
    # so force a Content-Disposition: attachment with the original filename
    # (otherwise the browser names the saved file after the /api/attachments/<id>
    # URL). The type here is Discord's claim about the file, not ours, so a bare
    # startswith("image/") would let through image/svg+xml — a scriptable
    # document, and stored XSS when served inline from our own origin. Reuse the
    # upload allowlist so there is one definition of "safe to render".
    from bot.core.media_store import ALLOWED_IMAGE_TYPES
    is_image = content_type in ALLOWED_IMAGE_TYPES
    resp = await send_file(path,
                           mimetype=content_type if is_image else "application/octet-stream",
                           as_attachment=not is_image,
                           attachment_filename=att["filename"])
    # These are arbitrary user-uploaded bytes served from the dashboard's own
    # origin, and the content type is Discord's claim about them, not ours:
    # without nosniff a file uploaded as image/* but sniffed as HTML executes
    # as script here. The media routes already set it; this one lagged.
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


async def _visible_media(media_id, media=None):
    """(media, err) — the media -> hunt -> visibility chain shared by
    media_bytes, media_tile, and media_markup below.

    `err` is a ready-to-return (jsonify(...), status) tuple, or None. Models
    actions.py's `_media_ctx` (the good version of this chain), but keeps
    THIS file's own exact status codes/error keys, which the three callers
    already used identically ("not_found" / 404 for a missing media row or
    hunt, "not_found_or_forbidden" / the visibility status otherwise).

    `media` lets a caller that already fetched the row (media_tile, which
    gates on tile_status before checking visibility at all) pass it in rather
    than triggering a second lookup.
    """
    from bot.store import HuntJsonDb, MediaJsonDb
    if media is None:
        media = MediaJsonDb.get_by_id(media_id)
    if media is None:
        return None, (jsonify({"error": "not_found"}), 404)
    hunt_row = HuntJsonDb.get_by_attr(id=media.hunt_id)
    if hunt_row is None:
        return None, (jsonify({"error": "not_found"}), 404)
    hunt, guild_or_status = await _load_visible_hunt(hunt_row.uid)
    if hunt is None:
        assert isinstance(guild_or_status, int)  # the (None, status) branch
        return None, (jsonify({"error": "not_found_or_forbidden"}), guild_or_status)
    return media, None


@api_bp.route("/media/<int:media_id>/info")
@login_required
async def media_info(media_id):
    """A picture's details for the mark-up view: its caption (None if none)."""
    media, err = await _visible_media(media_id)
    if err:
        return err
    assert media is not None
    return jsonify({"id": media.id, "caption": media.caption or None})


@api_bp.route("/media/<int:media_id>")
@login_required
async def media_bytes(media_id):
    """Serve a stored image. Visibility is the owning hunt's.

    Deliberately authenticated: nothing here is reachable without a Discord
    session, which is why evidence images cannot be embedded in Google Sheets
    with =IMAGE() (Google fetches those unauthenticated). Creating an
    unauthenticated URL to satisfy Sheets would expose team working to anyone
    holding the link.
    """
    media, err = await _visible_media(media_id)
    if err:
        return err
    assert media is not None  # the (media, None) branch
    from bot.core.message_media import media_root
    path = (media_root() / media.path).resolve()
    root = media_root().resolve()
    if root not in path.parents:            # defense in depth vs path traversal
        return jsonify({"error": "not_found"}), 404
    if not path.is_file():
        return jsonify({"error": "not_found"}), 404
    resp = await send_file(path, mimetype=media.content_type or "application/octet-stream",
                           as_attachment=False,
                           attachment_filename=media.filename)
    # sniff_image_type only validates a fixed-length PREFIX, so a stored file can
    # be a byte-perfect PNG header with an arbitrary payload appended. That is
    # harmless while the browser treats it as the type we stored, and dangerous
    # the moment the browser is allowed to MIME-sniff the body into an
    # executable context — which is exactly what nosniff forbids. The stored
    # content_type above is used verbatim and never re-derived from the
    # extension or from anything the client sent.
    resp.headers["X-Content-Type-Options"] = "nosniff"
    # A stored file is never rewritten: its path carries a uuid minted at
    # ingest and nothing updates media.path (only tile_status/caption change).
    # Success only -- 403/404 never reach here, so an error is never cached.
    resp.headers["Cache-Control"] = "private, max-age=31536000, immutable"
    return resp


@api_bp.route("/media/<int:media_id>/ocr", methods=["POST"])
@login_required
async def ocr_stored_media(media_id):
    """Extract text from an image already stored, for a clue logged without
    extracting it (or from Discord's !clue) (user, 2026-12-16). A read -- POST
    only because it is expensive and must not be prefetched or cached. Same bar
    as the evidence OCR preview: visible, unarchived hunt; same pixel ceiling
    and image-work bound. No byte cap: the file is already ours, and Discord
    attachments may be bigger than the web upload limit."""
    from bot.core.image_tiler import exceeds_pixel_limit, probe_dimensions_bytes
    from bot.core.media_tiling import run_bounded_image_work
    from bot.core.message_media import media_root
    from bot.core.ocr import extract_text
    from bot.store import HuntJsonDb, MediaJsonDb
    media = MediaJsonDb.get_by_id(media_id)
    hunt_row = HuntJsonDb.get_by_attr(id=media.hunt_id) if media is not None else None
    if media is None or hunt_row is None:
        return jsonify({"error": "not_found"}), 404
    hunt, guild_or_status = await _load_visible_hunt(hunt_row.uid)
    if hunt is None:
        assert isinstance(guild_or_status, int)  # the (None, status) branch
        return jsonify({"error": "not_found_or_forbidden"}), guild_or_status
    if hunt["archived"]:
        return jsonify({"error": "hunt_archived"}), 403
    path = (media_root() / media.path).resolve()
    if media_root().resolve() not in path.parents or not path.is_file():
        return jsonify({"error": "not_found"}), 404
    raw = await asyncio.to_thread(path.read_bytes)
    try:
        width, height = probe_dimensions_bytes(raw)
    except Exception:
        logger.exception("could not read dimensions of stored media %s for OCR", media_id)
        return jsonify({"error": "Not a supported image."}), 400
    if exceeds_pixel_limit(width, height):
        return jsonify({"error": "Image too large (too many pixels)."}), 400
    try:
        text = await run_bounded_image_work(extract_text, raw)
    except Exception:
        logger.exception("OCR failed for stored media %s", media_id)
        return jsonify({"error": "ocr_failed"}), 500
    return jsonify({"text": text})


@api_bp.route("/media/<int:media_id>/tiles/<int:z>/<int:y>/<int:x>")
@login_required
async def media_tile(media_id, z, y, x):
    """Serve one pyramid tile. Authorised exactly as /api/media/<id> is.

    z/y/x is libvips' "google" layout order — row before column. The <int:>
    converters reject anything that is not a non-negative integer, which is what
    makes building the path by interpolation safe; the resolve()-against-root
    check below is the same defence in depth the sibling routes carry.
    """
    from bot.store import MediaJsonDb
    media = MediaJsonDb.get_by_id(media_id)
    # tile_status gates this: an untiled row must not serve a pyramid left over
    # from anything else, and a pending one has no complete pyramid yet. Checked
    # before visibility, same precedence as before the extraction: an untiled
    # row 404s regardless of who's asking.
    if media is None or media.tile_status != "ready":
        return jsonify({"error": "not_found"}), 404
    media, err = await _visible_media(media_id, media=media)
    if err:
        return err
    assert media is not None  # the (media, None) branch
    if z >= media.tile_levels:
        return jsonify({"error": "not_found"}), 404
    from bot.core.image_tiler import blank_tile_bytes, tile_relpath
    from bot.core.message_media import media_root
    root = media_root().resolve()
    path = (media_root() / tile_relpath(media.hunt_id, media.id, z, y, x)).resolve()
    if root not in path.parents:            # defense in depth vs path traversal
        return jsonify({"error": "not_found"}), 404
    if not path.is_file():
        # dzsave omits any tile of a uniform colour. That is a legitimate hole in
        # the grid rather than an error — a mostly-white puzzle sheet has many —
        # but dzsave's OWN blank.png for this is a degenerate near-black
        # placeholder that does not reflect the tile's real colour (renders as
        # solid black in the viewer). Serve a real white tile instead.
        resp = await make_response(blank_tile_bytes())
        resp.headers["Content-Type"] = "image/png"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Cache-Control"] = "private, max-age=86400, immutable"
        return resp
    resp = await send_file(path, mimetype="image/webp", as_attachment=False)
    # Same reasoning as media_bytes: the type is ours, and the browser is never
    # allowed to sniff the body into an executable context.
    resp.headers["X-Content-Type-Options"] = "nosniff"
    # Tiles are immutable for a given media id, so they cache hard. This is what
    # makes panning a 940-tile sheet feel instant on a second pass.
    resp.headers["Cache-Control"] = "private, max-age=86400, immutable"
    return resp


@api_bp.route("/media/<int:media_id>/markup")
@login_required
async def media_markup(media_id):
    """Every mark on one image. Authorised exactly as /api/media/<id> is."""
    from bot.core import markup as markup_service
    from bot.web import data as web_data
    _media, err = await _visible_media(media_id)
    if err:
        return err
    # Read together, with no await between, so the number is exactly the last
    # change these marks include. The dashboard ignores live changes numbered
    # at or below it and refetches if a later one goes missing. A header, not
    # a new body shape, so a tab still running older code keeps working.
    seq = events.markup_seq(media_id)
    resp = jsonify([web_data.mark_to_json(m)
                    for m in markup_service.list_marks(media_id)])
    resp.headers["X-Markup-Seq"] = str(seq)
    return resp


@api_bp.route("/hunts/<uid>/media", methods=["POST"])
@login_required
async def upload_media(uid):
    """Store an uploaded image against a hunt and return its id and URL.

    The client-declared Content-Type is not trusted; save_image_bytes sniffs
    the magic bytes and rejects anything that is not PNG/JPEG/GIF/WebP. SVG is
    refused outright — it is a scriptable document, and serving one from our
    own origin would be stored XSS.
    """
    import functools
    from bot.core.media_ingest import ingest_image_bytes
    from bot.core.media_store import MediaRejected, MediaTooLarge, max_upload_bytes
    from bot.core.media_tiling import schedule_tiling
    from bot.store import MediaJsonDb
    hunt, guild_or_status = await _load_visible_hunt(uid)
    if hunt is None:
        assert isinstance(guild_or_status, int)  # the (None, status) branch
        return jsonify({"error": "hunt not found"}), guild_or_status
    assert isinstance(guild_or_status, dict)  # the (hunt, guild_info) branch
    if hunt["archived"]:
        return jsonify({"error": "hunt_archived"}), 403
    files = await request.files
    upload = files.get("file")
    if upload is None:
        return jsonify({"error": "file required"}), 400
    # Read one byte past the cap so an oversize body is detectable rather than
    # silently truncated to the limit (which would make an oversize upload
    # indistinguishable from one landing exactly on the boundary).
    raw = upload.read(max_upload_bytes() + 1)
    try:
        media = ingest_image_bytes(
            hunt_id=hunt["id"],
            filename=upload.filename or "image",
            raw=raw,
            origin="upload",
            db=MediaJsonDb,
        )
    except MediaTooLarge as exc:
        return jsonify({"error": "too_large", "message": str(exc)}), 413
    except MediaRejected as exc:
        return jsonify({"error": str(exc)}), 400
    if media.tile_status == "pending":
        from bot.web.actions import _notify_board_soon
        guild_snowflake = guild_or_status.get("guild_snowflake")
        schedule_tiling(media, MediaJsonDb,
                        after=functools.partial(_notify_board_soon, hunt["uid"], guild_snowflake))
    return jsonify({
        "id": media.id, "url": f"/api/media/{media.id}",
        "width": media.width, "height": media.height,
        "tile_status": media.tile_status,
    }), 201


@api_bp.route("/hunts/<uid>/evidence/ocr-preview", methods=["POST"])
@login_required
async def ocr_evidence_preview(uid):
    """Extract text from an image about to be logged as evidence.

    Uses validate_image_bytes -- the same seam upload_media relies on -- but
    never writes to disk or creates a `media` row: this is a preview, called
    before "Log clue" is ever clicked. The real upload still only happens
    through upload_media, unchanged.
    """
    from bot.core.image_tiler import exceeds_pixel_limit, probe_dimensions_bytes
    from bot.core.media_store import MediaRejected, max_upload_bytes, validate_image_bytes
    from bot.core.media_tiling import run_bounded_image_work
    from bot.core.ocr import extract_text
    hunt, guild_or_status = await _load_visible_hunt(uid)
    if hunt is None:
        assert isinstance(guild_or_status, int)  # the (None, status) branch
        return jsonify({"error": "hunt not found"}), guild_or_status
    if hunt["archived"]:
        return jsonify({"error": "hunt_archived"}), 403
    files = await request.files
    upload = files.get("file")
    if upload is None:
        return jsonify({"error": "file required"}), 400
    raw = upload.read(max_upload_bytes() + 1)
    try:
        validate_image_bytes(raw)
    except MediaRejected as exc:
        return jsonify({"error": str(exc)}), 400
    # The byte cap is not a pixel cap: PNG compresses a flat raster enormously,
    # so a ~1MB upload can decode to 1.6Gpx. Probe the header before anything
    # touches the pixels (C2).
    try:
        width, height = probe_dimensions_bytes(raw)
    except Exception:
        logger.exception("could not read dimensions for an OCR preview upload")
        return jsonify({"error": "Not a supported image."}), 400
    if exceeds_pixel_limit(width, height):
        return jsonify({"error": "Image too large (too many pixels)."}), 400

    try:
        # Under the shared image-work bound, not the default executor: a full
        # decode plus a tesseract run is exactly what MAX_CONCURRENT_TILING
        # exists to cap, and this route is member-tier (M10).
        text = await run_bounded_image_work(extract_text, raw)
    except Exception:
        logger.exception("OCR failed for an uploaded evidence preview")
        return jsonify({"error": "ocr_failed"}), 500
    return jsonify({"text": text})


@api_bp.route("/hunts/<uid>/canvases")
@login_required
async def hunt_canvases(uid):
    """A hunt's canvases, regions inline.

    One query per canvas for its regions rather than a join: a canvas has tens of
    regions, a hunt has a handful of canvases, and the flat shape the viewer wants
    would need regrouping anyway.
    """
    from bot.store import CanvasJsonDb, CanvasRegionJsonDb, MediaJsonDb
    hunt, guild_or_status = await _load_visible_hunt(uid)
    if hunt is None:
        assert isinstance(guild_or_status, int)  # the (None, status) branch
        return jsonify({"error": "not_found_or_forbidden"}), guild_or_status
    canvases = []
    for row in CanvasJsonDb.get_by_hunt(hunt["id"]):
        canvases.append(data.canvas_to_json(
            row,
            CanvasRegionJsonDb.get_by_canvas(row.id),
            MediaJsonDb.get_by_id(row.media_id),
        ))
    return jsonify({"canvases": canvases})


@api_bp.route("/hunts/<uid>/puzzles")
@login_required
async def hunt_puzzles(uid):
    hunt, guild_or_status = await _load_visible_hunt(uid)
    if hunt is None:
        assert isinstance(guild_or_status, int)  # the (None, status) branch
        return jsonify({"error": "not_found_or_forbidden"}), guild_or_status
    assert isinstance(guild_or_status, dict)  # the (hunt, guild_info) branch
    puzzles = await data.get_hunt_puzzles(hunt, guild_or_status.get("guild_snowflake"))
    data.attach_priorities(puzzles, await data.get_all_tag_groups(hunt["id"]))
    return jsonify({"puzzles": puzzles})


@api_bp.route("/rollups/<int:tag_group_id>/answers")
@login_required
async def rollup_answers(tag_group_id):
    """Read-only aggregated answers for a meta tag_group.

    Returns {mode, answers: [{name, solution}, ...]}. No writes — the endpoint
    never creates a rollup row or triggers a sheet refresh."""
    user = current_user()
    assert user is not None  # @login_required
    hunt = await data.get_hunt_for_tag_group(tag_group_id)
    if not hunt:
        return jsonify({"error": "round_not_found"}), 404
    membership, roles_by_guild = await resolve_membership(user["id"])
    guilds_map = await data.get_guilds_map()
    if not hunt_visible(hunt, membership, roles_by_guild, guilds_map):
        return jsonify({"error": "forbidden"}), 403

    from bot.store import TagGroupJsonDb, RollupsJsonDb
    from bot.store.rollup_data import RollupData

    target_group = TagGroupJsonDb.get_by_attr(id=tag_group_id)
    if target_group is None:
        return jsonify({"error": "round_not_found"}), 404

    rollup = RollupsJsonDb.get_by_attr(tag_group_id=tag_group_id)
    if rollup is None:
        # In-memory default — never persist.
        rollup = RollupData(tag_group_id=tag_group_id)

    cog = puzzles_cog()
    if cog is None:
        return jsonify({"error": "bot_unavailable"}), 503

    # The roll-up's membership, minis first: the same puzzles as the sheet table.
    members = await cog.service.select_rollup_members(target_group, rollup)
    return jsonify({
        "mode": rollup.source_mode or "round",
        "answers": [{"name": p.name, "solution": p.solution} for p in members],
    })


@api_bp.route("/evidence")
@login_required
async def list_evidence():
    from quart import request
    hunt_uid = request.args.get("hunt_uid")
    source_puzzle_id = request.args.get("source_puzzle_id", type=int)
    target_puzzle_id = request.args.get("target_puzzle_id")
    if target_puzzle_id and target_puzzle_id != "unassigned":
        try:
            target_puzzle_id = int(target_puzzle_id)
        except ValueError:
            target_puzzle_id = None
    if not hunt_uid:
        return jsonify({"error": "hunt_uid required"}), 400
    hunt, guild_or_status = await _load_visible_hunt(hunt_uid)
    if hunt is None:
        assert isinstance(guild_or_status, int)  # the (None, status) branch
        return jsonify({"error": "hunt not found"}), guild_or_status
    items = data.get_evidence(hunt["id"], source_puzzle_id=source_puzzle_id, target_puzzle_id=target_puzzle_id)
    return jsonify(items)


@api_bp.route("/evidence", methods=["POST"])
@login_required
async def add_evidence():
    from quart import request
    from bot.store import HuntJsonDb, PuzzleJsonDb
    body = await request.get_json()
    hunt_uid = body.get("hunt_uid")
    source_puzzle_id = body.get("source_puzzle_id")
    source_sheet_id = body.get("source_sheet_id")
    media_id = body.get("media_id")
    notes = body.get("notes", [])
    if not hunt_uid:
        return jsonify({"error": "hunt_uid required"}), 400
    if not all(isinstance(n, str) for n in notes):
        return jsonify({"error": "notes must be strings"}), 400
    clean_notes = [n for n in notes if n.strip()]
    # An item with neither text nor an image is nothing at all. Either alone is
    # fine: a transcription with no picture, or a picture with no transcription.
    if not clean_notes and not media_id:
        return jsonify({"error": "a note or an image is required"}), 400
    hunt, guild_or_status = await _load_visible_hunt(hunt_uid)
    if hunt is None:
        assert isinstance(guild_or_status, int)  # the (None, status) branch
        return jsonify({"error": "hunt not found"}), guild_or_status
    assert isinstance(guild_or_status, dict)  # the (hunt, guild_info) branch
    if hunt["archived"]:
        return jsonify({"error": "hunt_archived"}), 403
    # At most one source. Both set is a client bug -- silently preferring one
    # would attribute the evidence to something the user did not pick.
    if source_puzzle_id and source_sheet_id:
        return jsonify({"error": "only one source may be given"}), 400
    # source_puzzle_id is optional: evidence can belong to the hunt rather
    # than to any one puzzle.
    puzzle = None
    if source_puzzle_id:
        puzzle = PuzzleJsonDb.get_by_attr(id=source_puzzle_id)
        if puzzle is None or puzzle.hunt_id != hunt["id"]:
            return jsonify({"error": "puzzle not found in hunt"}), 404
    if source_sheet_id:
        # The id comes from the client; confirm it is one of THIS hunt's sheets
        # before attributing anything to it.
        from bot.store import SheetsJsonDb
        try:
            source_sheet_id = int(source_sheet_id)
        except (TypeError, ValueError):
            # A client-supplied id: a bad one is a 400, not an uncaught
            # ValueError surfacing as a 500 server fault.
            return jsonify({"error": "source_sheet_id must be a number"}), 400
        if not any(s.id == source_sheet_id
                   for s in SheetsJsonDb.get_by_hunt(hunt["id"])):
            return jsonify({"error": "sheet not found in hunt"}), 404
    # The id comes from the client; without this an item could cite another
    # hunt's private upload. Same invariant update_evidence already holds.
    if media_id is not None:
        # Imported locally to avoid a circular import between the api and
        # actions blueprints (same reason _audit is imported locally below).
        from bot.web.actions import _require_hunt_media
        _media, err = _require_hunt_media(media_id, hunt["id"])
        if err:
            return err
    cog = puzzles_cog()
    hunt_obj = HuntJsonDb.get_by_attr(id=hunt["id"])
    if cog is None or hunt_obj is None:
        return jsonify({"error": "bot_unavailable"}), 503
    # Route through the same service call the bang !clue/!clues commands use,
    # so API-submitted evidence gets auto-routed to a sole informs target and
    # its contribution rollup, instead of just landing in the Evidence tab.
    # An image with no transcription still needs one row, so fall back to a
    # single empty note rather than logging nothing.
    try:
        items = await cog.service.log_clues(hunt_obj, puzzle, clean_notes or [""],
                                            media_id=media_id,
                                            source_sheet_id=source_sheet_id)
    except RuntimeError as exc:
        # Imported locally: actions imports from this module's siblings.
        from bot.web.actions import _mini_refusal
        refusal = _mini_refusal(exc)
        if refusal is None:
            raise
        return refusal
    if items:
        asyncio.create_task(cog.service.refresh_evidence_safe(hunt_obj))
        if puzzle is not None:
            asyncio.create_task(cog.service.refresh_informs_targets(hunt_obj, puzzle))
            if media_id is not None:
                # The puzzle's pin lists its source evidence images. Imported
                # locally: actions imports from this module's siblings.
                from bot.web.actions import refresh_pins_for_puzzles
                await refresh_pins_for_puzzles(
                    hunt["id"], guild_or_status.get("guild_snowflake"), [puzzle.id])
        # This route replaces the actions blueprint's /clues endpoint as the
        # dashboard's clue-logging path (it is the only one that can log a
        # sourceless or image-only clue, since there is no puzzle id for a
        # URL). Carry over its audit entry so moving the panel here does not
        # silently drop the audit trail. Imported locally to avoid a circular
        # import between the api and actions blueprints.
        from bot.web.actions import _audit
        await _audit("clue", puzzle_id=puzzle.id if puzzle else None,
                     hunt_uid=hunt["uid"])
    return jsonify([{"id": i.id, "note": i.note} for i in items]), 201


async def _activity_event_visible(event, user_id, guild_id):
    """True if the user can actually see the channel an "activity" event came from.

    Guild membership alone isn't enough: one guild can host several teams whose
    channels are gated by a per-hunt Discord role overwrite (see hunt_visible),
    not by guild membership. Checking the live permission overwrites for the
    specific channel matches that same per-hunt gate without needing a DB lookup
    per message.
    """
    bot = bot_app().bot
    guild = bot.get_guild(guild_id)
    if guild is None:
        return False
    channel = guild.get_channel(int(event["channel_id"]))
    if channel is None:
        return False  # deleted/uncached channel: fail closed, a stale line is harmless to drop
    member = await get_or_fetch_member(guild, user_id)
    if member is None:
        return False  # not a member of this guild: can't view the channel
    return channel.permissions_for(member).view_channel


async def _board_event_visible(event, membership, roles_by_guild):
    """True if the user's team role grants them the hunt a "board" event names."""
    hunt = await data.get_hunt_by_uid(event["uid"])
    if hunt is None:
        return False
    guilds_map = await data.get_guilds_map()
    return hunt_visible(hunt, membership, roles_by_guild, guilds_map)


async def _ws_event_visible(event, user_id, membership, roles_by_guild):
    """Whether the activity socket may send `event` to this user.

    Guild membership (checked by the caller) only proves the user belongs to the
    guild; per-hunt team-role visibility (hunt_visible) is a finer-grained gate
    that membership alone does not enforce — check it per event type.
    Default-deny: an unrecognised event type (e.g. a future type that may carry
    hidden-hunt data) is dropped rather than sent on guild membership alone. The
    directly-sent "ready" event bypasses this.
    """
    kind = event.get("type")
    if kind == "activity":
        return await _activity_event_visible(event, user_id, event["guild_id"])
    if kind in ("board", "markup", "sheet_moved"):
        # "markup" names a hunt the same way "board" does, plus the media id
        # whose marks changed; whoever may see the hunt may see its ink.
        # "sheet_moved" names the hunt and the puzzles whose sheets moved.
        return await _board_event_visible(event, membership, roles_by_guild)
    if kind in ("message", "message_edit", "message_delete", "voice", "presence"):
        # Live channels only (archived channels emit no events); the live
        # channel-permission check matches the same per-hunt role gate.
        # "voice" carries the puzzle's (or hunt general) TEXT channel id, so
        # the same check applies. "presence" carries the puzzle's text channel id too.
        return await _activity_event_visible(event, user_id, event["guild_id"])
    return False


async def _channel_messages_visible(channel_id, membership, roles_by_guild):
    """Authorize a transcript request via the owning hunt (works for archived,
    channel-deleted hunts, unlike the live channel-permission check)."""
    hunt = await data.get_hunt_by_channel_id(channel_id)
    if hunt is None:
        return False
    guilds_map = await data.get_guilds_map()
    return hunt_visible(hunt, membership, roles_by_guild, guilds_map)


def _dashboard_origin():
    """The one browser origin the dashboard is served from, derived from the
    configured OAuth redirect uri (which must already match the public URL the
    browser uses, or the OAuth round-trip itself would fail). Returns None when
    it isn't configured, in which case the Origin check stands down rather than
    locking a misconfigured deployment out of its own dashboard."""
    from urllib.parse import urlsplit
    uri = getattr(config, "web_oauth_redirect_uri", "") or ""
    parts = urlsplit(uri)
    if not parts.scheme or not parts.netloc:
        return None
    return f"{parts.scheme}://{parts.netloc}"


def _ws_origin_allowed(origin):
    """Same-origin check for the websocket handshake.

    Browsers do not apply the same-origin policy to websockets and Quart's
    before_request CSRF guard does not run for them, so any site could open this
    socket with the victim's cookies attached. Origin is the only handshake
    header that identifies the calling site; a browser always sends it, so a
    missing one is rejected too.
    """
    expected = _dashboard_origin()
    if expected is None:
        return True
    return origin == expected or _is_extension_origin(origin)


# Firefox gives every install of an extension its own random UUID origin, so it cannot
# be listed in web.extension_origins. Accepting the scheme is still a cross-site guard:
# a web page can never send a moz-extension:// Origin. (Another installed Firefox
# add-on could; that was accepted when the Firefox port was agreed.)
_FIREFOX_EXTENSION_ORIGIN = re.compile(
    r"moz-extension://[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
)


def _is_extension_origin(origin):
    """True for a browser-extension origin: an exact web.extension_origins entry
    (Chrome's fixed chrome-extension://<id>) or any well-formed Firefox
    moz-extension://<uuid>."""
    if not isinstance(origin, str):
        return False
    extra = getattr(config, "web_extension_origins", None)
    if isinstance(extra, list) and origin in extra:
        return True
    return _FIREFOX_EXTENSION_ORIGIN.fullmatch(origin) is not None


@api_bp.route("/extension/ws-ticket")
@login_required
async def extension_ws_ticket():
    """A short-lived single-use ticket for the extension's websocket."""
    return jsonify({"ticket": ws_ticket.issue(session["user"]["id"])})


@api_bp.route("/extension/csrf")
@login_required
async def extension_csrf():
    """The session's CSRF token, for the extension to echo in X-CSRF-Token.

    The extension cannot reliably read the csrf_token cookie; this hands it the
    same session-bound token the guard in create_app compares against. The
    before_request guard has already created it. Deliberately no CORS headers:
    the response is only readable by same-origin / credentialed extension pages.
    """
    return jsonify({"csrf": session["csrf_token"]})


_PRESENCE_MAX_CHANNELS = 20


async def _presence_allowed(raw: object, user_id: int, membership: set[int]) -> dict[int, int]:
    """The ``{channel_id: guild_snowflake}`` a presence frame may claim.

    Only puzzle text channels in a guild the user belongs to, which the user can
    view, count; anything else in the (untrusted) list is silently dropped."""
    if not isinstance(raw, list):
        return {}
    ids: list[int] = []
    for item in raw:
        if isinstance(item, str) and item.isdigit() and int(item) not in ids:
            ids.append(int(item))
        if len(ids) >= _PRESENCE_MAX_CHANNELS:
            break
    from bot.store import PuzzleJsonDb
    bot = bot_app().bot
    allowed: dict[int, int] = {}
    for cid in ids:
        channel = bot.get_channel(cid)
        guild = getattr(channel, "guild", None)
        perms_for = getattr(channel, "permissions_for", None)
        if guild is None or perms_for is None or guild.id not in membership:
            continue
        if await asyncio.to_thread(PuzzleJsonDb.get_by_attr, channel_id=cid) is None:
            continue
        member = await get_or_fetch_member(guild, user_id)
        if member is None or not perms_for(member).view_channel:
            continue
        allowed[cid] = guild.id
    return allowed


async def _apply_presence(conn: object, user_id: int, raw: object, membership: set[int]) -> None:
    """Validate a presence claim, update the tally and publish changed counts."""
    allowed = await _presence_allowed(raw, user_id, membership)
    for cid in sheet_presence.set_channels(conn, user_id, allowed):
        event = sheet_presence.event_for(cid)
        if event is not None:
            events.publish(event)


async def _presence_reader(conn: object, user_id: int, state: dict) -> None:
    """Read inbound frames; a presence frame replaces this connection's claims."""
    while True:
        try:
            message = await websocket.receive()
            if isinstance(message, bytes):
                message = message.decode("utf-8", "replace")
            frame = json.loads(message)
            if not isinstance(frame, dict) or frame.get("type") != "presence":
                continue
            state["raw"] = frame.get("channels")
            await _apply_presence(conn, user_id, state["raw"], state["membership"])
        except asyncio.CancelledError:
            raise
        except (json.JSONDecodeError, TypeError):
            continue
        except Exception:
            logger.exception("presence frame failed")


@api_bp.websocket("/ws/activity")
async def ws_activity():
    """Push live channel-activity events for guilds the user belongs to."""
    if not _ws_origin_allowed(websocket.headers.get("Origin")):
        logger.warning("rejected activity websocket from origin %r",
                       websocket.headers.get("Origin"))
        await websocket.close(1008)  # policy violation / cross-site handshake
        return
    user = session.get("user")
    if not user:
        # Chrome withholds the session cookie from an extension service worker's
        # websocket, so an extension origin may authenticate with a single-use
        # ticket instead (see ws_ticket).
        uid = None
        if _is_extension_origin(websocket.headers.get("Origin")):
            uid = ws_ticket.redeem(websocket.args.get("ticket", ""))
        if not uid or not uid.isdigit():
            await websocket.close(1008)  # policy violation / unauthenticated
            return
        user = {"id": int(uid)}
    membership, roles_by_guild = await resolve_membership(user["id"])
    queue = events.subscribe()
    # Membership is resolved once at connect, so without this a user who is kicked
    # (or whose roles change) keeps receiving events until they disconnect.
    # Periodically re-resolve and drop the connection if they no longer belong to
    # any guild.
    last_refresh = time.monotonic()
    conn = object()
    state: dict = {"raw": None, "membership": membership}
    reader: asyncio.Task | None = None
    try:
        await websocket.send_json({"type": "ready"})
        reader = asyncio.create_task(_presence_reader(conn, user["id"], state))
        # Pings key off the last frame actually sent to this client, not queue
        # idleness: events for other guilds keep the queue busy yet are dropped.
        last_sent = time.monotonic()
        while True:
            try:
                # Wake when the next ping is due, not a full interval from now, so a
                # dropped event late in the interval cannot double the gap.
                event = await asyncio.wait_for(
                    queue.get(),
                    timeout=max(0.0, _WS_PING_SECONDS - (time.monotonic() - last_sent)))
            except asyncio.TimeoutError:
                event = None

            now = time.monotonic()
            if (now - last_refresh) >= _WS_AUTH_REFRESH_SECONDS:
                membership, roles_by_guild = await resolve_membership(user["id"])
                last_refresh = now
                state["membership"] = membership
                if not membership:
                    await websocket.close(1008)  # no longer a member of any guild
                    return
                if state["raw"] is not None:
                    try:
                        await _apply_presence(conn, user["id"], state["raw"], membership)
                    except Exception:
                        logger.exception("presence revalidation failed")

            if (now - last_sent) >= _WS_PING_SECONDS:
                await websocket.send_json({"type": "ping"})
                last_sent = now
            if events.take_overflow(queue):
                # This client fell far enough behind that events were dropped.
                # They are gone, so say so: it refetches what it applies live.
                await websocket.send_json({"type": "resync"})
                last_sent = time.monotonic()
            if event is None:
                continue
            if event.get("guild_id") not in membership:
                continue

            if await _ws_event_visible(event, user["id"], membership, roles_by_guild):
                await websocket.send_json(event)
                last_sent = time.monotonic()
    except asyncio.CancelledError:
        raise
    finally:
        if reader is not None:
            reader.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await reader
        for cid in sheet_presence.drop(conn):
            event = sheet_presence.event_for(cid)
            if event is not None:
                events.publish(event)
        events.unsubscribe(queue)
