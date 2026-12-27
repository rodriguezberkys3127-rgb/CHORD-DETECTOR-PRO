"""Orquestación del análisis completo de un archivo."""
import datetime
from pathlib import Path

from . import audio, detector, insights, key as keymod, tempo
from .errors import Cancelled


def analyze_file(path, sensitivity=50, progress=lambda p: None, cancel=None):
    def check():
        if cancel and cancel():
            raise Cancelled()

    y = audio.load(path)
    check()
    progress(0.05)
    duration = round(len(y) / audio.SR, 3)
    chroma, bass, rms, tuning = detector.chromagrams(y, progress, cancel)
    segments = detector.detect(chroma, bass, rms, duration, sensitivity)
    check()
    progress(0.92)
    bpm, bpm_conf, beats = tempo.analyze(y)
    check()
    key = keymod.estimate(chroma.sum(0), segments)
    meter_name, meter_conf = tempo.meter(beats, segments)
    result = {
        "title": Path(path).stem,
        "audio_path": str(Path(path).resolve()),
        "analyzed_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "duration": duration,
        "sensitivity": sensitivity,
        "tuning_cents": round(tuning * 100),
        "bpm": bpm, "bpm_confidence": bpm_conf, "beats": beats,
        "meter": meter_name, "meter_confidence": meter_conf,
        "key": key,
        "segments": segments,
        "peaks": audio.peaks(y),
        "peaks_per_second": audio.SR / max(1, audio.SR // 100),
    }
    result["insights"] = insights.summarize(segments, key, bpm, beats, duration, meter_name)
    progress(1.0)
    return result


def recompute(result):
    """Actualiza nombres, tonalidad y análisis tras correcciones manuales."""
    segments = result["segments"]
    key = keymod.estimate([0] * 12, segments)
    if key and not any(s.get("manual") for s in segments):
        key = result.get("key") or key
    result["key"] = key
    result["insights"] = insights.summarize(
        segments, key, result.get("bpm"), result.get("beats", []), result["duration"], result.get("meter"))
    return result
