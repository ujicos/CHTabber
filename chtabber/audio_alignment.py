"""Conservative, local pretrained-pitch alignment of notation to a recording.

Constant offsets are checked first. Conflicting sections can trigger a bounded
tempo-map search, which must pass independent recording checks before use.
"""
import copy
import hashlib
import json
import math
from pathlib import Path


def reference_attacks(song, track_ids=None):
    """Union pitched attacks from the selected parts, without duplicate voices."""
    selected = set(track_ids or [])
    groups = {}
    from .model import playable_tracks
    for track in playable_tracks(song):
        if track.percussion or (selected and track.id not in selected):
            continue
        for note in track.notes:
            groups.setdefault(note.tick, set()).add(note.pitch % 12)
    return [(song.seconds_at(tick), tuple(sorted(pitches))) for tick, pitches in sorted(groups.items())]


def estimate_offset(reference, inferred, duration, *, search_seconds=30, onset_times=None):
    """Return a confidence-gated proposal, never mutate a chart.

    Separate attack subsets select and validate the offset. Section estimates
    must agree and span the song. Correlation confidence is heuristic, not a
    calibrated probability. All output values are JSON serializable.
    """
    import numpy as np
    from scipy.ndimage import gaussian_filter1d
    from scipy.signal import find_peaks
    result = {'status': 'uncertain', 'applied': False,
              'method': 'Local Basic Pitch attack-pattern matching', 'offset_ms': 0,
              'search_seconds': search_seconds}
    if not math.isfinite(duration) or duration <= 0 or not math.isfinite(search_seconds) or not 0 < search_seconds <= 30:
        raise ValueError('Invalid alignment duration or search range.')
    reference = [(float(t), tuple(sorted(set(p)))) for t, p in reference
                 if math.isfinite(t) and t >= 0 and p]
    if len(reference) < 24 or reference[-1][0] - reference[0][0] < 20:
        return {**result, 'reason': 'Too few pitched attacks or too short a passage to verify recording alignment.'}
    lattice = np.zeros((12, math.ceil(duration*100)+101), dtype=np.float32)
    model_count = 0
    onsets = np.asarray(onset_times if onset_times is not None else [], dtype=float)
    for note in inferred:
        try:
            t = float(note['startTimeSeconds']); p = float(note['pitchMidi'])
            length = float(note['durationSeconds']); amplitude = float(note['amplitude'])
        except (KeyError, TypeError, ValueError):
            continue
        if not all(math.isfinite(v) for v in (t,p,length,amplitude)) or not 0 <= t < duration or not 21 <= p <= 108 or amplitude < .15 or length < .04:
            continue
        # Neural onsets can lag a transient. Refine to the nearest measured
        # onset only within 60 ms; never jump to a neighboring eighth note.
        if len(onsets):
            i = int(np.searchsorted(onsets,t))
            candidates = onsets[max(0,i-1):i+1]
            if len(candidates):
                near = float(min(candidates,key=lambda v:abs(v-t)))
                if abs(near-t) <= .06:
                    t = near
        frame = round(t*100)
        lattice[round(p)%12,frame] = max(lattice[round(p)%12,frame], min(1,amplitude))
        model_count += 1
    result['model_note_events'] = model_count
    if model_count < 24:
        return {**result, 'reason': 'The pitch model found too few usable note onsets.'}
    lattice = gaussian_filter1d(lattice,2.5,axis=1)*6.2666
    lattice /= np.maximum(lattice.max(axis=1,keepdims=True),1e-6)
    lags = np.arange(-search_seconds,search_seconds+.005,.01)

    def score(events):
        values = np.zeros(len(lags))
        for time,pitches in events:
            positions = np.rint((time+lags)*100).astype(int)
            valid = (positions>=0)&(positions<lattice.shape[1])
            positions = np.clip(positions,0,lattice.shape[1]-1)
            values += np.mean(lattice[np.array(pitches)[:,None],positions],axis=0)*valid
        return values/max(1,len(events))

    # Do not let sections with dense ornamentation dominate the estimate.
    windows = []
    origin = reference[0][0]
    for start in np.arange(origin,reference[-1][0],20):
        events = [e for e in reference if start<=e[0]<start+20]
        if len(events)>=8:
            windows.append((float(start),events))
    if len(windows)<2:
        return {**result, 'reason': 'Not enough independent sections for timing validation.'}
    train = np.mean([score(events[::2]) for start,events in windows],axis=0)
    validation = np.mean([score(events[1::2]) for start,events in windows],axis=0)
    index = int(np.argmax(train));offset=float(lags[index])
    peaks,_ = find_peaks(train,distance=12)
    alternatives = [float(train[k]) for k in peaks if abs(lags[k]-offset)>.12]
    competitor = max(alternatives,default=0)
    margin = (float(train[index])-competitor)/max(float(train[index]),1e-6)
    baseline = float(np.mean(train));deviation=float(np.std(train))
    zscore = (float(train[index])-baseline)/max(deviation,1e-6)
    zero = int(np.argmin(abs(lags)))
    heldout_gain = float(validation[index])/max(float(validation[zero]),.01)
    local = []
    for start,events in windows:
        values = score(events)
        k = int(np.argmax(values))
        local.append({'start_seconds':start,'offset_ms':round(float(lags[k])*1000),
                      'score':round(float(values[k]),4)})
    agreement = sum(abs(item['offset_ms']/1000-offset)<=.09 for item in local)/len(local)
    result.update(offset_ms=round(offset*1000), training_score=round(float(train[index]),4),
                  validation_score=round(float(validation[index]),4),
                  confidence_margin=round(margin,4), peak_zscore=round(zscore,3),
                  section_agreement=round(agreement,3), validation_gain=round(heldout_gain,3),
                  sections=local, confidence_kind='Heuristic evidence thresholds, not a probability')
    if index in (0,len(lags)-1):
        reason='Best match reaches the search limit; recording alignment remains unverified.'
    elif zscore<3 or margin<.12 or float(train[index])<.12 or float(validation[index])<.10:
        reason='Pitch-pattern matches are weak or ambiguous, including possible repeated-riff aliases.'
    elif agreement<.9 or abs(local[0]['offset_ms']/1000-offset)>.09 or abs(local[-1]['offset_ms']/1000-offset)>.09:
        reason='Sections disagree on the offset; possible tempo drift, different edits, or ambiguous repeated phrases.'
    elif abs(offset)>.03 and heldout_gain<1.25:
        reason='Independent attacks do not confirm enough improvement over the original timing.'
    else:
        return {**result, 'status':'aligned' if abs(offset)<=.03 else 'accepted',
                'reason':'Independent pitched attacks and multiple sections agree on a constant recording offset.'}
    return {**result,'reason':reason}


