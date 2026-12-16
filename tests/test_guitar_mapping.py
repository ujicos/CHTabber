"""Musical regressions: pitch contour, tied dissonance, and explicit techniques."""
from collections import defaultdict
import json
from pathlib import Path
import shutil
import subprocess

import guitarpro as gp
import pytest

from chtabber.chart import map_notes, render_chart
from chtabber.importers import load_song
from chtabber.model import Note, Song, Track
from chtabber.songsterr import SongsterrInfo, notation_song
from test_conversion import gp_song


def scan(chart):
    if not shutil.which("node") or not Path("node_modules/scan-chart").is_dir():
        pytest.skip("Install Node development dependencies with npm ci for independent parser validation")
    script = """const fs=require('node:fs'); const s=require('scan-chart');
const parsed=s.parseChartFile(fs.readFileSync(0),'chart');
process.stdout.write(JSON.stringify(parsed.trackData[0].noteEventGroups));"""
    result = subprocess.run(["node", "-e", script], input=chart, text=True, encoding="utf-8", capture_output=True, check=True)
    return json.loads(result.stdout)


def test_close_intro_notes_do_not_flatten_and_distant_solo_does_not_shrink_them():
    notes = [Note(index * 240, 240, pitch) for index, pitch in enumerate([62, 63, 62, 60] * 4)]
    track = Track(1, "Intro", notes + [Note(3840, 240, 20), Note(4080, 240, 100)])
    mapped = map_notes(track)
    intro = [(tick, lane) for tick, lane, _ in mapped if tick < 3840]
    assert len({lane for tick, lane in intro}) == 3
    assert max(lane for tick, lane in intro) - min(lane for tick, lane in intro) >= 3
    for index in range(1, len(intro)):
        if notes[index].pitch != notes[index - 1].pitch:
            assert intro[index][1] != intro[index - 1][1]


def test_repeated_intro_phrase_repeats_fret_pattern():
    pattern = [62, 63, 62, 60] * 4
    notes = [Note(offset + index * 240, 240, pitch) for offset in (0, 3840)
             for index, pitch in enumerate(pattern)]
    mapped = map_notes(Track(1, "Repeated intro", notes))
    assert [lane for tick, lane, _ in mapped if tick < 3840] == [lane for tick, lane, _ in mapped if tick >= 3840]


def test_continuous_melody_reserves_orange_for_later_peak_across_two_bar_chunks():
    pattern = [80, 79, 75] * 3 + [84, 80, 75]
    tick = 0
    notes = []
    for index, pitch in enumerate(pattern):
        length = 480 if index % 3 == 2 else 720
        notes.append(Note(tick, length, pitch))
        tick += length
    mapped = map_notes(Track(1, 'Lead', notes), phrase_starts=[0, 3840, 7680])
    lanes = [lane for _, lane, _ in mapped]
    assert lanes[0] < lanes[9] == 4
    assert lanes[0] == lanes[3] == lanes[6] == lanes[10]
    assert lanes[1] < lanes[0] and lanes[2] < lanes[1]


def test_descending_line_into_lower_repeated_notes_keeps_direction_across_windows():
    pitches = [60, 56, 51, 49, 48, 41, 41, 55]
    track = Track(1, 'Boundary', [Note(i*240, 240, pitch) for i,pitch in enumerate(pitches)])
    mapped = map_notes(track, phrase_starts=[0, 1200, 1920])
    colors = [lane for _, lane, _ in mapped]
    # Six descending pitches require a position shift somewhere, but a repeated
    # low note must not jump colors merely because a mapping window changed.
    assert colors[5] == colors[6]


def test_short_descending_contour_can_cross_a_window_without_reversal():
    from chtabber.chart import _repair_melodic_contours
    planned = [(0, {75: 240}, (2,)), (240, {70: 240}, (3,)), (480, {68: 240}, (1,)), (720, {67: 240}, (0,))]
    fixed = _repair_melodic_contours(planned)
    colors = [color[0] for _, _, color in fixed]
    assert all(left > right for left, right in zip(colors, colors[1:]))


