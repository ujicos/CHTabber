import copy
import json
from pathlib import Path
import shutil
import subprocess
import wave

import pytest

from chtabber import audio
from chtabber.model import Note, Song, Track
from chtabber.merge import merge_lead_rhythm
from chtabber.songsterr import (SongsterrInfo, Video, fetch_info, fetch_tab, notation_song,
                                rank_videos, song_id_from_url, sync_to_video)
from chtabber.workflow import export_song


def sample_part(name="Lead Guitar", fret=3):
    return {"name": name, "tuning": [64, 59, 55, 50, 45, 40],
            "automations": {"tempo": [{"measure": 0, "position": 0, "bpm": 120},
                                        {"measure": 1, "position": 0.5, "bpm": 90}]},
            "measures": [
                {"signature": [4, 4], "marker": {"text": "Intro"}, "voices": [{"beats": [
                    {"duration": [1, 4], "notes": [{"string": 0, "fret": fret}]},
                    {"duration": [1, 4], "notes": [{"string": 0, "fret": fret, "tie": True}]},
                    {"duration": [1, 2], "rest": True, "notes": [{"rest": True}]}]}]},
                {"voices": [{"beats": [
                    {"duration": [1, 4], "notes": [{"string": 0, "fret": fret + 2}]},
                    {"duration": [3, 4], "notes": [{"rest": True}]}]}]},
            ]}


def info_fixture():
    return SongsterrInfo(42, 100, "Original Test Song", "Test Artist",
                         {"image": "test-image", "tracks": [{"name": "Lead"}, {"name": "Rhythm"}]},
                         [Video("abcdefghijk", "Recording", [1.25, 3.25, 7.25])])


@pytest.mark.parametrize("link", ["42", "https://www.songsterr.com/a/wsa/test-tab-s42",
                                      "https://www.songsterr.com/a/wsa/test-tab-s42t2?speed=100",
                                      "https://www.songsterr.com/a/wa/song?id=42",
                                      "songsterr.com/a/wsa/test-tab-s42?part=2"])
def test_songsterr_link_formats(link):
    assert song_id_from_url(link) == 42


@pytest.mark.parametrize("link", ["https://songsterr.com.evil.test/a/wsa/test-tab-s42",
                                      "https://example.com/a/wsa/test-tab-s42", "0", "https://songsterr.com/"])
def test_invalid_songsterr_links(link):
    with pytest.raises(ValueError):
        song_id_from_url(link)


def test_songsterr_metadata_and_direct_notes(monkeypatch):
    meta = {"songId": 42, "revisionId": 100, "title": "Song", "artist": "Artist", "image": "hash",
            "tracks": [{"name": "Lead", "instrumentId": 30}, {"name": "Drums", "instrumentId": 1024}],
            "videos": [{"videoId": "abcdefghijk", "status": "done", "feature": "alternative"}]}
    urls = []

    def client(url):
        urls.append(url)
        if "video-points" in url:
            return [{"videoId": "abcdefghijk", "status": "done", "points": [0, 2, 4]}]
        if "cloudfront.net" in url:
            return sample_part()
        return meta
    monkeypatch.setattr("chtabber.songsterr.get_json", client)
    info = fetch_info("42")
    assert info.artist == "Artist" and len(info.videos) == 1
    assert info.videos[0].points == [0, 2, 4]
    song = fetch_tab(info)
    assert len(song.tracks) == 1
    assert song.tracks[0].notes[0] == Note(0, 960, 67, hopo=False)
    assert song.tracks[0].notes[1] == Note(1920, 480, 69, hopo=False)
    assert song.tempos[2880] == round(60_000_000 / 90)
    assert song.measure_ticks == [0, 1920, 3840]
    assert len([u for u in urls if "cloudfront.net" in u]) == 1


def test_restricted_song_stops_at_metadata(monkeypatch):
    monkeypatch.setattr("chtabber.songsterr.get_json", lambda _: {"revisionId": 1, "title": "Song", "isRestricted": True})
    with pytest.raises(ValueError, match="restricted"):
        fetch_info("42")


