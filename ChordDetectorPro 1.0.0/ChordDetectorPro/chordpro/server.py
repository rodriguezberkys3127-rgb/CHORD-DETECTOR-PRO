"""Servidor local (solo 127.0.0.1) que une la interfaz con el motor."""
import json
import logging
import mimetypes
import os
import secrets
import shutil
import sys
import tempfile
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import analysis, audio, config, detector, export, guitar, key, project, theory
from .errors import AppError, Cancelled

WEB = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / "web"
MAX_UPLOAD = 1024 ** 3


class State:
    def __init__(self):
        self.token = secrets.token_urlsafe(24)
        self.tmp = Path(tempfile.mkdtemp(prefix="chordpro-")).resolve()
        self.docs, self.jobs = {}, {}
        self.lock = threading.Lock()
        self.last_seen = time.time()

    def register(self, doc):
        """Guarda el documento abierto y prepara su copia reproducible."""
        doc_id = uuid.uuid4().hex
        audio.to_playback_wav(doc["audio_path"], self.tmp / f"{doc_id}.wav")
        with self.lock:
            for old in list(self.docs):          # solo un documento en memoria y disco
                del self.docs[old]
                try:
                    (self.tmp / f"{old}.wav").unlink(missing_ok=True)
                except OSError:      # Windows: aún en uso; se borra al cerrar
                    pass
            self.docs[doc_id] = doc
        return doc_id

    def doc(self, doc_id):
        try:
            return self.docs[doc_id]
        except (KeyError, TypeError):
            raise AppError("No hay ningún análisis abierto.")

    def start_analysis(self, path, sensitivity):
        for job in self.jobs.values():
            job["cancel"] = True
        job = {"state": "running", "progress": 0.0, "cancel": False}
        job_id = uuid.uuid4().hex
        self.jobs[job_id] = job

        def work():
            try:
                def progress(p):
                    job["progress"] = round(float(p) * 0.97, 3)
                doc = analysis.analyze_file(path, sensitivity, progress, lambda: job["cancel"])
                doc_id = self.register(doc)
                job.update(state="done", progress=1.0, doc_id=doc_id)
            except Cancelled:
                job.update(state="cancelled")
            except AppError as exc:
                job.update(state="error", error=str(exc))
            except MemoryError:
                job.update(state="error", error="No hay memoria suficiente para este archivo.")
            except Exception:
                logging.exception("Fallo de análisis")
                job.update(state="error", error="Error inesperado al analizar. Revise app.log.")

        threading.Thread(target=work, daemon=True).start()
        return job_id

    def close(self):
        for job in self.jobs.values():
            job["cancel"] = True
        shutil.rmtree(self.tmp, ignore_errors=True)


def public(doc_id, doc):
    return {**doc, "id": doc_id}


def browse(directory, kind):
    exts = {"audio": audio.EXTENSIONS, "project": (".cdproj",)}.get(kind, ())
    start = Path(directory or config.load()["last_dir"] or Path.home())
    if not start.is_dir():
        start = Path.home()
    folders, files = [], []
    try:
        for entry in os.scandir(start):
            if entry.name.startswith("."):
                continue
            try:
                if entry.is_dir():
                    folders.append(entry.name)
                elif Path(entry.name).suffix.lower() in exts:
                    files.append(entry.name)
            except OSError:
                pass
    except OSError:
        raise AppError("No se puede abrir esa carpeta.")
    drives = []
    if sys.platform == "win32":
        drives = [f"{c}:\\" for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if os.path.exists(f"{c}:\\")]
    start = start.resolve()
    return {"dir": str(start), "parent": str(start.parent), "sep": os.sep, "drives": drives,
            "folders": sorted(folders, key=str.lower), "files": sorted(files, key=str.lower)}


def _remember_dir(path):
    cfg = config.load()
    cfg["last_dir"] = str(Path(path).parent)
    config.save(cfg)


def _target(body, suffix):
    target = Path(str(body.get("path", "")))
    if not target.is_absolute() or not target.parent.is_dir():
        raise AppError("Elija una carpeta válida.")
    if target.suffix.lower() != suffix:
        target = target.with_name(target.name + suffix)
    if target.exists() and not body.get("overwrite"):
        return target, True
    return target, False


