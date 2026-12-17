"""Import musical notes, retaining the score's tempo and meter."""
from collections import defaultdict, deque
from pathlib import Path

import guitarpro
import mido

from .model import Lyric, Note, RESOLUTION, Song, Track
from .guitar import sounding_pitch


def load_song(path: Path | str, *, audio_mode='balanced', audio_bpm=None, progress=None) -> Song:
    path = Path(path)
    if not path.is_file():
        raise ValueError(f"Input file does not exist: {path}")
    suffix = path.suffix.lower()
    from .audio_chart import AUDIO_INPUTS, transcribe_audio
    if suffix in AUDIO_INPUTS:
        return transcribe_audio(path,mode=audio_mode,bpm=audio_bpm,progress=progress)
    if suffix not in {".mid", ".midi", ".gp5", ".gp"}:
        raise ValueError("Choose Guitar Pro, MIDI, or a supported audio file (.m4a/.mp3/.wav/.ogg/.opus/.flac).")
    try:
        if suffix == ".gp":
            from .modern_gp import load_gp
            song = load_gp(path)
        else:
            song = _gp5(path) if suffix == ".gp5" else _midi(path)
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(f"Could not read {path.name}: {exc}") from exc
    if not any(t.notes and not t.percussion for t in song.tracks):
        raise ValueError("No pitched instrument notes found. Drum-only inputs are not supported.")
    from .arrangement import separate_vocals
    song = separate_vocals(song)
    if not song.tracks and song.vocal_tracks:
        # Keep a selectable instrumental fallback for a vocal-only file.
        song.tracks.append(Track(0, 'Instrumental fallback (empty)'))
    return song


def _midi(path: Path) -> Song:
    midi = mido.MidiFile(path)
    if midi.type == 2:
        raise ValueError("MIDI type 2 has independent timelines. Export a type 0 or type 1 MIDI first.")
    if midi.ticks_per_beat <= 0:
        raise ValueError("SMPTE MIDI timing is unsupported. Export with musical PPQ timing.")
    song = Song(path.stem)
    scale = lambda value: round(value * RESOLUTION / midi.ticks_per_beat)
    unmatched = 0
    for index, source in enumerate(midi.tracks):
        name = source.name or f"Track {index + 1}"
        channels: dict[int, list[Note]] = defaultdict(list)
        active: dict[tuple[int, int], deque[int]] = defaultdict(deque)
        held: dict[int, list[tuple[int, int]]] = defaultdict(list)
        pedal: dict[int, bool] = defaultdict(bool)
        tick = 0

        def finish(channel, pitch, start, end):
            channels[channel].append(Note(scale(start), max(1, scale(end) - scale(start)), pitch))

        for msg in source:
            tick += msg.time
            position = scale(tick)
            if msg.type == "set_tempo":
                if msg.tempo <= 0:
                    raise ValueError("The MIDI contains a zero or negative tempo.")
                song.tempos[position] = msg.tempo
            elif msg.type == "time_signature":
                song.signatures[position] = (msg.numerator, msg.denominator)
            elif msg.type == "marker":
                song.markers[position] = msg.text
            elif msg.type == "lyrics":
                # MIDI lyric meta events carry their own absolute beat timing.
                # Slash/newline markers are commonly used for karaoke phrases.
                text = msg.text
                boundary = text.startswith(("/", "\\", "\n", "\r"))
                text = text.lstrip("/\\\r\n").strip()
                if text:
                    song.lyrics.append(Lyric(position, text, phrase_start=boundary))
            elif msg.type == "note_on" and msg.velocity:
                active[msg.channel, msg.note].append(tick)
            elif msg.type == "note_off" or (msg.type == "note_on" and not msg.velocity):
                starts = active[msg.channel, msg.note]
                if starts:
                    start = starts.popleft()
                    if pedal[msg.channel]:
                        held[msg.channel].append((msg.note, start))
                    else:
                        finish(msg.channel, msg.note, start, tick)
            elif msg.type == "control_change" and msg.control == 64:
                pedal[msg.channel] = msg.value >= 64
                if not pedal[msg.channel]:
                    for pitch, start in held.pop(msg.channel, []):
                        finish(msg.channel, pitch, start, tick)
        for (channel, pitch), starts in active.items():
            for start in starts:
                unmatched += 1
                finish(channel, pitch, start, tick)
        for channel, notes in held.items():
            for pitch, start in notes:
                finish(channel, pitch, start, tick)
        for channel, notes in sorted(channels.items()):
            song.tracks.append(Track(len(song.tracks) + 1, f"{name} · channel {channel + 1}",
                                     sorted(notes, key=lambda n: (n.tick, n.pitch)), channel == 9))
        song.end_tick = max(song.end_tick, scale(tick))
    if unmatched:
        song.warnings.append(f"Closed {unmatched} notes without note-off events at their track end.")
    song.warnings.append("MIDI pitch bends and expression are not converted into chart mechanics.")
    from .lyrics import phrase_lyrics
    song.lyrics.sort(key=lambda item: item.tick)
    for index, item in enumerate(song.lyrics):
        following = song.lyrics[index + 1].tick if index + 1 < len(song.lyrics) else item.tick + 4 * RESOLUTION
        item.end_tick = max(item.tick + 1, min(following, item.tick + 4 * RESOLUTION))
    song.lyrics = phrase_lyrics(song.lyrics)
    return song


