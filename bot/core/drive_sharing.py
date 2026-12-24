"""Optional Google account Drive sharing for named Google Sheets cursors.

When a user links their Discord-backed Puzzbot identity to a verified Google
account, Puzzbot grants their Google email ``writer`` permission (silently,
``sendNotificationEmail=False``) on each active hunt's Drive target(s):

- ``files`` mode: the hunt's Drive folder (``drive_folder_id``); Drive inherits
  writer access to the reference sheet, every current and future puzzle sheet,
  and ``Solved/``. Falls back to ``google_sheet_id`` if a legacy hunt has no
  folder id.
- ``tabs`` mode: ``google_sheet_id`` and (when present) ``solved_sheet_id``.

Existing ``anyone``-with-link sharing is untouched, so solvers who do not link
or do not have a Google account participate identically as Anonymous Animals.
All sharing/revocation is best-effort and never blocks or fails hunt/board
operations.
"""
from __future__ import annotations

import asyncio
from collections import defaultdict
import contextvars
import logging
import time
from typing import Any, Coroutine, Optional
import weakref

from googleapiclient.errors import HttpError

from bot.core import usage
from bot.store import DriveShareDb, GoogleLinkDb, HuntJsonDb
from bot.utils import config

logger = logging.getLogger(__name__)


def linking_enabled() -> bool:
    """Whether Google linking is switched on: the flag the link routes use
    (config.web_google_oauth_enabled, all three google_oauth_* settings set).
    Off means nothing new is shared, on any path; revocations still run, so
    existing shares are still taken back from people who lose access."""
    return config.web_google_oauth_enabled

# Cap concurrent Drive permission API calls during team-wide pre-shares so a
# burst at hunt creation does not starve interactive sheet operations.
_MAX_CONCURRENT_SHARES = 4
_loop_semaphores: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore] = weakref.WeakKeyDictionary()

# Serialize share/revoke/email-switch for the same (drive_file_id, user) so
# concurrent pre-share + first-load or unlink + immediate re-link never race.
_loop_locks: weakref.WeakKeyDictionary[
    asyncio.AbstractEventLoop, defaultdict[tuple[str, int], asyncio.Lock]
] = weakref.WeakKeyDictionary()


def _share_semaphore() -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    sem = _loop_semaphores.get(loop)
    if sem is None:
        sem = asyncio.Semaphore(_MAX_CONCURRENT_SHARES)
        _loop_semaphores[loop] = sem
    return sem


def _file_user_lock(file_id: str, discord_user_id: int) -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    locks = _loop_locks.get(loop)
    if locks is None:
        locks = defaultdict(asyncio.Lock)
        _loop_locks[loop] = locks
    return locks[(file_id, discord_user_id)]

# Strong references to fire-and-forget tasks so asyncio cannot GC them mid-flight.
_background_tasks: set[asyncio.Task[Any]] = set()

# Failure cooldown cache: (drive_file_id, discord_user_id, email) -> monotonic
# expiry timestamp. Prevents 30-second dashboard polling from hammering Drive
# when a user's Google account rejects shares (400/403) or Drive is degraded.
_TRANSIENT_COOLDOWN_SECONDS = 300
_PERMANENT_COOLDOWN_SECONDS = 1800
_COOLDOWN_MAX_ENTRIES = 10_000
_failed_cooldowns: dict[tuple[str, int, str], float] = {}


# Dashboard share-check memo: (discord_user_id, hunt_id) -> (email, targets,
# monotonic expiry). Lets the board's 30-second polling skip the two-query
# link/ledger check once it has found nothing to do: email None means "not
# linked", otherwise every target in the frozenset was recorded as shared with
# that email. Cleared for a user on link / unlink / any revocation, and for a
# file when it is forgotten; a changed target set never matches. The TTL bounds
# anything else (e.g. a share removed by hand in Drive). Per process.
_SHARE_CHECK_TTL_SECONDS = 600
_SHARE_CHECK_MAX_ENTRIES = 10_000
_share_check_memo: dict[tuple[int, int], tuple[Optional[str], frozenset[str], float]] = {}


