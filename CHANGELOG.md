# CHTabber updates

Each update includes a descriptive Git commit message and its user-facing changes here.

## 0.15.0

Commit message: `feat(bass): export five-fret bass charts automatically when a bass track exists`

- Automatically detect bass tracks by GM instrument program (`32..39`) or track name (excluding the selected guitar/rhythm parts) and export `[ExpertDoubleBass]` along with Easy/Medium/Hard reductions and `diff_bass` in `song.ini`.
- Reuse open-string interpretation so lowest-string open bass notes remain purple open bars (`lane 7`), apply matching start padding and dense beat grid alignment, and omit guitar solo markers from bass sections.
- Add CLI flags `--no-bass` (opt-out) and `--bass-track <ID>` (manual selection), plus an **Include bass chart** checkbox and **Bass part** selector in the desktop GUI.
- Validation: 229 non-GUI tests passed (`pytest --ignore=tests/test_gui.py -q`), including new tests for GM bass auto-detection, lowest-string open notes with lead-in padding, opt-out, and explicit track selection. Live exports verified in Clone Hero on Songsterr tabs `s3442234` (971 bass gems, 107 open notes), `s1599196` (402 bass gems), and `s3665730` (638 bass gems).

## 0.14.2

Commit message: `fix(parts): make vocal melodies selectable as lead and rhythm`

- Include pitched vocal parts in both main Lead guitar part and Rhythm part dropdowns, labeled [vocal melody], with the same IDs accepted by desktop/CLI export and merge validation.
- Preserve guitar defaults; let vocal-only files select their actual vocal part, retaining compatibility with the older empty-fallback ID when vocal-phrase mode is used. Keep the Arrangement vocal selector synchronized when a vocal main part is chosen.
- Interpret selected vocal notes as melody pitches so a source fret zero does not turn into a purple open guitar note. Include selected vocals in recording-alignment references; keep vocal parts out of bass-reference selection.
- Keep the dedicated Chart vocals to guitar option for vocal-phrase priority and instrumental fallback. Ordinary vocal-as-part selection uses the chosen standard merge behavior.
- Validation: 244 non-GUI tests passed, including vocal-as-main/second-part exports with and without start padding and preferred vocal ID zero. Desktop checks select and export vocals from both main lists, switch between vocal melodies, and retain vocal-only and existing Songsterr merge/export workflows. The actual PBC import now lists part 5, Vocals [vocal melody], with 696 notes in both main dropdowns. Source note timing and pitch data remain unchanged.

## 0.14.1

Commit message: `fix(import): preserve Songsterr revisions and vocal-part visibility`

- Honor explicit `/r…` Songsterr revision links instead of always requesting the latest metadata; reject revision mismatches.
- Load all flagged vocal parts on the same score timing map as the instruments, retain pitched notes with lyric import disabled, and support vocal-only Songsterr scores. Failed vocal downloads remain visible while other available parts can load.
- Display vocal note counts/status and a Reload Songsterr tab action beside the Arrangement vocal selector. Show score-import warnings in the desktop log instead of discarding them after metadata import. Enable vocal charting automatically for vocal-only scores.
- Verified the linked PBC revision 11189180 through the real desktop import callback: vocal part 5 appears with 696 pitched notes. A fresh import already read these notes before this change; the user's empty selector was not reproduced. The update addresses stale/failed-import visibility, reload recovery, and exact revision selection.
- Validation: 239 non-GUI tests plus separate desktop checks for failed-vocal reload recovery, vocal-only selection, and existing Songsterr import/merge/audio export. A live import confirms the exact revision and 696-note vocal selector. Regression tests cover revision pinning/mismatch rejection, multiple vocal tracks with a partial failure, vocals without lyrics, and vocal-only conversion.

## 0.14.0

Commit message: `feat(sync): automatically validate and repair tempo maps`

