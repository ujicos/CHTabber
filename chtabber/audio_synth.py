"""Synth-focused audio arrangement: harmonic contour first, no drum labels.

This is experimental signal estimation, not verified instrument separation.
Phrase reuse requires both harmonic similarity and note-level pitch support.
"""
import math


def _voice_path(normalized,pitches):
    import numpy as np
    delta=np.abs(pitches[:,None]-pitches[None,:])
    transition=.04*np.minimum(delta,7)+.30*(delta>=12)
    back=np.empty((normalized.shape[1],len(pitches)),dtype=np.int16)
    costs=-np.log(normalized[:,0]+.015)
    for i in range(1,normalized.shape[1]):
        options=costs[:,None]+transition
        parent=np.argmin(options,axis=0);back[i]=parent
        costs=options[parent,np.arange(len(pitches))]-np.log(normalized[:,i]+.015)
        costs-=costs.min()
    path=np.empty(normalized.shape[1],dtype=np.int16);state=int(np.argmin(costs))
    for i in range(normalized.shape[1]-1,-1,-1):
        path[i]=pitches[state]
        if i:state=int(back[i,state])
    return path


def synth_features(samples, sample_rate=22050, progress=None):
    import numpy as np
    from scipy import signal,ndimage
    hop=220;fft=4096
    pitches=np.arange(48,97)
    harmonics=np.arange(1,6)
    bins=440*2**((pitches[:,None]-69)/12)*harmonics[None,:]/(sample_rate/fft)
    weights=1/harmonics**.65
    chunks=[]
    for first in range(0,len(samples),1200*hop):
        if progress:
            progress(f'Estimating harmonic synth contours locally… {100*first/len(samples):.0f}%')
        start=max(0,first-24*hop);end=min(len(samples),first+1224*hop)
        freq,t,z=signal.stft(samples[start:end],fs=sample_rate,nperseg=fft,noverlap=fft-hop,boundary='zeros',padded=False)
        t+=start/sample_rate
        magnitude=np.abs(z)
        sustained=ndimage.median_filter(magnitude,size=(1,9))
        broadband=ndimage.median_filter(magnitude,size=(31,1))
        mask=sustained*sustained/(sustained*sustained+broadband*broadband+1e-10)
        harmonic=magnitude*mask
        logged=np.log1p(harmonic*600)
        contrast=np.maximum(0,logged-ndimage.gaussian_filter1d(logged,3,axis=0))
        # Interpolation avoids quantizing semitone changes to coarse FFT bins.
        lower=np.floor(bins).astype(int);alpha=bins-lower
        values=contrast[lower]*(1-alpha[:,:,None])+contrast[lower+1]*alpha[:,:,None]
        salience=np.sum(values*weights[None,:,None],axis=1)
        salience*=np.exp(-.10*((pitches-67)/18)**2)[:,None]
        energy=np.sqrt(np.mean(harmonic[(freq>=110)&(freq<=5000)]**2,axis=0))
        change=np.maximum(0,np.diff(logged,axis=1,prepend=logged[:,:1]))
        onset=np.mean(change[(freq>=150)&(freq<=5000)],axis=0)
        retain=(t>=first/sample_rate-1e-8)&(t<min(first+1200*hop,len(samples))/sample_rate-1e-8)
        chunks.append((t[retain],salience[:,retain],energy[retain],onset[retain]))
    times=np.concatenate([c[0] for c in chunks]);scores=np.concatenate([c[1] for c in chunks],axis=1)
    energy=np.concatenate([c[2] for c in chunks]);onset=ndimage.gaussian_filter1d(np.concatenate([c[3] for c in chunks]),.65)
    normalized=scores/np.maximum(scores.max(axis=0),1e-5)
    # Follow a coherent voice rather than taking whichever harmonic/drum bin
    # happens to be loudest at each frame.
    path=_voice_path(normalized,pitches)
    confidence=scores.max(axis=0)/(np.mean(scores,axis=0)+.03)
    active=(energy>max(1e-5,float(energy.max())*.022))&(confidence>=1.8)&(scores.max(axis=0)>=.18)
    peaks,_=signal.find_peaks(onset,distance=5,prominence=max(.006,float(np.percentile(onset,80))*.10))
    return {'times':times,'pitches':pitches,'scores':normalized,'path':path,'active':active,
            'confidence':confidence,'energy':energy,'onset':onset,'onset_peaks':peaks}


