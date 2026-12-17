"""Guitar-aware chart adaptation and practice structure.

Source techniques are authoritative. Inference fills incomplete tablature using
register, string/fret motion, rhythmic continuity, and existing legato cues.
It does not label every fast passage as two-handed tapping.
"""
from bisect import bisect_right
from collections import defaultdict
import copy
import re

from .model import RESOLUTION, Song, Track
from .repeats import reuse_inferred_techniques


def sounding_pitch(tuning: int, fret: int, natural_harmonic=False) -> int:
    if natural_harmonic:
        partials = {12: 12, 7: 19, 19: 19, 5: 24, 24: 24}
        return tuning + partials.get(fret, fret)
    return tuning + fret


def parse_technique_ranges(text: str):
    """3:06-3:30=tap, 20-25=hopo. Times refer to the backing recording."""
    result = []

    def seconds(value):
        parts = value.strip().split(":")
        if len(parts) not in {1, 2}:
            raise ValueError("Use seconds or minutes:seconds for technique ranges.")
        try:
            values = [float(part) for part in parts]
        except ValueError as exc:
            raise ValueError("Invalid technique-range time.") from exc
        if any(not 0 <= value <= 14400 for value in values) or (len(parts) == 2 and values[1] >= 60):
            raise ValueError("Technique-range times must be finite, nonnegative, and no longer than four hours.")
        return values[0] if len(values) == 1 else values[0] * 60 + values[1]

    for entry in text.split(","):
        if not entry.strip():
            continue
        match = re.fullmatch(r"\s*([^=]+)=\s*(tap|hopo|strum)\s*", entry, re.IGNORECASE)
        if not match or len(match.group(1).split("-")) != 2:
            raise ValueError("Use technique ranges like 3:06-3:30=tap, 20-25=hopo.")
        begin, finish = map(seconds, match.group(1).split("-"))
        if not begin < finish <= 14400:
            raise ValueError("Technique-range end must be after its start, within four hours.")
        result.append((begin, finish, match.group(2).lower()))
    return result


def _bar_ticks(song: Song, track: Track):
    if len(song.measure_ticks) >= 2:
        return song.measure_ticks
    end = max(song.end_tick, max((n.tick + n.duration for n in track.notes), default=0))
    ticks, position = [0], 0
    changes = sorted(song.signatures)
    while position < end:
        index = bisect_right(changes, position) - 1
        numerator, denominator = song.signatures[changes[max(0, index)]]
        length = max(1, round(RESOLUTION * 4 * numerator / denominator))
        following = changes[index + 1] if index + 1 < len(changes) else None
        position = min(position + length, following) if following is not None else position + length
        ticks.append(position)
    return ticks


