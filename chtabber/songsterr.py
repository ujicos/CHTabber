"""Public Songsterr metadata, notation and recording sync integration.

These are unofficial endpoints. Access errors stop the import; users can always
provide a local Guitar Pro file instead. No account cookies are accessed.
"""
from dataclasses import dataclass, field
from fractions import Fraction
import gzip
import io
import json
import math
import re
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, urlparse
from urllib.request import Request, urlopen
import copy

from .model import Note, RESOLUTION, Song, Track
from .guitar import sounding_pitch

BASE = "https://www.songsterr.com"
CDN = "https://dqsljvtekg760.cloudfront.net"


@dataclass
class Video:
    id: str
    label: str
    points: list[float] = field(default_factory=list)

    @property
    def url(self):
        return f"https://www.youtube.com/watch?v={self.id}"


@dataclass
class SongsterrInfo:
    song_id: int
    revision_id: int
    title: str
    artist: str
    data: dict
    videos: list[Video] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    preferred_track_id: int | None = None


def song_id_from_url(value: str) -> int:
    value = value.strip()
    if value.isdigit() and int(value) > 0:
        return int(value)
    parsed = urlparse(value if "://" in value else "https://" + value)
    if parsed.scheme not in {"https", "http"} or parsed.hostname not in {"songsterr.com", "www.songsterr.com"}:
        raise ValueError("Paste a song link from songsterr.com.")
    query = parse_qs(parsed.query)
    match = re.search(r"-s(\d+)(?:t\d+)?(?:/|$)", parsed.path)
    candidate = match.group(1) if match else query.get("id", [""])[0]
    if not candidate.isdigit() or int(candidate) <= 0:
        raise ValueError("The Songsterr link does not contain a song ID.")
    return int(candidate)


def get_json(url: str, headers: dict[str, str] | None = None):
    try:
        request_headers = {"User-Agent": "CHTabber/0.2 (local personal charting tool)",
                           "Accept": "application/json", "Accept-Encoding": "identity"}
        if headers:
            request_headers.update(headers)
        request = Request(url, headers=request_headers)
        with urlopen(request, timeout=25) as response:
            data = response.read(16 * 1024 * 1024 + 1)
        if data.startswith(b"\x1f\x8b"):
            with gzip.GzipFile(fileobj=io.BytesIO(data)) as compressed:
                data = compressed.read(16 * 1024 * 1024 + 1)
        if len(data) > 16 * 1024 * 1024:
            raise ValueError("Songsterr response is too large.")
        return json.loads(data)
    except HTTPError as exc:
        raise ValueError(f"Songsterr returned HTTP {exc.code}. Try again later or import a local .gp/.gp5 file.") from exc
    except (URLError, TimeoutError, OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read Songsterr data: {exc}. You can import a local Guitar Pro file instead.") from exc


def _data_token(meta: dict) -> str | None:
    token = meta.get("dataToken")
    if isinstance(token, str) and token.strip():
        return token.strip()
    image = meta.get("image")
    if isinstance(image, str) and image.startswith("ta."):
        parts = image.split(".")
        if len(parts) >= 4 and all(parts[:4]):
            return ".".join(parts[:4])
    return None


def fetch_info(link: str) -> SongsterrInfo:
    song_id = song_id_from_url(link)
    parsed_link = urlparse(link if "://" in link else "https://" + link)
    revision = re.search(r'/r(\d+)(?:/|$)', parsed_link.path)
    requested = int(revision.group(1)) if revision else None
    if requested is not None and requested<=0:
        raise ValueError('The Songsterr revision ID must be positive.')
    endpoint=f"{BASE}/api/meta/{song_id}" + (f'/{requested}' if requested is not None else '')
    data = get_json(endpoint)
    if not isinstance(data, dict) or not data.get("revisionId") or not data.get("title"):
        raise ValueError("Songsterr did not return usable metadata. Its API may have changed; use a local Guitar Pro file.")
    if data.get("isRestricted") or data.get("isBlocked"):
        raise ValueError("This Songsterr tab is restricted. Import a Guitar Pro file you already have instead.")
    if requested is not None and int(data['revisionId'])!=requested:
        raise ValueError('Songsterr did not return the requested revision. Recheck the revision link.')
    info = SongsterrInfo(song_id, int(data["revisionId"]), str(data["title"]), str(data.get("artist") or "Unknown Artist"), data)
    part = parse_qs(parsed_link.query).get("part", [None])[0]
    suffix = re.search(r"-s\d+t(\d+)(?:/|$)", parsed_link.path)
    if part is None and suffix:
        part = suffix.group(1)
    if part is not None and str(part).isdigit():
        info.preferred_track_id = int(part) + 1
    try:
        token = _data_token(data)
        video_points_url = f"{BASE}/api/video-points/{song_id}/{info.revision_id}/list"
        entries = get_json(video_points_url, headers={"X-Sr-Token": token}) if token else get_json(video_points_url)
        if entries is None and not data.get("videos"):
            entries = []
        elif not isinstance(entries, list):
            raise ValueError("Unexpected video sync response.")
    except ValueError as exc:
        entries = []
        info.warnings.append(f"Video sync unavailable: {exc}")
    seen = set()
    for entry in entries + (data.get("videos") or []):
        video_id = entry.get("videoId", "")
        if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id) or video_id in seen:
            continue
        if entry.get("status") not in {None, "done"} or (entry.get("availability") or {}).get("status") in {"blocked", "unavailable"}:
            continue
        points = entry.get("points") or []
        info.videos.append(Video(video_id, f"{entry.get('feature') or 'Recording'} · {video_id}" + (" · synced" if points else ""), points))
        seen.add(video_id)
    info.videos.sort(key=lambda v: (not bool(v.points), "alternative" not in v.label.lower()))
    return info


