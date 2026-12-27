"""Exportación a TXT, CSV, JSON, MIDI, MusicXML y PDF."""
import csv
import io
import json
import os
import struct
from pathlib import Path
from xml.sax.saxutils import escape

from . import APP_NAME, AUTHOR, __version__
from .errors import AppError
from .insights import fmt
from .theory import chord_pcs, note_name, uses_flats

FORMATS = ("txt", "csv", "json", "mid", "musicxml", "pdf")
TPQ = 480


def _clock(t):
    minutes, secs = divmod(t, 60)
    return f"{int(minutes):02d}:{secs:05.2f}"


def _facts(doc):
    key = doc.get("key") or {}
    return [
        ("Canción", doc["title"]),
        ("Tonalidad", key.get("name", "No determinada")),
        ("Escala", key.get("scale", "No determinada")),
        ("BPM (estimado)", doc.get("bpm") or "No determinado"),
        ("Compás (estimado)", doc.get("meter") or "No determinado"),
        ("Duración", fmt(doc["duration"])),
        ("Fecha del análisis", doc["analyzed_at"].replace("T", " ")),
        ("Confianza de acordes", f"{doc['insights']['confidence']:.0%}"),
    ]


def _progression_text(doc):
    return [f"{' - '.join(p['chords'])}  ({p['count']} veces, en {', '.join(fmt(t) for t in p['times'])})"
            for p in doc["insights"]["progressions"]] or ["No se encontraron progresiones repetidas."]


def to_txt(doc):
    lines = [f"{APP_NAME} by {AUTHOR}", ""]
    lines += [f"{k}: {v}" for k, v in _facts(doc)]
    lines += ["", "PROGRESIONES"] + _progression_text(doc) + ["", "ACORDES"]
    lines += [f"{i:3d}. {s['name']:8s} {_clock(s['start'])} - {_clock(s['end'])}"
              + ("  (corregido)" if s.get("manual") else "")
              for i, s in enumerate(doc["segments"], 1)]
    return ("\n".join(lines) + "\n").encode("utf-8-sig")


def to_csv(doc):
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["n", "acorde", "inicio_s", "fin_s", "duracion_s", "confianza", "manual"])
    for i, s in enumerate(doc["segments"], 1):
        writer.writerow([i, s["name"], f"{s['start']:.3f}", f"{s['end']:.3f}",
                         f"{s['end'] - s['start']:.3f}", "" if s.get("manual") else s["confidence"],
                         "si" if s.get("manual") else "no"])
    return out.getvalue().encode("utf-8-sig")


def to_json(doc):
    data = {k: v for k, v in doc.items() if k not in ("peaks", "peaks_per_second", "audio_path")}
    data["generator"] = f"{APP_NAME} {__version__}"
    return json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")


def _midi_notes(seg):
    """(notas del acorde, nota de bajo) en números MIDI."""
    pcs = chord_pcs(seg["root"], seg["quality"])
    low = seg["root"] if seg["bass"] is None else seg["bass"]
    chord = [60 + seg["root"]]
    for pc in pcs[1:]:
        chord.append(chord[0] + (pc - seg["root"]) % 12)
    return chord, 36 + low


def _varlen(value):
    out = [value & 0x7F]
    while value > 0x7F:
        value >>= 7
        out.append(0x80 | (value & 0x7F))
    return bytes(reversed(out))


def _track(events):
    events.sort(key=lambda e: (e[0], e[1]))
    data, now = b"", 0
    for tick, _, payload in events:
        data += _varlen(tick - now) + payload
        now = tick
    data += b"\x00\xff\x2f\x00"
    return b"MTrk" + struct.pack(">I", len(data)) + data


def _meta(kind, payload):
    return bytes([0xFF, kind]) + _varlen(len(payload)) + payload


