# CHTabber

A local Windows desktop tool and command-line converter for **Guitar Pro (`.gp` and `.gp5`), Songsterr links, and musical MIDI (`.mid` / `.midi`) → Clone Hero five-fret guitar**.

## Experimental audio-only input

Version 0.11.0 also imports local `.m4a`, `.mp3`, `.wav`, `.ogg`, `.opus`, and `.flac` recordings. Run setup after updating to install the local Basic Pitch model/runtime and analysis dependencies. Choose a recording with Browse; the original recording becomes the backing audio, and embedded title/artist/artwork are reused.

The **Audio-only** tab offers Melody, Balanced, and Moderate accents, plus an optional BPM override and a re-analysis button. Moderate accents combines estimated pitched events with selected rhythmic accents, limits chords to two gems and attacks to at least 125 ms apart, and caps rolling four-second density. These limits are playability safeguards, not a guarantee of musical quality or a particular player's ability.

Moderate accents retains measured audio attacks when neural pitch estimates drop out, using spectral pitch cues or explicit unpitched rhythm-band labels. It does not insert grid notes into silence. Best-sequence selection preserves compatible neighboring hits, and density thinning is distributed across crowded passages. Provenance distinguishes neural notes, nearby pitch context, spectral pitch accents and unpitched rhythm labels. The original spacing/chord/density limits remain in force.

The model runs locally and audio is not uploaded. Full mixes do not reliably yield isolated instrument parts; synths, vocals, drums, bass and harmonics can be confused. Treat the result as an experimental electronic arrangement and review it in Moonscraper. This feature is not a claim of Songsterr-equivalent transcription accuracy. See [third-party notices](../THIRD_PARTY_NOTICES.md) for model attribution.

```powershell
.venv\Scripts\python -m chtabber convert "recording.m4a" -o "exports\recording.sng" --audio-mode moderate --audio-bpm 142 --no-metadata --no-lyrics
```

Omit `--audio-bpm` for an estimate. M4A/FLAC backing audio is transcoded to Ogg even with zero start padding. Pitch estimates are cached by audio content, so switching arrangements does not repeat inference. Inputs are limited to 20 minutes and 512 MB.

Choose a guitar part, retrieve a backing MP3 from a selected YouTube recording (or supply local audio / select silent practice), and export:

- `My Song.sng`: a SNGPKG v1 package containing the chart, audio, and metadata.
- `My Song/`: an editable song folder with `notes.chart`, `song.ini`, and audio. Open `notes.chart` in Moonscraper to refine the chart and audio alignment.

The converter generates detailed **Expert guitar**, plus approximate **Easy, Medium, and Hard** reductions by default. Musical pitches are mapped to five frets automatically; all generated charts remain starting points for human review.

Version **0.10.0** adds optional music-video bundling. It retains denser beat lines without note quantization, melodic lead bridges, tab credits/source records, whole-song quality checks, terminal-artifact removal, genre/vocal arrangement, lower difficulties, intensity, sustain gaps, lyrics, remembered preferences, versioned filenames/overwrite, and start padding. Restart the desktop app after updating; its title shows the loaded version.

## Start on Windows

Requires Python 3.11 or newer, including pip and Tcl/Tk (available in the standard Windows Python installer), and Node.js 22 or newer. Node runs the modern Guitar Pro parser and yt-dlp's YouTube JavaScript support.

1. Double-click **`Setup CHTabber.cmd`** once (also rerun it after updating). Setup installs the input parsers, yt-dlp, and a bundled FFmpeg binary; a separate FFmpeg install is optional.
2. Double-click **`Launch CHTabber.cmd`**.
3. In **Song & guitar parts**, paste a Songsterr song link and click **Import tab + info**, or browse to a `.gp`, `.gp5`, or MIDI file. Select the lead part.
4. Optionally check **Merge lead + rhythm** and select a different rhythm part. The default **Follow musical part** chooses one instrument per phrase, using the other only to fill rests. It can switch from a repetitive background lead to the actual voiced rhythm riff, retaining its real chords and tied dissonance. Authored lead chords and technical lead gestures keep priority. **Fill lead gaps** always keeps lead priority. **Layer both parts** explicitly stacks both instruments and may produce dense hybrid chords.
5. In **Audio & export**, select a linked recording, paste a YouTube URL, or click **Find audio…** to search by the editable artist/title fields. Confirm the correct recording in the dropdown. Alternatively select local `.ogg`, `.opus`, `.mp3`, or `.wav` audio, or check **Use silent practice audio**.
6. Choose a new `.sng` output filename and click **Create chart + .sng**. The selected YouTube recording is retrieved and converted to MP3 automatically during export.

