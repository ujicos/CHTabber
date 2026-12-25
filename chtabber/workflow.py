"""Shared online export orchestration for the desktop and command line."""
from pathlib import Path
import math
import copy

from .audio import download_mp3, youtube_id
from .converter import convert
from .songsterr import SongsterrInfo, sync_to_video
from .metadata import lookup_metadata, retrieve_art
from .guitar import parse_technique_ranges
from .lead_in import validate_lead_in
from .lyrics import fetch_synced_lyrics, lrc_to_song, validate_lyric_offset
from .difficulty import validate_rating
from .output import output_path, deliver_package
from .arrangement import resolve_profile
from .video import download_video,validate_video_offset,MAX_VIDEO_BYTES
from .model import playable_tracks


def export_song(source, output, *, song, info: SongsterrInfo | None = None,
                youtube_url: str = "", use_sync: bool = True, cache: Path | None = None,
                progress=None, auto_metadata: bool = False, auto_lyrics: bool = False,
                auto_align: bool = True,
                sng_directory: Path | str | None = None, bundle_video: bool = False,
                video_url: str = '', video_file: Path | str | None = None, video_offset_ms: int = 0, **kwargs):
    output = Path(output)
    if sng_directory:
        sng_directory = Path(sng_directory).expanduser()
        if sng_directory.exists() and not sng_directory.is_dir():
            raise ValueError('Export .sng to must be a folder path.')
    output = output_path(output, auto_version=kwargs.get('auto_version', False), overwrite=kwargs.get('overwrite', False),
                         extra_directory=sng_directory)
    if sng_directory and not kwargs.get('overwrite'):
        destination = sng_directory / output.name
        if destination.exists() and destination.resolve() != output.resolve():
            raise ValueError(f'Export destination already exists: {destination}')
    kwargs['auto_version'] = False  # Select once, before downloads.
    # Check settings before starting a potentially large download.
    if output.suffix.lower() != ".sng":
        raise ValueError("Output filename must end with .sng.")
    if kwargs.get("audio") and youtube_url and not kwargs.get("silent"):
        raise ValueError("Choose local backing audio or a YouTube recording, not both.")
    if not math.isfinite(kwargs.get("sustain_beats", 0.5)) or kwargs.get("sustain_beats", 0.5) < 0:
        raise ValueError("Sustain threshold must be a finite, nonnegative number.")
    if kwargs.get("max_chord", 3) not in range(1, 6):
        raise ValueError("Maximum chord size must be between 1 and 5.")
    gap = kwargs.get("sustain_gap_beats", 0.25)
    if not math.isfinite(gap) or gap < 0:
        raise ValueError("Sustain gap must be a finite, nonnegative number.")
    offset = kwargs.get("chart_offset_ms", 0)
    if kwargs.get("hopo_mode", "guitar") not in {"guitar", "source", "auto", "strum"}:
        raise ValueError("HOPO mode must be guitar, source, auto, or strum.")
    parse_technique_ranges(kwargs.get("technique_ranges", ""))
    validate_lead_in(kwargs.get("lead_in_seconds", 3.0))
    validate_rating(kwargs.get("difficulty_rating"))
    resolve_profile(kwargs.get('chart_profile', 'auto'), kwargs.get('genre', ''))
    if kwargs.get('chart_vocals'):
        vocal_id = kwargs.get('vocal_track_id')
        if not any(t.notes and (vocal_id is None or t.id == vocal_id) for t in song.vocal_tracks):
            raise ValueError('No pitched vocal melody is available for the selected vocal track. Choose a GP/MIDI/tab containing vocal notes; lyrics alone cannot provide pitches.')
    validate_lyric_offset(kwargs.get("lyric_offset_ms", 0))
    if kwargs.get("merge_mode", "blend") not in {"blend", "gaps", "layer"}:
        raise ValueError("Merge style must be blend, gaps, or layer.")
    if not isinstance(offset, int) or abs(offset) > 60_000:
        raise ValueError("Chart offset must be whole milliseconds between -60000 and 60000.")
    playable = playable_tracks(song)
    if (kwargs.get('chart_vocals') and song.vocal_tracks and not any(t.notes and not t.percussion for t in song.tracks)
            and not any(t.id==0 for t in playable)):
        from .model import Track
        playable = [Track(0, 'Instrumental fallback (empty)')]+playable
    ids = {track.id for track in playable}
    for key in ("track_id", "rhythm_track_id", "bass_track_id"):
        if kwargs.get(key) is not None and kwargs[key] not in ids:
            raise ValueError(f"Track {kwargs[key]} is empty, percussion, or does not exist.")
    if kwargs.get("rhythm_track_id") is not None:
        primary = kwargs.get('track_id')
        if primary is None:
            primary = song.preferred_track_id
        if primary is None:
            primary = next((t.id for t in playable if t.role!='vocal' and any(s in t.name.lower() for s in ("guitar", "lead"))),
                           next((t.id for t in playable if t.role!='vocal'),playable[0].id if playable else None))
        if primary == kwargs["rhythm_track_id"]:
            raise ValueError("Choose different lead and rhythm tracks.")
    warnings = []
    validate_video_offset(video_offset_ms)
    if bundle_video:
        if video_file and video_url:
            raise ValueError('Choose a music video URL or a local music video, not both.')
        if video_file:
            path=Path(video_file)
            if not path.is_file() or not 0 < path.stat().st_size <= MAX_VIDEO_BYTES:
                raise ValueError('Choose an existing music video file smaller than 512 MB.')
        elif video_url or youtube_url:
            video_url=f'https://www.youtube.com/watch?v={youtube_id(video_url or youtube_url)}'
        else:
            raise ValueError('Bundle music video needs a video URL or local video file.')
    if auto_metadata:
        if progress:
            progress("Looking up album artwork, release year, and genre…")
        try:
            details = lookup_metadata(kwargs.get("artist") or song.artist, kwargs.get("title") or song.title)
            if details.warning:
                warnings.append(details.warning)
            for key in ("album", "year", "genre"):
                if not kwargs.get(key):
                    kwargs[key] = getattr(details, key)
            if not kwargs.get("cover_art"):
                try:
                    kwargs["cover_art"] = retrieve_art(details, Path.cwd() / ".chtabber-cache" / "artwork")
                except ValueError as exc:
                    warnings.append(f"Album tags found, but cover retrieval failed: {exc}")
            warnings.append(f"Album metadata from {details.source}: {details.album}. {details.source_url}")
        except ValueError as exc:
            warnings.append(f"Album lookup unavailable: {exc}")
    if youtube_url and not kwargs.get("silent"):
        video_id = youtube_id(youtube_url)
        song = copy.deepcopy(song)
        song.source_info['backing_video_id'] = video_id
        song.source_info['recording_sync'] = 'disabled' if not use_sync else 'unavailable'
        if use_sync and info:
            video = next((v for v in info.videos if v.id == video_id and v.points), None)
            if video:
                song = sync_to_video(song, video)
                song.source_info['recording_sync'] = 'songsterr'
            else:
                warnings.append("No Songsterr sync points for this recording: the tab tempo map is unverified against the backing audio. Check the starting offset and later tempo changes in Moonscraper.")
        kwargs["audio"] = download_mp3(youtube_url, cache or Path.cwd() / ".chtabber-cache" / "audio", progress)
        warnings.append(f"Backing MP3 retrieved from https://www.youtube.com/watch?v={video_id}.")
    profile_applied=False
    if (auto_align and kwargs.get('audio') and not kwargs.get('silent') and
            song.source_info.get('kind')!='Audio' and not song.source_info.get('sync_video_id') and
            not kwargs.get('chart_offset_ms',0)):
        from .timing_profiles import load_timing_profile
        try:
            saved=load_timing_profile(song,kwargs['audio'])
        except (OSError,ValueError) as exc:
            saved=None
            warnings.append(f'Saved recording timing was not used: {exc}')
        if saved is not None:
            song,delay=saved
            kwargs.update(chart_offset_ms=delay,score_lyrics_follow_offset=True)
            profile_applied=True
            warnings.append('Applied saved recording-specific tempo/offset correction; exact score and backing hashes match.')
    if auto_align and not profile_applied and kwargs.get('audio') and not kwargs.get('silent') and song.source_info.get('kind')!='Audio':
        if song.source_info.get('sync_video_id'):
            warnings.append('AI alignment skipped: matching Songsterr measure sync is already applied.')
        elif kwargs.get('chart_offset_ms',0):
            warnings.append('AI alignment skipped: a manual chart offset is set. Clear it to estimate alignment automatically.')
        else:
            from .audio_alignment import align_recording, apply_alignment
            try:
                report=align_recording(song,kwargs['audio'],track_ids=[value for value in
                    (kwargs.get('track_id'),kwargs.get('rhythm_track_id')) if value is not None],progress=progress)
            except (ValueError,OSError) as exc:
                report={'status':'unavailable','applied':False,'offset_ms':0,'reason':str(exc)}
            unaligned=song
            song,delay=apply_alignment(song,report)
            kwargs['chart_offset_ms']=delay
            kwargs['score_lyrics_follow_offset']=bool(delay)
            if report['status']=='accepted':
                if song.source_info['audio_alignment'].get('tempo_map_applied'):
                    from .timing_profiles import save_timing_profile
                    try:
                        save_timing_profile(unaligned,song,kwargs['audio'],delay)
                    except (OSError,ValueError) as exc:
                        warnings.append(f'Timing correction applied, but its local cache could not be saved: {exc}')
                    warnings.append(f'Automatic tempo-map correction applied with {delay:+d} ms recording offset; separate attack, pitch and section checks passed. Review playback in Moonscraper.')
                else:
                    warnings.append(f'AI audio alignment applied {delay:+d} ms from independent note-pattern checks. Review the result in Moonscraper.')
            elif report['status']=='aligned':
                warnings.append('AI audio alignment: multiple sections support the current timing within 30 ms; no offset added.')
            else:
                warnings.insert(0,'TIMING UNVERIFIED: '+report['reason']+' No automatic offset was applied.')
    if auto_lyrics and kwargs.get("lyrics_enabled", True) and not kwargs.get("lyrics_file") and not song.lyrics:
        if progress:
            progress("Looking for synchronized lyrics…")
        try:
            duration = None
            if kwargs.get("audio"):
                try:
                    from mutagen import File
                    media = File(str(kwargs["audio"]))
                    duration = media.info.length if media else None
                except (OSError, ValueError):
                    pass
            lines, source = fetch_synced_lyrics(kwargs.get("artist") or song.artist,
                                                kwargs.get("title") or song.title, kwargs.get("album") or "", duration)
            song = lrc_to_song(song, lines)
            warnings.append(f"Retrieved synchronized lyrics from {source}; review recording-version alignment.")
        except ValueError as exc:
            warnings.append(f"Lyrics unavailable: {exc}")
    if bundle_video:
        kwargs['music_video']=Path(video_file) if video_file else download_video(video_url,Path.cwd()/'.chtabber-cache'/'video',progress)
        kwargs['video_offset_ms']=video_offset_ms
        kwargs['video_source_url']=video_url if not video_file else ''
    if progress:
        progress("Mapping notes and packaging the chart + audio…")
    result = convert(source, output, song=song, progress=progress, **kwargs)
    if sng_directory:
        result.package = deliver_package(result.package, sng_directory, overwrite=kwargs.get('overwrite', False))
        warnings.append(f'Exported .sng to {result.package.parent}. Editable files remain in {result.chart_folder}.')
    timing_warnings=[warning for warning in warnings if warning.startswith('TIMING UNVERIFIED:')]
    result.warnings=timing_warnings+result.warnings+[warning for warning in warnings if warning not in timing_warnings]
    return result