def synth_events(raw, features, duration, diagnostics=None):
    import numpy as np
    from scipy import ndimage
    times=features['times'];path=ndimage.median_filter(features['path'],size=3)
    active=features['active'];scores=features['scores'];pitches=features['pitches']
    peak_times=times[features['onset_peaks']]
    events=[]
    changes=np.flatnonzero(np.r_[True,path[1:]!=path[:-1]])
    for index,start in enumerate(changes):
        finish=int(changes[index+1]) if index+1<len(changes) else len(times)
        length=(times[finish-1]-times[start])+.01
        if length<.035 or np.mean(active[start:finish])<.55:
            continue
        pitch=int(path[start]);probe=min(finish-1,start+3)
        if scores[pitch-int(pitches[0]),probe]<.38:
            continue
        time=max(0,float(times[start])-.012)
        near=float(peak_times[np.argmin(abs(peak_times-time))]) if len(peak_times) else time
        if abs(near-time)<=.035:time=max(0,near-.012)
        events.append((time,pitch,float(np.mean(features['confidence'][start:finish])),min(2.0,length),'change'))
    for frame in features['onset_peaks']:
        probe=min(len(times)-1,int(frame)+3)
        if not active[probe]:continue
        pitch=int(path[probe]);support=scores[pitch-int(pitches[0]),probe]
        if support<.45:continue
        time=max(0,float(times[frame])-.012)
        if not any(abs(time-e[0])<.045 for e in events):
            events.append((time,pitch,float(features['confidence'][probe])*.75,.12,'attack'))
    events.sort()
    # Keep fast synth runs; remove only sub-55ms collisions. Prefer true pitch
    # changes over repeated-note rearticulations when two candidates collide.
    selected=[]
    for event in events:
        if selected and event[0]-selected[-1][0]<.055:
            if (event[4]=='change',event[2])>(selected[-1][4]=='change',selected[-1][2]):selected[-1]=event
        else:selected.append(event)
    # The full source can contain fast oscillators. Keep bounded human bursts,
    # thinning repeated attacks before supported melodic changes.
    i=0
    while i<len(selected):
        j=i
        while j+1<len(selected) and selected[j+1][0]-selected[i][0]<4:j+=1
        if j-i+1>48:
            choices=range(max(1,i),min(j+1,len(selected)-1))
            victim=min(choices,key=lambda k:(selected[k][4]=='change',selected[k][2]*(selected[k+1][0]-selected[k-1][0])))
            selected.pop(victim);i=max(0,i-1)
        else:i+=1
    model=[]
    for note in raw:
        try:
            t,d,p,a=(float(note[key]) for key in ('startTimeSeconds','durationSeconds','pitchMidi','amplitude'))
        except (KeyError,ValueError,TypeError):continue
        if all(math.isfinite(x) for x in (t,d,p,a)) and 36<=p<=96 and a>=.40 and d>=.07:
            model.append((t,d,round(p),a))
    output=[];polyphony=0
    for time,pitch,confidence,length,kind in selected:
        chord=[(pitch,length)]
        frame=min(len(times)-1,int(np.searchsorted(times,time+.025)))
        extras=sorted((n for n in model if abs(n[0]-time)<=.04 and n[2]%12!=pitch%12
                       and abs(n[2]-pitch)%12 not in (0,7)),key=lambda n:n[3],reverse=True)
        for t,d,p,a in extras:
            if len(chord)>=3:break
            if p in {n[0] for n in chord} or p%12 in {n[0]%12 for n in chord}:continue
            if not pitches[0]<=p<=pitches[-1] or scores[p-int(pitches[0]),frame]<.35:continue
            chord.append((p,min(d,2.0)));polyphony+=1
        output.append((time,sorted(chord)))
    if not output:raise ValueError('No sufficiently stable harmonic synth contour was detected.')
    if diagnostics is not None:
        diagnostics.update({'arrangement_revision':3,'synth_pitch_changes':sum(e[4]=='change' for e in selected),
            'synth_rearticulations':sum(e[4]=='attack' for e in selected),'supported_extra_voices':polyphony,
            'drum_band_fillers':0,'min_attack_gap_seconds':.055,'max_4s_attacks':48,'max_chord':3})
    return output


