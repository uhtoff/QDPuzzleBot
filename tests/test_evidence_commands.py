"""Tests for M9 evidence board — !clue and !clues bang commands."""
import shlex
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import pytest

from tests.conftest import make_cog, make_ctx, make_hunt, make_puzzle
from bot.cogs.puzzles import Puzzles


class TestClueCommand:
    """!clue "text" — logs a single freeform clue."""

    @pytest.mark.asyncio
    async def test_logs_single_clue_and_confirms(self):
        puzzle = make_puzzle(id=5, name="Bourbon Puzzle", hunt_id=10)
        hunt = make_hunt()
        cog = make_cog(puzzle, hunt)
        ctx = make_ctx()
        ctx.message.attachments = []
        cog.service.log_clues = AsyncMock(return_value=[MagicMock()])
        cog.service.refresh_evidence_safe = AsyncMock()

        await Puzzles.clue.callback(cog, ctx, note="Suspect 3 likes Bourbon biscuits")

        cog.service.log_clues.assert_called_once_with(
            hunt, puzzle, ["Suspect 3 likes Bourbon biscuits"], media_id=None
        )
        ctx.send.assert_called_once()
        msg = ctx.send.call_args[0][0]
        assert "clue" in msg.lower()
        assert "Bourbon Puzzle" in msg

    @pytest.mark.asyncio
    async def test_fires_refresh_evidence(self):
        puzzle = make_puzzle(id=5, hunt_id=10)
        hunt = make_hunt()
        cog = make_cog(puzzle, hunt)
        ctx = make_ctx()
        ctx.message.attachments = []
        cog.service.log_clues = AsyncMock(return_value=[MagicMock()])
        cog.service.refresh_evidence_safe = AsyncMock()

        await Puzzles.clue.callback(cog, ctx, note="some note")

        # The refresh is fire-and-forget (asyncio.create_task), but calling the
        # coroutine function to hand to create_task happens synchronously in the
        # command, so the mock records the call even though it may not be awaited.
        cog.service.refresh_evidence_safe.assert_called_once_with(hunt)
        cog.service.log_clues.assert_called_once()

    @pytest.mark.asyncio
    async def test_rejects_empty_note(self):
        puzzle = make_puzzle(id=5, hunt_id=10)
        cog = make_cog(puzzle)
        ctx = make_ctx()
        ctx.message.attachments = []
        cog.service.log_clues = AsyncMock()

        await Puzzles.clue.callback(cog, ctx, note="")

        cog.service.log_clues.assert_not_called()
        ctx.send.assert_called_once()
        msg = ctx.send.call_args[0][0]
        assert "empty" in msg.lower() or "no clue" in msg.lower()


class TestCluesCommand:
    """!clues ITEM1 "MULTI WORD" ITEM3 — batch add, shlex tokenising."""

    @pytest.mark.asyncio
    async def test_tokenises_quoted_items(self):
        puzzle = make_puzzle(id=5, hunt_id=10)
        hunt = make_hunt()
        cog = make_cog(puzzle, hunt)
        ctx = make_ctx()
        cog.service.log_clues = AsyncMock(return_value=[MagicMock()] * 4)
        cog.service.refresh_evidence_safe = AsyncMock()

        await Puzzles.clues.callback(cog, ctx, items='APPLE BANANA "CHERRY BOMB" DURIAN')

        notes = cog.service.log_clues.call_args[0][2]
        assert notes == ["APPLE", "BANANA", "CHERRY BOMB", "DURIAN"]

    @pytest.mark.asyncio
    async def test_confirms_with_count_and_source(self):
        puzzle = make_puzzle(id=5, name="MiniMeta", hunt_id=10)
        hunt = make_hunt()
        cog = make_cog(puzzle, hunt)
        ctx = make_ctx()
        cog.service.log_clues = AsyncMock(return_value=[MagicMock(), MagicMock(), MagicMock()])
        cog.service.refresh_evidence_safe = AsyncMock()

        await Puzzles.clues.callback(cog, ctx, items="APPLE BANANA CHERRY")

        ctx.send.assert_called_once()
        msg = ctx.send.call_args[0][0]
        assert "3" in msg
        assert "MiniMeta" in msg

    @pytest.mark.asyncio
    async def test_single_quoted_item(self):
        puzzle = make_puzzle(id=5, hunt_id=10)
        hunt = make_hunt()
        cog = make_cog(puzzle, hunt)
        ctx = make_ctx()
        cog.service.log_clues = AsyncMock(return_value=[MagicMock()])
        cog.service.refresh_evidence_safe = AsyncMock()

        await Puzzles.clues.callback(cog, ctx, items='"ONLY ONE"')

        notes = cog.service.log_clues.call_args[0][2]
        assert notes == ["ONLY ONE"]

    @pytest.mark.asyncio
    async def test_rejects_empty_items_string(self):
        puzzle = make_puzzle(id=5, hunt_id=10)
        cog = make_cog(puzzle)
        ctx = make_ctx()
        cog.service.log_clues = AsyncMock()

        await Puzzles.clues.callback(cog, ctx, items="")

        cog.service.log_clues.assert_not_called()
        ctx.send.assert_called_once()


