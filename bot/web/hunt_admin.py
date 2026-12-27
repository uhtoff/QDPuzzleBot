"""The Hunt admin page: fix a hunt's team role, archive it or delete it without
being on its team (specs 2026-12-26-root-helping-page-design and
2026-12-27-hunt-admin-access-design).

Root reaches every hunt; anyone else reaches those whose own server, or whose hub,
they are an admin on (``_may_administer``). Separate routes on purpose:
``hunt_visible`` is untouched, so nobody gains board, chat or extension data.
Nothing here returns a puzzle, group or category name; failures are counts. A hunt
you may not administer answers exactly as one that doesn't exist. Each change is
posted to the server's bot channel, even one everyone can see; ``posted`` in the
reply says whether that worked.
"""
import discord
from quart import Blueprint, jsonify, request

from bot.core import hub_channel, role_panel
from bot.core.role_gate import ADMIN_ROLES

from . import actions, data
from .auth import current_user, is_root, login_required, user_can_manage
from .typed_app import bot_app, puzzles_cog

hunt_admin_bp = Blueprint("hunt_admin", __name__, url_prefix="/api/admin")


async def _may_administer(snowflake, roster_role_id, asked=None) -> bool:
    """Whether the signed-in user may administer a hunt on server *snowflake*:
    root, or an admin on that server or on the hunt's hub, the server holding its
    hub role. *asked* remembers the answer per server across a list of hunts."""
    user = current_user()
    assert user is not None  # every calling route is behind @login_required
    if is_root(user):
        return True
    asked = {} if asked is None else asked
    servers = [int(snowflake)] if snowflake else []
    if roster_role_id:
        hub_role = role_panel.find_roster_role(bot_app().bot, int(roster_role_id))
        if hub_role is not None:
            servers.append(hub_role.guild.id)
    for server in servers:
        if server not in asked:
            asked[server] = await user_can_manage(user["id"], server, roles=ADMIN_ROLES)
        if asked[server]:
            return True
    return False


@hunt_admin_bp.route("/hunts")
@login_required
async def hunt_admin_list():
    rows = await data.fetch_all(
        "SELECT hunts.uid, hunts.name, hunts.role_id, hunts.archived, "
        "hunts.roster_role_id, guilds.guild_id AS guild_snowflake, "
        "(SELECT COUNT(*) FROM puzzles WHERE puzzles.hunt_id = hunts.id) AS puzzle_count "
        "FROM `hunts` JOIN `guilds` ON hunts.guild_id = guilds.id "
        "ORDER BY hunts.archived ASC, hunts.id DESC")
    out = []
    asked: dict[int, bool] = {}
    for row in rows:
        if not row["uid"]:
            continue
        if not await _may_administer(row["guild_snowflake"], row["roster_role_id"], asked):
            continue
        guild = bot_app().bot.get_guild(int(row["guild_snowflake"]))
        role_id = int(row["role_id"] or 0)
        role = guild.get_role(role_id) if guild is not None and role_id else None
        out.append({
            "uid": row["uid"],
            "name": row["name"],
            "server": guild.name if guild is not None else None,
            "is_gated": bool(role_id),
            "role_name": role.name if role is not None else None,
            "puzzle_count": int(row["puzzle_count"]),
            "archived": bool(row["archived"]),
            "is_team_hunt": bool(row["roster_role_id"]),
        })
    return jsonify({"hunts": out})


async def _hunt(uid):
    """(hunt, guild or None, guild snowflake, None), or a refusal in the last:
    404 when there is no such hunt or the user may not administer it."""
    from bot.store import HuntJsonDb

    row = await data.get_hunt_by_uid(uid)
    hunt_obj = HuntJsonDb.get_by_attr(id=row["id"]) if row else None
    snowflake = ((await data.get_guilds_map()).get(row["guild_id"], {}).get("guild_snowflake")
                 if row else None)
    if hunt_obj is None or not await _may_administer(snowflake, hunt_obj.roster_role_id):
        return None, None, None, (jsonify({"error": "hunt_not_found"}), 404)
    guild = bot_app().bot.get_guild(int(snowflake)) if snowflake else None
    return hunt_obj, guild, snowflake, None


