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


def test_written_octave_dyad_keeps_a_neutral_spaced_grip():
    track = Track(1, 'Wide voicing', [Note(0, 240, 80), Note(240, 240, 75),
                                     Note(480, 240, 53), Note(480, 240, 65),
                                     Note(720, 240, 70)])
    mapped = map_notes(track)
    chord = [lane for tick, lane, _ in mapped if tick == 480]
    assert len(chord) == 2 and chord[1] - chord[0] == 2
    assert {tick for tick, _, _ in mapped} == {0, 240, 480, 720}


def test_close_dissonant_dyad_is_not_forced_into_an_octave_grip():
    from chtabber.chart import _phrase_lanes
    lanes = _phrase_lanes([(0, {60: 240, 61: 240}), (240, {60: 240, 67: 240})])
    assert lanes[0][1] - lanes[0][0] < 3


def test_low_pedal_does_not_hide_a_semitone_change_in_the_upper_riff():
    pitches = [41,41,55,41,55,41,56,41,56,41,56,41,60,58,60,58,56,51]
    track = Track(1,'Pedal riff',[Note(i*240,240,p) for i,p in enumerate(pitches)])
    mapped = map_notes(track,phrase_starts=[0,7680])
    colors = {tick:lane for tick,lane,d in mapped}
    assert colors[2*240] == colors[4*240] == 2
    assert colors[6*240] == colors[8*240] == colors[10*240] == 3
    assert colors[12*240] == 4


def test_rising_octave_riff_reserves_headroom_across_phrase_boundaries():
    roots = [53,55,55,56,56,58]
    track = Track(1,'Octave rise',[Note(i*480,480,root+interval)
                                 for i,root in enumerate(roots) for interval in (0,12)])
    mapped = map_notes(track,phrase_starts=[0,1440,2880])
    shapes = [tuple(lane for tick,lane,d in mapped if tick==i*480) for i in range(len(roots))]
    assert shapes == [(0,2),(0,3),(0,3),(1,4),(1,4),(2,4)]


def test_lower_octave_doubles_are_optional_and_keep_source_unchanged():
    from chtabber.arrangement import double_lower_octave_repeats
    from copy import deepcopy
    pitches = [80,79,75]*4+[56,55,51]*4
    track = Track(1,'Octave repeat',[Note(i*480,480,p) for i,p in enumerate(pitches)])
    original = deepcopy(track)
    doubled,count = double_lower_octave_repeats(track)
    assert count == 12 and track == original
    assert len(doubled.notes) == len(track.notes)+12
    mapped = map_notes(doubled,phrase_starts=[0,3840,7680,11520])
    for tick in range(12*480,24*480,480):
        shape = [lane for t,lane,d in mapped if t==tick]
        assert len(shape)==2 and shape[1]-shape[0]==1


def test_octave_doubles_ignore_an_unrelated_or_changed_rhythm():
    from chtabber.arrangement import double_lower_octave_repeats
    track = Track(1,'Different rhythms',[Note(i*480,480,p) for i,p in enumerate([80,79,75]*2)]
                  +[Note(4000+i*240,240,p) for i,p in enumerate([56,55,51]*2)])
    result,count = double_lower_octave_repeats(track)
    assert count == 0 and result == track


def test_converter_preserves_normal_bpm_and_authored_octave_lead_over_open_rhythm(tmp_path):
    from chtabber.converter import convert
    from test_conversion import read_sng
    pitches = [80,79,75]*4+[56,55,51]*4
    lead = Track(1,'Lead',[Note(i*480,480,p) for i,p in enumerate(pitches)])
    rhythm = Track(2,'Rhythm',[Note(i*480,480,p,open=True) for i in range(24) for p in (37,44,49)])
    song = Song('Octave lead',tracks=[lead,rhythm],tempos={0:500000},end_tick=11520,
                measure_ticks=list(range(0,11521,1920)))
    result = convert('virtual.mid',tmp_path/'octaves.sng',song=song,track_id=1,rhythm_track_id=2,
                     octave_doubles=True,silent=True,lead_in_seconds=0)
    metadata,files = read_sng(result.package)
    chart = files['notes.chart'].decode()
    expert = chart.split('[ExpertSingle]')[1]
    assert '  5760 = N 3 ' in expert and '  5760 = N 4 ' in expert
    assert '  5760 = N 7 ' not in expert
    assert '  0 = B 120000' in chart
    assert 'chtabber_grid_tempo_multiplier' not in metadata