class TestClueWithAttachment:
    """!clue with an image attachment, and !clue outside a puzzle channel."""

    @pytest.mark.asyncio
    async def test_stores_an_attached_image_and_links_it(self):
        puzzle = make_puzzle(id=5, name="Rusty Anchor", hunt_id=10)
        hunt = make_hunt(id=10)
        cog = make_cog(puzzle=puzzle, hunt=hunt)
        cog.service.log_clues = AsyncMock(return_value=[MagicMock(id=1)])
        cog.service.refresh_evidence_safe = AsyncMock()
        cog.web_refresh_info = AsyncMock()  # attachment -> the pin is refreshed

        ctx = make_ctx()
        att = MagicMock()
        att.filename = "crop.png"
        att.content_type = "image/png"
        att.read = AsyncMock(return_value=b"\x89PNG\r\n\x1a\npayload")
        ctx.message.attachments = [att]

        with patch("bot.cogs.puzzles.ingest_image_bytes") as ingest, \
             patch("bot.cogs.puzzles.schedule_tiling"):
            ingest.return_value = SimpleNamespace(id=7, tile_status="none")
            await Puzzles.clue.callback(cog, ctx, note="three anchors")

        # The wiring, not just the final id: the bytes read from the attachment
        # and the hunt they belong to must reach ingest_image_bytes ...
        assert ingest.call_args.kwargs["raw"] == b"\x89PNG\r\n\x1a\npayload"
        assert ingest.call_args.kwargs["filename"] == "crop.png"
        assert ingest.call_args.kwargs["hunt_id"] == 10
        # ... and what ingest_image_bytes returns must be what gets persisted,
        # not some other value — a prior defect in this run dropped an id on
        # the way from a save call to the DAO despite the surface call succeeding.
        assert cog.service.log_clues.await_args.kwargs["media_id"] == 7

    @pytest.mark.asyncio
    async def test_logs_sourceless_outside_a_puzzle_channel(self):
        hunt = make_hunt(id=10)
        cog = make_cog(puzzle=None, hunt=hunt)
        cog.service.log_clues = AsyncMock(return_value=[MagicMock(id=1)])
        cog.service.refresh_evidence_safe = AsyncMock()
        cog.web_refresh_info = AsyncMock()  # attachment -> the pin is refreshed

        ctx = make_ctx()
        ctx.message.attachments = []
        await Puzzles.clue.callback(cog, ctx, note="heard from another team")

        cog.service.log_clues.assert_awaited()
        assert cog.service.log_clues.await_args.args[1] is None
        # A sourceless clue has no informs target to refresh.
        cog.service.refresh_informs_targets.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_rejects_a_non_image_attachment(self):
        cog = make_cog(puzzle=make_puzzle(id=5, hunt_id=10), hunt=make_hunt(id=10))
        cog.service.log_clues = AsyncMock()
        ctx = make_ctx()
        att = MagicMock()
        att.filename = "notes.pdf"
        att.read = AsyncMock(return_value=b"%PDF-1.4")
        ctx.message.attachments = [att]

        from bot.core.media_store import MediaRejected
        with patch("bot.cogs.puzzles.ingest_image_bytes", side_effect=MediaRejected("nope")):
            await Puzzles.clue.callback(cog, ctx, note="x")

        ctx.send.assert_awaited()
        msg = ctx.send.call_args[0][0]
        assert "nope" in msg
        cog.service.log_clues.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_note_is_optional_when_an_image_is_attached(self):
        cog = make_cog(puzzle=make_puzzle(id=5, hunt_id=10), hunt=make_hunt(id=10))
        cog.service.log_clues = AsyncMock(return_value=[MagicMock(id=1)])
        cog.service.refresh_evidence_safe = AsyncMock()
        cog.web_refresh_info = AsyncMock()  # attachment -> the pin is refreshed
        ctx = make_ctx()
        att = MagicMock()
        att.filename = "crop.png"
        att.read = AsyncMock(return_value=b"\x89PNG\r\n\x1a\np")
        ctx.message.attachments = [att]

        with patch("bot.cogs.puzzles.ingest_image_bytes") as ingest, \
             patch("bot.cogs.puzzles.schedule_tiling"):
            ingest.return_value = SimpleNamespace(id=7, tile_status="none")
            await Puzzles.clue.callback(cog, ctx, note="")

        cog.service.log_clues.assert_awaited()
        assert cog.service.log_clues.await_args.kwargs["media_id"] == 7

    @pytest.mark.asyncio
    async def test_attachment_is_ingested_with_dimensions(self):
        """The cog must go through the shared ingest seam, not re-implement a
        save+create that skips the probe — which is why !clue images were
        stored 0x0 and never tiled."""
        cog = make_cog(puzzle=make_puzzle(id=5, hunt_id=10), hunt=make_hunt(id=10))
        cog.service.log_clues = AsyncMock(return_value=[MagicMock(id=1)])
        cog.service.refresh_evidence_safe = AsyncMock()
        cog.web_refresh_info = AsyncMock()  # attachment -> the pin is refreshed

        ctx = make_ctx()
        att = MagicMock()
        att.filename = "crop.png"
        att.content_type = "image/png"
        att.read = AsyncMock(return_value=b"\x89PNG\r\n\x1a\npayload")
        ctx.message.attachments = [att]

        with patch("bot.cogs.puzzles.ingest_image_bytes") as ingest, \
             patch("bot.cogs.puzzles.schedule_tiling") as sched:
            ingest.return_value = SimpleNamespace(id=7, tile_status="none")
            await Puzzles.clue.callback(cog, ctx, note="three anchors")

        ingest.assert_called_once()
        assert ingest.call_args.kwargs["origin"] == "discord"
        assert ingest.call_args.kwargs["hunt_id"] == 10
        assert ingest.call_args.kwargs["raw"] == b"\x89PNG\r\n\x1a\npayload"
        # A small image needs no pyramid, so nothing is scheduled.
        sched.assert_not_called()
        assert cog.service.log_clues.await_args.kwargs["media_id"] == 7

    @pytest.mark.asyncio
    async def test_attachment_needing_tiling_is_scheduled(self):
        cog = make_cog(puzzle=make_puzzle(id=5, hunt_id=10), hunt=make_hunt(id=10))
        cog.service.log_clues = AsyncMock(return_value=[MagicMock(id=1)])
        cog.service.refresh_evidence_safe = AsyncMock()
        cog.web_refresh_info = AsyncMock()  # attachment -> the pin is refreshed

        ctx = make_ctx()
        att = MagicMock()
        att.filename = "huge.png"
        att.content_type = "image/png"
        att.read = AsyncMock(return_value=b"\x89PNG\r\n\x1a\npayload")
        ctx.message.attachments = [att]

        media = SimpleNamespace(id=7, tile_status="pending")
        with patch("bot.cogs.puzzles.ingest_image_bytes", return_value=media), \
             patch("bot.cogs.puzzles.schedule_tiling") as sched:
            await Puzzles.clue.callback(cog, ctx, note="three anchors")

        sched.assert_called_once()
        assert sched.call_args.args[0] is media


