import json
from pathlib import Path
import shutil
import subprocess

from .model import Note, Lyric, RESOLUTION, Song, Track


def load_gp(path: Path) -> Song:
    node = shutil.which("node")
    if not node:
        raise ValueError("Modern .gp files need Node.js 22+ and the alphaTab parser. Run Setup CHTabber.cmd.")
    try:
        result = subprocess.run([node, str(Path(__file__).with_name("gp_reader.cjs")), str(path.resolve())],
                                capture_output=True, text=True, encoding="utf-8", timeout=60,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired as exc:
        raise ValueError("The Guitar Pro reader timed out.") from exc
    if result.returncode:
        if "Cannot find module" in result.stderr:
            raise ValueError("The modern Guitar Pro parser is missing. Run Setup CHTabber.cmd (npm install).")
        raise ValueError(f"Could not read modern Guitar Pro file: {result.stderr[:500]}")
    data = json.loads(result.stdout)
    scale = lambda tick: round(tick * RESOLUTION / data["resolution"])
    song = Song(data.get("title") or path.stem, data.get("artist") or "Unknown Artist")
    song.tempos.update({scale(int(k)): v for k, v in data["tempos"].items()})
    song.signatures.update({scale(int(k)): tuple(v) for k, v in data["signatures"].items()})
    song.markers.update({scale(int(k)): str(v) for k, v in data.get("markers", {}).items()})
    song.measure_ticks = [scale(tick) for tick in data["measures"]]
    song.end_tick = song.measure_ticks[-1] if song.measure_ticks else 0
    from .lyrics import phrase_lyrics
    song.lyrics = phrase_lyrics([Lyric(scale(item["tick"]), item["text"], scale(item["end_tick"])) for item in data.get("lyrics", [])])
    for track in data["tracks"]:
        song.tracks.append(Track(track["id"], track["name"],
                                 [Note(scale(n["tick"]), max(1, scale(n["duration"])), n["pitch"], n.get("open", False), n.get("hopo", False),
                                       tap=n.get("tap", False), string=n.get("string"), fret=n.get("fret"), palm_muted=n.get("palm_muted", False))
                                  for n in track["notes"]], track["percussion"]))
    song.warnings.append("Modern GP playback order and note timing imported through alphaTab; review effects as chart attacks.")
    return song
