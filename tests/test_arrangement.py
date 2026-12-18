import copy
import json
import math
import subprocess
import wave

import mido
import pytest

from chtabber.arrangement import resolve_profile, vocal_to_guitar, interpret_track
from chtabber.audio import ffmpeg_executable
from chtabber.audio_tail import trailing_silence_cut, reconcile_chart_tail
from chtabber.chart import map_notes
from chtabber.converter import convert
from chtabber.importers import load_song
from chtabber.model import Song, Track, Note
from chtabber.songsterr import SongsterrInfo, notation_song, sync_to_video, Video, fetch_tab
from chtabber.workflow import export_song
from chtabber.guitar import analyze_guitar
from test_online import sample_part, info_fixture


def test_vocal_phrases_keep_breathing_gaps_empty_and_long_gaps_follow_lead():
    song = Song('Voice', tracks=[Track(1, 'Lead', [Note(t, 240, 48) for t in range(0, 12000, 240)])],
                vocal_tracks=[Track(8, 'Lead Vocals', [Note(960, 480, 65), Note(1920, 480, 67), Note(7680, 480, 69)])])
    original = copy.deepcopy(song)
    result, count, phrases, name = vocal_to_guitar(song, song.tracks[0])
    assert count == 3 and phrases == 2 and name == 'Lead Vocals'
    pitches = {(n.tick, n.pitch) for n in result.notes}
    assert (1440, 48) not in pitches and (1680, 48) not in pitches  # Breath, not instrumental fill.
    assert (480, 48) in pitches and (3840, 48) in pitches and (8640, 48) in pitches
    assert {(960, 65), (1920, 67), (7680, 69)} <= pitches
    assert song == original


def test_vocal_pause_uses_actual_tempo_and_note_release():
    song = Song('Voice', tempos={0: 1000000}, vocal_tracks=[Track(2, 'Vocals', [Note(0, 480, 60), Note(1920, 480, 62)])])
    lead = Track(1, 'Lead', [Note(960, 960, 48)])
    combined, _, phrases, _ = vocal_to_guitar(song, lead)
    assert phrases == 2 and any(n.pitch == 48 for n in combined.notes)


def test_electronic_profile_preserves_pitches_but_drops_guitar_fret_assumptions():
    track = Track(1, 'Synth', [Note(0, 480, 60, open=True, string=2, fret=0, hopo=False)])
    synth = interpret_track(track, 'electronic')
    assert not synth.notes[0].open and synth.notes[0].pitch == 60 and synth.notes[0].string is None
    assert synth.notes[0].hopo is None and track.notes[0].open
    assert resolve_profile('auto', 'Electro / Hyperpop') == 'electronic'
    assert resolve_profile('auto', 'Pop punk') == 'guitar'
    assert resolve_profile('auto', 'Hip-hop') == 'pop'


def test_gyo_not_default_for_isolated_triad_and_tied_source_does_not_force_it():
    notes = [Note(0, 1920, p) for p in (48, 55, 60)] + [Note(480, 480, p) for p in (50, 57, 62)]
    mapped = map_notes(Track(1, 'Triads', notes))
    assert tuple(lane for tick, lane, _ in mapped if tick == 0) != (0, 2, 4)
    assert tuple(lane for tick, lane, _ in mapped if tick == 480) != (0, 2, 4)


def test_songsterr_legato_slide_applies_to_destination():
    part = sample_part()
    beats = part['measures'][0]['voices'][0]['beats']
    beats[0]['notes'][0]['slide'] = 'legato'
    beats[1]['notes'][0].pop('tie', None)
    beats[1]['notes'][0]['fret'] = 7
    song = notation_song(info_fixture(), [(0, part)])
    assert song.tracks[0].notes[1].hopo is True


def test_named_midi_vocals_are_separate_and_exported_as_guitar(tmp_path):
    midi = mido.MidiFile()
    for name, pitch in [('Lead', 48), ('Vocals', 65)]:
        midi.tracks.append(mido.MidiTrack([mido.MetaMessage('track_name', name=name),
                           mido.Message('note_on', note=pitch, velocity=90), mido.Message('note_off', note=pitch, time=480)]))
    path = tmp_path / 'vocal.mid'
    midi.save(path)
    song = load_song(path)
    assert len(song.tracks) == len(song.vocal_tracks) == 1
    result = convert(path, tmp_path / 'song.sng', song=song, silent=True, chart_vocals=True)
    assert any('1 melody notes' in warning for warning in result.warnings)