def test_cli_normal_grid_is_default_and_dense_grid_requires_opt_in(tmp_path,monkeypatch):
    from types import SimpleNamespace
    from chtabber import cli
    options = []
    monkeypatch.setattr(cli,'load_song',lambda path:Song('CLI'))
    def capture(source,output,**kwargs):
        options.append(kwargs)
        return SimpleNamespace(package=output,chart_folder=tmp_path,note_count=0,warnings=[])
    monkeypatch.setattr(cli,'export_song',capture)
    for extra in ([],['--dense-beat-lines']):
        cli.main(['convert','virtual.mid','-o',str(tmp_path/'out.sng'),'--silent',*extra])
    assert not options[0]['dense_beat_lines'] and options[1]['dense_beat_lines']


def test_repeated_audio_pitch_keeps_color_after_context_and_silence_changes():
    import random
    from chtabber.quality import audit_mapping
    rng=random.Random(44)
    for trial in range(28):
        notes=[];tick=0
        for i in range(40):
            pitch=rng.choice([48,55,60,61,62,70]);duration=rng.choice([74,119,240,364])
            notes.append(Note(tick,duration,pitch));tick+=rng.choice([224,249,320,1200])
        track=Track(1,'Audio context',notes)
        mapped=map_notes(track,phrase_starts=list(range(0,23041,3840)))
        report=audit_mapping(track,mapped)
        assert not report['repeated_pitch_switches']
        assert report['avoidable_pitch_reversals']==0


def test_nine_written_octave_voicings_remain_distinct_in_repeated_choruses():
    roots=[45,47,50,52,54,55,57,59,62]
    notes=[Note(start+i*480,480,root+interval) for start in (0,7680)
           for i,root in enumerate(roots) for interval in (0,12)]
    mapped=map_notes(Track(1,'Chorus',notes),phrase_starts=[0,3840,7680,11520,15360])
    def shape(t):return tuple(lane for tick,lane,d in mapped if tick==t)
    assert len({shape(i*480) for i in range(9)})==9
    assert [shape(i*480) for i in range(9)]==[shape(7680+i*480) for i in range(9)]
    assert all(shape(i*480)[1]<=shape((i+1)*480)[1] for i in range(8))


def test_dense_breakdown_is_not_hidden_under_sparse_background_lead_chords():
    lead=Track(1,'Lead',[Note(0,7680,p) for p in (67,74)])
    rhythm=Track(2,'Rhythm',[Note(i*240,240,p,palm_muted=True) for i in range(32) for p in (40,47)])
    merged,_=merge_lead_rhythm(lead,rhythm,'blend',[0,7680])
    assert {n.tick for n in merged.notes}=={i*240 for i in range(32)}
    assert {n.pitch for n in merged.notes}=={40,47}


def test_transposed_power_chord_family_does_not_default_to_green_yellow_orange():
    notes=[Note(i*3840,480,root+interval) for i,root in enumerate([40,41,45]) for interval in (0,7,12)]
    mapped=map_notes(Track(1,'Power chord movement',notes))
    shapes=[tuple(lane for tick,lane,d in mapped if tick==i*3840) for i in range(3)]
    assert len(set(shapes))==3 and (0,2,4) not in shapes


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


from copy import deepcopy

from chtabber.chart import map_notes
from chtabber.model import Note, Track
from chtabber.repeats import repeated_passages, reuse_inferred_techniques
from chtabber.merge import merge_lead_rhythm


