"""Integration tests use real GP5/MIDI files and an independent SNG decoder."""
from pathlib import Path
import struct
import wave
import shutil
import subprocess

import guitarpro as gp
import mido
import pytest

from chtabber.chart import map_notes
from chtabber.converter import convert
from chtabber.importers import load_song
from chtabber.model import Note, Song, Track
from chtabber.sng import CHUNK_SIZE, write_sng
from chtabber import __version__


def read_sng(path):
    data = path.read_bytes()
    assert data[:6] == b"SNGPKG"
    assert struct.unpack_from("<I", data, 6)[0] == 1
    mask = data[10:26]
    position = 26

    def number(fmt):
        nonlocal position
        value = struct.unpack_from(fmt, data, position)[0]
        position += struct.calcsize(fmt)
        return value

    def string(length):
        nonlocal position
        value = data[position:position + length].decode("utf-8")
        position += length
        return value

    meta_length = number("<Q")
    meta_end = position + meta_length
    metadata = {}
    for _ in range(number("<Q")):
        key = string(number("<i"))
        metadata[key] = string(number("<i"))
    assert position == meta_end
    index_length = number("<Q")
    index_end = position + index_length
    entries = []
    for _ in range(number("<Q")):
        name = string(number("<B"))
        size, offset = number("<Q"), number("<Q")
        entries.append((name, size, offset))
    assert position == index_end
    payload_length = number("<Q")
    assert len(data) == position + payload_length
    files = {}
    for name, size, offset in entries:
        assert offset == position
        payload = data[offset:offset + size]
        # Intentionally use the spec's bytewise algorithm, independent of the
        # writer's chunked big-integer XOR, including each file's mask restart.
        files[name] = bytes(value ^ mask[i % 16] ^ (i & 255) for i, value in enumerate(payload))
        position += size
    assert position == len(data)
    return metadata, files


@pytest.fixture
def midi_path(tmp_path):
    path = tmp_path / "riff.midi"
    midi = mido.MidiFile(ticks_per_beat=960)
    tempo = mido.MidiTrack()
    midi.tracks.append(tempo)
    tempo.extend([mido.MetaMessage("set_tempo", tempo=500_000),
                  mido.MetaMessage("time_signature", numerator=3, denominator=4),
                  mido.MetaMessage("marker", text="Riff"),
                  mido.MetaMessage("set_tempo", tempo=1_000_000, time=1920)])
    notes = mido.MidiTrack()
    midi.tracks.append(notes)
    notes.append(mido.MetaMessage("track_name", name="Lead Guitar"))
    for pitch in [48, 52, 55, 60, 64]:
        notes.append(mido.Message("note_on", note=pitch, velocity=90))
        notes.append(mido.Message("note_off", note=pitch, time=960))
    midi.save(path)
    return path


def gp_song(measures=1):
    song = gp.Song(title="Test score", artist="Tést Artist", tempo=120)
    track = song.tracks[0]
    track.name = "Lead Guitar"
    for index in range(1, measures):
        header = gp.MeasureHeader(number=index + 1, start=960 + index * 3840)
        song.addMeasureHeader(header)
        track.measures.append(gp.Measure(track, header))
    for index, measure in enumerate(track.measures):
        voice = measure.voices[0]
        for offset in range(4):
            beat = gp.Beat(voice, start=measure.start + offset * 960, status=gp.BeatStatus.normal)
            beat.notes.append(gp.Note(beat, value=index + offset, string=1, type=gp.NoteType.normal))
            voice.beats.append(beat)
    return song