def test_missing_vocal_pitches_fail_before_download(tmp_path, monkeypatch):
    song = Song('No voice', tracks=[Track(1, 'Lead', [Note(0, 480, 60)])])
    def unexpected(*args):
        pytest.fail('Download should not happen with missing vocal notes')
    monkeypatch.setattr('chtabber.workflow.download_mp3', unexpected)
    with pytest.raises(ValueError, match='pitched vocal'):
        export_song('virtual.gp', tmp_path / 'song.sng', song=song, chart_vocals=True, youtube_url='https://youtu.be/abcdefghijk')


def test_vocal_sync_offsets_match_instrumental_tracks():
    song = notation_song(info_fixture(), [(0, sample_part())])
    song.vocal_tracks = [Track(8, 'Vocals', [Note(0, 480, 65)])]
    synced = sync_to_video(song, info_fixture().videos[0])
    assert synced.vocal_tracks[0].notes[0].tick == synced.tracks[0].notes[0].tick
    assert song.vocal_tracks[0].notes[0].tick == 0


def test_silence_trim_protects_end_and_keeps_source(tmp_path):
    source = tmp_path / 'tail.wav'
    with wave.open(str(source), 'wb') as w:
        w.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
        import array
        tone = array.array('h', [int(10000*math.sin(2*math.pi*440*i/8000)) for i in range(8000)])
        w.writeframes(tone.tobytes() + b'\x00\x00' * 8000 * 9)
    original = source.read_bytes()
    cut, removed = trailing_silence_cut(source)
    assert cut == pytest.approx(1.75, abs=.03) and removed > 8
    assert trailing_silence_cut(source, protected_end=8) is None
    song = Song('Tail', tracks=[Track(1, 'Lead', [Note(0, 480, 60)])], end_tick=10000)
    result = convert('virtual.mid', tmp_path / 'trim.sng', song=song, audio=source, trim_silence=True)
    assert source.read_bytes() == original
    assert int(result.metadata['song_length']) < 8000
    assert any('Trimmed' in warning for warning in result.warnings)
    chart = (result.chart_folder / 'notes.chart').read_text()
    assert 'MusicStream = "song.ogg"' in chart


def test_short_or_entirely_silent_end_not_trimmed(tmp_path):
    source = tmp_path / 'silent.wav'
    with wave.open(str(source), 'wb') as w:
        w.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
        w.writeframes(b'\x00\x00' * 8000 * 7)
    assert trailing_silence_cut(source) is None


def test_terminal_open_artifact_cannot_prevent_trimming_real_silence():
    track = Track(1, 'Lead', [Note(0, 480, 60), Note(4800, 19200, 40, open=True)])
    song = Song('Tail', tracks=[track], end_tick=24000, measure_ticks=list(range(0,24001,1920)))
    fixed, adapted, message = reconcile_chart_tail(song, track, cutoff_seconds=2)
    assert len(adapted.notes) == 1 and not adapted.notes[0].open
    assert fixed.end_tick == 1920
    assert 'Removed 1 unsupported terminal' in message
    assert len(track.notes) == 2


def test_large_audio_score_mismatch_does_not_erase_the_score():
    track = Track(1, 'Lead', [Note(i*480, 480, 60) for i in range(30)])
    song = Song('Mismatch', tracks=[track])
    _, adapted, message = reconcile_chart_tail(song, track, cutoff_seconds=2)
    assert adapted is track
    assert 'check the recording/tab version' in message


def test_short_hammer_turns_and_technical_gameplay_taps_are_distinct():
    pitches = [79, 80, 79, 75, 70, 68, 67, 68]
    frets = [16, 17, 16, 17, 16, 14, 13, 10]
    strings = [0, 0, 0, 1, 2, 2, 2, 1]
    track = Track(1, 'Lead', [Note(i*120, 120, p, hopo=i in (1,2), fret=f, string=s)
                             for i,(p,f,s) in enumerate(zip(pitches,frets,strings))])
    song = Song('Figure', tracks=[track])
    _, conservative = analyze_guitar(song, track)
    _, technical = analyze_guitar(song, track, profile='technical')
    assert not any(n.tap for n in conservative.notes)
    assert sum(n.tap for n in technical.notes) >= 6
    assert not any(n.tap for n in track.notes)