def share_check_settled(discord_user_id: int, hunt_id: int, targets: list[str]) -> bool:
    """True when a recent dashboard check of this user and hunt found nothing
    to do: the user is not linked, or the same targets were all shared."""
    key = (int(discord_user_id), int(hunt_id))
    entry = _share_check_memo.get(key)
    if entry is None:
        return False
    email, files, expiry = entry
    if time.monotonic() >= expiry:
        _share_check_memo.pop(key, None)
        return False
    return email is None or files == frozenset(targets)


def remember_share_check(
    discord_user_id: int,
    hunt_id: int,
    email: Optional[str],
    targets: list[str],
) -> None:
    """Record that this user and hunt need nothing (see share_check_settled)."""
    now = time.monotonic()
    key = (int(discord_user_id), int(hunt_id))
    _share_check_memo.pop(key, None)
    _share_check_memo[key] = (email, frozenset(targets), now + _SHARE_CHECK_TTL_SECONDS)
    if len(_share_check_memo) <= _SHARE_CHECK_MAX_ENTRIES:
        return
    for stale in [k for k, v in _share_check_memo.items() if now >= v[2]]:
        del _share_check_memo[stale]
    while len(_share_check_memo) > _SHARE_CHECK_MAX_ENTRIES:
        del _share_check_memo[next(iter(_share_check_memo))]


def forget_user_share_checks(discord_user_id: int) -> None:
    """Drop memoised share checks for *discord_user_id* (link, unlink, revoke)."""
    uid = int(discord_user_id)
    for key in [k for k in _share_check_memo if k[0] == uid]:
        del _share_check_memo[key]


def _forget_file_share_checks(drive_file_id: str) -> None:
    for key in [k for k, v in _share_check_memo.items() if drive_file_id in v[1]]:
        del _share_check_memo[key]


def _hunt_field(hunt: Any, name: str, default: Any = None) -> Any:
    if isinstance(hunt, dict):
        return hunt.get(name, default)
    return getattr(hunt, name, default)


def hunt_share_targets(hunt: Any) -> list[str]:
    """Drive file/folder ids to share for *hunt* (empty for archived hunts)."""
    if not hunt or _hunt_field(hunt, "archived", False):
        return []
    # By what the hunt HAS, not its mode: a hunt with a Drive folder keeps its
    # spreadsheets in it, so sharing the folder shares them all.
    folder_id = _hunt_field(hunt, "drive_folder_id", "") or ""
    if folder_id:
        # A solved spreadsheet is a tabs hunt's, made outside any folder: a hunt
        # that has both (one that left tabs mode) shares it as well.
        solved_id = _hunt_field(hunt, "solved_sheet_id", "") or ""
        return [str(folder_id), *([str(solved_id)] if solved_id else [])]
    targets: list[str] = []
    for key in ("google_sheet_id", "solved_sheet_id"):
        fid = _hunt_field(hunt, key, "") or ""
        if fid and str(fid) not in targets:
            targets.append(str(fid))
    return targets


def _remember_failure(file_id: str, discord_user_id: int, email: str, ttl: float) -> None:
    now = time.monotonic()
    key = (file_id, int(discord_user_id), email)
    _failed_cooldowns.pop(key, None)
    _failed_cooldowns[key] = now + ttl
    if len(_failed_cooldowns) <= _COOLDOWN_MAX_ENTRIES:
        return
    for stale in [k for k, exp in _failed_cooldowns.items() if now >= exp]:
        del _failed_cooldowns[stale]
    while len(_failed_cooldowns) > _COOLDOWN_MAX_ENTRIES:
        del _failed_cooldowns[next(iter(_failed_cooldowns))]


def is_share_cooled_down(file_id: str, discord_user_id: int, email: str) -> bool:
    """True while a recent failed share of *file_id* with *email* is backing off."""
    return _is_cooled_down(file_id, discord_user_id, email)


def _is_cooled_down(file_id: str, discord_user_id: int, email: str) -> bool:
    exp = _failed_cooldowns.get((file_id, int(discord_user_id), email))
    if exp is None:
        return False
    if time.monotonic() < exp:
        return True
    _failed_cooldowns.pop((file_id, int(discord_user_id), email), None)
    return False


def clear_user_cooldowns(discord_user_id: int) -> None:
    """Drop failure cooldown entries for *discord_user_id* (called on re-link)."""
    uid = int(discord_user_id)
    for key in [k for k in _failed_cooldowns if k[1] == uid]:
        del _failed_cooldowns[key]


