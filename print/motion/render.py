"""Render local Lectio motion covers from the vector masters; no network or audio."""

import argparse
import ctypes
import os
import shutil
import subprocess as sp
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2 as cv
import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / "app/Lectio/MotionCovers"
SOURCES = {
    p.name.rsplit(".", 1)[-1]: p.name
    for p in sorted((ROOT / "content/works").iterdir())
    if (p / "work.json").exists() and p.name.startswith("work.") and p.name != "work.plato.republic"
}
cv.setNumThreads(1)
FPS, SECONDS = 24, 16
REGION = np.s_[490:1290, 150:950]


def layers(slug, scratch):
    # Print the frame and the engraved ink separately. Never move the type.
    src = ROOT / "print/covers" / f"{slug}.svg"
    plate, paper = scratch / f"{slug}-ink.png", scratch / f"{slug}-frame.png"
    if all(p.exists() and p.stat().st_mtime >= src.stat().st_mtime for p in (plate, paper)):
        return
    svg = src.read_text()
    start = svg.index('<g transform="translate(', svg.index('fill="url(#sun)"'))
    end = svg.index("<text ", start)
    artwork = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="150 490 800 800" width="800" height="800">'
        + svg[start:end]
        + "</svg>"
    )
    for out, data, w, h, dpi in [
        (plate, artwork, 400, 400, 216),
        (paper, svg[:start] + svg[end:], 550, 850, 144),
    ]:
        shim = out.with_suffix(".typ")
        source = out.with_suffix(".svg")
        source.write_text(data)
        shim.write_text(
            f"#set page(width:{w}pt,height:{h}pt,margin:0pt,fill:none)\n"
            f'#image("{source.name}",width:100%,height:100%)'
        )
        sp.run(["typst", "compile", shim, "--ppi", str(dpi), out], check=True)
        shim.unlink()
        source.unlink()
    a = cv.imread(str(plate), -1)
    assert a.shape == (1200, 1200, 4)
    assert not (a[:2, :, 3].any() or a[-2:, :, 3].any() or a[:, :2, 3].any() or a[:, -2:, 3].any()), slug


def render(slug, scratch, lib, proofs):
    import scenes

    before = time.monotonic()
    layers(slug, scratch)
    sheet = cv.imread(str(scratch / f"{slug}-frame.png"))
    ink = cv.imread(str(scratch / f"{slug}-ink.png"), -1)
    if sheet is None or sheet.shape != (1700, 1100, 3) or ink is None or ink.shape != (1200, 1200, 4):
        raise ValueError(f"Incorrect image dimensions for {slug}")
    scene = scenes.Stage(slug, ink, sheet[REGION].copy(), lib)
    if proofs:
        for t in (0, 2.5, 5.5, 8, 11, 14.5, 16):
            cv.imwrite(str(scratch / f"{slug}-{t}.png"), scene.draw(t))
        return
    dest = OUT / f"{SOURCES[slug]}.mp4"
    temp = scratch / dest.name
    cmd = [
        "ffmpeg",
        "-y",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-pixel_format",
        "bgr24",
        "-video_size",
        "1100x1700",
        "-framerate",
        str(FPS),
        "-i",
        "-",
        "-an",
        "-threads",
        "3",
        "-c:v",
        "libx264",
        "-profile:v",
        "high",
        "-pix_fmt",
        "yuv420p",
        "-preset",
        "veryfast",
        "-crf",
        "14",
        "-movflags",
        "+faststart",
        str(temp),
    ]
    with sp.Popen(cmd, stdin=sp.PIPE) as proc:
        for frame in range(FPS * SECONDS):
            sheet[REGION] = scene.draw(frame / FPS)
            proc.stdin.write(memoryview(sheet))
        proc.stdin.close()
        if proc.wait():
            raise RuntimeError(f"Could not encode {slug}")
    shutil.move(str(temp), str(dest))
    print(f"{slug}: {time.monotonic() - before:.1f}s, {dest.stat().st_size / 1e6:.2f} MB", flush=True)


def run(args, scratch):
    scratch.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    slugs = list(dict.fromkeys(args.slugs or SOURCES))
    unknown = set(slugs) - set(SOURCES)
    if unknown:
        raise ValueError(f"No scene for {unknown}")
    if args.layers:
        with ThreadPoolExecutor(args.jobs) as pool:
            list(pool.map(lambda s: layers(s, scratch), slugs))
        return
    binary = scratch / f"shader-{os.getpid()}.dylib"
    sp.run(
        [
            "clang++",
            "-std=c++17",
            "-O3",
            "-ffast-math",
            "-dynamiclib",
            HERE / "project.cpp",
            "-o",
            binary,
        ],
        check=True,
    )
    lib = ctypes.CDLL(str(binary))
    lib.project.argtypes = [ctypes.c_void_p] * 6
    lib.project.restype = None
    with ThreadPoolExecutor(args.jobs) as pool:
        list(pool.map(lambda s: render(s, scratch, lib, args.proofs), slugs))
    binary.unlink()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("slugs", nargs="*")
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--layers", action="store_true")
    parser.add_argument("--proofs", action="store_true")
    args = parser.parse_args()
    if (args.proofs or args.layers) and not args.cache:
        parser.error("Specify --cache DIR to keep the proof frames or layers.")
    with tempfile.TemporaryDirectory() as folder:
        run(args, args.cache.resolve() if args.cache else Path(folder))
