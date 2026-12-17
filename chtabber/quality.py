"""Observable mapping checks shared by all future exports."""
from collections import defaultdict

from .model import RESOLUTION
from .repeats import repeated_passages


def _minimum_resets(track, mapped):
    source = defaultdict(list)
    for note in track.notes:
        source[note.tick].append(note)
    required = 0
    costs = None
    previous = None
    for tick in sorted({tick for tick, _, _ in mapped}):
        group = source[tick]
        note = group[0]
        melodic = len(group) == 1 and not note.open
        interrupted = previous and (abs(note.pitch-previous.pitch) > 12 or tick > previous.tick+previous.duration+RESOLUTION//2)
        if not melodic or interrupted:
            if costs:
                required += min(costs.values())
            costs = None
            previous = None
        if not melodic:
            continue
        if costs is None:
            costs = dict.fromkeys(range(5), 0)
        else:
            direction = note.pitch-previous.pitch
            costs = {lane: min(cost + int(bool(direction and (lane-old)*direction < 0))
                               for old, cost in costs.items() if (lane != old if direction else lane == old))
                     for lane in range(5)}
        previous = note
    return required + (min(costs.values()) if costs else 0)


def audit_mapping(track, mapped, phrase_starts=None):
    source, output = defaultdict(list), defaultdict(list)
    for note in track.notes:
        source[note.tick].append(note)
    for tick, lane, _ in mapped:
        output[tick].append(lane)
    ordered = sorted(output)
    reversals, repeated = [], []
    for left, right in zip(ordered, ordered[1:]):
        a, b = source[left], source[right]
        if len(a) != 1 or len(b) != 1 or len(output[left]) != 1 or len(output[right]) != 1:
            continue
        if a[0].open or b[0].open or 7 in output[left] or 7 in output[right]:
            continue
        if right > left+a[0].duration+RESOLUTION//2 or abs(b[0].pitch-a[0].pitch) > 12:
            continue
        direction = b[0].pitch-a[0].pitch
        motion = output[right][0]-output[left][0]
        if direction and direction*motion <= 0:
            reversals.append((left, right))
        elif not direction and motion:
            repeated.append((left, right))
    contexts = defaultdict(list)
    for index in range(2, len(ordered)-2):
        ticks = ordered[index-2:index+3]
        notes = [source[tick] for tick in ticks]
        if any(len(group) != 1 or group[0].open for group in notes):
            continue
        notes = [group[0] for group in notes]
        if any(n.palm_muted for n in notes[1:4]) or any(n.hopo is None for n in notes):
            continue
        gaps = tuple(b.tick-a.tick for a, b in zip(notes, notes[1:]))
        if max(gaps) > RESOLUTION:
            continue
        center = notes[2]
        mode = 'tap' if center.tap else 'hopo' if center.hopo else 'strum'
        contexts[tuple(n.pitch for n in notes), gaps].append((center.tick, mode))
    mismatches = [notes for notes in contexts.values() if len(notes) >= 2 and len({mode for _, mode in notes}) > 1]
    required = _minimum_resets(track, mapped)
    repeats = repeated_passages(track, phrase_starts)
    repeat_mismatches = [family for family in repeats
                         if len({tuple(tuple(output[tick]) for tick in occurrence)
                                 for occurrence in family}) > 1]
    return {'pitch_reversals': reversals, 'required_position_resets': required,
            'avoidable_pitch_reversals': max(0, len(reversals)-required),
            'repeated_pitch_switches': repeated, 'technique_mismatches': mismatches,
            'repeated_passage_families': len(repeats), 'repeated_passage_mismatches': repeat_mismatches}
