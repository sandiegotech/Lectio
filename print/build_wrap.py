#!/usr/bin/env python3
"""The wraparound cover a print-on-demand press wants: back, spine and front on one sheet.

    python3 print/build_wrap.py meditations --pages 161
    python3 print/build_wrap.py iliad --pages 489 --paper white

The front is the vector master in covers/<slug>.svg, untouched. The parchment and its linen
run on through the spine, the back and the bleed, so a spine that lands a little off (the
press allows itself 1/16 in) shows no edge. The back leaves the lower corner by the spine
clear: that is where the press puts the barcode.

Units are the covers' own, 200 to the inch. Output is print/out/kdp-<slug>-cover.pdf.
"""

import argparse
import json
import math
import subprocess
import sys
from html import escape
from pathlib import Path

from PIL import ImageFont

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = HERE / "out"
sys.path.insert(0, str(HERE / "covers"))
from edition_frame import linen, star  # noqa: E402

U = 200            # units per inch
W, H = 1100, 1700  # one cover at trim, 5.5 x 8.5 in
BLEED = 25         # 0.125 in
# Inches of spine per page, as the press publishes them.
PAPER = {"cream": 0.0025, "white": 0.002252}

SUPP = Path("/System/Library/Fonts/Supplemental")
BASK = SUPP / "Baskerville.ttc"

# What the back says. The headline is the book in a line; the two paragraphs are the book
# and the edition. Plain words: this is read standing in a shop.
BACK = {
    "meditations": dict(
        work="work.marcus-aurelius.meditations", author="MARCUS AURELIUS", title="MEDITATIONS",
        head="The private notebook of a Roman emperor.",
        book="Marcus Aurelius wrote these notes for himself, on campaign and at court, to "
             "steady his own mind. He never meant them to be read. They are still the plainest "
             "guide we have to duty, to death, and to living well.",
        edition="This is the Lectio Edition: a new translation in clear modern English, built "
                "from the classic English versions and checked against the Greek, so the book "
                "reads the way Marcus wrote it, plainly and to the point.",
    ),
    "iliad": dict(
        work="work.homer.iliad", author="HOMER", title="THE ILIAD",
        head="The oldest story of war in the West.",
        book="A few weeks in the tenth year of the Trojan War. Achilles quarrels with his king "
             "and leaves the fight, and everyone pays for it. Homer’s poem is about rage, "
             "honor, grief, and the certainty of death.",
        edition="This is the Lectio Edition: the whole poem in clear modern prose, built from "
                "the classic English translations and checked against the Greek. It keeps "
                "Homer’s speed and drops the archaism.",
    ),
    "odyssey": dict(
        work="work.homer.odyssey", author="HOMER", title="THE ODYSSEY",
        head="The long way home.",
        book="The war at Troy is over. Odysseus spends ten years trying to get back to Ithaca, "
             "past monsters, gods and his own curiosity, to a wife and son who have waited "
             "twenty. It is the first great adventure and the first great homecoming.",
        edition="This is the Lectio Edition: the whole poem in clear modern prose, built from "
                "the classic English translations and checked against the Greek. It keeps the "
                "pace of the voyage and the warmth of the return.",
    ),
}
SERIES = ("Lectio brings the classics into clear, modern English. Every volume is freely "
          "available to readers everywhere.")
FUNDS = ("Print sales support the San Diego Institute of Technology, a nonprofit building "
         "a four-year college where artists and engineers learn, create, and work together.")


def wrap(text, size, width, italic=False):
    """Break text into lines no wider than `width` units, measured in Baskerville."""
    font = ImageFont.truetype(str(BASK), 100, index=2 if italic else 0)
    lines, cur = [], ""
    for word in text.split():
        trial = (cur + " " + word).strip()
        if font.getlength(trial) * size / 100 <= width or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    return lines + [cur]


def para(text, x, y, size, lead, width, fill="#30251b", italic=False):
    out = []
    for line in wrap(text, size, width, italic):
        style = ' font-style="italic"' if italic else ""
        out.append(f'<text x="{x}" y="{y}" text-anchor="middle" fill="{fill}" '
                   f'font-family="Baskerville, serif" font-size="{size}"{style}>'
                   f'{escape(line)}</text>')
        y += lead
    return "\n".join(out), y


def rule(cx, y, length, gap):
    return (f'<path d="M{cx - length} {y}H{cx - gap}M{cx + gap} {y}H{cx + length}" '
            f'stroke="#977035" stroke-width="1.7"/>')


def front_parts(slug):
    """The front master without its wrapper, its defs or its two ground fills."""
    s = (HERE / "covers" / f"{slug}.svg").read_text()
    body = s[s.index("</defs>") + len("</defs>"):s.rindex("</svg>")]
    for ground in ('<path d="M0 0H1100V1700H0Z" fill="url(#paper)"/>',
                   '<path d="M0 0H1100V1700H0Z" fill="url(#linen)"/>'):
        assert ground in body, f"{slug}: cover ground not found"
        body = body.replace(ground, "", 1)
    return body


