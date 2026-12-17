# CHTabber updates

Each update includes a descriptive Git commit message and its user-facing changes here.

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

Versions 0.10.1–0.10.3 were prepared together as one pending working-tree update; the per-version messages above document those changes without rewriting older Git history.
