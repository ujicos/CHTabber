from bisect import bisect_right
from dataclasses import replace

from .model import Note, Track, RESOLUTION
from .guitar import _legato_runs, _monophonic_runs


def uncovered_guitar_sections(song, lead, backing):
    """Find substantial empty lead windows with clearly active backing guitar."""
    bars=song.measure_ticks
    if len(bars)<2:
        return []
    result=[]
    for index in range(0,len(bars)-1,4):
        start,end=bars[index],bars[min(index+4,len(bars)-1)]
        lead_attacks={n.tick for n in lead.notes if start<=n.tick<end}
        backing_attacks={n.tick for n in backing.notes if start<=n.tick<end}
        if not lead_attacks and len(backing_attacks)>=4:
            result.append((start,end))
    return result


def merge_lead_rhythm(lead: Track, rhythm: Track, mode: str = "gaps",
                      phrase_starts: list[int] | None = None) -> tuple[Track, int]:
    """Choose phrase focus, fill lead rests, or explicitly layer both parts."""
    if lead.id == rhythm.id:
        raise ValueError("Choose different lead and rhythm tracks.")
    if mode not in {"blend", "gaps", "layer"}:
        raise ValueError("Merge style must be blend, gaps, or layer.")
    if mode == "blend":
        return _focus_parts(lead, rhythm, phrase_starts)
    if mode == "layer":
        notes = [replace(n, priority=1) for n in lead.notes] + [replace(n, priority=0) for n in rhythm.notes]
        return Track(lead.id, f"{lead.name} + {rhythm.name}", sorted(notes, key=lambda n: (n.tick, n.pitch))), len(rhythm.notes)
    occupied = []
    for note in sorted(lead.notes, key=lambda n: n.tick):
        end = note.tick + max(1, note.duration)
        if occupied and note.tick <= occupied[-1][1]:
            occupied[-1] = (occupied[-1][0], max(end, occupied[-1][1]))
        else:
            occupied.append((note.tick, end))
    starts = [start for start, _ in occupied]
    rhythm_ticks = sorted({note.tick for note in rhythm.notes})
    added = []
    for note in rhythm.notes:
        index = bisect_right(starts, note.tick) - 1
        if index >= 0 and note.tick < occupied[index][1]:
            continue
        next_start = starts[index + 1] if index + 1 < len(starts) else None
        duration = note.duration if next_start is None else min(note.duration, next_start - note.tick)
        if duration > 0:
            hopo = note.hopo
            previous_index = bisect_right(rhythm_ticks, note.tick - 1) - 1
            gap_start = occupied[index][1] if index >= 0 else 0
            if hopo and (previous_index < 0 or rhythm_ticks[previous_index] < gap_start):
                hopo = False  # Its hammer origin was hidden behind the lead.
            added.append(replace(note, duration=duration, hopo=hopo))
    return Track(lead.id, f"{lead.name} + {rhythm.name}", sorted(lead.notes + added, key=lambda n: (n.tick, n.pitch))), len(added)


def _slice(track, start, end):
    notes = []
    for note in track.notes:
        finish = min(end, note.tick + note.duration)
        begin = max(start, note.tick)
        if finish > begin:
            notes.append(replace(note, tick=begin, duration=finish - begin,
                                 hopo=False if begin != note.tick else note.hopo))
    return Track(track.id, track.name, notes)


