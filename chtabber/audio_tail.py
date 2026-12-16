"""Detect trailing silence without cutting charted notes, lyrics, or audible fades."""
import re
import subprocess
from dataclasses import replace
import copy

from .audio import ffmpeg_executable


def trailing_silence_cut(source, protected_end=0.0):
    try:
        result = subprocess.run([ffmpeg_executable(), '-hide_banner', '-nostdin', '-i', str(source),
                                 '-af', 'silencedetect=noise=-55dB:d=3', '-f', 'null', '-'],
                                capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=240,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError(f'Could not inspect trailing silence: {exc}') from exc
    if result.returncode:
        raise ValueError('Could not decode audio while inspecting trailing silence.')
    duration_match = re.search(r'Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)', result.stderr)
    if not duration_match:
        return None
    hours, minutes, seconds = map(float, duration_match.groups())
    duration = hours * 3600 + minutes * 60 + seconds
    starts = re.findall(r'silence_start:\s*([\d.]+)', result.stderr)
    ends = re.findall(r'silence_end:\s*([\d.]+)', result.stderr)
    if not starts or not ends or abs(float(ends[-1]) - duration) > .2:
        return None
    start = float(starts[-1])
    if start <= .05 or duration - start < 5:
        return None  # Entirely silent practice files and short fades are preserved.
    cut = max(start + .75, protected_end + .25)
    return (cut, duration - cut) if duration - cut >= 3 else None


def reconcile_chart_tail(song, track, cutoff_seconds, chart_offset_ms=0):
    """Discard a few terminal score artifacts inside confirmed trailing silence.

    A large disagreement is likely the wrong recording and must not be silently
    repaired. Only up to four final attack groups can be removed automatically.
    """
    limit = song.tick_at_seconds(max(0, cutoff_seconds-chart_offset_ms/1000))
    late_ticks = {note.tick for note in track.notes if note.tick >= limit}
    if len(late_ticks) > 4:
        return song, track, 'Trailing silence disagrees with more than four score attacks; check the recording/tab version. Notes were retained.'
    kept = []
    clipped = 0
    for note in track.notes:
        if note.tick >= limit:
            continue
        duration = min(note.duration, limit-note.tick)
        clipped += duration < note.duration
        kept.append(replace(note, duration=duration))
    if not kept or (not late_ticks and not clipped):
        return song, track, None
    song = copy.deepcopy(song)
    song.end_tick = min(song.end_tick, limit)
    song.measure_ticks = [tick for tick in song.measure_ticks if tick < limit] + [limit]
    song.markers = {tick: label for tick, label in song.markers.items() if tick < limit}
    song.solos = [(start, min(end, limit)) for start, end in song.solos if start < limit]
    message = f'Removed {len(late_ticks)} unsupported terminal score attacks and shortened {clipped} holds inside confirmed trailing audio silence.'
    return song, replace(track, notes=kept), message
