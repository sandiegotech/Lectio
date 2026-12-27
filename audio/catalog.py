"""Build a metadata-only index of the recordings approved for public playback."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import site

def build():
    released = []
    for b in site.load_books()[1]:
        site.attach_audio(b, stage_media=False)
        if m := b.get("recording"):
            entry = {key: m[key] for key in ("workId", "editionId", "narrator", "description", "preview", "tracks")}
            entry["notesURL"] = f"{site.BOOKS}/{b['url']}/#voice"
            released.append(entry)
    dest = ROOT / "audio" / "LectioAudio.json"
    dest.write_text(json.dumps(released, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

if __name__ == "__main__":
    build()