- Extend the default AI alignment pass: conflicting section timing now triggers a recording-based search for misplaced authored tempo changes, inconsistent half/double-time section rates, and small overall clock-rate drift.
- Search nearby change positions and musically related rates; use separate bass/instrument parts or alternating attacks to select and validate changes. Independently verify pitch identity, wrong-key controls, competing repeated riffs, beginning/middle/ending residuals, and section regressions before applying a map.
- Preserve source note ticks/pitches and manual/matching Songsterr sync priorities. Apply the accepted tempo map and offset together, retaining score/external-LRC timing behavior. Cache accepted maps for the exact score and recording.
- Keep weak or ambiguous proposals unmodified and marked TIMING UNVERIFIED. This bounded pass does not guarantee repair of unwritten changes, pronounced rubato, different recording edits, or every inaccurate tab.
- Recover Steel Ball Run's misplaced 130 BPM change automatically from its original score, without loading its saved correction: source tick 39360 moves to 42960 with a 382 ms offset. Independently recover Waltz Moore's two 75 BPM sections as 77.5 BPM with a 218 ms offset. Decline the low-confidence Endless Nights proposal.
- Validation: 235 non-GUI tests and desktop import/export passed. New tests recover previously unseen change positions, half-time rate errors and clock drift; reject wrong-pitch recordings, repeated-riff aliases, unchanged maps and mismatched source proposals; and verify tempo-map export, zero/nonzero delay, source immutability and cached reuse. Direct checks against the original Steel Ball Run and Waltz Moore sources reuse local model estimates but bypass saved timing profiles.

## 0.13.2

Commit message: `fix(sync): correct Steel Ball Run and reuse recording timing maps`

- Rebuild Dance with STEEL BALL RUN against k0qrLDMu0bU. Keep 150 BPM through the intro fill, move the 130 BPM change from source tick 39360 to 42960, and apply a 383 ms initial recording offset. The resulting main-section notes arrive about 79 ms earlier than before.
- The earlier AI pass correctly marked the chart uncertain and left its timing unchanged. This correction uses a bass-onset fit independently checked against lead, rhythm, and both piano parts; it is not a human gameplay verification.
- Preserve Expert fret groups, identical decoded audio, credits/art, and all 103 lyric events. The older export remains available.
- Save recording-specific tempo/offset maps locally and reuse them before new inference only when source notes, tempo map/revision, and recording SHA-256 match exactly. Manual offsets and matching Songsterr sync retain priority. Reject malformed/mismatched saved maps safely.
- Validation: 226 non-GUI tests and the desktop import/export check passed. Additional saved-map tests cover exact recording/score binding, source immutability, malformed data, and export reuse without another model pass. Independent package decoding checks unchanged Expert fret groups, all four difficulties without sustain overlaps, identical decoded backing audio, retained lyrics, and the intended corrected tempo/offset map. Signal onset scores improve independently on lead (0.052 to 0.329), rhythm (0.043 to 0.351), and piano (0.025 to 0.338 left hand; 0.028 to 0.284 right hand).

## 0.13.1

Commit message: `fix(sync): handle music-video lead-ins and correct Endless Nights`

- Rebuild Endless Nights against its selected Qw88w4iJD20 music-video recording, aligning the score after an 11.8-second lead-in and applying a measured 1.00035 tempo-time scale to reduce later drift.
- Fit low-register attacks and check the lead/rhythm separately, with harmonic phrase comparisons across the recording. The pitch model also locates the lead-in in several sections but remains ambiguous overall; this is a local signal-reviewed correction, not an accepted automatic model match or a human gameplay verification.
- Preserve all difficulty fret groups, identical decoded backing audio, artwork/credits, and 210 lyric events. Keep the older chart.
- Expand automatic alignment search from eight to 30 seconds in each direction for future music-video imports, retaining the same conservative confidence checks.
- Fix song-length calculation so a positive chart offset is not added a second time to the backing duration, avoiding an artificial empty ending with large offsets.
- Validation: 224 non-GUI tests, including real model inference and a new 11.8-second lead-in regression, plus the desktop import/export check passed. Independent package decoding verifies unchanged fret groups across all four difficulties, no sustain overlaps, identical decoded backing, preserved lyrics with the corrected timing, a complete 269.952-second song length, and at most 1.04 ms serialization error against the intended recording map.

## 0.13.0

