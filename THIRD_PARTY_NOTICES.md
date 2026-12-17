# Third-party audio transcription

CHTabber uses Spotify's pretrained Basic Pitch model and JavaScript implementation via the official `@spotify/basic-pitch` npm dependency. Spotify Basic Pitch is copyright Spotify AB and distributed under Apache License 2.0. The installed package includes its license, model, and weights.

- Source and model: https://github.com/spotify/basic-pitch-ts
- License: https://github.com/spotify/basic-pitch-ts/blob/main/LICENSE
- TensorFlow.js runtime: https://github.com/tensorflow/tfjs (Apache License 2.0)

CHTabber does not claim authorship of these libraries or model, and does not train the model on Clone Hero community charts. Audio-only charting combines this pretrained model with CHTabber's signal analysis and gameplay arrangement rules. The CH-specific code and documentation remain AI-authored.
