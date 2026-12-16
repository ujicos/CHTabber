from collections import defaultdict
import json
import subprocess

import guitarpro as gp
import pytest

from chtabber.chart import map_notes, render_chart
from chtabber.converter import convert
from chtabber.guitar import analyze_guitar, parse_technique_ranges
from chtabber.importers import load_song
from chtabber.model import Note, Song, Track
from chtabber.songsterr import SongsterrInfo, notation_song
from test_conversion import gp_song
from test_guitar_mapping import scan


def repeating_outro():
    pattern = [62, 63, 60, 58, 60, 60, 65, 67, 60, 62, 63, 60, 63, 60, 58, 60]
    notes = [Note(i * 240, 240, pitch, hopo=i % 8 == 1, string=i % 2, fret=9 + i % 4)
             for i, pitch in enumerate(pattern * 5)]
    track = Track(1, "Lead guitar", notes)
    song = Song("Song", "Artist", tracks=[track], measure_ticks=[i * 1920 for i in range(11)], end_tick=19200)
    return song, track


def test_guitar_aware_outro_fills_missing_legato_without_mutating_source():
    song, track = repeating_outro()
    analyzed, adapted = analyze_guitar(song, track)
    assert sum(n.hopo is True for n in adapted.notes) > len(adapted.notes) * 0.85
    assert sum(n.hopo is True for n in track.notes) == 10
    assert not any(n.tap for n in adapted.notes)  # Modest fret reach does not prove tapping.
    assert analyzed.solos and len(analyzed.markers) > 1
    assert not song.solos and not song.markers
    strict, strict_track = analyze_guitar(song, track, infer_techniques=False)
    assert sum(n.hopo is True for n in strict_track.notes) == 10


def test_repeated_intro_motif_keeps_hopos_consistent_across_fingerings():
    notes = []
    pitches = [41, 60, 58, 60, 56]
    offsets = [0, 240, 480, 600, 720]
    for repeat in range(4):
        for index, (pitch, offset) in enumerate(zip(pitches, offsets)):
            notes.append(Note(repeat*1920+offset, 120, pitch,
                              hopo=repeat > 0 and index == 2,
                              string=index % 3, fret=5+index, palm_muted=index == 0))
    track = Track(1, 'Repeated intro', notes)
    _, adapted = analyze_guitar(Song('Intro', tracks=[track]), track)
    assert all(adapted.notes[repeat*5+2].hopo for repeat in range(4))
    _, strict = analyze_guitar(Song('Intro', tracks=[track]), track, infer_techniques=False)
    assert not strict.notes[2].hopo


def test_two_repeated_hopo_examples_can_fill_a_longer_repeated_motif():
    from chtabber.guitar import _consistent_motif_hopos
    notes = [Note(repeat*1920+i*120, 120, pitch, hopo=repeat>=4 and i==2)
             for repeat in range(6) for i,pitch in enumerate([58,60,56,51,49])]
    track = Track(1, 'Motif', notes)
    assert _consistent_motif_hopos(track) == 4
    assert all(notes[repeat*5+2].hopo for repeat in range(6))


def test_technical_taps_follow_identical_repeated_context_without_changing_guitar_mode():
    from chtabber.guitar import _consistent_motif_hopos
    notes = [Note(repeat*1920+i*120, 120, pitch, tap=repeat==1 and i==2)
             for repeat in range(2) for i,pitch in enumerate([79,80,79,75,70])]
    track = Track(1, 'Tapping motif', notes)
    _consistent_motif_hopos(track)
    assert not notes[2].tap
    _consistent_motif_hopos(track, technical=True)
    assert notes[2].tap and notes[7].tap


def test_unmarked_repeated_eighth_figure_infers_only_reachable_same_string_changes():
    frets = [7, 10, 7, 8, 11, 10, 8, 11, 10, 11, 8, 10, 12, 13, 12, 10]
    strings = [2, 2, 2, 3, 1, 0, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0]
    tuning = [62, 57, 53, 48]
    pattern = [(tuning[string] + fret, string, fret) for string, fret in zip(strings, frets)]
    track = Track(1, 'Lead', [Note(i * 240, 240, pitch, hopo=False, string=string, fret=fret)
                             for i, (pitch, string, fret) in enumerate(pattern * 4)])
    song = Song('Test', tracks=[track], end_tick=15360)
    _, adapted = analyze_guitar(song, track)
    assert sum(bool(n.hopo) for n in adapted.notes) >= 25
    assert all(not n.hopo for a, n in zip(adapted.notes, adapted.notes[1:]) if a.string != n.string)
    assert not any(n.hopo for n in track.notes)


