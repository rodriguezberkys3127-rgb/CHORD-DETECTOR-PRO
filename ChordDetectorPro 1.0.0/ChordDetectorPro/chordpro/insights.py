"""Progresiones, repeticiones, secciones y estimación de estilo."""
from .theory import chord_name, uses_flats


def fmt(seconds):
    minutes, secs = divmod(int(seconds), 60)
    return f"{minutes}:{secs:02d}"


def label_segments(segments, key):
    flats = bool(key) and uses_flats(key["tonic"], key["mode"])
    for seg in segments:
        seg["name"] = chord_name(seg["root"], seg["quality"], seg["bass"], flats)
    return segments


def _collapsed(segments):
    out = []
    for s in segments:
        if s["root"] is None:
            continue
        if not out or out[-1][0] != s["name"]:
            out.append((s["name"], s["start"]))
    return out


def progressions(segments, limit=3):
    seq = _collapsed(segments)
    names = [n for n, _ in seq]
    found = []
    for size in range(2, 9):
        positions = {}
        for i in range(len(names) - size + 1):
            gram = tuple(names[i:i + size])
            last = positions.setdefault(gram, [])
            if not last or i >= last[-1] + size:
                last.append(i)
        for gram, where in positions.items():
            if len(where) > 1 and len(set(gram)) > 1:
                found.append((len(where) * size - size * 0.5, -where[0], size, gram, where))
    found.sort(reverse=True)
    result, seen = [], []
    for _, _, size, gram, where in found:
        doubled = " ".join(gram * 3)
        if any(" ".join(gram) in other or " ".join(other.split()[:size]) == " ".join(gram) for other in seen):
            continue
        seen.append(doubled)
        result.append({"chords": list(gram), "count": len(where),
                       "times": [round(seq[i][1], 2) for i in where]})
        if len(result) == limit:
            break
    return result


def sections(segments, beats, duration, beats_per_bar=4):
    """Bloques de 8 compases agrupados por similitud armónica (A, B, C...)."""
    if len(beats) < beats_per_bar * 16:
        return []
    size = beats_per_bar * 8

    def chord_at(t):
        for s in segments:
            if s["start"] <= t < s["end"]:
                return s["name"]
        return "N.C."

    blocks = []
    for i in range(0, len(beats), size):
        chunk = beats[i:i + size]
        if len(chunk) < size // 2:
            break
        blocks.append((beats[i] if i else 0.0, [chord_at(t + 0.15) for t in chunk]))
    kinds, out = [], []
    for start, content in blocks:
        for idx, ref in enumerate(kinds):
            same = sum(a == b for a, b in zip(ref, content)) / len(content)
            if same >= 0.75:
                break
        else:
            kinds.append(content)
            idx = len(kinds) - 1
        label = chr(ord("A") + min(idx, 25))
        if out and out[-1]["label"] == label:
            continue
        out.append({"label": label, "start": round(start, 2)})
    for cur, nxt in zip(out, out[1:] + [{"start": duration}]):
        cur["end"] = round(nxt["start"], 2)
    return out


def style(segments, bpm):
    """Regla orientativa; con solo armonía y tempo el género no es fiable."""
    chords = [s for s in segments if s["root"] is not None]
    if not bpm or len(chords) < 8:
        return {"name": "No determinado", "confidence": "insuficiente"}
    sevenths = sum(s["quality"] in ("7", "maj7", "m7", "m7b5", "dim7") for s in chords) / len(chords)
    if sevenths > 0.5:
        name = "Jazz / Blues / Soul"
    elif bpm < 85:
        name = "Balada"
    else:
        name = "Pop / Rock"
    return {"name": name, "confidence": "baja"}


def summarize(segments, key, bpm, beats, duration, meter_name=None):
    label_segments(segments, key)
    seq = _collapsed(segments)
    chords = [s for s in segments if s["root"] is not None]
    total = sum(s["end"] - s["start"] for s in chords)
    confidence = sum(s["confidence"] * (s["end"] - s["start"]) for s in chords) / total if total else 0
    return {
        "changes": max(0, len(seq) - 1),
        "progressions": progressions(segments),
        "sections": sections(segments, beats, duration, 3 if meter_name == "3/4" else 4),
        "style": style(segments, bpm),
        "confidence": round(confidence, 2),
    }
