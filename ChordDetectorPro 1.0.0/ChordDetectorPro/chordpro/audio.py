"""Decodificación de audio mediante FFmpeg (MP3, WAV, FLAC, M4A, OGG, AAC...)."""
import os
import shutil
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

from .errors import AudioError

SR = 22050
MAX_SECONDS = 2 * 60 * 60
EXTENSIONS = (".mp3", ".wav", ".flac", ".m4a", ".ogg", ".aac", ".opus")
_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def find_ffmpeg() -> str:
    exe = "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"
    roots = [Path(getattr(sys, "_MEIPASS", "")), Path(sys.executable).parent,
             Path(__file__).resolve().parent.parent / "vendor"]
    for root in roots:
        if str(root) != "." and (root / exe).is_file():
            return str(root / exe)
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        raise AudioError("No se encontró FFmpeg. Instale las dependencias de requirements.txt.")


def _run(args):
    try:
        return subprocess.run(args, capture_output=True, creationflags=_NO_WINDOW)
    except OSError as exc:
        raise AudioError(f"No se pudo ejecutar FFmpeg: {exc}")


def _check_input(path):
    path = Path(path)
    if not path.is_file():
        raise AudioError(f"No existe el archivo: {path}")
    if path.suffix.lower() not in EXTENSIONS:
        raise AudioError(f"Formato no compatible: {path.suffix or '(sin extensión)'}")
    return path.resolve()


def load(path) -> np.ndarray:
    """Devuelve la señal mono float32 a 22050 Hz."""
    path = _check_input(path)
    # Solo protocolo 'file': un archivo manipulado no puede abrir direcciones de red.
    proc = _run([find_ffmpeg(), "-v", "error", "-nostdin", "-protocol_whitelist", "file",
                 "-i", str(path), "-vn", "-t", str(MAX_SECONDS + 1),
                 "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"])
    if proc.returncode != 0 or len(proc.stdout) < 4:
        raise AudioError("No se pudo leer el audio. El archivo puede estar dañado o no ser de audio.")
    samples = np.frombuffer(proc.stdout, dtype="<f4")
    if len(samples) < SR:
        raise AudioError("El audio dura menos de 1 segundo.")
    if len(samples) > MAX_SECONDS * SR:
        raise AudioError("El audio supera el límite de 2 horas.")
    return np.nan_to_num(samples)


def to_playback_wav(path, target) -> None:
    """Copia WAV PCM16 para que el reproductor acepte cualquier formato."""
    path = _check_input(path)
    proc = _run([find_ffmpeg(), "-v", "error", "-nostdin", "-y", "-protocol_whitelist", "file",
                 "-i", str(path), "-vn", "-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le", str(target)])
    if proc.returncode != 0 or not os.path.exists(target):
        raise AudioError("No se pudo preparar el audio para reproducirlo.")


def peaks(samples: np.ndarray, per_second: int = 100) -> list:
    """Envolvente [min, max] para dibujar la forma de onda."""
    step = max(1, SR // per_second)
    n = len(samples) // step
    blocks = samples[: n * step].reshape(n, step)
    scale = max(float(np.abs(samples).max()), 1e-9)
    return np.round(np.stack([blocks.min(1), blocks.max(1)], 1) / scale, 3).tolist()


def write_wav(path, samples: np.ndarray, sr: int = SR) -> None:
    data = (np.clip(samples, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(sr)
        out.writeframes(data.tobytes())
