"""Build the Midnight Carnival practice hunt: checks every puzzle, then writes hunt.json.

Run from the repo root (any Python 3.10+, no packages needed):

    python3 ops/practice-hunt/build.py

The website is site/index.php, which reads hunt.json (one folder up from it, so the
answers are never served) and keeps the team's progress in data/state.json. Nothing
else is generated. Edit a puzzle or a round here, run this, and commit hunt.json.

Every puzzle is checked as it is built: the script stops if a puzzle's working does
not give its answer, or a meta's letters do not spell its answer.

Addresses: a puzzle's page is /puzzle/<slug>, where <slug> is what the bot guesses
from the puzzle's name (bot/utils/urls.py, default prefix "puzzle", separator "-").
OFF_GUESS puzzles sit somewhere else on purpose, so people can practise fixing a link.
"""
from __future__ import annotations

import html
import json
import pathlib
import re

HERE = pathlib.Path(__file__).parent
FINALE = "The Ringmaster's Secret"

# ---------------------------------------------------------------- the hunt

NO_ROUND = ["Welcome to the Carnival", "Ticket Booth", "Lost Property"]   # at the gate: solve all three to get in

ROUNDS = [  # (name, one line for its page, the puzzles that must be solved before it opens)
    ("The Midway", "Seven stalls, and a prize counter at the end of the row.", NO_ROUND),
    ("The Big Top", "Four acts, and somebody has to work the lights.", NO_ROUND),
    ("Sideshow Alley", "Four exhibits. Believe none of them.", NO_ROUND),
    ("Concession Row", "Seven stalls, all of them frying something.", ["The Midway"]),
    ("The Menagerie", "Seven cages. Count them again.", ["The Midway"]),
    ("Penny Arcade", "Seven machines, and every one of them takes your money.", ["The Big Top"]),
    ("The Ghost Train", "Seven things in the dark.", ["Sideshow Alley"]),
    ("The Funhouse", "Eight rooms, and the floor is not to be trusted in any of them.", ["Penny Arcade"]),
    ("The Carousel", "Five horses and a brass ring.", ["The Ghost Train"]),
    (FINALE, "He only tells it when every other round is done.", None),   # None: every other round's meta
]

OFF_GUESS = {"Duck Pond": "quack", "Sword Swallower": "down-the-hatch",
             "Claw Machine": "grabber", "The Parrot": "pretty-polly"}

ANSWERS = {   # the puzzles that are real (tiny) puzzles, and every meta
    "Ring Toss": ["HOOPLA"], "Hall of Mirrors": ["REFLECTION"], "Cotton Candy Colours": ["STICKY"],
    "Guess Your Weight": ["FLOUNCE"], "Duck Pond": ["MALLARD"], "Strongman's Bell": ["HAMMER"],
    "Calliope Organ": ["CABBAGE"], "The Midway": ["GOLDFISH"],
    "Trapeze Artists": ["CATCH"], "Clown Car": ["SQUEEZE"], "Lion Tamer": ["COURAGE"],
    "Tightrope": ["BALANCE"], "The Big Top": ["SPOTLIGHT"],
    "The Two-Headed Coin": ["HEADS", "TAILS"], "Fortune Teller's Cards": ["MAGIC"],
    "Sword Swallower": ["EXCALIBUR"], "The Bearded Cipher": ["GOATEE"], "Sideshow Alley": ["HOAX"],
    FINALE: ["SLEIGHT OF HAND"],
    "Ticket Booth": ["ADMIT ONE"], "Lost Property": ["FOUND"], "Welcome to the Carnival": ["STEP RIGHT UP"],
}

IN_ROUND = {
    "The Midway": ["Ring Toss", "Hall of Mirrors", "Cotton Candy Colours", "Guess Your Weight", "Duck Pond",
                   "Strongman's Bell", "Calliope Organ"],
    "The Big Top": ["Trapeze Artists", "Clown Car", "Lion Tamer", "Tightrope"],
    "Sideshow Alley": ["The Two-Headed Coin", "Fortune Teller's Cards", "Sword Swallower", "The Bearded Cipher"],
    FINALE: [],
}

