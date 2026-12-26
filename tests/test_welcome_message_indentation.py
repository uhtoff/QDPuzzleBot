"""Welcome-message bodies must not leak their source indentation.

Message bodies in the cogs are written as triple-quoted literals indented to
match the surrounding code. Python keeps that indentation in the *value*, so
Discord rendered the bullets pushed up to 32 columns right. ``flush_left``
strips it at the point the value is used.

The AST guard below is the useful part: it fails for any *future* bullet
literal that is added without being flush-left'd, not just the ones fixed here.
"""
import ast
import pathlib
import re
from unittest.mock import MagicMock, patch

import discord

from bot.utils.text import flush_left

COG = pathlib.Path("bot/cogs/puzzles.py")
# A bullet sitting after a newline with leading whitespace - i.e. an indented
# continuation line inside a multi-line literal.
INDENTED_BULLET = re.compile(r"\n[ \t]+•")


# --------------------------------------------------------------- unit


def test_flush_left_strips_every_line():
    text = "    • one\n                    • two\n        • three"
    assert flush_left(text) == "• one\n• two\n• three"


def test_flush_left_keeps_blank_lines_as_paragraph_breaks():
    assert flush_left("a\n\n    b") == "a\n\nb"


def test_flush_left_leaves_clean_text_untouched():
    clean = "• one\n• two"
    assert flush_left(clean) == clean


def test_flush_left_handles_empty():
    assert flush_left("") == ""


# --------------------------------------------------- the actual worst case


def _fake_puzzle():
    p = MagicMock()
    p.name = "Some Puzzle"
    p.url = "https://example.com/puzzle"
    p.google_page_id = "gid123"
    # Read as data since stage 2 (a puzzle with a file of its own gets a
    # Reference link): an unset MagicMock attribute would be truthy.
    p.google_sheet_id = ""
    return p


def test_puzzle_links_field_has_no_leading_whitespace():
    """This field was the worst offender: 4 spaces on the first bullet and 32
    on the rest. It is now one " · "-separated line, Dashboard first."""
    from bot.cogs.puzzles import Puzzles

    cog = object.__new__(Puzzles)
    cog.get_puzzle_sheet = MagicMock(return_value="sheet-id")
    cog._overview_url = MagicMock(return_value="https://example.com/overview")

    hunt = MagicMock(); hunt.google_sheet_id = "hunt-sheet"; hunt.sheet_mode = "tabs"
    embed = discord.Embed()

    with patch("bot.cogs.puzzles.urls.spreadsheet_url", return_value="https://sheet"), \
         patch("bot.cogs.puzzles.urls.normalize_external_url", return_value="https://puz"):
        cog._add_puzzle_links_field(None, embed, _fake_puzzle(), hunt, None)

    assert embed.fields, "field should have been added"
    value = embed.fields[0].value or ""
    lines = [ln for ln in value.splitlines() if ln]
    assert lines, "field should not be empty"
    for ln in lines:
        assert ln == ln.lstrip(), f"leading whitespace survived: {ln!r}"
    # All three links still present - stripping must not have eaten content.
    assert value == ("[Dashboard](https://example.com/overview) · [Puzzle](https://puz) · "
                     "[Google Sheet](https://sheet)")


# ----------------------------------------------------- regression guard


def _flush_left_wrapped_nodes(tree):
    """Every node sitting inside a flush_left(...) call."""
    inside = set()
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "flush_left"):
            for child in ast.walk(node):
                inside.add(id(child))
    return inside


