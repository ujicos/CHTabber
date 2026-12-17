"""Original sample words exercise lyric timing without online dependencies."""
import json
from pathlib import Path
import shutil
import subprocess

import guitarpro as gp
import mido
import pytest

from chtabber.converter import convert
from chtabber.importers import load_song
from chtabber.lyrics import (parse_lrc, lrc_to_song, score_lyrics, fetch_synced_lyrics,
                             adjust_score_lyrics)
from chtabber.model import Lyric, Note, Song, Track
from chtabber.songsterr import fetch_tab, notation_song, sync_to_video
from chtabber.workflow import export_song
from test_conversion import gp_song, read_sng
from test_online import info_fixture, sample_part


def sample_song():
    return Song("Original Test Song", "Test Artist", tracks=[Track(1, "Lead Guitar", [
        Note(0, 480, 60), Note(960, 480, 64)])], end_tick=3840)


def test_seconds_inverse_at_tempo_boundaries():
    song = sample_song()
    song.tempos = {0: 500000, 960: 1000000, 2880: 400000}
    for tick in [0, 250, 959, 960, 961, 2880, 3000, 9000]:
        assert song.tick_at_seconds(song.seconds_at(tick)) == tick


def test_lrc_multistamps_offset_and_empty_clear():
    assert parse_lrc('[offset:100]\n[00:01.25][01:02.5]Bright blue\n[00:03.00]\n') == [
        (1.35, "Bright blue"), (3.1, ""), (62.6, "Bright blue")]
    assert parse_lrc('[00:01.0]<word> "blue"')[0][1] == "word 'blue'"
    for text in ['Plain sample words', '[00:60.0]Words', '[999:00]Words', '[00:01.0]']:
        with pytest.raises(ValueError):
            parse_lrc(text)


def test_lrc_export_padding_offset_and_independent_readers(tmp_path):
    song = sample_song()
    path = tmp_path / "sample.lrc"
    path.write_text('[00:01.00]Bright blue lights\n[00:02.00]Drift away\n[00:03.00]', encoding="utf-8")
    result = convert("virtual.mid", tmp_path / "lyrics.sng", song=song, silent=True,
                     lyrics_file=path, chart_offset_ms=-100, lyric_offset_ms=250)
    metadata, files = read_sng(result.package)
    chart = files['notes.chart'].decode()
    # Audio time 1 + lyric adjustment .25 + lead-in 3; chart delay -.1
    assert '4176 = E "lyric Bright blue lights"' in chart
    assert '5136 = E "lyric Drift away"' in chart
    assert '6096 = E "phrase_end"' in chart
    assert chart.count('E "phrase_start"') == chart.count('E "phrase_end"') == 2
    assert metadata['lyrics'] == 'True' and metadata['delay'] == '-100'
    assert (result.chart_folder / 'notes.chart').read_bytes() == files['notes.chart']
    assert not song.lyrics  # No mutation of the GUI's original source.
    if shutil.which('node') and Path('node_modules/scan-chart').is_dir():
        script = "const fs=require('fs'),s=require('scan-chart');const b=Buffer.from(fs.readFileSync(0,'utf8'));process.stdout.write(JSON.stringify(s.parseChartFile(b,'chart',{}).hasLyrics));"
        parsed = subprocess.run(['node', '-e', script], input=chart, text=True, capture_output=True, check=True)
        assert json.loads(parsed.stdout) is True


