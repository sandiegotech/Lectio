#!/usr/bin/env python3
"""Set a Lectio cover in vector.

The twenty published works share the parchment and sun of edition_frame.py.
The earlier layout remains available to planned shelves and the Spanish sample.

The artwork is traced out of the existing raster cover: crop the motif, threshold it off
the ground (dark on light, light on dark, or a mid-tone band under the black), drop the
speckles the paper texture leaves, upsample, potrace. Everything else is drawn geometry and
the type is live text — so the finished SVG scales and stays editable.

    brew install potrace
    python3 print/covers/build_covers.py             # every recipe
    python3 print/covers/build_covers.py iliad       # one
"""

from __future__ import annotations

import math
import subprocess
import sys
import tempfile
from collections import deque
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

if __package__:
    from .edition_frame import frame
else:
    from edition_frame import frame

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
W, H = 1100, 1700          # 5.5 x 8.5 at 200 units/inch


# ================================================================= the house style

# The original palettes, still used for the planned shelves and for separating inks.
WEST = dict(paper="#c3b090", paper_lit="#cfbe9f", paper_edge="#bcaa8a",
            ink="#221f1c", rule="#7f6944", gold="#8a6f49", disc="#a88b5f", mid="#6f5f45")
EAST = dict(paper="#111721", paper_lit="#1a2230", paper_edge="#0b0f16",
            ink="#c2a05c", rule="#9d7f45", gold="#c2a05c", disc="#1e2836", mid="#7c6434")

# Original layout for planned titles and the Spanish sample.
LAYOUT = dict(
    author=dict(y=268, size=46, track=8),
    star=dict(y=312, r=26, rules=(300, 486, 614, 800)),
    title=dict(y=424, size=104, track=7),           # one line
    title2=dict(y=(392, 496), size=84, track=7),    # two lines
    disc=dict(cx=550, cy=850, r=318),
    rails=dict(x=(121, 977), y=(632, 1140)),
    sub=dict(t="A NEW TRANSLATION", y=1348, size=34, track=11),
    rule=dict(y=1400, x=(275, 825), w=0.9),
    laurel=dict(y=1524, span=260),
    foot=dict(t="LECTIO EDITION 2026", y=1590, size=32, track=10),
)


def work(slug: str) -> Path:
    """The original raster artwork a cover is traced from.

    Deliberately NOT content/works/<id>/cover.jpg: that file is now generated from these
    covers (export_app_covers.py), so tracing it would feed the pipeline its own output.
    """
    return HERE / "source" / f"{slug}.jpg"


def _hex(rgb) -> str:
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(round(v)))) for v in rgb)


def _rgb(h: str):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def mix(a: str, b: str, t: float) -> str:
    ra, rb = _rgb(a), _rgb(b)
    return _hex(ra[i] + (rb[i] - ra[i]) * t for i in range(3))


def board(family: dict, sample: str, t: float = 0.45) -> dict:
    """A board of its own.

    Every cover shares one ink, one rubrication red-brown and one gold; only the board
    shifts, pulled part of the way from the family paper toward the tone of this book's
    own artwork. Enough that a shelf of them looks pressed rather than generated, not so
    much that they stop being a set. The medallion follows the board it sits on.
    """
    paper = mix(family["paper"], sample, t)
    return dict(family,
                paper=paper,
                paper_lit=mix(paper, "#ffffff", 0.10),
                paper_edge=mix(paper, "#000000", 0.06),
                disc=mix(paper, family["disc"], 0.72))


def dark(core=80, ext=110, min_area=18, simplify=(5, 0.5)):
    """Line work on a light board."""
    return dict(kind="dark", core=core, ext=ext, color="ink",
                min_area=min_area, simplify=simplify)


def light(core=96, ext=68, min_area=16, simplify=(7, 0.7)):
    """Gold stamped on dark cloth."""
    return dict(kind="light", core=core, ext=ext, color="gold",
                min_area=min_area, simplify=simplify)


def midtone(core=(80, 142), ext=(70, 152), color="mid", min_area=26, simplify=(9, 0.9)):
    """The hatch of a tonal engraving, printed under the black line work."""
    return dict(kind="band", core=core, ext=ext, color=color,
                min_area=min_area, simplify=simplify)