# Rounds with no puzzles to solve: each page hands its answer over, and the meta takes
# one letter from each. (puzzle, its answer, which letter the meta takes), in the meta's order.
GIVEN_ROUNDS = {
    "Concession Row": ("POPCORN", "What can you smell from the gate? (7)", [
        ("Hot Dog Stand", "PICKLE", 1), ("Candy Apples", "TOFFEE", 2), ("Lemonade", "SHARP", 5),
        ("Funnel Cake", "ICING", 2), ("Doughnut Cart", "HOLE", 2), ("Pretzel Twist", "TWIRL", 4),
        ("Ice Cream Van", "CONE", 3)]),
    "The Menagerie": ("ESCAPED", "The keeper counts the cages and goes pale. What has something done? (7)", [
        ("The Elephant", "PEANUT", 2), ("The Monkeys", "MISCHIEF", 3), ("The Parrot", "ECHO", 2),
        ("The Camel", "OASIS", 2), ("The Seal", "CLAP", 4), ("The Zebra", "HERD", 2), ("The Tiger", "STRIPED", 7)]),
    "Penny Arcade": ("JACKPOT", "What does every machine promise? (7)", [
        ("Claw Machine", "JOYSTICK", 1), ("Penny Pusher", "CASCADE", 2), ("Pinball", "RICOCHET", 3),
        ("Skee-Ball", "BANK SHOT", 4), ("Whack-a-Mole", "WHOMP", 5), ("Love Tester", "PASSION", 6),
        ("Photo Booth", "SNAPSHOT", 8)]),
    "The Ghost Train": ("PHANTOM", "Who is driving the train? (7)", [
        ("The Tunnel", "PITCH DARK", 1), ("The Bats", "SHRIEK", 2), ("The Skeleton", "RATTLE", 2),
        ("The Coffin", "UNDEAD", 2), ("The Witch", "BROOMSTICK", 7), ("The Ghost", "BOO", 2), ("The Mummy", "TOMB", 3)]),
    "The Funhouse": ("LAUGHTER", "What comes out of every window? (8)", [
        ("Wobbly Floor", "JELLY", 3), ("Spinning Barrel", "AROUND", 1), ("Air Jets", "GUST", 2),
        ("Rolling Stairs", "ZIGZAG", 3), ("Distorting Mirror", "STRETCH", 7), ("Trick Door", "EXIT", 4),
        ("Rope Bridge", "SWAYED", 5), ("Ball Pit", "COLOURS", 6)]),
    "The Carousel": ("GALLOP", "However fast the music goes, the horses never do this. (6)", [
        ("The White Horse", "PEGASUS", 3), ("The Black Horse", "BEAUTY", 3), ("The Golden Horse", "GILDED", 3),
        ("The Sea Horse", "CORAL", 5), ("The Rocking Horse", "ROCKER", 2), ("The Brass Ring", "PRIZE", 1)]),
}
for _round, (_answer, _ask, _feeders) in GIVEN_ROUNDS.items():
    ANSWERS[_round] = [_answer]
    IN_ROUND[_round] = [p for p, _, _ in _feeders]
    for _p, _a, _n in _feeders:
        assert _p not in ANSWERS, _p
        ANSWERS[_p] = [_a]