def test_slow_high_notes_do_not_automatically_turn_into_taps():
    track = Track(1, 'Melody', [Note(i*1920, 1920, pitch, fret=20+i, string=0) for i,pitch in enumerate([70,72,74,75]*3)])
    _, adapted = analyze_guitar(Song('Slow', tracks=[track]), track, profile='technical')
    assert not any(n.tap for n in adapted.notes)


def test_pitched_vocal_only_input_can_export_without_fake_instrumental_part(tmp_path):
    midi = mido.MidiFile()
    midi.tracks.append(mido.MidiTrack([mido.MetaMessage('track_name', name='Vocals'),
        mido.Message('note_on', note=65, velocity=90),mido.Message('note_off', note=65,time=480)]))
    path=tmp_path/'voice.mid'
    midi.save(path)
    song=load_song(path)
    result=export_song(path,tmp_path/'voice.sng',song=song,chart_vocals=True,track_id=0,silent=True)
    assert result.note_count == 1


def _audio_fixture(path):
    import numpy as np
    sr=22050
    samples=np.zeros(sr*4,dtype=np.float32)
    for index,pitch in enumerate([60,64,67,64,60,64,67,72]):
        start=round(index*.5*sr)
        t=np.arange(round(.42*sr))/sr
        frequency=440*2**((pitch-69)/12)
        tone=(np.sin(2*np.pi*frequency*t)+.3*np.sin(4*np.pi*frequency*t))*np.exp(-t*7)*.5
        samples[start:start+len(t)]=tone
    with wave.open(str(path),'wb') as stream:
        stream.setparams((1,2,sr,0,'NONE','not compressed'))
        stream.writeframes((samples*32767).astype('<i2').tobytes())
    return samples


def test_audio_beat_estimate_follows_signal_and_accepts_override():
    import numpy as np
    from chtabber.audio_chart import audio_features
    sr=22050
    samples=np.zeros(sr*12,dtype=np.float32)
    for start in np.arange(.1,12,.5):
        index=round(start*sr);t=np.arange(min(2205,len(samples)-index))/sr
        samples[index:index+len(t)]=np.sin(2*np.pi*440*t)*np.exp(-t*35)
    inferred=audio_features(samples)
    assert abs(inferred['bpm']-120)<1
    assert abs(inferred['phase']-.1)<.04
    assert audio_features(samples,142)['bpm']==142


def test_audio_arrangement_is_bounded_and_does_not_fill_silent_gaps():
    import numpy as np
    from chtabber.audio_chart import arrange_estimates
    raw=[{'startTimeSeconds':i*.025,'durationSeconds':.4,'pitchMidi':55+i%8,'amplitude':.75}
         for i in range(400)]
    raw.append({'startTimeSeconds':float('nan'),'durationSeconds':100,'pitchMidi':55,'amplitude':1})
    times=np.arange(0,10,.01);rms=np.ones_like(times);rms[(times>2)&(times<3)]=0
    features={'times':times,'rms':rms,'accents':[(i*.125,1.0) for i in range(80)]}
    arranged,accents=arrange_estimates(raw,features,10,'moderate')
    onsets=[t for t,chord in arranged]
    assert all(b-a>=.125-1e-7 for a,b in zip(onsets,onsets[1:]))
    assert max(sum(a<=b<a+4 for b in onsets) for a in onsets)<=26
    assert all(len(chord)<=2 for t,chord in arranged)
    assert not any(2.05<t<2.95 for t in onsets)


def test_real_local_audio_model_import_and_cache(tmp_path,monkeypatch):
    import hashlib
    from pathlib import Path
    from chtabber.audio_chart import transcribe_audio
    if not (Path('node_modules/@spotify/basic-pitch/model/model.json').is_file()):
        pytest.skip('Run npm install to install the local Basic Pitch model')
    path=tmp_path/'test.wav';_audio_fixture(path)
    original=hashlib.sha256(path.read_bytes()).hexdigest()
    cache=tmp_path/'cache'
    first=transcribe_audio(path,bpm=120,mode='moderate',cache_dir=cache)
    assert first.tracks[0].notes and first.source_info['transcription_model'].startswith('Spotify Basic Pitch')
    assert any(abs(n.pitch-60)<=1 for n in first.tracks[0].notes)
    monkeypatch.setattr('chtabber.audio_chart._model_notes',lambda *args:pytest.fail('Cached import repeated inference'))
    second=transcribe_audio(path,bpm=120,mode='melody',cache_dir=cache)
    assert second.source_info['audio_arrangement']=='melody'
    synth=transcribe_audio(path,bpm=120,mode='synth',cache_dir=cache)
    assert synth.source_info['audio_arrangement']=='synth'
    assert synth.source_info['arrangement_diagnostics']['drum_band_fillers']==0
    assert synth.tracks[0].notes
    assert hashlib.sha256(path.read_bytes()).hexdigest()==original