def engraving(work_id, author, title, box, paper):
    """Paper polygons in the source proof protect pale
    areas inside the scene that would otherwise drop out with the linen ground.
    """
    return dict(src=work(work_id).with_suffix(".png"), palette=board(WEST, "#cdb890"),
                author=author, title=title,
                art=dict(box=box, width=720, dy=50, paper=paper))


# A recipe is: the motif, how it separates, how big it sits, and which series it is in.
BOOKS = {
    "meditations": dict(
        src=work("work.marcus-aurelius.meditations"), palette=board(WEST, "#c3b090"),
        author="MARCUS AURELIUS", title="MEDITATIONS",
        art=dict(box=(225, 395, 795, 1075), width=756, dy=80, inks=[dark()])),

    "iliad": dict(
        src=work("work.homer.iliad"), palette=dict(board(WEST, "#d9c9a5"), accent="#a35f2c"),
        author="HOMER", title="THE ILIAD",
        art=dict(box=(330, 445, 700, 1080), width=470, dy=0,
                 inks=[midtone(core=(62, 132), ext=(48, 150), color="accent"),
                       dark(core=40, ext=78, min_area=14)])),

    "odyssey": dict(
        src=work("work.homer.odyssey"), palette=board(WEST, "#cdb890"),
        author="HOMER", title="THE ODYSSEY",
        art=dict(box=(150, 470, 875, 1105), width=720, dy=20,
                 inks=[dark(core=68, ext=112, simplify=(7, 0.7))])),

    "aeneid": engraving("work.virgil.aeneid", "VIRGIL", "THE AENEID",
                        (133, 488, 981, 1336),
                        # Anchises' beard, Aeneas' leg, and the fires of Troy.
                        paper=[[(488, 522), (531, 525), (564, 559), (580, 578),
                                (566, 595), (502, 585)],
                               [(544, 930), (600, 923), (640, 1004), (609, 1116),
                                (571, 1128), (583, 1013), (542, 984)],
                               [(143, 729), (165, 710), (199, 688), (214, 692),
                                (218, 706), (241, 710), (257, 747), (244, 781),
                                (205, 789), (180, 831), (215, 860), (243, 855),
                                (253, 877), (231, 910), (246, 928), (230, 978),
                                (168, 1009), (141, 996)]]),

    "republic": engraving("work.plato.republic", "PLATO", "THE REPUBLIC",
                          (135, 408, 985, 1313),
                          # Pale rock behind the shadows and sunlit steps.
                          paper=[[(175, 660), (302, 658), (325, 856), (170, 829)],
                                 [(540, 888), (656, 908), (781, 808), (894, 776), (961, 796),
                                  (961, 932), (641, 1116), (527, 1073)]]),

    "nicomachean-ethics": engraving("work.aristotle.nicomachean-ethics", "ARISTOTLE",
                                    ("NICOMACHEAN", "ETHICS"), (144, 425, 985, 1318),
                                    # Light on the path to the Lyceum.
                                    paper=[[(438, 1016), (602, 1016), (788, 994), (906, 957),
                                            (958, 991), (903, 1044), (822, 1098),
                                            (799, 1194), (717, 1241), (634, 1256),
                                            (603, 1271), (521, 1266), (396, 1244)]]),

}


def scene(work_id, author, title, size=730):
    return dict(src=work(work_id).with_suffix(".png"), author=author, title=title,
                palette=WEST, art=dict(isolated=True, size=size))