def slug(name: str) -> str:
    """What python-slugify gives for these names (checked against it, 2027-01-01)."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def e(text: str) -> str:
    return html.escape(text, quote=True)


def letters(answer: str) -> str:
    return answer.replace(" ", "")


def pick(source: str, which: int = 0) -> str:
    return letters(ANSWERS[source][which])


def spell(tickets: list[tuple[str, int, int]]) -> str:
    """tickets: (puzzle, which of its answers, letter number counted from 1)."""
    return "".join(pick(p, w)[n - 1] for p, w, n in tickets)


# ---------------------------------------------------------------- the puzzles
# Each returns (flavour, body html). The asserts are the proof the puzzle works.

def ring_toss():
    rows = ["H*Q O*W E", "X O*M Z P*", "J L*U G N", "V D A*Y F"]
    cells, caught = [], ""
    for row in rows:
        for m in re.finditer(r"([A-Z])(\*?)", row):
            cells.append(f'<span class="peg{" ring" if m.group(2) else ""}">{m.group(1)}</span>')
            caught += m.group(1) if m.group(2) else ""
    assert caught == "HOOPLA", caught
    return ("Six rings, six pegs. The stallholder swears nobody ever manages it.",
            f'<div class="pegs" role="img" aria-label="A board of twenty lettered pegs, six of them ringed">{"".join(cells)}</div>'
            '<p class="ask">What does the stallholder shout? (6)</p>')


def hall_of_mirrors():
    assert len("REFLECTION") == 10
    return ("Everything in here is the wrong way round.",
            '<p class="mirror" aria-label="Mirror writing">What looks back at you from every mirror in this hall? (10)</p>')


def cotton_candy():
    rainbow = ["Red", "Orange", "Yellow", "Green", "Blue", "Purple"]
    shown = [("Green", "C"), ("Red", "S"), ("Purple", "Y"), ("Yellow", "I"), ("Blue", "K"), ("Orange", "T")]
    assert "".join(l for _, l in sorted(shown, key=lambda c: rainbow.index(c[0]))) == "STICKY"
    cones = "".join(f'<li><span class="floss {c.lower()}">{l}</span>{c}</li>' for c, l in shown)
    return ("Somebody has hung the cones up in the wrong order again. There is a pot of gold in it for whoever sorts them out.",
            f'<ul class="cones">{cones}</ul><p class="ask">How do your fingers feel afterwards? (6)</p>')


def guess_your_weight():
    weights = [6, 12]
    assert "".join(chr(64 + w) for w in weights) + "OUNCE" == "FLOUNCE"
    return ("The guesser says he can weigh a word. An A, he says, is an ounce, and nothing in the alphabet is heavier than a Z.",
            '<ul class="plain"><li>A bag of peanuts: <b>6 oz</b></li><li>A toffee apple: <b>12 oz</b></li>'
            '<li>A label with nothing on it but the word <b>OUNCE</b></li></ul>'
            '<p class="ask">He got her weight exactly right. What did she do as she left? (7)</p>')


def duck_pond():
    shown = [("L", 4), ("D", 7), ("A", 2), ("M", 1), ("R", 6), ("A", 5), ("L", 3)]
    assert "".join(l for l, _ in sorted(shown, key=lambda d: d[1])) == "MALLARD"
    ducks = "".join(f'<li><span class="duck" aria-hidden="true">&#x1F986;</span><b>{l}</b><i>{n}</i></li>' for l, n in shown)
    return ("The stallholder likes her ducks in a row.",
            f'<ul class="ducks">{ducks}</ul><p class="ask">What sort of duck is it? (7)</p>')


def strongmans_bell():
    tower = "REMMAH"   # top to bottom
    assert tower[::-1] == "HAMMER"
    rungs = "".join(f"<li>{c}</li>" for c in tower)
    return ("Hit it hard enough and the puck runs all the way up to the bell.",
            f'<ol class="tower" aria-label="The tower, from the bell down"><li class="bell" aria-hidden="true">&#x1F514;</li>{rungs}</ol>'
            '<p class="ask">What did you hit it with? (6)</p>')


def calliope_organ():
    # treble stave, 12px between lines: E4 on the bottom line (y=88) up to F5 on the top line (y=40)
    y = {"E": 88, "F": 82, "G": 76, "A": 70, "B": 64, "C": 58, "D": 52}
    tune = "CABBAGE"
    assert set(tune) <= set(y)
    lines = "".join(f'<line x1="10" x2="470" y1="{40 + 12 * i}" y2="{40 + 12 * i}"/>' for i in range(5))
    notes = "".join(f'<ellipse cx="{110 + 52 * i}" cy="{y[n]}" rx="8.5" ry="5.6" transform="rotate(-18 {110 + 52 * i} {y[n]})"/>'
                    for i, n in enumerate(tune))
    where = {88: "bottom line", 76: "second line", 70: "second space", 64: "middle line", 58: "third space"}
    alt = "Seven notes on a treble stave: " + ", ".join(where[y[n]] for n in tune)
    return ("The calliope only knows one tune, and it is seven notes long.",
            f'<svg class="stave" viewBox="0 0 480 128" role="img" aria-label="{alt}"><g class="lines">{lines}</g>'
            f'<text x="18" y="93" class="clef">&#x1D11E;</text><g class="notes">{notes}</g></svg>'
            '<p class="small">A treble stave, like the right hand of a piano.</p>'
            '<p class="ask">What vegetable is it playing? (7)</p>')


def tickets(rows, ask):
    items = "".join(f'<li><span class="tk-name">{e(label)}</span><span class="tk-no">{n}</span></li>' for label, n in rows)
    return f'<ol class="tix">{items}</ol><p class="ask">{ask}</p>'


def the_midway():
    t = [("Calliope Organ", 0, 6), ("Ring Toss", 0, 2), ("Guess Your Weight", 0, 2), ("Duck Pond", 0, 7),
         ("Hall of Mirrors", 0, 3), ("Cotton Candy Colours", 0, 3), ("The Two-Headed Coin", 1, 5), ("Strongman's Bell", 0, 1)]
    assert spell(t) == "GOLDFISH", spell(t)
    rows = [(p + (" (the tails side)" if p == "The Two-Headed Coin" else ""), n) for p, _, n in t]
    return ("The prize counter. One ticket from every stall, and the prize is yours.",
            tickets(rows, "What do you carry home in a bag? (8)"))


def trapeze_artists():
    bill = ["Clowns", "Acrobats", "Tumblers", "Contortionists", "Horses"]
    assert "".join(b[0] for b in bill) == "CATCH"
    return ("Tonight's bill. The trapeze artists say they ought to come first.",
            '<ol class="bill">' + "".join(f"<li>{b}</li>" for b in bill) + "</ol>"
            '<p class="ask">What must the second artist never miss? (5)</p>')


def clown_car():
    things = [("CLOSWN", "CLOWN", "S"), ("WIQG", "WIG", "Q"), ("BALLUOON", "BALLOON", "U"), ("SHEOES", "SHOES", "E"),
              ("HOREN", "HORN", "E"), ("PIZE", "PIE", "Z"), ("TEENT", "TENT", "E")]
    for shown, real, extra in things:
        assert any(shown[:i] + shown[i + 1:] == real and shown[i] == extra for i in range(len(shown))), shown
    assert "".join(x for _, _, x in things) == "SQUEEZE"
    return ("There is always room for one more.",
            '<ul class="chips">' + "".join(f"<li>{s}</li>" for s, _, _ in things) + "</ul>"
            '<p class="ask">How did they all fit in? (7)</p>')


def lion_tamer():
    assert len("COURAGE") == 7
    return ("Another lion once walked a long yellow road to ask a wizard for it.",
            '<p class="ask">The tamer needs it too. (7)</p>')


def tightrope():
    rope = "BXAQLZAKNWCJE"
    assert rope[::2] == "BALANCE"
    return ("One foot in front of the other, and mind the gaps.",
            f'<p class="rope" aria-label="Letters along the rope">{" ".join(rope)}</p>'
            '<p class="ask">What must she keep? (7)</p>')


def the_big_top():
    lamps = [("Clown Car", 1), None, ("Lion Tamer", 2), ("Trapeze Artists", 3), ("Tightrope", 3), None,
             ("Lion Tamer", 6), ("Trapeze Artists", 5), ("Trapeze Artists", 3)]
    lit = {1: "P", 5: "I"}
    got = "".join(lit[i] if l is None else pick(l[0])[l[1] - 1] for i, l in enumerate(lamps))
    assert got == "SPOTLIGHT", got
    out = ""
    for i, l in enumerate(lamps):
        if l is None:
            out += f'<li class="lit"><b>{lit[i]}</b><span>already on</span></li>'
        else:
            out += f'<li><b>?</b><span>{e(l[0])}<br>{l[1]}</span></li>'
    return ("Nine lamps on the rig, and only two of them working. Each of the others is waiting for its act.",
            f'<ol class="lamps">{out}</ol><p class="ask">What does every act stand in? (9)</p>')


def two_headed_coin():
    return ("Heads you win, tails you win. The barker in the alley wants one side of it, and the prize counter on the Midway wants the other.",
            '<ul class="plain"><li><b>One side:</b> hats go on these. (5)</li><li><b>The other side:</b> dogs wag these. (5)</li></ul>'
            '<p class="small">Enter the two answers separately.</p>')


def fortune_tellers_cards():
    cards = [("King", 13), ("Ace", 1), ("7", 7), ("9", 9), ("3", 3)]
    assert "".join(chr(64 + n) for _, n in cards) == "MAGIC"
    faces = "".join(f'<li>{c}</li>' for c, _ in cards)
    return ("She turns over five cards. \u201cAn ace is low,\u201d she says, \u201cand a king is as high as I count.\u201d",
            f'<ol class="cards">{faces}</ol><p class="ask">What does she claim to do? (5)</p>')


def sword_swallower():
    assert len("EXCALIBUR") == 9
    return ("Tonight\u2019s sword once belonged to a king, who was given it by a lady in a lake.",
            '<p class="ask">What is the sword called? (9)</p>')


def bearded_cipher():
    today = "".join(chr((ord(c) - 64) % 26 + 65) for c in "GOATEE")
    assert today == "HPBUFF", today
    return ("His beard grows a little every day. You should have seen it yesterday.",
            f'<p class="rope">{" ".join(today)}</p><p class="ask">What sort of beard was it? (6)</p>')


def sideshow_alley():
    t = [("The Two-Headed Coin", 0, 1), ("The Bearded Cipher", 0, 2), ("Fortune Teller's Cards", 0, 2), ("Sword Swallower", 0, 2)]
    assert spell(t) == "HOAX", spell(t)
    rows = [(p + (" (the heads side)" if p == "The Two-Headed Coin" else ""), n) for p, _, n in t]
    return ("The barker will tell you the truth about the alley. It costs one ticket from every exhibit.",
            tickets(rows, "What is every exhibit in the alley? (4)"))


def ringmasters_secret():
    t = [("The Menagerie", 0, 2), ("The Carousel", 0, 3), ("Hall of Mirrors", 0, 2), ("The Big Top", 0, 6),
         ("The Funhouse", 0, 4), ("The Ghost Train", 0, 2), ("Penny Arcade", 0, 7), ("Concession Row", 0, 2),
         ("The Midway", 0, 5), ("Sideshow Alley", 0, 1), ("Sideshow Alley", 0, 3), ("Concession Row", 0, 7),
         ("The Midway", 0, 4)]
    assert spell(t) == "SLEIGHTOFHAND", spell(t)
    assert {p for p, _, _ in t} - {"Hall of Mirrors"} == {r for r, _, _ in ROUNDS} - {FINALE}   # every round is used
    rows = [(p, n) for p, _, n in t]
    return ("He has been round every part of the carnival tonight, and he stopped to look at himself on the way.",
            tickets(rows, "How is it all done? (7 2 4)"))


def ticket_booth():
    assert sorted("DOMINATE") == sorted("ADMITONE")
    return ("Somebody tore the ticket up and stuck it back together wrong.",
            '<p class="rope">D O M I N A T E</p><p class="ask">What did it say before? (5 3)</p>')


def lost_property():
    items = [("SCAR_", "SCARF"), ("GL_VE", "GLOVE"), ("P_RSE", "PURSE"), ("PHO_E", "PHONE"), ("SAN_AL", "SANDAL")]
    lost = "".join(full[shown.index("_")] for shown, full in items)
    assert lost == "FOUND" and all(shown.replace("_", full[shown.index("_")]) == full for shown, full in items)
    return ("Five things handed in at the gate. None of them is quite all there.",
            '<ul class="chips">' + "".join(f"<li>{s.replace('_', '&#x2007;_&#x2007;')}</li>" for s, _ in items) + "</ul>"
            '<p class="ask">What happened to them in the end? (5)</p>')


def welcome():
    assert re.sub("[AEIOU]", "", "STEP RIGHT UP") == "STP RGHT P"
    return ("It has been windy, and the barker\u2019s sign is not what it was.",
            '<p class="rope">S T P &nbsp; R G H T &nbsp; P</p><p class="ask">What does he shout? (4 5 2)</p>')


PUZZLES = {
    "Ring Toss": ring_toss, "Hall of Mirrors": hall_of_mirrors, "Cotton Candy Colours": cotton_candy,
    "Guess Your Weight": guess_your_weight, "Duck Pond": duck_pond, "Strongman's Bell": strongmans_bell,
    "Calliope Organ": calliope_organ, "The Midway": the_midway,
    "Trapeze Artists": trapeze_artists, "Clown Car": clown_car, "Lion Tamer": lion_tamer, "Tightrope": tightrope,
    "The Big Top": the_big_top,
    "The Two-Headed Coin": two_headed_coin, "Fortune Teller's Cards": fortune_tellers_cards,
    "Sword Swallower": sword_swallower, "The Bearded Cipher": bearded_cipher, "Sideshow Alley": sideshow_alley,
    FINALE: ringmasters_secret,
    "Ticket Booth": ticket_booth, "Lost Property": lost_property, "Welcome to the Carnival": welcome,
}


def given(answer: str):
    def make():
        return ("There is no puzzle to solve at this one. It is here to practise with.",
                f'<p class="given">Its answer is <b>{e(answer)}</b>.</p>')
    return make


def given_meta(round_name: str):
    answer, ask, feeders = GIVEN_ROUNDS[round_name]

    def make():
        t = [(p, 0, n) for p, _, n in feeders]
        assert spell(t) == answer, (round_name, spell(t))
        return ("One ticket from each, and it is yours.",
                tickets([(p, n) for p, _, n in t], ask))
    return make


for _round, (_answer, _ask, _feeders) in GIVEN_ROUNDS.items():
    PUZZLES[_round] = given_meta(_round)
    for _p, _a, _n in _feeders:
        PUZZLES[_p] = given(_a)
assert set(PUZZLES) == set(ANSWERS), set(PUZZLES) ^ set(ANSWERS)

ROUND_NAMES = [r for r, _, _ in ROUNDS]
ROUND_OF = {p: r for r, ps in IN_ROUND.items() for p in ps} | {r: r for r in ROUND_NAMES}
GIVEN_PUZZLES = {p for _, _, fs in GIVEN_ROUNDS.values() for p, _, _ in fs}


def build() -> None:
    puzzles, seen = {}, set()
    for name, make in PUZZLES.items():
        flavour, body = make()
        key = OFF_GUESS.get(name, slug(name))
        assert key not in puzzles, key
        is_meta = name in ROUND_NAMES
        for a in ANSWERS[name]:
            assert re.fullmatch(r"[A-Z ]+", a), a
        puzzles[key] = {
            "name": name,
            "round": ROUND_OF.get(name),
            "kind": "finale" if name == FINALE else "meta" if is_meta else "puzzle",
            "flavour": flavour,
            "body": body,
            "answers": ANSWERS[name],
            # a real puzzle offers its answer behind a fold; an answer-only page has it in the body; a meta never does
            "offer_answer": not is_meta and name not in GIVEN_PUZZLES,
        }
        seen.add(name)
    assert seen == set(ANSWERS)
    key_of = {p["name"]: k for k, p in puzzles.items()}
    assert len({slug(n) for n in ANSWERS}) == len(ANSWERS)   # no two names the bot would guess the same address for

    rounds = []
    for name, line, after in ROUNDS:
        if after is None:
            after = [r for r in ROUND_NAMES if r != FINALE]
        assert all(a in key_of for a in after), after
        rounds.append({
            "name": name, "slug": slug(name), "line": line,
            "kind": "finale" if name == FINALE else "round",
            "puzzles": [key_of[p] for p in IN_ROUND[name]],
            "meta": key_of[name],
            "opens_after": [key_of[a] for a in after],
        })
    everything = {k for r in rounds for k in r["puzzles"] + [r["meta"]]} | {key_of[p] for p in NO_ROUND}
    assert everything == set(puzzles), everything ^ set(puzzles)

    hunt = {"title": "Midnight Carnival", "rounds": rounds, "gate": [key_of[p] for p in NO_ROUND], "puzzles": puzzles}
    (HERE / "hunt.json").write_text(json.dumps(hunt, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(puzzles)} puzzles checked in {len(rounds)} rounds; hunt.json written")


if __name__ == "__main__":
    build()
