// Use alphaTab's public Guitar Pro lyric tokenizer for spaces, hyphens,
// melisma placeholders, merged words and bracketed comments.
const fs = require('node:fs');
const at = require('@coderline/alphatab');
try {
    const texts = JSON.parse(fs.readFileSync(0, 'utf8'));
    process.stdout.write(JSON.stringify(texts.map(text => {
        const lyric = new at.model.Lyrics();
        lyric.text = text;
        lyric.finish();
        return lyric.chunks;
    })));
} catch (error) {
    process.stderr.write(String(error.message || error));
    process.exitCode = 1;
}
