"""Prueba de extremo a extremo de la interfaz (requiere playwright y Chrome/Chromium).
Uso: python tests/e2e.py [carpeta_capturas]"""
import os
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
work = Path(tempfile.mkdtemp())
os.environ["CHORDPRO_DATA"] = str(work / "data")

from playwright.sync_api import sync_playwright  # noqa: E402
from synth import song  # noqa: E402
from chordpro import audio, config  # noqa: E402
from chordpro.server import State, make_server  # noqa: E402

shots = Path(sys.argv[1] if len(sys.argv) > 1 else work)
shots.mkdir(parents=True, exist_ok=True)
audio.write_wav(work / "demo.wav", song("C G Am F C G F C".split() * 2, bpm=98))
config.save({**config.load(), "last_dir": str(work)})
state = State()
server = make_server(state)
threading.Thread(target=server.serve_forever, daemon=True).start()
errors = []

with sync_playwright() as p:
    browser = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
    page = browser.new_page(viewport={"width": 900, "height": 550})
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.goto(f"http://127.0.0.1:{server.server_port}/#t={state.token}")
    page.wait_for_timeout(600)
    page.screenshot(path=shots / "1_vacio.png")

    def done():
        page.wait_for_function("document.getElementById('status').textContent.length>0")
        page.wait_for_timeout(300)

    def choose(name, button):
        page.locator("#dlg input[type=text]").fill(str(work / name))
        page.locator("#dlg .actions button", has_text=button).click()
        done()

    # cargar y analizar
    page.click("#btnLoad")
    page.click("text=Archivo de audio")
    page.locator("#dlg .files button", has_text="demo.wav").click()
    page.click("#dlg .actions >> text=Abrir")
    page.wait_for_selector("#timeline .seg", timeout=60000)
    assert page.inner_text("#iKey") == "C Mayor"
    assert abs(float(page.inner_text("#iBpm")) - 98) < 1
    count = page.locator("#timeline .seg").count()
    assert count >= 12, count
    # reproducción sincronizada
    page.click("#timeline .seg >> nth=2")
    page.wait_for_timeout(1200)
    assert page.evaluate("!audio.paused && audio.currentTime > audio.duration*0 + 5"), "no reproduce"
    assert "now" in page.get_attribute("#timeline .seg >> nth=2", "class")
    assert page.inner_text("#notes") == "A – C – E"
    page.screenshot(path=shots / "2_analizado.png")
    page.click("#play")
    assert page.evaluate("audio.paused")
    page.click("#stop")
    assert page.evaluate("audio.currentTime") == 0
    page.click("#fwd")
    assert abs(page.evaluate("audio.currentTime") - 5) < 0.1
    # edición, deshacer, dividir, unir, borrar, agregar
    page.click("#timeline .seg >> nth=1")
    page.click("#play")
    page.click("#edit")
    page.locator("#dlg select").nth(1).select_option("7")
    page.click("#dlg >> text=Aplicar")
    page.wait_for_function("document.querySelectorAll('#timeline .seg b')[1].textContent==='G7'")
    page.click("#undo")
    page.wait_for_function("document.querySelectorAll('#timeline .seg b')[1].textContent==='G'")
    page.evaluate("audio.currentTime = 1")
    page.wait_for_timeout(200)
    page.click("#split")
    page.wait_for_function(f"document.querySelectorAll('#timeline .seg').length==={count + 1}")
    page.click("#merge")
    page.wait_for_function(f"document.querySelectorAll('#timeline .seg').length==={count}")
    page.click("#timeline .seg >> nth=0")
    page.click("#play")
    page.click("#del")
    page.wait_for_function(f"document.querySelectorAll('#timeline .seg').length==={count - 1}")
    box = page.locator("#wave").bounding_box()
    page.mouse.move(box["x"] + 2, box["y"] + 20)
    page.mouse.down()
    page.mouse.move(box["x"] + 30, box["y"] + 20, steps=4)
    page.mouse.up()
    page.click("#add")
    page.locator("#dlg select").nth(0).select_option("D")
    page.click("#dlg >> text=Aplicar")
    page.wait_for_function("document.querySelector('#timeline .seg b').textContent==='D'")
    # controles
    page.click("#bpmDouble")
    page.wait_for_function("Number(document.getElementById('iBpm').textContent) > 190")
    page.click("#bpmHalf")
    page.click("#zoomIn")
    page.click("#vNext")
    assert page.inner_text("#vInfo").startswith("Posición 2")
    page.click("#playChord")
    page.click("#loop")
    # exportar todos los formatos
    for fmt, label in [("txt", "TXT"), ("pdf", "PDF"), ("csv", "CSV"), ("mid", "MIDI"),
                       ("musicxml", "MusicXML"), ("json", "JSON")]:
        page.click("#btnExport")
        page.click(f"#exportMenu >> text={label}")
        choose(f"salida.{fmt}", "Guardar aquí")
        page.wait_for_function(f"document.getElementById('status').textContent.endsWith('salida.{fmt}')")
        assert (work / f"salida.{fmt}").stat().st_size > 100
    # guardar, recargar la página y abrir el proyecto
    page.evaluate("audio.currentTime = 7")
    page.click("#btnSave")
    choose("demo.cdproj", "Guardar aquí")
    page.wait_for_function("document.getElementById('status').textContent.endsWith('.cdproj')")
    page.reload()
    page.wait_for_timeout(500)
    page.click("#btnLoad")
    page.click("text=Proyecto (.cdproj)")
    choose("demo.cdproj", "Abrir")
    page.wait_for_selector("#timeline .seg", timeout=60000)
    page.wait_for_timeout(500)
    assert page.inner_text("#timeline .seg >> nth=0").startswith("D")
    assert abs(page.evaluate("audio.currentTime") - 7) < 0.2
    # diálogos y tamaños
    page.click("#btnSettings")
    page.click("#dlg >> text=Cancelar")
    page.click("#btnAbout")
    page.click("#dlg >> text=Cerrar")
    clipped = page.evaluate("""[...document.querySelectorAll('header button, footer > button, footer .menu, .panel button')]
        .filter(e => {const r=e.getBoundingClientRect(); return r.right>innerWidth+1 || r.bottom>innerHeight+1}).map(e=>e.id)""")
    assert not clipped, clipped
    page.screenshot(path=shots / "3_proyecto.png")
    page.set_viewport_size({"width": 1440, "height": 860})
    page.wait_for_timeout(400)
    page.screenshot(path=shots / "4_grande.png")
    browser.close()

server.shutdown()
state.close()
assert not errors, errors
print("E2E correcto. Capturas en", shots)
