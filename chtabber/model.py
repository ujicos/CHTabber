from dataclasses import dataclass, field, replace
import re

RESOLUTION = 480


@dataclass
class Note:
    tick: int
    duration: int
    pitch: int
    open: bool = False
    # None means no guitar technique information (e.g. ordinary MIDI).
    hopo: bool | None = None
    tap: bool = False
    string: int | None = field(default=None, compare=False)
    fret: int | None = field(default=None, compare=False)
    palm_muted: bool = field(default=False, compare=False)
    technique_override: str | None = field(default=None, compare=False)
    priority: int = field(default=0, compare=False)
    compact_voicing: bool = field(default=False, compare=False)
    audio_pattern: tuple[str, int, int] | None = field(default=None, compare=False)


@dataclass
class Track:
    id: int
    name: str
    notes: list[Note] = field(default_factory=list)
    percussion: bool = False
    role: str = "instrument"
    instrument: int | None = None


def is_bass_track(track: Track) -> bool:
    """Identify bass guitar/synth-bass parts by GM instrument program or name."""
    if track.percussion or track.role == "vocal":
        return False
    if track.instrument is not None and 32 <= track.instrument <= 39:
        return True
    return bool(re.search(r"\bbass\b", track.name or "", re.IGNORECASE))


def playable_tracks(song):
    """Selectable instrument and vocal parts without duplicating source IDs."""
    tracks=[track for track in song.tracks if track.notes and not track.percussion]
    seen={track.id for track in tracks}
    for voice in song.vocal_tracks:
        if voice.notes and not voice.percussion and voice.id not in seen:
            tracks.append(replace(voice,role='vocal'))
            seen.add(voice.id)
    return sorted(tracks,key=lambda track:track.id)


@dataclass
class Lyric:
    tick: int
    text: str
    end_tick: int | None = None
    phrase_start: bool = False


@dataclass
class Song:
    title: str
    artist: str = "Unknown Artist"
    tracks: list[Track] = field(default_factory=list)
    # MIDI microseconds per quarter; time signatures use an actual denominator.
    tempos: dict[int, int] = field(default_factory=lambda: {0: 500_000})
    signatures: dict[int, tuple[int, int]] = field(default_factory=lambda: {0: (4, 4)})
    markers: dict[int, str] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    end_tick: int = 0
    measure_ticks: list[int] = field(default_factory=list)
    preferred_track_id: int | None = None
    solos: list[tuple[int, int]] = field(default_factory=list)
    lyrics: list[Lyric] = field(default_factory=list)
    vocal_tracks: list[Track] = field(default_factory=list)
    source_info: dict = field(default_factory=dict)

    def seconds_at(self, tick: int) -> float:
        seconds, previous, tempo = 0.0, 0, 500_000
        for position, value in sorted(self.tempos.items()):
            if position > tick:
                break
            seconds += (position - previous) * tempo / RESOLUTION / 1_000_000
            previous, tempo = position, value
        return seconds + (tick - previous) * tempo / RESOLUTION / 1_000_000

    def tick_at_seconds(self, seconds: float) -> int:
        elapsed, previous, tempo = 0.0, 0, 500_000
        for position, value in sorted(self.tempos.items()):
            duration = (position - previous) * tempo / RESOLUTION / 1_000_000
            if elapsed + duration > seconds:
                break
            elapsed += duration
            previous, tempo = position, value
        return max(0, round(previous + (seconds - elapsed) * RESOLUTION * 1_000_000 / tempo))