class TestClueOutsideHunt:
    """!clue outside any hunt channel: friendly refusal, never a crash (review 2026-07-28)."""

    async def test_clue_outside_a_hunt_sends_a_friendly_error(self):
        cog = make_cog()
        cog.get_hunt = lambda ctx: None   # make_cog would return MagicMock(); force no-hunt
        ctx = make_ctx()
        ctx.message.attachments = []      # unset Mock attrs are truthy — must be a real []
        cog.service.log_clues = AsyncMock()
        cog.service.refresh_evidence_safe = AsyncMock()

        await Puzzles.clue.callback(cog, ctx, note="some note")

        cog.service.log_clues.assert_not_called()
        msg = ctx.send.call_args[0][0]
        assert "hunt" in msg.lower()

    async def test_clue_with_attachment_outside_a_hunt_does_not_crash(self):
        cog = make_cog()
        cog.get_hunt = lambda ctx: None
        ctx = make_ctx()
        att = MagicMock()
        att.read = AsyncMock(return_value=b"\x89PNG\r\n\x1a\n" + b"x" * 16)
        ctx.message.attachments = [att]
        cog.service.log_clues = AsyncMock()

        await Puzzles.clue.callback(cog, ctx, note="")

        cog.service.log_clues.assert_not_called()
        assert "hunt" in ctx.send.call_args[0][0].lower()


