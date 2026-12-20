"""Forward guard for the given-answers store rule: a statement that reads or writes
puzzle_answers must say which kind (`given` = 0 own, = 1 given), or be allow-listed.

No database. The scanner is deliberately simple: it parses every .py file under bot/
with ``ast`` and looks at whole string literals (adjacent literals, including
f-string concatenations, are one node). It does not follow SQL built across
variables or by ``+`` at run time, and it only checks that the text mentions
`given`, not that the condition is right. A statement that slips past it is still
caught by the behavioural tests; this only stops the easy mistake of a new
query that forgets the column."""
import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = re.compile(r"\b(?:FROM|JOIN|INTO|UPDATE)\s+puzzle_answers\b", re.IGNORECASE)

# Statements that deliberately read both kinds: (file, distinctive text).
ALLOWED_BOTH_KINDS = [
    # _hydrate_answers: placements attach to own and given answers alike.
    ("bot/store/mysqldb.py", "JOIN puzzle_answers a ON a.id = ap.answer_id"),
]


def _statements():
    for path in sorted((ROOT / "bot").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        inside_fstring = {id(v) for n in ast.walk(tree) if isinstance(n, ast.JoinedStr)
                          for v in n.values}
        for node in ast.walk(tree):
            if id(node) in inside_fstring:
                continue
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                text = node.value
            elif isinstance(node, ast.JoinedStr):
                text = "".join(v.value for v in node.values
                               if isinstance(v, ast.Constant) and isinstance(v.value, str))
            else:
                continue
            if TARGET.search(text):
                yield str(path.relative_to(ROOT)), node.lineno, text


def test_every_puzzle_answers_statement_names_the_given_column():
    seen = list(_statements())
    assert len(seen) >= 8, "the scanner found almost nothing; it is probably broken"
    offenders = [
        f"{rel}:{line}" for rel, line, text in seen
        if "`given`" not in text
        and not any(rel == f and frag in text for f, frag in ALLOWED_BOTH_KINDS)
    ]
    assert not offenders, f"puzzle_answers statements without `given`: {offenders}"


def test_the_allow_list_has_no_stale_entries():
    seen = list(_statements())
    for f, frag in ALLOWED_BOTH_KINDS:
        assert any(rel == f and frag in text for rel, _, text in seen), (f, frag)