def test_sync_measure_boundaries_and_preroll_do_not_mutate_source():
    info = info_fixture()
    song = notation_song(info, [(0, sample_part())])
    synced = sync_to_video(song, info.videos[0])
    assert song.measure_ticks == [0, 1920, 3840]
    assert synced.measure_ticks == [1200, 3120, 5040]
    assert synced.seconds_at(synced.tracks[0].notes[0].tick) == pytest.approx(1.25)
    assert [synced.seconds_at(t) for t in synced.measure_ticks] == pytest.approx([1.25, 3.25, 7.25])
    assert song.tracks[0].notes[0].tick == 0
    assert synced.tempos[3120] == 1_000_000


def test_start_only_sync_and_mismatch_validation():
    song = notation_song(info_fixture(), [(0, sample_part())])
    starts = Video("abcdefghijk", "Starts only", [1, 3])
    result = sync_to_video(song, starts)
    assert result.seconds_at(result.end_tick) == pytest.approx(5)
    assert any("last measure" in warning for warning in result.warnings)
    for points in [[1], [1, 1, 2], [1, float("nan"), 3], [-1, 2, 4]]:
        with pytest.raises(ValueError):
            sync_to_video(song, Video("abcdefghijk", "Invalid", points))
    mismatch = Video("01234567890", "Other", [0] * 8)
    assert rank_videos([mismatch, starts], song)[0] == starts


def test_merge_fills_silence_preserves_lead_and_trims_before_next_attack():
    lead = Track(1, "Lead", [Note(480, 480, 72), Note(1440, 480, 76)])
    rhythm = Track(2, "Rhythm", [Note(0, 960, 48), Note(480, 240, 50), Note(960, 960, 52),
                                  Note(1440, 480, 55), Note(1920, 480, 57)])
    before = copy.deepcopy(lead)
    merged, count = merge_lead_rhythm(lead, rhythm)
    assert lead == before
    assert count == 3
    assert merged.notes == [Note(0, 480, 48), Note(480, 480, 72), Note(960, 480, 52),
                             Note(1440, 480, 76), Note(1920, 480, 57)]
    with pytest.raises(ValueError, match="different"):
        merge_lead_rhythm(lead, lead)


@pytest.mark.parametrize("url", ["https://www.youtube.com/watch?v=abcdefghijk&list=PL123",
                                     "https://youtu.be/abcdefghijk?t=10", "https://youtube.com/shorts/abcdefghijk"])
def test_youtube_urls(url):
    assert audio.youtube_id(url) == "abcdefghijk"


def test_youtube_invalid_urls():
    for url in ["file:///secret", "https://youtube.com.evil.test/watch?v=abcdefghijk", "https://youtube.com/playlist?list=PL123"]:
        with pytest.raises(ValueError):
            audio.youtube_id(url)


def test_download_and_real_ffmpeg_conversion_with_mocked_transport(tmp_path, monkeypatch):
    import yt_dlp
    calls = []

    class Downloader:
        def __init__(self, options):
            self.options = options
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def extract_info(self, url, download):
            calls.append(url)
            path = Path(self.options["outtmpl"].replace("%(ext)s", "wav"))
            with wave.open(str(path), "wb") as stream:
                stream.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
                stream.writeframes(b"\x00\x00" * 8000)
            return {"id": "abcdefghijk", "duration": 1}
    monkeypatch.setattr(yt_dlp, "YoutubeDL", Downloader)
    path = audio.download_mp3("https://youtu.be/abcdefghijk", tmp_path)
    assert path.name == "abcdefghijk.mp3" and path.stat().st_size > 100
    assert audio.download_mp3("https://youtu.be/abcdefghijk", tmp_path) == path
    assert len(calls) == 1
    assert not list(tmp_path.glob("audio-*"))


