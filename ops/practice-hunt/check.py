"""Play the whole practice hunt against a running copy of the site, and say what broke.

It STARTS THE HUNT AGAIN before and after, so point it at a copy nobody is using:

    CARNIVAL_DATA=/tmp/carnival-check php -S 127.0.0.1:8393 -t ops/practice-hunt/site ops/practice-hunt/site/index.php &
    python3 ops/practice-hunt/check.py http://127.0.0.1:8393

It reads the answers from hunt.json beside it, so it also proves the site and the file agree.
"""
from __future__ import annotations

import json
import pathlib
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE = sys.argv[1].rstrip("/")
HUNT = json.loads((pathlib.Path(__file__).parent / "hunt.json").read_text(encoding="utf-8"))
PUZZLES, ROUNDS = HUNT["puzzles"], HUNT["rounds"]
problems: list[str] = []
# Named, because Cloudflare turns away Python's own default name (its error 1010).
AGENT = {"User-Agent": "carnival-check/1.0"}


def get(path: str) -> tuple[int, str, str]:
    try:
        with urllib.request.urlopen(urllib.request.Request(BASE + path, headers=AGENT)) as r:
            return r.status, r.read().decode(), r.url
    except urllib.error.HTTPError as err:
        return err.code, err.read().decode(), err.url


def post(path: str, **fields: str) -> str:
    """Send a form and return the address the site sends the browser on to."""
    data = urllib.parse.urlencode(fields).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(BASE + path, data=data, headers=AGENT)) as r:
            return r.url
    except urllib.error.HTTPError as err:   # sent on to a page that is locked or missing
        return err.url


def expect(ok: bool, what: str) -> None:
    if not ok:
        problems.append(what)


def result(url: str) -> str:
    return urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).get("r", [""])[0]


def start_again() -> None:
    expect(result(post("/reset", confirm="nope")) == "" , "a wrong word on /reset must not start the hunt again")
    expect(result(post("/reset", confirm="reset")) == "reset", "/reset with the word RESET did not start the hunt again")


start_again()
solved: set[str] = set()


def is_open(key: str) -> bool:
    rnd = next((r for r in ROUNDS if r["name"] == PUZZLES[key]["round"]), None)
    return rnd is None or all(m in solved for m in rnd["opens_after"])


# 1. before anything is solved
for r in ROUNDS:
    status, body, _ = get("/round/" + r["slug"])
    want = 200 if not r["opens_after"] else 403
    expect(status == want, f"round {r['name']}: expected {want} at the start, got {status}")
for key, p in PUZZLES.items():
    status, body, _ = get("/puzzle/" + key)
    if is_open(key):
        expect(status == 200, f"{p['name']}: should be open at the start, got {status}")
        if p["kind"] != "puzzle":
            expect("giveaway" not in body, f"{p['name']}: a meta must not offer its answer")
            expect(all(a not in body for a in p["answers"]), f"{p['name']}: its answer is on its unsolved page")
    else:
        expect(status == 403, f"{p['name']}: should be locked at the start, got {status}")
        expect(all(a not in body for a in p["answers"]), f"{p['name']}: a locked page shows its answer")
        expect(result(post("/puzzle/" + key, answer=p["answers"][0])) == "no", f"{p['name']}: a locked puzzle took an answer")
for path in ("/hunt.json", "/../hunt.json", "/data/state.json", "/index.php/../../hunt.json"):
    status, body, _ = get(path)
    expect("offer_answer" not in body and '"solved"' not in body, f"{path} is being served")
expect(get("/puzzle/no-such-puzzle")[0] == 404, "an unknown puzzle should be a 404")

# 2. wrong, empty and oddly typed answers
expect(result(post("/puzzle/ticket-booth", answer="WRONG")) == "no", "a wrong answer was not refused")
expect(result(post("/puzzle/ticket-booth", answer="  !! ")) == "empty", "an answer of only punctuation should count as empty")
expect(result(post("/puzzle/welcome-to-the-carnival", answer="step right up!")) == "ok", "lower case with spaces and punctuation should be accepted")
solved.add("welcome-to-the-carnival")

# 2b. the gate: the first rounds stay shut until every puzzle at it is solved
first = ROUNDS[0]
for key in HUNT["gate"]:
    expect(get("/round/" + first["slug"])[0] == 403, f"{first['name']} opened before {PUZZLES[key]['name']} was solved")
    if key not in solved:
        for a in PUZZLES[key]["answers"]:
            expect(result(post("/puzzle/" + key, answer=a)) == "ok", f"{PUZZLES[key]['name']}: its answer {a} was refused")
        solved.add(key)
expect(get("/round/" + first["slug"])[0] == 200, f"{first['name']} did not open when the gate was solved")
expect(f'href="/round/{first["slug"]}"' in get("/puzzle/" + HUNT["gate"][-1])[1], "the last gate puzzle's page does not say what it opened")

# 3. a puzzle with two answers is solved only when both are in
coin = "the-two-headed-coin"
expect(result(post("/puzzle/" + coin, answer="HEADS")) == "ok", "the coin's first answer was refused")
expect("Found so far" in get("/puzzle/" + coin)[1], "the coin with one answer in should read 'Found so far'")
expect(result(post("/puzzle/" + coin, answer="heads")) == "dup", "the same answer twice should be 'already had'")
expect(result(post("/puzzle/" + coin, answer="TAILS")) == "ok", "the coin's second answer was refused")
expect("Solved:" in get("/puzzle/" + coin)[1], "the coin with both answers in should read 'Solved'")
solved.add(coin)

# 4. play it through: solve whatever is open, and watch each round open when its metas are done
opened_in_order = []
while True:
    todo = [k for k in PUZZLES if k not in solved and is_open(k)]
    if not todo:
        break
    for key in todo:
        before = {r["slug"] for r in ROUNDS if all(m in solved for m in r["opens_after"])}
        for a in PUZZLES[key]["answers"]:
            expect(result(post("/puzzle/" + key, answer=a)) == "ok", f"{PUZZLES[key]['name']}: its answer {a} was refused")
        solved.add(key)
        for r in ROUNDS:
            now_open = all(m in solved for m in r["opens_after"])
            status = get("/round/" + r["slug"])[0]
            if r["slug"] not in before and now_open:
                opened_in_order.append(r["name"])
                expect(status == 200, f"{r['name']} should have opened when {PUZZLES[key]['name']} was solved, got {status}")
                expect(f'href="/round/{r["slug"]}"' in get("/puzzle/" + key)[1], f"{PUZZLES[key]['name']}'s page does not say it opened {r['name']}")
            elif not now_open:
                expect(status == 403, f"{r['name']} opened early, after {PUZZLES[key]['name']}")

expect(solved == set(PUZZLES), f"could not reach: {sorted(set(PUZZLES) - solved)}")
expect(f"<b>{len(PUZZLES)}</b> of {len(PUZZLES)} solved" in get("/")[1], "the front page does not count everything as solved")
expect(opened_in_order[-1:] == [ROUNDS[-1]["name"]], f"the finale should open last; order was {opened_in_order}")

# 5. starting again locks everything back up
start_again()
expect(get("/round/" + ROUNDS[-1]["slug"])[0] == 403, "the finale is still open after starting again")
expect("<b>0</b> of" in get("/")[1], "the front page still counts solves after starting again")

print(f"played {len(PUZZLES)} puzzles; rounds opened in this order: {', '.join(opened_in_order)}")
if problems:
    print(f"{len(problems)} PROBLEMS:")
    for p in problems:
        print(" -", p)
    sys.exit(1)
print("no problems")