def _fraction(value) -> Fraction:
    if not isinstance(value, list) or len(value) != 2 or not value[1]:
        raise ValueError("Unsupported Songsterr note duration. Import a local Guitar Pro file instead.")
    result = Fraction(value[0], value[1])
    if result <= 0:
        raise ValueError("Songsterr contains an invalid duration.")
    return result


def notation_song(info: SongsterrInfo, parts: list[tuple[int, dict]]) -> Song:
    if not parts:
        raise ValueError("No playable Songsterr parts are available.")
    master = max((part for _, part in parts), key=lambda p: len(p.get("measures", [])))
    measures = master.get("measures", [])
    if not measures:
        raise ValueError("Songsterr returned no measures. Import a local Guitar Pro file instead.")
    song = Song(info.title, info.artist, warnings=list(info.warnings))
    credit = info.data.get('author') or {}
    name = (credit.get('name') or credit.get('profileName') or '') if isinstance(credit, dict) else str(credit)
    song.source_info = {'kind': 'Songsterr', 'url': f'{BASE}/a/wsa/tab-s{info.song_id}',
                        'song_id': info.song_id, 'revision_id': info.revision_id,
                        'tab_author': name, 'tab_author_role': 'revision author'}
    song.preferred_track_id = info.preferred_track_id
    signature, tick = [4, 4], 0
    for measure in measures:
        if any(measure.get(key) for key in ("repeatStart", "repeatEnd", "repeat", "alternateEnding")):
            raise ValueError("This Songsterr score has repeat notation. Import an unfolded Guitar Pro/MIDI file instead.")
        signature = measure.get("signature", signature)
        if len(signature) != 2 or min(signature) <= 0:
            raise ValueError("Invalid Songsterr time signature.")
        song.measure_ticks.append(tick)
        song.signatures[tick] = tuple(signature)
        marker = measure.get("marker")
        if marker:
            song.markers[tick] = marker.get("text", "Section") if isinstance(marker, dict) else str(marker)
        # Explicit pickup measures use their performed beat length.
        length = Fraction(signature[0], signature[1]) * 4 * RESOLUTION
        if measure.get("pickup"):
            lengths = [sum((_fraction(b["duration"]) * 4 * RESOLUTION for b in v.get("beats", [])), Fraction())
                       for v in measure.get("voices", [])]
            length = max(lengths, default=length)
        tick += round(length)
    song.measure_ticks.append(tick)
    song.end_tick = tick
    for part_id, data in parts:
        tuning = data.get("tuning") or []
        meta_tracks = info.data.get('tracks') or []
        meta = meta_tracks[part_id] if part_id < len(meta_tracks) else {}
        target = Track(part_id + 1, data.get("name") or meta.get('name') or f"Part {part_id + 1}",
                       instrument=data.get('instrumentId', meta.get('instrumentId')))
        ties = {}
        hammer_origins = {}
        for measure_index, measure in enumerate(data.get("measures", [])):
            if measure_index >= len(song.measure_ticks) - 1:
                break
            if measure.get("marker"):
                marker = measure["marker"]
                song.markers.setdefault(song.measure_ticks[measure_index], marker.get("text", "Section") if isinstance(marker, dict) else str(marker))
            for voice_index, voice in enumerate(measure.get("voices", [])):
                beat_tick = Fraction(song.measure_ticks[measure_index])
                for beat in voice.get("beats", []):
                    duration = _fraction(beat.get("duration")) * 4 * RESOLUTION
                    for note in beat.get("notes", []):
                        if note.get("rest") or beat.get("rest"):
                            continue
                        string, fret = note.get("string"), note.get("fret")
                        if string is None or fret is None or not 0 <= int(string) < len(tuning):
                            continue
                        key = (voice_index, int(string))
                        start, length = round(beat_tick), max(1, round(beat_tick + duration) - round(beat_tick))
                        previous = ties.get(key)
                        if note.get("tie") and previous and previous.tick + previous.duration == start:
                            previous.duration += length
                        else:
                            origin = hammer_origins.get(key)
                            base = int(tuning[int(string)]) + int(data.get("capo", 0))
                            harmonic = note.get("harmonic") == "natural"
                            item = Note(start, length, sounding_pitch(base, int(fret), harmonic),
                                        open=int(fret) == 0,
                                        hopo=bool(origin and origin[0] == start and origin[1]),
                                        tap=bool(note.get("tap") or note.get("tapping") or note.get("leftHandTapped") or beat.get("tap") or beat.get("tapping")),
                                        string=int(string), fret=int(fret), palm_muted=bool(beat.get("palmMute") or note.get("palmMute")))
                            target.notes.append(item)
                            ties[key] = item
                        hammer_origins[key] = (start + length, bool(note.get("hp") or note.get('slide') == 'legato'))
                    beat_tick += duration
        for tempo in (data.get("automations") or {}).get("tempo", []):
            index = int(tempo.get("measure", 0))
            bpm = tempo.get("bpm", 0)
            if 0 <= index < len(measures) and bpm > 0:
                start, end = song.measure_ticks[index:index + 2]
                position = tempo.get("position", 0)
                if not isinstance(position, (float, int)) or not 0 <= position <= 1:
                    raise ValueError("Unsupported Songsterr tempo position.")
                song.tempos[round(start + position * (end - start))] = round(60_000_000 / bpm)
        song.tracks.append(target)
    if not any(track.notes for track in song.tracks):
        raise ValueError("No pitched notes could be imported from this Songsterr score.")
    song.warnings.append("Songsterr notation imported directly. Review note effects and gradual tempo changes.")
    return song


