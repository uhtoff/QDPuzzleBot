"""Cut the user guide's pictures down to what each slide shows, into img/.

    tools-python docs/decks/crop.py

Needs Pillow. Run it when a guide picture in docs/img/userguide/ has been regenerated, then
look at the slides that use it: a box is in pixels of the guide picture, so a picture whose
layout moved needs its box moved too. Then run build.py.

img/bot.webp is not made here. It is the bot's own picture as Discord shows it, cut from a
small screenshot, so it is soft when enlarged; a larger copy of the avatar would sharpen it.
"""
import pathlib

from PIL import Image

here = pathlib.Path(__file__).parent
SRC = here.parent / "img" / "userguide"
OUT = here / "img"
CUTS = {  # name: (guide picture, box, width to save at)
    # the solver deck
    "rows":     ("03-board-by-group.png", (60, 792, 2350, 1056), 1800),
    "midway":   ("03-board-by-group.png", (30, 598, 2370, 790), 1800),
    "modal":    ("09-new-puzzle-modal.png", (60, 60, 945, 575), 885),
    "matching": ("14-matching.png", (20, 340, 1570, 1560), 1200),
    "allow":    ("23-panel-allow-site.png", (0, 0, 800, 620), 800),
    "link":     ("21-panel-link-page.png", (0, 0, 800, 780), 800),
    "panel":    ("20-panel-chat.png", (0, 0, 800, 1520), 560),
    "unread":   ("25-panel-peek.png", (0, 0, 800, 610), 800),
    "status":   ("05-puzzle-drawer.png", (1540, 385, 2400, 585), 860),
    "notes":    ("05-puzzle-drawer.png", (1540, 1600, 2400, 1990), 860),
    "toolbar":  ("03-board-by-group.png", (1500, 356, 2400, 464), 900),
    "evidence": ("06-evidence.png", (32, 422, 1917, 936), 1800),
    "markup":   ("12-markup.png", (640, 635, 1769, 1441), 900),
    "jigsaw":   ("27-jigsaw-board.png", (608, 635, 1823, 1503), 900),
    "overlay":  ("17-overlay.png", (315, 575, 1460, 1393), 900),
    "drawertop": ("05-puzzle-drawer.png", (1522, 6, 2400, 869), 878),
    "drawerend": ("05-puzzle-drawer.png", (1522, 1023, 2400, 1886), 878),
    "drawericon": ("03-board-by-group.png", (2050, 882, 2336, 964), 400),
    "solve":    ("13-solve-window.png", (60, 60, 940, 1062), 880),
    # the organiser and admin decks
    "arrange":  ("07-arrange.png", (20, 424, 2380, 1716), 1770),
    "chips":    ("07-arrange.png", (1130, 1066, 2196, 1700), 1066),
    "newgroup": ("16-new-group-modal.png", (60, 60, 940, 912), 880),
    "maint":    ("08-manage.png", (32, 1822, 1554, 2924), 1522),
    "details":  ("08-manage.png", (32, 486, 1554, 1636), 1522),
    "huntstatus": ("08-manage.png", (32, 2956, 1554, 3634), 1522),
    "setup":    ("18-server-setup.png", (0, 110, 1180, 1500), 1180),
    "hunts":    ("02-hunt-list.png", (0, 100, 2400, 860), 1800),
}

for name, (src, box, width) in CUTS.items():
    im = Image.open(SRC / src).convert("RGB").crop(box)
    if im.width > width:
        im = im.resize((width, round(im.height * width / im.width)), Image.Resampling.LANCZOS)
    im.save(OUT / f"{name}.webp", quality=92, method=6)
    print(name, im.size)
