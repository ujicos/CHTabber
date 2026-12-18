"""Exact source-passage matching without copying absolute timing or variations."""
from bisect import bisect_right
from collections import defaultdict

from .model import RESOLUTION


def repeated_passages(track, boundaries=None, *, techniques=False):
    """Return repeated two-bar windows, retaining leading rests and note lengths.

    Fingerprints use absolute pitches: transpositions and ornamented versions
    are different music. Technique matching additionally preserves explicit
    picking/tapping and fingering differences in the original tab.
    """
    if not track.notes:
        return []
    starts = sorted(set(boundaries or []))
    if not starts:
        end = max(n.tick+n.duration for n in track.notes)
        starts = list(range(0, end+RESOLUTION*8, RESOLUTION*8))
    elif len(starts) == 1:
        starts.append(starts[0]+RESOLUTION*8)
    width = starts[-1]-starts[-2]
    if max(n.tick for n in track.notes) >= starts[-1]:
        starts.append(starts[-1]+width)
    windows = defaultdict(lambda: defaultdict(list))
    for note in track.notes:
        index = bisect_right(starts, note.tick)-1
        if 0 <= index < len(starts)-1:
            windows[index][note.tick].append(note)
    families = defaultdict(list)
    for index, groups in windows.items():
        if len(groups) < 4:
            continue  # Single attacks are not evidence of a repeated passage.
        origin = starts[index]
        events = []
        for tick, notes in sorted(groups.items()):
            voices = []
            for note in notes:
                voice = (note.pitch, note.open, note.duration, note.palm_muted, note.compact_voicing)
                if techniques:
                    voice += (note.string, note.fret, note.hopo, note.tap, note.technique_override)
                voices.append(voice)
            events.append((tick-origin, tuple(sorted(voices, key=repr))))
        key = starts[index+1]-origin, tuple(events)
        families[key].append(tuple(sorted(groups)))
    result = [occurrences for occurrences in families.values() if len(occurrences) > 1]
    # Audio analysis validates these families against the harmonic recording.
    # Keep local timing jitter, while requiring identical pitches at every step.
    tagged = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for note in track.notes:
        if note.audio_pattern is not None:
            family, occurrence, step = note.audio_pattern
            tagged[family][occurrence][step].append(note)
    for occurrences in tagged.values():
        candidates = defaultdict(list)
        for steps in occurrences.values():
            signature = []
            ticks = []
            for step, notes in sorted(steps.items()):
                if len({n.tick for n in notes}) != 1:
                    break
                voices = [(n.pitch, n.open, n.palm_muted, n.compact_voicing) +
                          ((n.hopo, n.tap, n.technique_override) if techniques else ()) for n in notes]
                signature.append((step, tuple(sorted(voices, key=repr))))
                ticks.append(notes[0].tick)
            else:
                if len(ticks) >= 4 and ticks == sorted(set(ticks)):
                    candidates[tuple(signature)].append(tuple(ticks))
        result.extend(group for group in candidates.values() if len(group) > 1 and group not in result)
    return result


def reuse_fret_patterns(track, mapped, boundaries=None):
    """Choose one existing rendition of each exact repeat and reuse its colors.

    Sustain clipping still runs afterward against each occurrence's next attack.
    Prefer the rendition which best connects to all neighboring passages.
    """
    groups = defaultdict(list)
    pitches = defaultdict(set)
    for tick, lane, duration in mapped:
        groups[tick].append((lane, duration))
    for note in track.notes:
        pitches[note.tick].add(None if note.open else note.pitch)
    ticks = sorted(groups)
    positions = {tick:i for i,tick in enumerate(ticks)}

    def edge_cost(left, right, lanes_left, lanes_right):
        a,b = pitches[left],pitches[right]
        if len(a) != 1 or len(b) != 1 or None in a or None in b:
            return 0
        if len(lanes_left) != 1 or len(lanes_right) != 1:
            return 0
        direction = next(iter(b))-next(iter(a))
        motion = lanes_right[0]-lanes_left[0]
        if direction and not motion:
            return 10  # Never prefer hiding a changed note over a position reset.
        return int((direction and direction*motion < 0) or (not direction and motion))

    for occurrences in repeated_passages(track, boundaries):
        patterns = {tuple(tuple(lane for lane,_ in groups[t]) for t in occurrence)
                    for occurrence in occurrences}
        if len(patterns) <= 1:
            continue
        def cost(pattern):
            errors = changes = 0
            for occurrence in occurrences:
                for i,tick in enumerate(occurrence):
                    current = tuple(lane for lane,_ in groups[tick])
                    changes += sum(a != b for a,b in zip(current,pattern[i]))
                    if i:
                        errors += edge_cost(occurrence[i-1],tick,pattern[i-1],pattern[i])
                first,last = positions[occurrence[0]],positions[occurrence[-1]]
                if first:
                    prior = ticks[first-1]
                    errors += edge_cost(prior,occurrence[0],tuple(l for l,d in groups[prior]),pattern[0])
                if last+1 < len(ticks):
                    following = ticks[last+1]
                    errors += edge_cost(occurrence[-1],following,pattern[-1],tuple(l for l,d in groups[following]))
            return errors,changes,pattern
        chosen = min(patterns,key=cost)
        for occurrence in occurrences:
            for tick,lanes in zip(occurrence,chosen):
                groups[tick] = list(zip(lanes,(d for l,d in groups[tick])))
    return [(tick,lane,duration) for tick in ticks for lane,duration in groups[tick]]


def reuse_inferred_techniques(original, interpreted, boundaries=None):
    """Reuse inferred choices only when the original techniques also match."""
    groups = defaultdict(list)
    for note in interpreted.notes:
        groups[note.tick].append(note)
    changed = 0
    for occurrences in repeated_passages(original,boundaries,techniques=True):
        patterns = []
        for occurrence in occurrences:
            patterns.append(tuple(tuple((n.tap,n.hopo) for n in sorted(groups[t],key=lambda n:n.pitch))
                                  for t in occurrence))
        # Reuse a complete existing interpretation, rather than combining each
        # repeat's most aggressive technique into a new, over-tapped rendition.
        chosen = min(set(patterns),key=lambda p:(-patterns.count(p),sum(tap for chord in p for tap,hopo in chord),repr(p)))
        for occurrence in occurrences:
            for tick,chord in zip(occurrence,chosen):
                for note,(tap,hopo) in zip(sorted(groups[tick],key=lambda n:n.pitch),chord):
                    changed += (note.tap,note.hopo) != (tap,hopo)
                    note.tap,note.hopo = tap,hopo
    return changed