def test_failed_download_does_not_leave_partial_mp3(tmp_path, monkeypatch):
    import yt_dlp

    class Broken:
        def __init__(self, _):
            pass
        def __enter__(self):
            raise RuntimeError("unavailable")
        def __exit__(self, *args):
            pass
    monkeypatch.setattr(yt_dlp, "YoutubeDL", Broken)
    with pytest.raises(ValueError, match="MP3 retrieval failed"):
        audio.download_mp3("https://youtu.be/abcdefghijk", tmp_path)
    assert not list(tmp_path.iterdir())


def test_online_workflow_packages_download_and_sync(tmp_path, monkeypatch):
    monkeypatch.setattr('chtabber.audio_alignment.align_recording',lambda *args,**kwargs:pytest.fail('Matching measure sync must not be overwritten'))
    info = info_fixture()
    song = notation_song(info, [(0, sample_part())])
    audio_file = tmp_path / "retrieved.mp3"
    audio_file.write_bytes(b"test transport payload")
    monkeypatch.setattr("chtabber.workflow.download_mp3", lambda *args: audio_file)
    result = export_song("songsterr-42.gp", tmp_path / "online.sng", song=song, info=info,
                         youtube_url=info.videos[0].url, lead_in_seconds=0)
    assert (result.chart_folder / "song.mp3").read_bytes() == audio_file.read_bytes()
    chart = (result.chart_folder / "notes.chart").read_text()
    assert "1200 = N" in chart and "3120 = B 60000" in chart
    assert any("per-measure" in w for w in result.warnings)


def test_invalid_merge_fails_before_download(tmp_path, monkeypatch):
    info = info_fixture()
    song = notation_song(info, [(0, sample_part())])
    monkeypatch.setattr("chtabber.workflow.download_mp3", lambda *args: pytest.fail("must not download"))
    with pytest.raises(ValueError, match="different"):
        export_song("local.gp", tmp_path / "invalid.sng", song=song, info=info,
                    youtube_url=info.videos[0].url, track_id=1, rhythm_track_id=1)


def test_link_selected_track_is_preserved_and_zero_frets_are_open(monkeypatch):
    meta = {"revisionId": 100, "title": "Song", "artist": "Artist", "image": "hash", "tracks": []}
    monkeypatch.setattr("chtabber.songsterr.get_json", lambda url: [] if "video-points" in url else meta)
    info = fetch_info("https://songsterr.com/a/wsa/example-tab-s42t1")
    assert info.preferred_track_id == 2
    song = notation_song(info, [(0, sample_part(fret=3)), (1, sample_part("Rhythm", fret=0))])
    assert song.preferred_track_id == 2
    assert song.tracks[1].notes[0].open
    assert not song.tracks[0].notes[0].open


def test_serialized_tempo_map_tracks_songsterr_anchors_without_drift():
    import re
    from chtabber.chart import map_notes, render_chart
    # Like the reported 158-bar tab: 4/4, ~180 BPM, editorial points rounded to
    # hundredths of a second, with only measure starts supplied.
    starts = [round(0.01 + i * 4 / 3, 2) for i in range(158)]
    song = Song("Timing test", "Artist", tracks=[Track(1, "Guitar", [Note(i * 1920, 480, 60) for i in range(158)])],
                measure_ticks=[i * 1920 for i in range(159)], end_tick=158 * 1920)
    synced = sync_to_video(song, Video("abcdefghijk", "Recording", starts))
    chart = render_chart(synced, map_notes(synced.tracks[0]), synced.title, synced.artist, "song.mp3")
    # Independently integrate the B events actually written to notes.chart,
    # rather than relying on Song.seconds_at to verify its own calculations.
    tempos = [(int(t), int(bpm)) for t, bpm in re.findall(r"(\d+) = B (\d+)", chart)]
    for tick, expected in zip(synced.measure_ticks, starts):
        seconds, previous, bpm = 0.0, 0, 120000
        for position, new_bpm in tempos:
            if position > tick:
                break
            seconds += (position - previous) / 480 * 60000 / bpm
            previous, bpm = position, new_bpm
        seconds += (tick - previous) / 480 * 60000 / bpm
        assert abs(seconds - expected) < 0.001



