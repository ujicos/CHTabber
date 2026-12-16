// alphaTab handles modern GP7/GP8 files and their playback order headlessly.
const fs = require('node:fs');
const at = require('@coderline/alphatab');
try {
    const score = at.importer.ScoreLoader.loadScoreFromBytes(new Uint8Array(fs.readFileSync(process.argv[2])));
    const file = new at.midi.MidiFile();
    const notes = new Map();
    const tempos = {};
    const signatures = {};
    class Collector extends at.midi.AlphaSynthMidiFileHandler {
        addNote(track, start, length, key, velocity, channel) {
            if (!notes.has(track)) notes.set(track, []);
            notes.get(track).push({tick: start, duration: Math.max(1, length), pitch: key});
        }
        addTempo(tick, tempo) { tempos[tick] = Math.round(60000000 / tempo); }
        addTimeSignature(tick, numerator, denominator) { signatures[tick] = [numerator, denominator]; }
    }
    const generator = new at.midi.MidiFileGenerator(score, new at.Settings(), new Collector(file, true));
    generator.generate();
    const bars = generator.tickLookup.masterBars;
    const openAttacks = new Set();
    const hopoAttacks = new Set();
    const details = new Map();
    const markers = {};
    const lyrics = new Map();
    for (const played of bars) {
        if (played.masterBar.section) markers[played.start] = played.masterBar.section.text || played.masterBar.section.marker || 'Section';
        for (const track of score.tracks) for (const staff of track.staves) {
            const bar = staff.bars[played.masterBar.index];
            if (!bar || staff.isPercussion) continue;
            for (const voice of bar.voices) for (const beat of voice.beats) {
                const text = beat.lyrics && beat.lyrics.find(value => value && value.trim());
                if (text) {
                    const tick = played.start + beat.playbackStart;
                    if (!lyrics.has(tick)) lyrics.set(tick, {tick, text, end_tick: tick + beat.playbackDuration});
                }
                for (const note of beat.notes) {
                const key = `${track.index}:${played.start + beat.playbackStart}:${note.realValue}`;
                details.set(key, {tap: beat.tap, string: note.string, fret: note.fret, palm_muted: note.isPalmMute});
                if (note.isHammerPullDestination) hopoAttacks.add(key);
                if (note.string > 0 && note.fret === 0 && !note.isTieDestination) {
                    openAttacks.add(key);
                }
                }
            }
        }
    }
    for (const [track, events] of notes) for (const event of events) {
        event.open = openAttacks.has(`${track}:${event.tick}:${event.pitch}`);
        event.hopo = hopoAttacks.has(`${track}:${event.tick}:${event.pitch}`);
        Object.assign(event, details.get(`${track}:${event.tick}:${event.pitch}`) || {});
    }
    process.stdout.write(JSON.stringify({
        title: score.title, artist: score.artist, resolution: file.division,
        tempos, signatures, markers, lyrics: Array.from(lyrics.values()),
        measures: bars.map(b => b.start).concat(bars.length ? [bars[bars.length - 1].end] : []),
        tracks: score.tracks.map(t => ({id: t.index + 1, name: t.name,
            percussion: t.staves.every(s => s.isPercussion), notes: notes.get(t.index) || []}))
    }));
} catch (error) {
    process.stderr.write(String(error.message || error));
    process.exitCode = 1;
}