def _is_rate_limit(exc: HttpError) -> bool:
    """Drive reports some rate limits as a 403 (rateLimitExceeded,
    userRateLimitExceeded, sharingRateLimitExceeded), which is not a refusal."""
    content = getattr(exc, "content", b"") or b""
    return b"ateLimitExceeded" in content


def _hunt_usage_label(hunt: Any) -> str:
    """Usage label for a hunt object or a hunt dict row (web layer)."""
    # Labelling must never break the bot.
    try:
        if isinstance(hunt, dict):
            return usage.hunt_row_label(hunt)
        return usage.hunt_label(hunt)
    except Exception:
        logger.debug("could not label hunt %r for usage", hunt, exc_info=True)
        return "none"


def _spawn(
    coro: Coroutine[Any, Any, Any],
    label: str,
    *,
    guild: Any = None,
    hunt: Any = None,
) -> Optional[asyncio.Task[Any]]:
    """Run *coro* in the background with strong task retention and error logging.

    Usage labels (load monitoring) are the caller's, overridden by *guild* /
    *hunt* when given."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        coro.close()
        logger.debug("drive_sharing: no running event loop for %s; skipping", label)
        return None
    # A fresh Context, not a copy of the caller's: a command's retry-notice
    # channel and its one-shot notify flag live in contextvars, and a Drive
    # retry in this background work must neither post "retrying your change"
    # to that channel nor use up the command's own notice.
    # Only the usage labels are seeded into it, so the Google calls are still
    # attributed to the guild/hunt that caused them.
    caller_guild, caller_hunt = usage.current_labels()
    ctx = contextvars.Context()
    ctx.run(
        usage.set_current,
        guild=guild if guild is not None else caller_guild,
        hunt=_hunt_usage_label(hunt) if hunt is not None else caller_hunt,
    )
    task = loop.create_task(coro, name=f"drive-share:{label}", context=ctx)
    _background_tasks.add(task)

    def _done(t: asyncio.Task[Any]) -> None:
        _background_tasks.discard(t)
        if t.cancelled():
            return
        exc = t.exception()
        if exc is not None:
            logger.exception("drive_sharing background task %s failed", label, exc_info=exc)

    task.add_done_callback(_done)
    return task


async def _unshare_if_unneeded(
    gsheet_cog: Any,
    file_id: str,
    email: str,
    permission_id: str,
    exclude_user_id: int,
) -> bool:
    """Revoke *permission_id* on *file_id* unless another Discord user still
    holds a recorded share for the same email. True when the caller may drop
    its ledger row: the permission is gone (or already was), or another user's
    row still needs it. False when the revoke failed, so the row -- the only
    record of the permission id -- must be kept for a later retry."""
    if not permission_id:
        return True
    if DriveShareDb.has_other_user_share(file_id, email, exclude_user_id=exclude_user_id):
        return True
    if gsheet_cog is None:
        return False
    try:
        async with _share_semaphore():
            await gsheet_cog.unshare_permission(file_id, permission_id)
    except Exception:
        logger.warning(
            "drive_sharing: could not revoke permission %s on %s for user %s; keeping its record",
            permission_id, file_id, exclude_user_id, exc_info=True,
        )
        return False
    return True


def _user_may_share(bot: Any, hunt_id: int, discord_user_id: int, email: str) -> bool:
    """Whether *discord_user_id* should hold a share on active *hunt_id* for
    *email* right now, read fresh rather than from the caller's snapshot: still
    linked with that email, the hunt not archived, still a member of the hunt's
    guild, and holding its team role if it is gated."""
    link = GoogleLinkDb.get(discord_user_id)
    if link is None or str(link["google_email"]) != email:
        return False
    hunt = HuntJsonDb.get_by_attr(id=hunt_id)
    if hunt is None or getattr(hunt, "archived", False):
        return False
    snowflake = HuntJsonDb.guild_snowflake_for_hunt(hunt_id)
    guild = bot.get_guild(snowflake) if bot is not None and snowflake else None
    if guild is None:
        return False
    member = guild.get_member(int(discord_user_id))
    if member is None:
        # A miss only means "left" once the member list is loaded. Before
        # that it says nothing, and whoever asked for the share (the
        # dashboard, which fetches the member) already checked access.
        return not guild.chunked
    role_id = int(getattr(hunt, "role_id", 0) or 0)
    return not role_id or role_id in {r.id for r in getattr(member, "roles", [])}


async def _ensure_file_shared(
    bot: Any,
    gsheet_cog: Any,
    hunt_id: int,
    discord_user_id: int,
    file_id: str,
    email: str,
) -> None:
    norm_email = email.strip().lower()
    if not norm_email or not file_id:
        return
    uid = int(discord_user_id)
    async with _file_user_lock(file_id, uid):
        existing = DriveShareDb.get(uid, file_id)
        if existing is not None and existing["google_email"] == norm_email:
            return
        if _is_cooled_down(file_id, uid, norm_email):
            return
        # If the user switched Google accounts while a share row for the old
        # email is still present, clear and revoke the stale permission first.
        if existing is not None and existing["google_email"] != norm_email:
            old_email = existing["google_email"]
            old_perm = existing["permission_id"]
            if not await _unshare_if_unneeded(gsheet_cog, file_id, old_email, old_perm, uid):
                # The old permission is still in Drive and its row is the only
                # record of it; sharing the new email would overwrite that row.
                # Back off and retry the whole switch later.
                _remember_failure(file_id, uid, norm_email, _TRANSIENT_COOLDOWN_SECONDS)
                return
            DriveShareDb.delete_for_user_file(uid, file_id, email=old_email)
        try:
            async with _share_semaphore():
                perm_id = await gsheet_cog.share_user_writer(file_id, norm_email)
        except HttpError as exc:
            status = getattr(exc.resp, "status", None)
            permanent = status in (400, 403, 404) and not _is_rate_limit(exc)
            ttl = _PERMANENT_COOLDOWN_SECONDS if permanent else _TRANSIENT_COOLDOWN_SECONDS
            _remember_failure(file_id, uid, norm_email, ttl)
            logger.warning(
                "drive_sharing: failed to share %s with user %s (HTTP %s); cooling down %ss",
                file_id, uid, status, ttl,
            )
            return
        except Exception:
            _remember_failure(file_id, uid, norm_email, _TRANSIENT_COOLDOWN_SECONDS)
            logger.warning(
                "drive_sharing: unexpected failure sharing %s with user %s",
                file_id, uid, exc_info=True,
            )
            return
        DriveShareDb.upsert(hunt_id, uid, file_id, norm_email, perm_id)
        # Re-check after recording, still under the lock. An unlink, role
        # removal or departure that ran while the share was in flight found no
        # row to revoke; this catches it. (One that runs after the upsert sees
        # the row and waits on this lock instead.)
        if not _user_may_share(bot, hunt_id, uid, norm_email):
            logger.info(
                "drive_sharing: user %s lost access to hunt %s mid-share; revoking %s",
                uid, hunt_id, file_id,
            )
            forget_user_share_checks(uid)
            if await _unshare_if_unneeded(gsheet_cog, file_id, norm_email, perm_id, uid):
                DriveShareDb.delete_for_user_file(uid, file_id, email=norm_email)


async def ensure_user_hunt_shared(
    bot: Any,
    hunt: Any,
    discord_user_id: int,
    *,
    email: Optional[str] = None,
) -> None:
    """Ensure every Drive target of active *hunt* is shared with *discord_user_id*'s
    linked Google account. No-op for archived hunts or unlinked users, and
    while linking is switched off."""
    if not linking_enabled():
        return
    targets = hunt_share_targets(hunt)
    if not targets:
        return
    gsheet_cog = bot.get_cog("GoogleSheets") if bot is not None else None
    if gsheet_cog is None:
        return
    if email is None:
        link = GoogleLinkDb.get(discord_user_id)
        if link is None:
            return
        email = str(link["google_email"])
    hunt_id = int(_hunt_field(hunt, "id", 0) or 0)
    if not hunt_id:
        return
    for file_id in targets:
        await _ensure_file_shared(bot, gsheet_cog, hunt_id, discord_user_id, file_id, email)


async def preshare_hunt(bot: Any, hunt: Any, *, guild: Any = None) -> None:
    """Proactively share active *hunt*'s Drive target(s) with every guild member
    who currently has access to the hunt and has linked a Google account."""
    if not linking_enabled():
        return
    targets = hunt_share_targets(hunt)
    if not targets or bot is None:
        return
    gsheet_cog = bot.get_cog("GoogleSheets")
    if gsheet_cog is None:
        return
    hunt_id = int(_hunt_field(hunt, "id", 0) or 0)
    if not hunt_id:
        return
    if guild is None:
        snowflake = HuntJsonDb.guild_snowflake_for_hunt(hunt_id)
        if not snowflake:
            return
        guild = bot.get_guild(snowflake)
    if guild is None:
        return
    if not getattr(guild, "chunked", True):
        try:
            await guild.chunk()
        except Exception:
            logger.warning("drive_sharing: could not chunk guild %s", getattr(guild, "id", "?"), exc_info=True)
    role_id = int(_hunt_field(hunt, "role_id", 0) or 0)
    if role_id:
        role = guild.get_role(role_id)
        if role is None:
            return
        members = list(getattr(role, "members", []))
    else:
        members = list(getattr(guild, "members", []))
    eligible_ids = [m.id for m in members if not getattr(m, "bot", False)]
    if not eligible_ids:
        return
    links = GoogleLinkDb.get_many(eligible_ids)
    if not links:
        return
    await asyncio.gather(
        *(ensure_user_hunt_shared(bot, hunt, uid, email=em) for uid, em in links.items())
    )


async def sync_hunt_shares(bot: Any, hunt: Any, *, guild: Any = None) -> None:
    """Bring *hunt*'s Drive shares in line with who may see it now: revoke from
    every recorded user who no longer may (e.g. lacks the team role just set on
    a hunt that was open), then pre-share with everyone who may."""
    hunt_id = int(_hunt_field(hunt, "id", 0) or 0)
    if hunt_id and bot is not None:
        checked: dict[tuple[int, str], bool] = {}
        for row in DriveShareDb.list_for_hunt(hunt_id):
            key = (int(row["discord_user_id"]), str(row["google_email"]))
            if key not in checked:
                checked[key] = _user_may_share(bot, hunt_id, key[0], key[1])
                if not checked[key]:
                    await revoke_user_active_shares(bot, key[0], hunt_id=hunt_id, email=key[1])
    await preshare_hunt(bot, hunt, guild=guild)


async def reconcile_active_hunts(bot: Any) -> None:
    """Bring every active hunt's Drive shares in line with who may see it now.
    Run once at startup: a role removal or departure while the bot was down
    (every deploy restarts it) arrived as no event, and a revoke that failed
    earlier gets another go.

    Only for a guild whose member list is loaded. Access is read from the
    member cache, where an unloaded list reads as "nobody is a member" and
    would revoke every share; a guild the bot cannot see is skipped the same."""
    if bot is None:
        return
    for hunt, guild_snowflake in HuntJsonDb.get_all_active_with_guild():
        guild = bot.get_guild(guild_snowflake)
        if guild is None or not guild.chunked:
            logger.info(
                "drive_sharing: startup reconcile skipped hunt %s (guild %s members not loaded)",
                hunt.id, guild_snowflake,
            )
            continue
        try:
            with usage.usage_context(guild=guild_snowflake, hunt=_hunt_usage_label(hunt)):
                await sync_hunt_shares(bot, hunt, guild=guild)
        except Exception:
            logger.exception("drive_sharing: startup reconcile failed for hunt %s", hunt.id)


async def preshare_user_active_hunts(bot: Any, discord_user_id: int) -> None:
    """Share every currently active hunt visible to *discord_user_id* (called
    after linking or switching their Google account)."""
    if bot is None or not linking_enabled():
        return
    link = GoogleLinkDb.get(discord_user_id)
    if link is None:
        return
    email = str(link["google_email"])
    uid = int(discord_user_id)
    for hunt, guild_snowflake in HuntJsonDb.get_all_active_with_guild():
        guild = bot.get_guild(guild_snowflake)
        if guild is None:
            continue
        member = guild.get_member(uid)
        if member is None:
            continue
        role_id = int(getattr(hunt, "role_id", 0) or 0)
        if role_id and role_id not in {r.id for r in member.roles}:
            continue
        with usage.usage_context(guild=guild_snowflake, hunt=_hunt_usage_label(hunt)):
            await ensure_user_hunt_shared(bot, hunt, uid, email=email)


async def revoke_user_active_shares(
    bot: Any,
    discord_user_id: int,
    *,
    hunt_id: Optional[int] = None,
    email: Optional[str] = None,
) -> None:
    """Best-effort revoke Drive permissions recorded for *discord_user_id* on
    active hunts (archived hunts are never revoked)."""
    uid = int(discord_user_id)
    forget_user_share_checks(uid)
    rows = DriveShareDb.list_active_for_user(uid, hunt_id=hunt_id, email=email)
    if not rows:
        return
    gsheet_cog = bot.get_cog("GoogleSheets") if bot is not None else None
    norm_email = email.strip().lower() if email is not None else None
    for row in rows:
        file_id = str(row["drive_file_id"])
        async with _file_user_lock(file_id, uid):
            cur = DriveShareDb.get(uid, file_id)
            if cur is None:
                continue
            if norm_email is not None and cur["google_email"] != norm_email:
                continue
            cur_email = str(cur["google_email"])
            perm_id = str(cur["permission_id"])
            # Drive first, ledger second: a failed revoke keeps the row so a
            # later unlink / role removal / departure can retry it.
            if await _unshare_if_unneeded(gsheet_cog, file_id, cur_email, perm_id, uid):
                DriveShareDb.delete_for_user_file(uid, file_id, email=cur_email)


async def revoke_file_shares(bot: Any, drive_file_id: str) -> list[str]:
    """Revoke every permission recorded on *drive_file_id*, whoever holds it.
    For a file that is outliving its hunt (its delete failed): the records go
    with the hunt row, so this is the last chance to use them. Returns the
    permission ids that could not be revoked."""
    rows = DriveShareDb.list_for_file(drive_file_id) if drive_file_id else []
    if not rows:
        return []
    gsheet_cog = bot.get_cog("GoogleSheets") if bot is not None else None
    # One Google account linked by two Discord users is one permission.
    outcome: dict[str, bool] = {}
    for row in rows:
        uid = int(row["discord_user_id"])
        perm_id = str(row["permission_id"])
        forget_user_share_checks(uid)
        if perm_id not in outcome:
            outcome[perm_id] = False
            if gsheet_cog is not None:
                try:
                    async with _share_semaphore():
                        await gsheet_cog.unshare_permission(drive_file_id, perm_id)
                    outcome[perm_id] = True
                except Exception:
                    logger.warning(
                        "drive_sharing: could not revoke permission %s on surviving file %s",
                        perm_id, drive_file_id, exc_info=True,
                    )
        if outcome[perm_id]:
            DriveShareDb.delete_for_user_file(uid, drive_file_id)
    return [perm_id for perm_id, done in outcome.items() if not done]


async def on_member_join(bot: Any, member: Any) -> None:
    """Share active open hunts (or any hunt whose role the arrival already holds)
    when a linked member joins a guild."""
    if getattr(member, "bot", False) or not linking_enabled():
        return
    link = GoogleLinkDb.get(member.id)
    if link is None:
        return
    email = str(link["google_email"])
    held = {r.id for r in getattr(member, "roles", [])}
    for hunt in HuntJsonDb.get_active_for_guild(member.guild.id):
        role_id = int(getattr(hunt, "role_id", 0) or 0)
        if role_id == 0 or role_id in held:
            with usage.usage_context(guild=member.guild.id, hunt=_hunt_usage_label(hunt)):
                await ensure_user_hunt_shared(bot, hunt, member.id, email=email)


async def on_member_remove(bot: Any, member: Any) -> None:
    """Revoke active-hunt Drive shares for a member who leaves a guild."""
    if getattr(member, "bot", False):
        return
    for hunt in HuntJsonDb.get_active_for_guild(member.guild.id):
        with usage.usage_context(guild=member.guild.id, hunt=_hunt_usage_label(hunt)):
            await revoke_user_active_shares(bot, member.id, hunt_id=hunt.id)


async def on_member_roles_changed(
    bot: Any,
    before: Any,
    after: Any,
    added: set[int],
    removed: set[int],
) -> None:
    """Grant shares when a linked member receives a hunt's team role; revoke
    active-hunt shares when they lose one."""
    if getattr(after, "bot", False):
        return
    if not added and not removed:
        return
    active_hunts = HuntJsonDb.get_active_for_guild(after.guild.id)
    if not active_hunts:
        return
    held = {r.id for r in getattr(after, "roles", [])}
    if added:
        link = GoogleLinkDb.get(after.id)
        if link is not None:
            email = str(link["google_email"])
            for hunt in active_hunts:
                role_id = int(getattr(hunt, "role_id", 0) or 0)
                if role_id and role_id in added:
                    with usage.usage_context(guild=after.guild.id, hunt=_hunt_usage_label(hunt)):
                        await ensure_user_hunt_shared(bot, hunt, after.id, email=email)
    if removed:
        # The member as they are now, not as this event saw them: events can be
        # handled out of order, and a role given straight back must not be
        # revoked on the strength of the older event. Gone from the cache
        # (they left) falls back to the event's own snapshot.
        live = after.guild.get_member(after.id)
        held_now = {r.id for r in live.roles} if live is not None else held
        for hunt in active_hunts:
            role_id = int(getattr(hunt, "role_id", 0) or 0)
            if role_id and role_id in removed and role_id not in held_now:
                with usage.usage_context(guild=after.guild.id, hunt=_hunt_usage_label(hunt)):
                    await revoke_user_active_shares(bot, after.id, hunt_id=hunt.id)


# --- Non-blocking schedulers for web routes and service hooks -----------------

def schedule_ensure_user_hunt_shared(bot: Any, hunt: Any, discord_user_id: int) -> Optional[asyncio.Task[Any]]:
    hunt_id = _hunt_field(hunt, "id", "?")
    return _spawn(
        ensure_user_hunt_shared(bot, hunt, discord_user_id),
        f"ensure-hunt-{hunt_id}-user-{discord_user_id}",
        hunt=hunt,
    )


def schedule_preshare_hunt(bot: Any, hunt: Any, *, guild: Any = None) -> Optional[asyncio.Task[Any]]:
    hunt_id = _hunt_field(hunt, "id", "?")
    return _spawn(
        preshare_hunt(bot, hunt, guild=guild),
        f"preshare-hunt-{hunt_id}",
        guild=guild,
        hunt=hunt,
    )


def schedule_sync_hunt_shares(bot: Any, hunt: Any, *, guild: Any = None) -> Optional[asyncio.Task[Any]]:
    hunt_id = _hunt_field(hunt, "id", "?")
    return _spawn(
        sync_hunt_shares(bot, hunt, guild=guild),
        f"sync-hunt-{hunt_id}",
        guild=guild,
        hunt=hunt,
    )


def schedule_reconcile_active_hunts(bot: Any) -> Optional[asyncio.Task[Any]]:
    return _spawn(reconcile_active_hunts(bot), "startup-reconcile")


def schedule_preshare_user_active_hunts(bot: Any, discord_user_id: int) -> Optional[asyncio.Task[Any]]:
    return _spawn(
        preshare_user_active_hunts(bot, discord_user_id),
        f"preshare-user-{discord_user_id}",
    )


def schedule_revoke_user_active_shares(
    bot: Any,
    discord_user_id: int,
    *,
    hunt_id: Optional[int] = None,
    email: Optional[str] = None,
) -> Optional[asyncio.Task[Any]]:
    return _spawn(
        revoke_user_active_shares(bot, discord_user_id, hunt_id=hunt_id, email=email),
        f"revoke-user-{discord_user_id}",
    )


def schedule_member_join(bot: Any, member: Any) -> Optional[asyncio.Task[Any]]:
    return _spawn(on_member_join(bot, member), f"member-join-{getattr(member, 'id', '?')}")


def schedule_member_remove(bot: Any, member: Any) -> Optional[asyncio.Task[Any]]:
    return _spawn(on_member_remove(bot, member), f"member-remove-{getattr(member, 'id', '?')}")


def schedule_member_roles_changed(
    bot: Any,
    before: Any,
    after: Any,
    added: set[int],
    removed: set[int],
) -> Optional[asyncio.Task[Any]]:
    return _spawn(
        on_member_roles_changed(bot, before, after, set(added), set(removed)),
        f"member-roles-{getattr(after, 'id', '?')}",
    )


def forget_file(drive_file_id: str) -> None:
    """Best-effort cleanup of ledger rows for a deleted Drive file/folder."""
    if not drive_file_id:
        return
    _forget_file_share_checks(drive_file_id)
    try:
        DriveShareDb.delete_for_file(drive_file_id)
    except Exception:
        logger.warning(
            "drive_sharing: could not prune share rows for deleted file %s",
            drive_file_id, exc_info=True,
        )