def test_midi_preserves_global_timing_and_packages_editable_chart(midi_path, tmp_path):
    song = load_song(midi_path)
    assert song.tempos == {0: 500_000, 960: 1_000_000}
    assert song.signatures == {0: (3, 4)}
    assert song.seconds_at(1440) == 2.0
    assert [n.tick for n in song.tracks[0].notes] == [0, 480, 960, 1440, 1920]
    result = convert(midi_path, tmp_path / "result.sng", silent=True, title='Riff "one"\nnext', lead_in_seconds=0)
    metadata, files = read_sng(result.package)
    assert metadata["name"] == 'Riff "one" next'
    assert set(files) == {"notes.chart", "song.wav"}
    chart = files["notes.chart"].decode()
    assert 'Name = "Riff \'one\' next"' in chart
    assert "0 = B 120000" in chart and "960 = B 60000" in chart
    assert "0 = TS 3 2" in chart
    assert "[ExpertSingle]" in chart
    assert "0 = N 0" in chart and "1920 = N 4" in chart
    assert files["notes.chart"] == (result.chart_folder / "notes.chart").read_bytes()
    assert files["song.wav"] == (result.chart_folder / "song.wav").read_bytes()
    with wave.open(str(result.chart_folder / "song.wav")) as audio:
        assert audio.getnframes() / audio.getframerate() >= 10
    with pytest.raises(ValueError, match="already exists"):
        convert(midi_path, result.package, silent=True)


def test_gp5_binary_import_ties_repeats_and_tempo(tmp_path):
    song = gp_song(2)
    song.measureHeaders[0].isRepeatOpen = True
    song.measureHeaders[1].repeatClose = 1  # One additional pass.
    voice = song.tracks[0].measures[0].voices[0]
    voice.beats[1].notes[0].type = gp.NoteType.tie
    voice.beats[1].notes[0].value = voice.beats[0].notes[0].value
    voice.beats[2].effect.mixTableChange = gp.MixTableChange(tempo=gp.MixTableItem(90))
    path = tmp_path / "test.gp5"
    gp.write(song, str(path), version=(5, 1, 0))
    parsed = load_song(path)
    assert parsed.title == "Test score"
    assert len(parsed.tracks[0].notes) == 14
    first = parsed.tracks[0].notes[0]
    assert first.tick == 0 and first.duration == 960
    assert parsed.tempos[960] == round(60_000_000 / 90)
    assert parsed.tempos[3840] == 500_000  # Repeat restores the start tempo.
    result = convert(path, tmp_path / "gp-result.sng", silent=True)
    metadata, files = read_sng(result.package)
    assert metadata["artist"] == "Tést Artist"
    assert b"[ExpertSingle]" in files["notes.chart"]


def test_gp_alternate_endings_fail_with_actionable_message(tmp_path):
    song = gp_song()
    song.measureHeaders[0].repeatAlternative = 1
    path = tmp_path / "ending.gp5"
    gp.write(song, str(path), version=(5, 1, 0))
    with pytest.raises(ValueError, match="unfolded MIDI"):
        load_song(path)


def test_type_zero_splits_channels_and_honors_pedal(tmp_path):
    path = tmp_path / "channels.mid"
    midi = mido.MidiFile(type=0, ticks_per_beat=480)
    track = mido.MidiTrack([
        mido.Message("control_change", channel=0, control=64, value=127),
        mido.Message("note_on", channel=0, note=60),
        mido.Message("note_on", channel=1, note=64),
        mido.Message("note_on", channel=9, note=36),
        mido.Message("note_off", channel=0, note=60, time=240),
        mido.Message("note_off", channel=1, note=64),
        mido.Message("note_off", channel=9, note=36),
        mido.Message("control_change", channel=0, control=64, value=0, time=240),
    ])
    midi.tracks.append(track)
    midi.save(path)
    song = load_song(path)
    assert len(song.tracks) == 3
    assert song.tracks[0].notes[0].duration == 480
    assert song.tracks[1].notes[0].duration == 240
    assert song.tracks[2].percussion
    with pytest.raises(ValueError, match="percussion"):
        convert(path, tmp_path / "drums.sng", track_id=3, silent=True)