Commit message: `feat(sync): align recording offsets with local pitch-pattern validation`

- Enable local pretrained Basic Pitch alignment for notation exports lacking matching Songsterr recording anchors. Add a desktop checkbox and `--no-auto-align` escape hatch.
- Match pitched attack patterns across several sections, using separate attacks to select and validate a constant offset. Refine inferred onsets only to nearby measured transients.
- Refuse weak matches, repeated-riff aliases, and inconsistent section offsets; place TIMING UNVERIFIED first in export results without applying the proposed correction. Confidence thresholds are heuristic, not calibrated probabilities.
- Preserve explicit manual offsets, existing matching Songsterr sync, and audio-only timing. Keep the automatic offset in one INI delay field; score lyrics follow it while external LRC timestamps retain their recording positions, including negative offsets.
- Cache local model output and feature timestamps by recording hash; record proposals, section checks, and whether the correction was applied in export provenance. No recording upload or new model training is involved.
- This pass estimates constant offsets; it does not repair tempo drift. Waltz Moore's actual recording produces inconsistent/ambiguous section matches and is flagged without another guessed offset.
- Validation: 222 non-GUI tests, including real local model inference on a generated recording with a known 430 ms offset, plus separate Moderate/Synth desktop import/export checks. The model-backed test recovers the offset within 40 ms and verifies cache reuse. Additional tests cover both offset signs, drift, wrong music, repeated-riff ambiguity, immutable source inputs, exact-once delay application, lyric timing, and manual/measure-sync opt-outs.

## 0.12.1

Commit message: `fix(sync): correct Waltz Moore timing and preserve backing duration`

- Rebuild Waltz Moore against its selected recording: delay notes by 220 ms and correct both 75 BPM passages to 77.5 BPM. Its Songsterr revision has no recording sync points.
- Preserve Expert fret groups, the decoded backing audio, artwork, author credit, and existing lyric text; retain the older export.
- Record timing-review measurements and the selected recording in the rebuilt chart's provenance. Bass-onset fit improves 0.174 to 0.436, independently checked against lead (0.200 to 0.367) and rhythm (0.188 to 0.395). These signal scores are evidence of improved timing, not a gameplay guarantee.
- Fix song-length metadata for all future exports so shorter scores cannot end audible backing prematurely. Confirmed trailing-silence trimming remains available.
- Record YouTube recording IDs even without sync points; explain that an unsynced tab needs both offset and tempo-change review. Other songs' tempos are not automatically changed by this specific correction.
- Validation: 208 non-GUI tests and the desktop import/export workflow passed. Independent package decoding verifies unchanged Expert fret groups, all four difficulties without sustain overlaps, identical decoded audio, 40 preserved lyric events, two 77.5 BPM sections, a 220 ms delay, and metadata covering the complete 251-second padded backing. Human gameplay review remains necessary.

## 0.12.0

Commit message: `feat(audio): follow synth contours and validated repeated phrases`

- Add Synth (extreme Expert) audio import in the desktop app and CLI, following harmonic pitch changes independently of drum hits.
- Require neural-note and harmonic support for extra chord voices; add no drum-band fillers in Synth mode.
- Validate similar audio phrases against absolute pitch support and copy fret patterns despite small timing differences.
- Allow 55 ms attack spacing, up to three gems, and 48 attacks per four seconds; retain all slower import modes.
- Rebuild Bounce with 1,025 Expert attacks and 1,066 gems. This remains below the requested 4,000 gems; no padding was added to meet a count.
- Validation: 206 non-GUI tests plus separate Moderate and Synth desktop import/export checks passed. Independent package decoding verifies all four difficulties, no sustain overlaps, three consistent repeat families, embedded audio/art, unchanged source audio, 55.458 ms minimum Expert spacing and a peak of 40 attacks/four seconds. Synthetic signal tests check known pitch changes and silent rests. Full-mix transcription accuracy and subjective playability still require human review.

## 0.11.2

Commit message: `fix(audio): retain rhythmic attacks when pitch estimates drop out`