BOOKS.update({
    "confessions": scene("work.augustine.confessions", "SAINT AUGUSTINE", "CONFESSIONS"),
    "genesis": scene("work.bible.genesis", "ANCIENT ISRAEL", "GENESIS"),
    "mark": scene("work.bible.mark", "ATTRIBUTED TO MARK", ("THE GOSPEL OF", "MARK")),
    "analects": scene("work.confucius.analects", "CONFUCIUS", ("THE", "ANALECTS")),
    "divine-comedy": scene("work.dante.divine-comedy", "DANTE ALIGHIERI", ("THE DIVINE", "COMEDY")),
    "dhammapada": scene("work.dhammapada", "EARLY BUDDHIST TRADITION", ("THE", "DHAMMAPADA")),
    "golden-sayings": scene("work.epictetus.golden-sayings", "EPICTETUS", ("THE GOLDEN", "SAYINGS")),
    "gilgamesh": scene("work.gilgamesh", "SUMER & AKKAD", ("THE EPIC OF", "GILGAMESH")),
    "tao-te-ching": scene("work.laozi.tao-te-ching", "LAOZI", ("THE TAO", "TE CHING")),
    "the-prince": scene("work.machiavelli.the-prince", "NICCOLÒ MACHIAVELLI", ("THE", "PRINCE")),
    "apology-crito-phaedo": scene("work.plato.apology-crito-phaedo", "PLATO", ("APOLOGY, CRITO", "& PHAEDO")),
    "hamlet": scene("work.shakespeare.hamlet", "WILLIAM SHAKESPEARE", "HAMLET"),
    "the-art-of-war": scene("work.sun-tzu.the-art-of-war", "SUN TZU", ("THE ART OF", "WAR")),
    "bhagavad-gita": scene("work.vyasa.bhagavad-gita", "MAHABHARATA", ("THE BHAGAVAD", "GITA")),
})


def variant(base: str, **over) -> dict:
    """Another edition of the same cover — usually just the wording."""
    return dict(BOOKS[base], **over)


BOOKS["meditations-es"] = variant("meditations", author="MARCO AURELIO",
                                  title="MEDITACIONES",
                                  sub="UNA NUEVA TRADUCCIÓN",
                                  foot="EDICIÓN LECTIO 2026")


# ================================================================= tracing

def _components(w, h, ext, core, min_area):
    """Hysteresis + speckle removal: keep a blob only if it reaches the strict threshold."""
    seen = bytearray(w * h)
    keep = bytearray(w * h)
    nb = (-w - 1, -w, -w + 1, -1, 1, w - 1, w, w + 1)
    for i in range(w * h):
        if not ext[i] or seen[i]:
            continue
        comp, q, has_core = [], deque([i]), False
        seen[i] = 1
        while q:
            j = q.popleft()
            comp.append(j)
            has_core = has_core or core[j]
            x = j % w
            for d in nb:
                k = j + d
                if 0 <= k < w * h and not seen[k] and ext[k] and abs(k % w - x) <= 1:
                    seen[k] = 1
                    q.append(k)
        if has_core and len(comp) >= min_area:
            for j in comp:
                keep[j] = 1
    return keep