def reuse_audio_phrases(events, features, bpm, phase, diagnostics=None):
    """Validate matching harmonic phrases, then reuse a supported note template.

    Timing stays within each occurrence. Returns tags consumed by the shared
    fret-pattern copier, so small audio timing jitter cannot recolor a repeat.
    """
    import numpy as np
    from scipy import signal
    times=features['times'];scores=features['scores'];pitches=features['pitches']
    span=60/bpm*8
    windows=[]
    for origin in np.arange(phase,max(e[0] for e in events),span):
        if origin+span>times[-1]+.05:continue
        indices=[i for i,e in enumerate(events) if origin<=e[0]<origin+span]
        if len(indices)<8:continue
        grid=origin+np.linspace(0,span,96,endpoint=False)
        fingerprint=np.stack([np.interp(grid,times,row) for row in scores])
        fingerprint/=max(float(np.linalg.norm(fingerprint)),1e-8)
        windows.append((float(origin),indices,fingerprint))
    families=[];used=set()
    for i,(origin,indices,fp) in enumerate(windows):
        if i in used:continue
        group=[i]
        for j in range(i+1,len(windows)):
            if j in used:continue
            other,other_indices,other_fp=windows[j]
            if float(np.sum(fp*other_fp))<.86:continue
            # Similar harmony alone is insufficient; compare the moving lead.
            a=np.array([int(np.argmax(fp[:,k])) for k in range(fp.shape[1])])
            b=np.array([int(np.argmax(other_fp[:,k])) for k in range(other_fp.shape[1])])
            if np.mean(a==b)<.35:continue
            group.append(j)
        if len(group)>1:
            families.append(group);used.update(group)
    updated=list(events);tags={};accepted=0
    for family_id,group in enumerate(families):
        # Shared harmonic evidence suppresses one-off vocal/transient dominance
        # better than blindly copying whichever noisy estimate had most notes.
        grid=np.linspace(0,span,192,endpoint=False)
        matrices=[];onsets=[];actives=[]
        for occurrence in group:
            origin=windows[occurrence][0]
            matrices.append(np.stack([np.interp(origin+grid,times,row) for row in scores]))
            onsets.append(np.interp(origin+grid,times,features['onset']))
            actives.append(np.interp(origin+grid,times,features['active'].astype(float)))
        common=np.exp(np.mean(np.log(np.stack(matrices)+.015),axis=0))-.015
        common/=np.maximum(common.max(axis=0),1e-6)
        onset=np.min(onsets,axis=0)
        peaks,_=signal.find_peaks(onset,distance=3,prominence=max(.004,float(np.percentile(onset,80))*.10))
        mini={'times':grid,'pitches':pitches,'scores':common,'path':_voice_path(common,pitches),
              'active':np.min(actives,axis=0)>=.55,'confidence':common.max(axis=0)/(np.mean(common,axis=0)+.03),
              'onset_peaks':peaks}
        try:template=synth_events([],mini,span)
        except ValueError:continue
        validated=[]
        for offset,chord in template:
            if offset<.06 and not any(abs(grid[p]-offset)<.04 for p in peaks):continue
            supported=True
            for occurrence in group:
                origin=windows[occurrence][0]
                frame=min(len(times)-1,int(np.searchsorted(times,origin+offset+.025)))
                if not all(pitches[0]<=p<=pitches[-1] and scores[p-int(pitches[0]),frame]>=.35 for p,d in chord):
                    supported=False;break
            if supported:validated.append((offset,chord))
        if len(validated)<6:continue
        template=validated;verified=group
        proposed=[];new_tags={};removed=set()
        for occurrence in verified:
            target,target_indices,_=windows[occurrence]
            removed.update(target_indices)
            for step,(offset,chord) in enumerate(template):
                time=target+offset
                proposed.append((time,list(chord)))
                new_tags[round(time,7)]=(f'audio-synth-{family_id}',occurrence,step)
            # Strong local variations survive as untagged events, rather than
            # being overwritten with the common phrase's pitches.
            for i in target_indices:
                time,chord=events[i]
                if any(abs(time-e[0])<.055 for e in proposed):continue
                frame=min(len(times)-1,int(np.searchsorted(times,time+.025)))
                if all(pitches[0]<=p<=pitches[-1] and scores[p-int(pitches[0]),frame]>=.80 for p,d in chord):
                    proposed.append(events[i])
        trial=sorted([e for i,e in enumerate(updated) if e is not None and i not in removed]+proposed,key=lambda e:e[0])
        ts=[e[0] for e in trial]
        if any(b-a<.0545 for a,b in zip(ts,ts[1:])):continue
        if max(sum(start<=t<start+4 for t in ts) for start in ts)>48:continue
        accepted+=1
        for i in removed:updated[i]=None
        updated.extend(proposed);tags.update(new_tags)
    result=sorted((e for e in updated if e is not None),key=lambda e:e[0])
    if diagnostics is not None:
        diagnostics.update({'audio_repeat_candidates':len(families),'audio_repeat_families':accepted,
                            'tagged_repeat_attacks':len(tags),'repeat_method':'Harmonic similarity plus absolute-pitch and local-note validation'})
    return result,tags
