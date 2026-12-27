"""Publish compact cover loops without syncing the rest of the books site."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
CATALOG = ROOT / "app/Lectio/MotionCovers.json"
HOST = "https://books.sandiegotech.org/motion/"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Folder of compact work.*.mp4 files")
    parser.add_argument("--upload", action="store_true", help="Upload, verify and update the app manifest")
    args = parser.parse_args()
    catalog = json.loads(CATALOG.read_text()) if CATALOG.exists() else {}
    with tempfile.TemporaryDirectory() as tmp:
        clips = sorted(args.directory.glob("work.*.mp4"))
        if not clips:
            parser.error("No work.*.mp4 clips found")
        for clip in clips:
            work = clip.stem
            if not re.fullmatch(r"work\.[a-z0-9.-]+", work) or not (ROOT / "content/works" / work / "cover.jpg").is_file():
                parser.error(f"Unknown cover: {work}")
            streams = json.loads(subprocess.check_output([
                "ffprobe", "-v", "error", "-show_entries", "stream=codec_tag_string,width,height",
                "-of", "json", str(clip)
            ]))["streams"]
            if streams != [{"codec_tag_string": "hvc1", "width": 660, "height": 1020}]:
                parser.error(f"Expected one silent 660x1020 hvc1 video: {clip}")
            data = clip.read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            catalog[work] = digest
            (Path(tmp) / f"{work}.{digest[:16]}.mp4").write_bytes(data)
        print(f"Validated {len(clips)} compact covers", flush=True)
        if not args.upload:
            return
        subprocess.run([
            "aws", "s3", "sync", tmp, "s3://sdit-books-web-site/motion/", "--region", "us-west-2",
            "--content-type", "video/mp4", "--cache-control", "public,max-age=31536000,immutable",
            "--only-show-errors",
        ], check=True)
        for staged in sorted(Path(tmp).glob("*.mp4")):
            remote = subprocess.check_output(["curl", "-fsS", "--max-time", "30", "--retry", "2", HOST + staged.name])
            if remote != staged.read_bytes():
                raise ValueError(f"CDN verification failed: {staged.name}")
            print("Verified", staged.name, len(remote), flush=True)
        CATALOG.write_text(json.dumps(catalog, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
