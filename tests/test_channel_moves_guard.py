"""No channel is positioned with channel.edit(position=...).

discord.py turns that into a renumbering of every text channel in the server
from the bot's cache, so a channel moved a moment ago goes back to its old
number: channels landed on the wrong side of the solved line (2026-11-23,
2026-12-25, 2026-12-31). category_layout.place_channel and apply_category_order
are the ways to do it.
"""
import ast
from pathlib import Path

BOT = Path(__file__).resolve().parent.parent / "bot"

# Categories, not channels: each just cloned, put below the one it came from.
CATEGORIES = {"new_category", "new_cat", "solved_cat"}


def _positioned_edits(source):
    """The receiver and line of each .edit(position=...) call."""
    for node in ast.walk(ast.parse(source)):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "edit"
                and any(k.arg == "position" for k in node.keywords)):
            yield ast.unparse(node.func.value), node.lineno


def test_the_guard_sees_a_positioned_edit():
    source = "async def f():\n    await ch.edit(category=c, position=3)\n    await ch.edit(name='x')\n"
    assert list(_positioned_edits(source)) == [("ch", 2)]


def test_no_channel_is_moved_with_a_positioned_edit():
    found = [f"{path.relative_to(BOT.parent)}:{line} {receiver}"
             for path in sorted(BOT.rglob("*.py"))
             for receiver, line in _positioned_edits(path.read_text())
             if receiver not in CATEGORIES]
    assert found == []
