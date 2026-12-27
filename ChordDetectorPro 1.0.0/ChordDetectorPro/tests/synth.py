"""Audio sintético con acordes conocidos para pruebas y proyecto de ejemplo."""
import numpy as np

from chordpro.theory import QUALITIES, parse_chord

SR = 22050


def tone(midi, seconds, amp=0.12, detune=0.0):
    t = np.arange(int(seconds * SR)) / SR
    f = 440 * 2 ** ((midi + detune - 69) / 12)
    wave = sum(0.6 ** h * np.sin(2 * np.pi * f * (h + 1) * t) for h in range(6) if f * (h + 1) < SR / 2)
    env = np.minimum(1, t / 0.01) * np.exp(-t * 0.8)
    env *= np.minimum(1, (seconds - t) / 0.02)
    return amp * wave * env


def chord_audio(name, seconds, detune=0.0):
    root, quality, bass = parse_chord(name)
    notes = [60 + root + i for i in QUALITIES[quality]]
    low = 36 + (root if bass is None else bass)
    return sum(tone(n, seconds, detune=detune) for n in notes) + tone(low, seconds, 0.16, detune)


def song(chords, bpm=100, beats_per_chord=4, drums=True, detune=0.0, noise=0.002):
    """Cada acorde se rasguea en cada pulso, con bombo/caja opcionales."""
    beat = 60 / bpm
    total = len(chords) * beats_per_chord
    y = np.zeros(int(round(total * beat * SR)) + SR // 10)
    rng = np.random.default_rng(1)
    for i in range(total):
        start = int(round(i * beat * SR))
        chunk = chord_audio(chords[i // beats_per_chord], beat, detune)
        y[start:start + len(chunk)] += chunk
        if drums:
            t = np.arange(int(0.08 * SR)) / SR
            if i % 2 == 0:
                hit = 0.35 * np.sin(2 * np.pi * (50 + 60 * np.exp(-t * 40)) * t) * np.exp(-t * 35)
            else:
                hit = 0.12 * rng.standard_normal(len(t)) * np.exp(-t * 45)
            y[start:start + len(hit)] += hit
    y += noise * rng.standard_normal(len(y))
    return (0.9 * y / np.abs(y).max()).astype(np.float32)
