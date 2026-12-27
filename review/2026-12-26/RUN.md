# Run 2026-12-26: three books ingested, every edition checked again

Done in one session, before the launch build.

## The three launch books

*Apology, Crito & Phaedo*, *The Art of War* and *The Golden Sayings* were drafted and
corrected on 2026-11-17 (`review/2026-11-17/<slug>/`, moved there from `drafts/`: reports,
`APPLIED*.md`, `STYLE.md`, `SOURCES.md`). Today they were ingested:

- Recipes in `pipeline/recipes.py` for the older editions: Jowett 1892 (cut at the same ten
  joints as the Lectio), Giles 1910 with his commentary stripped and the count of sayings
  checked per chapter, Crossley 1903 by saying number.
- The Lectio text moved to `pipeline/modern/<slug>.json`, model `claude-fable-5-2`.
- Covers are interim, taken from the shelf art. The original-language texts are not bundled.
- `applied.json` in each review folder lists the sections whose fixes were already in the
  draft, so the queue counts them clear.
- Page copy in `catalog/pages/`; the site check passes with 20 books.

The bundle holds 20 works. No segment id of a published edition changed.

## Every edition, checked again

1. **Mechanical gate**, new: `python3 tools/review/gate.py`. Twenty Lectio editions, no
   failures. Notes it leaves for the editor: quote marks are typographic in five works and
   straight in fifteen (the house-style pass in PLAN.md part 1 is still to do); bracketed
   lines in Gilgamesh (lost lines), Mark 16 (the ending) and Hamlet (stage directions) are
   intended.
2. **Proof read of every applied fix.** The 2,208 fixes of 2026-11-17 went in by find and
   replace and had not been read in place. Four Opus readers read 2,100 of them in their
   sentences (the rest could not be located by their new wording, because a later pass
   changed it again). They flagged 30. Eighteen were plain defects, a sentence that no
   longer parsed or a pronoun pointing at the wrong person, and are applied
   (`<slug>/patch.json`, nine works, each stamped revised 2026-12-26). Twelve are choices
   and are left in `<slug>/for-the-editor.md`.
3. **In the app.** Each of the 20 books opened in the simulator and the app stayed running.

## Not done

- No one has re-read the editions whole. That is the editor's read.
- The roughly 190 fixes that could not be located were not proof read.
- The house-style pass (one kind of quote mark everywhere).
- Proper cover masters for the three new books and the three Eastern works.
- Eighteen short paragraphs of *The Golden Sayings* were made without the Greek (SOURCES.md).
