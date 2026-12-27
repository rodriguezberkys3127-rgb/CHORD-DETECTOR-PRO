"""Teoría musical básica: nombres, plantillas de acordes."""
import re

SHARPS = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
FLATS = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]

# sufijo -> intervalos en semitonos desde la fundamental
QUALITIES = {
    "": (0, 4, 7), "m": (0, 3, 7), "7": (0, 4, 7, 10), "maj7": (0, 4, 7, 11),
    "m7": (0, 3, 7, 10), "dim": (0, 3, 6), "aug": (0, 4, 8), "sus2": (0, 2, 7),
    "sus4": (0, 5, 7), "dim7": (0, 3, 6, 9), "m7b5": (0, 3, 6, 10),
}
_PC = {name: i for names in (SHARPS, FLATS) for i, name in enumerate(names)}


def uses_flats(tonic: int, mode: str) -> bool:
    major = tonic if mode == "major" else (tonic + 3) % 12
    return major in (5, 10, 3, 8, 1)


def note_name(pc: int, flats: bool = False) -> str:
    return (FLATS if flats else SHARPS)[pc % 12]


def chord_name(root, quality="", bass=None, flats=False) -> str:
    if root is None:
        return "N.C."
    name = note_name(root, flats) + quality
    if bass is not None and bass % 12 != root % 12:
        name += "/" + note_name(bass, flats)
    return name


def chord_pcs(root, quality) -> list:
    return [] if root is None else [(root + i) % 12 for i in QUALITIES[quality]]


def parse_chord(text: str):
    """'F#m7/A' -> (6, 'm7', 9). 'N.C.' -> (None, '', None). ValueError si no es válido."""
    text = text.strip().replace("♯", "#").replace("♭", "b")
    if text.upper() in ("N", "NC", "N.C.", ""):
        return None, "", None
    match = re.fullmatch(r"([A-Ga-g][#b]?)([^/]*)(?:/([A-Ga-g][#b]?))?", text)
    if not match:
        raise ValueError(f"Acorde no válido: {text}")
    root, quality, bass = match.groups()
    cap = lambda s: s[0].upper() + s[1:]
    if quality not in QUALITIES or cap(root) not in _PC or (bass and cap(bass) not in _PC):
        raise ValueError(f"Acorde no admitido: {text}")
    return _PC[cap(root)], quality, _PC[cap(bass)] if bass else None
