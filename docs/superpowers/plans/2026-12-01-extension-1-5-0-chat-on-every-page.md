# Extension 1.5.0: Chat on Every Page Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Once a solver grants a hunt site, every page of a puzzle on it shows that puzzle's chat (a group page shows its meta's chat), wrong matches are fixable in two clicks and logged, and Close solved also closes hand-opened pages of solved puzzles. Ships as Puzzle Chat 1.5.0.

**Architecture:** The server derives a per-hunt key table from stored puzzle URLs (pure code in `bot/core/page_match.py`, served by `GET /api/page-keys`). The extension caches it and matches tab addresses locally (pure `extension/src/lib/pageKeys.js`, same tokeniser pinned by one shared JSON vector file). `refreshTab` gains a granted-site branch: override, then key match, then remembered tab. Corrections go to `POST /api/page-feedback`, which writes the audit log. Close solved refetches the table, then closes matched tabs under its existing safety rules.

**Tech Stack:** MV3 extension (plain ES modules, vitest), Quart + discord.py (pytest, asyncio_mode=auto), React/Mantine frontend (vitest, vite).

**Spec:** `docs/superpowers/specs/2026-12-01-extension-1-5-0-chat-on-every-page-design.md`

## Global Constraints

- Work in a worktree off **local `staging`** (origin is intentionally behind). Bootstrap it from the main checkout `/home/russ/projects/puzzbot`:
  - copy `config.json` and `google_secrets.json` (else conftest dies, pytest exit 4)
  - symlink `.venv`, `frontend/node_modules` and `extension/node_modules`
- Commands. Each is wrapped in `timeout` with output to a file; read the file, never pipe to `tail`:
  - python: `timeout 180 pipenv run python -m pytest <file> -q > /tmp/test.log 2>&1`
  - types: `timeout 300 pipenv run basedpyright bot/ > /tmp/pyright.log 2>&1`, which must report 0 errors
  - lint: `pipenv run ruff check`
  - extension: `cd extension && timeout 120 npx vitest run <file> > /tmp/ext.log 2>&1`
  - frontend: `cd frontend && timeout 300 npm run build > /tmp/fe.log 2>&1`
  - packaging: `cd extension && bash package.sh` and `bash package.sh firefox`. The second runs `web-ext lint`, which must report 0 errors.
- Manifest: no permission changes at all. Only `"version"` becomes `"1.5.0"`. `optional_host_permissions` stays `["https://*/*"]`.
- `frontend/public/extension/versions.json` stays at `"latest": "1.3.0"`.
- No migration, no new table. The correction log goes to `audit_log` through `_audit`, with action `"page_match_feedback"`.
- Tokeniser, one rule on both sides:
  - Input is the URL's path and query, never the host or the fragment.
  - Percent-decode, then Unicode NFKD, then drop non-ASCII, then lowercase.
  - Split on every run of characters outside `[a-z0-9]`, and drop empty tokens.
- Key rules:
  - A key is ≥ 4 characters. Digits are fine.
  - A token in the hunt URL's own **path** is never a key.
  - A hunt yields keys only once **≥ 3 puzzles** have usable URLs. A usable URL is non-blank and its host is one of the hunt's sites.
  - Guessed URLs count.
- Group keys:
  - Only a group **with a target puzzle** gets one.
  - The group needs **≥ 2 members with usable URLs**. Membership is the puzzles tagged into the group, any edge kind (`feeds`, `informs`, `none`, `target`).
  - The token is in every such member's URL, in no puzzle outside the group, and qualifies for exactly one group.
  - A group key shows the **target puzzle's** chat.
- Grant pattern is exactly `https://*.<site>/*`, requested only from a click in the panel or Options, as the click handler's **first** await.
- Precedence on a granted hunt site:
  1. per-page override
  2. key match (puzzle or group)
  3. remembered page tab, when the key match is `none` **or** `ambiguous`
  4. "not a puzzle", plus the "Which puzzle is this page?" offer when the match was ambiguous

  Ungranted sites behave exactly as 1.4.1.
- A dashboard answering `/api/page-keys` with 404 or 405 means no key matching and no error shown. That is 1.4.1 behaviour.
- Run the full python suite once at the end. That run checks route gating: every new route must be in a list in `tests/test_web_route_gating.py`.
- **Inspection-only (no DOM harness):** these `panel.js` / `options.js` behaviours have no test:
  - the grant banner and its Allow / Not now buttons
  - the "Not this puzzle?" link and the "Which puzzle is this page?" line
  - the two-action picker rows
  - Options' "Hunt sites" list

  Every decision they make goes through a pure, tested helper (`pageKeys.js`, `linkPicker.js`). The DOM code only renders the helper's answer. Say so in each task's commit message.

## Review Focus

