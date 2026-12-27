"""Tonalidad: perfiles de Krumhansl-Kessler + evidencia de los acordes."""
import numpy as np

from .theory import chord_pcs, note_name, uses_flats

MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])


def pcs_histogram(segments):
    hist = np.zeros(12)
    for seg in segments:
        for pc in chord_pcs(seg["root"], seg["quality"]):
            hist[pc] += seg["end"] - seg["start"]
    return hist


def estimate(chroma_sum, segments):
    hist = pcs_histogram(segments)
    mix = np.asarray(chroma_sum, float)
    mix = mix / (mix.sum() or 1) + hist / (hist.sum() or 1)
    if mix.std() < 1e-9:
        return None
    chords = [s for s in segments if s["root"] is not None]
    total = sum(s["end"] - s["start"] for s in chords) or 1
    scores = []
    for mode, profile in (("major", MAJOR), ("minor", MINOR)):
        third = "" if mode == "major" else "m"
        for tonic in range(12):
            value = float(np.corrcoef(mix, np.roll(profile, tonic))[0, 1])
            own = [s for s in chords
                   if s["root"] == tonic and (s["quality"] in ("m", "m7")) == (third == "m")]
            value += 0.15 * sum(s["end"] - s["start"] for s in own) / total
            # la canción suele empezar y, sobre todo, terminar en la tónica
            if own and chords[-1] in own:
                value += 0.08
            if own and chords[0] in own:
                value += 0.05
            scores.append((value, tonic, mode))
    scores.sort(reverse=True)
    best, tonic, mode = scores[0]
    margin = best - scores[1][0]
    confidence = float(np.clip(0.5 * best + 2.5 * margin, 0, 1))
    spanish = "Mayor" if mode == "major" else "Menor"
    return {"tonic": tonic, "mode": mode, "confidence": round(confidence, 2),
            "name": f"{note_name(tonic, uses_flats(tonic, mode))} {spanish}",
            "scale": "Mayor" if mode == "major" else "Menor natural"}
