### Task 4: Discord commands

**Files:**
- Modify: `bot/cogs/puzzles.py` (`feeds` near 2986, `feeds_only` near 3024, `remove_from` near 3060, `_feeds_nothing_cmd` near 3188, `feeders` near 5940, `given` from stage 1)
- Test: `tests/test_given_placement_commands.py` (new; follow `tests/test_placement_commands.py` and `tests/test_given_commands.py`)

**Interfaces:**
- Consumes: Task 2 (`split_mini_and_given`, `find_given_by_text`), Task 3's seams, `matching.is_overfill`, `matching.format_expected`, `ChoiceView`, `after_puzzle_unlock`, `_relock_puzzle(ctx, puzzle_id, with_minis=True)`.

**Behaviour**

- In `feeds`, `feeds_only` and `remove_from`, before any group is resolved: when the puzzle holds given answers and has minis, try `split_mini_and_given([meta_code, *answer.split()], minis, puzzle)` (for a slash invocation: `meta_code` as the whole mini reference and `answer` as the whole answer). A split means the given path; None means today's behaviour, unchanged.
- The given path runs after the command's own lock is released (`after_puzzle_unlock`), under `_relock_puzzle(ctx, puzzle.id, with_minis=True)`, on the reloaded puzzle and the mini re-read by id; if the mini or the given answer has gone meanwhile it replies with the "no longer" line and writes nothing.
- `_feeds_nothing_cmd` with text: an all-digit reference always means one of the puzzle's own answers, as today. Otherwise look for the text among the own answers and among the given answers. Only given: the given path. Only own, or neither: today's behaviour. Both: ask with `ChoiceView` (no lock held), then act.
- `!given` lists where each is placed.
- `!feeders` in a mini's thread whose parent holds given answers handles that mini's expected count (the decorator already holds the mini's lock). In any other channel, and in a mini's thread whose parent holds none, it behaves as today.

Exact copy:

| Case | Reply |
|---|---|
| `!feeds Oxtail ARIEL` | ``:white_check_mark: `ARIEL` is now on Oxtail.`` |
| `!feeds_only Oxtail ARIEL` | ``:white_check_mark: `ARIEL` is now on Oxtail only.`` |
| Already there, nothing changed | ``:information_source: `ARIEL` is already on Oxtail.`` |
| Over-fill after a placement (`is_overfill` true) | the success line, then a new line `⚠ Oxtail now has 10 of an expected 9.` |
| `!remove_from Oxtail ARIEL` | ``:white_check_mark: `ARIEL` is off Oxtail.`` |
| Not on that mini | ``:x: `ARIEL` isn't on Oxtail.`` |
| Mini or answer gone during the wait | `:x: That mini or given answer is no longer there. Nothing changed.` |
| `!feeds_nothing ARIEL` (given) | ``:white_check_mark: Given answer `ARIEL` feeds nothing.`` |
| `!feeds_something ARIEL` (given) | ``:white_check_mark: Given answer `ARIEL` can be placed again.`` |
| Text is both an own and a given answer | ``Is `PLUM` this puzzle's own answer, or the given answer?`` with buttons **Own answer** (`own`), **Given answer** (`given`), **Cancel** (`cancel`); cancel or timeout: `Nothing changed.` |
| `!given` | `Given answers (3):` then ``1. `ARIEL` → Split Pea, Oxtail``, ``2. `BAKER` (feeds nothing)``, ``3. `CAROL` `` (minis in number order) |
| `!feeders` bare, in Oxtail's thread | `Oxtail: 3 given answers placed, expecting 9 — 6 still needed.`; with none expected: `Oxtail: 3 given answers placed, no expected count set.`; exact: `… expecting 3 — all placed.`; over: `… expecting 2 — 1 over.`; a guess shows `9?`; one placed reads `1 given answer placed` |
| `!feeders 9` / `!feeders 9?` | `:white_check_mark: Oxtail now expects 9 given answers.` / `… expects 9? given answers.` |
| `!feeders clear` | `:white_check_mark: Oxtail's expected count is cleared.` |
| `!feeders 0`, `!feeders 201`, not a number | `:x: Give a number from 1 to 200, optionally with a ? for a guess, or clear.` |

- [ ] **Step 1: Write the failing tests**: one per row, asserting the exact reply and the exact service call (which mini, which answer id, `only`), with two minis and two given answers throughout. The ones that carry weight:

```python
async def test_feeds_mini_given_places_on_that_mini():
    await cog.feeds(ctx, "Oxtail", answer="ARIEL")
    service.place_given_answer.assert_awaited_once_with(hunt, fresh_parent, oxtail, ariel.id, only=False)
    service.place_answer.assert_not_awaited(); service.tag_with_edge.assert_not_awaited()

async def test_feeds_with_a_group_code_is_unchanged_when_the_rest_is_not_a_given_answer():
    await cog.feeds(ctx, "TROUND", answer="PLUM")        # falls through to resolve_group_and_answer
    service.place_given_answer.assert_not_awaited()

async def test_feeds_takes_the_parent_and_minis_locks_after_releasing_its_own():
    # the write happens inside _relock_puzzle(ctx, parent.id, with_minis=True), entered after the decorator's lock is released

async def test_feeds_nothing_number_is_always_an_own_answer(): ...
async def test_feeds_nothing_text_in_both_asks_and_never_picks(): ...
async def test_overfill_line_follows_a_placement_past_a_confirmed_count(): ...
async def test_feeders_in_a_minis_thread_whose_parent_has_no_given_answers_is_unchanged(): ...
```

- [ ] **Step 2: Run, expect failures.** `timeout 120 $PY -m pytest tests/test_given_placement_commands.py -q > /tmp/given2-t4.log 2>&1`
- [ ] **Step 3: Implement.** One private helper for "run this given write under the parent-and-minis lock, on fresh objects". Help text for each changed command gains one line with the mini form.
- [ ] **Step 4: Run with `tests/test_placement_commands.py`, `tests/test_given_commands.py`, `tests/test_prompt_outside_lock.py`; expect pass; then the full suite, ruff, basedpyright.**
- [ ] **Step 5: Commit** (`feat(answers): place given answers on minis from Discord; !feeders in a mini's thread`)

---

