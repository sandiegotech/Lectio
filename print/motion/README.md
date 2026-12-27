# Animated Lectio covers

The 19 companion animations are built from the published SVG masters. The original
*Republic* movie comes from the separate Still Light design study and is preserved
when this renderer runs. The app looks up each work ID in the bundled `MotionCovers.json` manifest.

## Rebuild the clips

On macOS, use Xcode Command Line Tools, Typst, FFmpeg with libx264 and the same
Baskerville and Big Caslon fonts used for the still covers. Run from the Lectio root.

```sh
python3.11 -m venv .venv
.venv/bin/python -m pip install numpy==2.4.6 opencv-python-headless==5.1.0.95
.venv/bin/python print/motion/render.py
```

Rendering replaces matching clips in `app/Lectio/MotionCovers/`. To rebuild one
clip, append its slug, for instance `genesis` or `odyssey`. For still proofs only,
use `--proofs --cache print/out/motion`. It saves the two separated layers and
seven samples including both endpoints of the loop.

A fresh app checkout needs no movie files. To regenerate the delivery set, supply
`work.plato.republic.mp4` from the archived masters alongside the 19 rendered
movies. XcodeGen and Git exclude these masters.

## Publish compact versions

From the Lectio root, encode the masters using FFmpeg with libx265, or use an
unpacked compact archive in place of `print/out/compact`. A directory with only
changed clips also works. Keep the existing manifest when updating a subset.

```sh
mkdir -p print/out/compact
for src in app/Lectio/MotionCovers/work.*.mp4; do
    ffmpeg -v error -threads 2 -filter_threads 1 -i "$src" \
        -vf scale=660:1020:flags=lanczos -an -c:v libx265 -preset fast \
        -x265-params log-level=error:pools=2:frame-threads=2:keyint=480:min-keyint=480:scenecut=0 \
        -crf 23 -tag:v hvc1 -movflags +faststart "print/out/compact/${src##*/}"
done
python3 print/motion/publish.py print/out/compact
python3 print/motion/publish.py print/out/compact --upload
(cd app && xcodegen generate)
```

The first invocation only validates. The second uploads versioned files under
`books.sandiegotech.org/motion/`, checks the public bytes, then updates
`app/Lectio/MotionCovers.json`. Keep previous files available for older app builds.
The regular site deploy excludes this prefix.

## How it works

* `render.py` prints two layers from each vector master, a fixed frame and an
  isolated engraving. It encodes 384 frames per book at 1100 × 1700, 24 fps, H.264,
  with no audio track.
* `scenes.py` holds per-title motion and lighting. Coordinates run from 0 to 400
  in each direction across the illustration, starting at pixel (150, 490) of the cover.
  Each scene uses one cycle of 2π for a complete loop. A fixed seed controls dust,
  spray, leaves and light. Check the masks again if a motif moves on its master.
* `project.cpp` projects the ink on a depth-tested triangular mesh. It composites
  the foreground and background light separately so the printed figures can
  occlude the distant elements.
* The iOS overview and full-screen preview share `MotionCover`. Only the selected
  work fetches a clip. The app verifies its SHA-256 and caches it in Library/Caches
  for reuse until eviction. Reduce Motion, zooming and unavailable clips use the
  full-resolution still. Low Data Mode prevents new downloads. The library,
  opening transition and reader never create a cover player.
