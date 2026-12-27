"""Proyectos .cdproj (JSON versionado). Ver docs en README."""
import json
import math
import os
from pathlib import Path

from . import analysis, audio
from .errors import ProjectError
from .theory import QUALITIES

FORMAT = "chorddetectorpro-project"
VERSION = 1


def clean_segments(segments, duration):
    """Valida y ordena segmentos venidos de la interfaz o de un archivo."""
    out, last = [], 0.0
    try:
        for s in sorted(segments, key=lambda s: s["start"]):
            start, end = max(last, float(s["start"])), min(duration, float(s["end"]))
            if not (math.isfinite(start) and math.isfinite(end)) or end - start < 0.01:
                continue
            root, bass, quality = s["root"], s["bass"], s["quality"]
            if quality not in QUALITIES:
                raise ValueError
            for pc in (root, bass):
                if pc is not None and (type(pc) is not int or not 0 <= pc < 12):
                    raise ValueError
            out.append({"start": round(start, 3), "end": round(end, 3), "root": root,
                        "quality": quality if root is not None else "",
                        "bass": bass if root is not None else None,
                        "confidence": float(s.get("confidence", 0)), "manual": bool(s.get("manual"))})
            last = end
    except (KeyError, TypeError, ValueError):
        raise ProjectError("Los datos de acordes no son válidos.")
    return out


def save(doc, target, position=0.0, prefs=None):
    target = Path(target)
    stored = {k: v for k, v in doc.items() if k not in ("peaks", "peaks_per_second", "audio_path")}
    try:
        relative = os.path.relpath(doc["audio_path"], target.parent)
    except ValueError:          # otra unidad de disco en Windows
        relative = None
    data = {"format": FORMAT, "version": VERSION,
            "audio": {"path": doc["audio_path"], "relative": relative},
            "analysis": stored, "position": position, "prefs": prefs or {}}
    tmp = target.with_name(target.name + ".tmp")
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), "utf-8")
        os.replace(tmp, target)
    except OSError as exc:
        raise ProjectError(f"No se pudo guardar el proyecto: {exc.strerror or exc}")


def load(source, audio_override=None):
    """(doc, posición, preferencias). ProjectError 'AUDIO_MISSING' si falta el audio."""
    source = Path(source)
    try:
        data = json.loads(source.read_text("utf-8"))
        if data["format"] != FORMAT:
            raise ValueError
        if data["version"] > VERSION:
            raise ProjectError("El proyecto es de una versión más nueva del programa.")
        doc = dict(data["analysis"])
        refs = data["audio"]
        duration = float(doc["duration"])
        doc["segments"] = clean_segments(doc["segments"], duration)
        candidates = [audio_override] if audio_override else [
            source.parent / refs["relative"] if refs.get("relative") else None, refs["path"]]
        position = float(data.get("position", 0))
        prefs = dict(data.get("prefs", {}))
        found = next((Path(c) for c in candidates if c and Path(c).is_file()), None)
        if not found:
            raise ProjectError("AUDIO_MISSING")
        samples = audio.load(found)
        if abs(len(samples) / audio.SR - duration) > 0.5:
            raise ProjectError("El audio elegido no coincide en duración con el del proyecto.")
        doc["audio_path"] = str(found.resolve())
        doc["peaks"] = audio.peaks(samples)
        doc["peaks_per_second"] = audio.SR / max(1, audio.SR // 100)
        analysis.recompute(doc)
    except ProjectError:
        raise
    except (OSError, ValueError, KeyError, TypeError):
        raise ProjectError("El archivo no es un proyecto válido de Chord Detector Pro.")
    return doc, min(max(position, 0), duration), prefs