def build(slug, pages, paper):
    b = BACK[slug]
    pages += pages % 2                      # the press binds an even count
    spine = round(pages * PAPER[paper] * U, 1)
    tw, th = BLEED + W + spine + W + BLEED, H + 2 * BLEED
    xb, xs, xf = BLEED, BLEED + W, BLEED + W + spine   # left edges: back, spine, front
    half = spine / 2 + 1                                # the two grounds meet mid-spine

    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {tw} {th}" '
         f'width="{tw}" height="{th}">',
         '<defs>',
         # The front's own radial ground, restated in user space so it can run past the trim.
         '<radialGradient id="paper" gradientUnits="userSpaceOnUse" cx=".53" cy=".43" r=".74" '
         f'gradientTransform="scale({W} {H})">'
         '<stop stop-color="#ebd9b2"/><stop offset=".72" stop-color="#dfc9a1"/>'
         '<stop offset="1" stop-color="#cdb288"/></radialGradient>',
         '<linearGradient id="sun" x2=".15" y2="1"><stop stop-color="#ba8a45"/>'
         '<stop offset=".52" stop-color="#cfa768"/><stop offset="1" stop-color="#d6b67a"/>'
         '</linearGradient>',
         linen(), '</defs>']
    ground = (f'<rect x="{-half}" y="{-BLEED}" width="{half + W + BLEED}" height="{th}" '
              'fill="url(#paper)"/>')
    o.append(f'<g transform="translate({xf} {BLEED})">{ground}</g>')
    o.append(f'<g transform="translate({xb + W} {BLEED}) scale(-1 1)">{ground}</g>')
    o.append(f'<rect width="{tw}" height="{th}" fill="url(#linen)"/>')

    # Front: the master, placed at the trim.
    o.append(f'<g transform="translate({xf} {BLEED})">{front_parts(slug)}</g>')

    # Back.
    cx, width = W / 2, 760
    back = [rule(cx, 220, 138, 39), star(cx, 220, 21)]
    t, y = para(b["head"], cx, 372, 58, 74, width, "#241e17", italic=True)
    back.append(t)
    y += 34
    for text in (b["book"], b["edition"]):
        t, y = para(text, cx, y, 34, 52, width)
        back.append(t)
        y += 30
    back += [rule(cx, y + 6, 110, 30), star(cx, y + 6, 12)]
    y += 78
    for text in (SERIES, FUNDS):
        t, y = para(text, cx, y, 27, 40, width, "#513621", italic=True)
        back.append(t)
        y += 22
    last = y - 22 - 40          # baseline of the last line set
    assert last < 1370, f"{slug}: back copy runs into the barcode ({last})"
    # Imprint, lower left; the lower right (2 x 1.2 in by the spine) is the barcode's.
    back.append(f'<text x="112" y="1560" fill="#644424" font-family="Baskerville, serif" '
                f'font-size="39" letter-spacing="9">LECTIO</text>')
    back.append(f'<text x="112" y="1606" fill="#644424" font-family="Baskerville, serif" '
                f'font-size="24" letter-spacing="2">San Diego Institute of Technology</text>')
    o.append(f'<g transform="translate({xb} {BLEED})">{"".join(back)}</g>')

    # Spine: reads top to bottom. Type stays 1/16 in clear of each fold.
    room = spine - 2 * 12.5
    if room >= 30:
        size = min(64, room * 0.82)
        mid = xs + spine / 2
        base = size * 0.34          # drop the baseline so the caps sit on the centre line
        sp = [f'<g transform="translate({mid - base} {BLEED}) rotate(90)">',
              f'<text x="150" y="0" fill="#513621" font-family="Baskerville, serif" '
              f'font-size="{size * .62:.1f}" letter-spacing="{size * .14:.1f}">'
              f'{escape(b["author"])}</text>',
              f'<text x="{H / 2}" y="0" text-anchor="middle" fill="#241e17" '
              f'font-family="Big Caslon, serif" font-size="{size:.1f}" '
              f'letter-spacing="{size * .12:.1f}">{escape(b["title"])}</text>',
              f'<text x="{H - 150}" y="0" text-anchor="end" fill="#644424" '
              f'font-family="Baskerville, serif" font-size="{size * .62:.1f}" '
              f'letter-spacing="{size * .14:.1f}">LECTIO</text>',
              '</g>']
        o.append("".join(sp))
    o.append("</svg>\n")

    OUT.mkdir(parents=True, exist_ok=True)
    svg = OUT / f"kdp-{slug}-cover.svg"
    typ = OUT / f"kdp-{slug}-cover.typ"
    pdf = OUT / f"kdp-{slug}-cover.pdf"
    svg.write_text("\n".join(o))
    wi, hi = tw / U, th / U
    typ.write_text(f'#set page(width: {wi}in, height: {hi}in, margin: 0pt)\n'
                   f'#image("{svg.name}", width: 100%, height: 100%)\n')
    r = subprocess.run(["typst", "compile", "--root", str(ROOT), str(typ), str(pdf)],
                       capture_output=True, text=True)
    if r.returncode:
        sys.stderr.write(r.stdout + r.stderr)
        return r.returncode
    print(json.dumps({"cover": str(pdf), "pages": pages, "paper": paper,
                      "spine_in": round(spine / U, 4), "width_in": round(wi, 4),
                      "height_in": hi}))
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("slug", choices=sorted(BACK))
    ap.add_argument("--pages", type=int, required=True, help="page count of the interior PDF")
    ap.add_argument("--paper", choices=sorted(PAPER), default="cream")
    a = ap.parse_args()
    raise SystemExit(build(a.slug, a.pages, a.paper))