def test_score_lyric_rest_skipping_and_video_timing():
    part = sample_part()
    # This test needs three vocal attacks; the shared guitar fixture's second
    # beat is normally a tie and must not consume a new syllable.
    part['measures'][0]['voices'][0]['beats'][1]['notes'][0].pop('tie')
    part['newLyrics'] = [{'offset': 1, 'text': 'Bright blue lights'}, {'offset': 1, 'text': 'Ignored verse'}]
    song = notation_song(info_fixture(), [(0, part)])
    song.lyrics = score_lyrics(part, song.measure_ticks)
    assert [(item.tick, item.text) for item in song.lyrics] == [(0, 'Bright'), (480, 'blue'), (1920, 'lights')]
    synced = sync_to_video(song, info_fixture().videos[0])
    assert [synced.seconds_at(item.tick) for item in synced.lyrics] == pytest.approx([1.25, 1.75, 3.25])
    adjusted = adjust_score_lyrics(synced, -100, 250)
    assert [adjusted.seconds_at(item.tick) - .1 for item in adjusted.lyrics] == pytest.approx([1.5, 2, 3.5], abs=.001)
    assert song.lyrics[0].tick == 0


def test_tied_vocal_notes_extend_a_syllable_without_shifting_later_words():
    part=sample_part()
    part['newLyrics']=[{'offset':1,'text':'Bright lights'}]
    song=notation_song(info_fixture(),[(0,part)])
    lyrics=score_lyrics(part,song.measure_ticks)
    assert [(item.tick,item.text) for item in lyrics]==[(0,'Bright'),(1920,'lights')]
    assert lyrics[0].end_tick==960


def test_songsterr_imports_vocal_lyrics_separately(monkeypatch):
    info = info_fixture()
    info.data['tracks'].append({'name': 'Vocals', 'isVocalTrack': True})
    part = sample_part()
    part['newLyrics'] = [{'offset': 2, 'text': 'Bright'}]
    monkeypatch.setattr('chtabber.songsterr.get_json', lambda url: part)
    song = fetch_tab(info)
    assert len(song.tracks) == 2
    assert [(item.tick, item.text) for item in song.lyrics] == [(1920, 'Bright')]
    assert not fetch_tab(info, include_lyrics=False).lyrics


def test_gp5_and_modern_gp_preserve_lyric_beats(tmp_path):
    score = gp_song()
    score.lyrics.trackChoice = 1
    score.lyrics.lines[0].lyrics = 'Bright blue lights today'
    source = tmp_path / 'lyrics.gp5'
    gp.write(score, str(source), version=(5, 1, 0))
    song = load_song(source)
    assert [(item.tick, item.text) for item in song.lyrics] == [
        (0, 'Bright'), (480, 'blue'), (960, 'lights'), (1440, 'today')]
    modern = tmp_path / 'lyrics.gp'
    script = "const fs=require('fs'),a=require('@coderline/alphatab');const s=a.importer.ScoreLoader.loadScoreFromBytes(new Uint8Array(fs.readFileSync(process.argv[1])));fs.writeFileSync(process.argv[2],new a.exporter.Gp7Exporter().export(s));"
    subprocess.run(['node', '-e', script, str(source), str(modern)], check=True, capture_output=True)
    assert load_song(modern).lyrics == song.lyrics


def test_midi_embedded_lyrics_use_ppq_and_phrase_breaks(tmp_path):
    midi = mido.MidiFile(ticks_per_beat=960)
    midi.tracks.append(mido.MidiTrack([
        mido.Message('note_on', note=60, velocity=90),
        mido.Message('note_off', note=60, time=3840)]))
    midi.tracks.append(mido.MidiTrack([
        mido.MetaMessage('lyrics', text='Bright', time=960),
        mido.MetaMessage('lyrics', text='blue', time=480),
        mido.MetaMessage('lyrics', text='/Lights', time=480)]))
    path = tmp_path / 'words.midi'
    midi.save(path)
    song = load_song(path)
    assert [(item.tick, item.text) for item in song.lyrics] == [(480, 'Bright'), (720, 'blue'), (960, 'Lights')]
    assert [item.phrase_start for item in song.lyrics] == [True, False, True]


