"""Shift chart and audio together, giving the player time before the first hit."""
import copy
import math
from pathlib import Path
import subprocess

from .audio import ffmpeg_executable
from .model import RESOLUTION


def validate_lead_in(seconds):
    if not isinstance(seconds, (float, int)) or not math.isfinite(seconds) or not 0 <= seconds <= 10:
        raise ValueError("Lead-in must be between 0 and 10 seconds.")
    # Align the inserted audio to the same tick-exact 120 BPM pre-roll.
    ticks = round(seconds * RESOLUTION * 2)
    return ticks, ticks / (RESOLUTION * 2)


def shift_chart(song, track, seconds):
    ticks, duration = validate_lead_in(seconds)
    if not ticks:
        return song, track, 0.0
    song, track = copy.deepcopy(song), copy.deepcopy(track)
    song.tempos = {0: 500_000, **{position + ticks: value for position, value in song.tempos.items()}}
    song.signatures = {0: (4, 4), **{position + ticks: value for position, value in song.signatures.items()}}
    song.markers = {0: "Get ready", **{position + ticks: value for position, value in song.markers.items()}}
    song.solos = [(start + ticks, end + ticks) for start, end in song.solos]
    for item in song.lyrics:
        item.tick += ticks
        if item.end_tick is not None:
            item.end_tick += ticks
    song.measure_ticks = [position + ticks for position in song.measure_ticks]
    song.end_tick += ticks
    for note in track.notes:
        note.tick += ticks
    for source_track in song.tracks:
        for note in source_track.notes:
            note.tick += ticks
    song.warnings.append(f"Added {duration:g}s of start padding to audio and chart together; song sync and offset are retained.")
    return song, track, duration


def pad_audio(source: Path, output: Path, seconds: float, trim_end: float | None = None):
    milliseconds = seconds * 1000
    try:
        filters = ([f'atrim=end={trim_end:.6f}', 'asetpts=PTS-STARTPTS'] if trim_end is not None else [])
        filters.append(f"adelay={milliseconds:.6f}:all=1")
        result = subprocess.run([ffmpeg_executable(), "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
                                 "-i", str(source), "-vn", "-af", ','.join(filters),
                                 "-c:a", "libvorbis", "-q:a", "6", str(output)],
                                capture_output=True, timeout=240,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError(f"Could not add the audio lead-in: {exc}") from exc
    if result.returncode or not output.is_file():
        raise ValueError("Could not add the audio lead-in: " + result.stderr.decode(errors="replace")[:350])