def _monophonic_runs(track: Track):
    groups = defaultdict(list)
    for note in track.notes:
        groups[note.tick].append(note)
    runs, run = [], []
    for tick, notes in sorted(groups.items()):
        note = notes[0]
        eligible = len(notes) == 1 and not note.open and not note.palm_muted and note.pitch >= 55
        if not eligible or (run and tick - run[-1].tick > RESOLUTION // 2):
            if run:
                runs.append(run)
            run = []
        if eligible:
            run.append(note)
    if run:
        runs.append(run)
    return runs


def _legato_runs(track: Track):
    runs = _monophonic_runs(track)
    qualified = []
    for notes in runs:
        if len(notes) < 8:
            continue
        intervals = [b.pitch - a.pitch for a, b in zip(notes, notes[1:])]
        changing = sum(interval != 0 for interval in intervals) / len(intervals)
        cues = sum(note.hopo is True or note.tap for note in notes)
        average_gap = (notes[-1].tick - notes[0].tick) / (len(notes) - 1)
        scalar = sum(0 < abs(interval) <= 5 for interval in intervals) / len(intervals)
        motif = max((sum(notes[i].pitch == notes[i - period].pitch for i in range(period, len(notes))) /
                     (len(notes) - period) for period in range(2, min(32, len(notes) // 4) + 1)), default=0)
        # A repeated high-register figure with partial hammer/pull markings is
        # strong legato evidence. Scalar sixteenth-note lead runs can also qualify.
        supported = cues >= max(2, len(notes) * 0.08) and motif >= 0.75
        fast_scalar = len(notes) >= 12 and average_gap <= RESOLUTION / 4 and scalar >= 0.8
        physical_pairs = sum(a.string is not None and a.string == b.string and a.fret is not None and b.fret is not None
                             and 0 < abs(a.fret - b.fret) <= 5 for a, b in zip(notes, notes[1:])) / len(intervals)
        unmarked_figure = (len(notes) >= 16 and average_gap <= RESOLUTION / 2 and motif >= .7
                           and len({n.pitch for n in notes}) >= 6 and physical_pairs >= .4)
        if changing >= 0.75 and (supported or fast_scalar or unmarked_figure):
            qualified.append(notes)
    return qualified


def _source_solos(song, end):
    marked = sorted(song.markers.items())
    solos = list(song.solos)
    for index, (tick, label) in enumerate(marked):
        if re.search(r"\bsolo\b", label, re.IGNORECASE) and not re.search(r"\bend\b", label, re.IGNORECASE):
            finish = marked[index + 1][0] if index + 1 < len(marked) else end
            if finish > tick:
                solos.append((tick, finish))
    return solos


def _union_ranges(ranges):
    result = []
    for start, finish in sorted(ranges):
        if result and start <= result[-1][1]:
            result[-1] = (result[-1][0], max(finish, result[-1][1]))
        elif finish > start:
            result.append((start, finish))
    return result


def _infer_local_techniques(song, track):
    """Short physical phrases need not pass whole-run pitch/rhythm filters."""
    groups = defaultdict(list)
    for note in track.notes:
        groups[note.tick].append(note)
    solo = [notes[0] for _, notes in sorted(groups.items()) if len(notes) == 1]
    added = 0
    # Short same-string hammer/pull destinations need not form a long run.
    for previous, note in zip(solo, solo[1:]):
        if (previous.string is not None and previous.string == note.string
                and previous.fret is not None and note.fret is not None
                and not any(n.open or n.palm_muted for n in (previous, note))
                and previous.tick + previous.duration == note.tick
                and 0 < note.tick-previous.tick <= RESOLUTION // 4
                and 0 < abs(note.fret-previous.fret) <= 5 and not note.hopo):
            note.hopo = True
            added += 1
    # Three-note hammer/pull turns, including fragments separated by low chugs.
    for first, middle, last in zip(solo, solo[1:], solo[2:]):
        if any(n.open or n.palm_muted or n.string is None or n.fret is None for n in (first, middle, last)):
            continue
        if not first.string == middle.string == last.string:
            continue
        continuous = (first.tick + first.duration == middle.tick and middle.tick + middle.duration == last.tick
                      and max(middle.tick-first.tick, last.tick-middle.tick) <= 480)
        reachable = 0 < abs(first.fret-middle.fret) <= 5 and 0 < abs(middle.fret-last.fret) <= 5
        cue = first.hopo or middle.hopo or last.hopo
        turn = first.fret == last.fret and max(middle.tick-first.tick, last.tick-middle.tick) <= 240
        if continuous and reachable and (cue or turn):
            for note in (middle, last):
                if not note.hopo:
                    note.hopo = True
                    added += 1
    # Wide-reach pedal tapping can cross strings. Require repeated occurrences,
    # not merely a high fret or an isolated octave jump.
    candidates = []
    for index, note in enumerate(solo):
        if index == 0 or note.fret is None or note.string is None or note.fret < 17 or note.palm_muted or note.open:
            continue
        previous = solo[index-1]
        if previous.fret is None or previous.string is None or previous.palm_muted:
            continue
        if (0 <= note.tick - (previous.tick + previous.duration) <= 1
                and song.seconds_at(note.tick)-song.seconds_at(previous.tick) <= .3
                and note.fret-previous.fret >= 9 and abs(note.string-previous.string) <= 2):
            candidates.append(note)
    for note in candidates:
        neighbors = [other for other in candidates if abs(song.seconds_at(other.tick)-song.seconds_at(note.tick)) <= 12
                     and other.fret == note.fret and other.string == note.string]
        if len(neighbors) >= 3:
            note.tap = True
    return added


def _technical_taps(song, track):
    """An explicit gameplay style, not a claim about the recorded picking hand."""
    groups = defaultdict(list)
    for note in track.notes:
        groups[note.tick].append(note)
    figures, run = [], []
    for tick, chord in sorted(groups.items()):
        note = chord[0]
        eligible = len(chord) == 1 and not note.open and not note.palm_muted and note.pitch >= 55
        if not eligible or (run and (song.seconds_at(tick)-song.seconds_at(run[-1].tick) > .28 or run[-1].tick+run[-1].duration < tick)):
            if run:
                figures.append(run)
            run = []
        if eligible:
            run.append(note)
    if run:
        figures.append(run)
    for figure in figures:
        if len(figure) < 8 or len({note.pitch for note in figure}) < 4:
            continue
        intervals = [abs(b.pitch-a.pitch) for a, b in zip(figure, figure[1:])]
        changing = sum(value > 0 for value in intervals) / len(intervals)
        if changing >= .75 and (sum(bool(n.hopo) for n in figure) >= 2 or max(n.pitch for n in figure)-min(n.pitch for n in figure) >= 12):
            for note in figure[1:]:
                note.tap = True


def _consistent_motif_hopos(track, technical=False):
    """Repeated audible five-note motifs should not change technique by fingering."""
    groups = defaultdict(list)
    for note in track.notes:
        groups[note.tick].append(note)
    ordered = sorted(groups.items())
    motifs = defaultdict(list)
    for index in range(2, len(ordered)-2):
        window = ordered[index-2:index+3]
        if any(len(notes) != 1 for _, notes in window):
            continue
        notes = [notes[0] for _, notes in window]
        if any(note.open or note.palm_muted for note in notes[1:4]):
            continue
        gaps = tuple(b.tick-a.tick for a, b in zip(notes, notes[1:]))
        if max(gaps) > RESOLUTION or notes[1].pitch == notes[2].pitch:
            continue
        key = tuple(note.pitch for note in notes), gaps
        motifs[key].append(notes[2])
    changed = 0
    for notes in motifs.values():
        if technical and len(notes) >= 2 and any(note.tap for note in notes):
            for note in notes:
                note.tap = True
        if len(notes) >= 3 and sum(bool(note.hopo) for note in notes) >= 2:
            for note in notes:
                if not note.hopo and not note.tap:
                    note.hopo = True
                    changed += 1
    return changed


def analyze_guitar(song: Song, track: Track, *, infer_techniques=True, infer_sections=True,
                   technique_ranges: str = "", chart_offset_ms=0, profile='guitar'):
    song, track = copy.deepcopy(song), copy.deepcopy(track)
    original_track = copy.deepcopy(track)
    original_markers = set(song.markers)
    bars = _bar_ticks(song, track)
    if not song.measure_ticks:
        song.measure_ticks = bars
    end = max(song.end_tick, max((n.tick + n.duration for n in track.notes), default=0))
    runs = _legato_runs(track) if profile in {'guitar', 'technical'} else []
    inferred = 0
    if infer_techniques:
        source_cues = {id(note) for note in track.notes if note.hopo or note.tap}
        if profile in {'guitar', 'technical'}:
            inferred += _infer_local_techniques(song, track)
        for run in runs:
            uncued = not any(id(n) in source_cues for n in run)
            for previous, note in zip(run, run[1:]):
                # With no tab technique cues, eighth-note figures only imply
                # legato on reachable same-string destinations, not string skips.
                if uncued and note.tick - previous.tick > RESOLUTION / 4:
                    if previous.string is None or previous.string != note.string or previous.fret is None or note.fret is None or not 0 < abs(previous.fret - note.fret) <= 5:
                        continue
                if note.pitch != previous.pitch and not note.tap and not note.hopo:
                    note.hopo = True
                    inferred += 1
        # Only infer taps from a physical tapping figure: one string, high pedal
        # notes alternating with lower frets, a wide reach, and existing legato.
        for run in runs:
            frets = [n.fret for n in run if n.fret is not None]
            strings = {n.string for n in run}
            if len(frets) == len(run) and len(strings) == 1 and None not in strings and max(frets) >= 17 and max(frets) - min(frets) >= 9:
                high = max(frets)
                indices = [index for index, note in enumerate(run) if note.fret == high]
                alternating = len(indices) >= 4 and all(b - a in {2, 3} for a, b in zip(indices, indices[1:]))
                if alternating:
                    for note in run:
                        if note.fret == high:
                            note.tap = True
        if profile == 'technical':
            _technical_taps(song, track)
            song.warnings.append('Technical profile uses tap notes for qualifying continuous lead figures as a gameplay choice; this does not assert two-handed tapping in the recording.')
    if infer_techniques and profile in {'guitar', 'technical'}:
        inferred += _consistent_motif_hopos(track, technical=profile == 'technical')
    if infer_techniques:
        reused = reuse_inferred_techniques(original_track, track, bars[::2])
        if reused:
            song.warnings.append(f'Reused repeated-passage technique patterns for {reused} notes; source variations and manual overrides are preserved.')
    overrides = parse_technique_ranges(technique_ranges)
    overridden = 0
    for note in track.notes:
        time = song.seconds_at(note.tick) + chart_offset_ms / 1000
        for start, finish, mode in overrides:
            if start <= time < finish:
                note.tap = mode == "tap"
                note.hopo = mode == "hopo"
                note.technique_override = mode
                overridden += 1
    if overrides:
        song.warnings.append(f"Applied explicit tap/HOPO/strum time ranges to {overridden} source notes.")
    taps = sum(note.tap for note in track.notes)
    if taps:
        song.warnings.append(f"Chart includes {taps} tap-note destinations from source markings, tapping inference, or explicit ranges.")
    if inferred:
        song.warnings.append(f"Guitar-aware mode inferred {inferred} legato HOPO destinations from continuous lead phrases; review inferred techniques.")
    solos = _source_solos(song, end)
    if infer_sections:
        # Preserve source labels. Infer neutral practice labels, not invented
        # verse/chorus names, where a tab supplies no arrangement information.
        by_tick = defaultdict(list)
        for note in track.notes:
            by_tick[note.tick].append(note)
        motifs, prior_key = {}, None
        outro_count = 0
        groups = sorted(by_tick.items())
        for index in range(0, max(0, len(bars) - 1), 4):
            start, finish = bars[index], bars[min(index + 4, len(bars) - 1)]
            events = [(tick, notes) for tick, notes in groups if start <= tick < finish]
            if not events:
                key = ("rest",)
                name = "Break"
            else:
                key = tuple((tick - start, tuple(sorted((n.pitch, n.open) for n in notes))) for tick, notes in events)
                if key not in motifs:
                    motifs[key] = len(motifs) + 1
                monophonic = sum(len(notes) == 1 for tick, notes in events) / len(events)
                name = ("Lead" if monophonic >= 0.85 else "Riff") + f" {motifs[key]}"
            if index == 0:
                if not song.markers:
                    song.markers[0] = "Intro"
            elif key != prior_key or index % 8 == 0:
                if not any(start <= marked < finish for marked in song.markers):
                    if index >= (len(bars) - 1) * 0.88:
                        outro_count += 1
                        name = f"Outro {outro_count}"
                    song.markers[start] = name
            prior_key = key
        lead_solos = [run for run in _monophonic_runs(track) if len(run) >= 16 and
                      sum(n.pitch for n in run) / len(run) >= 67 and len({n.pitch for n in run}) >= 6 and
                      max(n.pitch for n in run) - min(n.pitch for n in run) >= 7]
        for run in runs + lead_solos:
            if len(run) < 16 or run[-1].tick - run[0].tick < RESOLUTION * 4:
                continue
            start, finish = run[0].tick, run[-1].tick + run[-1].duration
            solos.append((start, finish))
            if not any(start <= marked < finish for marked in song.markers if "solo" in song.markers[marked].lower()):
                label = "Outro lead / Solo" if start >= end * 0.8 else "Lead solo"
                if start not in original_markers:
                    song.markers[start] = label
        if not song.markers:
            song.markers[0] = "Intro"
    song.solos = _union_ranges(solos)
    if infer_sections:
        added = len(set(song.markers) - original_markers)
        song.warnings.append(f"Inferred {added} practice section markers and {len(song.solos)} solo ranges from lead phrases; source labels are preserved.")
    return song, track