def test_marked_or_inferred_taps_export_as_taps_in_independent_parser():
    notes = [Note(i * 120, 120, pitch, hopo=i % 2 == 1, string=0, fret=fret)
             for i, (pitch, fret) in enumerate([(60, 5), (74, 19), (62, 7), (74, 19)] * 6)]
    track = Track(1, "Tapping lead", notes)
    song = Song("Tap", "Artist", tracks=[track], end_tick=2880)
    song, track = analyze_guitar(song, track)
    assert sum(n.tap for n in track.notes) == 12
    parsed = scan(render_chart(song, map_notes(track), song.title, song.artist, "song.mp3", track, "guitar"))
    assert sum(group[0]["flags"] == 4 for group in parsed) == 12


def test_palm_muted_or_repeated_picked_riffs_do_not_become_legato():
    track = Track(1, "Rhythm", [Note(i * 120, 120, 60 + i % 2, hopo=False, palm_muted=True) for i in range(32)])
    song = Song("Riff", "Artist", tracks=[track])
    analyzed, adapted = analyze_guitar(song, track)
    assert not any(n.hopo or n.tap for n in adapted.notes)
    assert not analyzed.solos


def test_explicit_technique_range_overrides_global_strum_mode():
    song, track = repeating_outro()
    analyzed, adapted = analyze_guitar(song, track, infer_techniques=False,
                                       technique_ranges="0-1=tap, 1-2=hopo, 2-3=strum")
    parsed = scan(render_chart(analyzed, map_notes(adapted), song.title, song.artist, "song.mp3", adapted, "strum"))
    for group in parsed:
        seconds = group[0]["msTime"] / 1000
        if seconds < 1:
            assert group[0]["flags"] == 4
        elif seconds < 2:
            assert group[0]["flags"] == 2
        elif seconds < 3:
            assert group[0]["flags"] == 1


@pytest.mark.parametrize("value", ["bad", "0-1=weird", "2-1=tap", "nan-2=tap", "0-inf=tap", "1:70-2:00=tap"])
def test_invalid_ranges_are_rejected(value):
    with pytest.raises(ValueError):
        parse_technique_ranges(value)


def test_valid_recording_time_ranges_and_offset():
    assert parse_technique_ranges("3:06-3:30=tap, 20-25=hopo") == [(186, 210, "tap"), (20, 25, "hopo")]
    song, track = repeating_outro()
    _, adapted = analyze_guitar(song, track, infer_techniques=False, technique_ranges="0-0.25=tap", chart_offset_ms=-250)
    assert not adapted.notes[0].tap
    assert adapted.notes[1].tap


def test_source_markers_and_solo_events_survive_auto_structure():
    notes = [Note(i * 240, 240, 60 + i % 4) for i in range(24)]
    track = Track(1, "Guitar", notes)
    song = Song("Song", "Artist", tracks=[track], markers={0: "Authored intro", 1920: "Solo", 3840: "Verse"}, end_tick=5760)
    analyzed, adapted = analyze_guitar(song, track)
    assert analyzed.markers[0] == "Authored intro" and analyzed.markers[3840] == "Verse"
    assert (1920, 3840) in analyzed.solos
    chart = render_chart(analyzed, map_notes(adapted), song.title, song.artist, "song.mp3", adapted)
    assert '1920 = E solo' in chart and '3839 = E soloend' in chart
    script = "const s=require('scan-chart'),fs=require('node:fs');process.stdout.write(JSON.stringify(s.parseChartFile(fs.readFileSync(0),'chart')));"
    result = json.loads(subprocess.run(["node", "-e", script], input=chart, text=True, capture_output=True, check=True).stdout)
    assert len(result["sections"]) >= 3 and result["trackData"][0]["soloSections"]


