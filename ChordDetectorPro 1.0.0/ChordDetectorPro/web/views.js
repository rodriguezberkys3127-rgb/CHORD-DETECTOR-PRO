"use strict";
const NAMES = ["C","C#","D","D#","E","F","F#","G","G#","A","A#","B"];
const svg = (inner, w, h) => `<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="xMidYMid meet">${inner}</svg>`;

/* ---------- forma de onda ---------- */
function sizeCanvas(c) {
  const r = devicePixelRatio || 1, w = Math.round(c.clientWidth * r), h = Math.round(c.clientHeight * r);
  if (c.width !== w || c.height !== h) { c.width = w; c.height = h; }
  return [c.getContext("2d"), w, h];
}
const view = () => { const d = S.doc ? S.doc.duration : 1, span = d / S.zoom; return { start: S.offset * (d - span), span }; };

function drawWave() {
  const [g, w, h] = sizeCanvas($("wave"));
  g.clearRect(0, 0, w, h);
  if (!S.doc) { g.fillStyle = "#888"; g.textAlign = "center"; g.font = `${13 * (devicePixelRatio || 1)}px sans-serif`;
    g.fillText("Pulse «Cargar» o arrastre aquí un archivo de audio", w / 2, h / 2); return; }
  const { start, span } = view(), pps = S.doc.peaks_per_second, peaks = S.doc.peaks;
  const x = t => (t - start) / span * w;
  if (S.selection) { g.fillStyle = "#2a6fa855"; g.fillRect(x(S.selection[0]), 0, x(S.selection[1]) - x(S.selection[0]), h); }
  g.fillStyle = "#e8eaed";
  for (let px = 0; px < w; px++) {
    const a = Math.floor((start + px / w * span) * pps), b = Math.max(a + 1, Math.floor((start + (px + 1) / w * span) * pps));
    let lo = 0, hi = 0;
    for (let i = a; i < b && i < peaks.length; i++) { lo = Math.min(lo, peaks[i][0]); hi = Math.max(hi, peaks[i][1]); }
    g.fillRect(px, h / 2 - hi * h * .47, 1, Math.max(1, (hi - lo) * h * .47));
  }
  g.fillStyle = "#19d43b"; g.fillRect(x(audio.currentTime) - 1, 0, 2, h);
}

/* ---------- línea y lista de acordes ---------- */
const SHADES = ["#b9bcc1","#7d8188","#f2f3f4","#9fa6ae","#cfd8e0","#8f969c","#e0d9cc","#a9b8ae","#c8bfd0","#d8dde2","#96a3b0","#bdb4a8"];
function renderChords() {
  const segs = S.doc ? S.doc.segments : [];
  const shortest = Math.max(1, Math.min(...segs.map(s => s.end - s.start), 4));
  const scale = Math.max(12, 62 / shortest);
  $("timeline").replaceChildren(...segs.map((s, i) => {
    const node = el("div", { className: "seg" + (s.manual ? " manual" : "") + (i === S.sel ? " sel" : ""),
        title: `${s.name}  ${clock(s.start)} – ${clock(s.end)}`, onclick: () => selectSegment(i, true), ondblclick: () => editSegment(i) },
      el("b", { textContent: s.name }), el("small", { textContent: `${clock(s.start)}–${clock(s.end)}` }));
    node.style.width = Math.round((s.end - s.start) * scale) + "px";
    node.style.background = s.root === null ? "#444" : SHADES[s.root];
    return node;
  }));
  $("list").replaceChildren(...segs.map((s, i) => el("li", { onclick: () => selectSegment(i, true) },
    el("span", { textContent: i + 1 + "." }), el("b", { textContent: s.name }),
    el("span", { textContent: `${clock(s.start)} – ${clock(s.end)}` }))));
  S.now = -2;
}

