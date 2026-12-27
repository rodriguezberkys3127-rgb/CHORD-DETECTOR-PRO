"""BPM y pulsos: flujo espectral, autocorrelación y seguimiento dinámico (Ellis)."""
import numpy as np

from .audio import SR

HOP = 512
N_FFT = 2048


def onset_envelope(y):
    window = np.hanning(N_FFT).astype(np.float32)
    padded = np.pad(y, (N_FFT // 2, N_FFT // 2))
    n = 1 + len(y) // HOP
    env = np.zeros(n)
    prev = None
    for start in range(0, n, 512):
        frames = np.stack([padded[i * HOP:i * HOP + N_FFT] for i in range(start, min(start + 512, n))])
        spec = np.log1p(10 * np.abs(np.fft.rfft(frames * window, axis=1)))
        ref = np.vstack([spec[:1] if prev is None else prev, spec[:-1]])
        env[start:start + len(spec)] = np.maximum(spec - ref, 0).sum(1)
        prev = spec[-1:]
    env -= np.convolve(env, np.ones(43) / 43, "same")[:n]
    env = np.maximum(env, 0)
    return env / (env.std() + 1e-9)


def analyze(y):
    """(bpm | None, confianza, pulsos_en_segundos)."""
    env = onset_envelope(y)
    fps = SR / HOP
    n = len(env)
    if n < fps * 4 or env.max() < 1e-6:
        return None, 0.0, []
    # la periodicidad se mide sobre los ataques (su posición), no sobre su timbre:
    # así bombo y caja cuentan igual y no se confunde el pulso con su mitad
    peak = (env > np.roll(env, 1)) & (env >= np.roll(env, -1)) & (env > 0.3)
    impulses = np.convolve(peak * np.minimum(env, 3.0) ** 0.25, [0.25, 0.5, 1, 0.5, 0.25], "same")
    centered = impulses - impulses.mean()
    spec = np.fft.rfft(centered, 2 * n)
    ac = np.fft.irfft(spec * np.conj(spec))[:n]
    lags = np.arange(int(fps * 60 / 220), min(int(fps * 60 / 45), n - 2))
    if len(lags) == 0 or ac[0] <= 0:
        return None, 0.0, []
    prior = np.exp(-0.5 * (np.log2(60 * fps / lags / 115) / 0.9) ** 2)
    lag = int(lags[np.argmax(ac[lags] * prior)])
    strength = float(np.clip(ac[lag] / ac[0] * n / (n - lag), 0, 1))
    if strength < 0.06:
        return None, round(strength, 2), []

    score = env.copy()
    back = np.full(n, -1)
    lo, hi = int(round(lag * 0.5)), int(round(lag * 2))
    for i in range(lo, n):
        prev = np.arange(max(0, i - hi), i - lo + 1)
        cand = score[prev] - 100 * np.log((i - prev) / lag) ** 2
        j = int(cand.argmax())
        if cand[j] > 0:
            score[i] += cand[j]
            back[i] = prev[j]
    i = int(n - lag + score[n - lag:].argmax())
    beats = []
    while i >= 0:
        beats.append(i)
        i = back[i]
    beats = np.array(beats[::-1])
    if len(beats) < 4:
        return None, round(strength, 2), []
    # ajuste lineal de los intervalos regulares: precisión mayor que un bloque
    gaps = np.diff(beats)
    median = np.median(gaps)
    good = gaps[np.abs(gaps - median) < 0.15 * median]
    bpm = 60 * fps / float(good.mean())
    return round(bpm, 1), round(strength, 2), [round(float(b) / fps, 3) for b in beats]


def meter(beats, segments):
    """Compás estimado por la posición de los cambios de acorde sobre los pulsos."""
    if len(beats) < 16:
        return None, 0.0
    beats = np.array(beats)
    changes = [int(np.argmin(np.abs(beats - s["start"]))) for s in segments[1:]]
    if len(changes) < 4:
        return None, 0.0
    results = {}
    for size in (4, 3):
        counts = np.bincount([c % size for c in changes], minlength=size)
        share = counts.max() / len(changes)
        results[size] = (share - 1 / size) / (1 - 1 / size)
    size = max(results, key=results.get)
    if results[size] < 0.35:
        return None, round(float(results[size]), 2)
    return f"{size}/4", round(float(results[size]), 2)
