"""Parchment frame shared by all twenty Lectio print and app covers."""

from html import escape
import math
import random


def linen():
    rand = random.Random(33)
    out = ['<pattern id="linen" patternUnits="userSpaceOnUse" width="126" height="126">']
    for ink, alpha in [("#583a20", 0.105), ("#fffcdf", 0.19)]:
        d = []
        for i in range(950):
            x, y = [126 * rand.random() for _ in range(2)]
            l = rand.uniform(0.6, 3.7)
            dx, dy = (l, 0.3) if rand.random() > 0.4 else (-0.2, l)
            d.append(f"M{x:.1f} {y:.1f}l{dx:.1f} {dy:.1f}")
        out.append(
            f'<path d="{"".join(d)}" stroke="{ink}" stroke-width=".95" stroke-opacity="{alpha}"/>'
        )
    return "".join(out) + "</pattern>"


def txt(t, y, size, tracking, fill="#30251b", font="Baskerville"):
    return f'<text x="{550 + tracking / 2}" y="{y}" text-anchor="middle" fill="{fill}" font-family="{font}, serif" font-size="{size}" letter-spacing="{tracking}">{escape(t)}</text>'


def star(x, y, r):
    vertices = []
    for i in range(16):
        a = i * math.pi / 8
        rad = r * (0.25 if i % 2 else 0.68 if i % 4 else 1)
        vertices.append(f"{x + rad * math.cos(a):.2f},{y + rad * math.sin(a):.2f}")
    return '<polygon points="' + " ".join(vertices) + '" fill="#906631"/>'


def corner(x, y, sx, sy):
    return f'<g transform="translate({x} {y}) scale({sx} {sy})" fill="none" stroke="#8d6633"><path d="M0 100V0H100M0 53H53V0M0 37H36V16H17V25H27M53 15H72V0M15 53V72H0" stroke-width="2.5"/></g>'


def rule(y, length, gap):
    return f'<path d="M{550 - length} {y}H{550 - gap}M{550 + gap} {y}H{550 + length}" stroke="#977035" stroke-width="1.7"/>'


def sprig(reverse):
    leaves = ""
    for i in range(5):
        t = i / 5
        x = 17 + 91 * t
        y = -2 - 11 * t - 24 * t * t
        leaves += f'<g fill="#89602d" transform="translate({x} {y}) rotate({-8 - 26 * t}) scale({1 - 0.07 * i})"><path d="M0 0Q5 -19 21 -22Q17 -5 0 0M7 0Q19 -4 35 9Q16 11 7 0"/></g>'
    return (
        f'<g transform="translate(550 1472) scale({reverse} 1)"><path fill="none" stroke="#89602d" stroke-width="2.4" d="M0 0Q75 -5 122 -46"/>'
        + leaves
        + '<path d="M104 -33Q114 -51 139 -58Q126 -37 104 -33" fill="#89602d"/></g>'
    )


BASE = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1100 1700" width="1100" height="1700">
<defs>
<radialGradient id="paper" cx=".53" cy=".43" r=".74">
<stop stop-color="#ebd9b2"/><stop offset=".72" stop-color="#dfc9a1"/><stop offset="1" stop-color="#cdb288"/></radialGradient>
<linearGradient id="sun" x2=".15" y2="1">
<stop stop-color="#ba8a45"/><stop offset=".52" stop-color="#cfa768"/><stop offset="1" stop-color="#d6b67a"/></linearGradient>
{linen()}</defs>
<path d="M0 0H1100V1700H0Z" fill="url(#paper)"/>
<path d="M0 0H1100V1700H0Z" fill="url(#linen)"/><rect x="41" y="41" width="1018" height="1618" fill="none" stroke="#775329" stroke-width="3"/>
<rect x="56" y="56" width="988" height="1588" fill="none" stroke="#926938" stroke-width="1.5"/>"""


# Cap heights keep a common baseline. Tracking is adjusted for the long lines.
TITLES = {
    "AENEID": (160, 14),
    "REPUBLIC": (134, 14),
    "ETHICS": (154, 14),
    "MEDITATIONS": (98, 9),
    "CONFESSIONS": (98, 9),
    "ODYSSEY": (154, 14),
    "GILGAMESH": (115, 12),
    "ANALECTS": (130, 14),
    "DHAMMAPADA": (95, 9),
    "TE CHING": (137, 14),
    "& PHAEDO": (129, 12),
}


def frame(author, title, art):
    if isinstance(title, str) and title.startswith("THE "):
        title = ("THE", title[4:])
    first, last = title if isinstance(title, tuple) else ("", title)
    size, tracking = TITLES.get(last, (156, 14))
    author_size, spacing = (38, 8) if len(author) > 20 else (41, 11) if len(author) > 15 else (45, 14)
    out = [BASE]
    for x in (56, 1044):
        for y in (56, 1644):
            out.append(corner(x, y, 1 if x == 56 else -1, 1 if y == 56 else -1))
    out += [txt(author, 166, author_size, spacing, "#513621"), rule(220, 138, 39), star(550, 220, 21)]
    if first:
        out.append(txt(first, 313, 59 if first == "THE" else 65, 11))
    out += [
        txt(last, 467 if first else 410, size, tracking, "#241e17", "Big Caslon"),
        '<circle cx="550" cy="848" r="313" fill="url(#sun)"/>'
        '<circle cx="550" cy="848" r="313" fill="url(#linen)"/>'
        '<circle cx="550" cy="848" r="325" fill="none" stroke="#b48540" stroke-width="2"/>',
        art,
        txt("A NEW TRANSLATION", 1373, 35, 10, "#4c341b"),
        sprig(1),
        sprig(-1),
        star(550, 1441, 12),
        txt("LECTIO EDITION  2026", 1559, 39, 9, "#644424"),
        "</svg>",
    ]
    return "\n".join(out) + "\n"