def _measure_order(headers):
    """Expand ordinary repeat bars. Refuse ambiguous navigation rather than lose sync."""
    if any(h.repeatAlternative or h.direction or h.fromDirection for h in headers):
        raise ValueError("This GP5 uses alternate endings or score navigation (D.C./D.S./Coda). "
                         "Export an unfolded MIDI from Guitar Pro, then import that MIDI.")
    opened = False
    for header in headers:
        if header.isRepeatOpen:
            if opened:
                raise ValueError("This GP5 uses nested repeat bars. Export an unfolded MIDI from Guitar Pro first.")
            opened = True
        if header.repeatClose >= 0:
            opened = False
    start, position, passes, order = 0, 0, {}, []
    while position < len(headers):
        if len(order) >= 100_000:
            raise ValueError("GP5 repeats exceed the supported song length.")
        header = headers[position]
        if header.isRepeatOpen:
            start = position
        order.append(position)
        count = passes.get(position, 0)
        if header.repeatClose > 0 and count < header.repeatClose:
            passes[position] = count + 1
            position = start
        else:
            passes.pop(position, None)
            position += 1
    return order


def _gp5(path: Path) -> Song:
    source = guitarpro.parse(str(path))
    if source.tempo <= 0:
        raise ValueError("GP5 tempo must be positive.")
    song = Song(source.title or path.stem, source.artist or "Unknown Artist")
    song.tempos = {0: round(60_000_000 / source.tempo)}
    order = _measure_order(source.measureHeaders)
    scale = lambda value: round(value * RESOLUTION / guitarpro.Duration.quarterTime)
    # Capture the tempo in effect at each written measure, including changes on
    # unselected instruments, so a repeat jump restores its original tempo.
    changes = {}
    for track in source.tracks:
        for measure in track.measures:
            for voice in measure.voices:
                for beat in voice.beats:
                    change = beat.effect.mixTableChange
                    if change and change.tempo and change.tempo.value > 0:
                        changes[beat.start] = round(60_000_000 / change.tempo.value)
    entries, tempo = {}, song.tempos[0]
    for header in source.measureHeaders:
        for tick, value in sorted(changes.items()):
            if tick <= header.start:
                tempo = value
        entries[header.number] = tempo
    output_tick = 0
    for index in order:
        header = source.measureHeaders[index]
        song.measure_ticks.append(output_tick)
        song.tempos[output_tick] = entries[header.number]
        song.signatures[output_tick] = (header.timeSignature.numerator,
                                        header.timeSignature.denominator.value)
        if header.marker:
            song.markers[output_tick] = header.marker.title
        for tick, tempo in changes.items():
            if header.start <= tick < header.end:
                song.tempos[output_tick + scale(tick - header.start)] = tempo
        output_tick += scale(header.length)
    song.end_tick = output_tick
    song.measure_ticks.append(output_tick)
    for track in source.tracks:
        target = Track(len(song.tracks) + 1, track.name, percussion=track.isPercussionTrack)
        # Ties are per voice/string, and must stop at rests or new attacks.
        tied = {}
        hammer_origins = {}
        output_tick = 0
        for index in order:
            measure = track.measures[index]
            for voice_index, voice in enumerate(measure.voices):
                for beat in voice.beats:
                    tick = output_tick + scale(beat.start - measure.start)
                    duration = scale(beat.duration.time)
                    for note in beat.notes:
                        key = (voice_index, note.string)
                        previous = tied.get(key)
                        if note.type == guitarpro.NoteType.tie and previous and previous.tick + previous.duration == tick:
                            previous.duration += duration
                        elif note.type in {guitarpro.NoteType.normal, guitarpro.NoteType.dead}:
                            pitch = note.realValue
                            if isinstance(note.effect.harmonic, guitarpro.NaturalHarmonic):
                                pitch = sounding_pitch(pitch - note.value, note.value, True)
                            origin = hammer_origins.get(key)
                            item = Note(tick, max(1, round(duration * note.durationPercent)), pitch,
                                        open=note.value == 0 and note.type != guitarpro.NoteType.dead,
                                        hopo=bool(origin and origin[0] == tick and origin[1]),
                                        tap=beat.effect.slapEffect == guitarpro.SlapEffect.tapping,
                                        string=note.string - 1, fret=note.value, palm_muted=note.effect.palmMute)
                            target.notes.append(item)
                            tied[key] = item
                        hammer_origins[key] = (tick + duration, bool(note.effect.hammer))
            output_tick += scale(measure.length)
        song.tracks.append(target)
    if len(order) != len(source.measureHeaders):
        song.warnings.append("Expanded GP5 repeat bars; verify against the timing of your recording.")
    if any(h.tripletFeel != guitarpro.TripletFeel.none for h in source.measureHeaders):
        song.warnings.append("GP5 swing/triplet feel is written straight. Export performed MIDI for swing timing.")
    song.warnings.append("GP5 bends, slides, grace notes, and picking effects need manual chart review.")
    if any(line.lyrics.strip() for line in source.lyrics.lines):
        from .modern_gp import load_gp
        try:
            song.lyrics = load_gp(path).lyrics
        except ValueError as exc:
            song.warnings.append(f"GP5 lyrics could not be imported: {exc}")
    return song
