"""Difficulty levels must be playable reductions, without altering Expert."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess

import pytest

from chtabber.converter import convert
from chtabber.chart import render_chart
from chtabber.difficulty import estimate_rating, generate_lower_difficulties
from chtabber.model import Song, Track, Note
from chtabber.workflow import export_song
from test_conversion import read_sng


def sample():
    song = Song("Original practice", tracks=[Track(1, "Lead", [
        Note(tick, 120, 60 + index % 8) for index, tick in enumerate(range(0, 15360, 120))])],
        measure_ticks=list(range(0, 15361, 1920)), end_tick=15360,
        tempos={0: 500000, 7680: 300000})
    notes = []
    for index, tick in enumerate(range(0, 15360, 120)):
        if index % 16 == 0:
            notes.append((tick, 7, 0))
        else:
            lanes = sorted({index % 5, (index + 2) % 5, (index + 4) % 5})
            notes.extend((tick, lane, 0) for lane in lanes)
    return song, notes


def test_nested_reductions_use_only_real_times_and_easier_chords():
    song, expert = sample()
    original = deepcopy(expert)
    levels = generate_lower_difficulties(song, expert)
    assert expert == original
    previous = expert
    for name, frets, max_chord, gap in [("Hard", 5, 2, .12), ("Medium", 4, 2, .25), ("Easy", 3, 1, .45)]:
        part = levels[name]
        ticks = sorted({tick for tick, _, _ in part})
        assert set(ticks) <= {tick for tick, _, _ in previous}
        assert 0 < len(part) < len(previous)
        assert all(lane == 7 or 0 <= lane < frets for _, lane, _ in part)
        assert all(sum(t == tick for t, _, _ in part) <= max_chord for tick in ticks)
        assert all(song.seconds_at(b) - song.seconds_at(a) >= gap - 1e-9 for a, b in zip(ticks, ticks[1:]))
        assert part[0][0] == expert[0][0] and part[0][1] == 7
        previous = part


def test_reductions_keep_sustain_release_gaps_and_final_hold():
    song = Song('Sustains', measure_ticks=[0, 1920, 3840])
    expert = [(0, 0, 3000), (960, 4, 3000), (1920, 2, 960)]
    for part in generate_lower_difficulties(song, expert).values():
        ticks = sorted({tick for tick, _, _ in part})
        following = dict(zip(ticks, ticks[1:]))
        for tick, _, duration in part:
            if duration and tick in following:
                assert tick + duration <= following[tick] - 120
        assert part[-1][2] == 960


def test_rating_increases_with_density_chords_and_actual_tempo():
    song = Song('Rating')
    sparse = [(i * 960, 0, 0) for i in range(64)]
    dense = [(i * 120, lane, 0) for i in range(512) for lane in (0, 2, 4)]
    assert estimate_rating(song, sparse).tier < estimate_rating(song, dense).tier
    slower = deepcopy(song)
    slower.tempos = {0: 1000000}
    assert estimate_rating(slower, dense).tier < estimate_rating(song, dense).tier
    # Leading silence has no effect on the measured instrument challenge.
    shifted = [(tick + 19200, lane, duration) for tick, lane, duration in dense]
    assert estimate_rating(song, dense) == estimate_rating(song, shifted)
    assert estimate_rating(song, []).tier == 0


def test_full_export_and_expert_only_keep_identical_expert(tmp_path):
    song, _ = sample()
    result = convert('virtual.mid', tmp_path / 'full.sng', song=song, silent=True, difficulty_rating=5)
    single = convert('virtual.mid', tmp_path / 'expert.sng', song=song, silent=True, generate_difficulties=False)
    metadata, files = read_sng(result.package)
    full = files['notes.chart'].decode()
    expert_only = (single.chart_folder / 'notes.chart').read_text()
    def expert_section(chart):
        return chart.replace('\r\n', '\n').split('[ExpertSingle]', 1)[1].split('}', 1)[0]
    assert expert_section(full) == expert_section(expert_only)
    assert metadata['diff_guitar'] == '5'
    assert 'diff_guitar = 5' in (result.chart_folder / 'song.ini').read_text()
    assert set(result.difficulty_counts) == {'Expert', 'Hard', 'Medium', 'Easy'}
    assert '[HardSingle]' not in expert_only
    assert all(f'[{name}Single]' in full for name in result.difficulty_counts)
    if shutil.which('node') and Path('node_modules/scan-chart').is_dir():
        script = "const fs=require('fs'),s=require('scan-chart');const p=s.parseChartFile(fs.readFileSync(0),'chart');process.stdout.write(JSON.stringify(p.trackData));"
        parsed = subprocess.run(['node', '-e', script], input=full, text=True, capture_output=True, check=True)
        tracks = json.loads(parsed.stdout)
        assert len(tracks) == 4
        assert len({track['difficulty'] for track in tracks}) == 4
        assert all(track['noteEventGroups'] for track in tracks)
        # Easy/Medium force strums rather than inheriting Expert tap/HOPO flags.
        for track in tracks:
            if track['difficulty'] in ('easy', 'medium'):
                assert all(note['flags'] == 1 for group in track['noteEventGroups'] for note in group)


@pytest.mark.parametrize('invalid', [-1, 7, 1.5, '4', True])
def test_invalid_rating_stops_before_network_or_output(tmp_path, monkeypatch, invalid):
    song, _ = sample()
    def unexpected(*args):
        pytest.fail('Network lookup happened before validating intensity')
    monkeypatch.setattr('chtabber.workflow.lookup_metadata', unexpected)
    with pytest.raises(ValueError, match='intensity'):
        export_song('virtual.mid', tmp_path / 'bad.sng', song=song, silent=True, auto_metadata=True, difficulty_rating=invalid)
    assert not (tmp_path / 'bad.sng').exists()


def test_cli_expert_only_manual_rating(tmp_path, monkeypatch):
    from chtabber.cli import main
    song, _ = sample()
    monkeypatch.setattr('chtabber.cli.load_song', lambda path: song)
    main(['convert', 'virtual.mid', '-o', str(tmp_path / 'cli.sng'), '--silent', '--no-metadata', '--no-lyrics',
          '--expert-only', '--difficulty-rating', '3', '--overwrite'])
    meta, files = read_sng(tmp_path / 'cli.sng')
    assert meta['diff_guitar'] == '3'
    assert b'[EasySingle]' not in files['notes.chart']


def test_hard_keeps_legato_only_when_origin_survives_and_converts_taps():
    from test_guitar_mapping import scan
    track = Track(1, 'Lead', [Note(0, 120, 60, hopo=False), Note(240, 120, 62, hopo=True),
                              Note(480, 120, 64, tap=True), Note(600, 120, 65, hopo=True),
                              Note(720, 120, 62, tap=True)])
    song = Song('Legato', tracks=[track])
    expert = [(0, 0, 0), (240, 1, 0), (480, 2, 0), (600, 3, 0), (720, 1, 0)]
    hard = [note for note in expert if note[0] != 600]
    rendered = render_chart(song, expert, song.title, song.artist, 'song.ogg', source_track=track,
                            lower_difficulties={'Hard': hard})
    # Scan the Hard section through the existing helper, using Expert's name.
    header = rendered.split('[ExpertSingle]', 1)[0]
    hard_body = rendered.split('[HardSingle]', 1)[1]
    parsed = scan(header + '[ExpertSingle]' + hard_body)
    assert [group[0]['flags'] for group in parsed] == [1, 2, 2, 1]
    assert track.notes[2].tap  # No mutation of Expert's authoring cues.
