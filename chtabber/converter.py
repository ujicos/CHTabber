from dataclasses import dataclass, field, replace
import math
import json
import re
from pathlib import Path
import shutil
import tempfile
import wave

from .chart import author_credit, map_notes, render_chart, text_value
from .importers import load_song
from .model import RESOLUTION, Song, is_bass_track, playable_tracks
from .merge import merge_lead_rhythm,uncovered_guitar_sections
from .sng import write_sng
from .metadata import prepare_art
from .guitar import analyze_guitar
from .lead_in import shift_chart, pad_audio, validate_lead_in
from .lyrics import parse_lrc, lrc_to_song, adjust_score_lyrics, validate_lyric_offset
from .difficulty import estimate_rating, generate_lower_difficulties, validate_rating
from .output import output_path, publish_overwrite
from .arrangement import resolve_profile, interpret_track, vocal_to_guitar, double_lower_octave_repeats
from .audio_tail import trailing_silence_cut, reconcile_chart_tail
from .quality import audit_mapping
from . import __version__
from .beat_grid import dense_beat_grid
from .video import prepare_video, validate_video_offset, MAX_VIDEO_BYTES

AUDIO_EXTENSIONS = {".ogg", ".opus", ".mp3", ".wav", ".m4a", ".flac"}


@dataclass
class ConversionResult:
    package: Path
    chart_folder: Path
    note_count: int
    warnings: list[str]
    metadata: dict[str, str] = field(default_factory=dict)
    difficulty_counts: dict[str, int] = field(default_factory=dict)


def _silence(path: Path, seconds: float):
    # A silent backing track keeps a chart-only export usable for editing and
    # practice. This is explicitly selected, never presented as synthesized music.
    if not math.isfinite(seconds) or seconds > 4 * 60 * 60:
        raise ValueError("Silent practice exports are limited to four hours.")
    frames = math.ceil(max(1, seconds) * 8000)
    with wave.open(str(path), "wb") as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(8000)
        while frames:
            count = min(frames, 8000 * 10)
            stream.writeframes(b"\x00\x00" * count)
            frames -= count


