"use strict";
/* ---------- abrir y analizar ---------- */
function setDoc(doc, position = 0) {
  Object.assign(S, { doc, sel: -1, history: [], selection: null, zoom: 1, offset: 0, chord: null, dirty: false, pinned: false });
  audio.src = `/audio/${doc.id}?t=${TOKEN}`;
  audio.addEventListener("loadedmetadata", () => { audio.currentTime = position; }, { once: true });
  renderChords(); renderInfo();
  showChord(doc.segments.find(s => s.root !== null) || doc.segments[0]);
  enable();
}
function enable() {
  const on = !!S.doc;
  for (const id of ["play","stop","restart","back","fwd","loop","btnExport","btnSave","zoomIn","zoomOut","progress","scroll","add","split","bpmHalf","bpmDouble","playChord"]) $(id).disabled = !on;
  for (const id of ["edit","merge","del"]) $(id).disabled = !on || S.sel < 0;
  $("undo").disabled = !S.history.length;
}

async function analyze(path, sensitivity = S.cfg.sensitivity) {
  audio.pause();
  status("Analizando audio… 0 %", "busy");
  const { job } = await api("analyze", { path, sensitivity });
  S.job = job;
  status("Analizando audio… 0 %", "busy");
  while (S.job === job) {
    await new Promise(r => setTimeout(r, 300));
    const state = await api("job", null, { id: job });
    if (S.job !== job) return;
    if (state.state === "running") { status(`Analizando audio… ${Math.round(state.progress * 100)} %`, "busy"); continue; }
    S.job = null;
    if (state.state === "done") { setDoc(state.doc); status("Procesamiento completado"); }
    else if (state.state === "cancelled") status("Análisis cancelado");
    else { status("Error de análisis", "error"); await tell("Error de análisis", state.error); }
  }
}
const discardOk = async () => !S.dirty || await confirmBox("Cambios sin guardar", "Hay correcciones sin guardar. ¿Descartarlas?");

async function openFile(path) {
  if (!path.toLowerCase().endsWith(".cdproj")) return analyze(path);
  status("Archivo cargado, abriendo proyecto…", "busy");
  let data = await api("load", { path });
  if (data.audio_missing) {
    await tell("Falta el audio", "No se encontró el audio del proyecto. Selecciónelo.");
    const file = await chooseFile({ title: "Localizar audio", kind: "audio" });
    if (!file) return status("Proyecto no abierto");
    data = await api("load", { path, audio: file });
  }
  if (data.prefs.sensitivity !== undefined) S.cfg.sensitivity = data.prefs.sensitivity;
  if (data.prefs.volume !== undefined) setVolume(data.prefs.volume);
  setDoc(data.doc, data.position);
  status("Procesamiento completado · proyecto cargado");
}

$("btnLoad").onclick = () => guard(async () => {
  if (!await discardOk()) return;
  const kind = await dialog("Cargar", [el("p", { textContent: "¿Qué desea abrir?" })],
    [["Cancelar", null], ["Proyecto (.cdproj)", "project"], ["Archivo de audio", "audio"]]);
  if (!kind) return;
  const path = await chooseFile({ title: kind === "audio" ? "Abrir audio" : "Abrir proyecto", kind });
  if (path) await openFile(path);
});
addEventListener("dragover", e => e.preventDefault());
addEventListener("drop", e => {
  e.preventDefault();
  const file = e.dataTransfer.files[0];
  if (file) guard(async () => {
    if (!await discardOk()) return;
    status("Copiando archivo…", "busy");
    const res = await fetch("/api/upload?" + new URLSearchParams({ name: file.name }), { method: "POST", headers: { "X-Token": TOKEN }, body: file });
    const data = await res.json();
    if (data.error) throw new Error(data.error);
    status("Archivo cargado");
    await analyze(data.path);
  });
});
$("cancel").onclick = () => { const job = S.job; S.job = null; api("cancel", { job }); status("Análisis cancelado"); };

/* ---------- guardar y exportar ---------- */
async function writeFile(route, body, title, suffix) {
  const path = await chooseFile({ title, kind: "none", saveName: S.doc.title + suffix });
  if (!path) return null;
  let res = await api(route, { ...body, path });
  if (res.exists) {
    if (!await confirmBox("El archivo ya existe", `¿Reemplazar ${res.path}?`)) return null;
    res = await api(route, { ...body, path, overwrite: true });
  }
  status("Guardado: " + res.path);
  return res.path;
}
$("btnSave").onclick = () => guard(async () => {
  if (await writeFile("save", { id: S.doc.id, position: audio.currentTime, prefs: { sensitivity: S.cfg.sensitivity, volume: audio.volume } }, "Guardar proyecto", ".cdproj")) S.dirty = false;
});
$("btnExport").onclick = e => { e.stopPropagation(); $("exportMenu").hidden = !$("exportMenu").hidden; };
addEventListener("click", () => { $("exportMenu").hidden = true; });
$("exportMenu").onclick = e => { const f = e.target.dataset.f;
  if (f) guard(() => writeFile("export", { id: S.doc.id, format: f }, "Exportar " + f.toUpperCase(), "." + f)); };