def test_transposed_chord_families_do_not_reset_to_same_shape_each_phrase():
    notes = []
    for start, root in [(0, 44), (7680, 41), (15360, 44), (23040, 41)]:
        notes.append(Note(start, 480, 36, open=True))
        for offset in (1440, 2160, 2880):
            notes.extend(Note(start + offset, 480, root + interval) for interval in (0, 7, 14))
    mapped = map_notes(Track(1, "Transposed riff", notes))
    def shape(tick):
        return tuple(lane for t, lane, _ in mapped if t == tick)
    assert shape(1440) != shape(9120)
    assert shape(1440) == shape(16800)
    assert shape(9120) == shape(24480)
    assert all(len(shape(tick)) == 3 for tick in [1440, 9120, 16800, 24480])


def test_different_chord_families_can_follow_each_other_without_empty_paths():
    pitches = [(40, 47, 54), (41, 48, 55), (40, 47, 52), (41, 48, 53)]
    track = Track(1, "Changing voicings", [Note(i * 480, 480, pitch) for i, chord in enumerate(pitches) for pitch in chord])
    mapped = map_notes(track)
    assert len(mapped) == 12
    shapes = [tuple(lane for tick, lane, _ in mapped if tick == i * 480) for i in range(4)]
    assert all(a != b for a, b in zip(shapes, shapes[1:]))


def test_close_chord_tones_stay_separate_in_wide_range_song():
    notes = [Note(index * 240, 200, 30 + index * 3) for index in range(16)]
    notes += [Note(3840, 480, pitch) for pitch in (50, 51)]
    mapped = map_notes(Track(1, "Dyad", notes))
    chord = [lane for tick, lane, _ in mapped if tick == 3840]
    assert len(chord) == len(set(chord)) == 2


def test_normal_alternating_eighths_do_not_turn_into_a_wall_of_sustains():
    track = Track(1, "Picked eighths", [Note(index * 240, 240, 60 + index % 2) for index in range(8)])
    mapped = map_notes(track)
    assert all(length == 0 for _, _, length in mapped[:-1])


def test_alternating_tied_dissonance_releases_before_new_attacks():
    part = {"name": "Rhythm", "tuning": [50, 49], "measures": [{"signature": [4, 4], "voices": [{"beats": [
        {"duration": [1, 8], "notes": [{"string": 1, "fret": 1}]},
        {"duration": [1, 8], "notes": [{"string": 0, "fret": 1}, {"string": 1, "fret": 1, "tie": True}]},
        {"duration": [1, 8], "notes": [{"string": 1, "fret": 1}, {"string": 0, "fret": 1, "tie": True}]},
        {"duration": [1, 8], "notes": [{"string": 0, "fret": 1}, {"string": 1, "fret": 1, "tie": True}]},
        {"duration": [1, 2], "rest": True, "notes": [{"rest": True}]}
    ]}]}]}
    song = notation_song(SongsterrInfo(1, 1, "Dissonance", "Artist", {}), [(0, part)])
    track = song.tracks[0]
    mapped = map_notes(track)
    assert len(track.notes) == len(mapped) == 4
    assert mapped[0][1] != mapped[1][1]
    # These eighth-note attacks become short gems rather than hanging holds.
    assert all(length == 0 for _, _, length in mapped[:-1])
    for current, following in zip(mapped, mapped[1:]):
        assert current[0] + current[2] <= following[0] - 120
    parsed = scan(render_chart(song, mapped, song.title, song.artist, "song.mp3", track))
    assert parsed[0][0]["length"] == 0
    assert all(note["flags"] == 1 for group in parsed for note in group)


