"use strict";
const $ = id => document.getElementById(id);
const TOKEN = new URLSearchParams(location.hash.slice(1)).get("t") || sessionStorage.getItem("t") || "";
try { sessionStorage.setItem("t", TOKEN); } catch (e) {}
const S = { doc: null, sel: -1, now: -2, history: [], dirty: false, selection: null, zoom: 1, offset: 0,
            voicing: 0, chord: null, pinned: false, job: null, cfg: null };
const audio = $("audio");

async function api(route, body, query) {
  const url = "/api/" + route + (query ? "?" + new URLSearchParams(query) : "");
  let res, data;
  try {
    res = await fetch(url, { method: body ? "POST" : "GET", headers: { "X-Token": TOKEN },
                             body: body ? JSON.stringify(body) : undefined });
    data = await res.json();
  } catch (e) { throw new Error("No hay conexión con el motor. Cierre y vuelva a abrir el programa."); }
  if (!res.ok || data.error) throw new Error(data.error || "Error " + res.status);
  return data;
}

function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

/* Diálogo genérico: devuelve el valor del botón pulsado, o null al cancelar. */
function dialog(title, content, actions) {
  const dlg = $("dlg");
  if (dlg.open) dlg.close();
  return new Promise(resolve => {
    let result = null;
    const bar = el("div", { className: "actions" }, ...actions.map(([label, value]) =>
      el("button", { textContent: label, onclick: () => { result = value; dlg.close(); } })));
    dlg.replaceChildren(el("h3", { textContent: title }), ...content, bar);
    dlg.addEventListener("close", () => resolve(result), { once: true });
    dlg.showModal();
  });
}
const tell = (title, text) => dialog(title, [el("p", { textContent: text })], [["Aceptar", true]]);
const confirmBox = (title, text) => dialog(title, [el("p", { textContent: text })], [["Cancelar", null], ["Continuar", true]]);

function status(text, kind = "ok") {
  $("status").textContent = text;
  $("led").className = kind === "ok" ? "" : kind;
  $("cancel").hidden = !(kind === "busy" && S.job);
}
async function guard(fn) {
  try { return await fn(); }
  catch (e) { status(e.message, "error"); await tell("No se pudo completar", e.message); }
}

/* Explorador de archivos propio: entrega rutas reales al motor. */
async function chooseFile({ title, kind, saveName }) {
  const path = el("p"), list = el("div", { className: "files" });
  const name = el("input", { type: "text", value: saveName || "", placeholder: "Nombre o ruta completa" });
  let dir = "", sep = "/";
  const join = n => dir.endsWith(sep) ? dir + n : dir + sep + n;
  async function go(target) {
    let data;
    try { data = await api("browse", null, { dir: target, kind }); }
    catch (e) { path.textContent = e.message; return; }
    dir = data.dir; sep = data.sep; path.textContent = dir;
    const item = (text, fn) => el("button", { textContent: text, onclick: fn, type: "button" });
    list.replaceChildren(item("⬆ Subir", () => go(data.parent)),
      ...data.drives.map(d => item("💽 " + d, () => go(d))),
      ...data.folders.map(f => item("📁 " + f, () => go(join(f)))),
      ...data.files.map(f => {
        const b = item("♪ " + f, () => { name.value = f; list.querySelectorAll(".sel").forEach(x => x.classList.remove("sel")); b.classList.add("sel"); });
        b.ondblclick = () => $("dlg").querySelector(".actions button:last-child").click();
        return b;
      }));
  }
  await go("");
  const ok = await dialog(title, [path, list, name], [["Cancelar", null], [saveName ? "Guardar aquí" : "Abrir", true]]);
  const value = name.value.trim();
  if (!ok || !value) return null;
  return /^([a-zA-Z]:\\|\/|\\\\)/.test(value) ? value : join(value);
}

const clock = t => { t = Math.max(0, t || 0); return String(Math.floor(t / 60)).padStart(2, "0") + ":" + String(Math.floor(t % 60)).padStart(2, "0"); };