/* ---------- edición ---------- */
async function commit(segments, { bpm, record = true } = {}) {
  const old = { segments: S.doc.segments, bpm: S.doc.bpm };
  const doc = await api("recompute", { id: S.doc.id, segments, bpm: bpm || old.bpm });
  if (record) { S.history.push(old); if (S.history.length > 50) S.history.shift(); }
  S.doc = doc; S.dirty = true; S.sel = Math.min(S.sel, doc.segments.length - 1); S.chord = null;
  renderChords(); renderInfo(); enable();
  showChord(doc.segments[S.sel >= 0 ? S.sel : 0]);
}
const copy = () => S.doc.segments.map(s => ({ ...s }));
async function askChord(current) {
  const root = el("select", {}, ...["N.C.", ...NAMES].map(n => el("option", { textContent: n })));
  const quality = el("select", {}, ...["","m","7","maj7","m7","dim","aug","sus2","sus4","dim7","m7b5"].map(q => el("option", { value: q, textContent: q || "mayor" })));
  const bass = el("select", {}, ...["(fundamental)", ...NAMES].map(n => el("option", { textContent: n })));
  if (current && current.root !== null) { root.value = NAMES[current.root]; quality.value = current.quality; if (current.bass !== null) bass.value = NAMES[current.bass]; }
  const ok = await dialog("Acorde", [el("p", { textContent: "Fundamental" }), root, el("p", { textContent: "Tipo" }), quality, el("p", { textContent: "Bajo (inversión)" }), bass], [["Cancelar", null], ["Aplicar", true]]);
  if (!ok) return null;
  const r = root.selectedIndex - 1, b = bass.selectedIndex - 1;
  return { root: r < 0 ? null : r, quality: r < 0 ? "" : quality.value, bass: r < 0 || b < 0 ? null : b, manual: true, confidence: 1 };
}
function editSegment(i) {
  guard(async () => { const chord = await askChord(S.doc.segments[i]);
    if (chord) { const segs = copy(); Object.assign(segs[i], chord); S.sel = i; await commit(segs); } });
}
$("edit").onclick = () => editSegment(S.sel);
$("split").onclick = () => guard(async () => {
  const t = audio.currentTime, i = S.doc.segments.findIndex(s => t > s.start + .05 && t < s.end - .05);
  if (i < 0) return tell("Dividir", "Sitúe el cursor dentro de un acorde.");
  const segs = copy();
  segs.splice(i, 1, { ...segs[i], end: t, manual: true }, { ...segs[i], start: t, manual: true });
  S.sel = i; await commit(segs);
});
$("merge").onclick = () => guard(async () => {
  const segs = copy();
  if (S.sel >= segs.length - 1) return tell("Unir", "No hay un segmento siguiente.");
  segs[S.sel].end = segs[S.sel + 1].end; segs[S.sel].manual = true; segs.splice(S.sel + 1, 1);
  await commit(segs);
});
$("del").onclick = () => guard(async () => { const segs = copy(); segs.splice(S.sel, 1); S.sel = -1; await commit(segs); });
$("add").onclick = () => guard(async () => {
  if (!S.selection) return tell("Agregar", "Arrastre sobre la forma de onda para marcar el fragmento del nuevo acorde.");
  const [a, b] = S.selection, chord = await askChord(null);
  if (!chord) return;
  const out = [];
  for (const s of copy()) {
    if (s.end <= a || s.start >= b) out.push(s);
    else { if (s.start < a) out.push({ ...s, end: a }); if (s.end > b) out.push({ ...s, start: b }); }
  }
  out.push({ ...chord, start: a, end: b });
  S.sel = out.filter(s => s.start < a).length;
  await commit(out);
});
$("undo").onclick = () => guard(async () => { const old = S.history.pop(); if (old) await commit(old.segments, { bpm: old.bpm, record: false }); enable(); });
$("bpmHalf").onclick = () => guard(() => S.doc.bpm && commit(copy(), { bpm: S.doc.bpm / 2 }));
$("bpmDouble").onclick = () => guard(() => S.doc.bpm && commit(copy(), { bpm: S.doc.bpm * 2 }));

