"""A deliberately conservative, deterministic five-fret starting chart."""
from collections import defaultdict
from dataclasses import replace
from bisect import bisect_right
from itertools import combinations
import math
import re

from . import __version__
from .model import RESOLUTION, Song, Track
from .repeats import reuse_fret_patterns, repeated_passages


def text_value(value: str) -> str:
    return " ".join(str(value).replace("\x00", "").replace(";", ",").split())


def quoted(value: str) -> str:
    return text_value(value).replace('"', "'").replace("\\", "/")


def author_credit(author: str | None = None, tab_author: str | None = None) -> str:
    name = quoted(author or "").strip()
    # Pasted credits from previous exports should get one current version tag.
    name = re.sub(r"(?:\s*\(CHTabber v[^()]+\))+\s*$", "", name, flags=re.IGNORECASE).strip()
    if tab_author:
        label = f'Tab revision: {quoted(tab_author)}'
        if name != label and not name.endswith(' | '+label):
            name = f'{name} | {label}' if name else label
    return f"{name} (CHTabber v{__version__})" if name else f"CHTabber v{__version__}"


def _chord_anchors(events):
    """Keep transposed three-note voicings distinct across phrase boundaries."""
    families = defaultdict(set)
    for _, notes in events:
        pitches = tuple(notes)
        if len(pitches) == 3 and None not in pitches:
            families[tuple(p - pitches[0] for p in pitches)].add(pitches)
    palette = sorted((lanes for lanes in combinations(range(5),3) if lanes!=(0,2,4)),
                     key=lambda lanes:(sum(lanes),lanes))
    anchors = {}
    for chords in families.values():
        if 1 < len(chords) <= len(palette):
            ordered = sorted(chords)
            for index, chord in enumerate(ordered):
                anchors[chord] = palette[round(index * (len(palette) - 1) / (len(ordered) - 1))]
    return anchors