In **Guitar logic**, the default **Guitar-aware** mode fills convincing legato phrases in incompletely marked tabs. It considers rhythmic continuity, repeated melodic figures, existing hammer/pull cues, muted attacks, and string/fret positions. It preserves explicit taps and can infer a wide-reach, single-string tapping pedal figure. It does not turn every fast passage into taps. **Follow tab** keeps only imported techniques, while **Game automatic** and **All strums** are also available.

The **Infer practice sections and solo ranges** option is enabled by default. Source labels are preserved. Unlabeled material receives neutral practice labels such as Intro, Lead, Riff, and Outro; high-register technical lead phrases receive solo ranges. These are inferred charting suggestions, not a claim that the program knows the song's verse/chorus arrangement.

Use **Technique ranges** for a deliberate authoring choice, for example `3:06-3:30=tap, 20-25=hopo`. Times are seconds or minutes:seconds in the recording, after the configured chart offset. Supported modes are `tap`, `hopo`, and `strum`. Ranges override the global technique mode, so you can make an outro entirely tappable without claiming the original guitarist used two-handed tapping.

**Start padding (sec)** in **Guitar logic** defaults to **3 seconds**. It prepends silence to the backing audio and shifts notes, tempo changes, sections, and solos by exactly the same amount, retaining the existing chart offset. This gives you time to prepare before a song that starts on its first beat. It does not add metronome clicks. Set it to **0** to preserve the original start. Technique ranges always refer to the original recording times, before this padding.

With padding enabled, backing audio is re-encoded to `song.ogg`; the original recording and download cache are preserved. The library preview skips the added silence. With padding disabled, local audio is copied unchanged.

Artwork and album tags are now retrieved automatically during export. In **Artwork & tags**, click **Find artwork & tags…** to preview a catalog match, choose a different release, or edit the album, year, and genre. You can also browse to a local cover image. The exporter includes `album.jpg` in **both** the `.sng` and editable folder, and writes album/year/genre to the SNG metadata and `song.ini`.

Enter your **Chart author** in **Artwork & tags** to set the charter credit. Exports automatically append the loaded app version, for example `Your Name (CHTabber v0.7.0)`, consistently in `notes.chart`, `song.ini`, and `.sng` metadata. Leave it blank for `CHTabber v0.7.0`. CLI: `--author "Your Name"` (`--charter` is also accepted). Existing version suffixes are replaced rather than duplicated.

Songsterr imports also populate **Tab revision author**. The displayed credit becomes `Your Name | Tab revision: Contributor Name (CHTabber v0.8.0)`. This names the author reported for the selected revision, not necessarily the original creator or every contributor to a collaborative tab. Credits remain editable; CLI `--tab-author` provides a manual credit for local files or corrections. Missing author data is left blank rather than guessed. Your chart author preference stays separate from per-song tab credits.

Exports with source information contain **chtabber-source.json** in both the package and editable folder, recording the Songsterr song ID, revision, source link, credited revision author, selected parts, profile, and timing/mapping settings. The core source URL/ID/revision and tab-author credit also appear in SNG metadata and `song.ini`. This makes future rebuilds identifiable without relying on a title or guessing which tab was used.

Catalog lookups use Deezer, with MusicBrainz/Cover Art Archive as a fallback, without an API key. Automatic matches require the artist and normalized song title to match; labels such as `(complete)` are ignored. A catalog outage leaves the export usable and reports a warning. Match results are cached for seven days and cover images are cached locally. Manually chosen tags and artwork take priority. Catalog genre labels can be broad; edit them if needed.

**Use info for local file** fills artist, song title, and recording choices from a Songsterr link while keeping the notes from your local Guitar Pro/MIDI file. Local `.gp` and `.gp5` imports also read artist/title embedded in the file. Fields stay editable.

Copy the `.sng` into a configured Clone Hero song directory and scan songs. Keep the editable folder outside that directory to avoid duplicate entries.

