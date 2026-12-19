"""Bounded tempo-map proposals checked against held-out attacks and pitches.

This searches existing change positions and nearby musical tempo relationships.
It does not infer arbitrary missing sections or force every source onto a beat.
"""
import math


def refine_tempo_map(song, inferred, features, coarse, track_ids=None, progress=None):
    import numpy as np
    from scipy.ndimage import gaussian_filter1d, maximum_filter1d

    result={'status':'uncertain','applied':False,'offset_ms':0,
            'method':'Bounded tempo-map search with independent attack and pitch checks',
            'algorithm_revision':1}
    if coarse.get('peak_zscore',0)<3 or abs(coarse.get('offset_ms',0))>=29500:
        return {**result,'reason':'No reliable coarse recording match for tempo-map refinement.'}
    selected=set(track_ids or [])
    from .model import playable_tracks
    playable=[t for t in playable_tracks(song) if len({n.tick for n in t.notes})>=32]
    targets=[t for t in playable if not selected or t.id in selected]
    if not targets:
        return {**result,'reason':'Not enough selected pitched attacks for tempo-map verification.'}
    bass=[t for t in playable if t.role!='vocal' and t not in targets and (t.instrument in range(32,40) or 'bass' in t.name.lower())]
    training=min(bass,key=lambda t:np.median([n.pitch for n in t.notes])) if bass else None

    def groups(tracks):
        grouped={}
        for track in tracks:
            for note in track.notes:
                grouped.setdefault(note.tick,set()).add(note.pitch%12)
        return sorted(grouped),grouped

    target_ticks,target_pitches=groups(targets)
    if len(set().union(*target_pitches.values()))<4:
        return {**result,'reason':'Too little pitch diversity to distinguish repeated-beat aliases safely.'}
    if training:
        train_ticks,_=groups([training]);valid_ticks=target_ticks
        split='Separate bass part versus selected instrument parts'
    else:
        train_ticks=target_ticks[::2];valid_ticks=target_ticks[1::2]
        split='Separate alternating attack groups'
    train_ticks=np.array(train_ticks);valid_ticks=np.array(valid_ticks)
    if min(len(train_ticks),len(valid_ticks))<24:
        return {**result,'reason':'Too few independent attacks for a tempo-map correction.'}
    if len(train_ticks)>2400:
        train_ticks=train_ticks[np.linspace(0,len(train_ticks)-1,2400,dtype=int)]
    if len(valid_ticks)>4000:
        valid_ticks=valid_ticks[np.linspace(0,len(valid_ticks)-1,4000,dtype=int)]
    source=sorted(song.tempos.items())
    if not source or source[0][0]!=0 or len(source)>12 or any(not 100000<=v<=3000000 for p,v in source):
        return {**result,'reason':'Tempo map is missing its origin or exceeds the bounded search limit.'}
    duration=float(features['duration'])
    flux=np.zeros(math.ceil(duration*100)+101)
    accents=features.get('accents',[])
    for t,weight in accents:
        if math.isfinite(t) and math.isfinite(weight) and 0<=t<duration:
            flux[round(t*100)]=max(flux[round(t*100)],weight)
    flux=gaussian_filter1d(flux,1)
    flux/=np.maximum(maximum_filter1d(flux,1001),1e-7)
    if not np.any(flux):
        return {**result,'reason':'No measurable recording transients for tempo-map verification.'}
    axis=np.arange(len(flux))/100
    center=coarse.get('offset_ms',0)/1000
    offsets=np.arange(max(-30,center-1),min(30,center+1)+.005,.01)

    def seconds(ticks,tempos):
        positions=np.array([p for p,v in tempos]);values=np.array([v for p,v in tempos])
        elapsed=np.r_[0,np.cumsum(np.diff(positions)*values[:-1]/480e6)]
        index=np.maximum(0,np.searchsorted(positions,ticks,side='right')-1)
        return elapsed[index]+(ticks-positions[index])*values[index]/480e6

    def scores(ticks,tempos,lags):
        locations=seconds(ticks,tempos)[:,None]+np.atleast_1d(lags)
        return np.mean(np.interp(locations,axis,flux,left=0,right=0),axis=0)

    def best(tempos):
        curve=scores(train_ticks,tempos,offsets);index=int(np.argmax(curve))
        return float(curve[index]),float(offsets[index])

    baseline_score,baseline_offset=best(source)
    current=list(source);current_score,current_offset=baseline_score,baseline_offset
    # Two passes let multiple tempo edits settle together. The first origin is
    # fixed; positions remain ordered, and no playable note tick is changed.
    tested=0
    for sweep in range(2):
        for index in range(1,len(source)):
            if progress:
                progress(f'Checking tempo change {index}/{len(source)-1}, pass {sweep+1}…')
            origin,original_value=source[index]
            values={original_value,current[index][1]}
            original_bpm=60e6/original_value
            for _,neighbor in source:
                for relation in (.5,2):
                    candidate_bpm=60e6/neighbor*relation
                    if .95*original_bpm<=candidate_bpm<=1.05*original_bpm:
                        candidate_value=round(60e6/candidate_bpm)
                        if 100000<=candidate_value<=3000000:
                            values.add(candidate_value)
            lower=max(1,current[index-1][0]+120,origin-3840)
            upper=min(song.end_tick-120,origin+3840,
                      current[index+1][0]-120 if index+1<len(current) else song.end_tick-120)
            positions=sorted({current[index][0],origin}|set(range(math.ceil(lower/120)*120,upper+1,120)))
            winner=(current_score,current_offset,list(current))
            for position in positions:
                if not lower<=position<=upper:continue
                for value in values:
                    proposal=list(current);proposal[index]=(position,value)
                    quality,offset=best(proposal);tested+=1
                    # Require measurable improvement over the current map,
                    # retaining the source on numerical ties.
                    if quality>winner[0]+.0001:
                        winner=(quality,offset,proposal)
            current_score,current_offset,current=winner
    # Small clock-rate differences can accumulate without a displaced change.
    unscaled=list(current)
    for scale in np.arange(.995,1.00501,.00025):
        proposal=[(p,round(v*scale)) for p,v in unscaled]
        if any(not 100000<=v<=3000000 for p,v in proposal):continue
        quality,offset=best(proposal);tested+=1
        if quality>current_score+.0001:
            current_score,current_offset,current=quality,offset,proposal
    # Refine the final constant offset to 2 ms, independently of tempo ticks.
    fine=np.arange(max(-30,current_offset-.012),min(30,current_offset+.012)+.0001,.002)
    curve=scores(train_ticks,current,fine);k=int(np.argmax(curve))
    current_score,current_offset=float(curve[k]),float(fine[k])
    report={**result,'offset_ms':round(current_offset*1000),
            'corrected_tempos':[list(pair) for pair in current],
            'original_tempos':[list(pair) for pair in source],
            'validation_split':split,'candidate_maps_tested':tested,
            'training_attack_groups':len(train_ticks),'validation_attack_groups':len(valid_ticks),
            'baseline_offset_ms':round(baseline_offset*1000),
            'training_before':baseline_score,'training_after':current_score}
    if abs(current_offset)>=29.98:
        return {**report,'reason':'Tempo refinement reaches the recording-offset search boundary.'}
    valid_before=float(scores(valid_ticks,source,[baseline_offset])[0])
    valid_after=float(scores(valid_ticks,current,[current_offset])[0])
    report.update(validation_before=valid_before,validation_after=valid_after)
    if current==source or current_score<max(.12,baseline_score*1.08) or valid_after<max(.12,valid_before*1.08):
        return {**report,'reason':'A changed tempo map does not improve separate attack groups enough.'}

    # Validate pitch identity using sustained neural estimates, not the same
    # broadband transients that selected the map. Wrong-key/recording controls
    # prevent a good drum-grid fit alone from authorizing new tempos.
    pitched=np.zeros((12,len(flux)),dtype=np.float32)
    for note in inferred:
        try:
            t=float(note['startTimeSeconds']);length=float(note['durationSeconds'])
            pitch=float(note['pitchMidi']);amplitude=float(note['amplitude'])
        except (KeyError,ValueError,TypeError):continue
        if not all(math.isfinite(v) for v in (t,length,pitch,amplitude)) or not 0<=t<duration or length<.04 or amplitude<.15 or not 21<=pitch<=108:
            continue
        start=max(0,round(t*100));end=min(len(flux),round((t+min(length,8))*100)+1)
        pc=round(pitch)%12
        pitched[pc,start:end]=np.maximum(pitched[pc,start:end],min(1,amplitude))
    pitched=gaussian_filter1d(pitched,1,axis=1)
    pitched/=np.maximum(pitched.max(axis=1,keepdims=True),1e-6)
    pitch_events=[(tick,pc) for tick in valid_ticks for pc in target_pitches[int(tick)]]
    pticks=np.array([t for t,p in pitch_events]);pcs=np.array([p for t,p in pitch_events])

    def pitch_score(tempos,offset,transpose=0):
        locations=seconds(pticks,tempos)[:,None]+offset+np.array([.04,.08])
        frames=np.rint(locations*100).astype(int);inside=(frames>=0)&(frames<len(flux))
        frames=np.clip(frames,0,len(flux)-1)
        return float(np.mean(pitched[(pcs[:,None]+transpose)%12,frames]*inside))

    pitch_before=pitch_score(source,baseline_offset);pitch_after=pitch_score(current,current_offset)
    control=float(np.mean([pitch_score(current,current_offset,shift) for shift in (1,3,5,6)]))
    report.update(pitch_before=pitch_before,pitch_after=pitch_after,pitch_control=control)
    if pitch_after<.18 or pitch_after<control*1.15 or pitch_after<pitch_before*.98:
        return {**report,'reason':'Independent pitch evidence does not support the proposed tempo map.'}
    # Recheck recording identity over the entire offset range after editing the
    # tempo map. A locally good fit must not pick a neighboring repeated riff.
    sample=np.linspace(0,len(pticks)-1,min(1200,len(pticks)),dtype=int)
    sampled_times=seconds(pticks[sample],current);sampled_pcs=pcs[sample]
    broad=np.arange(-30,30.001,.02);identity=[]
    for first in range(0,len(broad),64):
        lags=broad[first:first+64]
        onset=scores(valid_ticks,current,lags)
        pitched_score=np.zeros(len(lags))
        for probe in (.04,.08):
            frames=np.rint((sampled_times[:,None]+lags+probe)*100).astype(int)
            inside=(frames>=0)&(frames<len(flux));frames=np.clip(frames,0,len(flux)-1)
            pitched_score+=np.mean(pitched[sampled_pcs[:,None],frames]*inside,axis=0)/2
        identity.extend(onset*pitched_score)
    identity=np.array(identity)
    local=abs(broad-current_offset)<=.12
    own=float(identity[local].max());competitor=float(identity[~local].max())
    uniqueness=(own-competitor)/max(own,1e-6)
    report['recording_identity_margin']=uniqueness
    if uniqueness<.12:
        return {**report,'reason':'A competing repeated-riff alignment is too similar to the proposed tempo map.'}
    original_times=seconds(valid_ticks,source)
    corrected_times=seconds(valid_ticks,current)+current_offset
    sections=[];consistent=0;regressions=0
    for start in np.arange(original_times[0],original_times[-1],20):
        mask=(original_times>=start)&(original_times<start+20)
        if mask.sum()<8:continue
        residuals=np.arange(-.12,.1201,.01)
        values=np.mean(np.interp(corrected_times[mask,None]+residuals,axis,flux,left=0,right=0),axis=0)
        residual=float(residuals[int(np.argmax(values))])
        previous=float(scores(valid_ticks[mask],source,[baseline_offset])[0])
        after=float(scores(valid_ticks[mask],current,[current_offset])[0])
        if previous>.15 and after<previous*.8:regressions+=1
        consistent+=abs(residual)<=.04
        sections.append({'start_seconds':float(start),'residual_ms':round(residual*1000),
                         'before':previous,'after':after,'attacks':int(mask.sum())})
    report.update(sections=sections,section_agreement=consistent/max(1,len(sections)),section_regressions=regressions)
    if (len(sections)<3 or consistent/len(sections)<.85 or regressions or
            abs(sections[0]['residual_ms'])>40 or abs(sections[-1]['residual_ms'])>40 or
            np.mean(corrected_times>duration+.25)>.02):
        return {**report,'reason':'Beginning/middle/ending checks do not support a consistent recording map.'}
    return {**report,'status':'accepted','reason':'Tempo edits improve separate attacks, pass pitch controls, and agree across the recording.'}
