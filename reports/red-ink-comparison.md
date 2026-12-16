# Your Name In Red Ink: chart comparison

Compared the two user-supplied SNG files without changing either original. Guitar Expert is the musical comparison target; the community package also contains drums, four guitar difficulties, video, and separate audio stems. Those assets explain most of its larger file size.

## Measured differences

| Measure | CHTabber file | Community file |
| --- | ---: | ---: |
| Note attacks | 932 | 970 |
| Fret gems | 1326 | 1644 |
| Open-note attacks | 228 | 42 |
| HOPO attacks | 3 | 173 |
| Chord attacks | 330 | 500 |
| Sustained gems | 59 | 41 |
| Star power phrases | 0 | 8 |
| Solo ranges | 2 | 0 |
| Practice sections | 33 | 9 |
| Tempo events | 133 | 2 |

The supplied generated export predates the current features: charter is CHTabber with no version, intensity is -1, and it contains only Expert. The community file has intensity 2 and four guitar levels. Both supplied charts contain lyric events; missing lyric data is not the issue in this particular pair. Lyric display/timing was not tested inside Clone Hero.

## Timing: compare after aligning the recordings

Decoded the generated backing and mixed all five community audio stems. Envelope correlation across nine ten-second windows from 0:10 through 2:50 consistently aligns community audio 1.44 seconds before generated audio (correlation 0.876–0.971). This is recording/padding alignment, not a recommendation to shift a chart by 1.44 seconds. Actual audio lengths are 197.699 s and 193.197 s.

After this audio alignment, 923 of the 932 generated attacks have a community attack within 90 ms. Median generated-minus-community note time is +34.12 ms. This is a difference between charts, not proof that either chart is perfectly synced. The generated map has per-measure tempo adjustments; the community chart runs at 165 BPM after pre-roll. Neither strategy is inherently better without checking the recording.

## What the comparison teaches

1. **Open-fret chords lose voices.** Intro: 130 attacks in each chart, but generated has 73 opens and 57 chords; the community has 130 chords and no opens. The source begins with two simultaneous fret-0 strings. CHTabber intentionally collapses those into one open because of the requested fret-0 rule. This removes chord identity even when attack rhythm is right. A selectable treatment of open-fret chords is preferable to silently reversing that preference.
2. **Legato inference misses unmarked eighth-note figures.** Breakdown: both have 128 attacks; generated has zero HOPOs, community has 127. The source has no hammer/pull annotations. Version 0.6.1 adds conservative inference for repeated technical figures with real string/fret evidence; the corresponding 128-note source run now has 80 inferred HOPO destinations. Cross-string transitions stay picked in this uncued case. This deliberately does not duplicate the reference wholesale.
3. **Part focus matters more than raw note count.** PreChorus 1 has 79 versus 78 attacks, yet 63 versus 19 chords; PreChorus 2 has 62 versus 78 attacks. Generated Chorus 2 has 94 opens where the community has none. Those are strong candidates for per-section part selection and open-chord handling, not blanket addition/removal of notes. Exact missing content can also originate in the tab or chosen arrangement.
4. **Generated structure is over-fragmented.** Thirty-three technical labels versus nine musically named sections makes practice navigation harder. Source labels should be preferred, with an editable arrangement layer. Do not pretend neutral auto labels identify verse/chorus by ear.
5. **Star power is absent.** Eight reference guitar phrases versus none generated. This is a real gameplay feature gap; sensible authoring should use phrase boundaries and spacing rather than sprinkling it arbitrarily.
6. **Preserve useful source detail and user choice.** The generated chart has two solo ranges and 59 sustained gems versus no solo ranges and 41 sustained gems in the reference. These differences are not automatically errors. Keep source-derived lead detail, existing sustain release fixes, open-note preference, and editable technique/rating controls.

## Section evidence

Times below follow the community recording timeline. Generated notes were shifted by the measured audio alignment for counting, so a boundary note can change a count by one.

| Section | Time | Attacks G/C | Opens G/C | HOPOs G/C | Chords G/C |
| --- | --- | ---: | ---: | ---: | ---: |
| Intro | 0:00 | 130/130 | 73/0 | 0/0 | 57/130 |
| Verse 1 | 0:25 | 79/93 | 2/0 | 0/13 | 14/14 |
| PreChorus 1 | 0:48 | 79/78 | 2/16 | 0/15 | 63/19 |
| Chorus 1 | 1:03 | 128/129 | 8/0 | 0/0 | 56/129 |
| Verse 2 | 1:26 | 128/128 | 24/0 | 0/0 | 92/80 |
| Breakdown | 1:49 | 128/128 | 0/0 | 0/127 | 0/0 |
| PreChorus 2 | 2:12 | 62/78 | 16/16 | 0/15 | 14/19 |
| Chorus 2 | 2:27 | 128/129 | 94/0 | 0/0 | 34/109 |
| Outro | 2:50 | 70/77 | 9/10 | 3/3 | 0/0 |

## Changes implemented in the program

- Conservative same-string HOPO inference for repeated unmarked eighth-note technical figures; regression tested. Follow tab mode retains source-only techniques.
- Automatic versioned output names and incrementing collision suffixes in desktop and CLI.
- Explicit overwrite checkbox/CLI flag skips automatic naming; replacement is staged, and failed packaging leaves the previous export intact.
- Current earlier features already address missing lower levels, intensity metadata, author/version credits, and sustain overlaps. The supplied old generated chart does not include those features.

## Remaining priorities

Add per-section lead/rhythm overrides and an option for preserving voiced open-fret chords; add musically bounded star power; make section boundaries editable; provide synchronized audio/chart preview. Confirm selected recording/version before applying microtiming offsets. One community chart is a useful reference, not enough data to calibrate a universal difficulty model.

No model training was performed. The findings informed explicit converter rules and tests. Original charts and community author credit were preserved. The visual comparison HTML shows short aligned note excerpts without audio, video, or lyric reproduction.

## Rebuilt comparison candidate

`From First to Last - Your Name In Red Ink-CH (CHTabber v0.6.1).sng` was rebuilt through the shared converter. All 932 Expert attack ticks and the original tempo alignment are retained; Expert HOPO attacks increase from 3 to 83. All four difficulties are included, 205 lyric events from the supplied generated chart are preserved, and the independent parser verifies no overlapping sustain holds. Source fret-0 behavior is unchanged. Rating is the current automatic estimate 4/6, compared with the community author's 2/6; it remains an editable, uncalibrated estimate. Reusing the original supplied backing required removing and reapplying its three-second padding, so this candidate audio has been re-encoded. In-game feel and lyric display still require playtesting.
