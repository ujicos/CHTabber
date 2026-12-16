from array import array
from collections import defaultdict
import math
import subprocess
import wave

import pytest

from chtabber.audio import ffmpeg_executable
from chtabber.chart import map_notes
from chtabber.converter import convert
from chtabber.guitar import analyze_guitar
from chtabber.lead_in import shift_chart, validate_lead_in
from chtabber.merge import merge_lead_rhythm
from chtabber.model import Note, Song, Track
from test_conversion import read_sng


def test_blend_keeps_rhythm_dyads_while_lead_is_playing():
    lead = Track(1, "Lead", [Note(i * 240, 240, 62 + i % 2) for i in range(8)])
    rhythm = Track(2, "Rhythm", [Note(240, 480, 50), Note(480, 480, 51), Note(720, 480, 50)])
    gaps, _ = merge_lead_rhythm(lead, rhythm, "gaps")
    blend, added = merge_lead_rhythm(lead, rhythm, "blend")
    assert len(gaps.notes) == len(lead.notes)
    assert added == 3
    mapped = map_notes(blend)
    grouped = defaultdict(list)
    for tick, lane, duration in mapped:
        grouped[tick].append((lane, duration))
    assert len(grouped[240]) == len(grouped[480]) == 1
    assert grouped[240][0][0] != grouped[480][0][0]
    assert grouped[240][0][1] == 0  # Release tied rhythm notes before the next attack.
    assert {n.pitch for n in blend.notes if n.tick <= 480 < n.tick + n.duration} == {50, 51}


def test_blend_focuses_rhythm_chords_instead_of_adding_a_drone_lead():
    lead = Track(1, "Lead", [Note(i * 240, 240, 72) for i in range(16)])
    rhythm = Track(2, "Rhythm", [Note(i * 240, 240, p) for i in range(16) for p in (44, 51, 56)])
    blend, _ = merge_lead_rhythm(lead, rhythm, "blend")
    mapped = map_notes(blend, max_chord=3)
    assert len([n for n in mapped if n[0] == 0]) == 3
    assert not any(note.pitch == 72 for note in blend.notes)
    assert {note.pitch for note in blend.notes} == {44, 51, 56}
    # A plain upper melody could previously mask the entire rhythm part.
    assert len(mapped) == 16 * 3


def test_high_picked_melody_keeps_priority_without_hopo_markings():
    # Repeated eighths are still an authored melodic lead, not a static drone.
    pattern = [72] * 9 + [70] * 7 + [74] * 3 + [75, 70, 70, 70]
    lead = Track(1, "Lead", [Note(i * 240, 240, pitch) for i, pitch in enumerate(pattern)])
    rhythm = Track(2, "Rhythm", [Note(i * 240, 240, pitch) for i in range(len(pattern)) for pitch in (44, 51, 56)])
    blend, count = merge_lead_rhythm(lead, rhythm, "blend")
    assert count == 0
    assert [(n.tick, n.pitch) for n in blend.notes] == [(n.tick, n.pitch) for n in lead.notes]


def test_lower_melodic_bridge_between_lead_phrases_keeps_foreground():
    patterns=[[70,72,74,75]*4,[67,67,68,63]*4,[72,70,74,75]*4]
    lead=Track(1,'Lead',[Note(part*7680+i*480,480,pitch) for part,pattern in enumerate(patterns) for i,pitch in enumerate(pattern)])
    rhythm=Track(2,'Rhythm',[Note(i*480,480,pitch) for i in range(48) for pitch in (36,43,48)])
    merged,_=merge_lead_rhythm(lead,rhythm,'blend',[0,7680,15360,23040])
    assert [(n.tick,n.pitch) for n in merged.notes if 7680<=n.tick<15360]==[(n.tick,n.pitch) for n in lead.notes if 7680<=n.tick<15360]


def test_lower_ostinato_with_no_following_lead_still_allows_rhythm_focus():
    lead=Track(1,'Lead',[Note(i*480,480,pitch) for i,pitch in enumerate([67,67,68,63]*4)])
    rhythm=Track(2,'Rhythm',[Note(i*480,480,pitch) for i in range(32) for pitch in (39,46)])
    merged,_=merge_lead_rhythm(lead,rhythm,'blend',[0,7680,15360])
    assert {n.pitch for n in merged.notes if n.tick<7680}=={39,46}


def test_blend_never_turns_two_independent_monophonic_riffs_into_chords():
    lead = Track(1, "Lead", [Note(i * 240, 240, p) for i, p in enumerate([62, 63, 62, 60] * 8)])
    rhythm = Track(2, "Rhythm", [Note(i * 240, 240, p) for i, p in enumerate([44, 51, 55, 51] * 8)])
    combined, count = merge_lead_rhythm(lead, rhythm, "blend")
    assert count == 0
    assert [(n.tick, n.pitch) for n in combined.notes] == [(n.tick, n.pitch) for n in lead.notes]
    assert len(map_notes(combined)) == 32


def test_source_lead_chords_keep_priority_over_an_independent_backing_part():
    lead = Track(1, "Lead", [Note(i * 240, 240, p) for i in range(16) for p in (62, 63)])
    rhythm = Track(2, "Rhythm", [Note(i * 240, 240, p) for i in range(16) for p in (40, 47, 52)])
    combined, count = merge_lead_rhythm(lead, rhythm, "blend")
    assert count == 0 and {n.pitch for n in combined.notes} == {62, 63}