def test_m4a_audio_input_is_transcoded_even_without_start_padding(tmp_path):
    from test_conversion import read_sng
    wav=tmp_path/'fixture.wav';_audio_fixture(wav)
    m4a=tmp_path/'fixture.m4a'
    subprocess.run([ffmpeg_executable(),'-v','error','-i',str(wav),'-c:a','aac',str(m4a)],check=True)
    original=m4a.read_bytes()
    song=Song('Audio',tracks=[Track(1,'Synth',[Note(0,480,60)])],end_tick=3840,
              source_info={'kind':'Audio'})
    result=convert(m4a,tmp_path/'audio.sng',song=song,lead_in_seconds=0)
    meta,files=read_sng(result.package)
    assert files['song.ogg'].startswith(b'OggS') and 'song.m4a' not in files
    assert m4a.read_bytes()==original


def test_audio_import_rejects_silence_and_invalid_bpm_before_inference(tmp_path):
    from chtabber.audio_chart import transcribe_audio
    wav=tmp_path/'silent.wav'
    with wave.open(str(wav),'wb') as stream:
        stream.setparams((1,2,22050,0,'NONE','not compressed'));stream.writeframes(b'\x00\x00'*44100)
    with pytest.raises(ValueError,match='BPM'):
        transcribe_audio(wav,bpm=float('nan'))
    with pytest.raises(ValueError,match='silent'):
        transcribe_audio(wav)


def test_open_string_melody_and_mixed_voicings_keep_pitch_while_low_chugs_stay_open():
    source=Track(1,'Guitar',[Note(0,240,36,open=True,string=5,fret=0),
        Note(240,240,48,open=True,string=3,fret=0),Note(480,240,57,open=True,string=1,fret=0),
        Note(720,240,36,open=True,string=5,fret=0),Note(720,240,60,string=1,fret=3)])
    adapted=interpret_track(source,'guitar')
    assert [n.open for n in adapted.notes]==[True,False,False,False,False]
    mapped=map_notes(adapted)
    assert [lane for tick,lane,d in mapped if tick==0]==[7]
    assert len([lane for tick,lane,d in mapped if tick==720])==2
    assert source.notes[1].open and source.notes[3].open


@pytest.mark.parametrize('confidence,origin',[(3.0,'spectral_pitch'),(0.0,'rhythm_band')])
def test_moderate_audio_keeps_measured_accents_when_pitch_model_drops_out(confidence,origin):
    import numpy as np
    from chtabber.audio_chart import arrange_estimates
    times=np.arange(0,5,.01);rms=np.ones_like(times);rms[(times>=2)&(times<2.5)]=0
    accents=[(i*.25,1.0) for i in range(20)]
    features={'times':times,'rms':rms,'accents':accents,
        'tonal_pitch':np.full(len(times),64),'tonal_confidence':np.full(len(times),confidence),
        'tonal_strength':np.ones(len(times)),'band_flux':np.ones((3,len(times)))}
    raw=[{'startTimeSeconds':0,'durationSeconds':.2,'pitchMidi':60,'amplitude':.8}]
    diagnostic={}
    fuller,_=arrange_estimates(raw,features,5,'moderate',diagnostic)
    sparse,_=arrange_estimates(raw,features,5,'balanced')
    assert len(fuller)>len(sparse)*3
    assert all(time in {t for t,w in accents} for time,chord in fuller)
    assert any(3<=time<=4 for time,chord in fuller)
    assert not any(2.05<time<2.45 for time,chord in fuller)
    assert diagnostic['selected_attack_sources'][origin]>8


def test_audio_selection_keeps_two_clear_hits_instead_of_one_later_estimate():
    import numpy as np
    from chtabber.audio_chart import arrange_estimates
    raw=[{'startTimeSeconds':time,'durationSeconds':.08,'pitchMidi':60+i,'amplitude':amplitude}
         for i,(time,amplitude) in enumerate([(0,.4),(.13,.6),(.19,.95),(.26,.6)])]
    features={'times':np.arange(0,1,.01),'rms':np.ones(100),'accents':[]}
    notes,_=arrange_estimates(raw,features,1,'moderate')
    assert [time for time,chord in notes]==[0,.13,.26]


