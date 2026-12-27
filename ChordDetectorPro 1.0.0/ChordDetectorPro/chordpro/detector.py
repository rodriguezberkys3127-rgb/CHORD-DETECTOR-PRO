"""Reconocimiento de acordes.

1. STFT y supresión de percusión (filtrado de mediana armónico/percusivo).
2. Espectro por semitonos, corregido según la afinación detectada.
3. NNLS contra un diccionario de notas con armónicos -> actividad por nota.
4. Cromas (general y de bajo) comparados con plantillas de acordes.
5. Viterbi: cambiar de acorde tiene un coste (validación temporal).
"""
import numpy as np
from scipy.ndimage import median_filter
from scipy.optimize import nnls

from .audio import SR
from .errors import Cancelled
from .theory import QUALITIES

N_FFT = 8192
HOP = 2048
LOW, HIGH = 28, 100          # notas MIDI analizadas (E1 .. E7)
PENALTY = {"": 0.0, "m": 0.0, "7": .015, "maj7": .015, "m7": .02, "dim": .045,
           "aug": .05, "sus2": .05, "sus4": .045, "dim7": .06, "m7b5": .03}


def _check(cancel):
    if cancel and cancel():
        raise Cancelled()


def _semitone_spectrum(y, progress, cancel):
    window = np.hanning(N_FFT).astype(np.float32)
    padded = np.pad(y, (N_FFT // 2, N_FFT // 2))
    n = 1 + len(y) // HOP
    nbins = int(2700 * N_FFT / SR)
    mag = np.empty((n, nbins), np.float32)
    rms = np.empty(n, np.float32)
    for start in range(0, n, 256):
        _check(cancel)
        idx = np.arange(start, min(start + 256, n))
        frames = np.stack([padded[i * HOP:i * HOP + N_FFT] for i in idx])
        rms[idx] = np.sqrt((frames ** 2).mean(1))
        mag[idx] = np.abs(np.fft.rfft(frames * window, axis=1))[:, :nbins]
        progress(0.05 + 0.25 * idx[-1] / n)

    # máscara armónica: lo estable en el tiempo gana a lo ancho en frecuencia
    for start in range(0, n, 1000):
        _check(cancel)
        lo, hi = max(0, start - 8), min(n, start + 1008)
        block = mag[lo:hi].copy()
        harm = median_filter(block, size=(9, 1))
        perc = median_filter(block, size=(1, 17))
        mask = harm ** 2 / (harm ** 2 + perc ** 2 + 1e-12)
        end = min(n, start + 1000)
        mag[start:end] = (block * mask)[start - lo:end - lo]
        progress(0.30 + 0.20 * end / n)

    freqs = np.arange(1, nbins - 1) * SR / N_FFT
    a, b, c = mag[:, :-2], mag[:, 1:-1], mag[:, 2:]
    is_peak = (b > a) & (b >= c) & (b > 0.01 * mag.max(1, keepdims=True))
    rows, cols = np.nonzero(is_peak)
    al, be, ga = a[rows, cols], b[rows, cols], c[rows, cols]
    denom = al - 2 * be + ga
    offset = np.where(np.abs(denom) > 1e-12, 0.5 * (al - ga) / np.where(denom == 0, 1, denom), 0)
    midi = 69 + 12 * np.log2((freqs[cols] + offset * SR / N_FFT) / 440.0)
    # afinación global: desviación media circular respecto al semitono
    tuning = 0.0
    if len(midi):
        tuning = float(np.angle(np.sum(be * np.exp(2j * np.pi * midi))) / (2 * np.pi))
    notes = np.rint(midi - tuning).astype(int)
    keep = (notes >= LOW) & (notes < HIGH)
    spec = np.zeros((n, HIGH - LOW), np.float32)
    np.add.at(spec, (rows[keep], notes[keep] - LOW), be[keep])
    return spec, rms, tuning


def _note_dictionary():
    size = HIGH - LOW
    d = np.zeros((size, size))
    for note in range(size):
        for h in range(1, 9):
            pos = note + int(round(12 * np.log2(h)))
            if pos < size:
                d[pos, note] += 0.65 ** (h - 1)
    return d / np.linalg.norm(d, axis=0)


def chromagrams(y, progress=lambda p: None, cancel=None):
    """(croma, croma_bajo, rms, afinación_en_semitonos), una fila por bloque."""
    spec, rms, tuning = _semitone_spectrum(y, progress, cancel)
    n = len(spec)
    dictionary = _note_dictionary()
    midi = np.arange(LOW, HIGH)
    chroma = np.zeros((n, 12))
    bass = np.zeros((n, 12))
    treble_w = np.clip((midi - 36) / 12, 0, 1) * np.clip((96 - midi) / 12, 0, 1)
    bass_w = np.clip((55 - midi) / 7, 0, 1)
    compressed = np.sqrt(spec)
    for i in range(n):
        if i % 200 == 0:
            _check(cancel)
            progress(0.50 + 0.40 * i / n)
        if compressed[i].any():
            act, _ = nnls(dictionary, compressed[i], maxiter=1000)
            np.add.at(chroma[i], midi % 12, act * treble_w)
            np.add.at(bass[i], midi % 12, act * bass_w)
    return chroma, bass, rms, tuning


def _templates():
    labels, vectors = [], []
    for quality, intervals in QUALITIES.items():
        for root in range(12):
            v = np.zeros(12)
            v[[(root + i) % 12 for i in intervals]] = 1
            labels.append((root, quality))
            vectors.append(v / np.linalg.norm(v))
    return labels, np.array(vectors)


def _unit(x):
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-9)


def detect(chroma, bass, rms, duration, sensitivity=50):
    """Lista de segmentos. sensitivity 0..100: más alto = más cambios."""
    labels, templates = _templates()
    n = len(chroma)
    unit = _unit(chroma)
    score = unit @ templates.T
    score -= np.array([PENALTY[q] for _, q in labels])
    bass_norm = bass / np.maximum(bass.max(1, keepdims=True), 1e-9)
    score += 0.07 * bass_norm[:, [r for r, _ in labels]]
    # "sin acorde": silencio o energía repartida sin estructura
    silent = rms < max(0.004, 0.04 * np.percentile(rms, 95))
    none = np.full(n, 0.55)
    none[silent] = 2.0
    score = np.hstack([score, none[:, None]])

    sens = min(100, max(0, sensitivity)) / 100
    switch = 1.5 * (0.08 ** sens)        # 1.5 (estable) .. 0.12 (sensible)
    states = score.shape[1]
    back = np.zeros((n, states), np.int16)
    total = score[0].copy()
    for i in range(1, n):
        best = int(total.argmax())
        stay = total >= total[best] - switch
        back[i] = np.where(stay, np.arange(states), best)
        total = np.where(stay, total, total[best] - switch) + score[i]
    path = np.empty(n, int)
    path[-1] = int(total.argmax())
    for i in range(n - 1, 0, -1):
        path[i - 1] = back[i, path[i]]

    hop_s = HOP / SR
    edges = [0] + [i for i in range(1, n) if path[i] != path[i - 1]] + [n]
    segments = []
    for a, b in zip(edges[:-1], edges[1:]):
        start = 0.0 if a == 0 else (a - 0.5) * hop_s
        end = duration if b == n else (b - 0.5) * hop_s
        if end - start <= 0:
            continue
        state = path[a]
        if state == len(labels):
            seg = {"root": None, "quality": "", "bass": None, "confidence": 0.0}
        else:
            root, quality = labels[state]
            low = bass[a:b].sum(0)
            top = int(low.argmax())
            tones = [(root + i) % 12 for i in QUALITIES[quality]]
            inversion = top if (top != root and top in tones and low[top] > 1.6 * low[root]) else None
            fit = float(np.mean(unit[a:b] @ templates[state]))
            seg = {"root": root, "quality": quality, "bass": inversion,
                   "confidence": round(float(np.clip((fit - 0.5) / 0.45, 0, 1)), 2)}
        seg.update(start=round(start, 3), end=round(end, 3), manual=False)
        segments.append(seg)
    return segments