def test_catalog_only_matches_timed_recording(monkeypatch):
    base = dict(id=1, artistName='Test Artist', trackName='Original Test Song', albumName='Sample', duration=200,
                syncedLyrics='[00:01.0]Bright blue')
    monkeypatch.setattr('chtabber.lyrics._request', lambda url: [dict(base, artistName='Other'),
                         dict(base, duration=210), base])
    lines, source = fetch_synced_lyrics('Test Artist', 'Original Test Song', duration=200)
    assert lines == [(1.0, 'Bright blue')] and source == 'LRCLIB record 1'
    monkeypatch.setattr('chtabber.lyrics._request', lambda url: [dict(base, syncedLyrics=None, plainLyrics='Bright blue')])
    with pytest.raises(ValueError, match='No matching timed lyrics'):
        fetch_synced_lyrics('Test Artist', 'Original Test Song')


def test_workflow_lookup_precedence_and_disable(tmp_path, monkeypatch):
    calls = []
    def lookup(*args):
        calls.append(args)
        return [(1.0, 'Bright blue')], 'Test timed provider'
    monkeypatch.setattr('chtabber.workflow.fetch_synced_lyrics', lookup)
    result = export_song('virtual.mid', tmp_path / 'lookup.sng', song=sample_song(), silent=True,
                         auto_lyrics=True, chart_offset_ms=-100, lead_in_seconds=0)
    assert '1056 = E "lyric Bright blue"' in (result.chart_folder / 'notes.chart').read_text()
    assert len(calls) == 1
    song = sample_song()
    song.lyrics = [Lyric(480, 'Score sample', 960)]
    export_song('virtual.mid', tmp_path / 'score.sng', song=song, silent=True, auto_lyrics=True)
    result = export_song('virtual.mid', tmp_path / 'off.sng', song=song, silent=True, auto_lyrics=True, lyrics_enabled=False)
    assert 'lyrics' not in result.metadata
    assert 'lyric ' not in (result.chart_folder / 'notes.chart').read_text()
    assert len(calls) == 1


def test_cli_local_lrc(tmp_path, monkeypatch):
    from chtabber.cli import main
    from chtabber import __version__
    monkeypatch.setattr('chtabber.cli.load_song', lambda path: sample_song())
    path = tmp_path / 'sample.lrc'
    path.write_text('[00:01.00]Bright blue', encoding='utf-8')
    output = tmp_path / 'cli.sng'
    main(['convert', 'virtual.mid', '-o', str(output), '--silent', '--no-metadata',
          '--lyrics-file', str(path), '--lyric-offset-ms', '250', '--lead-in-seconds', '0', '--author', 'CLI Tester', '--overwrite'])
    assert '1200 = E "lyric Bright blue"' in output.with_suffix('').joinpath('notes.chart').read_text()
    assert f"charter = CLI Tester (CHTabber v{__version__})" in output.with_suffix('').joinpath('song.ini').read_text()


def test_unavailable_catalog_is_nonfatal_and_local_lrc_takes_priority(tmp_path, monkeypatch):
    def unavailable(*args):
        raise ValueError('Test provider unavailable')
    monkeypatch.setattr('chtabber.workflow.fetch_synced_lyrics', unavailable)
    result = export_song('virtual.mid', tmp_path / 'offline.sng', song=sample_song(), silent=True, auto_lyrics=True)
    assert result.package.is_file() and any('Test provider unavailable' in warning for warning in result.warnings)
    assert any('No timed lyrics were embedded' in warning for warning in result.warnings)
    song = sample_song()
    song.lyrics = [Lyric(480, 'Score sample', 960)]
    path = tmp_path / 'override.lrc'
    path.write_text('[00:01.0]Local sample', encoding='utf-8')
    result = export_song('virtual.mid', tmp_path / 'local.sng', song=song, silent=True,
                         auto_lyrics=True, lyrics_file=path)
    chart = (result.chart_folder / 'notes.chart').read_text()
    assert 'lyric Local sample' in chart and 'lyric Score sample' not in chart
    assert not any('provider unavailable' in warning for warning in result.warnings)