/* ---------- reproducción ---------- */
function selectSegment(i, play) {
  S.sel = i;
  const s = S.doc.segments[i];
  [...$("timeline").children].forEach((n, k) => n.classList.toggle("sel", k === i));
  audio.currentTime = s.start + .001;
  if (play) audio.play();
  showChord(s); enable();
}
const toggle = () => { if (S.doc) audio.paused ? audio.play() : audio.pause(); };
$("play").onclick = toggle;
$("stop").onclick = () => { audio.pause(); audio.currentTime = 0; };
$("restart").onclick = () => { audio.currentTime = S.selection ? S.selection[0] : 0; audio.play(); };
$("back").onclick = () => { audio.currentTime = Math.max(0, audio.currentTime - 5); };
$("fwd").onclick = () => { audio.currentTime = Math.min(S.doc.duration, audio.currentTime + 5); };
$("loop").onclick = () => $("loop").setAttribute("aria-pressed", $("loop").getAttribute("aria-pressed") !== "true");
const looping = () => $("loop").getAttribute("aria-pressed") === "true";
audio.onended = () => { if (looping()) { audio.currentTime = S.selection ? S.selection[0] : 0; audio.play(); } };
function setVolume(v) { audio.volume = Math.min(1, Math.max(0, v)); $("volume").value = Math.round(audio.volume * 100); }
$("volume").oninput = () => setVolume($("volume").value / 100);
$("volume").onchange = () => api("config", { volume: audio.volume }).catch(() => {});
$("progress").oninput = () => { audio.currentTime = $("progress").value / 1000 * S.doc.duration; };

/* ---------- onda: zoom, desplazamiento, selección ---------- */
function setZoom(z) {
  const centre = view().start + view().span / 2;
  S.zoom = Math.min(Math.max(1, S.doc.duration / 2), Math.max(1, z));
  const span = S.doc.duration / S.zoom;
  S.offset = S.zoom === 1 ? 0 : Math.min(1, Math.max(0, (centre - span / 2) / (S.doc.duration - span)));
  $("scroll").value = S.offset * 1000;
}
$("zoomIn").onclick = () => setZoom(S.zoom * 2);
$("zoomOut").onclick = () => setZoom(S.zoom / 2);
$("scroll").oninput = () => { S.offset = $("scroll").value / 1000; };
$("wave").addEventListener("wheel", e => { if (S.doc) { e.preventDefault(); setZoom(S.zoom * (e.deltaY < 0 ? 1.25 : .8)); } }, { passive: false });
const timeAt = e => { const r = $("wave").getBoundingClientRect(), v = view(); return Math.min(S.doc.duration, Math.max(0, v.start + (e.clientX - r.left) / r.width * v.span)); };
$("wave").onpointerdown = e => {
  if (!S.doc) return;
  const from = timeAt(e), x0 = e.clientX;
  $("wave").setPointerCapture(e.pointerId);
  $("wave").onpointermove = m => { if (Math.abs(m.clientX - x0) > 4) S.selection = [from, timeAt(m)].sort((a, b) => a - b); };
  $("wave").onpointerup = u => {
    $("wave").onpointermove = $("wave").onpointerup = null;
    if (Math.abs(u.clientX - x0) <= 4) { S.selection = null; audio.currentTime = from; }
    else audio.currentTime = S.selection[0];
  };
};

/* ---------- piano y guitarra ---------- */
$("keys").onpointerdown = e => { if (e.target.dataset.m) playNote(Number(e.target.dataset.m)); };
$("playChord").onclick = () => chordMidis(S.chord && S.chord.info).forEach(n => playNote(n));
$("octave").onchange = drawPiano;
for (const [id, step] of [["vPrev", -1], ["vNext", 1]]) $(id).onclick = () => {
  const info = S.chord && S.chord.info;
  if (info && info.voicings.length) { S.voicing = (S.voicing + step + info.voicings.length) % info.voicings.length; drawGuitar(info, S.chord.name); }
};

