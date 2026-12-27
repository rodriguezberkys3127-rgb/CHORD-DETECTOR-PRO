import csv
import http.client
import io
import json
import struct
import threading
import xml.etree.ElementTree as ET

import pytest

from chordpro import analysis, audio, export, project
from chordpro.errors import ProjectError
from chordpro.server import State, make_server
from synth import song


@pytest.fixture(scope="module")
def doc(tmp_path_factory):
    path = tmp_path_factory.mktemp("d") / "Canción & (prueba).wav"
    audio.write_wav(path, song("C G/B Am F F#m7 Bb C C".split(), bpm=98))
    return analysis.analyze_file(path)


def test_text_formats(doc):
    assert "Tonalidad:" in export.to_txt(doc).decode("utf-8-sig")
    rows = list(csv.DictReader(io.StringIO(export.to_csv(doc).decode("utf-8-sig"))))
    assert [r["acorde"] for r in rows] == [s["name"] for s in doc["segments"]]
    data = json.loads(export.to_json(doc))
    assert data["bpm"] == doc["bpm"] and "audio_path" not in data
    assert export.to_pdf(doc).startswith(b"%PDF")


def read_midi(data):
    """Lector mínimo: comprueba estructura y devuelve (pista, segundos, estado, nota)."""
    assert data[:4] == b"MThd"
    _, _, ntracks, tpq = struct.unpack(">IHHH", data[4:14])
    pos, events, tempo = 14, [], None
    for track in range(ntracks):
        assert data[pos:pos + 4] == b"MTrk"
        end = pos + 8 + struct.unpack(">I", data[pos + 4:pos + 8])[0]
        pos += 8
        tick = 0

        def varlen():
            nonlocal pos
            value = 0
            while True:
                byte = data[pos]
                pos += 1
                value = value << 7 | byte & 0x7F
                if byte < 0x80:
                    return value

        while pos < end:
            tick += varlen()
            status = data[pos]
            pos += 1
            if status == 0xFF:
                kind = data[pos]
                pos += 1
                size = varlen()
                if kind == 0x51:
                    tempo = int.from_bytes(data[pos:pos + size], "big")
                pos += size
            else:
                size = 1 if status & 0xF0 == 0xC0 else 2
                if size == 2:
                    events.append((track, tick * tempo / tpq / 1e6, status & 0xF0, data[pos]))
                pos += size
        assert pos == end
    assert pos == len(data)
    return events


def test_midi(doc):
    events = read_midi(export.to_midi(doc))
    on = [e for e in events if e[2] == 0x90]
    off = [e for e in events if e[2] == 0x80]
    assert len(on) == len(off) > 20
    assert abs(max(e[1] for e in off) - doc["segments"][-1]["end"]) < 0.01


def test_musicxml(doc):
    root = ET.fromstring(export.to_musicxml(doc))
    assert root.tag == "score-partwise"
    assert root.findtext("work/work-title") == doc["title"]
    for measure in root.iter("measure"):
        length = sum(int(n.findtext("duration")) for n in measure.findall("note") if n.find("chord") is None)
        assert length == 16
    assert len(root.findall(".//harmony")) >= 7


def test_project_round_trip(doc, tmp_path):
    doc["segments"][0].update(root=2, manual=True)
    project.save(doc, tmp_path / "p.cdproj", position=3.5, prefs={"volume": 0.4})
    loaded, position, prefs = project.load(tmp_path / "p.cdproj")
    assert position == 3.5 and prefs == {"volume": 0.4}
    assert loaded["segments"][0]["root"] == 2 and loaded["segments"][0]["manual"]
    assert loaded["bpm"] == doc["bpm"] and loaded["peaks"]


@pytest.mark.parametrize("content", ["", "[]", "{}", '{"format":"otro"}', "no es json"])
def test_invalid_project(tmp_path, content):
    (tmp_path / "p.cdproj").write_text(content)
    with pytest.raises(ProjectError):
        project.load(tmp_path / "p.cdproj")


def test_missing_audio(doc, tmp_path):
    project.save({**doc, "audio_path": str(tmp_path / "no.wav")}, tmp_path / "p.cdproj")
    with pytest.raises(ProjectError, match="AUDIO_MISSING"):
        project.load(tmp_path / "p.cdproj")


def test_server_security(tmp_path):
    state = State()
    server = make_server(state)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_port

    def get(path, headers):
        con = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        con.request("GET", path, headers=headers)
        status = con.getresponse().status
        con.close()
        return status

    try:
        ok = {"X-Token": state.token}
        assert get("/api/config", ok) == 200
        assert get("/api/config", {}) == 403
        assert get("/api/browse", {**ok, "Host": "evil.example"}) == 403
        assert get("/../chordpro/server.py", {}) == 404
        assert get("/", {}) == 200
    finally:
        server.shutdown()
        state.close()