def test_visible_switches_survive_phrase_boundaries_and_held_note_allocator():
    track = Track(1, "Changes", [Note(0, 1440, 60), Note(0, 1440, 64),
                                 Note(120, 1440, 61), Note(120, 1440, 65),
                                 Note(240, 960, 62), Note(240, 960, 66),
                                 Note(480, 240, 63), Note(600, 240, 64)])
    mapped = map_notes(track, phrase_starts=[0, 240, 480])
    grouped = defaultdict(set)
    for tick, lane, _ in mapped:
        grouped[tick].add(lane)
    ticks = sorted(grouped)
    assert all(grouped[a] != grouped[b] for a, b in zip(ticks, ticks[1:]))


def test_changed_inner_chord_voice_is_visible_even_after_chord_reduction():
    notes = [Note(0, 480, p) for p in [60, 64, 67, 72]] + [Note(480, 480, p) for p in [60, 65, 67, 72]]
    mapped = map_notes(Track(1, "Chord change", notes), max_chord=3)
    assert {lane for tick, lane, _ in mapped if tick == 0} != {lane for tick, lane, _ in mapped if tick == 480}


def test_songsterr_tap_and_natural_harmonic_import():
    part = {"name": "Lead", "tuning": [53], "measures": [{"signature": [4, 4], "voices": [{"beats": [
        {"duration": [1, 4], "notes": [{"string": 0, "fret": 7, "harmonic": "natural"}]},
        {"duration": [1, 4], "notes": [{"string": 0, "fret": 19, "tap": True}]}
    ]}]}]}
    song = notation_song(SongsterrInfo(1, 1, "Song", "Artist", {}), [(0, part)])
    harmonic, tap = song.tracks[0].notes
    assert harmonic.pitch == 72 and harmonic.fret == 7
    assert tap.tap and tap.string == 0 and tap.fret == 19


def test_gp5_tapping_and_harmonic_import(tmp_path):
    song = gp_song()
    beats = song.tracks[0].measures[0].voices[0].beats
    beats[0].effect.slapEffect = gp.SlapEffect.tapping
    beats[1].notes[0].value = 7
    beats[1].notes[0].effect.harmonic = gp.NaturalHarmonic()
    path = tmp_path / "techniques.gp5"
    gp.write(song, str(path), version=(5, 1, 0))
    imported = load_song(path)
    assert imported.tracks[0].notes[0].tap
    assert imported.tracks[0].notes[1].pitch == 64 + 19


def test_shared_converter_defaults_apply_sections_and_guitar_logic(tmp_path):
    song, track = repeating_outro()
    result = convert("in-memory.gp", tmp_path / "default.sng", song=song, silent=True)
    chart = (result.chart_folder / "notes.chart").read_text()
    assert ' = E solo' in chart and ' = E soloend' in chart
    assert chart.count(' = E "section ') > 1
    assert any("inferred" in warning.lower() for warning in result.warnings)


def test_modern_gp_keeps_tap_markings_and_source_section_labels(tmp_path):
    score = gp_song(2)
    score.measureHeaders[0].marker = gp.Marker(title="Solo")
    score.measureHeaders[1].marker = gp.Marker(title="Verse")
    score.tracks[0].measures[0].voices[0].beats[0].effect.slapEffect = gp.SlapEffect.tapping
    source, modern = tmp_path / "marked.gp5", tmp_path / "marked.gp"
    gp.write(score, str(source), version=(5, 1, 0))
    script = """const a=require('@coderline/alphatab'),fs=require('node:fs');
const score=a.importer.ScoreLoader.loadScoreFromBytes(new Uint8Array(fs.readFileSync(process.argv[1])));
fs.writeFileSync(process.argv[2],new a.exporter.Gp7Exporter().export(score));"""
    subprocess.run(["node", "-e", script, str(source), str(modern)], check=True, capture_output=True)
    imported = load_song(modern)
    assert imported.tracks[0].notes[0].tap
    assert imported.markers == {0: "Solo", 1920: "Verse"}


def test_cli_default_routes_through_shared_guitar_logic(tmp_path, monkeypatch):
    from chtabber.cli import main
    song, track = repeating_outro()
    monkeypatch.setattr("chtabber.cli.load_song", lambda _: song)
    path = tmp_path / "cli.sng"
    main(["convert", "virtual.gp", "-o", str(path), "--silent", "--no-metadata", "--no-lyrics", "--technique-ranges", "0-1=tap", "--overwrite"])
    chart = (path.with_suffix("") / "notes.chart").read_text()
    assert ' = N 6 0' in chart
    assert ' = E solo' in chart and chart.count(' = E "section ') > 1
