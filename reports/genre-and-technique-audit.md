# Charting-style audit and v0.7.0 changes

Inspected readable Expert guitar tracks from the user-authorized Downloads/charts folder. No original package was changed. This is an explicit rule audit, not model training and not a claim that one style is universally correct.

## Local sample

Parsed 49 community charts and 4 CHTabber exports containing notes.chart/Expert guitar. Other package formats are not included in these counts. The library is heavily weighted toward rock/metal, and includes a deliberately labeled electronic overchart; it is not a balanced genre-training corpus.

| Sample | Attacks | Three-note chords | G/Y/O | G/Y/O share of three-note chords |
| --- | ---: | ---: | ---: | ---: |
| Community | 70008 | 4450 | 50 | 1.12% |
| CHTabber | 2797 | 246 | 62 | 25.20% |

The 2hollis trauma reference is explicitly an Overchart and contains 2,959 tap attacks with intensity 14. It should not define normal electronic charting. The ordinary fake friend community chart has 389 attacks, 218 chords, no taps/HOPOs, and no G/Y/O. These contrasting cases reinforce using profiles and source phrases rather than globally making electronic or fast music tappable.

## Matched sources

- [Bigger Boat](https://www.songsterr.com/a/wsa/nothingnowhere-clayton-king-were-gonna-need-a-bigger-boat-tab-s3037751): revision 7571385, 151 measures, two guitar parts and bass/drums. Source lead contains 40 hp origins, 9 slide flags, and no tap flags. Old local CHTabber export has 584 attacks, 63 HOPO attacks, zero taps, and 8 G/Y/O chords.
- [jeans](https://www.songsterr.com/a/wsa/2hollis-jeans-tab-s2743870): revision 3610585, 107 measures; the selected pitched part has 192 notes encoded with guitar frets. No vocal track is supplied. Electronic-profile validation preserves its melody pitch information, avoids physical fret-0 open attacks, and exports four difficulties. This validates notation conversion, not recording sync or vocal transcription.
- [Shadow Moses](https://www.songsterr.com/a/wsa/bring-me-the-horizon-shadow-moses-tab-s379814) matches the local community title. Inspected the three guitar parts and lead vocal notation; the vocal part contains 306 pitched notes. The new arranger successfully follows them with instrumental fallback and breathing gaps. Matching titles does not guarantee identical audio edits or authoring choices.
- The previous [Red Ink comparison](red-ink-comparison.md) supplies the aligned timing/phrase analysis against a specific community chart.

## Implemented rules

- Penalize G/Y/O as a default triad choice, while preserving changed chord identities and permitting the shape when needed. Stop reserving lanes for source let-ring holds whose exported tails already end before the next attack.
- Treat Songsterr legato slides as origins of legato at the destination. Recognize short reachable hammer/pull turns that do not meet the whole-run filter. Existing source-only mode still bypasses inference.
- Technical guitar is an explicit gameplay-tapping style for qualifying continuous, changing lead figures. Ordinary guitar mode uses conservative physical evidence. Slow high-fret notes and a single high jump do not prove tapping.
- Electronic/pop profiles treat tab frets as melodic pitch encoding, remove physical guitar-open/tap assumptions, and retain melodic attack timing.
- Pitched vocals can replace lead by phrase. Short note-release pauses under two seconds remain empty; long gaps return to lead without stacking instruments. Lyrics alone do not provide vocal pitches.
- Detect only trailing audio silence below -55 dB lasting at least five seconds; keep a 0.75-second audible tail and protect chart/lyric/end buffers. Require at least three seconds of actual removal. Never alter source audio or the download cache.

## Bigger Boat candidate

The new technical-profile candidate retains all 584 Expert attack ticks from the supplied generated package. Independent parsing reports 79 HOPO attacks, 15 tap attacks, and zero G/Y/O chords. The new conservative guitar mode has zero inferred taps because the tab has no authored taps and lacks sufficient wide-reach physical evidence; technical profile is an explicit authoring alternative. Neither result is claimed to be a hand-authored definitive chart. The original backing was unpadded and re-encoded so alignment could be reused without another download.

## Limitations

Neither of the two user-linked tabs includes a pitched vocal track. The checkbox reports that before downloading audio instead of inventing a vocal melody. Use an input containing vocal notes, or select a tab with vocal notation. No audio pitch-transcription system was added.

Community notes, audio, video, and lyrics are not copied into the program as templates. The local files are references for aggregate choices and matched-source diagnostics. Per-section manual part focus and a synchronized chart/audio preview remain useful next improvements.