def to_midi(doc):
    bpm = doc.get("bpm") or 120.0
    tick = lambda t: int(round(t * bpm / 60 * TPQ))
    beats = 3 if doc.get("meter") == "3/4" else 4
    conductor = [(0, 0, _meta(0x51, round(60_000_000 / bpm).to_bytes(3, "big"))),
                 (0, 0, _meta(0x58, bytes([beats, 2, 24, 8])))]
    chords, bass = [(0, 0, b"\xc0\x00")], [(0, 0, b"\xc1\x20")]
    for seg in doc["segments"]:
        if seg["root"] is None:
            continue
        a, b = tick(seg["start"]), tick(seg["end"])
        if b <= a:
            continue
        conductor.append((a, 1, _meta(0x06, seg["name"].encode("ascii", "replace"))))
        notes, low = _midi_notes(seg)
        for note in notes:
            chords += [(a, 2, bytes([0x90, note, 76])), (b, 1, bytes([0x80, note, 0]))]
        bass += [(a, 2, bytes([0x91, low, 70])), (b, 1, bytes([0x81, low, 0]))]
    tracks = [_track(conductor), _track(chords), _track(bass)]
    return b"MThd" + struct.pack(">IHHH", 6, 1, len(tracks), TPQ) + b"".join(tracks)


KINDS = {"": "major", "m": "minor", "7": "dominant", "maj7": "major-seventh", "m7": "minor-seventh",
         "dim": "diminished", "aug": "augmented", "sus2": "suspended-second",
         "sus4": "suspended-fourth", "dim7": "diminished-seventh", "m7b5": "half-diminished"}
# duración en semicorcheas -> (figura, puntillo)
VALUES = [(16, "whole", False), (12, "half", True), (8, "half", False), (6, "quarter", True),
          (4, "quarter", False), (3, "eighth", True), (2, "eighth", False), (1, "16th", False)]


def _spell(pc, flats):
    name = note_name(pc, flats)
    return name[0], {"#": 1, "b": -1}.get(name[1:], 0)


