import shutil
import subprocess

import pytest

from chordpro import analysis, audio, guitar, tempo
from chordpro.errors import AudioError, Cancelled
from chordpro.theory import QUALITIES, chord_pcs, parse_chord
from synth import song

PROGRESSION = "C G Am F C G F C".split()


def analyze(tmp_path, chords, name="a.wav", **kw):
    path = tmp_path / name
    audio.write_wav(path, song(chords, **kw))
    return analysis.analyze_file(path)


def names(result):
    return [s["name"] for s in result["segments"]]


def test_progression_key_tempo_times(tmp_path):
    r = analyze(tmp_path, PROGRESSION, bpm=98)
    assert names(r) == PROGRESSION
    assert r["key"]["name"] == "C Mayor"
    assert abs(r["bpm"] - 98) < 1
    assert r["meter"] == "4/4"
    beat = 4 * 60 / 98
    for i, seg in enumerate(r["segments"]):
        assert abs(seg["start"] - i * beat) < 0.2


@pytest.mark.parametrize("chord", [r + q for r in ("C", "F#") for q in QUALITIES if q not in ("7", "maj7", "m7")]
                         + ["C7", "Cmaj7", "Cm7", "F#7", "F#maj7", "F#m7", "C/E", "G/B", "Am/C"])
def test_chord_quality(tmp_path, chord):
    r = analyze(tmp_path, [chord], drums=False)
    seg = max(r["segments"], key=lambda s: s["end"] - s["start"])
    assert (seg["root"], seg["quality"], seg["bass"]) == parse_chord(chord)


@pytest.mark.parametrize("kw", [dict(detune=0.3), dict(noise=0.05)])
def test_detuned_and_noisy(tmp_path, kw):
    chords = "C G Am F Dm Em E7 Am".split()
    assert names(analyze(tmp_path, chords, bpm=110, **kw)) == chords


@pytest.mark.parametrize("bpm", [60, 75, 90, 98, 120])
def test_bpm(bpm):
    assert abs(tempo.analyze(song(PROGRESSION, bpm=bpm))[0] - bpm) < 1.5


def test_silence(tmp_path):
    import numpy as np
    audio.write_wav(tmp_path / "s.wav", np.zeros(audio.SR * 5, np.float32))
    r = analysis.analyze_file(tmp_path / "s.wav")
    assert names(r) == ["N.C."] and r["bpm"] is None and r["key"] is None


@pytest.mark.parametrize("ext", ["mp3", "flac", "m4a", "ogg", "aac"])
def test_formats(tmp_path, ext):
    if not shutil.which("ffmpeg"):
        pytest.skip("requiere ffmpeg en el PATH")
    audio.write_wav(tmp_path / "a.wav", song(["C", "G", "Am", "F"]))
    out = tmp_path / f"b.{ext}"
    subprocess.run(["ffmpeg", "-v", "error", "-i", str(tmp_path / "a.wav"), str(out)], check=True)
    assert names(analysis.analyze_file(out)) == ["C", "G", "Am", "F"]


def test_bad_files(tmp_path):
    (tmp_path / "x.mp3").write_bytes(b"esto no es audio")
    (tmp_path / "x.doc").write_bytes(b"x")
    for name in ("x.mp3", "x.doc", "no.wav"):
        with pytest.raises(AudioError):
            audio.load(tmp_path / name)


def test_cancel(tmp_path):
    audio.write_wav(tmp_path / "a.wav", song(["C"]))
    with pytest.raises(Cancelled):
        analysis.analyze_file(tmp_path / "a.wav", cancel=lambda: True)


@pytest.mark.parametrize("quality", QUALITIES)
def test_guitar_voicings_are_valid(quality):
    for root in range(12):
        shapes = guitar.voicings(root, quality)
        assert shapes
        for shape in shapes:
            notes = [guitar.TUNING[s] + f for s, f in enumerate(shape["frets"]) if f is not None]
            pcs = {n % 12 for n in notes}
            assert pcs <= set(chord_pcs(root, quality)) and notes[0] % 12 == root
            assert len(set(chord_pcs(root, quality)) - pcs) <= 1
            assert max(shape["fingers"]) <= 4
            pressed = [f for f in shape["frets"] if f]
            assert max(pressed, default=0) - min(pressed, default=0) <= 3
