# audio — the recordings

The third edition of every work, after the reader and the printed book: a recording of the
Lectio edition, read aloud.

**No audio files live in this repo.** A recording is 100–400 MB per work; git is the wrong
place for it and it is the wrong thing to ship inside the app. What lives here is the part
that is text: how a recording was made, what is in it, and where to find it.

```
audio/
  README.md
  <workId>/
    manifest.json     # the recording's contract with the app — committed
    script/           # anything editorial the recording was made from — committed
```

Masters (`.wav`) stay outside the repo; delivery copies (`.m4a`) go to whichever host the
app downloads from. `audio/**/media/` is gitignored so a stray file cannot be committed by
accident.

## The manifest

Each work has one manifest. The app reads a generated catalog of released tracks. It anchors the audio to the same
segment ids the reader and the printed book use, so a listener's position is a reader's
position:

```json
{
  "workId": "work.marcus-aurelius.meditations",
  "editionId": "edition.meditations.lectio-modern",
  "narrator": "…",
  "recorded": "2026-08",
  "provenance": { "…": "same honesty rules as an edition: who or what read it" },
  "tracks": [
    {
      "sectionId": "edition.meditations.lectio-modern.book-01",
      "file": "book-01.m4a",
      "bytes": 18234112,
      "duration": 1284.5,
      "sha256": "…",
      "marks": [{ "segmentId": "…seg-0001", "t": 0.0 }]
    }
  ]
}
```

`marks` is the point of the whole format: a timestamp per segment id means the app can
follow the text while it plays and jump to a paragraph on request. Without them a recording is just a file that happens to be nearby.

## Provenance applies here too

If a recording is synthesised rather than read by a person, the manifest says so and the app
says so — the same rule the editions follow (`BIBLE.md`, `CONTENT_PIPELINE.md`). A synthetic
voice is not a scandal; an unlabelled one is.

## Published audio

The [complete Meditations audiobook](https://books.sandiegotech.org/meditations/#listen)
covers Books I–XII. The [voice notes](https://books.sandiegotech.org/meditations/#voice)
explain the evidence, casting and production. Its twelve tracks contain 517
paragraph marks. The overview automatically advances to the next book and
stores the chapter file and time in local storage. Matching chapter pages
share this position within the same browser profile and origin.

The manifest's `preview` flag describes the length of the selection. The `web`
array lists the exact media hashes cleared for public playback. A private draft
has no such list. Store local media in the ignored `media/` directory beside
the manifest. Use a unique filename for each version. The text fingerprint is
SHA-256 over the exact UTF-8 segments joined with two newlines.

### Books

Run `python3 tools/site.py --check` to build Books. A local delivery copy is
verified and staged in `site/audio/` when available. Upload each newly approved
file separately to the Books bucket under `audio/` with type `audio/mp4` before
releasing pages or app builds. Verify the remote hash and HTTP range requests.
The normal site sync excludes this prefix so that builds without media cannot
remove earlier recordings. The player pauses when a different translation is
selected.

For local playback, use an existing site build and run
`python3 audio/preview.py work.marcus-aurelius.meditations --web` to render a
local copy in `audio/work.marcus-aurelius.meditations/media/books/`.

### App

Run `python3 audio/catalog.py` after changing a release manifest. Commit the
resulting `audio/LectioAudio.json` with the manifest. The app bundles this small
index without provider account information. Regenerate the project with
`cd app && xcodegen generate` before building.

Tap Listen on the overview or the matching Lectio chapter. The first play
downloads one track. Lectio verifies its byte count, SHA-256, duration and text
before playback. Audio is stored in the app's caches directory and can be
replayed offline while present. iOS may reclaim this space. A listener can tap
the transcript to seek. Listening progress is independent
of the reading bookmark. The player checkpoints the edition, section, file
hash and elapsed seconds locally every two seconds. It also mirrors progress
through CloudStore periodically and on pause, dismissal or backgrounding.
My Books and the overview offer Resume. If the saved recording changes,
the app ignores its stale time. The website and app keep separate positions.

Each track corresponds to one section and its ordered segment marks. With
multiple tracks the player offers a chapter menu and advances in manifest order.
The final chapter ends with a Listen again option.
