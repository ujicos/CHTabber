"""Local desktop interface. Conversion runs off the Tk event thread."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from queue import Empty, Queue
import re
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .audio import search_recordings
from .importers import load_song
from .songsterr import fetch_info, fetch_tab, rank_videos
from .workflow import export_song
from .metadata import complete_metadata, search_metadata, retrieve_art, normalized
from . import __version__
from .preferences import Preferences


class App:
    def __init__(self, root, preferences_path=None):
        self.root = root
        self.preferences = Preferences(preferences_path)
        saved = self.preferences.load()
        self.preference_timer = None
        self.song = None
        self.source = None
        self.info = None
        self.videos = []
        self.progress = Queue()
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.future = None
        root.title(f"CHTabber {__version__} · Guitar Pro / Songsterr / MIDI")
        root.geometry("1000x850")
        root.minsize(960, 780)
        root.protocol("WM_DELETE_WINDOW", self.close)
        style = ttk.Style(root)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        style.configure("Title.TLabel", font=("Segoe UI", 22, "bold"))
        style.configure("Sub.TLabel", font=("Segoe UI", 10))
        frame = ttk.Frame(root, padding=24)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(1, weight=1)
        ttk.Label(frame, text="CHTabber", style="Title.TLabel").grid(row=0, column=0, columnspan=3, sticky="w")
        ttk.Label(frame, text="Turn a guitar part into an editable five-fret starting chart.",
                  style="Sub.TLabel").grid(row=1, column=0, columnspan=3, sticky="w", pady=(0, 18))
        self.input = tk.StringVar()
        self.audio = tk.StringVar()
        self.output = tk.StringVar()
        self.sng_directory = tk.StringVar(value=saved.get('sng_directory', ''))
        self.title = tk.StringVar()
        self.artist = tk.StringVar()
        self.author = tk.StringVar(value=saved.get('author', ''))
        self.tab_author = tk.StringVar()
        self.overwrite = tk.BooleanVar(value=False)
        self.chart_profile = tk.StringVar(value='Automatic')
        self.chart_vocals = tk.BooleanVar(value=False)
        self.vocal_status = tk.StringVar(value='Import a score to load vocal melodies.')
        self.trim_silence = tk.BooleanVar(value=True)
        self.dense_beat_lines = tk.BooleanVar(value=False)
        self.octave_doubles = tk.BooleanVar(value=False)
        self.audio_import_mode = tk.StringVar(value='Balanced')
        self.audio_bpm = tk.StringVar(value='')
        self.generate_difficulties = tk.BooleanVar(value=True)
        self.difficulty_rating = tk.StringVar(value="Automatic")
        self.silent = tk.BooleanVar(value=False)
        self.chord = tk.StringVar(value="3")
        self.sustain = tk.StringVar(value="0.5")
        self.link = tk.StringVar()
        self.youtube = tk.StringVar()
        self.bundle_video = tk.BooleanVar(value=False)
        self.music_video_url = tk.StringVar()
        self.music_video_file = tk.StringVar()
        self.video_offset = tk.StringVar(value='0')
        self.merge = tk.BooleanVar(value=False)
        self.merge_mode = tk.StringVar(value="Follow musical part")
        self.include_bass = tk.BooleanVar(value=True)
        self.use_sync = tk.BooleanVar(value=True)
        self.auto_align = tk.BooleanVar(value=True)
        self.auto_metadata = tk.BooleanVar(value=True)
        self.album = tk.StringVar()
        self.year = tk.StringVar()
        self.genre = tk.StringVar()
        self.cover_art = tk.StringVar()
        self.sustain_gap = tk.StringVar(value="0.25")
        self.chart_offset = tk.StringVar(value="0")
        self.hopo_mode = tk.StringVar(value="Guitar-aware")
        self.auto_sections = tk.BooleanVar(value=True)
        self.technique_ranges = tk.StringVar()
        self.lead_in = tk.StringVar(value="3")
        self.lyrics_enabled = tk.BooleanVar(value=True)
        self.auto_lyrics = tk.BooleanVar(value=True)
        self.lyrics_file = tk.StringVar()
        self.lyric_offset = tk.StringVar(value="0")
        self.metadata_query = None
        self.metadata_matches = []
        self.controls = []
        self.notebook = ttk.Notebook(frame)
        self.notebook.grid(row=2, column=0, columnspan=3, sticky="nsew")
        song_page = ttk.Frame(self.notebook, padding=14)
        audio_page = ttk.Frame(self.notebook, padding=14)
        metadata_page = ttk.Frame(self.notebook, padding=14)
        guitar_page = ttk.Frame(self.notebook, padding=14)
        lyrics_page = ttk.Frame(self.notebook, padding=14)
        difficulty_page = ttk.Frame(self.notebook, padding=14)
        self.notebook.add(song_page, text="1 · Song & guitar parts")
        self.notebook.add(audio_page, text="2 · Audio & export")
        audio_import_page = ttk.Frame(self.notebook,padding=14)
        audio_import_page.columnconfigure(1,weight=1)
        self.notebook.add(audio_import_page,text='Audio-only')
        ttk.Label(audio_import_page,text='Experimental audio-only charting',style='Title.TLabel').grid(row=0,column=0,columnspan=3,sticky='w',pady=12)
        ttk.Label(audio_import_page,text='Import an M4A, MP3, WAV, OGG, Opus or FLAC recording with Browse.\n'
                  'Basic Pitch runs locally; your audio is not uploaded. First transcription can take a few minutes.\n'
                  'Full mixes confuse instruments and harmonics: this is a playable arrangement, not an exact tab.\n\n'
                  'Melody favors pitched events. Balanced adds selected accents.\n'
                  'Moderate accents limits rapid bursts. Synth follows harmonic changes with extreme Expert limits.\n'
                  'Estimated BPM can be half/double-time; enter an override and re-analyze if needed.',wraplength=750).grid(row=1,column=0,columnspan=3,sticky='w',pady=12)
        ttk.Label(audio_import_page,text='Arrangement').grid(row=2,column=0,sticky='w')
        audio_style=ttk.Combobox(audio_import_page,textvariable=self.audio_import_mode,values=('Melody','Balanced','Moderate accents','Synth (extreme Expert)'),state='readonly')
        audio_style.grid(row=2,column=1,columnspan=2,sticky='ew',pady=8)
        self.controls.append((audio_style,'readonly'))
        self.field(audio_import_page,3,'BPM override (optional)',self.audio_bpm)
        reanalyze=ttk.Button(audio_import_page,text='Re-analyze selected audio',command=self.reanalyze_audio)
        reanalyze.grid(row=4,column=0,columnspan=3,sticky='w',pady=12)
        self.controls.append((reanalyze,'normal'))
        video_page = ttk.Frame(self.notebook,padding=14)
        video_page.columnconfigure(1,weight=1)
        self.notebook.add(video_page,text='Music video')
        bundle=ttk.Checkbutton(video_page,text='Bundle music video',variable=self.bundle_video)
        bundle.grid(row=0,column=0,columnspan=3,sticky='w',pady=10)
        self.controls.append((bundle,'normal'))
        self.field(video_page,1,'Video YouTube URL',self.music_video_url)
        self.field(video_page,2,'Or local video',self.music_video_file,self.browse_music_video)
        self.field(video_page,3,'Video offset (ms)',self.video_offset)
        ttk.Label(video_page,text='Choose a video URL or a local file. Leave both blank to use the backing YouTube URL.\n'
                  'Only the selected video is downloaded; playlist/radio parameters are ignored.\n\n'
                  'Exports video.webm (VP8, up to 720p/30 fps) into the package and editable folder.\n'
                  'Video sound is removed, so your selected backing audio remains the soundtrack.\n'
                  'Start padding is accounted for automatically. Positive video offset skips forward\n'
                  'into the clip; negative delays it further. A different music-video edit may need adjustment.\n\n'
                  'Enable Settings → Gameplay → Song Videos in Clone Hero after rescanning.\n'
                  'Video downloads and encoding make exports larger and take longer.',
                  wraplength=850).grid(row=4,column=0,columnspan=3,sticky='w',pady=14)
        self.notebook.add(metadata_page, text="3 · Artwork & tags")
        self.notebook.add(guitar_page, text="4 · Guitar logic")
        self.notebook.add(lyrics_page, text="5 · Lyrics")
        self.notebook.add(difficulty_page, text="6 · Difficulties")
        arrangement_page = ttk.Frame(self.notebook, padding=14)
        self.notebook.add(arrangement_page, text='7 · Arrangement')
        arrangement_page.columnconfigure(1, weight=1)
        ttk.Label(arrangement_page, text='Chart profile').grid(row=0, column=0, sticky='w', pady=8)
        profile = ttk.Combobox(arrangement_page, textvariable=self.chart_profile,
                              values=('Automatic', 'Guitar / rock / metal', 'Technical guitar', 'Electronic / synth', 'Pop / vocal'), state='readonly')
        profile.grid(row=0, column=1, columnspan=2, sticky='ew')
        self.controls.append((profile, 'readonly'))
        vocals = ttk.Checkbutton(arrangement_page, text='Chart vocals to guitar?', variable=self.chart_vocals)
        vocals.grid(row=1, column=0, columnspan=3, sticky='w', pady=12)
        self.controls.append((vocals, 'normal'))
        ttk.Label(arrangement_page, text='Vocal melody').grid(row=2, column=0, sticky='w', pady=8)
        vocal_picker=ttk.Frame(arrangement_page)
        vocal_picker.grid(row=2,column=1,columnspan=2,sticky='ew')
        vocal_picker.columnconfigure(0,weight=1)
        self.vocal_choices = ttk.Combobox(vocal_picker, state='readonly')
        self.vocal_choices.grid(row=0, column=0, sticky='ew')
        self.controls.append((self.vocal_choices, 'readonly'))
        reload_vocals=ttk.Button(vocal_picker,text='Reload Songsterr tab',command=self.reload_songsterr)
        reload_vocals.grid(row=0,column=1,padx=(8,0))
        self.controls.append((reload_vocals,'normal'))
        ttk.Label(vocal_picker,textvariable=self.vocal_status,wraplength=580).grid(row=1,column=0,columnspan=2,sticky='w',pady=(4,0))
        ttk.Label(arrangement_page, text='Vocals require a pitched vocal part in the tab, GP, or MIDI.\n'
                  'Lyrics alone and a backing recording do not provide vocal note pitches.\n'
                  'Short breathing pauses stay empty. Gaps of two seconds or more use lead.\n\n'
                  'Automatic follows the genre tag. Electronic and Pop interpret fret positions\n'
                  'as melody pitches, without guitar open-fret or physical tapping assumptions.\n'
                  'You can select any pitched synth/melody part in Song & guitar parts.\n\n'
                  'Technical guitar adds gameplay taps to qualifying continuous lead figures.\n'
                  'G/Y/O is discouraged in every profile; genuine chord changes still matter.',
                  wraplength=690).grid(row=3, column=0, columnspan=3, sticky='w', pady=12)
        trim = ttk.Checkbutton(arrangement_page, text='Trim long silent audio endings', variable=self.trim_silence)
        trim.grid(row=4, column=0, columnspan=3, sticky='w', pady=12)
        self.controls.append((trim, 'normal'))
        ttk.Label(arrangement_page, text='Only trailing silence below -55 dB for at least 5 seconds is eligible.\n'
                  'Keeps a tail buffer and never cuts charted notes or lyric endings.',
                  wraplength=690).grid(row=5, column=0, columnspan=3, sticky='w', pady=6)
        grid = ttk.Checkbutton(arrangement_page, text='Denser beat lines (keep note timing)', variable=self.dense_beat_lines)
        grid.grid(row=6,column=0,columnspan=3,sticky='w',pady=8)
        self.controls.append((grid,'normal'))
        doubles = ttk.Checkbutton(arrangement_page, text='Compact doubles for lower-octave repeats (gameplay choice)', variable=self.octave_doubles)
        doubles.grid(row=7,column=0,columnspan=3,sticky='w',pady=8)
        self.controls.append((doubles,'normal'))
        for page in (song_page, audio_page, metadata_page, guitar_page, lyrics_page, difficulty_page):
            page.columnconfigure(1, weight=1)
        reduction = ttk.Checkbutton(difficulty_page, text="Generate Easy, Medium, and Hard from Expert", variable=self.generate_difficulties)
        reduction.grid(row=0, column=0, columnspan=3, sticky="w", pady=10)
        self.controls.append((reduction, "normal"))
        ttk.Label(difficulty_page, text="Guitar intensity (0–6)").grid(row=1, column=0, sticky="w", padx=(0, 16), pady=8)
        rating = ttk.Combobox(difficulty_page, textvariable=self.difficulty_rating,
                             values=("Automatic", "0", "1", "2", "3", "4", "5", "6"), state="readonly")
        rating.grid(row=1, column=1, columnspan=2, sticky="ew")
        self.controls.append((rating, "readonly"))
        ttk.Label(difficulty_page, text="Automatic estimates the song-list rating from Expert note density,\n"
                  "four-second bursts, chords, and rapid fret changes. You can override it.\n\n"
                  "Easy: slower rhythm, three fret colors, single notes.\n"
                  "Medium: reduced rhythm, four colors, up to two-note chords.\n"
                  "Hard: reduced rhythm, all five colors, up to two-note chords.\n"
                  "Open notes remain open on every level.\n\n"
                  "Expert keeps the original detailed chart. Lower difficulties are approximate\n"
                  "reductions and need human review. The export log shows the rating and counts.",
                  wraplength=690).grid(row=2, column=0, columnspan=3, sticky="w", pady=14)
        for row, label, variable in ((0, "Include lyrics in the chart", self.lyrics_enabled),
                                     (1, "Look up synchronized lyrics if the score has none", self.auto_lyrics)):
            control = ttk.Checkbutton(lyrics_page, text=label, variable=variable)
            control.grid(row=row, column=0, columnspan=3, sticky="w", pady=10)
            self.controls.append((control, "normal"))
        self.field(lyrics_page, 2, "Timed LRC file", self.lyrics_file, self.browse_lyrics)
        self.field(lyrics_page, 3, "Lyric offset (ms)", self.lyric_offset)
        ttk.Label(lyrics_page, text="A local LRC file overrides imported lyrics. Otherwise, use the score's vocal\n"
                  "lyrics first, then search for a matching synchronized version on LRCLIB.\n\n"
                  "Positive lyric offset moves words later; negative moves them earlier.\n"
                  "Start padding and chart offset are handled automatically.\n\n"
                  "Score vocal timing can need adjustment for the selected recording.\n"
                  "Plain text without timestamps is not assigned guessed timings.",
                  wraplength=690).grid(row=4, column=0, columnspan=3, sticky="w", pady=14)
        self.field(song_page, 0, "Songsterr link", self.link)
        actions = ttk.Frame(song_page)
        actions.grid(row=1, column=1, columnspan=2, sticky="w", pady=(0, 8))
        for label, action in [("Import tab + info", self.import_link), ("Use info for local file", self.lookup_info)]:
            button = ttk.Button(actions, text=label, command=action)
            button.pack(side="left", padx=(0, 8))
            self.controls.append((button, "normal"))
        self.field(song_page, 2, "GP / GP5 / MIDI", self.input, self.browse_input, readonly=True)
        ttk.Label(song_page, text="Lead guitar part").grid(row=3, column=0, sticky="w", padx=(0, 16), pady=8)
        self.tracks = ttk.Combobox(song_page, state="readonly")
        self.tracks.bind('<<ComboboxSelected>>',self.sync_main_vocal_choice)
        self.tracks.grid(row=3, column=1, columnspan=2, sticky="ew")
        self.controls.append((self.tracks, "readonly"))
        merge = ttk.Checkbutton(song_page, text="Merge lead + rhythm", variable=self.merge)
        merge.grid(row=4, column=1, columnspan=2, sticky="w", pady=8)
        self.controls.append((merge, "normal"))
        ttk.Label(song_page, text="Rhythm part").grid(row=5, column=0, sticky="w", pady=8)
        self.rhythm = ttk.Combobox(song_page, state="readonly")
        self.rhythm.grid(row=5, column=1, columnspan=2, sticky="ew")
        self.controls.append((self.rhythm, "readonly"))
        ttk.Label(song_page, text="Merge style").grid(row=6, column=0, sticky="w", pady=8)
        merge_style = ttk.Combobox(song_page, textvariable=self.merge_mode, values=("Follow musical part", "Fill lead gaps", "Layer both parts"), state="readonly")
        merge_style.grid(row=6, column=1, columnspan=2, sticky="ew")
        self.controls.append((merge_style, "readonly"))
        bass_toggle = ttk.Checkbutton(song_page, text="Include bass chart", variable=self.include_bass)
        bass_toggle.grid(row=7, column=1, columnspan=2, sticky="w", pady=8)
        self.controls.append((bass_toggle, "normal"))
        ttk.Label(song_page, text="Bass part").grid(row=8, column=0, sticky="w", pady=8)
        self.bass = ttk.Combobox(song_page, state="readonly")
        self.bass.grid(row=8, column=1, columnspan=2, sticky="ew")
        self.controls.append((self.bass, "readonly"))
        self.field(song_page, 9, "Song title", self.title)
        self.field(song_page, 10, "Artist", self.artist)
        ttk.Label(song_page, text="Import a Songsterr tab directly, or browse to your own Guitar Pro/MIDI file.\n"
                  "Use info for local file keeps your notes and fills artist, title, and recording choices.",
                  wraplength=700).grid(row=11, column=0, columnspan=3, sticky="w", pady=12)
        ttk.Label(audio_page, text="Recording").grid(row=0, column=0, sticky="w", pady=8)
        self.recordings = ttk.Combobox(audio_page, state="readonly")
        self.recordings.grid(row=0, column=1, sticky="ew")
        self.recordings.bind("<<ComboboxSelected>>", self.select_recording)
        self.controls.append((self.recordings, "readonly"))
        search = ttk.Button(audio_page, text="Find audio…", command=self.find_audio)
        search.grid(row=0, column=2, padx=(8, 0))
        self.controls.append((search, "normal"))
        self.field(audio_page, 1, "YouTube URL", self.youtube)
        ttk.Label(audio_page, text="The selected video will be retrieved as MP3 when you export.",
                  wraplength=650).grid(row=2, column=1, columnspan=2, sticky="w")
        sync = ttk.Checkbutton(audio_page, text="Apply Songsterr measure sync when available", variable=self.use_sync)
        sync.grid(row=3, column=1, columnspan=2, sticky="w", pady=8)
        self.controls.append((sync, "normal"))
        alignment = ttk.Checkbutton(audio_page, text='AI align audio and tempo changes (when measure sync is unavailable)', variable=self.auto_align)
        alignment.grid(row=14, column=0, columnspan=3, sticky='w', pady=8)
        self.controls.append((alignment, 'normal'))
        self.field(audio_page, 4, "Or local audio", self.audio, self.browse_audio)
        silent = ttk.Checkbutton(audio_page, text="Use silent practice audio (no instrument sound)", variable=self.silent)
        silent.grid(row=5, column=1, columnspan=2, sticky="w", pady=(2, 10))
        self.controls.append((silent, "normal"))
        self.field(audio_page, 6, "Save .sng as", self.output, self.browse_output)
        self.field(audio_page, 13, 'Export .sng to', self.sng_directory, self.browse_sng_directory)
        overwrite_box = ttk.Checkbutton(audio_page, text="Overwrite existing output (skip automatic versioning)", variable=self.overwrite)
        overwrite_box.grid(row=12, column=0, columnspan=3, sticky="w", pady=8)
        self.controls.append((overwrite_box, "normal"))
        ttk.Label(audio_page, text="Maximum chord").grid(row=7, column=0, sticky="w", pady=8)
        chord = ttk.Combobox(audio_page, textvariable=self.chord, values=(1, 2, 3, 4, 5), state="readonly", width=5)
        chord.grid(row=7, column=1, sticky="w")
        self.controls.append((chord, "readonly"))
        ttk.Label(audio_page, text="Minimum sustain\n(quarter-note beats)").grid(row=8, column=0, sticky="w", pady=8)
        sustain = ttk.Entry(audio_page, textvariable=self.sustain, width=8)
        sustain.grid(row=8, column=1, sticky="w")
        self.controls.append((sustain, "normal"))
        ttk.Label(audio_page, text="Sustain gap (beats)").grid(row=9, column=0, sticky="w", pady=8)
        gap = ttk.Entry(audio_page, textvariable=self.sustain_gap, width=8)
        gap.grid(row=9, column=1, sticky="w")
        self.controls.append((gap, "normal"))
        ttk.Label(audio_page, text="Chart offset (ms)").grid(row=10, column=0, sticky="w", pady=8)
        offset = ttk.Entry(audio_page, textvariable=self.chart_offset, width=8)
        offset.grid(row=10, column=1, sticky="w")
        self.controls.append((offset, "normal"))
        ttk.Label(audio_page, text="Positive offset moves notes later; negative moves notes earlier.").grid(row=11, column=1, columnspan=2, sticky="w")
        ttk.Label(guitar_page, text="Technique behavior").grid(row=0, column=0, sticky="w", pady=8)
        hopo = ttk.Combobox(guitar_page, textvariable=self.hopo_mode, values=("Guitar-aware", "Follow tab", "Game automatic", "All strums"), state="readonly", width=20)
        hopo.grid(row=0, column=1, sticky="w")
        self.controls.append((hopo, "readonly"))
        ttk.Label(guitar_page, text="Guitar-aware preserves marked techniques and fills convincing legato/tapping\n"
                  "patterns in incomplete tabs. Follow tab uses only imported technique markings.",
                  wraplength=690).grid(row=1, column=0, columnspan=3, sticky="w", pady=12)
        sections = ttk.Checkbutton(guitar_page, text="Infer practice sections and solo ranges; preserve source labels", variable=self.auto_sections)
        sections.grid(row=2, column=0, columnspan=3, sticky="w", pady=10)
        self.controls.append((sections, "normal"))
        self.field(guitar_page, 3, "Technique ranges", self.technique_ranges)
        ttk.Label(guitar_page, text="Optional recording times, for example: 3:06-3:30=tap, 20-25=hopo\n"
                  "Times refer to the original recording, before start padding.\n"
                  "Modes: tap, hopo, strum. These explicit ranges override the technique mode.\n\n"
                  "Source fret 0 stays open. Changed notes and chord shapes keep visible fret switches.\n"
                  "Inferred practice labels and solo ranges are suggestions for chart review.",
                  wraplength=690).grid(row=4, column=0, columnspan=3, sticky="w", pady=12)
        self.field(guitar_page, 5, "Start padding (sec)", self.lead_in)
        ttk.Label(guitar_page, text="Default: 3 seconds to get ready. Audio and chart shift together.\n"
                  "Use 0 to keep the original start. Padded audio is exported as Ogg.",
                  wraplength=690).grid(row=6, column=0, columnspan=3, sticky="w", pady=10)
        auto = ttk.Checkbutton(metadata_page, text="Automatically retrieve missing artwork & album tags when exporting", variable=self.auto_metadata)
        auto.grid(row=0, column=0, columnspan=3, sticky="w", pady=8)
        self.controls.append((auto, "normal"))
        button = ttk.Button(metadata_page, text="Find artwork & tags…", command=self.find_metadata)
        button.grid(row=1, column=1, columnspan=2, sticky="w", pady=8)
        self.controls.append((button, "normal"))
        ttk.Label(metadata_page, text="Catalog match").grid(row=2, column=0, sticky="w", pady=8)
        self.metadata_choices = ttk.Combobox(metadata_page, state="readonly")
        self.metadata_choices.grid(row=2, column=1, columnspan=2, sticky="ew")
        self.metadata_choices.bind("<<ComboboxSelected>>", self.select_metadata)
        self.controls.append((self.metadata_choices, "readonly"))
        self.field(metadata_page, 3, "Album", self.album)
        self.field(metadata_page, 4, "Release year", self.year)
        self.field(metadata_page, 5, "Genre", self.genre)
        self.field(metadata_page, 6, "Cover image", self.cover_art, self.browse_art)
        self.art_preview = ttk.Label(metadata_page, text="The cover will be embedded as album.jpg.")
        self.art_preview.grid(row=7, column=0, columnspan=3, pady=10)
        self.field(metadata_page, 8, "Chart author", self.author)
        self.field(metadata_page, 10, 'Tab revision author', self.tab_author)
        ttk.Label(metadata_page, text=f"Author credits automatically append (CHTabber v{__version__}).",
                  wraplength=690).grid(row=9, column=0, columnspan=3, sticky="w", pady=8)
        ttk.Label(frame, text="Exports guitar difficulties, a .sng package, and an editable song folder.\n"
                  "Review fret patterns and audio sync in Moonscraper before playing.",
                  wraplength=700).grid(row=3, column=0, columnspan=3, sticky="w", pady=14)
        self.button = ttk.Button(frame, text="Create chart + .sng", command=self.export)
        self.button.grid(row=4, column=0, columnspan=3, sticky="ew", pady=(0, 12))
        self.controls.append((self.button, "normal"))
        self.status = tk.Text(frame, height=7, wrap="word", font=("Segoe UI", 10), state="disabled")
        self.status.grid(row=5, column=0, columnspan=3, sticky="nsew")
        frame.rowconfigure(5, weight=1)
        self.set_status("Paste a Songsterr link or choose a .gp, .gp5, or MIDI file to start.")
        self.title.trace_add("write", self.invalidate_metadata)
        self.artist.trace_add("write", self.invalidate_metadata)
        self.author.trace_add('write', self.queue_preferences)
        self.sng_directory.trace_add('write', self.queue_preferences)

    def queue_preferences(self, *args):
        if self.preference_timer is not None:
            self.root.after_cancel(self.preference_timer)
        self.preference_timer = self.root.after(400, self.save_preferences)

    def save_preferences(self):
        if self.preference_timer is not None:
            self.root.after_cancel(self.preference_timer)
            self.preference_timer = None
        try:
            self.preferences.save(author=self.author.get(), sng_directory=self.sng_directory.get())
        except OSError as exc:
            self.set_status(f'Could not remember author/export folder: {exc}')

    def invalidate_metadata(self, *args):
        query = (normalized(self.artist.get()), normalized(self.title.get()))
        if self.metadata_query is not None and self.metadata_query != query:
            self.metadata_query = None
            for variable in (self.album, self.year, self.genre, self.cover_art):
                variable.set("")
            self.metadata_matches = []
            self.metadata_choices["values"] = ()
            self.metadata_choices.set("")
            self.art_preview.configure(image="", text="The cover will be embedded as album.jpg.")
            self.art_preview.image = None

    def field(self, parent, row, label, variable, browse=None, readonly=False):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", padx=(0, 16), pady=8)
        entry = ttk.Entry(parent, textvariable=variable, state="readonly" if readonly else "normal")
        entry.grid(row=row, column=1, columnspan=1 if browse else 2, sticky="ew")
        self.controls.append((entry, "readonly" if readonly else "normal"))
        if browse:
            button = ttk.Button(parent, text="Browse…", command=browse)
            button.grid(row=row, column=2, padx=(8, 0))
            self.controls.append((button, "normal"))

    def set_status(self, text):
        self.status.configure(state="normal")
        self.status.delete("1.0", "end")
        self.status.insert("1.0", text)
        self.status.configure(state="disabled")

    def busy(self, value):
        for control, state in self.controls:
            control.configure(state="disabled" if value else state)

    def run(self, job, done):
        self.busy(True)
        self.future = self.executor.submit(job)

        def poll():
            latest = None
            try:
                while True:
                    latest = self.progress.get_nowait()
            except Empty:
                pass
            if latest:
                self.set_status(latest)
            if not self.future.done():
                self.root.after(100, poll)
                return
            self.busy(False)
            try:
                done(self.future.result())
            except Exception as exc:
                self.set_status(str(exc))
                messagebox.showerror("CHTabber", str(exc), parent=self.root)
        self.root.after(100, poll)

    def browse_input(self):
        path = filedialog.askopenfilename(filetypes=[("Notation or audio", "*.gp *.gp5 *.mid *.midi *.m4a *.mp3 *.wav *.ogg *.opus *.flac")])
        if not path:
            return
        self.import_local(path)

    def reanalyze_audio(self):
        from .audio_chart import AUDIO_INPUTS
        if not self.source or Path(self.source).suffix.lower() not in AUDIO_INPUTS:
            self.set_status('Choose an audio recording with Browse first.')
            return
        self.import_local(self.source)

    def import_local(self,path):
        from .audio_chart import AUDIO_INPUTS
        is_audio=Path(path).suffix.lower() in AUDIO_INPUTS
        options={}
        if is_audio:
            try:
                bpm=float(self.audio_bpm.get()) if self.audio_bpm.get().strip() else None
            except ValueError:
                self.set_status('Audio BPM must be a number, or blank for estimation.')
                return
            options={'audio_mode':{'Melody':'melody','Balanced':'balanced','Moderate accents':'moderate','Synth (extreme Expert)':'synth'}[self.audio_import_mode.get()],
                     'audio_bpm':bpm,'progress':self.progress.put}
        self.song = None
        self.source = Path(path)
        self.info = None
        self.set_videos([])
        self.audio.set("")
        self.input.set(path)
        self.tracks.set("")
        self.tracks["values"] = ()
        self.set_status("Reading notes and tempo map…")

        def done(song):
            self.set_song(song)
            self.output.set(str(self.source.with_name(self.source.stem + "-CH.sng")))
            self.set_status("Ready. Choose a backing recording or enable silent practice.\n" + "\n".join(song.warnings))
            if is_audio:
                self.audio.set(str(path))
                self.chart_profile.set('Electronic / synth')
                self.hopo_mode.set('Game automatic')
                self.chord.set('3' if song.source_info.get('audio_arrangement')=='synth' else '2')
                self.silent.set(False)
                tags=song.source_info.get('audio_tags',{})
                self.album.set(tags.get('album',''))
                self.year.set(tags.get('date','')[:4])
                self.genre.set(tags.get('genre') or 'Electronic')
                art=song.source_info.get('cover_art')
                if art:
                    self.cover_art.set(art)
                    self.show_art(art)
                self.set_status('Ready: the original recording is selected as backing audio.\n'+'\n'.join(song.warnings))
        self.run(lambda: load_song(path,**options), done)

    def set_song(self, song):
        self.song = song
        self.bundle_video.set(False)
        self.music_video_url.set('')
        self.music_video_file.set('')
        self.video_offset.set('0')
        self.tab_author.set(song.source_info.get('tab_author', ''))
        voices=[t for t in song.vocal_tracks if t.notes]
        self.vocal_choices['values'] = [f'{t.id}. {t.name or "Vocal melody"} — {len(t.notes)} {"note" if len(t.notes)==1 else "notes"}' for t in voices]
        note_count=sum(len(t.notes) for t in voices)
        self.vocal_status.set(f'{len(voices)} vocal {"melody" if len(voices)==1 else "melodies"}, {note_count} {"note" if note_count==1 else "notes"} loaded.' if voices else
                              'No pitched vocal melody loaded. Check import warnings or reload the Songsterr tab.')
        self.vocal_choices.set('')
        if self.vocal_choices['values']:
            self.vocal_choices.current(0)
        self.chart_vocals.set(False)
        self.album.set("")
        self.year.set("")
        self.genre.set("")
        self.cover_art.set("")
        self.metadata_query = None
        self.metadata_matches = []
        self.technique_ranges.set("")
        self.lyrics_file.set("")
        self.lyric_offset.set("0")
        self.difficulty_rating.set("Automatic")
        self.metadata_choices["values"] = ()
        self.metadata_choices.set("")
        self.art_preview.configure(image="", text="The cover will be embedded as album.jpg.")
        self.art_preview.image = None
        from .model import playable_tracks
        self.playable = playable_tracks(song)
        if self.playable and all(t.role=='vocal' for t in self.playable):
            self.chart_vocals.set(True)
        if not self.playable:
            self.song = None
            raise ValueError("No playable guitar parts were found.")
        labels = [f"{t.id}. {t.name}{' [vocal melody]' if t.role=='vocal' else ''} — {len(t.notes)} notes" for t in self.playable]
        self.tracks["values"] = labels
        self.rhythm["values"] = labels
        self.bass["values"] = labels
        preferred = next((i for i, t in enumerate(self.playable) if t.id == song.preferred_track_id), None)
        if preferred is None:
            preferred = next((i for i, t in enumerate(self.playable) if t.role!='vocal' and "lead" in t.name.lower()), None)
        if preferred is None:
            preferred = next((i for i, t in enumerate(self.playable) if t.role!='vocal' and "guitar" in t.name.lower()),
                             next((i for i,t in enumerate(self.playable) if t.role!='vocal'),0))
        self.tracks.current(preferred)
        self.sync_main_vocal_choice()
        secondary = next((i for i, t in enumerate(self.playable) if i != preferred and "rhythm" in t.name.lower()),
                         next((i for i in range(len(self.playable)) if i != preferred), preferred))
        self.rhythm.current(secondary)
        from .merge import uncovered_guitar_sections
        from .model import is_bass_track
        backing=self.playable[secondary]
        self.merge.set(secondary!=preferred and bool(re.search(r'rhythm|guitar',backing.name,re.I))
                       and bool(uncovered_guitar_sections(song,self.playable[preferred],backing)))
        bass_index = next((i for i, t in enumerate(self.playable) if i != preferred and is_bass_track(t)), None)
        if bass_index is not None:
            self.bass.current(bass_index)
            self.include_bass.set(True)
        else:
            self.bass.set("")
            self.include_bass.set(False)
        self.title.set(song.title)
        self.artist.set(song.artist)

    def sync_main_vocal_choice(self, event=None):
        index=self.tracks.current()
        if not self.song or index<0 or index>=len(self.playable):
            return
        selected=self.playable[index]
        if selected.role=='vocal':
            voices=[track for track in self.song.vocal_tracks if track.notes]
            match=next((i for i,track in enumerate(voices) if track.id==selected.id),None)
            if match is not None:
                self.vocal_choices.current(match)

    def show_art(self, path):
        from PIL import Image, ImageTk
        with Image.open(path) as source:
            if source.width * source.height > 25_000_000:
                raise ValueError("Choose cover art smaller than 25 megapixels.")
            source.thumbnail((160, 160))
            photo = ImageTk.PhotoImage(source.copy(), master=self.root)
        self.art_preview.configure(image=photo, text="")
        self.art_preview.image = photo

    def browse_art(self):
        path = filedialog.askopenfilename(filetypes=[("Cover image", "*.jpg *.jpeg *.png *.webp")])
        if path:
            try:
                self.show_art(path)
                self.cover_art.set(path)
            except (OSError, ValueError) as exc:
                messagebox.showerror("CHTabber", str(exc), parent=self.root)

    def find_metadata(self):
        artist, title = self.artist.get(), self.title.get()
        self.set_status("Searching album artwork and release details…")

        def done(matches):
            self.metadata_matches = matches
            self.metadata_choices["values"] = [match.label for match in matches]
            self.metadata_choices.current(0)
            self.metadata_query = (normalized(artist), normalized(title))
            self.select_metadata()
        self.run(lambda: search_metadata(artist, title), done)

    def select_metadata(self, event=None):
        index = self.metadata_choices.current()
        if not 0 <= index < len(self.metadata_matches):
            return
        match = self.metadata_matches[index]
        query = (normalized(self.artist.get()), normalized(self.title.get()))
        self.set_status("Retrieving the selected album details and artwork…")

        def job():
            details = complete_metadata(match)
            try:
                cover = retrieve_art(details, Path.cwd() / ".chtabber-cache" / "artwork")
                warning = ""
            except ValueError as exc:
                cover, warning = None, str(exc)
            return details, cover, warning

        def done(result):
            details, cover, warning = result
            self.album.set(details.album)
            self.year.set(details.year)
            self.genre.set(details.genre)
            self.metadata_query = query
            if cover:
                self.cover_art.set(str(cover))
                self.show_art(cover)
            self.set_status(f"{details.source}: {details.label}\n{details.source_url}\n" + (warning or details.warning or "Artwork and tags are ready to embed."))
        self.run(job, done)

    def set_videos(self, videos):
        videos = rank_videos(videos, self.song)
        self.videos = videos
        self.recordings["values"] = [v.label for v in videos]
        self.recordings.set("")
        self.youtube.set("")
        if videos:
            self.recordings.current(0)
            self.select_recording()

    def select_recording(self, event=None):
        index = self.recordings.current()
        if 0 <= index < len(self.videos):
            self.youtube.set(self.videos[index].url)
            self.audio.set("")
            self.silent.set(False)

    def import_link(self):
        self.load_link(import_notes=True)

    def reload_songsterr(self):
        if not self.link.get().strip():
            if self.info is None:
                self.set_status('Paste a Songsterr link first, then reload its vocal parts.')
                return
            self.link.set(f'https://www.songsterr.com/a/wsa/tab-s{self.info.song_id}/r{self.info.revision_id}')
        self.import_link()

    def lookup_info(self):
        self.load_link(import_notes=False)

    def load_link(self, import_notes):
        link = self.link.get().strip()
        self.set_status("Reading Songsterr artist, title, and recording sync…")

        def job():
            info = fetch_info(link)
            song = fetch_tab(info, self.progress.put) if import_notes else None
            return info, song

        def done(result):
            info, song = result
            self.info = info
            self.title.set(info.title)
            self.artist.set(info.artist)
            if song:
                self.set_song(song)
                self.source = Path(f"songsterr-{info.song_id}.gp")
                self.input.set(f"Songsterr · song {info.song_id}, revision {info.revision_id}")
                filename = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", f"{info.artist} - {info.title}")[:150].rstrip(" .")
                self.output.set(str(Path.cwd() / "exports" / f"{filename}-CH.sng"))
            self.set_videos(info.videos)
            self.set_status(f"Loaded {info.artist} — {info.title}. {len(info.videos)} recording choices.\n"
                            "Choose the correct recording in Audio & export.\n" +
                            ((self.vocal_status.get()+'\n') if song else 'Metadata only; import the tab to reload its notes.\n')+
                            "\n".join(song.warnings if song else info.warnings))
        self.run(job, done)

    def find_audio(self):
        title, artist = self.title.get(), self.artist.get()
        self.set_status("Searching YouTube for matching recordings…")

        def done(videos):
            self.set_videos(videos)
            self.set_status("Select the correct recording. Search matches do not include Songsterr sync; review alignment.")
        self.run(lambda: search_recordings(artist, title), done)

    def browse_audio(self):
        path = filedialog.askopenfilename(filetypes=[("Backing audio", "*.ogg *.opus *.mp3 *.wav *.m4a *.flac")])
        if path:
            self.audio.set(path)
            self.youtube.set("")
            self.silent.set(False)

    def browse_lyrics(self):
        path = filedialog.askopenfilename(filetypes=[("Timed lyrics", "*.lrc")])
        if path:
            self.lyrics_file.set(path)

    def browse_output(self):
        path = filedialog.asksaveasfilename(defaultextension=".sng", filetypes=[("Clone Hero package", "*.sng")],
                                          initialfile=Path(self.output.get()).name or "song-CH.sng")
        if path:
            self.output.set(path)

    def browse_sng_directory(self):
        path = filedialog.askdirectory(title='Choose your Clone Hero charts folder',
                                       initialdir=self.sng_directory.get() or str(Path.home()), mustexist=False)
        if path:
            self.sng_directory.set(path)

    def browse_music_video(self):
        path=filedialog.askopenfilename(filetypes=[('Music video','*.mp4 *.webm *.mkv *.mov *.avi *.ogv *.mpeg')])
        if path:
            self.music_video_file.set(path)
            self.music_video_url.set('')
            self.bundle_video.set(True)

    def export(self):
        try:
            if self.song is None or self.tracks.current() < 0:
                raise ValueError("Choose an input file and guitar part first.")
            if not self.output.get().strip():
                raise ValueError("Choose an output .sng filename.")
            if not self.silent.get() and not (self.audio.get().strip() or self.youtube.get().strip()):
                raise ValueError("Choose a YouTube recording, a local audio file, or silent practice.")
            rhythm_id = None
            if self.merge.get():
                if self.rhythm.current() < 0:
                    raise ValueError("Choose a rhythm part to merge.")
                rhythm_id = self.playable[self.rhythm.current()].id
                if rhythm_id == self.playable[self.tracks.current()].id:
                    raise ValueError("Choose different lead and rhythm parts.")
            bass_id = None
            if self.include_bass.get() and self.bass.current() >= 0:
                bass_id = self.playable[self.bass.current()].id
            kwargs = dict(track_id=self.playable[self.tracks.current()].id,
                          audio=None if self.silent.get() else self.audio.get().strip(),
                          silent=self.silent.get(), title=self.title.get(), artist=self.artist.get(), author=self.author.get(),
                          tab_author=self.tab_author.get().strip() or None,
                          max_chord=int(self.chord.get()), sustain_beats=float(self.sustain.get()), song=self.song,
                          rhythm_track_id=rhythm_id, include_bass=self.include_bass.get(), bass_track_id=bass_id,
                          info=self.info, youtube_url=self.youtube.get().strip(),
                          use_sync=self.use_sync.get(), auto_align=self.auto_align.get(), progress=self.progress.put)
            kwargs['sng_directory'] = self.sng_directory.get().strip() or None
            kwargs.update(bundle_video=self.bundle_video.get(),video_url=self.music_video_url.get().strip(),
                          video_file=self.music_video_file.get().strip() or None,
                          video_offset_ms=int(self.video_offset.get()) if self.bundle_video.get() else 0)
            kwargs.update(sustain_gap_beats=float(self.sustain_gap.get()), chart_offset_ms=int(self.chart_offset.get()),
                          album=self.album.get(), year=self.year.get(), genre=self.genre.get(),
                          cover_art=self.cover_art.get() or None,
                          hopo_mode={"Guitar-aware": "guitar", "Follow tab": "source", "Game automatic": "auto", "All strums": "strum"}[self.hopo_mode.get()],
                          auto_sections=self.auto_sections.get(), technique_ranges=self.technique_ranges.get(),
                          merge_mode={"Follow musical part": "blend", "Fill lead gaps": "gaps", "Layer both parts": "layer"}[self.merge_mode.get()],
                          lead_in_seconds=float(self.lead_in.get()),
                          auto_version=not self.overwrite.get(), overwrite=self.overwrite.get(),
                          chart_profile={'Automatic': 'auto', 'Guitar / rock / metal': 'guitar', 'Technical guitar': 'technical', 'Electronic / synth': 'electronic', 'Pop / vocal': 'pop'}[self.chart_profile.get()],
                          chart_vocals=self.chart_vocals.get(),
                          vocal_track_id=([t.id for t in self.song.vocal_tracks if t.notes][self.vocal_choices.current()]
                                          if self.chart_vocals.get() and self.vocal_choices.current() >= 0 else None),
                          trim_silence=self.trim_silence.get(),
                          dense_beat_lines=self.dense_beat_lines.get(),
                          octave_doubles=self.octave_doubles.get(),
                          generate_difficulties=self.generate_difficulties.get(),
                          difficulty_rating=None if self.difficulty_rating.get() == "Automatic" else int(self.difficulty_rating.get()),
                          lyrics_enabled=self.lyrics_enabled.get(), auto_lyrics=self.auto_lyrics.get(),
                          lyrics_file=self.lyrics_file.get().strip() or None, lyric_offset_ms=int(self.lyric_offset.get()),
                          auto_metadata=self.auto_metadata.get() and self.metadata_query !=
                          (normalized(self.artist.get()), normalized(self.title.get())))
            source, output = self.source, self.output.get()
        except ValueError as exc:
            messagebox.showerror("CHTabber", str(exc), parent=self.root)
            return
        self.set_status("Mapping guitar notes and writing the chart, audio, and .sng package…")

        def done(result):
            # Keep the editable working path outside the game folder.
            self.output.set(str(result.chart_folder.parent / result.package.name))
            for key in ("album", "year", "genre"):
                getattr(self, key).set(result.metadata.get(key, ""))
            cover = result.chart_folder / "album.jpg"
            if cover.is_file():
                self.cover_art.set(str(cover))
                self.show_art(cover)
            self.metadata_query = (normalized(self.artist.get()), normalized(self.title.get()))
            self.set_status(f"Created {result.package}\nEditable folder: {result.chart_folder}\n"
                            f"{result.note_count} fret gems.\n\n" + "\n".join(result.warnings))
        self.run(lambda: export_song(source, output, **kwargs), done)

    def close(self):
        if self.future and not self.future.done():
            messagebox.showinfo("CHTabber", "A file is still being processed. Close the app after it finishes.", parent=self.root)
            return
        self.save_preferences()
        self.executor.shutdown(wait=False)
        self.root.destroy()


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