/* ---------- ajustes e información ---------- */
$("btnSettings").onclick = () => guard(async () => {
  const range = el("input", { type: "range", min: 0, max: 100, value: S.cfg.sensitivity });
  const value = el("b", { textContent: range.value });
  range.oninput = () => { value.textContent = range.value; };
  const ok = await dialog("Ajustes del detector", [el("p", {}, "Sensibilidad: ", value), range,
    el("p", { textContent: "Baja: acordes más estables. Alta: detecta cambios más rápidos, con más falsos positivos." })],
    [["Cancelar", null], ["Guardar", "save"], ...(S.doc ? [["Guardar y reanalizar", "again"]] : [])]);
  if (!ok) return;
  S.cfg.sensitivity = Number(range.value);
  await api("config", { sensitivity: S.cfg.sensitivity });
  if (ok === "again" && await discardOk()) await analyze(S.doc.audio_path);
});
$("btnAbout").onclick = () => dialog("CHORD DETECTOR PRO by Joseph Tineo · v1.0.0", [
  "Funciona sin Internet: el audio no sale de su equipo.",
  "Acordes, tonalidad, BPM, compás, secciones y estilo son estimaciones. Revise y corrija el resultado.",
  "Las mezclas densas, voces, distorsión o percusión fuerte reducen la precisión. El BPM puede salir a la mitad o al doble (use ÷2 / ×2). El compás solo distingue 3/4 y 4/4.",
  "Atajos: espacio (reproducir/pausar), flechas (±5 s), Ctrl+Z (deshacer)."].map(t => el("p", { textContent: t })), [["Cerrar", true]]);

addEventListener("keydown", e => {
  if ($("dlg").open || /INPUT|SELECT/.test(e.target.tagName) || !S.doc) return;
  if (e.code === "Space") { e.preventDefault(); toggle(); }
  else if (e.code === "ArrowLeft") $("back").click();
  else if (e.code === "ArrowRight") $("fwd").click();
  else if (e.ctrlKey && e.code === "KeyZ") $("undo").click();
});
addEventListener("beforeunload", e => { if (S.dirty) e.preventDefault(); });

/* ---------- bucle de sincronización ---------- */
let analyser, bins;
function spectrum() {
  const [g, w, h] = sizeCanvas($("spectrum"));
  g.clearRect(0, 0, w, h);
  if (analyser) analyser.getByteFrequencyData(bins);
  const n = 16, rows = 10;
  for (let i = 0; i < n; i++) {
    const at = Math.floor(2 * Math.pow(150, i / n));
    const level = analyser ? bins[at] / 255 : 0;
    for (let r = 0; r < rows; r++) {
      g.fillStyle = r < level * rows ? "#e8eaed" : "#26272a";
      g.fillRect(i * w / n + 1, h - (r + 1) * h / rows, w / n - 2, h / rows - 1.5);
    }
  }
}
audio.addEventListener("play", () => {
  if (!analyser) {
    const ctx = new AudioContext();
    analyser = ctx.createAnalyser(); analyser.fftSize = 1024; bins = new Uint8Array(analyser.frequencyBinCount);
    ctx.createMediaElementSource(audio).connect(analyser).connect(ctx.destination);
  }
  analyser.context.resume();
});
function tick() {
  const d = S.doc, t = audio.currentTime;
  $("play").textContent = audio.paused ? "▶" : "❚❚";
  if (d) {
    if (looping() && S.selection && !audio.paused && (t >= S.selection[1] || t < S.selection[0] - .2)) audio.currentTime = S.selection[0];
    $("clock").textContent = `${clock(t)} / ${clock(d.duration)}`;
    if (document.activeElement !== $("progress")) $("progress").value = t / d.duration * 1000;
    const v = view();
    if (!audio.paused && S.zoom > 1 && (t < v.start || t > v.start + v.span)) {
      S.offset = Math.min(1, t / (d.duration - v.span)); $("scroll").value = S.offset * 1000; }
    const now = d.segments.findIndex(s => t >= s.start && t < s.end);
    if (now !== S.now) {
      S.now = now;
      for (const id of ["timeline", "list"]) [...$(id).children].forEach((n, i) => n.classList.toggle("now", i === now));
      if (now >= 0) {
        const node = $("timeline").children[now], box = $("timeline");
        box.scrollLeft = node.offsetLeft - box.offsetLeft - box.clientWidth / 2 + node.clientWidth / 2;
        $("list").scrollTop = $("list").children[now].offsetTop - $("list").offsetTop - 30;
        if (!audio.paused || t > 0) showChord(d.segments[now]);
      }
    }
  }
  drawWave(); spectrum();
  requestAnimationFrame(tick);
}

/* ---------- arranque ---------- */
(async () => {
  enable(); drawPiano(); drawGuitar(null); requestAnimationFrame(tick);
  await guard(async () => { S.cfg = await api("config"); setVolume(S.cfg.volume); });
  let last = "";
  setInterval(() => {
    api("ping").catch(() => status("Motor desconectado: reabra el programa", "error"));
    const w = { x: screenX, y: screenY, w: outerWidth, h: outerHeight };
    if (screenX > -10000 && JSON.stringify(w) !== last) { last = JSON.stringify(w); api("config", { window: w }).catch(() => {}); }
  }, 4000);
})();
