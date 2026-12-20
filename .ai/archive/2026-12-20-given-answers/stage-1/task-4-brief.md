### Task 4: Discord commands

**Files:**
- Modify: `bot/cogs/puzzles.py` (beside `remove_answer`, near line 6022; the help map near line 143)
- Test: `tests/test_given_commands.py` (new; follow `tests/test_answer_commands.py`)

**Interfaces:**
- Consumes: Task 2 (`parse_given`, `duplicates`, `without_duplicates`, `find_given`, the two exceptions), Task 3's seams, `ChoiceView` from `bot/cogs/ui.py`.
- Produces: `add_given`, `edit_given`, `remove_given`, `given` as `commands.hybrid_command`s, each `@with_puzzle_mutex(wait=False)`.

Exact copy:

| Case | Reply |
|---|---|
| Not a puzzle channel | the existing `send_not_puzzle_channel` |
| In a mini's thread (any of the four) | `:x: Given answers go on the main puzzle, not a mini. Run this in the puzzle's channel.` |
| `!add_given` with nothing | ``:x: Usage: `!add_given` then the answers, one per line or separated by commas.`` |
| Added | `Added 45 given answers.` / `Added 1 given answer.` |
| Duplicates found | ``These are already on the list or repeated: `ARIEL`, `BAKER`. Are you sure?`` with buttons **Add all** (`all`), **Add without duplicates** (`skip`), **Cancel** (`cancel`) |
| Cancelled or timed out | `Nothing added.` |
| "Add without duplicates" leaves none | `Nothing added: every one is already on the list.` |
| Item too long | ``:x: `XXXXXXXXXXXXXXXXXXXX…` is longer than 250 characters. Nothing added.`` (first 20 characters) |
| Over the cap | `:x: That is 201 answers; the most in one go is 200. Nothing added.` |
| `!given` with none | ``No given answers. Add them with `!add_given`.`` |
| `!given` | `Given answers (45):` then ``1. `ARIEL` `` per line, split across messages under Discord's 2000-character limit |
| `!remove_given REF` done | ``Removed given answer `ARIEL`.`` |
| `!edit_given REF = NEW` done | ``Changed given answer `ARIEL` to `ARIEL B`.`` |
| Edit would duplicate | ``` `ARIEL B` is already on the list. Are you sure?``` with **Change** (`all`), **Cancel** (`cancel`) |
| Ambiguous reference | ``:x: `ARIEL` matches more than one given answer — give its position instead.`` then the list |
| No match | ``:x: No given answer matches `ZEBRA`.`` then the list |

`!edit_given` takes `REF = NEW` (split on the first `=`); missing either side is a usage line.

- [ ] **Step 1: Write the failing tests**

One test per row of the table, asserting the exact reply text and what the service was asked to do. The ones that carry weight:

```python
async def test_add_given_with_no_duplicates_adds_straight_away():
    await cog.add_given(ctx, text="ariel\nbaker")
    service.add_given_answers.assert_awaited_once_with(hunt, puzzle, ["ARIEL", "BAKER"], by=ctx.author.display_name)
    ctx.send.assert_awaited_with("Added 2 given answers.")

async def test_duplicates_ask_and_add_without_duplicates_drops_them():
    # puzzle.given_answers: ARIEL; paste "ARIEL\nBAKER\nBAKER"; ChoiceView resolves "skip"
    service.add_given_answers.assert_awaited_once_with(hunt, puzzle, ["BAKER"], by=...)

async def test_duplicates_add_all_adds_every_item_typed():
    # same paste; ChoiceView resolves "all"
    service.add_given_answers.assert_awaited_once_with(hunt, puzzle, ["ARIEL", "BAKER", "BAKER"], by=...)

async def test_duplicates_timeout_writes_nothing():
    service.add_given_answers.assert_not_awaited(); ctx.send.assert_awaited_with("Nothing added.")

async def test_all_duplicates_then_skip_says_nothing_added():
    ctx.send.assert_awaited_with("Nothing added: every one is already on the list.")
    service.add_given_answers.assert_not_awaited()

async def test_too_long_item_writes_nothing(): ...
async def test_refused_in_a_minis_thread(): ...
async def test_given_lists_in_position_order(): ...
```

- [ ] **Step 2: Run, expect failures**

Run: `timeout 60 pipenv run python -m pytest tests/test_given_commands.py -q > /tmp/test.log 2>&1`

- [ ] **Step 3: Implement the four commands**

The duplicate question follows the pattern `remove_answer` uses for its reopen question: ask after the lock is released, then take the lock again, reload the puzzle and work out the final list against the list **as it is then** (so two solvers pasting the same list do not both add it unasked). Help text for each command in the docstring style of its neighbours, and a `"given"` entry in the help map near line 143.

- [ ] **Step 4: Run, expect pass**

- [ ] **Step 5: Commit** (`feat(answers): !add_given, !edit_given, !remove_given and !given`)

---