def test_identical_passage_reuses_colors_despite_different_surrounding_leads():
    before = [55,59,64,61,56,64,56,64]
    motif = [61,55,58,59,65,62,55,59]
    between = [65,66,58,63,64,60,57,63]
    track = Track(1,'Repeated lead',[Note(i*480,480,p) for i,p in enumerate(before+motif+between+motif)])
    original = deepcopy(track)
    mapped = map_notes(track,phrase_starts=[0,3840,7680,11520])
    first = [(t-3840,l,d) for t,l,d in mapped if 3840 <= t < 7680]
    second = [(t-11520,l,d) for t,l,d in mapped if t >= 11520]
    assert [(t,l) for t,l,d in first] == [(t,l) for t,l,d in second]
    # A repeat at the song ending can ring longer than one followed by a new
    # attack. Copy colors, then clip each tail in its actual local context.
    assert first[:-1] == second[:-1]
    assert {t for t,l,d in mapped} == {n.tick for n in track.notes}
    assert track == original


def test_repeat_matching_preserves_pitch_rhythm_open_and_duration_variations():
    notes = [Note(start+i*480,480,60+i) for start in (0,3840) for i in range(8)]
    assert len(repeated_passages(Track(1,'Repeat',notes),[0,3840,7680])) == 1
    for field,value in [('pitch',80),('tick',4000),('duration',240),('open',True)]:
        altered = deepcopy(notes)
        setattr(altered[8],field,value)
        assert not repeated_passages(Track(1,'Variation',altered),[0,3840,7680])


def test_inferred_repeat_techniques_are_copied_as_a_complete_pattern():
    source = Track(1,'Lead',[Note(start+i*240,240,60+i,hopo=False)
                            for start in (0,3840,7680) for i in range(8)])
    interpreted = deepcopy(source)
    interpreted.notes[2].hopo = interpreted.notes[10].hopo = True
    interpreted.notes[18].tap = True
    assert reuse_inferred_techniques(source,interpreted,[0,3840,7680,11520])
    for i in range(8):
        assert len({(interpreted.notes[offset+i].tap,interpreted.notes[offset+i].hopo)
                    for offset in (0,8,16)}) == 1
    assert interpreted.notes[2].hopo and not interpreted.notes[18].tap


def test_explicit_technique_variation_prevents_copying_and_short_notes_stay_short():
    source = Track(1,'Lead',[Note(start+i*480,480,60+i,hopo=False)
                            for start in (0,3840) for i in range(8)])
    source.notes[10].tap = True
    interpreted = deepcopy(source)
    assert reuse_inferred_techniques(source,interpreted,[0,3840,7680]) == 0
    assert not interpreted.notes[2].tap and interpreted.notes[10].tap
    mapped = map_notes(source,phrase_starts=[0,3840,7680])
    assert all(t+d < following for t,l,d in mapped for following in [min((u for u,k,s in mapped if u>t),default=t+d+1)])


def test_matching_lead_and_rhythm_repeat_keeps_the_same_foreground_part():
    motif = [60,60,60,62,62,62,64,64]
    patterns = [[70,72,74,72]*2,motif,[70,72,74,72]*2,[50]*8,motif,[50]*8]
    lead = Track(1,'Lead',[Note(section*3840+i*480,480,p)
                           for section,pattern in enumerate(patterns) for i,p in enumerate(pattern)])
    rhythm = Track(2,'Rhythm',[Note(section*3840+i*480,480,p)
                              for section in range(6) for i in range(8) for p in (36,43,48)])
    merged,_ = merge_lead_rhythm(lead,rhythm,'blend',[i*3840 for i in range(7)])
    def phrase(start):
        return [(n.tick-start,n.pitch) for n in merged.notes if start <= n.tick < start+3840]
    assert phrase(3840) == phrase(15360)
    assert {pitch for tick,pitch in phrase(3840)} == {60,62,64}
