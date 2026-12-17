/* Local inference using Spotify Basic Pitch's Apache-2.0 pretrained model.
 * No network requests: model and weights are loaded from the installed package.
 */
const fs = require('node:fs');
const path = require('node:path');
const tf = require('@tensorflow/tfjs');
const {BasicPitch, outputToNotesPoly, noteFramesToTime} = require('@spotify/basic-pitch');

async function main() {
  const [input, output] = process.argv.slice(2);
  if (!input || !output) throw new Error('Expected mono 22050 Hz float32 PCM and output JSON paths.');
  const bytes = fs.readFileSync(input);
  const samples = new Float32Array(bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset+bytes.byteLength));
  if (samples.length > 22050*1200) throw new Error('Audio transcription is limited to 20 minutes.');
  const directory = path.resolve(path.dirname(require.resolve('@spotify/basic-pitch')), '../model');
  const manifest = JSON.parse(fs.readFileSync(path.join(directory, 'model.json'), 'utf8'));
  const weights = Buffer.concat(manifest.weightsManifest.flatMap(group => group.paths.map(p => fs.readFileSync(path.join(directory,p)))));
  const graph = await tf.loadGraphModel(tf.io.fromMemory({
    modelTopology: manifest.modelTopology,
    weightSpecs: manifest.weightsManifest.flatMap(group => group.weights),
    weightData: weights.buffer.slice(weights.byteOffset,weights.byteOffset+weights.byteLength)
  }));
  const predictor = new BasicPitch(Promise.resolve(graph));
  const evaluateFrame = predictor.evaluateSingleFrame.bind(predictor);
  let scoped = false;
  predictor.evaluateSingleFrame = async (...args) => {
    if (scoped) tf.engine().endScope();
    tf.engine().startScope(); scoped=true;
    return evaluateFrame(...args);
  };
  const frames=[], onsets=[];
  let last=-1;
  await predictor.evaluateModel(samples, (f,o,c) => {
    frames.push(...f); onsets.push(...o);
    tf.engine().endScope(); scoped=false;
  }, p => {
    const percent=Math.floor(p*100);
    if (percent!==last) {process.stdout.write(JSON.stringify({progress:percent})+'\n'); last=percent;}
  });
  if (scoped) tf.engine().endScope();
  const notes = noteFramesToTime(outputToNotesPoly(frames,onsets,0.30,0.25,5,true,2093,65.4,false));
  fs.writeFileSync(output,JSON.stringify({model:'Spotify Basic Pitch 1.0.1',sample_rate:22050,notes}));
  graph.dispose();
}
main().catch(error => {console.error(error.stack || String(error)); process.exitCode=1;});
