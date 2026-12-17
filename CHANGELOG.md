# CHTabber updates

Each update includes a descriptive Git commit message and its user-facing changes here.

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