def test_focus_switches_do_not_reattack_holds_at_unchanged_phrase_boundaries():
    lead = Track(1, "Lead", [Note(0, 19200, 72)])
    rhythm = Track(2, "Rhythm", [])
    combined, _ = merge_lead_rhythm(lead, rhythm, "blend", phrase_starts=[0, 7680, 15360])
    assert len(combined.notes) == 1 and combined.notes[0].duration == 19200


def test_blend_protects_legato_outro_but_layer_mode_can_include_everything():
    pattern = [62, 63, 60, 58, 60, 60, 65, 67, 60, 62, 63, 60, 63, 60, 58, 60]
    lead = Track(1, "Lead", [Note(i * 240, 240, p, hopo=i % 8 == 1) for i, p in enumerate(pattern * 5)])
    rhythm = Track(2, "Rhythm", [Note(i * 240, 240, p) for i in range(80) for p in (44, 51, 56)])
    blend, count = merge_lead_rhythm(lead, rhythm, "blend")
    layer, layered = merge_lead_rhythm(lead, rhythm, "layer")
    assert count == 0 and len(blend.notes) == len(lead.notes)
    assert layered == 240 and len(layer.notes) == 320
    song = Song("Song", "Artist", tracks=[blend], end_tick=19200)
    _, adapted = analyze_guitar(song, blend)
    assert sum(n.hopo is True for n in adapted.notes) > 65


def test_open_accompaniment_does_not_erase_colored_lead_in_blend():
    lead = Track(1, "Lead", [Note(0, 960, 72)])
    rhythm = Track(2, "Rhythm", [Note(0, 480, 36, open=True), Note(1440, 480, 36, open=True)])
    blend, added = merge_lead_rhythm(lead, rhythm, "blend")
    mapped = map_notes(blend)
    assert added == 1 and mapped[0][1] != 7 and mapped[-1][1] == 7


def test_lead_in_shifts_all_timing_without_changing_song_relative_sync():
    track = Track(1, "Guitar", [Note(0, 480, 60), Note(960, 480, 64)])
    song = Song("Song", "Artist", tracks=[track], tempos={0: 500000, 480: 750000},
                markers={0: "Intro", 960: "Solo"}, measure_ticks=[0, 1920], end_tick=1920, solos=[(960, 1440)])
    shifted, adapted, seconds = shift_chart(song, track, 3)
    assert seconds == 3 and adapted.notes[0].tick == 2880
    assert shifted.seconds_at(3840) == pytest.approx(song.seconds_at(960) + 3)
    assert shifted.solos == [(3840, 4320)] and shifted.markers[0] == "Get ready"
    assert shifted.tracks[0].notes[0].tick == 2880
    assert song.tracks[0].notes[0].tick == 0 and track.notes[0].tick == 0


@pytest.mark.parametrize("seconds", [-1, 11, float("nan"), float("inf")])
def test_invalid_lead_in_rejected(seconds):
    with pytest.raises(ValueError):
        validate_lead_in(seconds)


def test_padded_audio_and_chart_start_together_with_original_offset(tmp_path):
    rate = 8000
    source = tmp_path / "signal.wav"
    samples = array("h", [round(8000 * math.sin(2 * math.pi * 440 * i / rate)) for i in range(rate)])
    with wave.open(str(source), "wb") as stream:
        stream.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        stream.writeframes(samples.tobytes())
    original = source.read_bytes()
    song = Song("Signal", "Artist", tracks=[Track(1, "Guitar", [Note(0, 480, 60)])])
    result = convert("signal.mid", tmp_path / "padded.sng", song=song, audio=source, chart_offset_ms=-100)
    metadata, files = read_sng(result.package)
    assert metadata["delay"] == "-100" and metadata["preview_start_time"] == "3000"
    assert "song.ogg" in files and "2880 = N" in files["notes.chart"].decode()
    decoded = subprocess.run([ffmpeg_executable(), "-v", "error", "-i", str(result.chart_folder / "song.ogg"),
                              "-f", "s16le", "-ac", "1", "-ar", "8000", "pipe:1"], capture_output=True, check=True)
    waveform = array("h")
    waveform.frombytes(decoded.stdout)
    assert len(waveform) / rate == pytest.approx(4, abs=0.05)
    assert max(abs(value) for value in waveform[:int(2.95 * rate)]) < 50
    assert max(abs(value) for value in waveform[int(3.05 * rate):int(3.2 * rate)]) > 5000
    assert source.read_bytes() == original


def test_zero_lead_in_preserves_existing_audio_format_and_bytes(tmp_path):
    source = tmp_path / "source.wav"
    with wave.open(str(source), "wb") as stream:
        stream.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        stream.writeframes(b"\x00\x00" * 8000)
    song = Song("Signal", "Artist", tracks=[Track(1, "Guitar", [Note(0, 480, 60)])])
    result = convert("signal.mid", tmp_path / "no-padding.sng", song=song, audio=source, lead_in_seconds=0)
    _, files = read_sng(result.package)
    assert files["song.wav"] == source.read_bytes()
