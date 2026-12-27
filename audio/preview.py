"""Verify an audiobook and optionally stage a local copy of the recording."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys

AUDIO = Path(__file__).resolve().parent
sys.path.insert(0, str(AUDIO.parent))
from tools import site


def web_preview(library, book, manifest, media):
    # Keep unpublished auditions out of the publication directory.
    root = media / "books"
    shutil.copytree(site.BOOKS_OUT, root, dirs_exist_ok=True)
    (root / "audio").mkdir(exist_ok=True)
    folder = root / book["url"]
    for track in manifest["tracks"]:
        shutil.copyfile(media / track["file"], root / "audio" / track["file"])
    i = library.index(book)
    book["recording"] = manifest
    book["voiceNotes"] = (media.parent / "script" / "voice.html").read_text()
    size = site.jpeg_size(str(folder / "cover.jpg"))
    prev = library[i - 1] if i else None
    nxt = library[i + 1] if i + 1 < len(library) else None
    page = site.book_page(book, prev, nxt, size, library, None)
    (folder / "index.html").write_text(page.replace(site.BOOKS + "/" + book["url"] + "/", "/" + book["url"] + "/"), encoding="utf-8")
    chapters = site.chapters_of(book)
    for index, ch in enumerate(chapters):
        chapter = site.chapter_page(book, chapters, index, None)
        local = chapter.replace(site.BOOKS + "/" + book["url"] + "/", "/" + book["url"] + "/")
        (folder / ch["slug"] / "index.html").write_text(local, encoding="utf-8")
    print(root)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", choices=[p.parent.name for p in AUDIO.glob("work.*/manifest.json")])
    parser.add_argument("--simulator", help="UDID of a simulator with Lectio installed")
    parser.add_argument("--web", action="store_true", help="Render a preview using an existing site/ build")
    args = parser.parse_args()
    folder = AUDIO / args.work
    manifest = site.load(folder / "manifest.json")
    _, library = site.load_books()
    book = next(b for b in library if b["work"]["id"] == args.work == manifest["workId"])
    site.validate_audio(book, manifest, folder, require_media=True)
    if args.simulator:
        container = subprocess.check_output(["xcrun", "simctl", "get_app_container", args.simulator,
                                             "org.sandiegotech.Lectio", "data"], text=True).strip()
        dest = Path(container) / "Library/Caches/LectioAudio" / args.work
        dest.mkdir(parents=True, exist_ok=True)
        for track in manifest["tracks"]:
            shutil.copyfile(folder / "media" / track["file"], dest / (track["sha256"] + ".m4a"))
        print(dest)
    if args.web:
        web_preview(library, book, manifest, folder / "media")
    print("Verified", len(manifest["tracks"]), "tracks")


if __name__ == "__main__":
    main()