def _literal_text(node):
    """Approximate the rendered text of a Constant or f-string."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(
            v.value for v in node.values
            if isinstance(v, ast.Constant) and isinstance(v.value, str)
        )
    return None


def test_inline_field_values_with_indented_bullets_are_flush_left_wrapped():
    """Fails when a literal with indented bullets is passed *directly* as a
    field ``value=``/``description=`` without flush_left.

    Scoped to inline literals on purpose. A string built up in a variable
    (``puzzle_links += ...``) is flushed once at the point it is used, which no
    static check can see; those paths are covered by the runtime test above
    instead. This guard catches the realistic regression: someone adding a new
    indented bullet block straight into an add_field call.
    """
    tree = ast.parse(COG.read_text())
    wrapped = _flush_left_wrapped_nodes(tree)

    offenders = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        for kw in node.keywords:
            if kw.arg not in ("value", "description"):
                continue
            if id(kw.value) in wrapped:
                continue
            text = _literal_text(kw.value)
            if text and INDENTED_BULLET.search(text):
                offenders.append(getattr(kw.value, "lineno", "?"))

    assert not offenders, (
        "inline field values with indented bullets not wrapped in flush_left, "
        f"at lines: {offenders}"
    )


# ------------------------------------------- sheet mode wording (Task 7)


def _hunt_welcome_info(hunt):
    import asyncio
    from bot.cogs.puzzles import Puzzles

    cog = object.__new__(Puzzles)
    cog._overview_url = MagicMock(return_value="https://example.com/overview")
    # No hunt working sheets: the pin is the one hunt embed these tests read.
    cog.service = MagicMock(get_hunt_sheets=MagicMock(return_value=[]))
    channel = MagicMock()
    sent = {}

    async def send(embed=None, **kw):
        sent["embed"] = embed
    channel.send = send
    asyncio.run(cog.send_initial_hunt_channel_messages(None, channel, hunt=hunt))
    field = next(f for f in sent["embed"].fields if f.name == "Hunt")
    return field.value or ""


def _welcome_hunt(**kw):
    from tests.conftest import make_hunt
    start = kw.pop("start_timestamp", 0)
    h = make_hunt(google_sheet_id="REF", **kw)
    h.name = "H"
    h.url = "https://hunt.example"
    h.start_timestamp = start
    return h


def test_files_hunt_welcome_links_the_reference_sheet_and_no_solved_sheet():
    value = _hunt_welcome_info(_welcome_hunt(solved_sheet_id="", sheet_mode="files"))
    assert "[Reference sheet](https://docs.google.com/spreadsheets/d/REF)" in value
    assert "Google Sheet" not in value
    assert "Solved sheet" not in value


def test_files_hunt_welcome_links_the_drive_folder():
    value = _hunt_welcome_info(_welcome_hunt(sheet_mode="files", drive_folder_id="FOLDER"))
    assert "[Drive folder](https://drive.google.com/drive/folders/FOLDER)" in value


def test_welcome_has_no_drive_folder_line_without_a_folder():
    assert "Drive folder" not in _hunt_welcome_info(_welcome_hunt(sheet_mode="files"))
    assert "Drive folder" not in _hunt_welcome_info(_welcome_hunt(drive_folder_id="X"))


def test_tabs_hunt_welcome_is_unchanged():
    value = _hunt_welcome_info(_welcome_hunt(solved_sheet_id="ARCH"))
    assert "[Google Sheet](https://docs.google.com/spreadsheets/d/REF)" in value
    assert "[Solved sheet](https://docs.google.com/spreadsheets/d/ARCH)" in value
    assert "Reference sheet" not in value


def test_files_puzzle_links_keep_the_puzzles_file_and_add_the_reference_sheet():
    from bot.cogs.puzzles import Puzzles
    from tests.conftest import make_hunt, make_puzzle

    cog = object.__new__(Puzzles)
    cog._overview_url = MagicMock(return_value="https://example.com/overview")
    hunt = make_hunt(google_sheet_id="REF", solved_sheet_id="", sheet_mode="files")
    puzzle = make_puzzle(name="P")
    puzzle.url = "https://example.com/p"
    puzzle.google_sheet_id = "PFILE"
    puzzle.google_page_id = 5
    embed = discord.Embed()
    cog._add_puzzle_links_field(None, embed, puzzle, hunt, None)

    value = embed.fields[0].value or ""
    assert "[Google Sheet](https://docs.google.com/spreadsheets/d/PFILE/edit#gid=5)" in value
    assert "[Reference sheet](https://docs.google.com/spreadsheets/d/REF)" in value
    assert value.count("](") == 4   # Dashboard, Puzzle, its file, the reference sheet
    for ln in (ln for ln in value.splitlines() if ln):
        assert ln == ln.lstrip()



def test_puzzle_links_field_includes_the_voice_channel_link():
    """A puzzle with a voice channel gets a clickable <#id> link in its pin,
    after the sheet links; the plain fake (no int id) gets none (above)."""
    from bot.cogs.puzzles import Puzzles

    cog = object.__new__(Puzzles)
    cog.get_puzzle_sheet = MagicMock(return_value="sheet-id")
    cog._overview_url = MagicMock(return_value="https://example.com/overview")
    hunt = MagicMock(); hunt.google_sheet_id = "hunt-sheet"; hunt.sheet_mode = "tabs"
    puzzle = _fake_puzzle(); puzzle.voice_channel_id = 987
    embed = discord.Embed()
    with patch("bot.cogs.puzzles.urls.spreadsheet_url", return_value="https://sheet"), \
         patch("bot.cogs.puzzles.urls.normalize_external_url", return_value="https://puz"):
        cog._add_puzzle_links_field(None, embed, puzzle, hunt, None)
    links = (embed.fields[0].value or "").split(" · ")
    assert links[-1] == "🔊 <#987>"
    assert links[0].startswith("[Dashboard](")


def test_hunt_welcome_shows_end_time_only_when_set():
    with_end = _hunt_welcome_info(_welcome_hunt(start_timestamp=1767312000, end_timestamp=1767398400))
    times = with_end.splitlines()[0]                             # no leftover indentation
    assert times == ("Starts <t:1767312000:f> (<t:1767312000:R>) · "
                     "Ends <t:1767398400:f> (<t:1767398400:R>)")  # end sits right after start
    assert "Ends" not in _hunt_welcome_info(_welcome_hunt(start_timestamp=1767312000))


# ------------------------------------- every welcome: no indentation artefacts


async def test_no_welcome_field_line_has_leading_whitespace():
    """The four welcomes are now built from flat lines; prove no field value
    or description line in any of them starts with whitespace (the original
    32-column indentation bug)."""
    from tests.test_welcome_embeds import render_all
    for embed in await render_all():
        texts = [embed.description or ""] + [f.value or "" for f in embed.fields]
        for text in texts:
            for ln in text.splitlines():
                assert ln == ln.lstrip(), f"{embed.title}: leading whitespace in {ln!r}"
