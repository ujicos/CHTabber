"""Genre-aware interpretation and phrase-based vocal-to-guitar selection."""
import copy
import re
from dataclasses import replace

from .model import Track

PROFILES = {'auto', 'guitar', 'technical', 'electronic', 'pop'}


def resolve_profile(profile='auto', genre=''):
    if profile not in PROFILES:
        raise ValueError('Chart profile must be auto, guitar, technical, electronic, or pop.')
    if profile != 'auto':
        return profile
    text = (genre or '').lower()
    if any(word in text for word in ('math rock', 'technical guitar', 'virtuoso')):
        return 'technical'
    if any(word in text for word in ('electro', 'edm', 'hyperpop', 'synth', 'techno', 'house', 'dance', 'dubstep')):
        return 'electronic'
    if any(word in text for word in ('pop', 'hip hop', 'hip-hop', 'rap', 'r&b')) and not any(word in text for word in ('punk', 'metal', 'rock')):
        return 'pop'
    return 'guitar'


def is_vocal(name):
    return bool(re.search(r'\b(vocals?|vox|voice|singing|singer)\b', name or '', re.IGNORECASE))


def separate_vocals(song):
    """For local importers: preserve named vocal melody tracks separately."""
    vocals = [track for track in song.tracks if is_vocal(track.name) and not track.percussion]
    for track in vocals:
        track.role = 'vocal'
    song.vocal_tracks.extend(vocals)
    song.tracks = [track for track in song.tracks if track not in vocals]
    return song


def vocal_to_guitar(song, lead, *, vocal_track_id=None, pause_seconds=2.0):
    """Keep short breathing gaps empty; fill longer instrumental gaps with lead.

    A two-second threshold is measured from note release to next vocal onset,
    not from the previous onset. Voices are never layered with the lead.
    """
    candidates = [track for track in song.vocal_tracks if track.notes]
    if not candidates:
        raise ValueError('No pitched vocal melody is available in this input. Choose a tab/GP/MIDI with a vocal track; lyric text alone cannot be charted as pitches.')
    vocal = next((track for track in candidates if track.id == vocal_track_id), None) if vocal_track_id is not None else next(
        (track for track in candidates if not re.search(r'back|harmon|choir', track.name, re.I)), candidates[0])
    if vocal is None:
        raise ValueError('The selected vocal track is empty or unavailable.')
    notes = sorted(vocal.notes, key=lambda n: (n.tick, n.pitch))
    # A monophonic vocal line uses the highest authored voice at each onset.
    grouped = {}
    for note in notes:
        if note.tick not in grouped or note.pitch > grouped[note.tick].pitch:
            grouped[note.tick] = note
    notes = list(grouped.values())
    phrases = []
    for note in notes:
        end = note.tick + note.duration
        if phrases and song.seconds_at(note.tick) - song.seconds_at(phrases[-1][1]) < pause_seconds:
            phrases[-1] = phrases[-1][0], max(phrases[-1][1], end)
        else:
            phrases.append((note.tick, end))
    selected = [replace(note, open=False, string=None, fret=None, hopo=None, tap=False, palm_muted=False,
                        technique_override=None) for note in notes]
    for note in lead.notes:
        # Do not splice a pre-existing hold into a breathing gap or reattack it.
        if any(start <= note.tick < end for start, end in phrases):
            continue
        following = next((start for start, _ in phrases if start > note.tick), None)
        duration = min(note.duration, following - note.tick) if following is not None else note.duration
        if duration > 0:
            selected.append(replace(note, duration=duration))
    result = Track(lead.id, f'{vocal.name or "Vocals"} / {lead.name}', sorted(selected, key=lambda n: (n.tick, n.pitch)))
    return result, len(notes), len(phrases), vocal.name or f'Vocal track {vocal.id}'


def interpret_track(track, profile):
    if profile in {'guitar', 'technical'}:
        return track
    # A tab's fret-0 encoding is not a purple guitar attack for synth/vocal sounds.
    return replace(track, notes=[replace(note, open=False, string=None, fret=None, palm_muted=False,
                                         hopo=None, tap=False, technique_override=None) for note in track.notes])