def test_unsynced_recording_is_identified_and_warns_without_mutating_source(tmp_path,monkeypatch):
    song=notation_song(info_fixture(),[(0,sample_part())]);original=copy.deepcopy(song)
    backing=tmp_path/'cached.mp3';backing.write_bytes(b'test transport payload')
    monkeypatch.setattr('chtabber.workflow.download_mp3',lambda *args:backing)
    result=export_song('songsterr-42',tmp_path/'no-sync.sng',song=song,
        info=SongsterrInfo(42,100,'Song','Artist',{},[Video('abcdefghijk','Recording')]),
        youtube_url='https://www.youtube.com/watch?v=abcdefghijk',lead_in_seconds=0)
    source=json.loads((result.chart_folder/'chtabber-source.json').read_text())['source']
    assert source['backing_video_id']=='abcdefghijk' and source['recording_sync']=='unavailable'
    assert any('starting offset and later tempo changes' in w for w in result.warnings)
    assert song.source_info==original.source_info and song.tempos==original.tempos



@pytest.mark.parametrize('external_lyrics',[False,True])
@pytest.mark.parametrize('delay',[430,-160])
def test_ai_alignment_applies_once_and_preserves_recording_relative_lyrics(tmp_path,monkeypatch,external_lyrics,delay):
    import re
    from chtabber.model import Lyric
    song=Song('Aligned',tracks=[Track(1,'Guitar',[Note(0,240,60),Note(960,240,64)])],
              lyrics=[] if external_lyrics else [Lyric(0,'word',240)],end_tick=1920)
    audio=tmp_path/'recording.wav'
    with wave.open(str(audio),'wb') as stream:
        stream.setparams((1,2,8000,0,'NONE','not compressed'));stream.writeframes(b'\x01\x00'*32000)
    monkeypatch.setattr('chtabber.audio_alignment.align_recording',lambda *args,**kwargs:
        {'status':'accepted','applied':False,'offset_ms':delay,'reason':'Independent fixture evidence'})
    options={}
    if external_lyrics:
        lrc=tmp_path/'words.lrc';lrc.write_text('[00:01.430]word');options['lyrics_file']=lrc
    result=export_song('fixture.gp',tmp_path/'aligned.sng',song=song,audio=audio,**options)
    assert result.metadata['delay']==str(delay)
    chart=(result.chart_folder/'notes.chart').read_text()
    assert 'Offset = 0' in chart and '2880 = N' in chart
    lyric_tick=int(re.search(r'(\d+) = E "lyric word"',chart)[1])
    # All relevant tempos are 120 BPM; compare the player's effective time.
    assert lyric_tick/960+delay/1000==pytest.approx(4.430 if external_lyrics else 3+delay/1000,abs=.002)
    source=json.loads((result.chart_folder/'chtabber-source.json').read_text())
    assert source['source']['audio_alignment']['applied']
    assert source['conversion']['chart_offset_ms']==delay
    assert song.source_info=={} and (not song.lyrics or song.lyrics[0].tick==0)


@pytest.mark.parametrize('mode',['uncertain','disabled','manual','audio_input'])
def test_ai_alignment_never_overrides_uncertain_or_explicit_timing(tmp_path,monkeypatch,mode):
    song=Song('Safe',tracks=[Track(1,'Guitar',[Note(0,240,60)])],end_tick=1920)
    backing=tmp_path/'audio.wav'
    with wave.open(str(backing),'wb') as stream:
        stream.setparams((1,2,8000,0,'NONE','not compressed'));stream.writeframes(b'\x01\x00'*8000)
    if mode=='audio_input':song.source_info['kind']='Audio'
    def check(*args,**kwargs):
        assert mode=='uncertain'
        return {'status':'uncertain','applied':False,'offset_ms':900,'reason':'Ambiguous matching sections'}
    monkeypatch.setattr('chtabber.audio_alignment.align_recording',check)
    result=export_song('fixture.gp',tmp_path/'safe.sng',song=song,audio=backing,
        auto_align=mode!='disabled',chart_offset_ms=-100 if mode=='manual' else 0)
    assert result.metadata['delay']==('-100' if mode=='manual' else '0')
    if mode=='uncertain':assert any('TIMING UNVERIFIED' in w for w in result.warnings)



