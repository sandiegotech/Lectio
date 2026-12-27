#!/usr/bin/env python3
"""The mechanical gate: what a script can check in every Lectio edition in the bundle.

    python3 tools/review/gate.py            # table, then each finding
    python3 tools/review/gate.py --quiet    # table only; exit 1 if any edition fails

It reads content/, so run `python3 -m pipeline.build` first. A FAIL is something that must
not ship (apparatus printed as text, markup, a broken or empty paragraph, a section missing).
A NOTE is something for the editor to look at (mixed quote marks, an old word). It does not
judge the translation. That is review/METHOD.md and the editor's read.
"""
import glob, json, os, re, sys

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")

FAIL = [
    ("apparatus", re.compile(r"\[(?:Trans|Translator|Editor|Ed\.|Note|Greek|Sic|Footnote|\d+)\b|Trans(?:lator's|\.)? note|^\s*(?:Sources? cited|Footnotes?)\b|\bibid\.", re.I)),
    ("markup", re.compile(r"\*\*|^#{1,4} |`|</?[a-z][a-z0-9]*\b[^>]*>|&[a-z]+;|&#\d+;")),
    ("model talk", re.compile(r"\bAs an AI\b|\bI (?:cannot|can't) (?:translate|provide)\b|^Here is (?:the|a|my) (?:translation|rendering|modern|revised|text)\b|^(?:Translation|Modern English|Paragraph \d+):", re.I)),
    ("bad character", re.compile("[\ufffd\u0000-\u0008\u000b\u000c\u000e-\u001f]")),
    ("unfinished", re.compile(r"\bTODO\b|\bTK\b|\?\?\?|\blorem ipsum\b", re.I)),
]
NOTE = [
    ("square bracket", re.compile(r"[\[\]]")),
    ("old word", re.compile(r"\b(?:thee|thou|thy|thine|hath|doth|dost|hast|wouldst|shouldst|canst|yonder|whence|whither|verily|forsooth|methinks|betwixt)\b", re.I)),
    ("spacing", re.compile(r"  +|\s[,.;:!?](?:\s|$)|\(\s|\s\)")),
    ("ellipsis dots", re.compile(r"\. \. \.|\.\.\.")),
]


def findings(ed, base_sections):
    fail, note, stats = [], [], {"straight": 0, "curly": 0, "spaced_dash": 0, "closed_dash": 0}
    secs = ed["sections"]
    if not secs:
        fail.append(("", "no sections"))
    if base_sections and len(secs) != base_sections:
        fail.append(("", "%d sections, the older edition has %d" % (len(secs), base_sections)))
    for s in secs:
        segs = [g for g in s["segments"] if g.get("kind") != "omit"]
        where = s["label"]
        if not segs:
            fail.append((where, "no paragraphs"))
        prev = None
        for g in segs:
            t, at = g["text"], "%s %s" % (where, g["id"].rsplit(".", 1)[-1])
            if not t.strip():
                fail.append((at, "empty paragraph")); continue
            if t != t.strip():
                note.append((at, "leading or trailing space"))
            if t == prev and len(t) > 40:
                fail.append((at, "repeats the paragraph before it"))
            prev = t
            for name, rx in FAIL:
                m = rx.search(t)
                if m:
                    fail.append((at, "%s: %s" % (name, t[max(0, m.start() - 30):m.end() + 30].replace("\n", " "))))
            for name, rx in NOTE:
                m = rx.search(t)
                if m:
                    note.append((at, "%s: %s" % (name, t[max(0, m.start() - 30):m.end() + 30].replace("\n", " "))))
            if t.rstrip()[-1:] not in ".!?:;\"'”’)—…,":       # verse lines may end bare; prose should not
                if ed.get("form") != "verse" and "\n" not in t and len(t) > 60 and not re.match(r"^[A-Z .'’]+$", t):
                    note.append((at, "ends without punctuation: …%s" % t[-40:]))
            stats["straight"] += t.count('"'); stats["curly"] += t.count("“") + t.count("”")
            stats["spaced_dash"] += t.count(" — "); stats["closed_dash"] += len(re.findall(r"\S—\S", t))
            for o, c in (("“", "”"), ("(", ")")):
                if t.count(o) != t.count(c) and abs(t.count(o) - t.count(c)) > 1:
                    note.append((at, "unbalanced %s %s (%d, %d)" % (o, c, t.count(o), t.count(c))))
            if t.count('"') % 2 and t.count('"') > 1 and "\n" not in t:
                pass      # a speech that runs on into the next paragraph opens without closing
    if stats["straight"] > 20 and stats["curly"] > 20:
        note.append(("", "mixed quote marks: %d straight, %d typographic" % (stats["straight"], stats["curly"])))
    if stats["spaced_dash"] > 5 and stats["closed_dash"] > 5:
        note.append(("", "mixed dashes: %d spaced, %d closed up" % (stats["spaced_dash"], stats["closed_dash"])))
    return fail, note, stats


def main():
    quiet = "--quiet" in sys.argv
    rows, detail, failed = [], [], 0
    for wdir in sorted(glob.glob(os.path.join(ROOT, "content/works/*"))):
        work = json.load(open(os.path.join(wdir, "work.json")))
        eds = {os.path.basename(f)[:-5]: json.load(open(f)) for f in glob.glob(os.path.join(wdir, "editions/*.json"))}
        lectio = [k for k in eds if k.startswith("lectio-")]
        if not lectio:
            continue
        ed = eds[lectio[0]]
        default = eds.get(work["defaultEditionId"].rsplit(".", 1)[-1])
        base = [len(e["sections"]) for k, e in eds.items() if not k.startswith("lectio-") and e.get("language") == "en"]
        fail, note, st = findings(ed, max(base) if base else 0)
        if not os.path.exists(os.path.join(wdir, "cover.jpg")):
            fail.append(("", "no cover.jpg"))
        if not ed.get("provenance", {}).get("aiModel"):
            fail.append(("", "no model recorded in provenance"))
        words = sum(len(g["text"].split()) for s in ed["sections"] for g in s["segments"])
        failed += bool(fail)
        rows.append((work["title"][:30], len(ed["sections"]), words, len(fail), len(note),
                     "curly" if st["curly"] > st["straight"] else "straight",
                     "Lectio" if default is ed else "older"))
        detail.append((work["title"], fail, note))
    print("%-30s %5s %8s %5s %5s  %-8s %s" % ("work", "sect", "words", "FAIL", "note", "quotes", "opens on"))
    for r in rows:
        print("%-30s %5d %8d %5d %5d  %-8s %s" % r)
    if not quiet:
        for title, fail, note in detail:
            if fail or note:
                print("\n## %s" % title)
            for at, msg in fail:
                print("  FAIL  %s  %s" % (at, msg))
            for at, msg in note[:12]:
                print("  note  %s  %s" % (at, msg))
            if len(note) > 12:
                print("  note  … and %d more" % (len(note) - 12))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