def api(state, route, body, query):
    if route == "config":
        cfg = config.load()
        for name in ("window", "sensitivity", "volume"):
            if name in body and isinstance(body[name], type(cfg[name])):
                cfg[name] = body[name]
        if body:
            config.save(cfg)
        return cfg
    if route == "ping":
        return {}
    if route == "browse":
        return browse(query.get("dir"), query.get("kind"))
    if route == "analyze":
        path = str(body.get("path", ""))
        if not Path(path).is_file():
            raise AppError("No existe el archivo seleccionado.")
        if not path.startswith(str(state.tmp)):
            _remember_dir(path)
        return {"job": state.start_analysis(path, int(body.get("sensitivity", 50)))}
    if route == "job":
        job = state.jobs.get(query.get("id"))
        if not job:
            raise AppError("Análisis desconocido.")
        out = {k: v for k, v in job.items() if k != "cancel"}
        if job["state"] == "done":
            out["doc"] = public(job["doc_id"], state.doc(job["doc_id"]))
        return out
    if route == "cancel":
        if body.get("job") in state.jobs:
            state.jobs[body["job"]]["cancel"] = True
        return {}
    if route == "recompute":
        doc = state.doc(body.get("id"))
        doc["segments"] = project.clean_segments(body.get("segments", []), doc["duration"])
        if body.get("bpm"):
            doc["bpm"] = round(min(300, max(20, float(body["bpm"]))), 1)
        return public(body["id"], analysis.recompute(doc))
    if route == "voicings":
        try:
            root, quality, bass = theory.parse_chord(query.get("chord", ""))
        except ValueError as exc:
            raise AppError(str(exc))
        tones = theory.chord_pcs(root, quality)
        return {"root": root, "quality": quality, "bass": bass, "pcs": tones,
                "voicings": guitar.voicings(root, quality, bass) if root is not None else []}
    if route == "export":
        doc = state.doc(body.get("id"))
        fmt = body.get("format")
        if fmt not in export.FORMATS:
            raise AppError("Formato de exportación no admitido.")
        target, exists = _target(body, "." + fmt)
        if exists:
            return {"exists": True, "path": str(target)}
        export.export(doc, fmt, target)
        _remember_dir(target)
        return {"path": str(target)}
    if route == "save":
        doc = state.doc(body.get("id"))
        if doc["audio_path"].startswith(str(state.tmp)):
            raise AppError("El audio se arrastró a la ventana y es temporal. "
                           "Ábralo con «Cargar» para poder guardar el proyecto.")
        target, exists = _target(body, ".cdproj")
        if exists:
            return {"exists": True, "path": str(target)}
        project.save(doc, target, float(body.get("position", 0)), body.get("prefs"))
        _remember_dir(target)
        return {"path": str(target)}
    if route == "load":
        try:
            doc, position, prefs = project.load(str(body.get("path", "")), body.get("audio"))
        except AppError as exc:
            if str(exc) == "AUDIO_MISSING":
                return {"audio_missing": True}
            raise
        _remember_dir(body["path"])
        return {"doc": public(state.register(doc), doc), "position": position, "prefs": prefs}
    raise AppError("Operación desconocida.")


def make_server(state, port=0):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        def _send(self, status, data, ctype, extra=()):
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            for k, v in extra:
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def _json(self, payload, status=200):
            self._send(status, json.dumps(payload).encode(), "application/json")

        def _handle(self):
            url = urlparse(self.path)
            query = {k: v[0] for k, v in parse_qs(url.query).items()}
            # Host estricto: impide que una web externa alcance el servidor
            if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
                self.close_connection = True
                return self._json({"error": "host"}, 403)
            state.last_seen = time.time()
            token = self.headers.get("X-Token") or query.get("t") or ""
            private = url.path.startswith(("/api/", "/audio/"))
            if private and not secrets.compare_digest(token.encode(), state.token.encode()):
                self.close_connection = True
                return self._json({"error": "token"}, 403)
            if url.path.startswith("/audio/"):
                return self._audio(url.path[7:])
            if url.path == "/api/upload":
                return self._upload(query)
            if url.path.startswith("/api/"):
                length = int(self.headers.get("Content-Length") or 0)
                if length > 20_000_000:
                    self.close_connection = True
                    return self._json({"error": "Petición demasiado grande."}, 413)
                body = json.loads(self.rfile.read(length) or b"{}")
                return self._json(api(state, url.path[5:], body, query))
            name = url.path.lstrip("/") or "index.html"
            file = WEB / name
            if "/" in name or "\\" in name or not file.is_file():
                return self._send(404, b"", "text/plain")
            ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
            if name.endswith(".js"):
                ctype = "text/javascript"
            self._send(200, file.read_bytes(), ctype)

        def _audio(self, doc_id):
            state.doc(doc_id)
            file = state.tmp / f"{doc_id}.wav"
            size = file.stat().st_size
            start, end, status = 0, size - 1, 200
            rng = self.headers.get("Range", "")
            if rng.startswith("bytes="):
                a, _, b = rng[6:].partition("-")
                if a:
                    start, end = int(a), min(int(b), size - 1) if b else size - 1
                elif b:
                    start = max(0, size - int(b))
                status = 206
            if start > end:
                return self._send(416, b"", "text/plain", [("Content-Range", f"bytes */{size}")])
            self.send_response(status)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(end - start + 1))
            if status == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            with open(file, "rb") as src:
                src.seek(start)
                left = end - start + 1
                while left > 0:
                    chunk = src.read(min(left, 1 << 16))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)

        def _upload(self, query):
            length = int(self.headers.get("Content-Length") or 0)
            suffix = Path(query.get("name", "")).suffix.lower()
            if suffix not in audio.EXTENSIONS or not 0 < length <= MAX_UPLOAD:
                self.close_connection = True
                return self._json({"error": "Archivo no compatible o demasiado grande."}, 400)
            stem = "".join(c for c in Path(query["name"]).stem if c.isalnum() or c in " -_")[:80]
            folder = state.tmp / "uploads"
            shutil.rmtree(folder, ignore_errors=True)
            folder.mkdir(exist_ok=True)
            target = folder / ((stem or "audio") + suffix)
            with open(target, "wb") as out:
                while length > 0:
                    chunk = self.rfile.read(min(length, 1 << 20))
                    if not chunk:
                        break
                    out.write(chunk)
                    length -= len(chunk)
            self._json({"path": str(target)})

        def _safe(self):
            try:
                self._handle()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                self.close_connection = True
            except AppError as exc:
                self._json({"error": str(exc)}, 400)
            except Exception:
                logging.exception("Error del servidor")
                self.close_connection = True
                self._json({"error": "Error interno. Revise app.log."}, 500)

        do_GET = do_POST = _safe

    class Server(ThreadingHTTPServer):
        def handle_error(self, request, client_address):
            logging.debug("Conexión cerrada por la ventana", exc_info=True)

    server = Server(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    return server