def test_dissonant_chord_releases_both_tails_before_different_notes():
    track = Track(1, "Dissonance", [Note(0, 960, 60), Note(0, 1920, 61),
                                    Note(480, 480, 67), Note(1440, 960, 69)])
    mapped = map_notes(track)
    assert len([note for note in mapped if note[0] == 0]) == 2
    assert all(length == 360 for tick, _, length in mapped if tick == 0)
    # The final isolated sustain keeps its full duration.
    assert next(length for tick, _, length in mapped if tick == 1440) == 960


def test_songsterr_hammer_flags_apply_to_destination_and_return_pull_off():
    part = {"name": "Lead", "tuning": [50], "measures": [{"signature": [4, 4], "voices": [{"beats": [
        {"duration": [1, 16], "notes": [{"string": 0, "fret": 10, "hp": True}]},
        {"duration": [1, 16], "notes": [{"string": 0, "fret": 12, "hp": True}]},
        {"duration": [1, 8], "notes": [{"string": 0, "fret": 10}]},
        {"duration": [3, 4], "rest": True, "notes": [{"rest": True}]}
    ]}]}]}
    song = notation_song(SongsterrInfo(1, 1, "Hammer", "Artist", {}), [(0, part)])
    track = song.tracks[0]
    assert [note.hopo for note in track.notes] == [False, True, True]
    parsed = scan(render_chart(song, map_notes(track), song.title, song.artist, "song.mp3", track))
    assert [group[0]["flags"] for group in parsed] == [1, 2, 2]


def test_explicit_source_strums_override_unwanted_automatic_hopos():
    track = Track(1, "Lead", [Note(0, 120, 60, hopo=False), Note(120, 120, 62, hopo=False),
                              Note(240, 120, 64, hopo=True), Note(360, 120, 62, hopo=True),
                              Note(480, 120, 62, hopo=True), Note(600, 120, 60, hopo=False)])
    song = Song("Test", "Artist", tracks=[track])
    mapped = map_notes(track)
    parsed = scan(render_chart(song, mapped, song.title, song.artist, "song.mp3", track))
    assert [group[0]["flags"] for group in parsed] == [1, 1, 2, 2, 2, 1]
    all_strums = scan(render_chart(song, mapped, song.title, song.artist, "song.mp3", track, hopo_mode="strum"))
    assert all(group[0]["flags"] == 1 for group in all_strums)
    automatic = scan(render_chart(song, mapped, song.title, song.artist, "song.mp3", track, hopo_mode="auto"))
    assert automatic[1][0]["flags"] == 2


def test_force_flags_match_independent_parser_after_chords_and_opens():
    track = Track(1, "Lead", [Note(0, 120, 60, hopo=False), Note(0, 120, 64, hopo=False),
                              Note(120, 120, 64, hopo=False), Note(240, 120, 40, open=True, hopo=False),
                              Note(360, 120, 62, hopo=False)])
    song = Song("Test", "Artist", tracks=[track])
    parsed = scan(render_chart(song, map_notes(track), song.title, song.artist, "song.mp3", track))
    assert all(note["flags"] == 1 for group in parsed for note in group)


def test_gp5_and_modern_gp_keep_real_hammer_destinations(tmp_path):
    score = gp_song()
    score.tracks[0].measures[0].voices[0].beats[0].notes[0].effect.hammer = True
    source = tmp_path / "hammer.gp5"
    modern = tmp_path / "hammer.gp"
    gp.write(score, str(source), version=(5, 1, 0))
    assert [note.hopo for note in load_song(source).tracks[0].notes] == [False, True, False, False]
    script = """const a=require('@coderline/alphatab'),fs=require('node:fs');
const score=a.importer.ScoreLoader.loadScoreFromBytes(new Uint8Array(fs.readFileSync(process.argv[1])));
fs.writeFileSync(process.argv[2],new a.exporter.Gp7Exporter().export(score));"""
    subprocess.run(["node", "-e", script, str(source), str(modern)], check=True, capture_output=True)
    assert [note.hopo for note in load_song(modern).tracks[0].notes] == [False, True, False, False]