def test_sng_multichunk_payload_and_file_mask_restart(tmp_path):
    first = tmp_path / "first.bin"
    second = tmp_path / "second.bin"
    first.write_bytes(bytes(range(256)) * (CHUNK_SIZE // 256 + 2) + b"tail")
    second.write_bytes(b"a different file")
    output = tmp_path / "payload.sng"
    write_sng(output, {"name": "Ünicode"}, {"first.bin": first, "second.bin": second})
    metadata, files = read_sng(output)
    assert metadata == {"name": "Ünicode"}
    assert files["first.bin"] == first.read_bytes()
    assert files["second.bin"] == second.read_bytes()
    with pytest.raises(FileExistsError):
        write_sng(output, {}, {})
    assert output.is_file()


def test_mapping_limits_chords_and_trims_overlapping_sustains():
    track = Track(1, "guitar", [Note(0, 1920, p) for p in [40, 45, 50, 55, 60]] + [Note(480, 100, 60)])
    mapped = map_notes(track, max_chord=3)
    assert mapped[:3] == [(0, 0, 360), (0, 3, 360), (0, 4, 360)]
    assert mapped[3] == (480, 4, 0)
    assert map_notes(track, max_chord=1)[0] == (0, 2, 360)
    for value in [-1, float("nan"), float("inf")]:
        with pytest.raises(ValueError):
            map_notes(track, sustain_beats=value)


def test_backing_audio_is_copied_exactly(midi_path, tmp_path):
    audio = tmp_path / "recording.wav"
    with wave.open(str(audio), "wb") as stream:
        stream.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        stream.writeframes(b"\x01\x00" * 8000)
    result = convert(midi_path, tmp_path / "audio.sng", audio=audio, lead_in_seconds=0)
    _, files = read_sng(result.package)
    assert files["song.wav"] == audio.read_bytes()


@pytest.mark.parametrize("author,name", [
    ("River", "River"),
    ("River (CHTabber v0.4.1)", "River"),
    ('River "Tabs"\nStudio', "River 'Tabs' Studio"),
    ("", ""),
])
def test_chart_author_credit_matches_all_export_formats(midi_path, tmp_path, author, name):
    credit = f"{name} (CHTabber v{__version__})" if name else f"CHTabber v{__version__}"
    result = convert(midi_path, tmp_path / "credited.sng", silent=True, author=author)
    metadata, files = read_sng(result.package)
    assert metadata["charter"] == result.metadata["charter"] == credit
    assert f'Charter = "{credit}"' in files["notes.chart"].decode()
    assert f"charter = {credit}\n" in (result.chart_folder / "song.ini").read_text()


def test_invalid_inputs_do_not_publish_partial_output(midi_path, tmp_path):
    bad = tmp_path / "bad.gp5"
    bad.write_bytes(b"bad data")
    with pytest.raises(ValueError, match="Could not read"):
        load_song(bad)
    output = tmp_path / "no-audio.sng"
    with pytest.raises(ValueError, match="backing audio"):
        convert(midi_path, output)
    assert not output.exists() and not output.with_suffix("").exists()
    with pytest.raises(ValueError, match="Track 999"):
        convert(midi_path, output, track_id=999, silent=True)


def test_midi_type_two_rejected(tmp_path):
    midi = mido.MidiFile(type=2)
    midi.tracks.append(mido.MidiTrack())
    path = tmp_path / "independent.mid"
    midi.save(path)
    with pytest.raises(ValueError, match="type 2"):
        load_song(path)


def test_modern_gp_binary_import_and_conversion(tmp_path):
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is unavailable")
    source = tmp_path / "source.gp5"
    modern = tmp_path / "modern.gp"
    score = gp_song(2)
    score.measureHeaders[0].isRepeatOpen = True
    score.measureHeaders[1].repeatClose = 1
    gp.write(score, str(source), version=(5, 1, 0))
    script = '''const fs=require('node:fs'); const a=require('@coderline/alphatab');
const score=a.importer.ScoreLoader.loadScoreFromBytes(new Uint8Array(fs.readFileSync(process.argv[1])));
fs.writeFileSync(process.argv[2],new a.exporter.Gp7Exporter().export(score));'''
    subprocess.run([node, "-e", script, str(source), str(modern)], check=True, capture_output=True)
    assert modern.read_bytes()[:2] == b"PK"
    song = load_song(modern)
    assert song.title == "Test score" and song.artist == "Tést Artist"
    assert len(song.tracks[0].notes) == 16
    assert sum(note.open for note in song.tracks[0].notes) == 2
    assert song.measure_ticks == [0, 1920, 3840, 5760, 7680]
    result = convert(modern, tmp_path / "modern.sng", silent=True)
    _, files = read_sng(result.package)
    assert b"[ExpertSingle]" in files["notes.chart"]


def test_open_source_notes_export_as_purple_lane_seven_and_have_visible_gap():
    track = Track(1, "Guitar", [Note(0, 960, 40, open=True), Note(480, 960, 48, open=True),
                                 Note(960, 960, 52), Note(1440, 480, 55)])
    notes = map_notes(track)
    assert notes[0] == (0, 7, 360)
    assert notes[1] == (480, 7, 360)
    assert notes[0][0] + notes[0][2] <= notes[1][0] - 120
    assert notes[1][0] + notes[1][2] <= notes[2][0] - 120
    assert notes[2][0] + notes[2][2] <= notes[3][0] - 120
    assert map_notes(track, sustain_gap_beats=0.5)[0][2] == 240
    with pytest.raises(ValueError, match="Sustain gap"):
        map_notes(track, sustain_gap_beats=float("nan"))


def test_open_fretted_chord_is_one_open_attack():
    track = Track(1, "Guitar", [Note(0, 480, 40, open=True), Note(0, 480, 47), Note(0, 480, 52)])
    assert map_notes(track) == [(0, 7, 480)]



@pytest.mark.parametrize('delay',[0,5000])
def test_backing_duration_is_preserved_when_the_score_finishes_earlier(tmp_path,delay):
    audio=tmp_path/'long-backing.wav'
    with wave.open(str(audio),'wb') as stream:
        stream.setparams((1,2,8000,0,'NONE','not compressed'))
        stream.writeframes(b'\x01\x00'*8000*12)
    song=Song('Short score',tracks=[Track(1,'Guitar',[Note(0,240,60)])],end_tick=480)
    result=convert('fixture.gp',tmp_path/'long.sng',song=song,audio=audio,lead_in_seconds=3,chart_offset_ms=delay)
    assert int(result.metadata['song_length'])==15000
    assert (result.chart_folder/'song.ogg').is_file()


def test_bass_auto_detected_with_open_notes_and_opt_out(tmp_path):
    guitar = Track(1, "Lead Guitar", [Note(0, 480, 64), Note(480, 480, 67)], instrument=30)
    # Unnamed bass track identified by GM program 33 (Electric Bass finger),
    # with an open lowest string (E1 = MIDI 28) and a fretted note.
    bass = Track(2, "Part 2", [
        Note(0, 480, 28, open=True, string=3, fret=0),
        Note(480, 480, 33, open=False, string=3, fret=5),
    ], instrument=33)
    song = Song("Bass Test", "Artist", tracks=[guitar, bass], end_tick=1920)
    result = convert("fixture.gp", tmp_path / "with-bass.sng", song=song, silent=True, lead_in_seconds=1.0)
    chart = (result.chart_folder / "notes.chart").read_text(encoding="utf-8")
    assert "[ExpertSingle]" in chart
    assert "[ExpertDoubleBass]" in chart
    assert "[HardDoubleBass]" in chart
    assert "diff_bass" in result.metadata
    # 1.0s lead-in at 120 BPM = 960 ticks; lowest-string open note stays purple (lane 7).
    bass_section = chart.split("[ExpertDoubleBass]")[1].split("}")[0]
    assert "960 = N 7" in bass_section
    assert "1440 = N " in bass_section

    no_bass = convert("fixture.gp", tmp_path / "no-bass.sng", song=song, silent=True,
                      lead_in_seconds=0, include_bass=False)
    no_bass_chart = (no_bass.chart_folder / "notes.chart").read_text(encoding="utf-8")
    assert "[ExpertDoubleBass]" not in no_bass_chart
    assert "diff_bass" not in no_bass.metadata


def test_bass_explicit_track_selection(tmp_path):
    guitar = Track(1, "Guitar", [Note(0, 480, 60)], instrument=29)
    synth = Track(2, "Low Synth", [Note(0, 480, 36), Note(480, 480, 38)], instrument=81)
    song = Song("Explicit Bass", "Artist", tracks=[guitar, synth], end_tick=1920)
    result = convert("fixture.gp", tmp_path / "explicit.sng", song=song, silent=True,
                     lead_in_seconds=0, bass_track_id=2)
    chart = (result.chart_folder / "notes.chart").read_text(encoding="utf-8")
    assert "[ExpertDoubleBass]" in chart
    assert "diff_bass" in result.metadata
