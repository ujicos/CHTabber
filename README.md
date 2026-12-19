> While the chart might be playable and done well, this tool is not supposed to replace actual charting. This tool **WILL** produce both good and bad charts, so going over them with Moonscraper is the proper way. This tool is primarily for saving time charting.

# CHTabber

**This project is entirely AI-made, including its code and documentation.**

Its charting rules were informed by a limited set of community charts. No machine-learning model was trained on those charts, and the small reference set does not represent every genre or charting style.

Convert **Songsterr tabs, Guitar Pro files, and musical MIDI** into editable **Clone Hero five-fret guitar charts** and `.sng` packages.

CHTabber provides a Windows desktop app and a command-line interface. It creates a detailed Expert chart, generates simpler Easy/Medium/Hard parts, and packages your backing audio, artwork, metadata, and available timed lyrics. Open the exported `notes.chart` in [Moonscraper](https://github.com/FireFox2000000/Moonscraper-Chart-Editor) to review and finish it.

[Quick start](#quick-start-windows) · [Desktop usage](#desktop-usage) · [Command line](#command-line) · [Limitations](#limitations) · [Detailed guide](docs/USAGE.md)

## What it supports

| Input | Support |
| --- | --- |
| Songsterr link | Public notation, song information, revision-author credit, and linked recording sync when available |
| `.gp` | Modern Guitar Pro 7/8 files through alphaTab |
| `.gp5` | Guitar Pro 5 files, including ordinary repeats |
| `.mid` / `.midi` | Musical MIDI type 0/1 with pitched instrument tracks |
| `.m4a`, `.mp3`, `.wav`, `.ogg`, `.opus`, `.flac` | Experimental local audio-only transcription and playable electronic arrangement |
| Backing audio | Local `.ogg`, `.opus`, `.mp3`, or `.wav`, or a selected YouTube recording |
| Timed lyrics | Embedded score/MIDI lyrics, a local `.lrc` file, or matching synchronized lyrics when available |

Features include lead/rhythm merging, genre profiles, optional vocal-melody charting, HOPO/tap interpretation, practice sections, solo ranges, sustain gaps, start padding, silent-tail trimming, optional bundled music videos, and an editable 0–6 guitar intensity estimate.

Exact repeated passages reuse a common Expert fret pattern and inferred technique choices. Changed pitches, rhythms, and explicit source techniques remain separate; each occurrence keeps its own timing and sustain spacing.

Written octave chords use varied, spaced voicings rather than being restricted to adjacent frets. Lowest-string open chugs remain purple; higher open-string melodies and mixed open/fretted chords retain their pitched movement. When another named guitar clearly fills empty selected-part sections, the desktop preselects lead/rhythm merging; you can change that selection. Dense palm-muted breakdowns can take focus over sparse background lead chords.

Beat lines follow the source BPM/meter by default; notes can correctly fall between them. The optional **Compact doubles for lower-octave repeats** setting (`--octave-doubles`) authors adjacent two-fret shapes for matching melodies repeated an octave or two lower. This is a gameplay arrangement choice, not a claim that extra voices exist in the source tab.

### Audio-only experiment

Import a recording with **Browse**, using the **Audio-only** tab to choose **Melody**, **Balanced**, or **Moderate accents**, or **Synth (extreme Expert)**. The latter adds selected rhythmic accents while limiting the result to two-note chords, at least 125 ms between attacks, and at most 26 attacks in a rolling four-second window. These limits reduce physical difficulty; they do not guarantee a good-feeling chart.

**Synth (extreme Expert)** follows a harmonic pitch trajectory and its rearticulations, rather than adding drum hits for density. Additional chord voices require both neural-note and harmonic support. Similar phrases use a shared harmonic template only after pitch validation; their fret colors stay consistent despite small timing differences. This mode allows 55 ms attack spacing, three-note chords, and up to 48 attacks in four seconds: it can be extremely difficult. These limits do not guarantee human playability. Full-mix vocals and harmonics can still confuse the estimator, and repeated variants need review.

Use `--audio-mode synth` in the CLI. A requested note count is not a transcription target: CHTabber does not pad charts to reach it. The current Bounce synth experiment has about 1,000 attacks, below the requested 4,000 gems; it is an estimate for editing rather than a verified transcription.

Moderate accents also follows measured hits through gaps in neural pitch detection. Harmonic spectral estimates supply a tonal contour where available; unpitched hits use explicit rhythm-band gameplay labels. This keeps busy electronic passages from disappearing when the model is uncertain. Source diagnostics record those choices. Attack selection considers the full local sequence, and density thinning spreads removals rather than dropping the end of a burst into a pause.

Spotify's pretrained [Basic Pitch](https://github.com/spotify/basic-pitch-ts) model runs locally using the model bundled with its npm package. Your audio is not uploaded. This third-party model was not made or trained by CHTabber. It works best on one instrument at a time; mixed electronic music can confuse synths, vocals, bass, drums and harmonics. Results are arrangements to review, not accurate guitar tabs or guaranteed stem separation. BPM is estimated and can be overridden; notes keep their detected attack timing rather than being forced onto beat lines. Embedded title, artist and cover art are reused when available.

Run setup again after updating. First transcription can take a few minutes; subsequent arrangements reuse cached pitch estimates. Inputs are limited to 20 minutes / 512 MB.

```powershell
.venv\Scripts\python -m chtabber convert "song.m4a" -o "exports\song.sng" --audio-mode moderate --no-metadata --no-lyrics
```

The input recording automatically becomes the backing audio. Use `--audio-bpm 142` to override the estimate, or re-analyze it from the desktop tab. M4A/FLAC backing audio is converted to compatible Ogg.

## Quick start (Windows)

Install these prerequisites first:

- **Python 3.11+**, including pip and Tcl/Tk. Make sure `python` is available in your terminal.
- **Node.js 22+**, including npm. Make sure `node` and `npm` are available in your terminal.

Then:

1. Clone this repository or download and extract its source ZIP.
2. Open the project folder and double-click **`Setup CHTabber.cmd`**. It installs the Python dependencies, modern GP parser, audio downloader, and bundled FFmpeg support.
3. Double-click **`Launch CHTabber.cmd`** to open the app.

Rerun setup after updates that change dependencies, and restart the app to load updated converter code. Internet access is needed for Songsterr, recording downloads, and catalog lookups. Local files and local backing audio can be used without those services.

## Desktop usage

### 1. Import a song and choose parts

In **Song & guitar parts**, paste a Songsterr link and click **Import tab + info**, or browse to your `.gp`, `.gp5`, `.mid`, or `.midi` file. Select the part you want to chart.

Optionally enable **Merge lead + rhythm** and select a different rhythm part:

- **Follow musical part** chooses one instrument per phrase and uses the other to fill rests. This is the default.
- **Fill lead gaps** keeps lead priority and fills only its silent gaps.
- **Layer both parts** combines the instruments and can produce much denser chords.

**Use info for local file** fills song information and recording choices from a Songsterr link while keeping your local file's notes.

### 2. Choose audio and an export destination

In **Audio & export**, choose a linked recording, paste a YouTube URL, or browse to local backing audio. **Find audio…** searches for recording choices; check that you selected the correct version of the song. **Silent practice** creates an editing/practice export without instrument sound.

Set **Save .sng as** to your working output filename. To send the package directly to Clone Hero, set **Export .sng to** to your configured song folder. Only the `.sng` is copied there; the editable files stay in your working location.

Exports receive a version suffix and a counter when needed. Enable **Overwrite existing output** to replace the exact selected name instead. Your export folder and chart author are remembered between app restarts.

### 3. Set credits and review the charting options

| Tab | Main options |
| --- | --- |
| **Artwork & tags** | Artist/title metadata, album, year, genre, cover art, chart author, and tab revision author |
| **Music video** | Optional YouTube/local music video and a separate video offset |
| **Guitar logic** | Technique interpretation, practice sections/solos, manual tap/HOPO/strum ranges, and start padding |
| **Lyrics** | Include timed lyrics, override with an `.lrc` file, or adjust lyric timing separately |
| **Difficulties** | Generate Easy/Medium/Hard and use an estimated or manual 0–6 guitar intensity |
| **Arrangement** | Guitar, technical, electronic, or pop profiles; vocal melody; silent-tail trimming; denser beat lines |

**Guitar-aware** is the default technique interpretation. **Follow tab** keeps imported technique markings without inferred legato. **Technical guitar** can make qualifying continuous lead figures tappable as a gameplay choice. **Electronic / synth** interprets pitches without physical guitar-fret assumptions.

Vocal parts also appear in **Lead guitar part** and **Rhythm part**, marked **[vocal melody]**, and can be selected/exported like other pitched parts. To follow singing while keeping guitar in longer vocal gaps, choose an instrumental lead and use the Arrangement option below.

**Chart vocals to guitar?** requires an actual pitched vocal part in the input. Vocal phrases replace lead; short breathing pauses stay empty, and longer gaps use the instrumental part. Lyric text alone cannot provide vocal pitches, and CHTabber does not transcribe vocals from audio. The **Vocal melody** dropdown shows each imported vocal part and its note count. If it is empty, check the import warnings and use **Reload Songsterr tab** beside the dropdown. Explicit `/r…` links load that exact public revision; otherwise the current revision is used.

To include a music video, open **Music video**, enable **Bundle music video**, and paste its YouTube URL or choose a local video. If both video fields are blank, the selected backing YouTube URL is used. Playlist/radio parameters are ignored: only that video is retrieved. The exporter includes a muted **VP8 `video.webm`** in both the `.sng` and editable folder, up to 720p/30 fps; the selected backing audio stays the soundtrack. Video start compensates for start padding automatically. Use **Video offset (ms)** when the music-video edit differs: positive skips forward into the clip, negative delays it. Downloads are limited to 512 MB and four hours; encoding increases export time and package size. Enable **Settings → Gameplay → Song Videos** in Clone Hero and rescan. See the [Clone Hero custom-content guide](https://wiki.clonehero.net/books/guides-and-tutorials/page/custom-content) for playback settings.

**Chart offset (ms)** adjusts the guitar chart against the recording: negative is earlier, positive is later. Start padding defaults to three seconds and shifts audio and chart together. **Denser beat lines** changes the grid representation rather than snapping notes to different times; displayed meter/BPM can change for some subdivisions. See the [detailed guide](docs/USAGE.md) for timing and scoring tradeoffs.

### 4. Export, review, and play

Click **Create chart + .sng** and read the export log. It reports the selected profile, generated difficulty counts, intensity estimate, lyric availability, and structural quality checks.

You get:

```text
My Song-CH (CHTabber v...).sng
My Song-CH (CHTabber v...)/
  notes.chart
  song.ini
  song.ogg                  # Or another supported audio format
  album.jpg                 # When artwork is available
  video.webm                # When Bundle music video is enabled
  chtabber-source.json      # When source information is available
```

Open the editable `notes.chart` in **Moonscraper**. Check audio sync, instrument focus, fret patterns, chords, HOPOs/taps, sustain lengths, and the ending. Review the reduced difficulties separately. If you edit the chart, repack the finished song before using the `.sng`; the earlier package does not update automatically.

Place the finished package in a configured Clone Hero song folder and rescan. Keep editable folders and older versions outside scanned folders if you want one entry per song.

## Credits and source tracking

Set **Chart author** to your name. Songsterr imports also fill the author reported for the selected tab revision. Export credits use this format:

```text
Your Name | Tab revision: Contributor Name (CHTabber v0.9.0)
```

The version is inserted automatically. A revision author is not necessarily the original creator or every contributor to a collaborative tab; missing credits are not guessed. You can correct the tab credit manually.

Source-aware exports include `chtabber-source.json`, recording the Songsterr song ID, revision, source URL, credited contributor, selected parts, and conversion settings. Core source details are also stored in package metadata and `song.ini` to make future rebuilds easier to identify.

## Command line

Run commands from the repository folder after setup. Track IDs come from the `tracks` command; inspect them before choosing a lead or rhythm part.

```powershell
# List the parts in a local score.
.\.venv\Scripts\python -m chtabber tracks "C:\Music\song.gp"

# Convert a local score with your own backing audio and author credit.
.\.venv\Scripts\python -m chtabber convert "C:\Music\song.gp" `
  --track 1 --audio "C:\Music\song.ogg" --author "Your Name" `
  -o "C:\Charting\My Song.sng" --sng-directory "D:\Clone Hero\Songs"

# Create a silent MIDI practice chart.
.\.venv\Scripts\python -m chtabber convert "C:\Music\song.mid" `
  --track 1 --silent -o "C:\Charting\Practice.sng"

# See all conversion options.
.\.venv\Scripts\python -m chtabber convert --help
```

For Songsterr, pass its song URL instead of the local input filename to `tracks` or `convert`. When no audio option is supplied, the tool selects a linked recording if available; use `--youtube` to choose a specific recording.

Useful options:

| Option | Purpose |
| --- | --- |
| `--merge-rhythm 2 --merge-mode blend` | Combine the selected lead with rhythm track 2 using phrase focus |
| `--chart-profile technical` | Use the technical guitar gameplay style |
| `--chart-profile electronic` | Interpret a synth/electronic melody |
| `--chart-vocals --vocal-track 8` | Follow pitched vocal track 8 with instrumental fallback |
| `--chart-offset-ms -100` | Move the chart 100 ms earlier relative to audio |
| `--technique-ranges "3:06-3:30=tap"` | Override a passage using original recording times |
| `--lyrics-file "words.lrc"` | Supply your own timed lyrics |
| `--difficulty-rating 4` | Set guitar intensity manually |
| `--expert-only` | Skip generated lower difficulties |
| `--overwrite` | Replace the exact output filename instead of versioning it |
| `--normal-beat-lines` | Keep source BPM/meter and normal beat lines (default); notes may fall between lines |
| `--no-trim-silence` | Preserve the original audio ending |
| `--music-video "https://www.youtube.com/watch?v=VIDEO_ID"` | Bundle a selected YouTube video without changing the backing audio |
| `--music-video-file "C:\Music\video.mp4"` | Convert and bundle a local video |
| `--bundle-video` | Also bundle the selected backing YouTube recording as video |
| `--video-offset-ms -500` | Delay the music video another 500 ms, in addition to start padding |

`--audio`, `--youtube`, and `--silent` are mutually exclusive. The [detailed usage guide](docs/USAGE.md) covers additional settings, sync behavior, and import limits.

## Limitations

- The source tab can be incomplete or inaccurate. Automatic mapping and part selection can also make musical mistakes.
- Inferred techniques, solo ranges, practice labels, and intensity ratings need review. Easy/Medium/Hard are approximate reductions, not hand-authored difficulties.
- Five frets cannot encode every guitar pitch or voicing. Long runs can require position resets, and large source chords may need reduction.
- Some score navigation, alternate endings, swing, effects, and MIDI expression are unsupported or simplified. An unfolded/performed MIDI export can help with unsupported score timing.
- Only five-fret guitar is exported. There is no built-in manual fret editor, drums/bass output, or automatic star power authoring.
- Songsterr integration uses unofficial public endpoints. Service changes, restricted tabs, or unavailable recordings can interrupt online features; local files/audio remain alternatives.
- Audio is re-encoded when padding or trimming is applied. Structural checks do not verify in-game feel or guarantee synchronization.

Use source tabs and recordings you are permitted to use, preserve contributor credits, and review a chart before sharing it.

## Development

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[test]"
npm ci --ignore-scripts --no-audit --no-fund
.\.venv\Scripts\python -m pytest -q
```

The tests cover imports, musical mapping, timing, techniques, difficulty reduction, audio processing, source credits, package integrity, and desktop workflows. Development dependencies include an independent chart parser for export verification. Desktop checks require a working Tcl/Tk environment.

See [docs/USAGE.md](docs/USAGE.md) for the full settings reference, implementation details, and format/dependency links.


When Songsterr supplies no sync points for your selected recording, AI alignment checks a recording offset and, when sections disagree, a bounded tempo-map correction. If it cannot verify a match, the tool retains the score's tempo map and reports that its alignment is unverified. Check the initial offset and later tempo changes in Moonscraper: an offset alone cannot correct tempo drift. Export provenance retains the recording ID to make later review possible. Song-length metadata includes the backing audio, even when the score finishes earlier; only detected trailing silence is eligible for automatic trimming.


Audio alignment is checked automatically when a notation import has backing audio but no matching Songsterr measure sync. **AI align audio and tempo changes** uses the existing pretrained Spotify Basic Pitch model locally, matching pitched attack patterns across multiple sections. Separate attacks select and validate the proposed offset; measured transients refine model onset times. This is inference, not new model training, and recordings are not uploaded. Model estimates are cached by the recording's SHA-256 hash.

The recording search covers offsets up to 30 seconds in either direction, including music-video lead-ins. Clear constant offsets are checked first. Conflicting sections trigger a bounded search for misplaced tempo changes, near-half/double tempo errors, and small clock-rate drift. Repeated-riff ambiguity, inconsistent section offsets, weak model output, or a different recording edit produce **TIMING UNVERIFIED** with no automatic timing change. The confidence values are heuristic checks, not probabilities. Tempo edits must improve separate attack groups, match the inferred pitches better than wrong-key controls, distinguish competing repeated riffs, and pass beginning/middle/ending checks. Accepted maps are cached for the exact score and recording. Unwritten tempo changes, pronounced rubato, and different recording edits can still need manual review. Review flagged charts in Moonscraper. Automatic alignment does not run on audio-only charts, override a manual offset, or replace matching Songsterr measure sync. Use `--no-auto-align` or clear the desktop checkbox to disable it. A first analysis can take several minutes; repeated exports reuse the cached estimates.


Saved recording-specific timing maps are checked before new AI inference. They can include tempo-change corrections as well as an offset. A map is reused only when the recording SHA-256, source notes/tempo map, and Songsterr revision match exactly. A different recording or revised tab needs a fresh check. These local maps live in `.chtabber-cache/timing-profiles/`; manual offsets and matching Songsterr sync retain priority.