def _melody_anchors(events):
    """Reserve fret headroom across bar boundaries in compact melodic phrases."""
    anchors, run = {}, []
    def finish():
        pitches = sorted({next(iter(notes)) for _, notes in run})
        if len(run) >= 3 and 1 < len(pitches) <= 5:
            colors = ([1, 3] if len(pitches) == 2 else [round(i * 4 / (len(pitches)-1)) for i in range(len(pitches))])
            mapping = dict(zip(pitches, colors))
            for tick, notes in run:
                anchors[tick] = mapping[next(iter(notes))]
    for tick, notes in events:
        melodic = len(notes) == 1 and None not in notes
        register_shift = melodic and run and abs(next(iter(notes))-next(iter(run[-1][1]))) > 12
        if not melodic or register_shift or (run and tick > run[-1][0] + max(run[-1][1].values()) + RESOLUTION // 2):
            finish()
            run = []
        if melodic:
            run.append((tick, notes))
    finish()
    return anchors


def _octave_anchors(events, compact_ticks=None):
    """Keep written octave voicings varied; compact doubles are an opt-in style."""
    anchors,run = {},[]
    compact_ticks=compact_ticks or set()
    families=defaultdict(lambda:defaultdict(int))
    for tick,source in events:
        pitches=tuple(source)
        if tick not in compact_ticks and len(pitches)==2 and None not in pitches and pitches[1]-pitches[0] in (12,24):
            families[pitches[1]-pitches[0]][pitches[0]]+=1
    def finish():
        roots = sorted({min(source) for tick,source in run})
        if roots:
            compact=run[0][0] in compact_ticks
            if not compact:
                interval=max(run[0][1])-min(run[0][1])
                counts=families[interval]
                if len(counts)<=9:
                    roots=sorted(counts)
            palette=([(0,1),(1,2),(2,3),(3,4)] if compact else
                     [(0,2),(0,3),(1,4),(2,4)] if len(roots)<=4 else
                     [(0,1),(0,2),(1,2),(0,3),(1,3),(2,3),(1,4),(2,4),(3,4)])
            positions = {pitch:palette[round(i*(len(palette)-1)/max(1,len(roots)-1))] for i,pitch in enumerate(roots)}
            if len(roots)==1:
                positions[roots[0]]=(1,2) if compact else (1,3)
            for tick,source in run:
                anchors[tick] = positions[min(source)]
    for tick,source in events:
        pitches = tuple(source)
        octave = len(pitches)==2 and None not in pitches and pitches[1]-pitches[0] in (12,24)
        if not octave or (run and (tick > run[-1][0]+max(run[-1][1].values())+RESOLUTION//2
                                  or (tick in compact_ticks)!=(run[-1][0] in compact_ticks))):
            finish()
            run=[]
        if octave:
            run.append((tick,source))
    finish()
    return anchors


def _pedal_anchors(events):
    """Keep audible upper-note changes visible across repeated low pedals."""
    anchors = {}
    candidates = defaultdict(list)
    for i in range(1,len(events)-1):
        left,middle,right = events[i-1:i+2]
        if any(len(source)!=1 for tick,source in (left,middle,right)):
            continue
        low,high,next_low = (next(iter(source)) for tick,source in (left,middle,right))
        if low != next_low or high is None or (low is not None and high-low < 12):
            continue
        if max(middle[0]-left[0],right[0]-middle[0]) > RESOLUTION:
            continue
        candidates[low].append((left[0],middle[0],right[0],high))
    for low,figures in candidates.items():
        pitches = sorted({high for a,b,c,high in figures})
        if len(figures)<3 or not 1 < len(pitches) <= 4:
            continue
        colors = ([2,3] if low is not None and len(pitches)==2 else
                  [round(1+i*3/(len(pitches)-1)) for i in range(len(pitches))])
        for a,b,c,high in figures:
            anchors[b] = colors[pitches.index(high)]
            if low is not None:
                anchors[a] = anchors[c] = 0
    return anchors


def _phrase_lanes(events, signatures=None, chord_anchors=None, melody_anchors=None, octave_anchors=None, compact_ticks=None):
    """Fit local pitch contours to five frets, preserving every chord voice.

    Dynamic programming looks ahead across the phrase, so neighboring pitches
    don't flatten onto one lane and short runs can use available fret space.
    """
    pitches = sorted({pitch for _, notes in events for pitch in notes if pitch is not None})
    if len(pitches) == 1:
        preferred = {pitches[0]: 2.0}
    elif len(pitches) == 2:
        preferred = {pitches[0]: 1.0, pitches[1]: 3.0}
    else:
        preferred = {pitch: i * 4 / max(1, len(pitches) - 1) for i, pitch in enumerate(pitches)}
    layers = []
    previous_pitches = None
    previous_signature = None
    for tick, source in events:
        current = tuple(source)
        signature = signatures[tick] if signatures else current
        candidates = [(7,)] if current == (None,) else list(combinations(range(5), len(current)))
        layer = {}
        for lanes in candidates:
            fit = 0 if lanes == (7,) else sum(2 * (lane - preferred[pitch]) ** 2 for pitch, lane in zip(current, lanes))
            if len(current) == 2 and None not in current:
                interval = current[1] - current[0]
                if interval in (12,24) and compact_ticks and tick in compact_ticks:
                    fit += 20 * (lanes[1]-lanes[0]-1)**2
            if octave_anchors and tick in octave_anchors:
                fit += sum(64*(lane-anchor)**2 for lane,anchor in zip(lanes,octave_anchors[tick]))
            if lanes == (0, 2, 4):
                fit += 24  # Sparse three-finger spread is a special choice, not the default triad.
            if chord_anchors and current in chord_anchors:
                fit += sum(24 * (lane - anchor) ** 2 for lane, anchor in zip(lanes, chord_anchors[current]))
            if melody_anchors and tick in melody_anchors:
                fit += 32 * (lanes[0] - melody_anchors[tick]) ** 2
            if not layers:
                layer[lanes] = (fit, None)
                continue
            options = []
            for previous_lanes, (cost, _) in layers[-1].items():
                transition = 0
                if previous_lanes != (7,) and lanes != (7,):
                    if signature != previous_signature and lanes == previous_lanes and len(lanes) < 5:
                        continue
                    if signature == previous_signature and lanes != previous_lanes:
                        transition += 12  # Repeated musical shapes should repeat.
                    if len(current) == len(previous_pitches) == 1 and current != previous_pitches:
                        movement = lanes[0] - previous_lanes[0]
                        direction = current[0] - previous_pitches[0]
                        if movement == 0:
                            continue  # Different adjacent notes must be visible.
                        if movement * direction < 0:
                            transition += 8  # Allow a position shift at fret limits.
                    transition += 0.1 * abs(sum(lanes) / len(lanes) - sum(previous_lanes) / len(previous_lanes))
                options.append((cost + fit + transition, previous_lanes))
            if options:
                layer[lanes] = min(options)
        layers.append(layer)
        previous_pitches = current
        previous_signature = signature
    lanes = min(layers[-1], key=lambda candidate: layers[-1][candidate][0])
    result = []
    for layer in reversed(layers):
        result.append(lanes)
        lanes = layer[lanes][1]
    return list(reversed(result))


def _repair_melodic_contours(planned, signatures=None, fixed_lanes=None):
    """Reconcile single-note motion across arbitrary mapping-window boundaries.

    Prefer the planned colors, but spend those colors before reversing a small
    pitch movement. Sequences needing more than five ascending colors can still
    reposition; octave-plus jumps, chords, opens, and real rests start a new run.
    """
    repaired = list(planned)
    run = []
    def finish():
        if len(run) < 2:
            return
        layers = []
        previous_pitch = None
        for index in run:
            _, notes, suggested = planned[index]
            pitch = next(iter(notes))
            layer = {}
            candidates = fixed_lanes.get(planned[index][0], range(5)) if fixed_lanes else range(5)
            for lane in candidates:
                fit = (lane-suggested[0]) ** 2
                if not layers:
                    layer[lane] = (0, 0.0, fit), None
                    continue
                choices = []
                for previous_lane, (cost, _) in layers[-1].items():
                    motion = lane-previous_lane
                    direction = pitch-previous_pitch
                    if (direction and not motion) or (not direction and motion):
                        continue
                    reset = bool(direction and motion*direction < 0)
                    candidate = (cost[0]+reset, cost[1]+(1/abs(direction) if reset else 0), cost[2]+fit)
                    choices.append((candidate, previous_lane))
                if choices:
                    layer[lane] = min(choices)
            if not layer:
                # Conflicting fixed phrase boundaries may require a visible
                # hand-position reset; never silently change the repeat.
                return
            layers.append(layer)
            previous_pitch = pitch
        lane = min(layers[-1], key=lambda lane: layers[-1][lane][0])
        for index, layer in zip(reversed(run), reversed(layers)):
            tick, notes, _ = planned[index]
            repaired[index] = tick, notes, (lane,)
            lane = layer[lane][1]
    for index, (tick, notes, _) in enumerate(planned):
        melodic = len(notes) == 1 and None not in notes and (not signatures or len(signatures[tick]) == 1)
        interrupted = False
        if run and melodic:
            previous_tick, previous_notes, _ = planned[run[-1]]
            interrupted = (abs(next(iter(notes))-next(iter(previous_notes))) > 12
                           or tick > previous_tick+max(previous_notes.values())+RESOLUTION//2)
        if not melodic or interrupted:
            finish()
            run = []
        if melodic:
            run.append(index)
    finish()
    return repaired


def map_notes(track: Track, max_chord: int = 3, sustain_beats: float = 0.5, sustain_gap_beats: float = 0.25,
              phrase_starts: list[int] | None = None):
    if max_chord not in range(1, 6):
        raise ValueError("Maximum chord size must be between 1 and 5.")
    if not math.isfinite(sustain_beats) or sustain_beats < 0:
        raise ValueError("Sustain threshold must be a finite, nonnegative number.")
    if not math.isfinite(sustain_gap_beats) or sustain_gap_beats < 0:
        raise ValueError("Sustain gap must be a finite, nonnegative number.")
    gap = round(sustain_gap_beats * RESOLUTION)
    groups = defaultdict(dict)
    priorities = defaultdict(int)
    for note in track.notes:
        pitch = None if note.open else note.pitch
        groups[note.tick][pitch] = max(groups[note.tick].get(pitch, 0), note.duration)
        priorities[note.tick, pitch] = max(priorities[note.tick, pitch], note.priority)
    if not groups:
        return []
    signatures = {tick: (None,) if None in source else tuple(sorted(source)) for tick, source in groups.items()}
    phrases = defaultdict(list)
    for tick, source in sorted(groups.items()):
        if None in source:
            source = {None: source[None]}
        else:
            pitches = sorted(source)
            if len(pitches) > max_chord:
                primary = [pitch for pitch in pitches if priorities[tick, pitch] > 0]
                if primary and len(primary) < max_chord:
                    selected = list(primary)
                    # Preserve the bass foundation, then prefer another pitch
                    # class instead of doubling the root's octave and losing a
                    # characteristic inner chord voice.
                    remainder = [pitch for pitch in pitches if pitch not in selected]
                    selected.append(remainder.pop(0))
                    while len(selected) < max_chord and remainder:
                        pitch = min(remainder, key=lambda p: (p % 12 in {s % 12 for s in selected}, p))
                        selected.append(pitch)
                        remainder.remove(pitch)
                    pitches = sorted(selected)
                else:
                    pool = primary or pitches
                    pitches = ([pool[-1]] if max_chord == 1 else
                               [pool[round(i * (len(pool) - 1) / (max_chord - 1))] for i in range(max_chord)])
            source = {pitch: source[pitch] for pitch in pitches}
        phrase = bisect_right(phrase_starts, tick) - 1 if phrase_starts else tick // (RESOLUTION * 8)
        phrases[phrase].append((tick, source))
    planned = []
    anchors = _chord_anchors([event for events in phrases.values() for event in events])
    melody = _melody_anchors([event for events in phrases.values() for event in events])
    compact_ticks={n.tick for n in track.notes if n.compact_voicing}
    octaves = _octave_anchors([event for events in phrases.values() for event in events],compact_ticks)
    for events in phrases.values():
        local_melody = {**melody, **_pedal_anchors(events)}
        planned.extend((tick, source, lanes) for (tick, source), lanes in zip(events, _phrase_lanes(events, signatures, anchors, local_melody, octaves,compact_ticks)))
    planned = _repair_melodic_contours(planned, signatures)
    # A tied note may still be ringing when another string is attacked. Keep
    # that other pitch off its occupied lane, rather than flattening the dyad.
    active = {}
    assigned = []
    attack_pitches = {}
    previous_source, previous_lanes = None, None
    previous_end = None
    for tick, source, suggested in planned:
        active = {lane: item for lane, item in active.items() if item[1] > tick}
        if suggested == (7,):
            active.clear()
            lanes = suggested
        else:
            active.pop(7, None)
            candidates = list(combinations(range(5), len(source)))
            if signatures[tick] == previous_source and previous_lanes in candidates:
                candidates = [previous_lanes]
            elif (signatures[tick] != previous_source and previous_lanes and previous_lanes != (7,)
                  and previous_end is not None and tick <= previous_end+RESOLUTION//2):
                candidates = [lanes for lanes in candidates if lanes != previous_lanes or len(lanes) == 5]
            # Every rendered tail now releases before the next attack. Source
            # let-ring durations must not force new notes onto awkward free lanes.
            lanes = min(candidates, key=lambda choice: (sum((a - b) ** 2 for a, b in zip(choice, suggested))
                                                        + (24 if choice == (0, 2, 4) else 0), choice))
        for (pitch, length), lane in zip(source.items(), lanes):
            assigned.append((tick, lane, length))
            attack_pitches[tick, lane] = pitch
            active[lane] = (pitch, tick + length)
        previous_source, previous_lanes = signatures[tick], lanes
        previous_end = tick+max(source.values())
    assigned = reuse_fret_patterns(track, assigned, phrase_starts)
    # Adapt the connecting music to the reused patterns, rather than letting
    # independent contour repair rewrite the repeats again.
    repeated_ticks = {tick for family in repeated_passages(track, phrase_starts)
                      for occurrence in family for tick in occurrence}
    colors = defaultdict(list)
    for tick, lane, _ in assigned:
        colors[tick].append(lane)
    fixed = {tick: tuple(colors[tick]) for tick in repeated_ticks if len(colors[tick]) == 1}
    # Final attack assignment can shift a color after a register jump. Recheck
    # all melodic connections, including audio passages without exact repeats.
    planned = _repair_melodic_contours([(tick, source, tuple(colors[tick])) for tick, source, _ in planned],
                                       signatures, fixed)
    assigned = [(tick, lane, length) for tick, source, lanes in planned
                for (pitch, length), lane in zip(source.items(), lanes)]
    # Repeated colors may occupy different lanes now. Rebuild their pitch lookup
    # before clipping each occurrence against its own following attacks.
    source_by_tick = {tick: source for tick, source, _ in planned}
    lanes_by_tick = defaultdict(list)
    for tick, lane, _ in assigned:
        lanes_by_tick[tick].append(lane)
    for tick, lanes in lanes_by_tick.items():
        for pitch, lane in zip(source_by_tick[tick], sorted(lanes)):
            attack_pitches[tick,lane] = pitch
    # Release before every new attack. Source ties can ring on a real guitar,
    # but carrying them across other lanes creates unwanted extended sustains.
    result, following, following_pitch = [], {}, {}
    assigned_chords = defaultdict(list)
    for note in assigned:
        assigned_chords[note[0]].append(note)
    next_open = next_colored = next_attack = None
    for tick, chord in sorted(assigned_chords.items(), reverse=True):
        for _, lane, duration in chord:
            next_tick = following.get(lane)
            pitch_attack = following_pitch.get(attack_pitches[tick, lane])
            if pitch_attack is not None:
                next_tick = min(next_tick, pitch_attack) if next_tick is not None else pitch_attack
            if next_attack is not None:
                next_tick = min(next_tick, next_attack) if next_tick is not None else next_attack
            incompatible = next_colored if lane == 7 else next_open
            if incompatible is not None:
                next_tick = min(next_tick, incompatible) if next_tick is not None else incompatible
            if next_tick is not None:
                duration = min(duration, max(0, next_tick - tick - gap))
            if duration < sustain_beats * RESOLUTION:
                duration = 0
            result.append((tick, lane, duration))
        for _, lane, _ in chord:
            following[lane] = tick
            following_pitch[attack_pitches[tick, lane]] = tick
        if chord[0][1] == 7:
            next_open = tick
        else:
            next_colored = tick
        next_attack = tick
    return sorted(result)


def render_chart(song: Song, notes, title: str, artist: str, audio_name: str,
                 source_track: Track | None = None, hopo_mode: str = "source", author: str | None = None,
                 lower_difficulties=None, tab_author: str | None = None,
                 bass_notes=None, bass_source_track: Track | None = None,
                 bass_lower_difficulties=None) -> str:
    if hopo_mode not in {"guitar", "source", "auto", "strum"}:
        raise ValueError("HOPO mode must be guitar, source, auto, or strum.")
    lines = ['[Song]', '{', f'  Name = "{quoted(title)}"', f'  Artist = "{quoted(artist)}"',
             f'  Charter = "{author_credit(author, tab_author or song.source_info.get("tab_author"))}"', f'  Resolution = {RESOLUTION}', '  Offset = 0',
             f'  MusicStream = "{audio_name}"', '}', '[SyncTrack]', '{']
    sync = []
    for tick, tempo in sorted(song.tempos.items()):
        sync.append((tick, 1, f"  {tick} = B {round(60_000_000_000 / tempo)}"))
    for tick, (numerator, denominator) in sorted(song.signatures.items()):
        if numerator <= 0 or denominator <= 0 or denominator & (denominator - 1):
            raise ValueError("Invalid time signature in input.")
        sync.append((tick, 0, f"  {tick} = TS {numerator} {denominator.bit_length() - 1}"))
    lines.extend(item[2] for item in sorted(sync))
    lines.extend(['}', '[Events]', '{'])
    events = []
    markers = dict(song.markers)
    if not markers:
        markers[0] = "Intro"
    for tick, marker in sorted(markers.items()):
        events.append((tick, 1, f'section {quoted(marker)}'))
    from .lyrics import lyric_text
    for index, item in enumerate(song.lyrics):
        if item.phrase_start or index == 0:
            events.append((item.tick, 2, "phrase_start"))
        events.append((item.tick, 3, "lyric " + lyric_text(item.text)))
        next_item = song.lyrics[index + 1] if index + 1 < len(song.lyrics) else None
        if next_item is None or next_item.phrase_start:
            finish = item.end_tick or item.tick + RESOLUTION
            if next_item:
                finish = min(finish, next_item.tick - 1)
            events.append((max(item.tick + 1, finish), 0, "phrase_end"))
    lines.extend(f'  {tick} = E "{event}"' for tick, _, event in sorted(events))
    lyric_end = max((item.end_tick or item.tick for item in song.lyrics), default=0)
    bass_end = max((tick + duration for tick, _, duration in (bass_notes or ())), default=0)
    end = max(song.end_tick, lyric_end, bass_end, max(tick + duration for tick, _, duration in notes)) + RESOLUTION * 4
    lines.extend([f'  {end} = E "end"', '}'])
    lines.extend(_render_guitar(song, notes, "Expert", source_track, hopo_mode))
    for name in ("Easy", "Medium", "Hard"):
        if lower_difficulties and lower_difficulties.get(name):
            part = lower_difficulties[name]
            # Retain helpful Hard legato only if its actual origin survived.
            # Convert taps to HOPOs; never carry tap/override markers wholesale.
            reduced_source = _reduced_techniques(source_track, notes, part) if name == "Hard" and hopo_mode in {"source", "guitar"} else None
            mode = ("source" if reduced_source else "auto") if name == "Hard" and hopo_mode != "strum" else "strum"
            lines.extend(_render_guitar(song, part, name, reduced_source, mode))
    if bass_notes:
        lines.extend(_render_guitar(song, bass_notes, "Expert", bass_source_track, hopo_mode,
                                    section_suffix="DoubleBass", include_solos=False))
        for name in ("Easy", "Medium", "Hard"):
            if bass_lower_difficulties and bass_lower_difficulties.get(name):
                part = bass_lower_difficulties[name]
                reduced_source = _reduced_techniques(bass_source_track, bass_notes, part) if name == "Hard" and hopo_mode in {"source", "guitar"} else None
                mode = ("source" if reduced_source else "auto") if name == "Hard" and hopo_mode != "strum" else "strum"
                lines.extend(_render_guitar(song, part, name, reduced_source, mode,
                                            section_suffix="DoubleBass", include_solos=False))
    return "\n".join(lines)


def _reduced_techniques(source_track, expert, reduced):
    if source_track is None:
        return None
    expert_ticks = sorted({tick for tick, _, _ in expert})
    previous = dict(zip(expert_ticks[1:], expert_ticks))
    counts = defaultdict(int)
    for tick, _, _ in reduced:
        counts[tick] += 1
    notes = []
    for note in source_track.notes:
        if note.tick not in counts:
            continue
        connected = previous.get(note.tick) in counts and counts[note.tick] == 1
        legato = note.hopo
        if note.tap or note.technique_override in {"tap", "hopo"}:
            legato = True
        if not connected or note.technique_override == "strum":
            legato = False
        notes.append(replace(note, hopo=legato, tap=False, technique_override=None))
    return Track(source_track.id, source_track.name, notes)


def _render_guitar(song, notes, difficulty, source_track, hopo_mode, section_suffix="Single", include_solos=True):
    lines = [f'[{difficulty}{section_suffix}]', '{']
    source = defaultdict(list)
    if source_track:
        for note in source_track.notes:
            source[note.tick].append(note)
    chords = defaultdict(list)
    for tick, lane, duration in notes:
        chords[tick].append((lane, duration))
    previous_tick, previous_lanes = None, ()
    solo_events = defaultdict(list)
    if include_solos:
        for start, finish in song.solos:
            solo_events[start].append("solo")
            solo_events[max(start, finish - 1)].append("soloend")
    for tick in sorted(set(chords) | set(solo_events)):
        for event in solo_events[tick]:
            lines.append(f"  {tick} = E {event}")
        chord = chords.get(tick)
        if not chord:
            continue
        lanes = tuple(lane for lane, _ in chord)
        lines.extend(f"  {tick} = N {lane} {duration}" for lane, duration in chord)
        specified = [note.hopo for note in source[tick] if note.hopo is not None and
                     (note.open if lanes == (7,) else not note.open)]
        if hopo_mode == "auto":
            specified = []
        elif hopo_mode == "strum":
            specified = [False]
        tapping = any(note.tap for note in source[tick] if note.open == (lanes == (7,)))
        overrides = [note.technique_override for note in source[tick] if note.technique_override]
        if overrides:
            specified = [all(mode == "hopo" for mode in overrides)]
            tapping = "tap" in overrides
        if tapping and (overrides or hopo_mode not in {"auto", "strum"}):
            lines.append(f"  {tick} = N 6 0")
        elif specified:
            natural = (previous_tick is not None and tick - previous_tick <= RESOLUTION * 65 // 192
                       and len(lanes) == 1 and lanes != previous_lanes)
            desired = all(specified) and previous_tick is not None
            if bool(natural) != desired:
                lines.append(f"  {tick} = N 5 0")
        previous_tick, previous_lanes = tick, lanes
    lines.extend(['}', ''])
    return lines
