# CHORD DETECTOR PRO by Joseph Tineo

Detector de acordes para Windows. Motor en Python (NumPy, SciPy, FFmpeg) e interfaz en una
ventana propia de Microsoft Edge o Chrome. Funciona sin Internet.

## Instalar en Windows
El paquete trae el código fuente; el `.exe` se genera una vez en Windows:

**Opción A (en su PC).** Instale Python 3.11+ (python.org) y, para el instalador, Inno Setup 6.
Haga doble clic en `packaging\build_windows.bat`. El resultado queda en `dist\`.

**Opción B (sin instalar nada).** Suba la carpeta a un repositorio de GitHub. La acción
«Instalador de Windows» genera el instalador, que se descarga desde la pestaña *Actions*.

El instalador no está firmado: Windows SmartScreen puede pedir confirmación.

## Ejecutar desde el código
    pip install -r requirements.txt
    python run.py

## Uso
1. **Cargar** → audio (MP3, WAV, FLAC, M4A, OGG, AAC, OPUS) o proyecto. También se puede arrastrar
   un audio a la ventana (para guardar un proyecto, ábralo con «Cargar»).
2. Clic en un acorde para oírlo; doble clic para corregirlo.
3. Arrastre sobre la onda para seleccionar un fragmento (bucle con ⟲, o «Agregar» un acorde).
4. **Guardar** crea un `.cdproj`; **Exportar** genera TXT, PDF, CSV, MIDI, MusicXML o JSON.

Ejemplo: `examples/demo.cdproj`.

## Estructura
| Ruta | Función |
|---|---|
| chordpro/audio.py | Decodificación (FFmpeg) y forma de onda |
| chordpro/detector.py | Acordes: separación armónica, NNLS, plantillas, Viterbi |
| chordpro/key.py, tempo.py | Tonalidad; BPM, pulsos y compás |
| chordpro/insights.py | Progresiones, secciones, estilo |
| chordpro/guitar.py | Digitaciones |
| chordpro/export.py, project.py | Exportación y proyectos |
| chordpro/server.py, __main__.py | Servidor local y ventana |
| chordpro/config.py, errors.py | Configuración y errores |
| web/ | Interfaz, piano, diagramas, reproductor |

## Formato de proyecto (.cdproj, versión 1)
JSON UTF-8: `format` = "chorddetectorpro-project", `version`, `audio` {path, relative},
`analysis` (duración, tonalidad, BPM, pulsos, `segments` {start, end, root 0-11, quality, bass,
confidence, manual}), `position` (s), `prefs`. El audio no se incrusta, se referencia.

## Limitaciones
- Todos los valores musicales son estimaciones. Solo se ha probado con **audio sintético**;
  con grabaciones reales la precisión será bastante menor y habrá que corregir a mano.
- Vocabulario: mayor, menor, 7, maj7, m7, dim, aug, sus2, sus4, dim7, m7b5 e inversiones.
  Sin 9ª/11ª/13ª. Las séptimas pueden leerse como tríadas.
- BPM: un solo valor global; en tempos rápidos puede salir a la mitad (botón ×2).
- Compás: solo 3/4 o 4/4. Secciones: bloques A/B/C por similitud, no «verso/estribillo».
- Estilo: regla muy simple por tempo y séptimas; no identifica géneros como pop latino.
- El análisis es de archivo completo (máx. 2 h), no del micrófono en directo. Probado hasta 16 min.
- No se ha compilado ni probado en Windows (se desarrolló y probó en Linux con Chrome).
- Escalas: solo mayor y menor natural.
- MIDI y MusicXML se comprueban por estructura; no se han abierto en un DAW o editor de partituras.
  MusicXML cuantiza a semicorcheas con un tempo constante.
- Se usan la barra de título y los botones minimizar/maximizar/cerrar de Windows.

## Pruebas
    pip install -r requirements-dev.txt
    python -m pytest
    playwright install chromium && python tests/e2e.py

## Actualizar
Cambie el código, suba la versión en `chordpro/__init__.py` y `packaging/installer.iss`, vuelva a
compilar y ejecute el nuevo instalador encima del anterior. Ajustes y proyectos se conservan.
Ajustes y registro de errores: `%APPDATA%\ChordDetectorPro\`.

## Licencias
FFmpeg (vía imageio-ffmpeg) es GPL/LGPL; revise sus condiciones antes de vender o distribuir.