function renderInfo() {
  const d = S.doc, k = d && d.key;
  $("title").textContent = d ? d.title : "Sin archivo";
  $("iKey").textContent = k ? k.name : "—";
  $("iScale").textContent = k ? k.scale : "—";
  $("iBpm").textContent = d && d.bpm ? d.bpm.toFixed(1) : "—";
  $("iMeter").textContent = d ? d.meter || "No determinado" : "—";
  $("iMeter").style.fontSize = d && !d.meter ? "10px" : "";
  $("iConf").textContent = d ? Math.round(d.insights.confidence * 100) + " %" : "—";
  $("iConf").title = d && k ? `Acordes (media). Tonalidad: ${Math.round(k.confidence * 100)} %` : "";
  if (!d) return;
  const i = d.insights, lines = [];
  i.progressions.forEach(p => lines.push([`Progresión: ${p.chords.join(" - ")} (${p.count} veces)`,
    "En " + p.times.map(clock).join(", "), p.times[0]]));
  if (!i.progressions.length) lines.push(["Sin progresiones repetidas"]);
  lines.push([`Cambios: ${i.changes}`]);
  if (i.sections.length) lines.push(["Secciones: " + i.sections.map(s => `${s.label} ${clock(s.start)}`).join(" · "),
    "Bloques armónicos similares comparten letra"]);
  else lines.push(["Secciones: canción demasiado corta o sin pulso"]);
  lines.push([`Tonalidad: ${k ? k.name : "—"} · ${d.bpm || "—"} BPM`]);
  lines.push([`Estilo estimado: ${i.style.name} (confianza ${i.style.confidence})`, "Regla orientativa por tempo y armonía"]);
  lines.push([`Confianza del análisis: ${Math.round(i.confidence * 100)} %`]);
  $("facts").replaceChildren(...lines.map(([text, tip, time]) => el("li", { textContent: text, title: tip || "",
    onclick: () => { if (time !== undefined) audio.currentTime = time; } })));
}

/* ---------- guitarra ---------- */
function drawGuitar(info, name) {
  const box = $("guitarBox"), v = info && info.voicings[S.voicing];
  if (!v) { box.innerHTML = svg(`<text x="70" y="80" fill="#888" text-anchor="middle">${info && info.root !== null ? "Sin digitación" : "—"}</text>`, 140, 160); $("vInfo").textContent = "—"; return; }
  const pressed = v.frets.filter(f => f > 0), top = Math.max(0, ...pressed), base = top <= 4 ? 1 : Math.min(...pressed);
  const rows = Math.max(4, top - base + 1), X = s => 20 + s * 20, Y = r => 40 + r * (112 / rows);
  let out = `<text x="70" y="16" fill="#fff" font-size="17" font-weight="700" text-anchor="middle">${name}</text>`;
  for (let s = 0; s < 6; s++) out += `<path d="M${X(s)} 40V152" stroke="#ccc"/>`;
  for (let r = 0; r <= rows; r++) out += `<path d="M20 ${Y(r)}H120" stroke="#ccc" stroke-width="${r === 0 && base === 1 ? 4 : 1}"/>`;
  if (base > 1) out += `<text x="125" y="${Y(0) + 16}" fill="#fff" font-size="10">${base}fr</text>`;
  if (v.barre) { const first = v.fingers.indexOf(1);
    out += `<rect x="${X(first) - 7}" y="${(Y(v.barre - base) + Y(v.barre - base + 1)) / 2 - 7}" width="${120 - X(first) + 14}" height="14" rx="7" fill="#2f86c9"/>`; }
  v.frets.forEach((f, s) => {
    if (f === null) out += `<text x="${X(s)}" y="33" fill="#fff" text-anchor="middle" font-size="12">✕</text>`;
    else if (f === 0) out += `<circle cx="${X(s)}" cy="29" r="4" fill="none" stroke="#fff"/>`;
    else { const y = (Y(f - base) + Y(f - base + 1)) / 2;
      out += `<circle cx="${X(s)}" cy="${y}" r="8" fill="#4fb3f6"/><text x="${X(s)}" y="${y + 3.5}" fill="#fff" font-size="10" font-weight="700" text-anchor="middle">${v.fingers[s]}</text>`; }
  });
  box.innerHTML = svg(out, 142, 158);
  $("vInfo").textContent = `Posición ${S.voicing + 1} de ${info.voicings.length}`;
}