def test_saved_timing_profile_requires_exact_score_and_recording(tmp_path):
    from chtabber.timing_profiles import save_timing_profile,load_timing_profile
    song=Song('Timing',tracks=[Track(1,'Guitar',[Note(0,240,60),Note(1920,240,64)])],
              tempos={0:400000,1920:461538},end_tick=3840)
    corrected=copy.deepcopy(song);corrected.tempos={0:400000,2400:461538}
    recording=tmp_path/'audio.wav';recording.write_bytes(b'first recording')
    path=save_timing_profile(song,corrected,recording,383,cache_dir=tmp_path/'cache')
    matched,delay=load_timing_profile(song,recording,cache_dir=tmp_path/'cache')
    assert matched.tempos==corrected.tempos and delay==383
    assert song.tempos=={0:400000,1920:461538} and song.source_info=={}
    matched.tracks[0].notes[0].pitch=99
    assert song.tracks[0].notes[0].pitch==60
    changed=copy.deepcopy(song);changed.tracks[0].notes[0].pitch=61
    assert load_timing_profile(changed,recording,cache_dir=tmp_path/'cache') is None
    recording.write_bytes(b'different recording')
    assert load_timing_profile(song,recording,cache_dir=tmp_path/'cache') is None
    recording.write_bytes(b'first recording')
    data=json.loads(path.read_text());data['tempos']=[[0,-1]];path.write_text(json.dumps(data))
    with pytest.raises(ValueError,match='tempo value'):load_timing_profile(song,recording,cache_dir=tmp_path/'cache')
    path.write_text('[1,2]')
    with pytest.raises(ValueError,match='Invalid saved'):load_timing_profile(song,recording,cache_dir=tmp_path/'cache')


def test_export_reuses_matching_recording_profile_without_neural_inference(tmp_path,monkeypatch):
    from chtabber.timing_profiles import save_timing_profile
    song=Song('Saved timing',tracks=[Track(1,'Guitar',[Note(0,240,60),Note(1920,240,64)])],
              tempos={0:400000,1920:461538},end_tick=3840)
    corrected=copy.deepcopy(song);corrected.tempos={0:400000,2400:461538}
    audio=tmp_path/'audio.wav'
    with wave.open(str(audio),'wb') as stream:
        stream.setparams((1,2,8000,0,'NONE','not compressed'));stream.writeframes(b'\x01\x00'*8000)
    monkeypatch.chdir(tmp_path)
    save_timing_profile(song,corrected,audio,383)
    monkeypatch.setattr('chtabber.audio_alignment.align_recording',lambda *args,**kwargs:pytest.fail('Matching saved map must be reused'))
    result=export_song('fixture.gp',tmp_path/'saved.sng',song=song,audio=audio,lead_in_seconds=0)
    assert result.metadata['delay']=='383'
    chart=(result.chart_folder/'notes.chart').read_text()
    assert '2400 = B 130000' in chart and '1920 = B' not in chart
    source=json.loads((result.chart_folder/'chtabber-source.json').read_text())['source']
    assert source['saved_timing_profile']['applied'] and source['recording_sync']=='local_signal_review'