def fetch_tab(info: SongsterrInfo, progress=None, include_lyrics=True) -> Song:
    image = info.data.get("image")
    if not image:
        raise ValueError("Songsterr supplied no notation location. Import a local Guitar Pro file instead.")
    parts = []
    vocal_indices=set()
    vocal_warnings=[]
    for index, track in enumerate(info.data.get("tracks") or []):
        if track.get("isEmpty") or track.get("instrumentId") == 1024:
            continue
        if progress:
            progress(f"Reading Songsterr part {index + 1}: {track.get('name', 'Instrument')}…")
        try:
            data = get_json(f"{CDN}/{info.song_id}/{info.revision_id}/{quote(str(image), safe='')}/{index}.json")
            if not isinstance(data, dict):
                raise ValueError("Unexpected Songsterr notation response.")
        except ValueError as exc:
            if not track.get('isVocalTrack'):
                raise
            vocal_warnings.append(f"Vocal part {index+1} ({track.get('name') or 'Vocals'}) could not be imported: {exc}")
            continue
        parts.append((index, data))
        if track.get('isVocalTrack'):
            vocal_indices.add(index)
    song = notation_song(info, parts)
    song.warnings.extend(vocal_warnings)
    song.vocal_tracks=[track for track in song.tracks if track.id-1 in vocal_indices]
    song.tracks=[track for track in song.tracks if track.id-1 not in vocal_indices]
    for track in song.vocal_tracks:
        track.role='vocal'
        if not track.notes:
            song.warnings.append(f'Vocal part {track.name or track.id} contains no readable pitched notes.')
    if include_lyrics:
        from .lyrics import score_lyrics
        for index,data in parts:
            if index in vocal_indices and not song.lyrics:
                song.lyrics=score_lyrics(data,song.measure_ticks)
    if song.lyrics:
        song.warnings.append(f"Imported {len(song.lyrics)} lyric syllables using the score's vocal-beat timing; review alignment.")
    if song.vocal_tracks:
        song.warnings.append(f'Imported {len(song.vocal_tracks)} vocal parts with {sum(len(t.notes) for t in song.vocal_tracks)} pitched notes.')
    return song