1. **A hunt below the 3-URL threshold.** Its pages must never key-match, even though words like `showpuzzle` look unique with one or two URLs. The hunt still appears in the table with its `sites`, so the grant banner works. Pinned in Task 1 (`test_no_keys_below_three_usable_urls`) and Task 2 (`test_page_keys_below_threshold_has_sites_no_keys`).
2. **A PDF URL with percent-encoding** (`Flight%20Risks%20(RMPLV).pdf`, or a hand-typed `é` stored server-side against the browser's `%C3%A9`). It must match its puzzle. Pinned by the shared vectors (Tasks 1 and 4) and Task 4's `matches a percent-encoded PDF to its puzzle`.
3. **An override for one URL leaking to another URL in the same tab.** Choosing "Show its chat here" on page X, then navigating the tab to page Y, must show Y's own match. Coming back to X (or `X/`, or `X#frag`) shows the override again. Pinned in Task 6.
4. **A grant revoked mid-session** (browser extension settings or Options → Remove). The next refresh of a tab on that site behaves as 1.4.1: a remembered tab keeps its puzzle, any other tab is "not a puzzle". No stale key match survives. Pinned in Task 7.
5. **Close solved with a stale table.** A puzzle solved since the last table fetch must close; a puzzle the cached table calls solved but the server no longer does must stay. Both prove the refetch. Pinned in Task 9.

## File map

| File | Responsibility | Tasks |
|---|---|---|
| `bot/core/page_match.py` | `url_tokens`, `derive_keys`, `hand_set_urls`, `feedback_detail` (pure) | 1, 3 |
| `bot/web/data.py` | `get_page_key_rows` (two queries) | 2 |
| `bot/web/api.py` | `GET /api/page-keys`, `POST /api/page-feedback`, `_team_labeller` extracted from `page_match_route` | 2, 3 |
| `extension/test/fixtures/url-token-vectors.json` | the shared tokeniser vectors, read by pytest and vitest | 1, 4 |
| `extension/src/lib/pageKeys.js` (new) | tokeniser, matcher, site/grant helpers, precedence, table update, refresh debouncer, Close-solved judge (pure) | 4–9 |
| `extension/src/lib/pageOverrides.js` (new) | per-tab, per-URL overrides | 6 |
| `extension/src/lib/pageTabs.js` | remembered tabs also keep the URL they were opened with | 9 |
| `extension/src/lib/closeSolved.js` | `canClose` granted-site rules and `"keyed"` items | 9 |
| `extension/src/lib/linkPicker.js` | picker actions, feedback body, correction request, page offers | 8 |
| `extension/src/background.js` | table cache, refresh, precedence branch in `refreshTab`, grant tracking, `showHere`/`grantDismiss` port messages, Close solved pass | 5–9 |
| `extension/src/panel.js`, `panel.html` | grant banner, correction links, two-action rows | 7, 8 |
| `extension/src/options.js`, `options.html` | "Hunt sites" list | 7 |

---

### Task 1: Server tokeniser and key derivation (pure)

**Files:**
- Modify: `bot/core/page_match.py` (append after `rank_puzzles`; reuse `host_of`; import `unquote`, `urlsplit` from `urllib.parse` and `normalize_external_url` from `bot.utils.urls`)
- Create: `extension/test/fixtures/url-token-vectors.json`
- Test: `tests/test_page_keys.py`

**Interfaces:**
- Produces:
  - `MIN_KEY_LEN = 4`, `MIN_KEYED_PUZZLES = 3`, `MIN_GROUP_MEMBERS = 2`
  - `url_tokens(url: str, *, with_query: bool = True) -> list[str]`. Tokens in order, duplicates kept. Returns `[]` when `urlsplit(normalize_external_url(url))` raises `ValueError`.
    - Text: `parts.path`, plus `"?" + parts.query` when `with_query` and the query is non-empty.
    - Decode with `unquote(text, errors="replace")`.
    - Normalise with NFKD, then `.encode("ascii", "ignore").decode().lower()`.
    - `re.split(r"[^a-z0-9]+", …)`, dropping empties.
  - `@dataclass(frozen=True) class KeySource: id: int; url: str; group_ids: frozenset[int]`
  - `@dataclass(frozen=True) class PageKeys: puzzles: dict[int, list[str]]; groups: dict[int, list[str]]`. Only ids with at least one key appear, and each list is sorted.
  - `derive_keys(hunt_url: str, sites: frozenset[str], puzzles: list[KeySource], group_targets: dict[int, int | None]) -> PageKeys`. `group_targets` maps a group id to its target puzzle id; `None` or `0` means no target.
  - `hand_set_urls(hunt: dict, rows: Iterable[dict]) -> list[str]`: the `url` of each row (`{name, url}`) that is non-blank and **not** `url_is_guess(...)` for the hunt. It uses the same arguments as `page_match_route`'s inline loop.

- [ ] **Step 1: Write the shared vector file** `extension/test/fixtures/url-token-vectors.json`. It is a JSON array of `{"url", "tokens"}`. The `%` sequences are literal text; JSON `\u` escapes are fine either decoded or not.

| url | tokens |
|---|---|
| `https://www.puzzleboat.com/index.php?f=showPuzzle&id=RMPLV` | `index php f showpuzzle id rmplv` |
| `https://puzzleboat.com/puzzles/pba_flight_risks_rmplv.pdf` | `puzzles pba flight risks rmplv pdf` |
| `https://www.puzzletreks.com/puzzle.uri?code=tvqhjt` | `puzzle uri code tvqhjt` |
| `https://www.puzzletreks.com/pdf/3/tvqhjt.pdf` | `pdf 3 tvqhjt pdf` |
| `https://puzzlehunt.club.cc.cmu.edu/puzzle/31007/view/` | `puzzle 31007 view` |
| `https://hunt.example/files/Flight%20Risks%20(RMPLV).pdf` | `files flight risks rmplv pdf` |
| `https://hunt.example/caf%C3%A9-cr%C3%A8me/` | `cafe creme` |
| `https://hunt.example/café-crème/` (raw, as hand-typed) | `cafe creme` |
| `https://Hunt.Example/A/B?Q=Ü` | `a b q u` |
| `https://hunt.example/ｐ１` (full-width) | `p1` |
| `https://hunt.example/p/%E2%82/x%zz` (truncated UTF-8, stray `%`) | `p x zz` |
| `https://hunt.example/oot/younglink/puzzle-one#frag` | `oot younglink puzzle one` |
| `https://hunt.example/` | (empty) |
| `http://[bad` | (empty) |

No vector uses `..` path segments: the browser resolves them in `tab.url` and `urlsplit` does not. A stored `/a/../b` only adds a key that never matches.

- [ ] **Step 2: Write the failing tests** in `tests/test_page_keys.py`. Use `_ks(id, url, groups=())` to build `KeySource`.

```python
VECTORS = json.loads((Path(__file__).resolve().parents[1] / "extension/test/fixtures/url-token-vectors.json").read_text())

@pytest.mark.parametrize("v", VECTORS, ids=lambda v: v["url"])
def test_url_tokens_shared_vectors(v):
    assert url_tokens(v["url"]) == v["tokens"]

def test_url_tokens_path_only_and_schemeless():
    assert url_tokens("https://h.ex/hunt/2026/?x=abcd", with_query=False) == ["hunt", "2026"]
    assert url_tokens("puzzlepeak.net/Puzzle/Tvqhjt") == ["puzzle", "tvqhjt"]
```

Key derivation tests, with exact expectations:
- `test_puzzle_keys_puzzle_boat`:
  - Hunt `https://puzzleboat.com/index.php`, sites `{"puzzleboat.com"}`.
  - Puzzles 1/2/3 are `https://puzzleboat.com/index.php?f=showPuzzle&id=RMPLV` / `QWERT` / `ZXCVB`.
  - `PageKeys.puzzles == {1: ["rmplv"], 2: ["qwert"], 3: ["zxcvb"]}` and `groups == {}`.
- `test_no_keys_below_three_usable_urls` (Review Focus 1):
  - The same hunt with only puzzles 1 and 2 gives `PageKeys({}, {})`.
  - Adding puzzle 3 at `https://docs.google.com/document/d/ZXCVB` (not a hunt site) still gives `PageKeys({}, {})`.
- `test_digit_keys_cmu`: three `/puzzle/3100N/view/` URLs give `{1: ["31007"], 2: ["31008"], 3: ["31009"]}`.
- `test_hunt_path_tokens_are_never_keys`:
  - Hunt `https://h.ex/hunt/winter/`. Puzzle 1 is `https://h.ex/winter-wonderland`, and two more puzzles have unrelated URLs.
  - Puzzle 1's keys are `["wonderland"]`.
- `test_short_tokens_are_never_keys`: `https://h.ex/p/abc` gets no key.
- `test_token_in_any_other_stored_url_is_not_a_key`: a 4th puzzle stored at `https://elsewhere.ex/rmplv-notes` (an off-site host) removes `rmplv` from puzzle 1.
- `test_group_key_oot`:
  - Hunt `https://oot.ex/`.
  - Puzzles: 1 at `/oot/younglink/forest` (group 10), 2 at `/oot/younglink/water` (10), 3 at `/oot/younglink/meta` (10, the target), 4 at `/oot/adultlink/fire` (11), 5 at `/oot/adultlink/shadow` (11), 6 at `/oot/adultlink/meta` (11, the target).
  - `group_targets={10: 3, 11: 6}`.
  - Expect `groups == {10: ["younglink"], 11: ["adultlink"]}` and `puzzles == {1: ["forest"], 2: ["water"], 4: ["fire"], 5: ["shadow"]}`. `meta` is shared, so puzzles 3 and 6 get no key.
- `test_group_without_target_gets_no_key`: the same data with `{10: None, 11: 0}` gives `groups == {}`.
- `test_group_needs_two_members_with_usable_urls`: group 10 with only puzzle 1 tagged gives no key for 10.
- `test_group_token_in_outside_puzzle_disqualifies`: puzzle 7 at `/oot/younglink/extra`, untagged, gives no key for 10.
- `test_group_key_qualifying_for_two_groups_is_dropped`: groups 10 and 12 with identical member sets {1, 2, 3}, targets 3 and 2, give neither a key.
- `test_hand_set_urls_skips_guesses`:
  - Hunt `{"url": "https://h.ex/", "puzzle_prefix": None, "url_sep": None}`.
  - Rows `[{"name": "Apple Tart", "url": "https://h.ex/puzzle/apple-tart"}, {"name": "B", "url": "https://other.ex/b"}, {"name": "C", "url": ""}]` give `["https://other.ex/b"]`.

- [ ] **Step 3: Run `tests/test_page_keys.py`. Every test fails** (ImportError).

- [ ] **Step 4: Implement** per Interfaces. `derive_keys` algorithm (not determined by the tests alone):

```
hunt_path = set(url_tokens(hunt_url, with_query=False))
usable = {p.id: set(url_tokens(p.url)) for p in puzzles if p.url.strip() and host_of(p.url) in sites}
if len(usable) < MIN_KEYED_PUZZLES: return PageKeys({}, {})
all_toks = {p.id: set(url_tokens(p.url)) for p in puzzles}          # every stored URL, any host
ok = lambda t: len(t) >= MIN_KEY_LEN and t not in hunt_path
puzzle keys: for pid, toks in usable: [t for t in toks if ok(t) and no other id's all_toks contains t]
group candidates: for gid with a truthy target:
    members = ids in usable whose group_ids contain gid; skip if < MIN_GROUP_MEMBERS
    cand = intersection of usable[m] over members, filtered by ok, minus tokens of any puzzle without gid in all_toks
drop any token that is a candidate for more than one group
```

- [ ] **Step 5: Run the file. All pass. Run `ruff check` and `basedpyright bot/`.**

- [ ] **Step 6: Commit** `feat(page-match): pinned URL tokeniser and per-hunt page keys (puzzles and target groups)`

### Task 2: `GET /api/page-keys`

**Files:**
- Modify:
  - `bot/web/data.py`: add `get_page_key_rows` after `get_puzzle_urls_for_hunts`, ~154-166
  - `bot/web/api.py`: extract `_team` from `page_match_route` (~200-214) into a module-level helper, and add the route after `page_match_route`
  - `tests/test_web_route_gating.py`: add `("GET", "/page-keys")` to `UNGATED_REMAINDER`, next to the `/page-match` lines
  - `AGENTS.md`: add the new live-DB file to the "Live-DB tests" list
- Test: `tests/test_page_keys_route.py`, `tests/test_page_key_rows_live_db.py`

**Interfaces:**
- Consumes: Task 1's `url_tokens`, `derive_keys`, `KeySource`, `hand_set_urls`, and `page_match.hunt_sites`.
- Produces:
  - `data.get_page_key_rows(hunts: list[dict]) -> tuple[list[dict], list[dict]]`. `([]`, `[])` for no hunts. It runs two queries over every hunt id.
    - Puzzle rows: `{id, hunt_id, name, url, solved: bool, sheet_url}`. Top-level only (`parent_puzzle_id IS NULL`). `sheet_url` is built as `_puzzle_chat_reply` does: `puzzle_location(_hunt_sheets_view(hunt), SimpleNamespace(...)).url`.
    - Tag rows: `{puzzle_id, group_id, hunt_id, name, target_puzzle_id}`, from `tags JOIN tag_group ON tag_group.id = tags.tag_group_id WHERE tag_group.hunt_id IN (...)`.
  - `_team_labeller(rows: list[dict], guilds_map: dict) -> Callable[[dict], str | None]`. Same rule as today: the guild name, or the gating role's name when two or more `rows` share a `guild_id`. `page_match_route` now calls it; its tests stay green unchanged.
  - `GET /api/page-keys` (`@login_required`, no role gate) returns `{"hunts": [...]}` for every **unarchived, visible** hunt, in `get_all_hunts` order. Each hunt is:

    ```
    {"uid", "name", "team", "sites": sorted list,
     "puzzles": [{"id", "name", "sheet_url", "solved", "keys"}],   # every top-level puzzle, keys [] when none
     "groups":  [{"id", "name", "target_puzzle_id", "keys"}]}      # every tagged group with a truthy target
    ```

    `sites = hunt_sites(h["url"] or "", hand_set_urls(h, that hunt's puzzle rows))`.

- [ ] **Step 1: Write the failing route tests** in `tests/test_page_keys_route.py`.
  - Mirror `tests/test_page_match_route.py`'s `make_env` fixture and `_hunt` helper. Patch `bot.web.api.data.get_page_key_rows` with an `AsyncMock` built from `(puzzles, tags)` lists. `_pz(pid, hunt_id, name, url, solved=False)` adds `"sheet_url": f"sh{pid}"`.
  - `test_page_keys_shape`: one hunt with 3 hand-set URLs on its host.
    - `set(body["hunts"][0]) == {"uid", "name", "team", "sites", "puzzles", "groups"}`.
    - Puzzle entries have exactly `{"id", "name", "sheet_url", "solved", "keys"}` and group entries exactly `{"id", "name", "target_puzzle_id", "keys"}`.
  - `test_page_keys_lists_only_unarchived_visible_hunts`: archived hunt A, visible B and invisible D give `[h["uid"] for h in body["hunts"]] == ["B"]`.
  - `test_page_keys_guessed_urls_count`:
    - Hunt `https://gph.ex/`, prefix `None`. Puzzles "Apple Tart", "Banana Split" and "Cherry Pie" have exactly their guessed URLs (`https://gph.ex/puzzle/apple-tart`, …).
    - `sites == ["gph.ex"]` and the puzzle keys are `[["apple", "tart"], ["banana", "split"], ["cherry"]]`.
  - `test_page_keys_below_threshold_has_sites_no_keys` (Review Focus 1): two puzzles with URLs give `sites == ["puzzleboat.com"]`, and every `keys == []` (and a group's too).
  - `test_page_keys_sites_include_hand_set_hosts`: hunt `https://a.ex/`, one puzzle hand-set at `https://files.ex/x.pdf`, gives `sites == ["a.ex", "files.ex"]`.
  - `test_page_keys_group_with_target_listed`:
    - The OOT data from Task 1, with tags rows including the targets (edge `target`), gives `groups == [{"id": 10, "name": "Young", "target_puzzle_id": 3, "keys": ["younglink"]}, {"id": 11, …, "keys": ["adultlink"]}]`.
    - A group whose `target_puzzle_id` is `None` is absent.
  - `test_page_keys_team_label`: guilds map `{5: {"guild_name": "Alpha", "guild_snowflake": "123"}}` gives `team == "Alpha"`.
- [ ] **Step 2: Write the live-DB test** `tests/test_page_key_rows_live_db.py`, in `tests/test_puzzle_lookup_live_db.py`'s style: its own guild snowflake (`990000000000000062`), its own hunt, and teardown in `finally`.
  - Insert two top-level puzzles with URLs and a mini (`parent_puzzle_id` set), a `tag_group` with `target_puzzle_id` = puzzle 1, and `tags` rows (puzzle 1 `target`, puzzle 2 `feeds`).
  - Assert:
    - the puzzle rows' ids are the two top-level ids (no mini)
    - each row has exactly `{id, hunt_id, name, url, solved, sheet_url}`
    - the tag rows are `{(p1, g), (p2, g)}` with `target_puzzle_id == p1`
- [ ] **Step 3: Run both files. They fail** (404 for the route, `AttributeError` for the data function).
- [ ] **Step 4: Implement** `get_page_key_rows`, `_team_labeller` and the route per Interfaces. The route builds a `KeySource` per puzzle, with `group_ids` from that puzzle's tag rows. Run `derive_keys` once per hunt.
- [ ] **Step 5: Run both new files, `tests/test_page_match_route.py` and `tests/test_web_route_gating.py`. All pass. basedpyright reports 0 errors; ruff is clean.**
- [ ] **Step 6: Commit** `feat(web): GET /api/page-keys serves each visible hunt's sites and page keys`

### Task 3: `POST /api/page-feedback`

**Files:**
- Modify:
  - `bot/core/page_match.py`: add `feedback_detail`
  - `bot/web/api.py`: add the route after `/page-keys`, importing `_audit` locally as `api.py` already does at ~657
  - `tests/test_web_route_gating.py`: add `("POST", "/page-feedback")` to `UNGATED_BY_DECISION`, with the comment "Extension correction log: an audit-only write any logged-in user may make, gated like /page-match. Pinned by tests/test_page_feedback_route.py."
- Test: `tests/test_page_feedback_route.py`, `tests/test_page_keys.py`

**Interfaces:**
- Produces:
  - `FEEDBACK_ACTIONS = frozenset({"show_here", "make_page"})`.
  - `feedback_detail(page_url: str, title: str, matched: dict | None, action: str) -> str`. Compact JSON (`separators=(",", ":")`) of `{"page_url", "title", "matched", "action"}`, at most **255** characters, because `audit_log.detail` is `VARCHAR(255)` (migration 006).
    - `matched` keeps only `kind`, `puzzle_id`, `group_id` and `key`, with `key` cut to 64 characters. A non-dict becomes `None`.
    - If the JSON is over 255, set `title` to `""` first, then shorten `page_url` until it fits.
  - Route body: `{page_url, title?, hunt_uid?, matched?, chosen_puzzle_id, action}`. The route answers 400 with:
    - `{"error": "bad_url"}` unless `page_url` is an http(s) string
    - `{"error": "bad_action"}` unless `action` is in `FEEDBACK_ACTIONS`
    - `{"error": "bad_puzzle"}` unless `chosen_puzzle_id` is an `int` and not a `bool`

    Otherwise it awaits `_audit("page_match_feedback", puzzle_id=chosen_puzzle_id, hunt_uid=<str or None>, detail=feedback_detail(...))` and returns `{"ok": True}`.

- [ ] **Step 1: Write the failing tests.**
  - `tests/test_page_feedback_route.py`, using `make_web_app("api")` and patching `bot.web.auth.session` as the page-match tests do:
    - `test_feedback_writes_audit`: patch `bot.web.actions._audit` with an `AsyncMock`. POST a valid body with `matched={"kind": "ambiguous", "key": None}` and `action="show_here"`. Expect 200 `{"ok": True}`, with `_audit` awaited once with the args `("page_match_feedback",)`, `puzzle_id=12` and `hunt_uid="A"`. `json.loads(detail)` must equal `{"page_url": URL, "title": "T", "matched": {"kind": "ambiguous", "key": None}, "action": "show_here"}`.
    - `test_feedback_rejects_bad_input` (parametrised): `page_url="ftp://x"` gives `bad_url`, `action="delete"` gives `bad_action`, and `chosen_puzzle_id` of `"12"` or `True` gives `bad_puzzle`. Each is a 400 with `_audit` not awaited.
  - In `tests/test_page_keys.py`, `test_feedback_detail_fits_the_column`:
    - A 2,000-character URL and a 500-character title give a result of `len <= 255` that loads as JSON, with `action` and `matched` intact, `title == ""` and `page_url` a prefix of the original.
    - A short input keeps its title.
    - `matched={"kind": "puzzle", "puzzle_id": 3, "junk": "x" * 300}` loses `junk`.
- [ ] **Step 2: Run both files. The new tests fail.**
- [ ] **Step 3: Implement** per Interfaces.
- [ ] **Step 4: Run both files and `tests/test_web_route_gating.py`. All pass. basedpyright reports 0 errors; ruff is clean.**
- [ ] **Step 5: Commit** `feat(web): POST /api/page-feedback logs page-match corrections to the audit log`

### Task 4: Extension tokeniser and matcher (pure)

**Files:**
- Create: `extension/src/lib/pageKeys.js`
- Test: `extension/test/pageKeys.test.js`

**Interfaces:**
- Consumes: `extension/test/fixtures/url-token-vectors.json` (Task 1).
- Produces:
  - `PAGE_KEYS_PATH = "/api/page-keys"`, `PAGE_FEEDBACK_PATH = "/api/page-feedback"`.
  - `urlTokens(url) -> string[]`. `[]` when `new URL(url)` throws.
    - The text is `u.pathname + u.search`.
    - Percent-decoding uses the byte rule below, so malformed input matches Python's `unquote(errors="replace")`.
    - Then `.normalize("NFKD").replace(/[^\x00-\x7f]/g, "").toLowerCase().split(/[^a-z0-9]+/).filter(Boolean)`.

    ```js
    // %XX -> that byte; any other character -> its UTF-8 bytes; then decode non-fatally.
    function pctDecode(s) {
      const bytes = [];
      for (let i = 0; i < s.length; i++) {
        if (s[i] === "%" && /^[0-9a-fA-F]{2}$/.test(s.slice(i + 1, i + 3))) { bytes.push(parseInt(s.slice(i + 1, i + 3), 16)); i += 2; }
        else { const cp = s.codePointAt(i); bytes.push(...new TextEncoder().encode(String.fromCodePoint(cp))); if (cp > 0xffff) i++; }
      }
      return new TextDecoder().decode(new Uint8Array(bytes));
    }
    ```
  - `siteOf(url) -> string`: the lowercase `https:` host without `www.`. `""` for other schemes or an unparseable URL.
  - `normalisePageUrl(url) -> string`: `origin + pathname` with trailing `/` removed, plus `search`, with no fragment. `"https://h.ex/a/?q=1#f"` gives `"https://h.ex/a?q=1"`, and `"https://h.ex/"` gives `"https://h.ex"`. Returns `""` when unparseable.
  - `siteOrigin(site) -> string`: `` `https://*.${site}/*` ``.
  - `isSiteGranted(site, origins) -> boolean`: true when `origins` contains `siteOrigin(site)`, `"https://*/*"`, `"*://*/*"` or `"<all_urls>"`.
  - `matchPage(table, url) -> { kind: "puzzle" | "group" | "ambiguous" | "none", huntUid: string | null, puzzle: object | null, group: object | null, key: string | null }`.
    - `table` is `{ hunts: [...] }` in the route's shape.
    - Spec §2 steps 1–5. A puzzle hit beats a group hit.
    - For `group`, `puzzle` is the hunt's puzzle whose `id === group.target_puzzle_id`. A group whose target is missing from `puzzles` is skipped.
    - For `ambiguous`, `huntUid` is the hits' shared hunt, else `null`.
    - `key` is the first page token that hit.
  - `matchedForLog(match) -> { kind, puzzle_id?, group_id?, key? }`: the server's `matched` shape. It includes only the ids that are present.
  - `huntSiteRows(table, origins) -> Array<{ site, hunts: string[], granted: boolean }>`, sorted by site, one row per site. `hunts` are `huntLabel` strings (import from `./linkPicker.js`).

- [ ] **Step 1: Write the failing tests** in `pageKeys.test.js`:
  - `"agrees with the server on every shared vector"`: read the fixture with `readFileSync(new URL("./fixtures/url-token-vectors.json", import.meta.url))` and check `expect(urlTokens(v.url)).toEqual(v.tokens)` for each vector.
  - `siteOf`: `"https://www.PuzzleBoat.com/x"` gives `"puzzleboat.com"`; `"http://puzzleboat.com/"` gives `""`; `"nonsense"` gives `""`.
  - `normalisePageUrl`: the two examples above; `?q=1` and `?q=2` stay distinct.
  - `siteOrigin("puzzleboat.com") === "https://*.puzzleboat.com/*"`. `isSiteGranted` is:
    - true for that pattern, `"https://*/*"` and `"<all_urls>"`
    - false for `[]`, `["https://*.other.ex/*"]` and `["https://quarantinedecrypters.com/*"]`
  - `matchPage`, against a table of two hunts:
    - `h1`: sites `["puzzleboat.com"]`; puzzle 1 has keys `["rmplv"]` and puzzle 2 has `["qwert"]`.
    - `h2`: sites `["oot.ex"]`; puzzles 3 (target) and 4 have no keys; group 10 has target 3 and keys `["younglink"]`; group 11 has target 99 (missing) and keys `["adultlink"]`.

    Cases:
    - `index.php?f=showPuzzle&id=RMPLV` gives `{kind: "puzzle", huntUid: "h1", puzzle.id: 1, key: "rmplv"}`.
    - `"matches a percent-encoded PDF to its puzzle"` (Review Focus 2): `https://puzzleboat.com/files/Flight%20Risks%20(RMPLV).pdf` gives puzzle 1.
    - A page with both `rmplv` and `qwert` gives `{kind: "ambiguous", huntUid: "h1"}`.
    - `https://oot.ex/oot/younglink/hint.pdf` gives `{kind: "group", group.id: 10, puzzle.id: 3}`.
    - `https://oot.ex/oot/adultlink/x` gives `none` (its target is missing).
    - `https://other.ex/rmplv` gives `none`.
    - `https://puzzleboat.com/index.php` gives `none`.
    - Two hunts sharing a site with one hit each give `{kind: "ambiguous", huntUid: null}`.
  - `matchedForLog`: a puzzle match gives `{kind: "puzzle", puzzle_id: 1, key: "rmplv"}`; none gives `{kind: "none"}`.
  - `huntSiteRows`: two hunts sharing `puzzleboat.com` give one row with both labels. `granted` follows `isSiteGranted`.
- [ ] **Step 2: Run `pageKeys.test.js`. It fails** (module missing).
- [ ] **Step 3: Implement** per Interfaces.
- [ ] **Step 4: Run `pageKeys.test.js`. All pass, including every shared vector.**
- [ ] **Step 5: Commit** `feat(extension): page-key tokeniser and matcher, pinned to the server by shared vectors`

### Task 5: Key-table cache and refresh in the background

**Files:**
- Modify:
  - `extension/src/lib/pageKeys.js`
  - `extension/src/background.js`:
    - `ready` ~78-92
    - `setSocket` ~1316
    - `ws.onmessage` ~1378-1388
    - `resetDashboardState` ~1437-1465
    - `switchOrigin` ~1467
    - the `permissions.onAdded` listeners ~566 and ~1429
- Test: `extension/test/pageKeys.test.js`, `extension/test/backgroundFold.test.js`

**Interfaces:**
- Consumes: Task 4's `PAGE_KEYS_PATH`.
- Produces:
  - `keyTableUpdate(res, previous) -> { hunts: [] }`. Keep it pure:
    - `{ hunts }` when `Array.isArray(res?.hunts)`
    - `{ hunts: [] }` when `res?.status` is 404 or 405, an older dashboard (spec §4)
    - `previous` for `authRequired`, any other error, or a malformed body
  - `createKeyRefresher({ delayMs = 5000, has, refresh }) -> { changed(uid), cancel() }`. `changed(uid)` does nothing unless `has(uid)`. Any burst of changes collapses to one `refresh()` call, `delayMs` after the last change.
  - background.js state: `let keyTable = { origin: null, hunts: [] }`, stored in session storage as `pageKeyTable`.
  - `async function loadKeyTable() -> boolean`:
    - Fetch only when the dashboard origin's permission is granted (the same `chrome.permissions.contains` check as `doConnect`).
    - Drop the answer when `getOrigin()` changed while it was awaited.
    - Store `keyTableUpdate(res, keyTable)` with `origin`.
    - Return `true` only when this call stored a response-derived table (a `hunts` array or a 404/405).
  - Triggers:
    - `ready`: restore `pageKeyTable`, discarding it when its `origin` is not the current one, then call `loadKeyTable()` without awaiting.
    - `setSocket(true)`.
    - `permissions.onAdded`: wired in Task 7.
    - `switchOrigin`: `resetDashboardState` sets `keyTable = { origin: null, hunts: [] }` before anything else, then `loadKeyTable()`.
    - `ws.onmessage` `"board"`: `keyRefresher.changed(ev.uid)`, next to `boardChanged`. `boardChanged` returns early for unwanted hunts, so the two must stay separate calls.

- [ ] **Step 1: Extend the harness in `backgroundFold.test.js`** (shared by Tasks 5–9). Add each of these to `fakeChrome()` or the test file:
  - `fake.permit(origins)` installs `fake.chrome.permissions`. Call it before `start()`:
    - `getAll` resolves `{ origins: [...current], permissions: [] }`
    - `contains({ origins })` is true iff every requested origin is in the current list
    - `request` and `remove` edit the list and fire the matching event
    - `onAdded` and `onRemoved` are `event()`

    Tests that never call `permit` keep today's `auto()` stub, so their behaviour is unchanged.
  - `tabs.query`: when `q.url` contains `"://*."`, match it as a pattern. `https://*.<site>/*` matches `https://<site>/…` and `https://<anything>.<site>/…`. Keep the existing prefix rule otherwise.
  - `tabs.create(props)`:
    - A new id, `windowId: props.windowId ?? 1`, `url: props.url ?? ""`.
    - Activate it when `props.active`.
    - Fire `onCreated`, then `onUpdated` loading/complete when it has a URL.
    - Return a copy.
  - `fakeFetch`:
    - `/api/page-keys` answers `json(200, keyTableBody)` when the test sets the module-level `keyTableBody`, else 404. Every call is counted in `keyFetches`.
    - by-sheet answers `P1SS`/`P2SS`/`P3SS` with puzzles 1/2/3 (`name: "P1"` etc., `channel_id: "21"`/`"22"`/`"23"`, `hunt_uid: "h1"`). `solved` comes from a mutable `solvedIds` set.
  - `connectPanel(windowId = 1)`: fires `onConnect` with a fake port, posts `{type: "get", windowId}`, and returns `sent` (every posted message). `lastPuzzle(sent)` returns the last `type: "puzzle"` message.
  - `TABLE`:
    - one hunt `h1`, sites `["puzzleboat.com"]`
    - puzzles 1/2/3 with keys `rmplv` / `qwert` / `[]`, `sheet_url: sheet("P1SS", 0)` etc., all `solved: false`
    - group 10 with target 3 and keys `["younglink"]`
- [ ] **Step 2: Write the failing tests.**
  - `pageKeys.test.js`:
    - `keyTableUpdate`:
      - `{hunts: [x]}` gives `{hunts: [x]}`
      - `{error: "not_found", status: 404}` and `{status: 405}` give `{hunts: []}`
      - `{authRequired: true}`, `{status: 500, error: "x"}` and `{}` return `previous`, by identity
    - `createKeyRefresher` with `vi.useFakeTimers()`:
      - `changed("h1")` twice within 4 s, then 5 s later: `refresh` called once
      - `changed("zz")` where `has` is false: never called
  - `backgroundFold.test.js`, in a new `describe("background: page keys")`:
    - `"fetches the key table at start when the dashboard is granted"`: `fake.permit([ORIGIN + "/*"])` and `keyTableBody = TABLE`. After `start()`, `session.data.pageKeyTable` has `origin === ORIGIN` and `hunts[0].uid === "h1"`.
    - `"does not fetch without access to the dashboard"`: no `permit`, so `keyFetches === 0`.
    - `"an older dashboard (404) leaves an empty table and no error"`: `permit` with `keyTableBody` unset gives `pageKeyTable.hunts` equal to `[]`.
    - `"a restored table from another dashboard is discarded"`: seed `session.data.pageKeyTable = { origin: "https://old.example", hunts: TABLE.hunts }`. Serve 404. After start, `hunts` is `[]`.
- [ ] **Step 3: Run both files. The new tests fail.**
- [ ] **Step 4: Implement** per Interfaces.
- [ ] **Step 5: Run both files, then the whole extension suite. All pass, and the skipped count is unchanged.**
- [ ] **Step 6: Commit** `feat(extension): cache the page-key table per dashboard and refresh it on board events`

### Task 6: `refreshTab` precedence and per-page overrides

**Files:**
- Create: `extension/src/lib/pageOverrides.js`
- Modify:
  - `extension/src/lib/pageKeys.js`
  - `extension/src/background.js`:
    - `refreshTab` ~699-738
    - `snapshot` ~690
    - `persist` ~107
    - `ready`
    - the `onRemoved` / `onReplaced` listeners ~897-914
    - the port handler ~927-950
    - `resetDashboardState`
- Test: `extension/test/pageOverrides.test.js`, `extension/test/pageKeys.test.js`, `extension/test/backgroundFold.test.js`

**Interfaces:**
- Consumes: `matchPage`, `matchedForLog`, `siteOf`, `isSiteGranted`, `normalisePageUrl` (Task 4), and `keyTable` (Task 5).
- Produces:
  - `pageOverrides.js`: `createPageOverrides(initial = [])`, with these methods:
    - `set(tabId, url, target)`
    - `get(tabId, url) -> target | null`
    - `dropTab(tabId)`
    - `replace(oldId, newId) -> boolean`
    - `entries()`, round-trippable like `pageTabs`

    Keys are `tabId` plus `normalisePageUrl(url)`. `target` is `{ huntUid, puzzleId, sheetUrl }`.
  - `pageKeys.js`:
    - `grantedHuntSite(table, url, origins) -> string | null`: `siteOf(url)` when it is in some hunt's `sites` and `isSiteGranted`, else `null`.
    - `resolvePage({ override, match, remembered }) -> { source: "override" | "key" | "remembered" | "none", target: { huntUid, puzzleId, sheetUrl } | null, offerPicker: boolean }`, following the Global Constraints order:
      - `key` takes `match.puzzle` (for a group, its target puzzle).
      - `remembered` applies only for `match.kind` `none` or `ambiguous`, with `target: null` (the caller uses the remembered sheet).
      - `offerPicker` is true only for `source: "none"` with `match.kind === "ambiguous"`.
  - background.js:
    - State: `let overrides = createPageOverrides()`, persisted as `pageOverrideEntries`. Also `const pageMatches = new Map()`, holding tabId to the snapshot's `pageMatch`.
    - `grantedOrigins`: an array refreshed from `chrome.permissions.getAll()` in `ready`. Task 7 keeps it current.
  - `refreshTab`:
    - Sheet and board URLs keep today's path.
    - Otherwise, if `grantedHuntSite(keyTable, tab.url, grantedOrigins)` is non-null and the URL's origin is not the dashboard's, apply `resolvePage`:
      - `override` / `key` → `lookupTarget(tabId, target, windowId)`
      - `remembered` → today's `lookup(tabId, remembered, windowId, true)`
      - `none` → today's clear-the-entry branch
    - Then set `pageMatches` to `{ source, url: tab.url, title: tab.title ?? "", huntUid, matched: matchedForLog(match), offerPicker }`.
    - On any other URL, `pageMatches.delete(tabId)` and today's path runs unchanged.
  - `lookupTarget(tabId, { puzzleId, sheetUrl }, windowId)`:
    - `lookup(tabId, parseSheetUrl(sheetUrl), windowId, true)` when the sheet URL parses.
    - Otherwise a by-id lookup on `puzzleChatPath(puzzleId)`, in the same shape as `lookupDrawer`. Its entry is `{ ...res.puzzle, bridge_enabled, page: true, keyed: puzzleId, windowId }`, and it is cache-valid while `entry.keyed === puzzleId`.
  - `snapshot(tabId)` adds `pageMatch: pageMatches.get(tabId) ?? null` and `grantSite: null` (Task 7 fills it in).
  - Port message `{ type: "showHere", tabId, url, target }`:
    - Ignore it unless `normalisePageUrl((await chrome.tabs.get(tabId)).url) === normalisePageUrl(url)`.
    - Then `overrides.set(tabId, url, target)`, `persist()` and `refreshTab(tab)`.
  - `onRemoved` calls `overrides.dropTab` and `pageMatches.delete`. `onReplaced` calls `overrides.replace`. `resetDashboardState` resets `overrides` and clears `pageMatches`.

- [ ] **Step 1: Write the failing unit tests.**
  - `pageOverrides.test.js`:
    - set then get the same URL; `X/` and `X#frag` find X's override.
    - `"an override for one URL is not returned for another URL in the same tab"`: get Y gives `null`.
    - another tab gives `null`.
    - `dropTab`, `replace`, and an `entries()` round trip.
  - `pageKeys.test.js`, `resolvePage` as a table. Variables: `ov = override`, `P = {kind: "puzzle", puzzle: p1}`, `A = {kind: "ambiguous"}`, `N = {kind: "none"}`, `G = {kind: "group", puzzle: p3}`, `rem = remembered`.

    | inputs | expected |
    |---|---|
    | `ov + P + rem` | `override` |
    | `P + rem` | `key`, target puzzle 1 |
    | `G + rem` | `key`, target 3 |
    | `A + rem` | `remembered`, `offerPicker: false` |
    | `N + rem` | `remembered` |
    | `A` alone | `none`, `offerPicker: true` |
    | `N` alone | `none`, `offerPicker: false` |

  - `grantedHuntSite`: granted and in the table gives the site; granted but in no hunt gives `null`; in the table but ungranted gives `null`.
- [ ] **Step 2: Write the failing harness tests** in `describe("background: chat on a granted hunt site")`.

  Every test calls `fake.permit([ORIGIN + "/*", "https://*.puzzleboat.com/*"])` unless stated, sets `keyTableBody = TABLE`, opens the tab with `{ active: true }`, then uses `connectPanel()` and `lastPuzzle`. `PB(id)` is `https://puzzleboat.com/index.php?f=showPuzzle&id=${id}`.
  - `"shows the key-matched puzzle's chat"`: `PB("RMPLV")` gives `puzzle.id === 1` and `pageMatch.source === "key"`.
  - `"a group page shows its target puzzle's chat"`: `https://puzzleboat.com/oot/younglink/hint` gives `puzzle.id === 3`.
  - `"in a remembered tab, navigating from A's page to B's shows B"`: seed `pageTabEntries` with the tab against `P1SS`, then `fake.navigate(tab, PB("QWERT"))`. The result is `puzzle.id === 2`.
  - `"an ambiguous page falls back to the remembered puzzle"`: a page with both keys in a tab remembered against `P1SS` gives `puzzle.id === 1` and `offerPicker === false`.
  - `"an ambiguous page with no remembered tab offers the picker"`: `puzzle === null`, `state === "not_puzzle"` and `pageMatch.offerPicker === true`.
  - `"an override for one URL does not leak to another URL in the same tab"` (Review Focus 3):
    1. On `PB("RMPLV")`, post `{type: "showHere", windowId: 1, tabId, url: PB("RMPLV"), target: {huntUid: "h1", puzzleId: 3, sheetUrl: sheet("P3SS", 0)}}`. The panel shows id 3 with `source === "override"`.
    2. Navigate to `PB("QWERT")`. It shows id 2 (not 3), with `source === "key"`.
    3. Navigate to `PB("RMPLV") + "#top"`. It shows id 3 by override again.
    4. Then navigate to `PB("ZXCVB")`, which has no key and no remembered tab: `puzzle === null`.
  - `"overrides are dropped when the tab closes"`: after `showHere`, remove the tab. `session.data.pageOverrideEntries` has no entry for it.
  - `"an ungranted site behaves as 1.4.1"`: `permit([ORIGIN + "/*"])` only.
    - `PB("RMPLV")` in a plain tab gives `puzzle === null` and `pageMatch === null`.
    - The same URL in a tab remembered against `P2SS` gives id 2.
  - `"an older dashboard (404) means no key matching and no error"`: granted, `keyTableBody` unset. `PB("RMPLV")` gives `state === "not_puzzle"` and `puzzle === null`.
- [ ] **Step 3: Run the three files. The new tests fail.**
- [ ] **Step 4: Implement** per Interfaces.
- [ ] **Step 5: Run the three files, then the whole extension suite. All pass, and the skipped count is unchanged** (the fold, relink and queued-link tests included).
- [ ] **Step 6: Commit** `feat(extension): on granted hunt sites the panel shows the page's own puzzle (override, key, remembered tab)`

### Task 7: The site grant (panel banner, press, Options "Hunt sites")

**Files:**
- Modify:
  - `extension/src/lib/pageKeys.js`
  - `extension/src/background.js`:
    - the `permissions.onAdded`/`onRemoved` listeners ~566-573
    - `snapshot`
    - `handleLinkPress` ~1109-1140
    - the port handler
    - `persist` / `ready`
  - `extension/src/panel.js` and `panel.html`: a `<div id="grant" hidden>` before `#picker`
  - `extension/src/options.js` and `options.html`: a "Hunt sites" `<section id="sites">` after the notifications paragraph
- Test: `extension/test/pageKeys.test.js`, `extension/test/backgroundFold.test.js`

**Interfaces:**
- Consumes: `siteOrigin`, `isSiteGranted`, `huntSiteRows`, `loadKeyTable`, `grantedOrigins`.
- Produces:
  - `grantOfferFor(table, url, origins, dismissed: Set<string>) -> string | null`: `siteOf(url)` when it is in some hunt's `sites`, not granted and not dismissed. Otherwise `null`.
  - `pressContext(table, url, origins, dismissed) -> { granted: boolean, matched: object | null, grantSite: string | null }`. `granted` is `grantedHuntSite(...) !== null`. `matched` is `matchedForLog(matchPage(table, url))` when granted, else `null`.
  - background.js:
    - `dismissedSites`, a `Set` persisted as `dismissedSites` and kept across an origin switch.
    - `snapshot` sets `grantSite = grantOfferFor(keyTable, tab.url, grantedOrigins, dismissedSites)` only for a **remembered page tab** (`pageTabs.get(tabId)`), which covers the `openPage` moment. Otherwise it is `null`. `snapshot` gains a `tab` argument for this; `refreshTab` passes its `tab`.
    - `handleLinkPress` sends `{ type: "link", ...req, ...pressContext(keyTable, url, grantedOrigins, dismissedSites) }`, and queues the same merged object in `linkRequests`.
    - Port message `{ type: "grantDismiss", site }`: add the site to `dismissedSites`, `persist()`, then refresh the window's active tab.
    - `permissions.onAdded` / `onRemoved`:
      1. re-read `grantedOrigins`
      2. on `onAdded` only, `await loadKeyTable()`
      3. `refreshTab` the active tab of each window that has a connected port
  - Panel (inspection-only):
    - A `grantSite` on a `puzzle` or `link` message shows "Show chat on every <site> page? [Allow] [Not now]".
    - Allow calls `chrome.permissions.request({ origins: [siteOrigin(site)] })` as its **first** await, then hides the banner. The background's `onAdded` does the rest.
    - Not now posts `grantDismiss` and hides the banner.
  - Options (inspection-only):
    - On load, `apiGet(PAGE_KEYS_PATH)`. With `hunts`, render `huntSiteRows(res, (await chrome.permissions.getAll()).origins)`: one row per site with its hunt labels and an Allow or Remove button (`permissions.request` / `permissions.remove` with `siteOrigin(site)` as the first await).
    - A 404/405 shows "This dashboard doesn't list hunt sites yet." Not logged in shows "Log in to the dashboard to see its hunt sites."
    - Re-render on `permissions.onAdded` / `onRemoved`.

- [ ] **Step 1: Write the failing tests.**
  - `pageKeys.test.js`:
    - `grantOfferFor` gives the site when it is ungranted, `null` when granted, `null` when dismissed, and `null` for a non-hunt site.
    - `pressContext` on a granted key page gives `{granted: true, matched: {kind: "puzzle", puzzle_id: 1, key: "rmplv"}, grantSite: null}`. On an ungranted hunt site it gives `{granted: false, matched: null, grantSite: "puzzleboat.com"}`.
  - `backgroundFold.test.js`, in `describe("background: asking for a hunt site")`, with `fake.permit([ORIGIN + "/*"])` and `keyTableBody = TABLE`:
    - `"opening a puzzle page on an ungranted hunt site offers the grant"`:
      - Connect a panel.
      - Fire `chrome.runtime.onMessage` with `{action: "openPage", payload: {sheetUrl: sheet("P1SS", 0), puzzleUrl: PB("RMPLV")}}` and sender `{id: "ext", url: ORIGIN + "/hunts/h1", tab: {id: 1, windowId: 1, index: 0}}`.
      - The last snapshot for the created tab has `grantSite === "puzzleboat.com"`.
      - After posting `{type: "grantDismiss", windowId: 1, site: "puzzleboat.com"}`, the next snapshot has `grantSite === null`.
    - `"a press on an ungranted hunt site carries the grant offer"`: reuse `pressThenConnect`'s pattern. The `link` message has `grantSite === "puzzleboat.com"` and `granted === false`.
    - `"granting refreshes the table and the panel"`: on a plain `PB("RMPLV")` tab, `puzzle === null`. Then `fake.chrome.permissions.request({origins: ["https://*.puzzleboat.com/*"]})`, which fires `onAdded`. `keyFetches` grows by 1 and the panel shows id 1.
    - `"a grant revoked mid-session falls back to 1.4.1 behaviour"` (Review Focus 4):
      - Granted, a plain tab on `PB("RMPLV")` shows id 1, and a second tab remembered against `P2SS` on `PB("RMPLV")` shows id 2.
      - `fake.chrome.permissions.remove({origins: ["https://*.puzzleboat.com/*"]})`.
      - Activating the plain tab gives `puzzle === null` with `pageMatch === null`. Activating the remembered tab gives id 2.
- [ ] **Step 2: Run both files. The new tests fail.**
- [ ] **Step 3: Implement** the background and pure helpers per Interfaces, then the panel banner and the Options section.
- [ ] **Step 4: Run both files, then the whole extension suite. All pass.**
- [ ] **Step 5: Manual check, to hand over to the user, who is on stetson (record it in the commit body as inspection-only):**
  - The Options page lists the active hunts' sites.
  - Allow brings up the browser prompt.
  - Remove revokes the site.
  - The panel banner's Allow works from the click.
- [ ] **Step 6: Commit** `feat(extension): ask for a hunt site's access from the panel or Options (openPage, press, Hunt sites)`

### Task 8: "Not this puzzle?", two picker actions, and the feedback log

**Files:**
- Modify:
  - `extension/src/lib/linkPicker.js`
  - `extension/src/panel.js`:
    - `setState` ~233: the links under the head
    - `renderPuzzleList` ~541: two-action rows
    - `doLink` ~625: log after success
    - `onLink` ~651
- Test: `extension/test/linkPicker.test.js`

**Interfaces:**
- Consumes:
  - Task 6's snapshot `pageMatch`, the `showHere` port message and override targets.
  - Task 7's `granted`/`matched` on link requests.
  - Task 3's route.
- Produces (`linkPicker.js`):
  - `pageOffers(snap) -> { notThis: boolean, whichPuzzle: boolean }`. `notThis` is true when `snap.pageMatch?.source` is `"key"` or `"override"` **and** `snap.puzzle` is set. `whichPuzzle` is `!!snap.pageMatch?.offerPicker`.
  - `correctionRequest(snap, windowId) -> req | null`. It is `null` without `snap.pageMatch`, else:

    ```
    { kind: "correct", tabId: snap.tabId, windowId, url: pm.url, title: pm.title,
      linkUrl: null, hintUid: pm.huntUid, granted: true, matched: pm.matched }
    ```
  - `pickerActions(req) -> string[]`: `["show_here", "make_page"]` when `req?.granted`, else `["make_page"]`.
  - `shouldLogFeedback(req) -> boolean`: `!!req?.granted && (req.kind === "correct" || ["none", "ambiguous"].includes(req.matched?.kind))`.
  - `feedbackBody({ req, huntUid, puzzleId, action }) -> { page_url: req.linkUrl ?? req.url, title: req.title ?? "", hunt_uid: huntUid ?? null, matched: req.matched ?? null, chosen_puzzle_id: puzzleId, action }`.
- Panel behaviour (inspection-only):
  - Under the head, "Not this puzzle?" appears when `pageOffers(...).notThis`. The notice line "Which puzzle is this page?" appears when `whichPuzzle`. Each calls `onLink(correctionRequest(lastSnap, windowId))`; keep the last `puzzle` message as `lastSnap`.
  - Rows show one button per `pickerActions(linkReq)` entry:
    - "Show its chat here" (primary) posts `{type: "showHere", tabId: req.tabId, url: req.url, target: {huntUid: view.hunt.uid, puzzleId: p.id, sheetUrl: p.sheet_url ?? null}}` and closes the picker.
    - "Make this its page" is today's `pickPuzzle(p)`. Its confirm rows are unchanged.
  - When `shouldLogFeedback(req)`, `apiSend(PAGE_FEEDBACK_PATH, "POST", feedbackBody(...))`, unawaited. It runs after `showHere` is posted, or after `doLink` returns without error.

- [ ] **Step 1: Write the failing tests** in `linkPicker.test.js`:
  - `pageOffers`:
    - A key snapshot with a puzzle gives `{notThis: true, whichPuzzle: false}`.
    - Remembered, or no pageMatch, gives `{notThis: false, …}`.
    - `offerPicker: true` gives `whichPuzzle: true`.
  - `correctionRequest`: it copies `url`, `title`, `huntUid` into `hintUid`, and `matched`, with `kind: "correct"` and `granted: true`. It returns `null` without a pageMatch.
  - `pickerActions`: granted gives two actions; ungranted or `null` gives `["make_page"]`.
  - `shouldLogFeedback`:
    - true for `correct`
    - true for granted with matched `none` or `ambiguous`
    - false for granted with matched `puzzle` (a press on a page that already matched, with no correction)
    - false when ungranted
  - `feedbackBody`: `linkUrl` wins over `url`; missing values become `""` / `null`.
- [ ] **Step 2: Run `linkPicker.test.js`. The new tests fail.**
- [ ] **Step 3: Implement** the helpers, then the panel wiring.
- [ ] **Step 4: Run the whole extension suite. All pass.**
- [ ] **Step 5: Commit** `feat(extension): fix a page match in two clicks (show here / make this its page) and log corrections`

### Task 9: Close solved on granted sites

**Files:**
- Modify:
  - `extension/src/lib/pageTabs.js`: keep `url`
  - `extension/src/lib/closeSolved.js` (`canClose`)
  - `extension/src/lib/pageKeys.js`
  - `extension/src/background.js`:
    - `openTabs` `onPageTab` ~975-1010
    - `openPuzzle` ~1049
    - `openPage` ~1083
    - `linkedPage` ~1159
    - `closeSolved` ~1192-1263
  - `extension/src/panel.js` `doLink`: the `linked` post adds `pageUrl: req.url`
- Test: `extension/test/pageTabs.test.js`, `extension/test/closeSolved.test.js`, `extension/test/pageKeys.test.js`, `extension/test/backgroundFold.test.js`

**Interfaces:**
- Consumes: `keyTable`, `loadKeyTable() -> boolean`, `overrides`, `grantedOrigins`, `matchPage`, `siteOrigin`, `normalisePageUrl`.
- Produces:
  - `pageTabs`:
    - `add(tabId, { spreadsheetId, gid }, url = null)`.
    - `get` returns `{ spreadsheetId, gid, url }`. `entries()` and `createPageTabs(initial)` carry `url`, which is `null` for 1.4.x entries.
    - Callers pass the URL the tab was opened with:
      - `openPage`: `puzzleUrl`
      - `openPuzzle`: `urls[1]`, through `onPageTab(id, url)`
      - `linkedPage`: `msg.openUrl` for the created tab, `msg.pageUrl ?? null` for `tabId`
  - `judgeTab(tab, { table, origins, override }) -> null | { puzzleId: number | null }`, in `pageKeys.js`:
    - `null` when `grantedHuntSite(table, tab.url, origins)` is `null`.
    - Else `{ puzzleId: override?.puzzleId ?? (m.kind === "puzzle" ? m.puzzle.id : null) }`, where `m = matchPage(table, tab.url)`. A group, ambiguous or none gives `null`.
  - `canClose(item, tab, isBoardUrl = () => false, judge = () => null)`:
    - `"page"` (remembered), not loading and no `pendingUrl`:
      - When `g = tab.url ? judge(tab) : null` is non-null: close iff `item.openedUrl` and `normalisePageUrl(tab.url) === normalisePageUrl(item.openedUrl)`, **or** `g.puzzleId === item.puzzleId`.
      - Otherwise use today's rule.
    - New `"keyed"` item `{ kind: "keyed", tabId, puzzleId }`: close iff the tab exists, is not loading, has no `pendingUrl`, its URL is neither a sheet nor a board, and `judge(tab)?.puzzleId === item.puzzleId`.
    - `"sheet"` is unchanged.
  - `closeSolved` adds, **before** the existing lookups:
    1. `const fresh = await loadKeyTable()` (one request).
    2. Set `table = fresh ? keyTable : { hunts: [] }` and `judgeTable = fresh ? keyTable : keyTable with every puzzle's keys emptied and groups dropped`. With a failed refetch, granted-site remembered tabs close only on their exact URL, and no keyed tab closes.
    3. When `fresh`, for each site of `table` that `isSiteGranted`, run `chrome.tabs.query({ url: siteOrigin(site) })`. A tab that is not in `pageTabs`, whose `judge` names a puzzle the fresh table marks `solved`, becomes a `"keyed"` item.
    4. Page items gain `puzzleId: res.puzzle.id` and `openedUrl: pageTabs.get(tabId)?.url ?? null`.
    5. Every `canClose` call passes `judge = (t) => judgeTab(t, { table: judgeTable, origins: grantedOrigins, override: overrides.get(t.id, t.url ?? "") })`.

    Window planning, blank-tab and final-check code is unchanged.

- [ ] **Step 1: Write the failing unit tests.**
  - `pageTabs.test.js`: `add(7, {...}, "https://h.ex/p")` round-trips `url` through `entries`; an entry restored without `url` gives `url: null`.
  - `pageKeys.test.js`, `judgeTab`:
    - ungranted gives `null`
    - a key puzzle gives `{puzzleId: 1}`
    - a group page gives `{puzzleId: null}`
    - an override for 2 on a key-1 page gives `{puzzleId: 2}`
  - `closeSolved.test.js`. Existing tests stay unchanged: the default `judge` returns `null`, so today's rule holds. Add:
    - `"a remembered page on a granted site closes on its opened URL or its own key, and stays elsewhere"`. The item is `{kind: "page", tabId: 5, spreadsheetId: "A", puzzleId: 1, openedUrl: "https://h.ex/p1/"}`:
      - URL `https://h.ex/p1` with judge `{puzzleId: null}` → true
      - URL `https://h.ex/other` with judge `{puzzleId: 1}` → true
      - judge `{puzzleId: 2}` → false
      - judge `{puzzleId: null}` on another URL → false
      - `openedUrl: null` with judge `{puzzleId: null}` → false
    - `"a keyed tab closes only while it still matches its solved puzzle"`:
      - judge `{puzzleId: 1}` → true
      - `{puzzleId: 2}`, `null`, loading, `pendingUrl`, a sheet URL and a board URL → false
- [ ] **Step 2: Write the failing harness tests** in `describe("background: Close solved on granted sites")`. Use `fake.permit([ORIGIN + "/*", "https://*.puzzleboat.com/*"])` and `TABLE`. `closeSolvedClick()` fires `runtime.onMessage` with `{action: "closeSolved", payload: {}}` and the dashboard sender from Task 7, then settles. Every scenario keeps one unrelated `https://example.com/` tab in the window.
  - `"closes a hand-opened page of a solved puzzle"`: open `PB("RMPLV")` by hand. Set `keyTableBody` to TABLE with puzzle 1 `solved: true`. After the click, the tab is gone.
  - `"keeps group, ambiguous and unmatched pages"`: with puzzles 1 and 3 solved, open three tabs: a group page (target 3), a page with both keys, and `PB("ZZZZZ")`. All three stay.
  - `"refetches first: a stale table never decides"` (Review Focus 5), two cases:
    - Start with TABLE, all unsolved, cached. Set `keyTableBody` with puzzle 1 solved, and deliver no board event. Close solved closes the `PB("RMPLV")` tab.
    - Start with a table whose puzzle 2 is `solved: true`, cached. Set `keyTableBody` with puzzle 2 unsolved. The `PB("QWERT")` tab stays.

    Both assert that `keyFetches` grew by exactly 1 during the click.
  - `"a remembered tab that moved to another puzzle's page stays open"`: open through `openPage` for `P1SS` / `PB("RMPLV")`, with `solvedIds = {1}` and puzzle 1 solved in the table. Navigate the tab to `PB("QWERT")`. After the click, the tab stays.
  - `"a remembered tab still on its opened URL closes"`: the same, without navigating. The tab is gone.
  - `"an ungranted site keeps today's rule"`: `permit([ORIGIN + "/*"])` only. A remembered tab for solved `P1SS` that navigated to `PB("QWERT")` is closed.
- [ ] **Step 3: Run the four files. The new tests fail.**
- [ ] **Step 4: Implement** per Interfaces. Update the `pageTabs.js` header comment: the record also keeps the URL the page was opened with, so Close solved can tell on a granted site whether the tab is still that page.
- [ ] **Step 5: Run the four files, then the whole extension suite. All pass, and the skipped count is unchanged.**
- [ ] **Step 6: Commit** `feat(extension): Close solved also closes hand-opened pages of solved puzzles on granted sites, after a fresh table`

### Task 10: Privacy and store copy, version 1.5.0, and packaging

**Files:**
- Modify:
  - `frontend/src/pages/Privacy.tsx` (extension section ~79-127, "Last updated" ~27) and `frontend/src/pages/Privacy.test.tsx`
  - `extension/store/listing.md` (~38-40), `extension/store/reviewer-notes.md` (~25-26), `extension/store/amo-notes.md` (data-collection notes ~13-35, smoke test ~45)
  - `extension/README.md` ("Options" ~67)
  - `extension/manifest.json`: `"version": "1.5.0"`

- [ ] **Step 1: Write the failing Privacy test lines** in `Privacy.test.tsx`, keeping every existing assertion. The new lines use the implementer's exact phrases:
  - after you allow a hunt site, the extension reads the addresses of tabs on that site
  - the matching happens in your browser
  - an address is sent to the dashboard only when you correct a match or use the picker, and is then logged
  - sites can be removed in the extension's Options or the browser's extension settings
  - the extension never reads page content
  - "Last updated" is the date this task lands
- [ ] **Step 2: Run the frontend vitest file. It fails.** Then edit `Privacy.tsx` to match the spec §8 text, and run it again: it passes.
- [ ] **Step 3: Store and README copy.**
  - `listing.md`, `reviewer-notes.md` and `amo-notes.md` say:
    - the optional host permission (`https://*/*`) is requested per hunt site (`https://*.<site>/*`) from a button in the panel or Options, never at install
    - what is read: tab addresses on granted sites, never content
    - what is sent: only corrections and picker uses, which are logged
  - Add a smoke step to `amo-notes.md` and the README:
    1. Allow a hunt site from the panel banner.
    2. Open a puzzle's PDF by hand: the chat appears.
    3. "Not this puzzle?" → "Show its chat here".
    4. Close solved closes the hand-opened page of a solved puzzle.
  - README "Options" gains a **Hunt sites** bullet.
- [ ] **Step 4: Version.** Set `"version": "1.5.0"` and change nothing else in the manifest (`git diff extension/manifest.json` shows one line). Run the extension suite: `versionsFile.test.js`, `firefoxManifest.test.js` and `firefoxUpdates.test.js` pass, and `versions.json` stays at `1.3.0`.
- [ ] **Step 5: Build checks.**
  - `cd frontend && timeout 300 npm run build` exits 0.
  - `cd extension && bash package.sh` and `bash package.sh firefox` succeed. `web-ext lint` reports 0 errors.
  - Expect `dist/puzzle-chat-1.5.0.zip` and `dist/puzzle-chat-firefox-1.5.0.zip`.
  - `unzip -l` on the Chrome zip lists no `test/fixtures` file.
- [ ] **Step 6: Commit** `feat(extension): version 1.5.0 — privacy and store copy for per-site page matching`. The `dist/` zips are not committed; check `git status`.

## Verification (after Task 10)

- Full python suite: `timeout 600 pipenv run python -m pytest tests/ -q > /tmp/test.log 2>&1` passes. This run includes `test_web_route_gating.py`, with `/page-keys` and `/page-feedback` named, and the live-DB file.
- `pipenv run basedpyright bot/` reports 0 errors. `pipenv run ruff check` is clean.
- `cd extension && timeout 180 npx vitest run > /tmp/ext.log 2>&1` passes, with the skipped count the same as before Task 4.
- `cd frontend && timeout 300 npx vitest run > /tmp/fe.log 2>&1` passes.
- Ship order: the server (staging → main) goes out before the store upload. A 1.5.0 build pointed at a dashboard without `/api/page-keys` behaves as 1.4.1 (Task 6's 404 test).
- Manual, handed to the user on stetson: load the 1.5.0 zips and run the Task 10 smoke steps on Chrome and Firefox, plus the Task 7 Step 5 checks.
