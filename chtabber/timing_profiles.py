"""Local recording-specific timing maps, bound to exact notation and audio."""
import copy
import hashlib
import json
from pathlib import Path
import tempfile


def _notes(song):
    return [(track.id,[(n.tick,n.duration,n.pitch) for n in track.notes])
            for track in song.tracks+song.vocal_tracks]


def _keys(song,audio):
    with Path(audio).open('rb') as stream:
        audio_hash=hashlib.file_digest(stream,'sha256').hexdigest()
    source={'title':song.title,'artist':song.artist,'notes':_notes(song),
            'tempos':sorted(song.tempos.items()),'signatures':sorted(song.signatures.items()),
            'end_tick':song.end_tick,'song_id':song.source_info.get('song_id'),
            'revision_id':song.source_info.get('revision_id')}
    score_hash=hashlib.sha256(json.dumps(source,sort_keys=True).encode()).hexdigest()
    return audio_hash,score_hash


def _path(audio_hash,score_hash,cache_dir):
    return Path(cache_dir or Path.cwd()/'.chtabber-cache/timing-profiles')/(audio_hash+'-'+score_hash+'.json')


def _validate(data,song):
    offset=data.get('offset_ms')
    tempos=data.get('tempos')
    if type(offset) is not int or abs(offset)>60000 or not isinstance(tempos,list) or not tempos:
        raise ValueError('Invalid saved recording timing profile.')
    positions=[]
    for entry in tempos:
        if not isinstance(entry,list) or len(entry)!=2:
            raise ValueError('Invalid saved recording tempo map.')
        tick,tempo=entry
        if type(tick) is not int or not 0<=tick<=song.end_tick or type(tempo) is not int or not 100000<=tempo<=3000000:
            raise ValueError('Invalid saved recording tempo value.')
        positions.append(tick)
    if positions[0]!=0 or positions!=sorted(set(positions)):
        raise ValueError('Invalid saved recording tempo positions.')


def save_timing_profile(original,corrected,audio,offset_ms,*,cache_dir=None):
    """Save tempo/offset changes only; never save changed playable notes."""
    if _notes(original)!=_notes(corrected) or original.end_tick!=corrected.end_tick:
        raise ValueError('A timing profile cannot change source notes or score length.')
    audio_hash,score_hash=_keys(original,audio)
    data={'format_version':1,'audio_sha256':audio_hash,'score_sha256':score_hash,
          'offset_ms':offset_ms,'tempos':[list(pair) for pair in sorted(corrected.tempos.items())],
          'timing_refinement':corrected.source_info.get('timing_refinement',{})}
    _validate(data,original)
    destination=_path(audio_hash,score_hash,cache_dir);destination.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile('w',encoding='utf-8',dir=destination.parent,suffix='.tmp',delete=False) as stream:
        temporary=Path(stream.name)
        json.dump(data,stream)
    try:
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)
    return destination


def load_timing_profile(song,audio,*,cache_dir=None):
    """Return an isolated corrected source and offset only for an exact match."""
    audio_hash,score_hash=_keys(song,audio)
    path=_path(audio_hash,score_hash,cache_dir)
    if not path.is_file():
        return None
    data=json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(data,dict):
        raise ValueError('Invalid saved recording timing profile.')
    if data.get('format_version')!=1 or data.get('audio_sha256')!=audio_hash or data.get('score_sha256')!=score_hash:
        raise ValueError('Saved recording timing profile does not match this source.')
    _validate(data,song)
    target=copy.deepcopy(song);target.tempos=dict(data['tempos'])
    target.source_info.update(recording_sync='local_signal_review',
        timing_refinement=data.get('timing_refinement',{}),
        saved_timing_profile={'audio_sha256':audio_hash,'score_sha256':score_hash,'applied':True,'offset_ms':data['offset_ms']})
    # An earlier model proposal is no longer the source of the applied map.
    target.source_info.pop('audio_alignment',None)
    return target,data['offset_ms']