def convert(input_path: Path | str, output: Path | str, *, track_id: int | None = None,
            audio: Path | str | None = None, silent: bool = False,
            title: str | None = None, artist: str | None = None, author: str | None = None,
            max_chord: int = 3, sustain_beats: float = 0.5,
            song: Song | None = None, rhythm_track_id: int | None = None,
            sustain_gap_beats: float = 0.25, chart_offset_ms: int = 0,
            album: str | None = None, year: str | None = None, genre: str | None = None,
            cover_art: Path | str | None = None, hopo_mode: str = "guitar",
            auto_sections: bool = True, technique_ranges: str = "",
            merge_mode: str = "blend", lead_in_seconds: float = 3.0,
            lyrics_enabled: bool = True, lyrics_file: Path | str | None = None, lyric_offset_ms: int = 0,
            generate_difficulties: bool = True, difficulty_rating: int | None = None,
            auto_version: bool = False, overwrite: bool = False,
            chart_profile: str = 'auto', chart_vocals: bool = False, vocal_track_id: int | None = None,
            trim_silence: bool = False, tab_author: str | None = None, dense_beat_lines: bool = False,
            music_video: Path | str | None = None, video_offset_ms: int = 0, video_source_url: str = '',
            octave_doubles: bool = False, score_lyrics_follow_offset: bool = False,
            include_bass: bool = True, bass_track_id: int | None = None, progress=None) -> ConversionResult:
    input_path, output = Path(input_path), Path(output)
    output = output_path(output, auto_version=auto_version, overwrite=overwrite)
    folder = output.with_suffix("")
    validate_lead_in(lead_in_seconds)
    validate_rating(difficulty_rating)
    validate_video_offset(video_offset_ms)
    if music_video:
        music_video=Path(music_video)
        if not music_video.is_file() or not 0 < music_video.stat().st_size <= MAX_VIDEO_BYTES:
            raise ValueError('Choose an existing music video file smaller than 512 MB.')
    if not isinstance(chart_offset_ms, int) or abs(chart_offset_ms) > 60_000:
        raise ValueError("Chart offset must be whole milliseconds between -60000 and 60000.")
    if merge_mode not in {"blend", "gaps", "layer"}:
        raise ValueError("Merge style must be blend, gaps, or layer.")
    song = song or load_song(input_path)
    if song.source_info.get('kind')=='Audio':
        if not audio and not silent:
            audio=input_path
        if chart_profile=='auto':
            chart_profile='electronic'
        if not cover_art:
            cover_art=song.source_info.get('cover_art')
    tab_author = tab_author or song.source_info.get('tab_author') or None
    profile = resolve_profile(chart_profile, genre)
    validate_lyric_offset(lyric_offset_ms)
    if not lyrics_enabled:
        song = replace(song, lyrics=[])
    elif lyrics_file:
        path = Path(lyrics_file)
        if not path.is_file() or path.stat().st_size > 1024 * 1024:
            raise ValueError("Choose an existing timed LRC file smaller than 1 MB.")
        song = lrc_to_song(song, parse_lrc(path.read_text(encoding="utf-8-sig")), chart_offset_ms, lyric_offset_ms)
    elif song.lyrics:
        song = adjust_score_lyrics(song, 0 if score_lyrics_follow_offset else chart_offset_ms, lyric_offset_ms)
    candidates = playable_tracks(song)
    if (chart_vocals and song.vocal_tracks and not any(t.notes and not t.percussion for t in song.tracks)
            and not any(t.id==0 for t in candidates)):
        from .model import Track
        candidates = [Track(0, 'Instrumental fallback (empty)')]+candidates
    if not candidates:
        raise ValueError("No pitched instrument notes available.")
    if track_id is None:
        # Prefer a named guitar part; leave the final choice visible in the GUI.
        track = next((t for t in candidates if t.id == song.preferred_track_id),
                     next((t for t in candidates if t.role!='vocal' and any(s in t.name.lower() for s in ("guitar", "lead"))),
                          next((t for t in candidates if t.role!='vocal'),candidates[0])))
    else:
        track = next((t for t in candidates if t.id == track_id), None)
        if track is None:
            raise ValueError(f"Track {track_id} is empty, percussion, or does not exist. Use 'tracks' to list parts.")
    uncovered_message=None
    if rhythm_track_id is None:
        for backing in candidates:
            if backing.id!=track.id and re.search(r'rhythm|guitar',backing.name,re.I):
                gaps=uncovered_guitar_sections(song,track,backing)
                if gaps:
                    uncovered_message=f'The selected part leaves {len(gaps)} empty sections while {backing.name} plays. Enable Merge lead + rhythm to include that guitar content.'
                    break
    # Interpret each instrument's open strings before choosing foreground parts;
    # merging first can mistake an upper open melody for a background chug.
    track = interpret_track(track, profile)
    doubled_count = 0
    if octave_doubles:
        # Establish the authored lead voicing before focus selection, so a
        # lower-register melody does not get replaced with backing open chords.
        track,doubled_count = double_lower_octave_repeats(track)
    merged_count = None
    if rhythm_track_id is not None:
        rhythm = next((t for t in candidates if t.id == rhythm_track_id), None)
        if rhythm is None:
            raise ValueError("Choose a pitched, nonempty rhythm track.")
        rhythm = interpret_track(rhythm, profile)
        track, merged_count = merge_lead_rhythm(track, rhythm, merge_mode, song.measure_ticks[::4] or None)
    vocal_message = None
    if chart_vocals:
        track, vocal_count, phrases, vocal_name = vocal_to_guitar(song, track, vocal_track_id=vocal_track_id)
        vocal_message = f'Chart vocals to guitar: {vocal_name}, {vocal_count} melody notes across {phrases} phrases. Short breathing pauses stay empty; longer gaps use the selected lead.'
    bass_track = None
    if include_bass:
        if bass_track_id is not None:
            bass_track = next((t for t in candidates if t.id == bass_track_id), None)
            if bass_track is None:
                raise ValueError(f"Bass track {bass_track_id} is empty, percussion, or does not exist.")
        else:
            bass_track = next((t for t in candidates if is_bass_track(t) and t.id not in {track.id, rhythm_track_id}), None)
        if bass_track is not None:
            bass_track = interpret_track(bass_track, profile)
    tail_message = None
    raw_tail = None
    tail_inspected = False
    if trim_silence and audio and not silent and Path(audio).is_file():
        try:
            raw_tail = trailing_silence_cut(Path(audio))
            tail_inspected = True
            if raw_tail:
                song, track, tail_message = reconcile_chart_tail(song, track, raw_tail[0], chart_offset_ms)
        except ValueError:
            pass  # The standard audio inspection warning is emitted below.
    song, track = analyze_guitar(song, track, infer_techniques=hopo_mode == "guitar",
                                 infer_sections=auto_sections, technique_ranges=technique_ranges,
                                 chart_offset_ms=chart_offset_ms, profile=profile)
    song, track, padding_seconds = shift_chart(song, track, lead_in_seconds)
    padding_ticks = round(padding_seconds * RESOLUTION * 2)
    if bass_track is not None and padding_ticks:
        bass_track = replace(bass_track, notes=[replace(n, tick=n.tick + padding_ticks) for n in bass_track.notes])
    notes = map_notes(track, max_chord, sustain_beats, sustain_gap_beats, song.measure_ticks[::2] or None)
    if not notes:
        raise ValueError("The selected track has no convertible notes.")
    bass_notes = map_notes(bass_track, max_chord, sustain_beats, sustain_gap_beats, song.measure_ticks[::2] or None) if bass_track is not None else []
    bass_lower = generate_lower_difficulties(song, bass_notes, sustain_gap_beats) if bass_notes and generate_difficulties else {}
    bass_tier = estimate_rating(song, bass_notes).tier if bass_notes else None
    warnings = list(song.warnings)
    if uncovered_message:
        warnings.append(uncovered_message)
    if octave_doubles:
        warnings.append(f'Optional lower-octave repeat voicing: {doubled_count} attacks authored as compact doubles. These are gameplay choices, not additional voices transcribed from the tab.')
    quality = audit_mapping(track, notes, song.measure_ticks[::2] or None)
    warnings.append(f'Repeated-passage scan: {quality["repeated_passage_families"]} exact source families; '
                    f'{len(quality["repeated_passage_mismatches"])} inconsistent fret patterns. '
                    'Each occurrence retains its timing and locally clipped sustains; source variations remain separate.')
    warnings.append(f'Whole-song quality scan: {quality["avoidable_pitch_reversals"]} avoidable pitch reversals '
                    f'({quality["required_position_resets"]} five-fret position resets required), '
                    f'{len(quality["repeated_pitch_switches"])} repeated-pitch color changes, '
                    f'{len(quality["technique_mismatches"])} repeated-motif technique differences. '
                    'Five-fret position shifts and source-only technique choices can require manual review.')
    warnings.append(f'Chart profile: {profile}.')
    if vocal_message:
        warnings.append(vocal_message)
    if tail_message:
        warnings.append(tail_message)
    rating = estimate_rating(song, notes)
    tier = rating.tier if difficulty_rating is None else difficulty_rating
    warnings.append(f"Guitar intensity: {tier}/6 ({'estimated' if difficulty_rating is None else 'manual'}; "
                    f"Expert average {rating.average_nps:.1f} attacks/s, peak four-second window {rating.peak_nps:.1f}/s).")
    lower = generate_lower_difficulties(song, notes, sustain_gap_beats) if generate_difficulties else {}
    counts = {"Expert": len(notes), **{name: len(part) for name, part in lower.items()}}
    if lower:
        warnings.append("Generated approximate Easy/Medium/Hard reductions; Expert is unchanged. Fret gems: "
                        + ", ".join(f"{name} {counts[name]}" for name in ("Easy", "Medium", "Hard", "Expert")) + ". Review reduced charts before sharing.")
    if bass_notes and bass_track is not None:
        bass_counts = {"Expert": len(bass_notes), **{name: len(part) for name, part in bass_lower.items()}}
        detail = (", ".join(f"{name} {bass_counts[name]}" for name in ("Easy", "Medium", "Hard", "Expert"))
                  if bass_lower else f"Expert {len(bass_notes)}")
        warnings.append(f"Bass chart ({bass_track.name}): intensity {bass_tier}/6; fret gems: {detail}.")
    if song.lyrics:
        warnings.append(f"Embedded {len(song.lyrics)} timed lyric events for Clone Hero; start padding and lyric offset are applied.")
    elif lyrics_enabled:
        warnings.append("No timed lyrics were embedded. Enable synchronized lyric lookup or choose a timed .lrc file in Lyrics.")
    if profile in {'guitar','technical'} and any(note.open or note.fret==0 for note in track.notes):
        warnings.append('Open-string interpretation: lowest-string open chugs remain purple; higher open-string melody and mixed open/fretted chords retain their pitched voices.')
    if merged_count is not None:
        detail = {"blend": "selected a musical part per phrase, with the other part filling rests",
                  "gaps": "filled lead silence", "layer": "layered both parts"}[merge_mode]
        warnings.append(f"Merge lead + rhythm: {detail}; included {merged_count} rhythm notes.")
    warnings.append("Automatic Expert guitar mapping is a starting chart; review fret patterns and sync before sharing.")
    if audio and silent:
        raise ValueError("Choose an audio file or silent practice, not both.")
    trim_end = None
    if audio:
        audio = Path(audio)
        if not audio.is_file() or audio.suffix.lower() not in AUDIO_EXTENSIONS:
            raise ValueError("Audio must be an existing .ogg, .opus, .mp3, or .wav file.")
        audio_name = "song.ogg" if padding_seconds or audio.suffix.lower() in {'.m4a','.flac'} else "song" + audio.suffix.lower()
        if audio.resolve() == output.resolve():
            raise ValueError("Audio and output must be different files.")
        if trim_silence:
            protected_tick = max(max(tick + length for tick, _, length in notes),
                                 max((tick + length for tick, _, length in bass_notes), default=0),
                                 max((item.end_tick or item.tick for item in song.lyrics), default=0))
            protected_end = song.seconds_at(protected_tick + 4 * 480) - padding_seconds + max(0, chart_offset_ms / 1000)
            try:
                if tail_inspected:
                    if raw_tail:
                        planned_end = max(raw_tail[0], protected_end+.25)
                        original_end = sum(raw_tail)
                        cut = (planned_end, original_end-planned_end) if original_end-planned_end >= 3 else None
                    else:
                        cut = None
                else:
                    cut = trailing_silence_cut(audio, protected_end)
                if cut:
                    trim_end, removed = cut
                    audio_name = 'song.ogg'
                    ending_tick = song.tick_at_seconds(trim_end + padding_seconds)
                    song.end_tick = min(song.end_tick, max(protected_tick, ending_tick - 4 * 480))
                    song.markers = {tick: label for tick, label in song.markers.items() if tick <= ending_tick}
                    song.solos = [(start, min(end, ending_tick)) for start, end in song.solos if start < ending_tick]
                    warnings.append(f'Trimmed {removed:.2f}s of trailing silence; kept 0.75s after audible content and protected chart/lyric endings.')
            except ValueError as exc:
                warnings.append(f'Trailing-silence inspection unavailable: {exc}')
    elif silent:
        audio_name = "song.wav"
        warnings.append("Silent practice audio included. No instrument sound was synthesized.")
    else:
        raise ValueError("Supply a backing audio file, or choose silent practice (--silent).")
    title = text_value(title or song.title)
    artist = text_value(artist or song.artist)
    year = text_value(year or "")
    if year and (not re.fullmatch(r"\d{4}", year) or not 1000 <= int(year) <= 9999):
        raise ValueError("Release year must contain four digits, or be blank.")
    last_tick = max(max(n.tick + n.duration for n in track.notes),
                    max((n.tick + n.duration for n in bass_track.notes), default=0) if bass_track else 0)
    end_tick = max(max(t + length for t, _, length in notes),
                   max((t + length for t, _, length in bass_notes), default=0)) + 4 * 480
    lyric_end = max((item.end_tick or item.tick for item in song.lyrics), default=0)
    seconds = max(0, song.seconds_at(max(last_tick, end_tick, lyric_end, song.end_tick + 4 * 480)) + 2 + chart_offset_ms / 1000)
    if trim_end is not None:
        seconds = trim_end + padding_seconds
    elif audio and not silent:
        # A short/incomplete score must not make the game end audible backing
        # prematurely. Only confirmed silence trimming may shorten the audio.
        try:
            from mutagen import File, MutagenError
            media = File(str(audio))
            duration = media.info.length if media is not None else None
            if duration is not None and math.isfinite(duration) and duration > 0:
                seconds = max(seconds, duration + padding_seconds)
        except (OSError, ValueError, MutagenError):
            pass
    metadata = {"name": title, "artist": artist, "charter": author_credit(author, tab_author), "diff_guitar": str(tier),
                "song_length": str(round(seconds * 1000)),
                "preview_start_time": str(round(padding_seconds * 1000)), "delay": str(chart_offset_ms)}
    if bass_tier is not None:
        metadata["diff_bass"] = str(bass_tier)
    if tab_author:
        metadata['tab_author'] = text_value(tab_author)
        metadata['tab_author_role'] = song.source_info.get('tab_author_role', 'provided credit')
    if song.source_info.get('kind') == 'Songsterr':
        for key, source_key in [('songsterr_id', 'song_id'), ('songsterr_revision', 'revision_id'), ('songsterr_url', 'url')]:
            metadata[key] = text_value(song.source_info.get(source_key, ''))
    provenance = {'format_version': 1, 'source': {**song.source_info, 'tab_author': tab_author},
                  'conversion': {'chtabber_version': __version__, 'author': author or '',
                    'lead_track_id': track.id, 'rhythm_track_id': rhythm_track_id, 'merge_mode': merge_mode,
                    'chart_profile': profile, 'hopo_mode': hopo_mode, 'lead_in_seconds': lead_in_seconds,
                    'chart_offset_ms': chart_offset_ms, 'sustain_beats': sustain_beats, 'sustain_gap_beats': sustain_gap_beats,
                    'max_chord': max_chord, 'technique_ranges': technique_ranges, 'chart_vocals': chart_vocals,
                    'vocal_track_id': vocal_track_id, 'trim_silence': trim_silence,
                    'generate_difficulties': generate_difficulties, 'difficulty_rating': tier,
                    'include_bass': bool(bass_notes), 'bass_track_id': bass_track.id if bass_notes and bass_track else None,
                    'bass_difficulty_rating': bass_tier}}
    if song.lyrics:
        metadata["lyrics"] = "True"
    if music_video:
        metadata['video']='video.webm'
        metadata['video_start_time']=str(video_offset_ms-round(padding_seconds*1000))
        provenance['conversion']['music_video']={'source_url':video_source_url,'offset_ms':video_offset_ms,
                                                'video_start_time':int(metadata['video_start_time'])}
        warnings.append('Bundled VP8 video.webm without its audio; video start compensates for start padding. Enable Song Videos in Clone Hero and review video alignment.')
    for key, value in (("album", album), ("year", year), ("genre", genre)):
        if value:
            metadata[key] = text_value(value)
    output.parent.mkdir(parents=True, exist_ok=True)
    chart = render_chart(song, notes, title, artist, audio_name, source_track=track, hopo_mode=hopo_mode, author=author,
                         lower_difficulties=lower, tab_author=tab_author,
                         bass_notes=bass_notes or None, bass_source_track=bass_track if bass_notes else None,
                         bass_lower_difficulties=bass_lower or None)
    provenance['conversion']['dense_beat_lines'] = dense_beat_lines
    provenance['conversion']['octave_doubles'] = octave_doubles
    if dense_beat_lines:
        chart, grid = dense_beat_grid(chart, song, notes + bass_notes)
        provenance['conversion']['beat_grid'] = grid
        metadata['chtabber_grid_subdivisions'] = str(grid['subdivisions_per_quarter'])
        metadata['chtabber_grid_tempo_multiplier'] = str(grid['tempo_multiplier'])
        warnings.append(f'Dense beat lines: {grid["subdivisions_per_quarter"]} per original quarter beat; note times, sustain times, and techniques retained. '
                        f'Presentation tempo multiplier: {grid["tempo_multiplier"]}.')
        if grid['limited_density']:
            warnings.append('Dense grid capped at 16 subdivisions; unquantized/irregular note positions can remain between lines.')
    published_folder = False
    # Stage on the output volume. Only publish a folder after the complete SNG
    # has been written, and clean up our own artifacts if publication fails.
    with tempfile.TemporaryDirectory(prefix=".chtabber-", dir=output.parent) as staging:
        staging = Path(staging)
        payload = staging / "song"
        payload.mkdir()
        (payload / "notes.chart").write_text(chart, encoding="utf-8")
        (payload / "song.ini").write_text("[song]\n" + "".join(f"{k} = {v}\n" for k, v in metadata.items()), encoding="utf-8")
        if song.source_info or tab_author or music_video or octave_doubles:
            (payload / 'chtabber-source.json').write_text(json.dumps(provenance, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
        if cover_art:
            prepare_art(Path(cover_art), payload / "album.jpg")
        if audio:
            if padding_seconds or trim_end is not None or audio.suffix.lower() in {'.m4a','.flac'}:
                if trim_end is not None:
                    pad_audio(audio, payload / audio_name, padding_seconds, trim_end=trim_end)
                else:
                    pad_audio(audio, payload / audio_name, padding_seconds)
            else:
                shutil.copyfile(audio, payload / audio_name)
                warnings.append("Backing audio is copied as supplied; check its alignment in Moonscraper.")
        else:
            _silence(payload / audio_name, seconds)
        if music_video:
            if progress:
                progress('Encoding optional music video to VP8 WebM… This can take a few minutes.')
            prepare_video(music_video,payload/'video.webm')
            if progress:
                progress('Packaging chart, audio, and music video…')
        package = staging / "output.sng"
        write_sng(package, metadata, {path.name: path for path in payload.iterdir() if path.name != "song.ini"})
        if overwrite:
            publish_overwrite(package, payload, output, staging)
            return ConversionResult(output.resolve(), folder.resolve(), len(notes), warnings, metadata, counts)
        try:
            # mkdir is exclusive; no existing output folder can be clobbered.
            folder.mkdir()
            published_folder = True
            for path in payload.iterdir():
                shutil.copyfile(path, folder / path.name)
            # Hard-link publication is atomic and fails if the destination exists.
            # Fall back to exclusive streaming copy on filesystems without links.
            try:
                output.hardlink_to(package)
            except FileExistsError:
                raise
            except OSError:
                created = False
                try:
                    with output.open("xb") as target, package.open("rb") as source:
                        created = True
                        shutil.copyfileobj(source, target)
                except BaseException:
                    if created:
                        output.unlink(missing_ok=True)
                    raise
        except BaseException:
            if published_folder:
                shutil.rmtree(folder)
            raise
    return ConversionResult(output.resolve(), folder.resolve(), len(notes), warnings, metadata, counts)
