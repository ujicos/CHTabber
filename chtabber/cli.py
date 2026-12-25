import argparse
from pathlib import Path
import sys

from .importers import load_song
from .songsterr import fetch_info, fetch_tab, rank_videos
from .workflow import export_song


def main(argv=None):
    parser = argparse.ArgumentParser(description="Convert notation or experimental audio transcription to Clone Hero five-fret guitar.")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("gui", help="Open the desktop app (also the default without arguments)")
    listing = sub.add_parser("tracks", help="List playable parts before converting")
    listing.add_argument("input", help="Local Guitar Pro/MIDI/audio file or Songsterr URL")
    lookup = sub.add_parser("info", help="Look up Songsterr artist, title, and linked recordings")
    lookup.add_argument("link")
    export = sub.add_parser("convert", help="Create .sng plus an editable song folder")
    export.add_argument("input", help="Local Guitar Pro/MIDI/audio file or Songsterr URL")
    export.add_argument('--audio-mode',choices=('melody','balanced','moderate','synth'),default='balanced',help='Experimental audio-only arrangement; synth follows harmonic changes with extreme Expert limits; moderate adds rhythmic accents')
    export.add_argument('--audio-bpm',type=float,help='Override estimated BPM for an audio-only import')
    export.add_argument("-o", "--output", type=Path, required=True, help="Base .sng path; app version and collision counter are added unless --overwrite is used")
    export.add_argument("--track", type=int, help="Track ID from 'tracks'; defaults to a named guitar part or first pitched part")
    audio = export.add_mutually_exclusive_group()
    audio.add_argument("--audio", type=Path, help="Backing .ogg/.opus/.mp3/.wav/.m4a/.flac")
    audio.add_argument("--silent", action="store_true", help="Include silent practice audio instead of a recording")
    audio.add_argument("--youtube", help="Retrieve this YouTube recording as MP3")
    export.add_argument("--songsterr", help="Use metadata and recording choices from this link with a local input")
    export.add_argument("--no-sync", action="store_true", help="Skip Songsterr measure sync; AI alignment still runs unless --no-auto-align is also set")
    export.add_argument('--no-auto-align', action='store_true', help='Disable automatic recording-offset and tempo-map checks')
    export.add_argument("--merge-rhythm", type=int, help="Rhythm track ID to combine with the selected lead part")
    export.add_argument("--merge-mode", choices=("blend", "gaps", "layer"), default="blend", help="Follow a musical part per phrase (default), fill only lead gaps, or explicitly layer every part")
    export.add_argument("--bass-track", type=int, help="Bass track ID for [ExpertDoubleBass]; auto-detected when a bass track exists")
    export.add_argument("--no-bass", action="store_true", help="Skip automatic bass chart export")
    export.add_argument("--lead-in-seconds", type=float, default=3.0, help="Shift chart and audio together to allow preparation (default: 3; 0 disables)")
    export.add_argument("--title")
    export.add_argument("--artist")
    export.add_argument("--author", "--charter", dest="author", help="Chart author; appends the current CHTabber version automatically")
    export.add_argument('--tab-author', help='Tab creator/revision-author credit; Songsterr fills this automatically')
    export.add_argument("--expert-only", action="store_true", help="Skip automatic Easy/Medium/Hard reductions")
    export.add_argument("--overwrite", action="store_true", help="Reuse the exact output name, replacing its package and chart folder; skips versioning")
    export.add_argument('--sng-directory', type=Path, help='Also export only the .sng to this Clone Hero charts folder; editable files stay beside --output')
    export.add_argument('--chart-profile', choices=('auto', 'guitar', 'technical', 'electronic', 'pop'), default='auto', help='Interpretation style; technical adds gameplay taps; auto follows genre')
    export.add_argument('--chart-vocals', action='store_true', help='Chart a pitched vocal melody, keeping breathing pauses empty and using lead in long gaps')
    export.add_argument('--vocal-track', type=int, help='Vocal melody track ID')
    export.add_argument('--no-trim-silence', action='store_true', help='Preserve long silent audio tails')
    grid = export.add_mutually_exclusive_group()
    grid.add_argument('--normal-beat-lines', dest='dense_beat_lines', action='store_false', help='Keep the source BPM and meter (default)')
    grid.add_argument('--dense-beat-lines', dest='dense_beat_lines', action='store_true', help='Optional presentation grid with extra subdivision lines')
    export.set_defaults(dense_beat_lines=False)
    export.add_argument('--octave-doubles',action='store_true',help='Author compact doubles for matching lower-octave melody repeats (optional gameplay choice)')
    video=export.add_mutually_exclusive_group()
    video.add_argument('--music-video',metavar='URL',help='Bundle this YouTube music video as video.webm, separately from backing audio')
    video.add_argument('--music-video-file',type=Path,help='Bundle a local music video after VP8 WebM conversion')
    video.add_argument('--bundle-video',action='store_true',help='Bundle the backing YouTube recording as video too')
    export.add_argument('--video-offset-ms',type=int,default=0,help='Positive skips into video; negative delays video; start padding is handled automatically')
    export.add_argument("--difficulty-rating", type=int, choices=range(7), help="Override estimated guitar intensity (0–6)")
    export.add_argument("--album")
    export.add_argument("--year")
    export.add_argument("--genre")
    export.add_argument("--cover-art", type=Path, help="Local JPEG, PNG, or WebP cover to embed")
    export.add_argument("--no-metadata", action="store_true", help="Skip automatic catalog artwork and album-tag lookup")
    export.add_argument("--no-lyrics", action="store_true", help="Exclude lyrics and skip synchronized lyric lookup")
    export.add_argument("--lyrics-file", type=Path, help="Timed .lrc file; overrides score and catalog lyrics")
    export.add_argument("--lyric-offset-ms", type=int, default=0, help="Shift lyrics only; positive means later")
    export.add_argument("--sustain-gap-beats", type=float, default=0.25, help="Clear space before the next attack (default: quarter beat)")
    export.add_argument("--chart-offset-ms", type=int, default=0, help="Positive makes notes later, negative earlier")
    export.add_argument("--hopo-mode", choices=("guitar", "source", "auto", "strum"), default="guitar", help="Guitar-aware inference (default), strict source markings, game automatic, or all strums")
    export.add_argument("--no-auto-sections", action="store_true", help="Keep source section labels without inferring practice sections and solos")
    export.add_argument("--technique-ranges", default="", help="Recording-time overrides, e.g. '3:06-3:30=tap, 20-25=hopo'")
    export.add_argument("--max-chord", type=int, choices=range(1, 6), default=3)
    export.add_argument("--sustain-beats", type=float, default=0.5, help="Minimum sustain in quarter-note beats (default: 0.5)")
    args = parser.parse_args(argv)
    if args.command in {None, "gui"}:
        from .gui import main as gui_main
        gui_main()
        return
    try:
        progress = lambda message: print(message, file=sys.stderr)
        if args.command == "info":
            info = fetch_info(args.link)
            print(f"{info.artist} — {info.title}\nSong: {info.song_id}; revision: {info.revision_id}")
            for video in info.videos:
                print(f"{video.label}: {video.url}")
            for warning in info.warnings:
                print(f"Note: {warning}")
            return
        remote = args.input.startswith(("https://", "http://", "www.songsterr.com/", "songsterr.com/"))
        info = fetch_info(args.input) if remote else None
        from .audio_chart import AUDIO_INPUTS
        audio_input = not remote and Path(args.input).suffix.lower() in AUDIO_INPUTS
        if audio_input:
            song=load_song(args.input,audio_mode=getattr(args,'audio_mode','balanced'),audio_bpm=getattr(args,'audio_bpm',None),progress=progress)
            if args.command=='convert' and not (args.audio or args.silent or args.youtube):
                args.audio=Path(args.input)
            if args.command=='convert' and args.chart_profile=='auto':
                args.chart_profile='electronic'
        else:
            song = fetch_tab(info, progress, include_lyrics=args.command == "convert" and not args.no_lyrics) if remote else load_song(args.input)
        if args.command == "tracks":
            print(f"{song.artist} — {song.title}")
            for track in song.tracks:
                kind = " [percussion; unavailable]" if track.percussion else ""
                print(f"{track.id:>3}  {track.name}: {len(track.notes)} notes{kind}")
            for track in song.vocal_tracks:
                print(f'{track.id:>3}  {track.name}: {len(track.notes)} vocal notes [--track / --merge-rhythm / --vocal-track]')
            for warning in song.warnings:
                print(f"Note: {warning}")
        else:
            if args.songsterr:
                if remote:
                    raise ValueError("Use --songsterr with a local file; the input already supplies a Songsterr link.")
                info = fetch_info(args.songsterr)
            youtube_url = args.youtube or ""
            if not (args.audio or args.silent or youtube_url) and info and info.videos:
                youtube_url = rank_videos(info.videos, song)[0].url
                progress(f"Selected Songsterr recording: {youtube_url}")
            result = export_song(args.input, args.output, song=song, info=info, youtube_url=youtube_url,
                                 use_sync=not args.no_sync, auto_align=not args.no_auto_align, progress=progress,
                                 auto_lyrics=not args.no_lyrics, lyrics_enabled=not args.no_lyrics,
                                 lyrics_file=args.lyrics_file, lyric_offset_ms=args.lyric_offset_ms,
                                 track_id=args.track, audio=args.audio, silent=args.silent,
                                 title=args.title or (info.title if info else None),
                                 artist=args.artist or (info.artist if info else None),
                                 author=args.author,
                                 tab_author=args.tab_author,
                                 auto_version=not args.overwrite, overwrite=args.overwrite,
                                 sng_directory=args.sng_directory,
                                 chart_profile=args.chart_profile, chart_vocals=args.chart_vocals,
                                 vocal_track_id=args.vocal_track, trim_silence=not args.no_trim_silence,
                                 dense_beat_lines=args.dense_beat_lines,
                                 octave_doubles=args.octave_doubles,
                                 bundle_video=bool(args.bundle_video or args.music_video or args.music_video_file),
                                 video_url=args.music_video or '',video_file=args.music_video_file,video_offset_ms=args.video_offset_ms,
                                 generate_difficulties=not args.expert_only, difficulty_rating=args.difficulty_rating,
                                 rhythm_track_id=args.merge_rhythm,
                                 include_bass=not args.no_bass, bass_track_id=args.bass_track,
                                 auto_metadata=not args.no_metadata, album=args.album, year=args.year, genre=args.genre,
                                 cover_art=args.cover_art, sustain_gap_beats=args.sustain_gap_beats, chart_offset_ms=args.chart_offset_ms,
                                 hopo_mode=args.hopo_mode,
                                 auto_sections=not args.no_auto_sections, technique_ranges=args.technique_ranges,
                                 merge_mode=args.merge_mode, lead_in_seconds=args.lead_in_seconds,
                                 max_chord=args.max_chord, sustain_beats=args.sustain_beats)
            print(f"Created: {result.package}\nEditable chart: {result.chart_folder}\nFret gems: {result.note_count}")
            for warning in result.warnings:
                print(f"Note: {warning}")
    except (ValueError, OSError) as exc:
        print(f"CHTabber: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