def test_audio_density_thinning_spreads_removals_instead_of_creating_burst_end_pauses():
    import numpy as np
    from chtabber.audio_chart import arrange_estimates
    raw=[{'startTimeSeconds':i*.125,'durationSeconds':.1,'pitchMidi':60,'amplitude':.6} for i in range(80)]
    features={'times':np.arange(0,10,.01),'rms':np.ones(1000),'accents':[]}
    notes,_=arrange_estimates(raw,features,10,'moderate')
    times=[time for time,chord in notes]
    assert max(b-a for a,b in zip(times,times[1:]))<=.375
    assert max(sum(start<=t<start+4 for t in times) for start in times)<=26



def test_synth_analysis_tracks_fast_pitch_changes_without_filling_silence():
    import numpy as np
    from chtabber.audio_synth import synth_features, synth_events
    sr=22050; times=np.arange(sr*8)/sr
    pitches=60+(np.floor(times/.125).astype(int)%5)*2
    wave=.3*np.sin(2*np.pi*np.cumsum(440*2**((pitches-69)/12))/sr)
    wave[(times>=3)&(times<4)]=0
    # Broadband clicks have no pitched note labels and cannot fill the rest.
    wave[::sr//8]+=.2
    features=synth_features(wave);diagnostic={}
    events=synth_events([],features,8,diagnostic)
    active=features['active'] & ~((features['times']>=2.95)&(features['times']<4.05))
    expected=60+(np.floor(features['times'][active]/.125).astype(int)%5)*2
    assert np.mean(features['path'][active]==expected)>.90
    assert len(events)>45 and not any(3.2<t<3.8 for t,c in events)
    assert min(b[0]-a[0] for a,b in zip(events,events[1:]))>=.055
    assert max(sum(t<=s<t+4 for s,c in events) for t,c in events)<=48
    assert diagnostic['drum_band_fillers']==0


def test_audio_repeat_tags_copy_colors_despite_jitter_but_preserve_pitch_variations():
    from chtabber.repeats import repeated_passages, reuse_fret_patterns
    notes=[];mapped=[]
    for occurrence in range(3):
        for step in range(8):
            tick=occurrence*4000+step*200+(step%2 if occurrence else 0)
            pitch=60+step%4+(1 if occurrence==2 and step==3 else 0)
            notes.append(Note(tick,100,pitch,audio_pattern=('phrase',occurrence,step)))
            mapped.append((tick,(step+occurrence)%5,0))
    track=Track(1,'Synth',notes)
    families=repeated_passages(track)
    assert any(len(group)==2 and len(group[0])==8 for group in families)
    assert not any(any(t>=8000 for occurrence in group for t in occurrence) for group in families)
    result=dict((t,l) for t,l,d in reuse_fret_patterns(track,mapped))
    assert [result[n.tick] for n in notes[:8]]==[result[n.tick] for n in notes[8:16]]
    assert [result[n.tick] for n in notes[16:]]==[(i+2)%5 for i in range(8)]


def test_synth_repeat_templates_require_harmonic_and_absolute_pitch_agreement():
    import numpy as np
    from chtabber.audio_synth import synth_events, reuse_audio_phrases
    times=np.arange(0,12.1,.01);pitches=np.arange(48,97)
    path=60+2*(np.floor(times/.125).astype(int)%4)
    path[times>=8]+=7
    scores=np.full((49,len(times)),.01)
    scores[path-48,np.arange(len(times))]=1
    onset=np.zeros_like(times);onset[::12]=1
    features={'times':times,'pitches':pitches,'path':path,'scores':scores,
        'active':np.ones(len(times),bool),'confidence':np.full(len(times),6.),
        'onset':onset,'onset_peaks':np.flatnonzero(onset)}
    events=synth_events([],features,12.1);diagnostic={}
    copied,tags=reuse_audio_phrases(events,features,120,0,diagnostic)
    assert diagnostic['audio_repeat_families']>=1 and tags
    assert all(time<8 for time in tags)
    assert min(b[0]-a[0] for a,b in zip(copied,copied[1:]))>=.0545
    assert [(t,c) for t,c in copied if t>=8]==[(t,c) for t,c in events if t>=8]



def _alignment_pattern(seed=42):
    import numpy as np
    rng=np.random.default_rng(seed)
    times=np.cumsum(rng.choice([.17,.23,.37,.41],size=240))
    pitches=rng.integers(48,83,len(times))
    return times,pitches,[(float(t),(int(p%12),)) for t,p in zip(times,pitches)]


@pytest.mark.parametrize('delay',[.43,-.16,0,11.8])
def test_pitch_alignment_recovers_offsets_with_independent_section_checks(delay):
    from chtabber.audio_alignment import estimate_offset
    times,pitches,reference=_alignment_pattern()
    raw=[{'startTimeSeconds':float(t+delay),'pitchMidi':int(p),'durationSeconds':.15,'amplitude':.8}
         for t,p in zip(times,pitches) if t+delay>=0]
    report=estimate_offset(reference,raw,float(times[-1]+max(0,delay)+3))
    assert report['search_seconds']==30
    assert report['status']==('aligned' if delay==0 else 'accepted')
    assert abs(report['offset_ms']-round(delay*1000))<=10
    assert report['section_agreement']==1 and not report['applied']


def test_pitch_alignment_refuses_drift_wrong_music_and_repeated_riff_aliases():
    from chtabber.audio_alignment import estimate_offset
    times,pitches,reference=_alignment_pattern()
    raw=[{'startTimeSeconds':float(t*1.012+.2),'pitchMidi':int(p),'durationSeconds':.15,'amplitude':.8}
         for t,p in zip(times,pitches)]
    assert estimate_offset(reference,raw,float(times[-1]+3))['status']=='uncertain'
    _,wrong,_=_alignment_pattern(123)
    for item,pitch in zip(raw,wrong):item['pitchMidi']=int(pitch)
    assert estimate_offset(reference,raw,float(times[-1]+3))['status']=='uncertain'
    reference=[(i*.5,(0,)) for i in range(160)]
    raw=[{'startTimeSeconds':i*.5+.2,'pitchMidi':60,'durationSeconds':.15,'amplitude':.8} for i in range(160)]
    assert estimate_offset(reference,raw,83)['status']=='uncertain'


def test_alignment_does_not_shift_mutable_input_or_apply_uncertain_proposals():
    from chtabber.audio_alignment import apply_alignment
    from chtabber.model import Lyric
    original=Song('Fixture',tracks=[Track(1,'Guitar',[Note(0,240,60)])],lyrics=[Lyric(480,'word',720)])
    changed,offset=apply_alignment(original,{'status':'accepted','offset_ms':200})
    assert offset==200 and changed.source_info['audio_alignment']['applied']
    assert original.lyrics[0].tick==480 and original.source_info=={}
    assert changed.lyrics[0].tick==480
    unchanged,offset=apply_alignment(original,{'status':'uncertain','offset_ms':900})
    assert offset==0 and unchanged.lyrics[0].tick==480


def test_real_neural_audio_alignment_uses_cached_estimates(tmp_path,monkeypatch):
    import numpy as np
    from chtabber.audio_alignment import align_recording
    sr=22050;rng=np.random.default_rng(82)
    starts=np.cumsum(rng.choice([.375,.5,.625],size=70));pitches=rng.integers(60,78,len(starts))
    source=Song('Alignment fixture',tracks=[Track(1,'Synth',[Note(round(t*960),200,int(p)) for t,p in zip(starts,pitches)])],
                end_tick=round((starts[-1]+1)*960))
    samples=np.zeros(round((starts[-1]+2)*sr))
    for start,pitch in zip(starts,pitches):
        t=np.arange(round(.24*sr))/sr
        envelope=np.minimum(t/.008,1)*np.minimum((.24-t)/.025,1)
        tone=.5*envelope*np.sin(2*np.pi*440*2**((pitch-69)/12)*t)
        index=round((start+.43)*sr);samples[index:index+len(tone)]+=tone
    path=tmp_path/'alignment.wav'
    with wave.open(str(path),'wb') as stream:
        stream.setparams((1,2,sr,0,'NONE','not compressed'));stream.writeframes((samples*32767).astype('<i2').tobytes())
    report=align_recording(source,path,cache_dir=tmp_path/'cache')
    assert report['status']=='accepted',report
    assert abs(report['offset_ms']-430)<=40
    monkeypatch.setattr('chtabber.audio_chart._model_notes',lambda *args:pytest.fail('Repeated inference on cached audio'))
    assert align_recording(source,path,cache_dir=tmp_path/'cache')['offset_ms']==report['offset_ms']



def _tempo_alignment_fixture(kind='position',wrong_pitch=False,repeating=False):
    import numpy as np
    rng=np.random.default_rng(842)
    if kind=='half':
        original={0:400000,19200:821918,38400:400000}
        corrected={0:400000,19200:800000,38400:400000};offset=.26
    elif kind=='clock':
        original={0:400000};corrected={0:401200};offset=.31
    else:
        original={0:400000,19200:500000}
        corrected={0:400000,23040:500000};offset=.37
    if kind=='unchanged':corrected=dict(original)
    ticks=np.arange(0,115200,240) if repeating else np.r_[0,np.cumsum(rng.choice([240,360,480],size=315))]
    ticks=ticks[ticks<115200]
    pcs=np.arange(len(ticks))%4 if repeating else rng.choice([0,2,3,5,7,9,10],size=len(ticks))
    bass=Track(2,'Bass',[Note(int(t),180,36+int(pc)) for t,pc in zip(ticks,pcs)],instrument=33)
    lead=Track(1,'Lead',[Note(int(t+120),160,60+int((pc+5)%12)) for t,pc in zip(ticks,pcs)],instrument=30)
    song=Song('Unknown fixture',tracks=[lead,bass],tempos=original,end_tick=115200)
    def recording_seconds(tick):
        seconds=0;positions=sorted(corrected)
        for i,start in enumerate(positions):
            if tick<=start:break
            end=positions[i+1] if i+1<len(positions) else tick
            seconds+=(min(tick,end)-start)*corrected[start]/480e6
        return seconds+offset
    raw=[];accents=[]
    for track in song.tracks:
        for note in track.notes:
            t=recording_seconds(note.tick)
            raw.append({'startTimeSeconds':t,'pitchMidi':note.pitch+(6 if wrong_pitch else 0),
                        'durationSeconds':.15,'amplitude':.9})
            accents.append((t,1.0))
    features={'duration':recording_seconds(song.end_tick)+2,'accents':accents}
    coarse={'peak_zscore':8,'offset_ms':round((offset-(.8 if kind=='position' else 0))*1000)}
    return song,raw,features,coarse,corrected,offset


@pytest.mark.parametrize('kind',['position','half','clock'])
def test_tempo_search_recovers_unseen_change_positions_rates_and_clock_drift(kind):
    from chtabber.tempo_alignment import refine_tempo_map
    from chtabber.audio_alignment import apply_alignment
    song,raw,features,coarse,expected,offset=_tempo_alignment_fixture(kind)
    report=refine_tempo_map(song,raw,features,coarse,[1])
    assert report['status']=='accepted',report
    assert abs(report['offset_ms']-round(offset*1000))<=15
    actual=dict(report['corrected_tempos'])
    assert list(actual)==list(expected)
    assert all(abs(actual[t]-v)<=110 for t,v in expected.items())
    adapted,delay=apply_alignment(song,report)
    assert adapted.tempos==actual and adapted.source_info['audio_alignment']['tempo_map_applied']
    assert adapted.tracks==song.tracks and song.tempos!=actual
    assert song.source_info=={}


@pytest.mark.parametrize('kind,wrong_pitch,repeating',[
    ('unchanged',False,False),('position',True,False),('position',False,True)])
def test_tempo_search_refuses_unchanged_wrong_pitch_and_repeated_riff_aliases(kind,wrong_pitch,repeating):
    from chtabber.tempo_alignment import refine_tempo_map
    from chtabber.audio_alignment import apply_alignment
    song,raw,features,coarse,expected,offset=_tempo_alignment_fixture(kind,wrong_pitch,repeating)
    report=refine_tempo_map(song,raw,features,coarse,[1])
    assert report['status']=='uncertain',report
    result,delay=apply_alignment(song,report)
    assert result.tempos==song.tempos and delay==0


def test_tempo_map_application_refuses_a_proposal_for_another_score():
    from chtabber.audio_alignment import apply_alignment
    song=Song('Source',tracks=[Track(1,'Lead',[Note(0,240,60)])],end_tick=1920)
    with pytest.raises(ValueError,match='does not match'):
        apply_alignment(song,{'status':'accepted','offset_ms':0,'original_tempos':[[0,400000]],'corrected_tempos':[[0,600000]]})