def sync_to_video(song: Song, video: Video) -> Song:
    """Fit each measure to its matching video's editorial sync points."""
    points, ticks = list(video.points), song.measure_ticks
    estimated_end = False
    if len(ticks) >= 3 and len(points) == len(ticks) - 1:
        # Some recordings publish starts only, without the final bar's end.
        # Continue the final measured tempo for that last bar.
        if all(isinstance(p, (float, int)) for p in points):
            previous_ticks = ticks[-2] - ticks[-3]
            if previous_ticks > 0:
                points.append(points[-1] + (points[-1] - points[-2]) * (ticks[-1] - ticks[-2]) / previous_ticks)
                estimated_end = True
    if len(ticks) < 2 or len(points) != len(ticks):
        raise ValueError("Video sync does not match this score's measure count. Choose another recording or turn off Songsterr sync.")
    if any(not isinstance(p, (float, int)) or not math.isfinite(p) or p < 0 for p in points):
        raise ValueError("Video sync contains invalid timestamps.")
    if any(b <= a for a, b in zip(points, points[1:])):
        raise ValueError("Video sync timestamps are not increasing. Turn off Songsterr sync and align manually.")
    target = copy.deepcopy(song)
    target.source_info = {**song.source_info, 'sync_video_id': video.id}
    padding = round(points[0] * RESOLUTION * 2)  # Pre-roll at 120 BPM, half-ms precision.
    target.tempos = {0: 500_000}
    for index, (start, end) in enumerate(zip(ticks, ticks[1:])):
        if end <= start:
            raise ValueError("Score measure timing is invalid.")
        target.tempos[start + padding] = round((points[index + 1] - points[index]) * RESOLUTION * 1_000_000 / (end - start))
    target.signatures = {0: (4, 4), **{tick + padding: value for tick, value in song.signatures.items()}}
    target.markers = {tick + padding: value for tick, value in song.markers.items()}
    for track in target.tracks + target.vocal_tracks:
        for note in track.notes:
            note.tick += padding
    target.measure_ticks = [tick + padding for tick in ticks]
    target.end_tick += padding
    target.solos = [(start + padding, end + padding) for start, end in song.solos]
    for item in target.lyrics:
        item.tick += padding
        if item.end_tick is not None:
            item.end_tick += padding
    target.warnings.append(f"Applied per-measure Songsterr sync for {video.id}, including {points[0]:.3f}s of recording pre-roll.")
    if estimated_end:
        target.warnings.append("The recording has measure-start points only; the last measure's duration uses the preceding tempo.")
    return target


def rank_videos(videos: list[Video], song: Song | None) -> list[Video]:
    count = len(song.measure_ticks) if song else 0
    return sorted(videos, key=lambda video: (not (count >= 2 and len(video.points) in {count, count - 1}),
                                             not bool(video.points), "alternative" not in video.label.lower()))
