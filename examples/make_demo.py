"""Create an original four-bar MIDI riff and an aligned, simple tone backing."""
from array import array
import math
from pathlib import Path
import sys
import wave

import mido


def main():
    folder = Path(__file__).resolve().parent
    pitches = [40, 43, 45, 47, 52, 47, 45, 43] * 4
    midi = mido.MidiFile(ticks_per_beat=480)
    track = mido.MidiTrack()
    midi.tracks.append(track)
    track.extend([mido.MetaMessage("track_name", name="Demo Guitar"),
                  mido.MetaMessage("set_tempo", tempo=500_000),
                  mido.MetaMessage("time_signature", numerator=4, denominator=4),
                  mido.MetaMessage("marker", text="Demo riff")])
    for index, pitch in enumerate(pitches):
        track.append(mido.Message("note_on", note=pitch, velocity=90, time=0 if index == 0 else 30))
        track.append(mido.Message("note_off", note=pitch, time=210))
    track.append(mido.MetaMessage("end_of_track", time=30))
    midi.save(folder / "demo.mid")
    rate = 22050
    samples = array("h")
    for pitch in pitches:
        frequency = 440 * 2 ** ((pitch - 69) / 12)
        for i in range(round(rate / 4)):
            t = i / rate
            envelope = min(1.0, t / 0.01) * max(0.0, 1 - t / 0.22)
            samples.append(round(8000 * envelope * math.sin(2 * math.pi * frequency * t)))
    samples.extend([0] * rate * 4)
    if sys.byteorder != "little":
        samples.byteswap()
    with wave.open(str(folder / "demo.wav"), "wb") as audio:
        audio.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        audio.writeframes(samples.tobytes())
    print(f"Created {folder / 'demo.mid'} and {folder / 'demo.wav'}")


if __name__ == "__main__":
    main()