def _profile(track):
    from collections import defaultdict
    groups = defaultdict(list)
    for note in track.notes:
        groups[note.tick].append(note)
    active, polyphonic, signatures = [], 0, []
    for tick, notes in sorted(groups.items()):
        active = [note for note in active if note.tick + note.duration > tick] + notes
        polyphonic += len({note.pitch for note in active}) > 1
        signatures.append(tuple(sorted({note.pitch for note in notes})))
    count = len(signatures)
    movement = sum(a != b for a, b in zip(signatures, signatures[1:])) / max(1, count - 1)
    pitches = {note.pitch for note in track.notes}
    motif = max((sum(signatures[i] == signatures[i - period] for i in range(period, count)) / (count - period)
                 for period in range(2, min(16, count // 3) + 1)), default=0)
    narrow_repeat = bool(pitches) and len(pitches) <= 4 and max(pitches) - min(pitches) <= 7 and motif >= 0.75
    return polyphonic / max(1, count), movement, narrow_repeat


def _focus_parts(lead, rhythm, phrase_starts):
    """Choose a real instrumental part per phrase, never sum unrelated melodies.

    A repetitive background lead can give way to a more voiced rhythm riff.
    Authored lead chords and technical gestures keep priority. True chords and
    tied dyads come from the chosen part; the other part fills only its rests.
    """
    all_notes = lead.notes + rhythm.notes
    if not all_notes:
        return Track(lead.id, f"{lead.name} + {rhythm.name}"), 0
    end = max(note.tick + note.duration for note in all_notes)
    origin = phrase_starts[0] if phrase_starts else min(note.tick for note in all_notes)
    boundaries = sorted(set([origin, end] + ([tick for tick in phrase_starts if origin < tick < end] if phrase_starts else
                                             list(range(origin, end, RESOLUTION * 16)))))
    technical = [(run[0].tick, run[-1].tick + run[-1].duration) for run in _legato_runs(lead)]
    technical += [(run[0].tick, run[-1].tick + run[-1].duration) for run in _monophonic_runs(lead)
                  if len(run) >= 16 and sum(n.pitch for n in run) / len(run) >= 67 and len({n.pitch for n in run}) >= 6]
    decisions = []
    for segment_index, (start, finish) in enumerate(zip(boundaries, boundaries[1:])):
        primary, backing = _slice(lead, start, finish), _slice(rhythm, start, finish)
        chosen = "lead"
        if not primary.notes:
            chosen = "rhythm"
        elif backing.notes:
            lead_poly, movement, repeated = _profile(primary)
            backing_poly, _, _ = _profile(backing)
            protected = any(note.hopo or note.tap for note in primary.notes) or any(a < finish and b > start for a, b in technical)
            # A high melodic line remains foreground even when repeated picked
            # notes lower its change ratio and it has no legato annotations.
            lead_pitches = {note.pitch for note in primary.notes}
            mean_lead = sum(note.pitch for note in primary.notes) / len(primary.notes)
            mean_backing = sum(note.pitch for note in backing.notes) / len(backing.notes)
            melodic_lead = (lead_poly < 0.15 and len(primary.notes) >= 8 and len(lead_pitches) >= 3
                            and max(lead_pitches) - min(lead_pitches) >= 3
                            and mean_lead >= 67 and mean_lead - mean_backing >= 12)
            # A lower-register bridge inside an ongoing lead passage stays lead.
            # Require high melodic neighbors on BOTH sides; a background ostinato
            # followed by a lead rest can still yield to a real rhythm riff.
            bridge = False
            if segment_index > 0 and segment_index+2 < len(boundaries):
                neighbors = [_slice(lead,boundaries[segment_index-1],start),
                             _slice(lead,finish,boundaries[segment_index+2])]
                bridge = (lead_poly < .15 and len(primary.notes) >= 8 and len(lead_pitches) >= 3
                          and max(lead_pitches)-min(lead_pitches) >= 3 and mean_lead-mean_backing >= 12
                          and all(len(part.notes) >= 8 and _profile(part)[0] < .15
                                  and sum(n.pitch for n in part.notes)/len(part.notes) >= 67 for part in neighbors))
            protected = protected or melodic_lead or bridge
            if not protected and lead_poly < 0.15 and backing_poly > lead_poly + 0.1 and (movement <= 0.55 or repeated):
                chosen = "rhythm"
            lead_attacks=len({n.tick for n in primary.notes})
            backing_attacks=len({n.tick for n in backing.notes})
            muted=sum(n.palm_muted for n in backing.notes)/len(backing.notes)
            if not protected and muted>=.25 and backing_attacks>=max(8,lead_attacks*2):
                chosen='rhythm'
        decisions.append((start, finish, chosen))
    # Matching pairs of source parts must not switch focus merely because one
    # occurrence has different neighbors. Keep the lead if either occurrence
    # established it as the foreground part.
    families = {}
    def fingerprint(track, start, finish):
        return tuple(sorted(((n.tick-start,n.duration,n.pitch,n.open,n.hopo,n.tap,n.palm_muted,n.compact_voicing)
                             for n in track.notes if start <= n.tick < finish), key=repr))
    for index,(start,finish,chosen) in enumerate(decisions):
        key = (finish-start, fingerprint(lead,start,finish), fingerprint(rhythm,start,finish))
        families.setdefault(key,[]).append(index)
    for occurrences in families.values():
        if len(occurrences) > 1 and any(decisions[i][2] == 'lead' for i in occurrences):
            for i in occurrences:
                start,finish,_ = decisions[i]
                decisions[i] = start,finish,'lead'
    segments = []
    for start,finish,chosen in decisions:
        if segments and segments[-1][2] == chosen:
            segments[-1] = (segments[-1][0], finish, chosen)
        else:
            segments.append((start, finish, chosen))
    result, rhythm_count = [], 0
    for start, finish, chosen in segments:
        primary, backing = _slice(lead, start, finish), _slice(rhythm, start, finish)
        if chosen == "lead":
            focused = Track(primary.id, primary.name, [replace(n, priority=1) for n in primary.notes])
            merged, added = merge_lead_rhythm(focused, backing, "gaps")
            rhythm_count += added
        else:
            focused = Track(backing.id, backing.name, [replace(n, priority=1) for n in backing.notes])
            merged, _ = merge_lead_rhythm(focused, primary, "gaps")
            rhythm_count += len(backing.notes)
        result.extend(merged.notes)
    return Track(lead.id, f"{lead.name} + {rhythm.name}", sorted(result, key=lambda n: (n.tick, n.pitch))), rhythm_count
