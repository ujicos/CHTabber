"""Timed lyric import and conversion to Clone Hero global lyric events."""
import copy
import json
from pathlib import Path
import re
import shutil
import subprocess
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .metadata import normalized
from .model import Lyric, RESOLUTION


def lyric_text(value):
    # Preserve punctuation, unlike INI metadata sanitation. Prevent chart/markup
    # injection while retaining the hyphen used for syllable joining.
    return " ".join(str(value).replace("\x00", "").replace('"', "'").replace("<", "").replace(">", "").split())


def gp_chunks(texts):
    node = shutil.which("node")
    if not node:
        raise ValueError("Guitar Pro lyric tokenization needs Node.js. Run Setup CHTabber.cmd.")
    try:
        result = subprocess.run([node, str(Path(__file__).with_name("lyric_chunks.cjs"))], input=json.dumps(texts),
                                text=True, encoding="utf-8", capture_output=True, timeout=15,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError("Could not read Guitar Pro lyric syllables.") from exc
    if result.returncode:
        raise ValueError("Could not tokenize score lyrics. Run Setup CHTabber.cmd to install alphaTab.")
    return json.loads(result.stdout)


def phrase_lyrics(lyrics):
    lyrics = sorted(lyrics, key=lambda item: item.tick)
    words = chars = 0
    previous = None
    for item in lyrics:
        item.text = lyric_text(item.text)
        pause = previous and item.tick - (previous.end_tick or previous.tick) >= RESOLUTION
        punctuation = previous and previous.text.endswith((".", "!", "?"))
        boundary = previous is None or pause or punctuation or ((words >= 8 or chars >= 65) and not previous.text.endswith("-"))
        item.phrase_start = item.phrase_start or bool(boundary)
        if item.phrase_start:
            words = chars = 0
        words += not item.text.endswith("-")
        chars += len(item.text) + 1
        previous = item
    return [item for item in lyrics if item.text and item.text not in {"+", "_"}]


def score_lyrics(part, measure_ticks):
    """Apply a score's first nonempty lyric verse to its vocal beat positions.

    Timing comes from the supplied notation, not guessed spacing over the song.
    """
    verses = [line for line in part.get("newLyrics", []) if str(line.get("text", "")).strip()]
    if not verses or len(measure_ticks) < 2:
        return []
    verse = verses[0]
    chunks = gp_chunks([str(verse["text"])])[0]
    offset = max(0, int(verse.get("offset", 1)) - 1)
    positions = []
    from fractions import Fraction
    for index, measure in enumerate(part.get("measures", [])):
        if index < offset or index >= len(measure_ticks) - 1:
            continue
        voices = measure.get("voices") or []
        if not voices:
            continue
        tick = Fraction(measure_ticks[index])
        for beat in voices[0].get("beats", []):
            fraction = beat.get("duration")
            if not isinstance(fraction, list) or len(fraction) != 2 or fraction[1] <= 0:
                raise ValueError("The vocal score contains an unsupported lyric duration.")
            duration = Fraction(*fraction) * 4 * RESOLUTION
            if not beat.get("rest") and any(not note.get("rest") and not note.get('tie') for note in beat.get("notes", [])):
                positions.append((round(tick), round(tick + duration)))
            elif positions and any(note.get('tie') for note in beat.get('notes',[])):
                positions[-1]=(positions[-1][0],round(tick+duration))
            tick += duration
    events = [Lyric(tick, str(chunk).replace("+", " "), end) for chunk, (tick, end) in zip(chunks, positions)
              if str(chunk).strip() and chunk not in {"+", "_"}]
    return phrase_lyrics(events)


def parse_lrc(text):
    offset = 0.0
    metadata = re.search(r"\[offset:([+-]?\d+)\]", text, re.IGNORECASE)
    if metadata:
        offset = int(metadata.group(1)) / 1000
    lines = []
    pattern = re.compile(r"\[(\d{1,3}):(\d{2}(?:\.\d+)?)\]")
    for raw in text.splitlines():
        stamps = list(pattern.finditer(raw))
        if not stamps:
            continue
        content = lyric_text(raw[stamps[-1].end():])
        for stamp in stamps:
            seconds = int(stamp.group(1)) * 60 + float(stamp.group(2)) + offset
            if float(stamp.group(2)) >= 60 or not 0 <= seconds <= 4 * 3600:
                raise ValueError("LRC timestamps must use valid minutes:seconds within four hours.")
            lines.append((seconds, content))
    if not any(content for seconds, content in lines):
        raise ValueError("No timed lyrics found. Choose an LRC file with [minutes:seconds] timestamps.")
    return sorted(set(lines))


def lrc_to_song(song, lines, chart_offset_ms=0, lyric_offset_ms=0):
    song = copy.deepcopy(song)
    song.lyrics = []
    for index, (seconds, text) in enumerate(lines):
        if not text:
            continue
        finish = min(seconds + 6, lines[index + 1][0] if index + 1 < len(lines) else seconds + 4)
        start_tick = song.tick_at_seconds(max(0, seconds + (lyric_offset_ms - chart_offset_ms) / 1000))
        end_tick = song.tick_at_seconds(max(0, finish + (lyric_offset_ms - chart_offset_ms) / 1000))
        song.lyrics.append(Lyric(start_tick, text, max(start_tick + 1, end_tick), True))
    return song


def adjust_score_lyrics(song, chart_offset_ms=0, lyric_offset_ms=0):
    song = copy.deepcopy(song)
    adjustment = (lyric_offset_ms - chart_offset_ms) / 1000
    for item in song.lyrics:
        begin = song.seconds_at(item.tick) + adjustment
        finish = song.seconds_at(item.end_tick) + adjustment if item.end_tick is not None else None
        item.tick = song.tick_at_seconds(max(0, begin))
        item.end_tick = max(item.tick + 1, song.tick_at_seconds(max(0, finish))) if finish is not None else None
    song.lyrics = phrase_lyrics(song.lyrics)
    return song


def _request(url):
    try:
        with urlopen(Request(url, headers={"User-Agent": "CHTabber/0.5", "Accept": "application/json"}), timeout=15) as response:
            data = response.read(2 * 1024 * 1024 + 1)
        if len(data) > 2 * 1024 * 1024:
            raise ValueError("Lyrics response is too large.")
        return json.loads(data)
    except (OSError, ValueError, UnicodeError) as exc:
        raise ValueError(f"Could not retrieve synchronized lyrics: {exc}") from exc


def fetch_synced_lyrics(artist, title, album="", duration=None):
    if normalized(artist) in {"", "unknown artist"} or not normalized(title):
        raise ValueError("Enter an artist and title to look up synchronized lyrics.")
    url = "https://lrclib.net/api/search?" + urlencode({"artist_name": artist, "track_name": normalized(title)})
    data = _request(url)
    if not isinstance(data, list):
        raise ValueError("Unexpected lyrics catalog response.")
    matches = [record for record in data if isinstance(record, dict) and normalized(record.get("artistName", "")) == normalized(artist)
               and normalized(record.get("trackName", "")) == normalized(title)
               and isinstance(record.get("syncedLyrics"), str) and record["syncedLyrics"].strip() and not record.get("instrumental")]
    def difference(record):
        try:
            return abs(float(record.get("duration") or 0) - duration) if duration is not None else 0
        except (TypeError, ValueError):
            return float("inf")
    if duration is not None:
        matches = [record for record in matches if difference(record) <= 3]
    if not matches:
        raise ValueError("No matching timed lyrics available. Import a timed .lrc file or a score with vocal lyrics; plain text is not assigned invented timings.")
    matches.sort(key=lambda record: (normalized(record.get("albumName", "")) != normalized(album),
                                    difference(record)))
    record = matches[0]
    return parse_lrc(record["syncedLyrics"]), f"LRCLIB record {record.get('id', 'unknown')}"


def validate_lyric_offset(value):
    if not isinstance(value, int) or abs(value) > 60000:
        raise ValueError("Lyric offset must be whole milliseconds between -60000 and 60000.")