- Keep measured electronic accents through neural pitch gaps, using harmonic spectral cues or explicit rhythm-band gameplay labels.
- Replace greedy last-note replacement with best-compatible-sequence selection, preserving clear neighboring attacks.
- Spread density thinning across busy windows instead of creating burst-end pauses.
- Recheck melodic contours after final color assignment, including audio passages without exact repeats.
- Preserve the existing two-gem, 125 ms minimum spacing, and 26-attacks/four-second limits; record fallback origins in provenance.
- Rebuild Bounce with 601 Expert attacks versus 377 previously; the previously sparse 1:00–1:30 passage now has 137 attacks versus 36.
- Validation: 203 non-GUI tests and the audio-only desktop export check passed. Independent package decoding confirms 601 attacks, maximum two-note chords, 125 ms minimum spacing, a peak of 26 attacks/four seconds, no sustain overlaps on any difficulty, and unchanged source audio.

## 0.11.1

Commit message: `fix(charting): preserve voiced guitar movement and tied lyric timing`

- Distinguish written octave-chord voicings from optional authored compact doubles; provide varied shapes for larger octave progressions.
- Preserve higher open-string melodies and mixed open/fretted chord voices while retaining low open chugs.
- Preselect desktop merging when another named guitar covers empty selected-part sections; favor dense palm-muted breakdowns over sparse background lead chords.
- Tied vocal notes extend the previous syllable instead of advancing the lyric counter.
- Rebuild Dying for Attention with both guitar parts and corrected score lyric timing; restore wider voicing only in Boat's Riff 16 occurrences.
- Validation: 199 non-GUI tests plus desktop merge/export checks passed. Independent package parsing confirms Boat notes outside Riff 16, tempo and backing audio are unchanged; Dying retains the same 258 lyric syllables on untied vocal attacks, distinguishes all nine written octave voicings, and removes both long gaps containing active guitar notation.

## 0.11.0

Commit message: `feat(audio): generate playable electronic charts from local recordings`

- Import M4A/MP3/WAV/OGG/Opus/FLAC with local Spotify Basic Pitch inference.
- Add Melody, Balanced, and Moderate accents arrangements, BPM estimation/override, and density/chord limits.
- Reuse original backing audio and embedded metadata/artwork; cache note estimates without uploading audio.
- Add desktop audio-only controls, re-analysis, CLI options, source provenance, and compatible Ogg export.
- Generate an experimental moderate-accent chart from the user-provided 2hollis — Bounce recording.
- Keep repeated inferred pitches on a stable color across context/rest changes.
- Validation: 194 non-GUI tests passed, including real local-model inference; the audio-only desktop import/export integration check passed. The Bounce package was independently parsed and checked for chord/density limits, sustain overlaps, and unchanged original audio.

Audio-only transcription is experimental and cannot reliably separate instruments or guarantee faithful guitar tab transcription.

## 0.10.3

Commit message: `fix(charting): restore musical beat lines and preserve electronic riff contours`

- Restore normal BPM/meter beat lines by default in the desktop and CLI.
- Preserve upper-note changes over low pedals and ascending octave-chord motion.
- Add optional compact doubles for lower-octave melody repeats, explicitly identified as a gameplay choice.
- Verify Bigger Boat's requested patterns; rebuild it and Picking Clothes with normal beat lines.
- Validation: 188 non-GUI tests and the desktop export integration check passed.

## 0.10.2

Commit message: `fix(charting): reuse exact repeated passages and instrumental focus`

- Reuse matching Expert fret patterns, inferred techniques, and lead/rhythm focus.
- Preserve source variations, manual technique overrides, and each occurrence's timing.
- Clip sustain tails in each occurrence's local context and report inconsistent repeats.

## 0.10.1

Commit message: `fix(charting): review Bigger Boat timing and chord voicings`

- Compare the full chart against both source guitar parts and its backing recording.
- Store recording-specific timing corrections in chart provenance.
- Initial wide-octave mapping was superseded by the more contextual voicing in 0.10.3.

Versions 0.10.1–0.10.3 were prepared together and committed as `639873e`; the per-version messages above document those changes without rewriting older Git history.
