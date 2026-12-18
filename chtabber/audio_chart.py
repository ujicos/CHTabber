"""Experimental local audio transcription and bounded five-fret arrangement.

Basic Pitch estimates pitched events. Signal analysis estimates beats/accents.
The resulting electronic arrangement is not an instrument-separated guitar tab.
"""
from collections import deque
from bisect import bisect_right
import hashlib
import json
import math
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading

from .audio import ffmpeg_executable
from .model import Note, Song, Track, RESOLUTION

AUDIO_INPUTS = {'.m4a','.mp3','.wav','.ogg','.opus','.flac'}
MODES = {'melody','balanced','moderate','synth'}
SAMPLE_RATE = 22050
MAX_SECONDS = 1200


def decode_audio(path):
    import numpy as np
    try:
        result = subprocess.run([ffmpeg_executable(),'-v','error','-nostdin','-i',str(path),
            '-t',str(MAX_SECONDS+1),'-vn','-ar',str(SAMPLE_RATE),'-ac','1','-f','f32le','-'],
            capture_output=True,timeout=180,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    except (OSError,subprocess.TimeoutExpired) as exc:
        raise ValueError(f'Could not decode audio: {exc}') from exc
    if result.returncode:
        raise ValueError('Could not decode audio: '+result.stderr.decode(errors='replace')[:250])
    samples = np.frombuffer(result.stdout,dtype='<f4').copy()
    if len(samples)<SAMPLE_RATE or len(samples)>MAX_SECONDS*SAMPLE_RATE:
        raise ValueError('Audio-only imports must be between one second and twenty minutes.')
    if not np.all(np.isfinite(samples)) or np.max(np.abs(samples))<1e-5:
        raise ValueError('The audio is silent or contains invalid samples.')
    return samples


def _model_notes(samples, cache, progress):
    node = shutil.which('node')
    if not node:
        raise ValueError('Audio transcription needs Node.js and Spotify Basic Pitch. Run Setup CHTabber.cmd.')
    with tempfile.TemporaryDirectory(prefix='transcribe-',dir=cache.parent) as temporary:
        pcm,output = Path(temporary)/'audio.pcm',Path(temporary)/'notes.json'
        samples.astype('<f4').tofile(pcm)
        process = subprocess.Popen([node,str(Path(__file__).with_name('audio_transcribe.cjs')),str(pcm),str(output)],
            stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace',
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        timer = threading.Timer(1800,process.kill)
        timer.start()
        messages = deque(maxlen=8)
        try:
            for line in process.stdout:
                try:
                    item = json.loads(line)
                    if progress and 'progress' in item:
                        progress(f"Transcribing audio locally with Basic Pitch… {item['progress']}%")
                except (ValueError,TypeError):
                    messages.append(line.strip())
            process.wait()
            if process.returncode or not output.is_file():
                raise ValueError('Local audio transcription failed. Run Setup CHTabber.cmd. '+ ' '.join(messages)[-600:])
            data = json.loads(output.read_text(encoding='utf-8'))
            if not isinstance(data.get('notes'),list):
                raise ValueError('Unexpected local transcription output.')
            # Publish only a complete result. The cache contains model estimates,
            # not an audio upload or a replacement for the original recording.
            output.replace(cache)
            return data
        finally:
            timer.cancel()
            if process.poll() is None:
                process.kill()
                process.wait()
            process.stdout.close()


def audio_features(samples, bpm=None):
    import numpy as np
    from scipy import signal,ndimage
    hop = 220
    bands = [(40,220,.30),(220,2400,.50),(2400,10000,.20)]
    pitches=np.arange(36,89)
    harmonics=np.arange(1,6)
    bins=np.rint((440*2**((pitches[:,None]-69)/12))*harmonics[None,:]/(SAMPLE_RATE/2048)).astype(int)
    weights=1/np.sqrt(harmonics)
    # Analyze overlapping blocks, retaining only their central frames. Long
    # recordings must not allocate a full-song complex spectrogram in RAM.
    chunks=[]
    for first in range(0,len(samples),1500*hop):
        start=max(0,first-12*hop);finish=min(len(samples),first+1512*hop)
        frequencies,times,spectrum=signal.stft(samples[start:finish],fs=SAMPLE_RATE,nperseg=2048,
            noverlap=2048-hop,boundary='zeros',padded=False)
        times=times+start/SAMPLE_RATE
        magnitude=np.abs(spectrum)
        logged=np.log1p(magnitude*300)
        change=np.maximum(0,np.diff(logged,axis=1,prepend=logged[:,:1]))
        band_flux=np.stack([np.mean(change[(frequencies>=low)&(frequencies<high)],axis=0) for low,high,weight in bands])
        envelope=sum(weight*band_flux[i] for i,(low,high,weight) in enumerate(bands))
        rms=np.sqrt(np.mean(magnitude*magnitude,axis=0))
        # Harmonic contrast can recover a tonal contour where the neural model
        # misses distorted synths. Broadband percussion has little reliable
        # contrast; it receives an explicit rhythm label instead of a claim of
        # transcribed pitch.
        contrast=np.maximum(0,logged[bins]-(logged[np.maximum(0,bins-2)]+logged[np.minimum(len(frequencies)-1,bins+2)])/2)
        salience=np.sum(contrast*weights[None,:,None],axis=1)
        best=np.argmax(salience,axis=0)
        tonal_pitch=pitches[best]
        tonal_strength=np.max(salience,axis=0)
        tonal_confidence=tonal_strength/(np.median(salience,axis=0)+.05)
        retain=(times>=first/SAMPLE_RATE-1e-8)&(times<min(first+1500*hop,len(samples))/SAMPLE_RATE-1e-8)
        chunks.append((times[retain],envelope[retain],rms[retain],tonal_pitch[retain],
                       tonal_strength[retain],tonal_confidence[retain],band_flux[:,retain]))
    times=np.concatenate([part[0] for part in chunks])
    flux=np.concatenate([part[1] for part in chunks])
    rms=np.concatenate([part[2] for part in chunks])
    tonal_pitch=ndimage.median_filter(np.concatenate([part[3] for part in chunks]),size=7)
    tonal_strength=np.concatenate([part[4] for part in chunks])
    tonal_confidence=np.concatenate([part[5] for part in chunks])
    band_flux=np.concatenate([part[6] for part in chunks],axis=1)
    band_flux=band_flux/np.maximum(np.percentile(band_flux,90,axis=1)[:,None],.01)
    flux = ndimage.gaussian_filter1d(flux,0.7)
    rate = SAMPLE_RATE/hop
    if bpm is None:
        centered = np.maximum(flux-np.median(flux),0)
        correlation = signal.correlate(centered,centered,mode='full',method='fft')[len(centered)-1:]
        candidates = np.arange(75,181,.1)
        lags = rate*60/candidates
        scores = sum(weight*np.interp(lags*multiple,np.arange(len(correlation)),correlation)
                     for multiple,weight in [(1,1),(2,.5),(3,.25)])
        # Weakly resolve half/double-time ambiguity toward a playable beat grid.
        scores *= np.exp(-.08*(np.log2(candidates/125))**2)
        bpm = float(candidates[np.argmax(scores)])
    if not isinstance(bpm,(float,int)) or not math.isfinite(bpm) or not 40<=bpm<=240:
        raise ValueError('Audio BPM must be between 40 and 240.')
    period = 60/bpm
    phases = np.linspace(0,period,96,endpoint=False)
    phase = float(max(phases,key=lambda p:np.mean(np.interp(np.arange(p,times[-1],period),times,flux))))
    local = ndimage.median_filter(flux,size=101)
    peaks,_ = signal.find_peaks(flux,height=local+max(.01,float(np.percentile(flux,75))*.15),
                               prominence=max(.008,float(np.percentile(flux,85))*.12),distance=9)
    accents = [(max(0,float(times[i])-.012),float(flux[i])) for i in peaks
               if rms[i] > max(1e-5,float(np.max(rms))*.015)]
    return {'bpm':bpm,'phase':phase,'accents':accents,'times':times,'rms':rms,
            'tonal_pitch':tonal_pitch,'tonal_strength':tonal_strength,
            'tonal_confidence':tonal_confidence,'band_flux':band_flux}


def arrange_estimates(raw, features, duration, mode='balanced', diagnostics=None):
    """Thin estimates to bounded attacks; no fabricated notes in silent gaps."""
    import numpy as np
    if mode not in {'melody','balanced','moderate'}:
        raise ValueError('Use transcribe_audio for synth mode; this arranger supports melody, balanced, or moderate.')
    estimates=[]
    for item in raw:
        try:
            start,length,pitch,amplitude = (float(item[k]) for k in
                ('startTimeSeconds','durationSeconds','pitchMidi','amplitude'))
        except (TypeError,ValueError,KeyError):
            continue
        if not all(math.isfinite(v) for v in (start,length,pitch,amplitude)):
            continue
        if 0<=start<duration and length>=.065 and 36<=pitch<=88 and amplitude>=.24:
            estimates.append((start,min(length,4,duration-start),round(pitch),amplitude))
    if not estimates:
        raise ValueError('No confident pitched notes were detected. Try a clearer instrumental/stem or provide MIDI/tab notation.')
    estimates.sort()
    accents = features['accents']
    accent_times = np.array([t for t,weight in accents])
    strength = dict(accents)
    candidate_times = {round(t,4) for t,d,p,a in estimates}
    if mode!='melody' and accents:
        cutoff = float(np.percentile([w for t,w in accents],0 if mode=='moderate' else 60))
        candidate_times.update(round(t,4) for t,w in accents if w>=cutoff)
    candidates=[]
    for time in sorted(candidate_times):
        nearest = float(accent_times[np.argmin(np.abs(accent_times-time))]) if len(accent_times) else time
        if abs(nearest-time)<=.045:
            time=nearest
        # A bass/drum-only hit can borrow the nearby melodic context as an
        # explicit rhythmic accent, but never populate long unpitched gaps.
        active = [n for n in estimates if n[0]-.045<=time<=n[0]+n[1]-.015]
        rhythmic = False
        origin='model'
        if not active and mode!='melody':
            active = [n for n in estimates if abs(n[0]-time)<.30]
            rhythmic=True
            origin='nearby_context'
        if not active and mode=='moderate' and abs(nearest-time)<=.001 and 'tonal_pitch' in features:
            probe=min(len(features['times'])-1,int(np.searchsorted(features['times'],time+.035)))
            if features['tonal_confidence'][probe]>=1.6 and features['tonal_strength'][probe]>=.15:
                pitch=int(features['tonal_pitch'][probe])
                origin='spectral_pitch'
            else:
                band=int(np.argmax(features['band_flux'][:,probe]))
                pitch=(43,60,69)[band]
                origin='rhythm_band'
            active=[(time,.08,pitch,.30)]
            rhythmic=True
        if not active:
            continue
        energy = float(np.interp(time,features['times'],features['rms']))
        if energy < max(1e-5,float(np.max(features['rms']))*.018):
            continue
        active.sort(key=lambda n:(n[3]*(1.15 if 55<=n[2]<=84 else .85)
                                 *(1.5 if abs(n[0]-time)<=.055 else 1),n[2]),reverse=True)
        main=active[0]
        chord=[main]
        if mode!='melody' and not rhythmic:
            second=next((n for n in active[1:] if n[2]%12!=main[2]%12
                and 3<=abs(n[2]-main[2])<=14 and n[3]>=main[3]*.80
                and abs(n[0]-main[0])<=.045 and n[1]>=.12),None)
            if second:
                chord.append(second)
        weight = main[3]+strength.get(nearest,0)*.4
        candidates.append((time,weight,chord,rhythmic,origin))
    # Pick a complete compatible sequence. Greedily replacing the most recent
    # attack could discard two clear neighboring hits in favor of one slightly
    # stronger model estimate, making busy music much too sparse.
    minimum = {'melody':.17,'balanced':.15,'moderate':.125}[mode]
    candidates.sort(key=lambda item:item[0])
    times=[item[0] for item in candidates]
    previous=[];best=[0.0];chosen=[]
    for index,item in enumerate(candidates):
        compatible=bisect_right(times,item[0]-minimum+1e-8,hi=index)-1
        previous.append(compatible)
        include=best[compatible+1]+1+min(1.0,item[1])
        if include>best[-1]+1e-9:
            best.append(include);chosen.append(True)
        else:
            best.append(best[-1]);chosen.append(False)
    selected=[];index=len(candidates)-1
    while index>=0:
        if chosen[index]:
            selected.append(candidates[index]);index=previous[index]
        else:
            index-=1
    selected.reverse()
    # Thin crowded passages throughout their window instead of dropping the
    # end of a burst into a manufactured pause. Preserve confident, isolated
    # attacks; remove the weakest crowded attack first.
    limit={'melody':18,'balanced':22,'moderate':26}[mode]
    index=0
    while index<len(selected):
        finish=index
        while finish+1<len(selected) and selected[finish+1][0]-selected[index][0]<4:
            finish+=1
        if finish-index+1>limit:
            choices=range(max(1,index),min(finish+1,len(selected)-1))
            victim=min(choices,key=lambda i:selected[i][1]*(selected[i+1][0]-selected[i-1][0]))
            selected.pop(victim)
            index=max(0,index-1)
        else:
            index+=1
    result=[]
    recent=deque()
    chord_times=deque()
    accents_kept=0
    origins={}
    for time,weight,chord,rhythmic,origin in selected:
        while recent and time-recent[0]>=4:
            recent.popleft()
        while chord_times and time-chord_times[0]>=4:
            chord_times.popleft()
        if len(chord_times)>=4:
            chord=chord[:1]
        if len(chord)>1:
            chord_times.append(time)
        recent.append(time)
        accents_kept+=rhythmic
        origins[origin]=origins.get(origin,0)+1
        result.append((time,[(n[2],max(.065,min(n[0]+n[1]-time,2.0))) for n in chord]))
    if not result:
        raise ValueError('The recording did not yield a playable pitched arrangement.')
    if diagnostics is not None:
        diagnostics.update({'candidate_attacks':len(candidates),'detected_accents':len(accents),
                            'selected_attack_sources':origins,'arrangement_revision':2})
    return result,accents_kept


def transcribe_audio(path, *, mode='balanced', bpm=None, progress=None, cache_dir=None):
    from mutagen import File
    path=Path(path)
    if mode not in MODES:
        raise ValueError('Audio arrangement must be melody, balanced, moderate, or synth.')
    if bpm is not None and (not isinstance(bpm,(int,float)) or not math.isfinite(bpm) or not 40<=bpm<=240):
        raise ValueError('Audio BPM must be between 40 and 240.')
    if not path.is_file() or path.suffix.lower() not in AUDIO_INPUTS or path.stat().st_size>512*1024*1024:
        raise ValueError('Choose a supported local audio file smaller than 512 MB.')
    try:
        samples=decode_audio(path)
    except ImportError as exc:
        raise ValueError('Audio analysis dependencies are missing. Run Setup CHTabber.cmd.') from exc
    duration=len(samples)/SAMPLE_RATE
    cache=Path(cache_dir or Path.cwd()/'.chtabber-cache/audio-only')
    cache.mkdir(parents=True,exist_ok=True)
    fingerprint=hashlib.sha256()
    with path.open('rb') as stream:
        while chunk:=stream.read(1024*1024):
            fingerprint.update(chunk)
    cache_file=cache/(fingerprint.hexdigest()+'-basic-pitch-1.0.1.json')
    if progress:
        progress('Analyzing recording beats and accents locally…')
    features=audio_features(samples,bpm)
    if cache_file.is_file():
        raw=json.loads(cache_file.read_text(encoding='utf-8'))
    else:
        raw=_model_notes(samples,cache_file,progress)
    if progress:
        progress('Filtering inferred pitches into a playable electronic arrangement…')
    diagnostics={}
    patterns={}
    if mode=='synth':
        from .audio_synth import synth_features, synth_events, reuse_audio_phrases
        harmonic=synth_features(samples,progress=progress)
        events=synth_events(raw['notes'],harmonic,duration,diagnostics)
        events,patterns=reuse_audio_phrases(events,harmonic,features['bpm'],features['phase'],diagnostics)
        accents=0
    else:
        events,accents=arrange_estimates(raw['notes'],features,duration,mode,diagnostics)
    diagnostics['final_attacks']=len(events)
    diagnostics['final_gems']=sum(len(chord) for time,chord in events)
    media=File(str(path),easy=True)
    tags=media.tags if media and media.tags else {}
    title=(tags.get('title') or [path.stem])[0]
    artist=(tags.get('artist') or ['Unknown Artist'])[0]
    tempo=round(60_000_000/features['bpm'])
    scale=lambda seconds:round(seconds*RESOLUTION*1_000_000/tempo)
    notes=[Note(scale(time),max(1,scale(length)),pitch,audio_pattern=patterns.get(round(time,7)))
           for time,chord in events for pitch,length in chord]
    song=Song(title,artist,[Track(1,'Audio — synth / melody and selected accents',notes)],
              tempos={0:tempo},end_tick=scale(duration),preferred_track_id=1)
    origin=scale(features['phase'])
    song.signatures={0:(4,4),origin:(4,4)}
    song.measure_ticks=list(range(origin,song.end_tick+1920,1920))
    song.markers={0:'Intro'}
    song.source_info={'kind':'Audio','input_filename':path.name,'audio_sha256':fingerprint.hexdigest(),
        'transcription_model':raw.get('model','Spotify Basic Pitch 1.0.1'),
        'audio_arrangement':mode,'estimated_bpm':features['bpm'],'bpm_override':bpm,
        'beat_phase_seconds':features['phase'],'inferred_note_events':len(raw['notes']),
        'arranged_attacks':len(events),'rhythmic_accents':accents,'max_chord':3 if mode=='synth' else 2,
        'arrangement_diagnostics':diagnostics,
        'min_attack_gap_seconds':{'melody':.17,'balanced':.15,'moderate':.125,'synth':.055}[mode],
        'audio_tags':{key:(tags.get(key) or [''])[0] for key in ('album','date','genre')}}
    native=File(str(path))
    cover=None
    if native and native.tags:
        covers=native.tags.get('covr') or (native.tags.getall('APIC') if hasattr(native.tags,'getall') else [])
        if covers:
            cover=getattr(covers[0],'data',covers[0])
    if isinstance(cover,bytes) and len(cover)<10*1024*1024:
        extension='.png' if cover.startswith(b'\x89PNG') else '.jpg'
        artwork=cache/(fingerprint.hexdigest()+'-cover'+extension)
        artwork.write_bytes(cover)
        song.source_info['cover_art']=str(artwork.resolve())
    song.warnings=[f'Experimental audio-only chart: local Basic Pitch estimates, {len(events)} arranged attacks; not an exact guitar transcription.',
        f'BPM {features["bpm"]:.1f} {"specified" if bpm else "estimated"}; review half/double-time and beat phase in Moonscraper. Audio attack times are preserved to tick rounding.',
        'Full mixes can confuse vocals, synths, bass and harmonics. Rhythmic accents and two-note chords are gameplay arrangement choices.']
    if mode=='moderate':
        sources=diagnostics['selected_attack_sources']
        song.warnings.append(f'Moderate accents retained {sources.get("spectral_pitch",0)} spectral-pitch accents '
            f'and {sources.get("rhythm_band",0)} unpitched rhythm labels through model gaps. These are gameplay choices, not additional neural transcription.')
    if mode=='synth':
        song.warnings[-1]='Full mixes can confuse synth fundamentals, vocals and harmonics. Synth mode adds no drum-band fillers; supported polyphony remains an estimate.'
        song.warnings.append(f'Extreme Expert synth arrangement: 55 ms minimum spacing, up to three gems and 48 attacks per four seconds. {diagnostics["audio_repeat_families"]} harmonic repeat families reused. Review in Moonscraper; these limits do not guarantee playability.')
    return song