def trace_ink(img: Image.Image, ink: dict, max_side: int | None = None) -> str:
    """One ink of the artwork -> potrace paths (in the cropped image's own coordinates)."""
    if max_side and max(img.size) > max_side:
        k = max_side / max(img.size)
        img = img.resize((max(1, round(img.width * k)), max(1, round(img.height * k))),
                         Image.LANCZOS)
    w, h = img.size
    rgb = list(img.getdata())
    lum = [(3 * r + 6 * g + b) // 10 for r, g, b in rgb]

    kind = ink["kind"]
    if kind == "dark":
        ext = [v < ink["ext"] for v in lum]
        core = [v < ink["core"] for v in lum]
    elif kind == "light":
        ext = [v > ink["ext"] for v in lum]
        core = [v > ink["core"] for v in lum]
    elif kind == "band":
        # A second ink on warm paper does not separate by hue — the paper is warm too —
        # but it does sit in its own luminance band between the black and the ground.
        clo, chi = ink["core"]
        elo, ehi = ink["ext"]
        core = [clo < v < chi for v in lum]
        ext = [elo < v < ehi for v in lum]
    else:
        raise ValueError(kind)

    keep = _components(w, h, ext, core, ink.get("min_area", 14))
    mask = Image.new("L", (w, h))
    mask.putdata([0 if keep[i] else 255 for i in range(w * h)])
    big = mask.resize((w * 3, h * 3), Image.LANCZOS).filter(ImageFilter.GaussianBlur(1.0))
    binary = big.point(lambda p: 0 if p < 128 else 255).convert("1")

    return potrace(binary, ink.get("simplify", (5, 0.5)))


def trace_engraving(img: Image.Image, ink: str, art: dict) -> str:
    """Separate engraved strokes from the much smoother cloth and printed sun.

    Suppress low-contrast texture in light areas only. Keep the deep shadows even
    where the ink is solid. Interpolate luminance before thresholding so the edges
    of a narrow hatch can fall between pixels, then trace light to dark.
    """
    gray = img.convert("L")
    # Trace from the darkest strokes out to the finer hatching. The proofs have
    # a second, smaller sun. Its smooth surface must disappear even at its edge.
    low = gray.filter(ImageFilter.MinFilter(3))
    high = gray.filter(ImageFilter.MaxFilter(3))
    span = ImageChops.subtract(high, low)
    raw = gray.point(lambda v: 255 if v < 117 else 0).tobytes()
    solid = _components(img.width, img.height, raw, raw, 5)
    marks = Image.frombytes("L", img.size, bytes(solid)).point(lambda v: 255 if v else 0)
    support = marks.filter(ImageFilter.MaxFilter(7))
    fine = ImageChops.darker(span.point(lambda v: 255 if v >= 44 else 0), support)
    field = ImageChops.lighter(marks, fine)
    # Fill paper highlights enclosed by ink, especially faces and folds.
    x0, y0 = art["box"][:2]
    draw = ImageDraw.Draw(field)
    for polygon in art["paper"]:
        draw.polygon([(x - x0, y - y0) for x, y in polygon], fill=255)
    field = field.filter(ImageFilter.GaussianBlur(3)).point(lambda v: 255 if v > 10 else 0)
    field = field.filter(ImageFilter.GaussianBlur(3)).point(lambda v: 255 if v >= 240 else 0)
    border = field.point(lambda v: 0 if v else 1).tobytes()
    clear = _components(img.width, img.height, border, border, 3900)
    field = Image.frombytes("L", img.size, bytes(clear)).point(lambda v: 0 if v else 255)
    field = field.filter(ImageFilter.GaussianBlur(0.75))
    plate = Image.composite(gray.point(lambda v: min(v, 214)), Image.new("L", img.size, 255), field)
    # Fade the cropped edges of the vignette into the ground.
    ramp = Image.new("L", (img.width, 1))
    ramp.putdata([max(0, 185 - 6 * min(x, img.width - 1 - x)) for x in range(img.width)])
    plate = ImageChops.add(plate, ramp.resize(img.size))
    return trace_tones(plate, ink)


def trace_isolated(crop: Image.Image, ink: str) -> str:
    """Keep light fabric and faces opaque, while leaving open sky for the gold disc."""
    gray = crop.convert("L")
    # Close fine gaps between hatch marks before finding the large unprinted areas.
    white = gray.point(lambda value: 255 if value > 246 else 0)
    gaps = white.filter(ImageFilter.MinFilter(7)).filter(ImageFilter.MaxFilter(7))
    air = _components(*gray.size, gaps.tobytes(), gaps.tobytes(), 11000)
    field = Image.frombytes("L", gray.size, bytes(air)).point(lambda v: 0 if v else 255)
    field = field.filter(ImageFilter.GaussianBlur(0.7))
    tone = gray.point(lambda v: 24 + v * 0.75)
    return trace_tones(Image.composite(tone, Image.new("L", gray.size, 255), field), ink)


def trace_tones(plate: Image.Image, ink: str) -> str:
    plate = plate.resize((3 * plate.width, 3 * plate.height), Image.Resampling.LANCZOS)
    layers = []
    for level, color in [(221, "#e5d2af"), (200, "#d5bf9c"), (181, "#c5ab84"),
                         (161, "#ae936e"), (141, "#957c58"), (121, "#7d674a"),
                         (101, "#665139"), (81, "#4c3b29"), (62, "#392e22"), (45, ink)]:
        binary = plate.point(lambda v: 0 if v < level else 255).convert("1")
        layers.append(potrace(binary, (3, 0.22)).replace('fill="#000000"', f'fill="{color}"'))
    return "\n".join(layers)


def potrace(binary: Image.Image, simplify: tuple) -> str:
    with tempfile.TemporaryDirectory() as td:
        bmp, svg = Path(td) / "p.bmp", Path(td) / "p.svg"
        binary.save(bmp)
        # Dense tonal art traces to a lot of path data; `simplify` trades detail for size.
        turd, opttol = simplify
        subprocess.run(["potrace", "-s", "--turdsize", str(turd), "--alphamax", "1.0",
                        "--opttolerance", str(opttol), str(bmp), "-o", str(svg)], check=True)
        traced = svg.read_text()
    return traced[traced.index("<g transform"):traced.rindex("</g>") + 4]


# ================================================================= drawing

def leaf(cx, cy, rx, ry, angle, fill) -> str:
    return (f'<ellipse cx="0" cy="0" rx="{rx:.1f}" ry="{ry:.1f}" fill="{fill}" '
            f'transform="translate({cx:.1f} {cy:.1f}) rotate({angle:.1f})"/>')


def laurel(cx, cy, span, fill) -> str:
    """Two branches sweeping up and outward from a common stem."""
    out = []
    for side in (-1, 1):
        x0, y0 = cx, cy
        x1, y1 = cx + side * span * 0.26, cy - span * 0.06
        x2, y2 = cx + side * span * 0.48, cy - span * 0.30
        out.append(f'<path d="M{x0:.1f} {y0:.1f} Q{x1:.1f} {y1:.1f} {x2:.1f} {y2:.1f}" '
                   f'fill="none" stroke="{fill}" stroke-width="{span*0.011:.1f}" '
                   f'stroke-linecap="round"/>')
        for i in range(6):
            t = 0.22 + 0.78 * i / 5
            bx = (1 - t) ** 2 * x0 + 2 * (1 - t) * t * x1 + t ** 2 * x2
            by = (1 - t) ** 2 * y0 + 2 * (1 - t) * t * y1 + t ** 2 * y2
            tx = 2 * (1 - t) * (x1 - x0) + 2 * t * (x2 - x1)
            ty = 2 * (1 - t) * (y1 - y0) + 2 * t * (y2 - y1)
            ang = math.degrees(math.atan2(ty, tx)) - side * 48
            half = span * (0.075 - 0.022 * t)
            a = math.radians(ang)
            out.append(leaf(bx + math.cos(a) * half, by + math.sin(a) * half,
                            half, half * 0.33, ang, fill))
    return "".join(out)


def palmette(cx, cy, span, fill) -> str:
    """A small spread fan — the tail-piece under a subtitle."""
    out = [f'<path d="M{cx-span*0.5:.1f} {cy:.1f} Q{cx:.1f} {cy+span*0.10:.1f} '
           f'{cx+span*0.5:.1f} {cy:.1f}" fill="none" stroke="{fill}" '
           f'stroke-width="{span*0.022:.1f}" stroke-linecap="round"/>']
    for i in range(5):
        f = (i - 2) / 2
        ang = -90 + f * 46
        a = math.radians(ang)
        half = span * (0.20 - 0.05 * abs(f))
        out.append(leaf(cx + f * span * 0.19 + math.cos(a) * half,
                        cy + math.sin(a) * half, half, half * 0.30, ang, fill))
    return "".join(out)


def fleuron(cx, cy, size, fill, flip=1) -> str:
    out = [leaf(cx, cy + flip * size * 0.95, size * 0.95, size * 0.20, 90, fill)]
    for side in (-1, 1):
        out.append(leaf(cx + side * size * 0.26, cy + flip * size * 0.40,
                        size * 0.46, size * 0.16, 90 + side * flip * 26, fill))
    return "".join(out)


def star(cx, cy, r, fill, points=4) -> str:
    pts = []
    for i in range(points * 2):
        a = math.radians(i * 180 / points - 90)
        rad = r if i % 2 == 0 else r * 0.22
        pts.append(f"{cx + rad * math.cos(a):.1f},{cy + rad * math.sin(a):.1f}")
    return f'<polygon points="{" ".join(pts)}" fill="{fill}"/>'


def rule(x1, y1, x2, y2, color, width) -> str:
    return (f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
            f'stroke="{color}" stroke-width="{width}"/>')


def fit(text: str, size: float, track: float, max_w: float) -> float:
    """Shrink a line until it fits the block. Nothing on a cover may run off the board."""
    n = max(1, len(text))
    est = n * size * 0.62 + track * (n - 1)
    return size if est <= max_w else size * max_w / est


def caps(text, y, size, fill, track, weight="400") -> str:
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    cx = W / 2 + float(track) / 2      # letter-spacing adds a trailing gap; take half back
    return (f'<text x="{cx:.1f}" y="{y}" text-anchor="middle" fill="{fill}" '
            f'font-family="New York, Iowan Old Style, Palatino, Georgia, serif" '
            f'font-size="{size}" font-weight="{weight}" letter-spacing="{track}" '
            f'>{text}</text>')


# ================================================================= assembly

def edition(book: dict) -> str:
    """Place the original six motifs and the new plates on the same grid."""
    art = book["art"]
    img = Image.open(book["src"]).convert("RGB")
    if art.get("isolated"):
        box = img.convert("L").point(lambda v: 255 if v < 182 else 0).getbbox()
        if box is None:
            raise ValueError(f"No engraved lines in {book['src']}")
        crop = img.crop((box[0] - 4, box[1] - 4, box[2] + 4, box[3] + 4))
        width = art["size"] * crop.width / max(crop.size)
        y = 896
        paths = trace_isolated(crop, WEST["ink"])
    else:
        crop = img.crop(art["box"])
        # Leave space at both ends of the taller bust and spear.
        width = min(art["width"], 780 * crop.width / crop.height)
        y = min(900, max(850 + art.get("dy", 0), 514 + width * crop.height / crop.width / 2))
        if "paper" in art:
            paths = trace_engraving(crop, WEST["ink"], art)
        else:
            paths = "".join(trace_ink(crop, layer).replace(
                'fill="#000000"', 'fill="' + book["palette"][layer["color"]] + '"')
                for layer in art["inks"])
    scale = width / (crop.width * 3)
    left, top = (W - width) / 2, y - width * crop.height / crop.width / 2
    art_svg = f'<g transform="translate({left:.1f} {top:.1f}) scale({scale:.5f})">\n{paths}\n</g>'
    return frame(book["author"], book["title"], art_svg)


def render(book: dict) -> str:
    pal = dict(book["palette"])
    pal.setdefault("accent", pal["ink"])
    pal.setdefault("disc_hatch", "#8a7448")
    C = lambda k: pal[k]
    L = LAYOUT

    art = book.get("art")
    if art:
        img = Image.open(book["src"]).convert("RGB")
        crop = img.crop(art["box"])
        aw = art["width"]
        ah = aw * crop.height / crop.width
        ax = W / 2 - aw / 2
        ay = L["disc"]["cy"] + art.get("dy", 0) - ah / 2
        # trace_ink may work at a reduced resolution; the paths come back in that space.
        eff_w = crop.width
        ms = art.get("max_side")
        if ms and max(crop.size) > ms:
            eff_w = round(crop.width * ms / max(crop.size))
        scale = aw / (eff_w * 3)

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" '
           f'width="{W}" height="{H}">',
           f'''<defs>
  <radialGradient id="ground" cx="50%" cy="44%" r="72%">
    <stop offset="0%" stop-color="{C('paper_lit')}"/>
    <stop offset="62%" stop-color="{C('paper')}"/>
    <stop offset="100%" stop-color="{C('paper_edge')}"/>
  </radialGradient>
</defs>''',
           f'<rect width="{W}" height="{H}" fill="url(#ground)"/>',
           f'<rect x="46" y="46" width="{W-92}" height="{H-92}" fill="none" '
           f'stroke="{C("rule")}" stroke-width="2.4"/>',
           f'<rect x="59" y="59" width="{W-118}" height="{H-118}" fill="none" '
           f'stroke="{C("rule")}" stroke-width="0.9" stroke-opacity="0.75"/>']

    # medallion, then the traced motif over it
    d = L["disc"]
    out.append(f'<circle cx="{d["cx"]}" cy="{d["cy"]}" r="{d["r"]}" fill="{C("disc")}"/>')
    if not art:
        # A shell with no artwork yet: the medallion carries the mark instead, so the card
        # reads as a quiet member of the set rather than a hole in the shelf.
        out.append(star(W / 2, d["cy"], 62, C("gold")))
        out.append(f'<circle cx="{W/2}" cy="{d["cy"]}" r="{d["r"]*0.62:.0f}" fill="none" '
                   f'stroke="{C("gold")}" stroke-width="1.1" stroke-opacity="0.5"/>')
    if art and art.get("clip"):
        out.append(f'<clipPath id="med"><circle cx="{d["cx"]}" cy="{d["cy"]}" '
                   f'r="{d["r"]}"/></clipPath><g clip-path="url(#med)">')
    if art:
        out.append(f'<g transform="translate({ax:.1f} {ay:.1f}) scale({scale:.5f})">')
        if "paper" in art:
            out.append(trace_engraving(crop, C("ink"), art))
        else:
            for ink in art["inks"]:           # first ink first: it sits underneath
                out.append(trace_ink(crop, ink, art.get("max_side"))
                           .replace('fill="#000000"', f'fill="{C(ink["color"])}"'))
        out.append('</g>')
        if art.get("clip"):
            out.append('</g>')

    # the rails
    r = L["rails"]
    for x in r["x"]:
        out.append(rule(x, r["y"][0], x, r["y"][1], C("gold"), 1.6))
        out.append(fleuron(x, r["y"][0], 30, C("gold"), flip=-1))
        out.append(fleuron(x, r["y"][1], 30, C("gold"), flip=1))

    # author, star, title
    a = L["author"]
    if book["author"]:          # an anonymous work simply has no author line
        out.append(caps(book["author"], a["y"],
                        fit(book["author"], a["size"], a["track"], 780),
                        C("ink"), a["track"]))
    st = L["star"]
    x1, x2, x3, x4 = st["rules"]
    out.append(rule(x1, st["y"], x2, st["y"], C("rule"), 1.4))
    out.append(rule(x3, st["y"], x4, st["y"], C("rule"), 1.4))
    out.append(star(W / 2, st["y"], st["r"], C("rule")))

    title = book["title"]
    if isinstance(title, str):
        t = L["title"]
        size = fit(title, t["size"], t["track"], 900)
        out.append(caps(title, t["y"], size, C("ink"), t["track"], weight="500"))
    else:
        t = L["title2"]
        size = min(fit(line, t["size"], t["track"], 900) for line in title)
        # Tall first lines need clearance beneath the lower point of the star.
        first, second = t["y"]
        first = max(first, st["y"] + st["r"] + book.get("title_clearance", 0) * size)
        for line, y in zip(title, (first, second)):
            out.append(caps(line, y, size, C("ink"), t["track"], weight="500"))

    # foot
    sub, ru, la, fo = L["sub"], L["rule"], L["laurel"], L["foot"]
    out.append(caps(book.get("sub", sub["t"]), sub["y"], sub["size"], C("ink"), sub["track"]))
    out.append(rule(ru["x"][0], ru["y"], ru["x"][1], ru["y"], C("rule"), ru["w"]))
    out.append(laurel(W / 2, la["y"], la["span"], C("gold")))
    out.append(caps(book.get("foot", fo["t"]), fo["y"], fo["size"], C("gold"), fo["track"]))

    out.append('</svg>')
    return "\n".join(out) + "\n"


def main() -> int:
    want = sys.argv[1:] or [k for k in BOOKS if k != "meditations-es"]
    for slug in want:
        if slug not in BOOKS:
            print(f"no recipe for {slug}; have {', '.join(BOOKS)}", file=sys.stderr)
            return 2
        out = HERE / f"{slug}.svg"
        out.write_text((render if slug == "meditations-es" else edition)(BOOKS[slug]))
        print(f"{out.relative_to(ROOT)}  ({out.stat().st_size/1024:.0f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