async def _note(guild, hunt_name, what) -> bool:
    """Tell the server what was done from outside the hunt. Returns whether it
    was posted; never raises."""
    if guild is None:
        return False
    who = (current_user() or {}).get("username") or "the bot operator"
    return await hub_channel.post(
        guild, f":wrench: **{who}** {what} **{hunt_name}** from the dashboard.",
        allowed_mentions=discord.AllowedMentions.none(), allow_public=True)


async def _note_success(response, guild, hunt, what):
    """``response`` with ``posted`` added once the change is noted; a refusal is
    returned as it is and nothing is posted."""
    reply, status = response if isinstance(response, tuple) else (response, response.status_code)
    if status >= 300:
        return response
    posted = await _note(guild, hunt.name, what)
    return jsonify({**await reply.get_json(), "posted": posted}), status


@hunt_admin_bp.route("/hunts/<uid>/roles")
@login_required
async def hunt_admin_roles(uid):
    hunt_obj, guild, _snowflake, refused = await _hunt(uid)
    if refused:
        return refused
    cog = puzzles_cog()
    if cog is None or guild is None:
        return jsonify({"error": "bot_unavailable"}), 503
    return jsonify({"roles": actions.role_choices(cog, guild, hunt_obj)})


@hunt_admin_bp.route("/hunts/<uid>/role", methods=["POST"])
@login_required
async def hunt_admin_set_role(uid):
    hunt_obj, guild, snowflake, refused = await _hunt(uid)
    if refused:
        return refused
    assert hunt_obj is not None
    cog = puzzles_cog()
    if cog is None or guild is None:
        return jsonify({"error": "bot_unavailable"}), 503
    body = await request.get_json(silent=True) or {}
    role_id = str(body.get("role_id") or "")
    # actor None: whoever does this from here is never added to the team.
    failed, refused = await actions.regate_from_body(cog, guild, hunt_obj, role_id, None)
    if refused is not None:
        return refused
    assert failed is not None
    actions._notify_board(hunt_obj.uid, snowflake)
    await actions._audit("set_hunt_role", hunt_uid=uid, detail=f"hunt_admin role_id={role_id}")
    role = guild.get_role(int(role_id))
    posted = await _note(guild, hunt_obj.name,
                         f"changed the team role to **{role.name if role else role_id}** on")
    return jsonify({"ok": True, "failed_count": len(failed), "posted": posted})


@hunt_admin_bp.route("/hunts/<uid>/archive", methods=["POST"])
@login_required
async def hunt_admin_archive(uid):
    hunt_obj, guild, snowflake, refused = await _hunt(uid)
    if refused:
        return refused
    assert hunt_obj is not None
    response = await actions.set_archived(hunt_obj, snowflake, uid)
    return await _note_success(response, guild, hunt_obj,
                               "archived" if hunt_obj.archived else "unarchived")


@hunt_admin_bp.route("/hunts/<uid>/archive-to-hub", methods=["POST"])
@login_required
async def hunt_admin_archive_to_hub(uid):
    hunt_obj, guild, _snowflake, refused = await _hunt(uid)
    if refused:
        return refused
    assert hunt_obj is not None
    cog = puzzles_cog()
    if cog is None or guild is None:
        return jsonify({"error": "bot_unavailable"}), 503
    response = await actions.start_hub_archive(hunt_obj, guild, cog, uid)
    return await _note_success(response, guild, hunt_obj, "started archiving to the hub")


@hunt_admin_bp.route("/hunts/<uid>", methods=["DELETE"])
@login_required
async def hunt_admin_delete(uid):
    hunt_obj, guild, _snowflake, refused = await _hunt(uid)
    if refused:
        return refused
    assert hunt_obj is not None
    body = await request.get_json(silent=True) or {}
    if body.get("confirm_name") != hunt_obj.name:
        return jsonify({"error": "confirm_mismatch"}), 400
    cog = puzzles_cog()
    if cog is None:
        return jsonify({"error": "bot_unavailable"}), 503
    failed, refused = await actions.run_delete_hunt(hunt_obj, guild, cog, uid)
    if refused is not None:
        return refused
    assert failed is not None
    posted = await _note(guild, hunt_obj.name, "deleted")
    return jsonify({"ok": True, "failed_count": len(failed), "posted": posted})