def to_musicxml(doc):
    bpm = doc.get("bpm") or 120.0
    beats = 3 if doc.get("meter") == "3/4" else 4
    key = doc.get("key")
    flats = bool(key) and uses_flats(key["tonic"], key["mode"])
    fifths = 0
    if key:
        major = key["tonic"] if key["mode"] == "major" else (key["tonic"] + 3) % 12
        fifths = (major * 7) % 12
        if fifths > 6 or (flats and fifths == 6):
            fifths -= 12
    unit = 60 / bpm / 4                       # una semicorchea en segundos
    timeline, now = [], 0
    for seg in doc["segments"]:
        end = int(round(seg["end"] / unit))
        if end > now:
            timeline.append((now, end, seg))
            now = end
    bar = beats * 4
    total = max(1, -(-now // bar)) * bar
    if now < total:
        timeline.append((now, total, {"root": None}))

    measures = [[] for _ in range(total // bar)]
    for start, end, seg in timeline:
        pos = start
        while pos < end:
            stop = min(end, (pos // bar + 1) * bar)
            length = next(v for v in VALUES if v[0] <= stop - pos)
            measures[pos // bar].append((pos, length, seg, pos == start, pos + length[0] == end))
            pos += length[0]

    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<score-partwise version="3.1">',
           f'<work><work-title>{escape(_xml_safe(doc["title"]))}</work-title></work>',
           f'<identification><encoding><software>{APP_NAME} {__version__}</software></encoding></identification>',
           '<part-list><score-part id="P1"><part-name>Acordes</part-name></score-part></part-list>',
           '<part id="P1">']
    for number, items in enumerate(measures, 1):
        out.append(f'<measure number="{number}">')
        if number == 1:
            mode = f"<mode>{key['mode']}</mode>" if key else ""
            out.append(f"<attributes><divisions>4</divisions><key><fifths>{fifths}</fifths>{mode}</key>"
                       f"<time><beats>{beats}</beats><beat-type>4</beat-type></time>"
                       "<clef><sign>G</sign><line>2</line></clef></attributes>")
            out.append('<direction placement="above"><direction-type><metronome><beat-unit>quarter</beat-unit>'
                       f'<per-minute>{bpm}</per-minute></metronome></direction-type><sound tempo="{bpm}"/></direction>')
        for _, (dur, figure, dot), seg, first, last in items:
            dot_xml = "<dot/>" if dot else ""
            if seg["root"] is None:
                out.append(f"<note><rest/><duration>{dur}</duration><type>{figure}</type>{dot_xml}</note>")
                continue
            if first:
                step, alter = _spell(seg["root"], flats)
                harmony = f"<harmony><root><root-step>{step}</root-step>"
                harmony += f"<root-alter>{alter}</root-alter>" if alter else ""
                harmony += f"</root><kind>{KINDS[seg['quality']]}</kind>"
                if seg["bass"] is not None:
                    step, alter = _spell(seg["bass"], flats)
                    harmony += f"<bass><bass-step>{step}</bass-step>"
                    harmony += (f"<bass-alter>{alter}</bass-alter>" if alter else "") + "</bass>"
                out.append(harmony + "</harmony>")
            ties = ([] if first else ["stop"]) + ([] if last else ["start"])
            for i, midi in enumerate(_midi_notes(seg)[0]):
                step, alter = _spell(midi % 12, flats)
                note = "<note>" + ("<chord/>" if i else "") + f"<pitch><step>{step}</step>"
                note += f"<alter>{alter}</alter>" if alter else ""
                note += f"<octave>{midi // 12 - 1}</octave></pitch><duration>{dur}</duration>"
                note += "".join(f'<tie type="{t}"/>' for t in ties) + f"<type>{figure}</type>{dot_xml}"
                if ties:
                    note += "<notations>" + "".join(f'<tied type="{t}"/>' for t in ties) + "</notations>"
                out.append(note + "</note>")
        out.append("</measure>")
    out.append("</part></score-partwise>")
    return "\n".join(out).encode("utf-8")


def _xml_safe(text):
    return "".join(c for c in text if c in "\t\n" or " " <= c <= "\ud7ff" or "\ue000" <= c <= "\ufffd")


def to_pdf(doc):
    try:
        from reportlab.lib import colors
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    except ImportError:
        raise AppError("Para exportar PDF instale reportlab (está en requirements.txt).")
    out = io.BytesIO()
    styles = getSampleStyleSheet()
    grid = TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.grey), ("FONTSIZE", (0, 0), (-1, -1), 9)])
    head = TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.black),
                       ("TEXTCOLOR", (0, 0), (-1, 0), colors.white)])
    para = lambda t, s="Normal": Paragraph(escape(_xml_safe(str(t))), styles[s])
    story = [para(APP_NAME, "Title"), para(f"by {AUTHOR}", "Italic"), Spacer(1, 12)]
    table = Table([[k, para(v)] for k, v in _facts(doc)], colWidths=[140, 330])
    table.setStyle(grid)
    story += [table, para("Progresiones", "Heading2")] + [para(t) for t in _progression_text(doc)]
    story.append(para("Acordes", "Heading2"))
    rows = [["N.º", "Acorde", "Inicio", "Fin", "Origen"]]
    rows += [[i, s["name"], _clock(s["start"]), _clock(s["end"]), "Manual" if s.get("manual") else "Detectado"]
             for i, s in enumerate(doc["segments"], 1)]
    chords = Table(rows, colWidths=[40, 90, 90, 90, 80], repeatRows=1)
    chords.setStyle(grid)
    chords.setStyle(head)
    story += [chords, Spacer(1, 12),
              para("Los acordes, la tonalidad, el tempo y el compás son estimaciones automáticas.", "Italic")]
    SimpleDocTemplate(out, title=_xml_safe(doc["title"]), author=AUTHOR).build(story)
    return out.getvalue()


BUILDERS = {"txt": to_txt, "csv": to_csv, "json": to_json, "mid": to_midi,
            "musicxml": to_musicxml, "pdf": to_pdf}


def export(doc, fmt_name, target):
    if fmt_name not in BUILDERS:
        raise AppError("Formato de exportación no admitido.")
    data = BUILDERS[fmt_name](doc)
    target = Path(target)
    tmp = target.with_name(target.name + ".tmp")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, target)
    except OSError as exc:
        raise AppError(f"No se pudo escribir el archivo: {exc.strerror or exc}")
    return target
