"""Digitaciones de guitarra (afinación estándar) calculadas por búsqueda."""
from functools import lru_cache
from itertools import product

from .theory import chord_pcs

TUNING = (40, 45, 50, 55, 59, 64)   # E2 A2 D3 G3 B3 E4


def _fingers(frets):
    """(dedos, traste_de_cejilla) o None si no se puede pisar con 4 dedos."""
    pressed = [(f, s) for s, f in enumerate(frets) if f and f > 0]
    fingers = [0] * 6
    if not pressed:
        return fingers, 0
    low = min(f for f, _ in pressed)
    at_low = [s for f, s in pressed if f == low]
    barre = 0
    if len(pressed) > 4:
        first = at_low[0]
        # con cejilla no puede haber cuerdas al aire bajo ella
        if len(at_low) < 2 or any(frets[s] == 0 for s in range(first, 6)):
            return None
        barre = low
        for s in at_low:
            fingers[s] = 1
    rest = sorted((f, s) for f, s in pressed if not (barre and f == low))
    start = 2 if barre else 1
    if start + len(rest) - 1 > 4:
        return None
    for i, (_, s) in enumerate(rest):
        fingers[s] = start + i
    return fingers, barre


@lru_cache(maxsize=2048)
def voicings(root, quality, bass=None, limit=5):
    pcs = chord_pcs(root, quality)
    if not pcs:
        return ()
    low_note = root if bass is None else bass
    required = set(pcs)
    if len(pcs) == 4:
        required.discard((root + 7) % 12) if quality in ("7", "maj7", "m7") else None
    found = {}
    for base in range(1, 13):
        options = []
        for string in TUNING:
            frets = [None] + ([0] if string % 12 in pcs else [])
            frets += [f for f in range(base, base + 4) if (string + f) % 12 in pcs]
            options.append(frets)
        for frets in product(*options):
            sounding = [s for s, f in enumerate(frets) if f is not None]
            if len(sounding) < 4 or sounding != list(range(sounding[0], sounding[-1] + 1)):
                continue
            notes = [TUNING[s] + frets[s] for s in sounding]
            if notes[0] % 12 != low_note or not required <= {n % 12 for n in notes}:
                continue
            fingered = _fingers(frets)
            if fingered is None:
                continue
            pressed = [f for f in frets if f]
            position = min(pressed) if pressed else 0
            span = max(pressed) - position if pressed else 0
            opens = frets.count(0)
            cost = (position * 1.2 + (6 - len(sounding)) * 0.9
                    + (-0.8 * opens if not pressed or max(pressed) <= 3 else 1.5 * opens)
                    + max(0, span - 1) * 1.8 + len(pressed) * 0.35
                    + (1.0 if fingered[1] else 0) + (5 if sounding[-1] != 5 else 0))
            found[frets] = (cost, fingered)
    result, positions = [], []
    for frets, (cost, (fingers, barre)) in sorted(found.items(), key=lambda kv: kv[1][0]):
        position = min((f for f in frets if f), default=0)
        if position in positions:
            continue
        positions.append(position)
        result.append({"frets": list(frets), "fingers": fingers, "barre": barre})
        if len(result) == limit:
            break
    return tuple(result)