@pytest.mark.parametrize('delay',[0,200])
def test_automatic_tempo_map_is_exported_and_cached_for_repeated_exports(tmp_path,monkeypatch,delay):
    song=Song('Automatic map',tracks=[Track(1,'Guitar',[Note(0,240,60),Note(2400,240,64)])],
              tempos={0:400000,480:500000},end_tick=3840)
    backing=tmp_path/'audio.wav'
    with wave.open(str(backing),'wb') as stream:
        stream.setparams((1,2,8000,0,'NONE','not compressed'));stream.writeframes(b'\x01\x00'*8000)
    monkeypatch.chdir(tmp_path)
    report={'status':'accepted','applied':False,'offset_ms':delay,'reason':'Verified independent fixture',
            'original_tempos':[[0,400000],[480,500000]],'corrected_tempos':[[0,400000],[1920,500000]]}
    monkeypatch.setattr('chtabber.audio_alignment.align_recording',lambda *args,**kwargs:copy.deepcopy(report))
    result=export_song('fixture.gp',tmp_path/'first.sng',song=song,audio=backing,lead_in_seconds=0)
    chart=(result.chart_folder/'notes.chart').read_text()
    assert '1920 = B 120000' in chart and '480 = B' not in chart
    assert result.metadata['delay']==str(delay)
    source=json.loads((result.chart_folder/'chtabber-source.json').read_text())['source']
    assert source['audio_alignment']['tempo_map_applied'] and source['audio_alignment']['applied']
    assert any('Automatic tempo-map correction applied' in w for w in result.warnings)
    monkeypatch.setattr('chtabber.audio_alignment.align_recording',lambda *args,**kwargs:pytest.fail('Accepted map must be cached'))
    repeated=export_song('fixture.gp',tmp_path/'second.sng',song=song,audio=backing,lead_in_seconds=0)
    assert repeated.metadata['delay']==str(delay)
    assert '1920 = B 120000' in (repeated.chart_folder/'notes.chart').read_text()
    assert song.tempos=={0:400000,480:500000} and song.source_info=={}



def test_explicit_songsterr_revision_is_loaded_instead_of_latest(monkeypatch):
    urls=[]
    def client(url):
        urls.append(url)
        if 'video-points' in url:return []
        if url.endswith('/42/99'):
            return {'songId':42,'revisionId':99,'title':'Pinned vocals','tracks':[{'isVocalTrack':True}]}
        return {'songId':42,'revisionId':100,'title':'Latest without vocals','tracks':[]}
    monkeypatch.setattr('chtabber.songsterr.get_json',client)
    info=fetch_info('https://www.songsterr.com/a/wsa/song-tab-s42/r99?open=editor')
    assert info.revision_id==99 and info.data['tracks'][0]['isVocalTrack']
    assert urls[0].endswith('/api/meta/42/99') and '/42/99/list' in urls[1]


def test_wrong_requested_revision_is_not_silently_imported(monkeypatch):
    monkeypatch.setattr('chtabber.songsterr.get_json',lambda url:{'revisionId':100,'title':'Wrong revision'})
    with pytest.raises(ValueError,match='requested revision'):
        fetch_info('https://www.songsterr.com/a/wsa/song-tab-s42/r99')


def test_all_vocal_parts_load_even_if_one_fails_and_without_lyrics(monkeypatch):
    info=info_fixture();info.data['tracks'] += [
        {'name':'Unavailable vocals','isVocalTrack':True},{'name':'Backing vocals','isVocalTrack':True}]
    def client(url):
        if url.endswith('/2.json'):raise ValueError('Temporary vocal transport failure')
        return sample_part('Backing vocals' if url.endswith('/3.json') else 'Guitar')
    monkeypatch.setattr('chtabber.songsterr.get_json',client)
    song=fetch_tab(info,include_lyrics=False)
    assert len(song.tracks)==2 and [(t.id,t.role,len(t.notes)) for t in song.vocal_tracks]==[(4,'vocal',2)]
    assert not song.lyrics
    assert any('Temporary vocal transport failure' in warning for warning in song.warnings)


def test_vocal_only_songsterr_score_can_be_imported_and_charted(tmp_path,monkeypatch):
    from chtabber.converter import convert
    info=info_fixture();info.data['tracks']=[{'name':'Vocals','isVocalTrack':True}]
    monkeypatch.setattr('chtabber.songsterr.get_json',lambda url:sample_part('Vocals'))
    song=fetch_tab(info)
    assert not song.tracks and len(song.vocal_tracks[0].notes)==2
    result=convert('songsterr-42',tmp_path/'vocals.sng',song=song,chart_vocals=True,silent=True)
    assert result.note_count>0 and any('Chart vocals to guitar' in warning for warning in result.warnings)