Or set **Export .sng to** under **Audio & export**: paste your Clone Hero charts folder path or click **Browse…**. Each export places only the `.sng` there; the editable folder and working package stay at **Save .sng as**, so the game does not scan the editable copy too. Leave the folder field blank to export only to the working location. **Export folder and Chart author are saved automatically and restored after restarting**, including when you clear either field. On Windows, preferences live in `%LOCALAPPDATA%\CHTabber\preferences.json`; these settings are independent of charts and app versions. Version naming considers both locations, and **Overwrite existing output** replaces the matching package in both. CLI: `--sng-directory "D:\Clone Hero\Songs"`.

Exports automatically append the loaded app version to the chosen filename, for example `My Song (CHTabber v0.7.0).sng`, and use ` - 2`, ` - 3`, etc. for further exports with that version. The editable folder gets the same name. Reusing an already versioned name does not duplicate the suffix. Check **Overwrite existing output (skip automatic versioning)** under **Audio & export** to replace the exact selected `.sng` and its matching generated folder. The complete replacement is staged before publication; user-added files in the editable folder are preserved. Select the actual existing filename to overwrite it. CLI uses automatic versioning by default; `--overwrite` opts into replacement. The internal Python API retains exact-name/exclusive exports unless `auto_version=True` or `overwrite=True` is supplied.

## Optional music video

Open **Music video** and enable **Bundle music video**. Enter a YouTube video URL or browse to a local video file. Leaving both empty uses the backing YouTube URL. With the checkbox off, no video is retrieved or bundled. Changing the input song resets video selection so a previous song's clip is not accidentally reused.

The output is `video.webm`, VP8, with no audio, up to 1280×720 and 30 fps. It is included in the SNG payload and editable folder; your backing audio is not replaced. Single-video URLs are canonicalized, ignoring playlist/radio parameters. Raw downloads are cached in `.chtabber-cache/video` and are limited to 512 MB and four hours; live/unavailable/sign-in-required videos can fail. Choose a local video if retrieval fails. VP8 encoding can take several minutes and produces substantially larger exports. A failed conversion does not publish a partial song package.

