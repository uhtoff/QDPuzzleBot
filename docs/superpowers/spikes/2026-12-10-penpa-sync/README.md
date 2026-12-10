# Spike: live-synced penpa-edit grids (2026-12-10)

Throwaway proof that two or more browsers can share one
[penpa-edit](https://github.com/swaroopg92/penpa-edit) (MIT) grid without modifying
penpa. Kept as a starting point for the real build: roadmap item "Collaborative
logic-puzzle grids (penpa-edit) in the dashboard" in `docs/PLANS.md`. **Not production
code**: no auth, one in-memory grid, no reconnect.

| File | What it is |
|---|---|
| `sync_bridge.js` | Loaded into penpa's `index.html` after its own scripts. Every 100 ms it diffs penpa's four state layers (`pu_q`, `pu_q_col`, `pu_a`, `pu_a_col`, skipping the `command_*` undo stacks) against the last-sent copy and sends changed cells as ops (`"layer\|arr\|key" → JSON value`, `null` = deleted, key `*` = whole-array state such as thermos). Remote ops are written into `pu` and followed by `pu.redraw()`. A structural change (`pu` replaced, or grid type/size changed) sends a `pu.maketext()` base URL plus all ops, which peers `load()`. |
| `relay.py` | ~60-line Quart app: serves penpa's static files, keeps `{base, ops}` for one grid, relays messages over `/ws`, `/reset` wipes it. |
| `test_sync.js`, `test2.js` | Playwright scripts driving 2–3 browsers: clue, shading, undo, late joiner; lines, concurrent edits, regrid to 30×30, 3,000 marks, hex grid. |

## Re-running

```sh
git clone --depth 1 https://github.com/swaroopg92/penpa-edit.git /tmp/penpa
mkdir spike && cp -r /tmp/penpa/docs spike/penpa && cp relay.py spike/ && cp sync_bridge.js spike/penpa/js/
# add before </body> in spike/penpa/index.html:
#   <script src="./js/sync_bridge.js"></script>
pipenv run python spike/relay.py          # serves http://0.0.0.0:8765/
PLAYWRIGHT=/path/to/playwright CHROME=/path/to/chrome node test_sync.js
```

Tested against penpa-edit master as of 2026-12-10 (Penpa+ v3.2.4).

## Results

All passed with no page errors; diff cost 0.2 ms on a 10×10, 2.5 ms on a 30×30 holding
3,000 marks. The user also tested by hand on the LAN. Not yet tested: pencil
marks/candidates, thermos/arrows/killer cages, puzz.link import, phones, US latency.