@pytest.mark.parametrize('vocal_as_main',[True,False])
@pytest.mark.parametrize('padding',[0,3])
def test_vocal_part_ids_can_be_selected_as_main_or_second_part(tmp_path,vocal_as_main,padding):
    from chtabber.audio_alignment import reference_attacks
    voice=Track(5,'Vocals',[Note(0,240,60,open=True,string=0,fret=0),Note(480,240,64)])
    song=Song('Voice selection',tracks=[Track(1,'Guitar',[Note(960,240,48)])],vocal_tracks=[voice],end_tick=1920)
    result=export_song('fixture.gp',tmp_path/'voice.sng',song=song,silent=True,lead_in_seconds=padding,
                       track_id=5 if vocal_as_main else 1,rhythm_track_id=None if vocal_as_main else 5,merge_mode='layer')
    chart=(result.chart_folder/'notes.chart').read_text()
    first=round(padding*960)
    assert f'{first} = N' in chart and f'{first+480} = N' in chart
    assert f'{first} = N 7' not in chart
    assert reference_attacks(song,[5])==[(0.0,(0,)),(.5,(4,))]
    assert voice.notes[0].open and voice.role=='instrument'



def test_preferred_vocal_id_zero_can_merge_an_instrument(tmp_path):
    song=Song('Zero voice',tracks=[Track(1,'Guitar',[Note(480,240,48)])],
              vocal_tracks=[Track(0,'Voice',[Note(0,240,60)])],preferred_track_id=0,end_tick=1920)
    result=export_song('fixture.gp',tmp_path/'zero.sng',song=song,silent=True,
                       rhythm_track_id=1,merge_mode='layer',lead_in_seconds=0)
    chart=(result.chart_folder/'notes.chart').read_text()
    assert '0 = N' in chart and '480 = N' in chart


@pytest.mark.parametrize('meta_extra,expected_token', [
    ({'dataToken': 'ta.abc.n0000000000.sig123'}, 'ta.abc.n0000000000.sig123'),
    ({'image': 'ta.abc.n0000000000.sig123.v5-0-8-hash'}, 'ta.abc.n0000000000.sig123'),
])
def test_video_points_request_sends_songsterr_data_token(monkeypatch, meta_extra, expected_token):
    meta = {'songId': 42, 'revisionId': 100, 'title': 'Song', 'artist': 'Artist',
            'videos': [{'videoId': 'abcdefghijk', 'status': 'done'}], **meta_extra}
    seen_headers = []

    def client(url, headers=None):
        if 'video-points' in url:
            seen_headers.append(headers)
            return [{'videoId': 'abcdefghijk', 'status': 'done', 'points': [0.5, 2.5, 4.5]}]
        return meta

    monkeypatch.setattr('chtabber.songsterr.get_json', client)
    info = fetch_info('42')
    assert seen_headers == [{'X-Sr-Token': expected_token}]
    assert not info.warnings
    assert len(info.videos) == 1 and info.videos[0].points == [0.5, 2.5, 4.5]


def test_video_points_null_response_handles_empty_vs_listed_videos(monkeypatch):
    def run(videos):
        meta = {'songId': 42, 'revisionId': 100, 'title': 'Song', 'artist': 'Artist',
                'dataToken': 'ta.abc.n0000000000.sig123', 'videos': videos}
        monkeypatch.setattr('chtabber.songsterr.get_json',
                            lambda url, headers=None: None if 'video-points' in url else meta)
        return fetch_info('42')

    no_videos = run([])
    assert not no_videos.warnings and not no_videos.videos
    with_videos = run([{'videoId': 'abcdefghijk', 'status': 'done'}])
    assert any('Unexpected video sync response' in w for w in with_videos.warnings)
    assert len(with_videos.videos) == 1 and not with_videos.videos[0].points