def align_recording(song, audio, *, track_ids=None, progress=None, cache_dir=None):
    """Analyze a local recording with cached pretrained Basic Pitch estimates."""
    from .audio_chart import decode_audio, audio_features, _model_notes
    reference = reference_attacks(song,track_ids)
    if len(reference)<24 or reference[-1][0]-reference[0][0]<20:
        return estimate_offset(reference,[],max(1,song.seconds_at(song.end_tick)))
    path=Path(audio)
    cache=Path(cache_dir or Path.cwd()/'.chtabber-cache/audio-only')
    cache.mkdir(parents=True,exist_ok=True)
    with path.open('rb') as stream:
        fingerprint=hashlib.file_digest(stream,'sha256').hexdigest()
    report_cache=cache/(fingerprint+'-alignment-features-v2.json')
    model_cache=cache/(fingerprint+'-basic-pitch-1.0.1.json')
    if progress:
        progress('Checking recording alignment with local pretrained pitch estimates…')
    if report_cache.is_file() and model_cache.is_file():
        features=json.loads(report_cache.read_text(encoding='utf-8'))
        raw=json.loads(model_cache.read_text(encoding='utf-8'))
    else:
        samples=decode_audio(path)
        measured=audio_features(samples)
        features={'duration':len(samples)/22050,'onsets':[t for t,w in measured['accents']],
                  'accents':measured['accents']}
        raw=json.loads(model_cache.read_text(encoding='utf-8')) if model_cache.is_file() else _model_notes(samples,model_cache,progress)
        # Atomic cache publication; this contains feature timestamps, not audio.
        temporary=report_cache.with_suffix('.tmp')
        temporary.write_text(json.dumps(features),encoding='utf-8');temporary.replace(report_cache)
    result=estimate_offset(reference,raw['notes'],features['duration'],onset_times=features['onsets'])
    if result['status']=='uncertain':
        from .tempo_alignment import refine_tempo_map
        if progress:
            progress('Checking tempo-change positions and rates against the recording…')
        proposal=refine_tempo_map(song,raw['notes'],features,result,track_ids,progress)
        if proposal['status']=='accepted':
            proposal['constant_offset_check']=result
            result=proposal
        else:
            result['tempo_refinement']=proposal
    return {**result,'audio_sha256':fingerprint,'model':raw.get('model','Spotify Basic Pitch 1.0.1')}


def apply_alignment(song, report):
    """Return an isolated chart plus automatic delay; retain auditable evidence."""
    target=copy.deepcopy(song)
    report=copy.deepcopy(report)
    delay=report['offset_ms'] if report['status']=='accepted' else 0
    changed=False
    if report['status']=='accepted' and 'corrected_tempos' in report:
        from .timing_profiles import _validate
        if report.get('original_tempos')!=[list(pair) for pair in sorted(song.tempos.items())]:
            raise ValueError('Proposed recording tempo map does not match this score.')
        _validate({'offset_ms':delay,'tempos':report['corrected_tempos']},song)
        corrected=dict(report['corrected_tempos'])
        changed=corrected!=target.tempos
        target.tempos=corrected
    report['applied']=bool(delay or changed)
    report['tempo_map_applied']=changed
    target.source_info['audio_alignment']=report
    if changed:
        target.source_info['timing_refinement']=report
    return target,delay