class TestShlex:
    """Confirm shlex.split tokenises exactly as expected — no hidden dep on Python version."""

    def test_shlex_quoted_multi_word(self):
        result = shlex.split('APPLE BANANA "CHERRY BOMB" DURIAN')
        assert result == ["APPLE", "BANANA", "CHERRY BOMB", "DURIAN"]

    def test_shlex_single_quotes(self):
        result = shlex.split("APPLE 'CHERRY BOMB' DURIAN")
        assert result == ["APPLE", "CHERRY BOMB", "DURIAN"]


class TestClueCommandMiniRefusal:
    """A refusal code from log_clues reaches the user as its sentence."""

    @pytest.mark.asyncio
    async def test_clue_says_the_sentence(self):
        cog = make_cog(make_puzzle(id=5, hunt_id=10), make_hunt())
        ctx = make_ctx()
        ctx.message.attachments = []
        cog.service.log_clues = AsyncMock(side_effect=RuntimeError("mini_as_target"))
        cog.service.refresh_evidence_safe = AsyncMock()

        await Puzzles.clue.callback(cog, ctx, note="a clue")

        ctx.send.assert_called_once_with(
            ":x: A mini can't be a clue's target. Use the puzzle it belongs to.")

    @pytest.mark.asyncio
    async def test_clues_says_the_sentence(self):
        cog = make_cog(make_puzzle(id=5, hunt_id=10), make_hunt())
        ctx = make_ctx()
        cog.service.log_clues = AsyncMock(side_effect=RuntimeError("mini_clue_on_parent"))
        cog.service.refresh_evidence_safe = AsyncMock()

        await Puzzles.clues.callback(cog, ctx, items="a b")

        ctx.send.assert_called_once_with(
            ":x: A mini's clue already counts as its puzzle's own, "
            "so it can't be assigned to that puzzle.")

    @pytest.mark.asyncio
    async def test_any_other_runtime_error_still_propagates(self):
        cog = make_cog(make_puzzle(id=5, hunt_id=10), make_hunt())
        ctx = make_ctx()
        ctx.message.attachments = []
        cog.service.log_clues = AsyncMock(side_effect=RuntimeError("boom"))

        with pytest.raises(RuntimeError, match="boom"):
            await Puzzles.clue.callback(cog, ctx, note="a clue")
