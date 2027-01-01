"""Build the three decks, each as one HTML file with its pictures inside it.

    python3 docs/decks/build.py            write the three files
    python3 docs/decks/build.py --check    write nothing; exit 1 if a built file is out of date

Standard library only. Run it after any change to a source file here.

The solver deck is solver-deck.src.html with its pictures put inside. The organiser and
admin decks share the solver deck's workings (the fixed 16:9 stage, the controls, the notes
panel and notes window, edit mode), which are lifted out of solver-deck.src.html by the text
that starts and ends each part, so a fix there reaches all three. Their look is sober.css and
their slides are <name>.slides.html.
"""
import base64
import pathlib
import re
import sys

here = pathlib.Path(__file__).parent
solver = (here / "solver-deck.src.html").read_text(encoding="utf-8")
BAR = "/* ===========================================\n   "

# name: (page title, built file, the label above each slide's notes)
SOBER_DECKS = {
    "organiser": ("Puzzbot for organisers: keeping the hunt in shape", "puzzbot-for-organisers.html", "Puzzbot for organisers"),
    "admin": ("Puzzbot for admins: starting, running and closing a hunt", "puzzbot-for-admins.html", "Puzzbot for admins"),
}


def between(start: str, end: str) -> str:
    i = solver.index(start)
    return solver[i:solver.index(end, i)]


def swap(text: str, old: str, new: str) -> str:
    assert text.count(old) == 1, f"expected once: {old[:70]!r}"
    return text.replace(old, new)


def with_pictures(html: str) -> tuple[str, int]:
    def inline(m: re.Match) -> str:
        data = base64.b64encode((here / m.group(1)).read_bytes()).decode()
        return f'src="data:image/webp;base64,{data}"'

    return re.subn(r'src="(img/[a-z]+\.webp)"', inline, html)


def sober_deck(name: str, title: str, out: str, label: str) -> str:
    theme = between(":root {", BAR + "FIXED 16:9 STAGE")
    stage = between(BAR + "FIXED 16:9 STAGE", BAR + "THE NIGHT SKY")
    outside = between(BAR + "OUTSIDE THE STAGE", "</style>")
    tail = solver[solver.index("<!-- Outside the stage"):]
    # The solver deck's first slide has a strip of browser tabs that these decks do not.
    tail = swap(tail, "        const strip = document.querySelector('.tabstrip');\n", "")
    tail = re.sub(r"        for \(let i = 0; i < 38; i\+\+\) \{[^\n]*strip\.appendChild\(t\); \}\n", "", tail, count=1)
    assert "strip" not in tail.replace("tabstrip i", "")
    # edit mode reaches these decks' table cells and footers too
    tail = swap(tail, ".slide .ticket b, .slide .todo3 span'", ".slide .ticket b, .slide .todo3 span, .slide td, .slide .foot'")
    tail = swap(tail, "window.open('', 'carnivalNotes',", f"window.open('', '{name}Notes',")
    tail = swap(tail, "<title>Notes: One night at the Midnight Carnival</title>", f"<title>Notes: {label}</title>")
    tail = swap(tail, "a.download = 'one-night-at-the-carnival.html'", f"a.download = '{out}'")

    slides = (here / f"{name}.slides.html").read_text(encoding="utf-8")
    # every slide but the title says which deck it is, bottom left
    first, title_notes, *rest = slides.split('<aside class="notes">')
    slides = first + '<aside class="notes">' + title_notes + "".join(f'<div class="who">{label}</div>\n    <aside class="notes">' + r for r in rest)
    sober = (here / "sober.css").read_text(encoding="utf-8")
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{title}</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Karla:ital,wght@0,400;0,500;0,700;1,500&family=Ultra&display=swap" rel="stylesheet">
<style>
{theme}{stage}{sober}
{outside}</style>
</head>
<body>
<div class="deck-viewport">
<main class="deck-stage" id="deckStage">

{slides}
</main>
</div>

{tail}"""


def main() -> int:
    check = "--check" in sys.argv[1:]
    pages = {"one-night-at-the-carnival.html": solver}
    for name, (title, out, label) in SOBER_DECKS.items():
        pages[out] = sober_deck(name, title, out, label)
    stale = []
    for out, page in pages.items():
        html, pictures = with_pictures(page)
        path = here / out
        if check:
            if not path.exists() or path.read_text(encoding="utf-8") != html:
                stale.append(out)
            continue
        path.write_text(html, encoding="utf-8")
        print(out, html.count('<section class="slide'), "slides,", pictures, "pictures,", round(len(html) / 1024), "KB")
    if check:
        print("out of date: " + ", ".join(stale) if stale else "all three built files match their sources")
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