The exporter sets `video_start_time = video_offset_ms - lead_in_ms`. Clone Hero defines positive values as skipping into the clip and negative values as delaying it. For default three-second padding and zero manual offset, the value is `-3000`. Guitar chart calibration does not shift the video automatically. Different recordings/edits require manual video alignment. Enable **Settings → Gameplay → Song Videos**, rescan, and check playback. Format/offset reference: [Clone Hero custom content](https://wiki.clonehero.net/books/guides-and-tutorials/page/custom-content).

CLI: `--music-video "https://www.youtube.com/watch?v=Wlu0Q_8AdF8"`, `--music-video-file "video.mp4"`, or `--bundle-video` to reuse the backing YouTube recording. These choices are mutually exclusive. `--video-offset-ms` adjusts visual alignment separately. The internal converter accepts `music_video=Path(...)`; the shared workflow accepts `bundle_video=True, video_url=...` or `video_file=...`.

## Genre profiles, vocal melody, and silent endings

Open **Arrangement** for the following controls:

- **Automatic** selects a profile from the genre tag; use an explicit choice when catalog labels are vague.
- **Guitar / rock / metal** retains low open chugs, preserves higher open-string melody and voiced chords, and uses conservative physical techniques. Legato slides affect the destination, and short reachable hammer/pull turns can be inferred even when a whole run is broken by chugs or rests.
- **Technical guitar** additionally charts qualifying continuous lead figures as taps. This is an explicit gameplay style, not a claim that the guitarist used two-handed tapping. Slow high notes do not automatically become taps. **Follow tab** disables this inference; explicit technique ranges still take priority.
- **Electronic / synth** and **Pop / vocal** interpret pitches as melody rather than physical guitar fret positions. Fret 0 does not create purple opens in these profiles, and guitar-specific tapping/hammer assumptions are removed. Select the synth, bass, or melody part you want in **Song & guitar parts**. Electronic music is not treated as a metal guitar performance.

G/Y/O has an ergonomic penalty in all profiles, so an isolated triad no longer defaults to that spread. Distinct chord changes and repeated shapes remain important; the shape is discouraged, not forbidden. Source let-ring durations no longer reserve unavailable lanes after a rendered tail has already been shortened.

The main **Lead guitar part** and **Rhythm part** lists include imported vocal parts, labeled **[vocal melody]**. You can chart one directly or merge it as the second part using the normal merge modes. Vocal notes retain their melodic pitch; a source fret zero is not treated as a guitar open note. CLI `--track 5` or `--merge-rhythm 5` also accepts a vocal part ID. For vocal-phrase priority and instrumental fallback during longer gaps, keep an instrumental lead and enable the option below.

**Chart vocals to guitar?** requires pitched vocal notes in the input. Songsterr vocal parts and local tracks named Vocals/Voice/Vox are imported separately; choose the melody in the dropdown. A vocal-only MIDI/GP can also be used. During vocal phrases the vocal melody replaces lead. Pauses shorter than **two seconds measured from note release** remain empty breathing gaps. Longer gaps use the selected lead/merged instrumental part, clipped before vocals return. This vocal-phrase mode follows one foreground part at a time. Lyric display is independent: LRC words do not provide pitches, and this tool does not transcribe singing from backing audio. If the selected tab has no vocal notes, the app reports that before downloading a recording.

**Trim long silent audio endings** is enabled by default in desktop/CLI. It inspects the exported recording for trailing audio below **−55 dB for at least five seconds**, keeps **0.75 seconds after audible content**, protects the final chart/lyric event and chart end buffer, and only trims if at least three seconds can be removed. Interior rests, short endings, and entirely silent practice audio are preserved. Only exported audio is changed; the original/cache is retained. Trimming and start padding share one encoding pass to Ogg. The log reports any removed tail or a failed inspection. The internal converter API enables this with `trim_silence=True`.

Before protecting chart endings, the converter checks for unsupported terminal notation inside confirmed trailing silence. It can remove up to four final attack groups and shorten holds that overrun that tail, preventing a spurious open sustain from extending the song past its audio. A larger disagreement is reported as a possible recording/tab mismatch and leaves the score intact. Lyrics remain protected. Compact melodic phrases share their pitch-to-fret context across two-bar boundaries, reserving orange for the later highest note; large register jumps allow a new position. Repeated five-note pitch/rhythm motifs with consistent HOPO evidence share that treatment across fingering variations in Guitar-aware mode; Follow tab stays literal.

The whole-song melody pass minimizes direction reversals before considering preferred colors. A changed pitch still gets a visible switch, and a repeated pitch keeps its color. A continuous six-pitch ascent/descent cannot fit five frets without repositioning; required resets prefer larger pitch jumps rather than small neighboring steps. Chords, opens, real rests, and octave-plus register changes begin separate mapping phrases. This pass runs for every mapped export, not only patched examples. Five-note pitch/rhythm contexts with at least two HOPO examples share that technique in inferred modes; Technical profile also carries tap treatment across identical repeated contexts. Manual ranges and source-only modes retain priority. The export log reports avoidable direction reversals, mathematically required five-fret resets, repeated-pitch color changes, and repeated-motif technique differences. These are structural checks, not a substitute for listening or in-game playtesting.

Normal beat lines are the default in the desktop, CLI, and Python API. They follow the source BPM and time signature; eighths, sixteenths, triplets, and other notes may correctly fall between lines. Songsterr recording sync can adjust the musical tempo map, but no presentation tempo/meter multiplication is applied. The optional **Denser beat lines (keep note timing)** checkbox / `--dense-beat-lines` retains the old presentation transformation for users who explicitly want it; it can change displayed BPM/meter. Leave it off for normal charting.

The automatic merge also protects a lower-register melodic bridge when it is bracketed by foreground melodic lead phrases on both sides. A narrow repeated backing line followed by a lead rest can still yield to the rhythm part. This prevents a prominent lead passage from dropping into rhythm merely because its middle phrase is below the former high-register threshold.

CLI examples: `--chart-profile technical`, `--chart-profile electronic`, `--chart-vocals --vocal-track 8`, and `--no-trim-silence`. Use `tracks` to list instrument and vocal part IDs.

The Arrangement vocal selector lists every imported vocal part with its note count. Its status explains whether pitched vocal notes were loaded. Import warnings are visible in the main log. Use **Reload Songsterr tab** beside the selector after a failed/stale import; this re-imports the full score so vocal and instrumental parts share a timing map. Public vocal-only scores are supported. Save/publish changes in Songsterr before reloading; unsaved editor changes are not public revision data.

## Difficulties and intensity

In **Difficulties**, automatic **Easy, Medium, and Hard** generation is enabled by default. Expert keeps its detailed notes and techniques unchanged. Lower parts are nested reductions of Expert, retaining actual attack timestamps rather than snapping audio timing to a grid. Beat-aligned attacks take priority over intervening notes, with additional spacing in seconds for fast tempos.

| Level | Fret colors | Maximum chord | Rhythmic target |
| --- | --- | --- | --- |
| Easy | Green, red, yellow | Single notes | Half notes or slower |
| Medium | Green through blue | Two notes | Quarter notes or slower |
| Hard | All five | Two notes | Eighth notes or slower |

Open attacks remain open. Reduced sustains retain release gaps. Easy and Medium use strums. Hard preserves marked legato only when its immediate Expert attack origin also survives; retained taps become HOPOs. Unmarked MIDI notes retain automatic HOPO behavior. Expert tap and forced-HOPO markers are not copied blindly into reduced patterns. Practice sections, solos, lyrics, tempo changes, and audio are shared. Very simple charts can already fit a lower level without losing attacks.

The song-list **guitar intensity** replaces the unknown `?` with a value from **0–6**, stored as `diff_guitar` in `song.ini` and SNG metadata. This is one instrument rating based on Expert, separate from the four playable levels. Automatic mode considers average attacks per second, peak four-second density, chord load, wide chords, and rapid fret changes. It excludes leading silence. It is an uncalibrated heuristic, not a human difficulty verdict or a prediction of passing/full-combo difficulty; choose a manual 0–6 rating after review.

The export log reports the rating and gem counts for each level. CLI: `--difficulty-rating 4` overrides intensity, and `--expert-only` skips lower levels. Existing exports must be rebuilt and rescanned in Clone Hero to show the new parts/rating. Automatic reductions prioritize accessibility over Expert's fidelity and need review, especially around solos, syncopation, and unusual time signatures.

Format references: [Clone Hero song.ini guide](https://wiki.clonehero.net/books/guides-and-tutorials/page/songini-guide), [community intensity guidelines](https://customsongscentral.com/diff-guitar/).

## Lyrics

In **Lyrics**, **Include lyrics in the chart** is enabled by default. Songsterr imports read the first available verse from the vocal part and place syllables on its notated beats. Guitar Pro imports read embedded vocal lyrics with their beat positions, including repeated measures. MIDI imports preserve timed lyric meta events. Review score timing against your chosen recording.

When the score has no lyrics, automatic lookup searches [LRCLIB](https://lrclib.net/) for synchronized lyrics matching artist and title, preferring the selected album and checking recording duration when audio is available. Catalog failures leave the chart usable and report a warning. Plain text without timestamps is never assigned guessed timings.

Browse to a UTF-8 **Timed LRC file** to override score/catalog lyrics. Standard `[mm:ss.xx]` line timestamps, multiple timestamps per line, and `[offset:milliseconds]` are supported. Blank timed lines clear the previous phrase. Times refer to the original recording before start padding. **Lyric offset (ms)** shifts only the words: positive is later, negative is earlier. Start padding and compensation for the guitar chart offset are automatic.

Lyrics are embedded as global `lyric`, `phrase_start`, and `phrase_end` events in `notes.chart`, inside both the `.sng` and editable folder; the exporter sets `lyrics = True` in metadata. Enable lyric display in Clone Hero if needed. These are display lyrics, not scored vocal notes. Existing exports need to be exported again to include them.

The export log explicitly reports the number of embedded lyric events, or warns that none were embedded. A package copied from an older export does not acquire lyrics merely because the app was updated. **Rebuild example with lyrics.cmd** runs the current converter on the example Songsterr link with lyric retrieval enabled and saves a new, separate output.

CLI options: `--lyrics-file "words.lrc" --lyric-offset-ms 100`. Automatic lookup and imported lyrics are enabled by default; `--no-lyrics` excludes lyrics entirely. Local LRC files take priority over score lyrics, which take priority over catalog lookup.

GP and MIDI contain musical instructions, not a recorded song. Silent practice includes a silent WAV so the export has an audio stream; it does **not** synthesize the input instruments. Retrieved MP3s are cached in `.chtabber-cache/audio/` and reused for the same video ID; padding is applied only to the exported copy.

## Songsterr recordings and sync

Songsterr imports use the current public revision's artist, title, track notation, and linked recording choices. An explicit `/r12345` revision link loads that revision's metadata and notes, and refuses a mismatched server response. No Songsterr account or YouTube cookies are read. If Songsterr refuses access or changes its unofficial API, import a local Guitar Pro file and use a YouTube URL or local audio instead.

With **Apply Songsterr measure sync** enabled, a selected linked recording's per-measure timestamps replace the score's tempo map. Recording pre-roll is included, so the first attack can begin after an intro in the video. Recordings with a matching measure count are listed first. Some recordings only supply measure starts; the final measure then continues at the preceding tempo, with a warning.

Sync applies only to the exact linked YouTube video and a matching score measure count. A different recording, edit, or revision can need manual alignment. If the counts differ, select another recording or turn off sync and align in Moonscraper. YouTube search results have no Songsterr sync points. Local audio does not receive Songsterr measure timestamps, but the optional AI alignment pass can check it against the score.

When matching measure sync is unavailable, **AI align audio and tempo changes** runs the existing pretrained Basic Pitch model locally. It searches offsets up to 30 seconds in either direction, checks pitched patterns across multiple sections, and validates on separate attacks. This accommodates music-video lead-ins longer than a short calibration offset. First-time inference can take several minutes; the model output is cached by recording hash.

Weak or ambiguous matches and inconsistent section timing produce **TIMING UNVERIFIED** without an applied correction. After a conflicting constant-offset check, the pass searches existing tempo-change positions within eight quarter-note beats, near-half/double rates within 5% of the written tempo, and overall clock-rate differences within 0.5%. Search is limited to twelve authored tempo entries. Independent attacks, pitch identity/wrong-key controls, competing-riff checks and beginning/middle/ending agreement must support the result. Accepted maps are applied and saved automatically. Unwritten tempo changes, pronounced rubato or internal recording edits can still require manual review. It respects manual offsets, skips audio-only charts, and does not replace matching Songsterr measure sync. Disable it with the desktop checkbox or `--no-auto-align`.

Saved recording-specific tempo/offset corrections are reused before AI inference when the source score and backing audio match exactly. The saved map includes the source revision and SHA-256 fingerprints, so it does not transfer to a different recording or edited tab. Matching Songsterr sync and manual offsets take priority. Disable **AI align audio** to skip local timing maps as well. This differs from a constant model-estimated offset: a saved map can carry a specifically checked tempo correction.

If notes are consistently late or early, use **Chart offset (ms)** in **Audio & export**. Negative values move notes earlier; positive values move them later. For example, `-100` moves the chart 100 ms earlier. This is an additional per-song adjustment on top of Songsterr sync, stored once in the song's `delay` metadata. It does not change the BPM or compensate for timing drift. A timing map matching Songsterr is not proof of perfect in-game alignment; the recording, tab, and your playback setup still matter.

The selected YouTube audio is downloaded with yt-dlp and converted locally to MP3 with FFmpeg. Unavailable, private, region-limited, or sign-in-required recordings can fail; choose another recording or supply local audio. Download recordings you are permitted to use. Downloads are limited to 256 MB and four hours; live streams are excluded.

## Command line

PowerShell, from this repository:

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e .
npm ci --ignore-scripts --no-audit --no-fund

# Inspect Songsterr metadata and recording URLs, without downloading audio.
.\.venv\Scripts\python -m chtabber info "https://www.songsterr.com/a/wsa/artist-song-tab-s123"

# Direct Songsterr import: automatically uses a linked recording when no audio
# option is supplied. List tracks first to choose the right lead/rhythm parts.
.\.venv\Scripts\python -m chtabber tracks "https://www.songsterr.com/a/wsa/artist-song-tab-s123"
.\.venv\Scripts\python -m chtabber convert "https://www.songsterr.com/a/wsa/artist-song-tab-s123" `
  --track 1 --merge-rhythm 2 -o "C:\Charts\Linked Song.sng"

# Modern Guitar Pro file, enriched from Songsterr, with an explicit recording.
.\.venv\Scripts\python -m chtabber convert "C:\Music\song.gp" `
  --songsterr "https://www.songsterr.com/a/wsa/artist-song-tab-s123" `
  --youtube "https://www.youtube.com/watch?v=VIDEO_ID_HERE" `
  --track 1 --merge-rhythm 2 -o "C:\Charts\My Song.sng"

# Inspect parts. IDs identify individual track/channel combinations in MIDI.
.\.venv\Scripts\python -m chtabber tracks "C:\Music\song.gp5"

# Export a selected part with a backing recording.
.\.venv\Scripts\python -m chtabber convert "C:\Music\song.gp5" `
  --track 1 --audio "C:\Music\song.ogg" `
  --title "My Song" --artist "My Band" -o "C:\Charts\My Song.sng"

# Export MIDI with silent practice audio.
.\.venv\Scripts\python -m chtabber convert "C:\Music\song.mid" `
  --track 2 --silent --max-chord 3 --sustain-beats 0.5 `
  -o "C:\Charts\Practice.sng"

# Desktop app.
.\.venv\Scripts\python -m chtabber gui
```

Without `--track`, the CLI prefers a part named guitar/lead, then the first pitched part. Use `tracks` and select explicitly for reliable results. Percussion tracks are listed but cannot be selected for guitar conversion.

`--audio`, `--youtube`, and `--silent` are mutually exclusive. With a Songsterr link (as input or via `--songsterr`), omitting these options selects the first linked recording with matching measure counts where available. Use `--youtube` to choose another recording, and `--no-sync` to keep the score's original timing.

Use `--album`, `--year`, `--genre`, and `--cover-art "C:\Music\cover.jpg"` for manual overrides. `--no-metadata` skips automatic catalog retrieval. `--chart-offset-ms -100` moves notes 100 ms earlier, and `--sustain-gap-beats 0.25` leaves a quarter beat before the next attack.

`--hopo-mode guitar` is the default. Use `--hopo-mode source` for strictly imported techniques, `--hopo-mode auto` for the game's automatic HOPO rules, or `--hopo-mode strum` for picked attacks. `--technique-ranges "3:06-3:30=tap"` overrides a recording-time passage. `--no-auto-sections` disables inferred practice sections and solos while retaining source labels and source solo sections.

`--merge-mode blend` is the default when `--merge-rhythm` is used; the desktop calls this **Follow musical part**. It chooses one instrument per phrase rather than summing independent melodic lines. More voiced rhythm riffs can replace narrow repeated lead ostinatos or drones; authored lead chords, hammer/tap gestures, and technical lead runs retain priority. Consecutive phrases with the same focus are coalesced so holds are not re-attacked at arbitrary boundaries. `--merge-mode gaps` fills only lead silence; `--merge-mode layer` explicitly combines both parts throughout. `--lead-in-seconds 3` is the default start padding; use `--lead-in-seconds 0` to disable it.

## What is preserved and how mapping works

- Note positions, durations, tempo changes, time signatures, and section markers are retained at 480 ticks per quarter note.
- MIDI type 0 and 1 are supported. Channels within a track are separated, including files with every instrument in a single track. Note-on with zero velocity, overlapping notes of the same pitch, and sustain-pedal releases are handled.
- GP5 voices and tied durations are read, and ordinary repeat bars are expanded. Tempo changes on other instruments also affect the exported chart.
- Modern `.gp` files use alphaTab's Guitar Pro 7/8 importer and playback engine, including its repeat order, tempo map, ties, and performed note timing.
- Songsterr notation imports instrumental and pitched vocal parts for selection, retaining musical durations, ties, tempo changes, signatures, and section markers.
- **Guitar-aware** technique behavior is the default. Imported hammer-on/pull-off destinations and tap markings are retained; conservative lead-phrase inference fills missing legato annotations. The strict **Follow tab** option treats unmarked attacks as strums. A source hammer mark connects the marked note to the following note on that string. Musical MIDI has no guitar fret/technique annotations, so its unclassified notes use game automatic behavior.
- Songsterr links with a track suffix such as `t1` select that part by default; you can change the selection or merge it with another part.
- In guitar/technical profiles, lowest-string open chugs become purple **open notes** (`N 7`; `N 0` is green). Higher open strings carry melody pitches, and mixed open/fretted source chords retain their voiced pitches instead of collapsing to one purple attack. Electronic/pop/vocal melody notes use pitches rather than physical open-string interpretation. Musical MIDI does not infer open strings.
- Pitches are mapped within two-measure phrases (eight beats for MIDI), using look-ahead to preserve ascending/descending motion and repeated figures. Different adjacent pitches move between frets instead of flattening into the same color just because a later solo expands the song's range. A pitch can use different frets in different phrases; five buttons cannot encode every guitar pitch globally.
- Different simultaneous pitches receive different frets. Chords default to at most three notes. The default merge retains authored voices from the selected instrument, avoiding invented chords made from unrelated lead and rhythm melodies. Explicit layering prioritizes the lead when reducing the combined voicing. The single-fret setting keeps the highest priority pitch at each onset.
- Changed source notes and chord shapes keep visible fret switches through phrase boundaries and the occupied-fret allocation pass. Changes in inner voices remain visible even when a larger chord is reduced. Five-note chords already occupy all five frets, so some voicing changes cannot be represented by a different colored chord.
- Common natural harmonics at frets 5, 7, 12, 19, and 24 use their sounding pitches, avoiding a normal-fret mapping that hides their register change.
- Simultaneous dissonant chord voices remain separate gems. Source ties influence fret mapping, but sustain tails stop before the next attack on any lane, preventing one chord tone from hanging under new notes.
- Sustains default to a minimum half beat and leave an adjustable **quarter-beat gap** before every new attack, including different frets. Tails shorter than the sustain threshold become short gems. The last isolated sustain keeps its source duration. At 180 BPM a quarter-beat gap is about 83 ms.

## Current limits

- GP5 alternate endings, nested repeats, and D.C./D.S./Coda navigation are rejected with an explanation. Export an **unfolded MIDI** from Guitar Pro for these scores.
- Direct Songsterr import expects unfolded measures. Scores containing repeat/navigation notation may need a local Guitar Pro import or an unfolded MIDI export.
- GP5 swing/triplet feel is read as straight written timing, with a warning. Export performed MIDI for swing timing. Explicit tuplets and dotted durations are supported.
- Bends, slides, grace notes, picking effects, MIDI expression, and pitch bends do not become special chart mechanics. Dead GP5 notes are treated as ordinary attacks.
- There is no manual fret editor, drums, bass output, or star power yet. Moonscraper can add these after export.
- MIDI type 2 and SMPTE time division are rejected. Silent exports are limited to four hours.
- Backing audio is re-encoded to Ogg when start padding is enabled; M4A/FLAC is always converted to Ogg. With padding disabled, other supported backing formats are copied unchanged. YouTube retrieval caches MP3. Check the recording's alignment and review trailing silence/song length before sharing.

## Development and verification

```powershell
.\.venv\Scripts\python -m pip install -e ".[test]"
npm ci --ignore-scripts --no-audit --no-fund
.\.venv\Scripts\python -m pytest -q
```

Tests write and reread real GP/GP5/MIDI files, verify timing, repeat expansion, ties, pedal sustain, chord mapping, lead/rhythm gap filling, Songsterr metadata/notation and sync, download failure cleanup, and a real FFmpeg MP3 conversion using a mocked network transport. Native Tk tests cover local and Songsterr import/export. An independent bytewise reader verifies SNG payloads, including chunk boundaries. Live metadata/tab import, sync, and a short YouTube MP3 retrieval were also checked during development; the automated suite makes no network requests. Actual in-game scanning/playback still needs a check in your Clone Hero installation.

Musical regressions also check repeated intro contours, separate chord tones, alternating tied dissonance, switches after chord reduction and occupied-fret allocation, explicit/inferred taps, harmonic pitches, legato inference, practice sections, solo boundaries, and manual technique ranges. CLI and native desktop tests verify the shared program path. The `scan-chart` development dependency independently decodes exported notes, HOPO/tap flags, sections, solo events, and overlapping holds. Its tests are skipped if Node development dependencies are absent; the desktop app itself does not require that package.

To try an original four-bar demo without supplying a song:

```powershell
.\.venv\Scripts\python examples\make_demo.py
.\.venv\Scripts\python -m chtabber convert examples\demo.mid `
  --audio examples\demo.wav -o examples\Demo-CH.sng
```

The demo creates a simple synthesized backing tone for its own generated MIDI; ordinary imports do not synthesize audio.

## Format references

- [SNGPKG specification](https://github.com/mdsitton/SngFileFormat): binary layout, metadata, absolute file offsets, and position-dependent XOR masking. SNG is a container, not a renamed MIDI or ZIP.
- [Guitar game chart formats](https://github.com/TheNathannator/GuitarGame_ChartFormats)
- [PyGuitarPro](https://github.com/Perlence/PyGuitarPro) and [Mido](https://mido.readthedocs.io/): input parsers.
- [alphaTab](https://alphatab.net/): modern Guitar Pro parsing and playback order (MPL-2.0 dependency).
- [yt-dlp](https://github.com/yt-dlp/yt-dlp) and [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg): audio retrieval and local transcoding.
- [MusicBrainz API](https://musicbrainz.org/doc/MusicBrainz_API) and [Cover Art Archive](https://coverartarchive.org/): fallback release metadata and covers. Primary album tags and art are looked up through Deezer's public catalog.
