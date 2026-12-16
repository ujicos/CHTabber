"""Heuristic intensity estimates and deterministic reductions of Expert guitar."""
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass

from .model import RESOLUTION


@dataclass(frozen=True)
class Rating:
    tier: int
    average_nps: float
    peak_nps: float


def validate_rating(value):
    if value is not None and (type(value) is not int or not 0 <= value <= 6):
        raise ValueError("Guitar intensity must be automatic or a whole number from 0 to 6.")


def _groups(notes):
    groups = defaultdict(list)
    for tick, lane, length in notes:
        groups[tick].append((lane, length))
    return sorted(groups.items())


def estimate_rating(song, notes):
    """Rate the Expert part, ignoring leading silence and counting chord attacks once.

    This is an editable estimate, not a pass/FC prediction or calibrated ranking.
    Four-second bursts, chord load and rapid fret changes supplement average NPS.
    """
    groups = _groups(notes)
    if not groups:
        return Rating(0, 0.0, 0.0)
    times = [song.seconds_at(tick) for tick, _ in groups]
    end = max(song.seconds_at(tick + length) for tick, chord in groups for _, length in chord)
    duration = max(4.0, end - times[0])
    average = len(groups) / duration
    left = 0
    peak = 0.0
    for right, time in enumerate(times):
        while times[left] <= time - 4:
            left += 1
        peak = max(peak, (right - left + 1) / 4)
    chord_load = sum(len(chord) - 1 for _, chord in groups) / len(groups)
    rapid_changes = sum(b - a < .2 and tuple(x[0] for x in left_group[1]) != tuple(x[0] for x in right_group[1])
                        for a, b, left_group, right_group in zip(times, times[1:], groups, groups[1:])) / max(1, len(groups) - 1)
    stretch = sum(len(chord) > 1 and max(lane for lane, _ in chord) - min(lane for lane, _ in chord) >= 3
                  for _, chord in groups) / len(groups)
    load = .60 * average + .30 * peak + .65 * chord_load + .35 * rapid_changes + .35 * stretch
    tier = bisect_right([1.0, 2.0, 3.2, 4.5, 6.0, 8.0], load)
    return Rating(tier, average, peak)


def _reduce(song, notes, *, step, seconds_gap, frets, max_chord, sustain_gap):
    groups = _groups(notes)
    if not groups:
        return []
    bars = sorted(song.measure_ticks) or [groups[0][0]]
    buckets = {}
    for tick, chord in groups:
        index = max(0, bisect_right(bars, tick) - 1)
        origin = bars[index]
        cell = (tick - origin + step // 2) // step
        center = origin + cell * step
        key = index, cell
        # Favor beat-aligned attacks without moving any note off its real time.
        priority = abs(tick - center), tick
        if key not in buckets or priority < buckets[key][0]:
            buckets[key] = priority, (tick, chord)
    choices = dict((tick, chord) for _, (tick, chord) in buckets.values())
    choices[groups[0][0]] = groups[0][1]
    selected = []
    previous_time = None
    for tick, chord in sorted(choices.items()):
        time = song.seconds_at(tick)
        if selected and (tick - selected[-1][0] < step * .75 or time - previous_time < seconds_gap - 1e-9):
            continue
        selected.append((tick, chord))
        previous_time = time
    result = []
    previous_source = previous_lanes = None
    for index, (tick, chord) in enumerate(selected):
        source = tuple(lane for lane, _ in chord)
        if 7 in source:
            reduced = {7: max(length for _, length in chord)}
        else:
            reduced = {}
            for lane, length in chord:
                mapped = round(lane * (frets - 1) / 4)
                reduced[mapped] = max(reduced.get(mapped, 0), length)
            lanes = sorted(reduced)
            if len(lanes) > max_chord:
                lanes = [lanes[-1]] if max_chord == 1 else [lanes[0], lanes[-1]]
            reduced = {lane: reduced[lane] for lane in lanes}
            # Keep visible single-note changes where the reduced fret range permits.
            if len(reduced) == 1 and source != previous_source and tuple(reduced) == previous_lanes and previous_source and 7 not in previous_source:
                lane = next(iter(reduced))
                direction = 1 if sum(source) / len(source) > sum(previous_source) / len(previous_source) else -1
                target = lane + direction
                if not 0 <= target < frets:
                    target = lane - direction
                reduced = {target: reduced[lane]}
        following = selected[index + 1][0] if index + 1 < len(selected) else None
        for lane, length in sorted(reduced.items()):
            if following is not None:
                length = min(length, max(0, following - tick - sustain_gap))
            if length < RESOLUTION // 2:
                length = 0
            result.append((tick, lane, length))
        previous_source, previous_lanes = source, tuple(sorted(reduced))
    return result


def generate_lower_difficulties(song, expert, sustain_gap_beats=.25):
    """Nested reductions: retain actual attack times, simplify rhythm then frets.

    Hard: five colors/two-note chords. Medium: four colors/two-note chords.
    Easy: three colors/single notes. Open attacks remain open on every level.
    """
    gap = round(sustain_gap_beats * RESOLUTION)
    hard = _reduce(song, expert, step=240, seconds_gap=.12, frets=5, max_chord=2, sustain_gap=gap)
    medium = _reduce(song, hard, step=480, seconds_gap=.25, frets=4, max_chord=2, sustain_gap=gap)
    easy = _reduce(song, medium, step=960, seconds_gap=.45, frets=3, max_chord=1, sustain_gap=gap)
    return {"Easy": easy, "Medium": medium, "Hard": hard}