/* ---------- piano ---------- */
let synth;
function playNote(midi, when = 0) {
  synth = synth || new AudioContext();
  synth.resume();
  const t = synth.currentTime + when, gain = synth.createGain();
  gain.gain.setValueAtTime(0.0001, t);
  gain.gain.exponentialRampToValueAtTime(0.18 * Math.max(audio.volume, .05), t + .01);
  gain.gain.exponentialRampToValueAtTime(0.0001, t + 1.2);
  gain.connect(synth.destination);
  [[1, 1], [2, .4], [3, .15]].forEach(([h, a]) => {
    const o = synth.createOscillator(), g = synth.createGain();
    o.frequency.value = 440 * Math.pow(2, (midi - 69) / 12) * h; g.gain.value = a;
    o.connect(g).connect(gain); o.start(t); o.stop(t + 1.25);
  });
}
/* notas reales del acorde en la octava elegida, con el bajo de la inversión debajo */
function chordMidis(info) {
  if (!info || info.root === null) return [];
  const base = 12 * (Number($("octave").value) + 1);
  let notes = info.pcs.map(pc => base + info.root + ((pc - info.root + 12) % 12));
  if (info.bass !== null && info.bass !== info.root) {
    const low = info.bass;
    notes = notes.map(n => { while ((n % 12) !== low && n - 12 >= base + low) n -= 12;
                             while (n < base + low) n += 12; return n; }).sort((a, b) => a - b);
  }
  return notes;
}
function drawPiano() {
  const info = S.chord && S.chord.info, lit = chordMidis(info), first = 12 * (Number($("octave").value) + 1);
  const white = [0, 2, 4, 5, 7, 9, 11];
  let w = 0, whites = "", blacks = "";
  for (let midi = first; midi < first + 36; midi++) {
    const pc = midi % 12, on = lit.includes(midi), label = on ? NAMES[pc] : (pc === 0 ? "C" + (midi / 12 - 1) : "");
    if (white.includes(pc)) {
      whites += `<rect data-m="${midi}" x="${w * 16}" y="0" width="15.4" height="80" rx="2" fill="${on ? "#4fb3f6" : "#f4f4f4"}"><title>${NAMES[pc]}</title></rect><text x="${w * 16 + 7.7}" y="75" font-size="7" text-anchor="middle" pointer-events="none">${label}</text>`;
      w++;
    } else {
      blacks += `<rect data-m="${midi}" x="${w * 16 - 5.5}" y="0" width="10" height="50" rx="1.5" fill="${on ? "#1f7fc4" : "#111"}" stroke="#777" stroke-width=".5"><title>${NAMES[pc]}</title></rect><text x="${w * 16 - .5}" y="45" font-size="6" fill="#fff" text-anchor="middle" pointer-events="none">${on ? NAMES[pc] : ""}</text>`;
    }
  }
  $("keys").innerHTML = `<svg viewBox="0 0 ${w * 16} 80" preserveAspectRatio="none">${whites}${blacks}</svg>`;
  $("notes").textContent = lit.length ? lit.map(n => NAMES[n % 12]).join(" – ") : "—";
}
const chordCache = {};
async function showChord(seg) {
  const key = seg && seg.root !== null ? NAMES[seg.root] + seg.quality + (seg.bass !== null ? "/" + NAMES[seg.bass] : "") : "N.C.";
  if (S.chord && S.chord.key === key && S.chord.name === (seg && seg.name)) return;
  const wanted = S.chord = { key, name: seg && seg.name, info: null };
  S.voicing = 0;
  const info = chordCache[key] || (chordCache[key] = await api("voicings", null, { chord: key }));
  if (S.chord !== wanted) return;
  wanted.info = info;
  drawGuitar(info, seg ? seg.name : "");
  drawPiano();
}
