const $ = (id) => document.getElementById(id);

// Desde el celular: si la sesión caduca o cambia el PIN, volver a pedirlo.
const _fetch = window.fetch.bind(window);
window.fetch = async (...args) => {
  const res = await _fetch(...args);
  if (res.status === 401) location.href = "/login";
  return res;
};
const STATUS_LABEL = {
  pendiente: "Pendiente", programado: "Programado (laptop)", programado_red: "Programado en la red ✓",
  publicando: "Publicando…", en_nube: "En la nube ☁", nube_publicando: "Publicando desde la nube…",
  publicado: "Publicado", error: "Error",
};

let platforms = [];
let videoFile = null;
let lastHistoryJson = "";

// ---------- Preferencias locales (si el navegador no las guarda, no pasa nada) ----------
const store = {
  get(k, d) { try { const v = localStorage.getItem(k); return v === null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} },
};

// ---------- Redes ----------
function platformBoxes(name, checkedFn) {
  return platforms.map((p) => `
    <label class="platform">
      <input type="checkbox" name="${name}" value="${esc(p.value)}" ${checkedFn(p) ? "checked" : ""}>
      <span class="dot ${p.key}"></span>
      <span class="name">${esc(p.name)}</span>
      <span class="limit" data-limit="${esc(p.value)}"></span>
    </label>`).join("");
}

async function loadPlatforms() {
  platforms = await (await fetch("/api/plataformas")).json();
  // Por defecto: todas las redes y solo el primer canal de YouTube. Después se recuerda tu última elección.
  const firstYt = platforms.find((p) => p.key === "youtube")?.value;
  const saved = store.get("destinos", null);
  $("platforms").innerHTML = platformBoxes("platforms", (p) =>
    saved ? saved.includes(p.value) : (p.key !== "youtube" || p.value === firstYt));
  const savedBulk = store.get("destinosMasiva", []);
  $("bulkPlatforms").innerHTML = platformBoxes("bulkPlatforms", (p) => savedBulk.includes(p.value));
  const simulated = platforms.filter((p) => !p.connected).length;
  $("mode").textContent = simulated === platforms.length
    ? "Modo simulación: ninguna red conectada"
    : `${platforms.length - simulated} de ${platforms.length} redes conectadas`;
  $("mode").hidden = simulated === 0;
  updateCounters();
  updateThumbBox();
  ttInfo = null;  // la cuenta conectada pudo cambiar
  renderTT("single"); renderTT("bulk");
}

function captionText() {
  return [$("description").value.trim(), $("hashtags").value.trim()].filter(Boolean).join("\n\n");
}

function overLimit() {
  const len = [...captionText()].length;
  const selected = new Set([...document.querySelectorAll("input[name=platforms]:checked")].map((i) => i.value));
  return platforms.filter((p) => selected.has(p.value) && p.limit && len > p.limit);
}

function updateCounters() {
  const t = $("title").value.length;
  $("titleCount").textContent = `${t}/100`;
  const len = [...captionText()].length;
  for (const p of platforms) {
    const el = $("platforms").querySelector(`[data-limit="${CSS.escape(p.value)}"]`);
    if (!el) continue;
    el.textContent = p.limit ? `${len}/${p.limit}` : "";
    el.classList.toggle("over", !!p.limit && len > p.limit);
  }
}
["title", "description", "hashtags"].forEach((id) => $(id).addEventListener("input", updateCounters));
$("platforms").addEventListener("change", () => {
  store.set("destinos", [...document.querySelectorAll("input[name=platforms]:checked")].map((i) => i.value));
  updateCounters();
  updateThumbBox();
  renderTT("single");
});

// ---------- Ajustes de TikTok ----------
// TikTok exige mostrar, antes de publicar: la cuenta, quién puede verlo (sin valor por defecto),
// las interacciones permitidas, la declaración de contenido comercial y la aceptación de sus políticas.
const TT = {
  single: { box: "ttBox", checks: "platforms" },
  bulk: { box: "ttBulkBox", checks: "bulkPlatforms" },
};
let ttInfo = null;      // respuesta de /api/tiktok/creador
let ttInfoError = "";
let ttInfoAt = 0;
const TT_MUSIC = "https://www.tiktok.com/legal/page/global/music-usage-confirmation/en";
const TT_BRANDED = "https://www.tiktok.com/legal/page/global/bc-policy/en";

const ttConnected = () => platforms.some((p) => p.key === "tiktok" && p.connected);
const ttSelected = (scope) =>
  [...document.querySelectorAll(`input[name=${TT[scope].checks}]:checked`)].some((i) => i.value.split("|")[0] === "tiktok");

async function ttLoadInfo(force = false) {
  if (!force && ttInfo && Date.now() - ttInfoAt < 60 * 1000) return;
  try {
    const res = await fetch("/api/tiktok/creador");
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || `Error ${res.status}`);
    ttInfo = data; ttInfoError = ""; ttInfoAt = Date.now();
  } catch (e) {
    ttInfo = null; ttInfoError = e.message;
  }
}

async function renderTT(scope) {
  const box = $(TT[scope].box);
  const show = ttSelected(scope) && ttConnected();
  box.hidden = !show;
  if (!show) return;
  if (!ttInfo) { box.innerHTML = `<legend>Ajustes de TikTok</legend><p class="hint">Consultando tu cuenta de TikTok…</p>`; }
  await ttLoadInfo();
  if (!ttInfo) {
    box.innerHTML = `<legend>Ajustes de TikTok</legend>
      <p class="msg err">No se pudo consultar tu cuenta de TikTok: ${esc(ttInfoError)}</p>
      <button type="button" class="ghost" data-tt-reload>Volver a intentar</button>`;
    return;
  }
  const i = ttInfo;
  const mode = store.get("ttModo", "directo");
  const n = `tt-modo-${scope}`;
  const inter = (key, label, disabled) => `<label class="radio" ${disabled ? 'title="Desactivado en los ajustes de tu cuenta de TikTok"' : ""}>
      <input type="checkbox" data-tt="${key}" ${disabled ? "disabled" : ""}> ${label}${disabled ? " <small>(desactivado en tu cuenta)</small>" : ""}</label>`;
  box.innerHTML = `<legend>Ajustes de TikTok</legend>
    <div class="tt-creator">${i.avatar ? `<img src="${esc(i.avatar)}" alt="">` : ""}
      <span>Se publicará en <strong>${esc(i.nickname || "tu cuenta")}</strong>${i.username ? ` (@${esc(i.username)})` : ""}</span></div>
    <div class="tt-row">
      <label class="radio"><input type="radio" name="${n}" value="directo" ${mode === "directo" ? "checked" : ""}> Publicar directamente</label>
      <label class="radio"><input type="radio" name="${n}" value="borrador" ${mode === "borrador" ? "checked" : ""}> Enviar como borrador a la app de TikTok</label>
    </div>
    <div data-tt-direct class="tt-sub" style="padding-left:0">
      <label class="field"><span>¿Quién puede ver este vídeo?</span>
        <select data-tt="privacidad"><option value="" selected disabled>Elige una opción…</option>
          ${i.privacy.map((p) => `<option value="${esc(p.value)}">${esc(p.label)}</option>`).join("")}</select></label>
      <div class="tt-row"><span>Permitir a los usuarios:</span>
        ${inter("comentarios", "Comentar", i.comment_disabled)}${inter("duo", "Dúo", i.duet_disabled)}${inter("pegar", "Pegar (Stitch)", i.stitch_disabled)}</div>
      <label class="radio"><input type="checkbox" data-tt="comercial"> Declarar contenido comercial</label>
      <p class="hint" style="margin-top:-6px;padding-left:24px">Márcalo si el vídeo promociona una marca, un producto o un servicio.</p>
      <div class="tt-sub" data-tt-comm hidden>
        <label class="radio"><input type="checkbox" data-tt="tu_marca"> Tu marca <small>— promocionas tu propio negocio</small></label>
        <label class="radio"><input type="checkbox" data-tt="contenido_marca"> Contenido de marca <small>— colaboración pagada con un tercero</small></label>
        <span class="tt-tag" data-tt-label></span>
      </div>
    </div>
    <p class="hint" data-tt-note></p>
    <p class="hint" data-tt-consent></p>`;
  updateTT(scope);
}

function updateTT(scope) {
  const box = $(TT[scope].box);
  if (box.hidden || !ttInfo) return;
  const q = (k) => box.querySelector(`[data-tt="${k}"]`);
  const mode = box.querySelector(`input[name=tt-modo-${scope}]:checked`)?.value || "directo";
  const direct = mode === "directo";
  box.querySelector("[data-tt-direct]").hidden = !direct;
  const comm = q("comercial").checked;
  box.querySelector("[data-tt-comm]").hidden = !comm;
  const own = comm && q("tu_marca").checked;
  const branded = comm && q("contenido_marca").checked;
  // El contenido de marca no puede ser privado.
  const selfOnly = q("privacidad").querySelector('option[value="SELF_ONLY"]');
  if (selfOnly) {
    selfOnly.disabled = branded;
    selfOnly.textContent = branded ? "Solo yo (no disponible para contenido de marca)" : "Solo yo";
    if (branded && q("privacidad").value === "SELF_ONLY") q("privacidad").value = "";
  }
  box.querySelector("[data-tt-label]").textContent = !comm ? ""
    : branded ? "Tu vídeo se etiquetará como «Colaboración pagada»."
    : own ? "Tu vídeo se etiquetará como «Contenido promocional»."
    : "Elige al menos una opción: tu marca, contenido de marca o ambas.";
  const notes = [];
  if (direct) {
    notes.push("Tras publicar, TikTok tarda unos minutos en procesar el vídeo antes de que aparezca en tu perfil.");
    const dur = scope === "single" ? $("preview").duration : NaN;
    if (ttInfo.max_duration && dur > ttInfo.max_duration + 0.5) {
      notes.push(`<span class="warn">⚠ Este vídeo dura ${Math.round(dur)} s y tu cuenta admite como máximo ${ttInfo.max_duration} s en TikTok.</span>`);
    }
  } else {
    notes.push("El vídeo llegará a tu bandeja de TikTok. Abre la app (verás una notificación) para editarlo y publicarlo tú.");
  }
  box.querySelector("[data-tt-note]").innerHTML = notes.join("<br>");
  box.querySelector("[data-tt-consent]").innerHTML = direct && branded
    ? `Al publicar, aceptas la <a href="${TT_BRANDED}" target="_blank" rel="noopener">Política de contenido de marca</a> y la <a href="${TT_MUSIC}" target="_blank" rel="noopener">Confirmación de uso de música</a> de TikTok.`
    : `Al publicar, aceptas la <a href="${TT_MUSIC}" target="_blank" rel="noopener">Confirmación de uso de música</a> de TikTok.`;
}

/** Ajustes de TikTok para enviar. Devuelve {opciones} o {error}. Sin TikTok elegido: {opciones: {}}. */
function ttOptions(scope) {
  if (!ttSelected(scope) || !ttConnected()) return { opciones: {} };
  const box = $(TT[scope].box);
  if (!ttInfo) return { error: "TikTok: no se pudo consultar tu cuenta. Pulsa «Volver a intentar» en Ajustes de TikTok." };
  const q = (k) => box.querySelector(`[data-tt="${k}"]`);
  const modo = box.querySelector(`input[name=tt-modo-${scope}]:checked`)?.value || "directo";
  const t = { modo };
  if (scope === "single" && $("preview").duration) t.duracion = $("preview").duration;
  if (modo === "directo") {
    if (!q("privacidad").value) return { error: "TikTok: elige quién puede ver el vídeo." };
    const comercial = q("comercial").checked;
    if (comercial && !q("tu_marca").checked && !q("contenido_marca").checked) {
      return { error: "TikTok: indica si el contenido comercial es de tu marca, de marca de un tercero o ambas." };
    }
    if (ttInfo.max_duration && t.duracion > ttInfo.max_duration + 0.5) {
      return { error: `TikTok: el vídeo dura más de ${ttInfo.max_duration} s, el máximo de tu cuenta.` };
    }
    Object.assign(t, {
      privacidad: q("privacidad").value, comentarios: q("comentarios").checked, duo: q("duo").checked,
      pegar: q("pegar").checked, comercial, tu_marca: comercial && q("tu_marca").checked,
      contenido_marca: comercial && q("contenido_marca").checked,
    });
  }
  return { opciones: { tiktok: t } };
}

for (const scope of Object.keys(TT)) {
  const box = $(TT[scope].box);
  box.addEventListener("change", (e) => {
    if (e.target.name === `tt-modo-${scope}`) store.set("ttModo", e.target.value);
    updateTT(scope);
  });
  box.addEventListener("click", async (e) => {
    if (e.target.matches("[data-tt-reload]")) { await ttLoadInfo(true); renderTT(scope); }
  });
}

// ---------- Vídeo ----------
// En el celular, "accept=video/*" abre la galería, que cambia el nombre del archivo por un número.
// Sin ese filtro se abre el gestor de archivos (que conserva el nombre y suele mostrar Google Drive).
if (/Android|iPhone|iPad|iPod/i.test(navigator.userAgent)) {
  ["video", "bulkVideos"].forEach((id) => $(id).removeAttribute("accept"));
}

function setVideo(file) {
  if (!file || !(file.type.startsWith("video/") || /\.(mp4|mov|m4v|webm|mkv|avi)$/i.test(file.name))) {
    showMsg("Ese archivo no es un vídeo.", "err"); return;
  }
  videoFile = file;
  const prev = $("preview");
  if (prev.src) URL.revokeObjectURL(prev.src);
  prev.src = URL.createObjectURL(file);
  prev.hidden = false;
  $("dropText").hidden = true;
  $("fileName").textContent = `${file.name} · ${(file.size / 1048576).toFixed(1)} MB`;
  if (!$("title").value) $("title").value = file.name.replace(/\.[^.]+$/, "").slice(0, 100);
  updateCounters();
}
$("video").addEventListener("change", (e) => setVideo(e.target.files[0]));
const drop = $("drop");
["dragenter", "dragover"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("over"); }));
["dragleave", "drop"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
drop.addEventListener("drop", (e) => setVideo(e.dataTransfer.files[0]));
$("preview").addEventListener("loadedmetadata", () => updateTT("single"));
$("preview").addEventListener("mouseenter", (e) => e.target.play());
$("preview").addEventListener("mouseleave", (e) => e.target.pause());

// ---------- Miniatura de YouTube ----------
const THUMB_MAX = 2 * 1024 * 1024;  // límite de YouTube
const isImage = (f) => /^image\/(jpeg|png)$/.test(f.type) || /\.(jpe?g|png)$/i.test(f.name);
const ytSelected = (name) => [...document.querySelectorAll(`input[name=${name}]:checked`)].some((i) => i.value.split("|")[0] === "youtube");
let thumbFile = null;

function updateThumbBox() { $("thumbBox").hidden = !ytSelected("platforms"); }

function setThumb(file) {
  if (file && !isImage(file)) return showMsg("La miniatura debe ser una imagen JPG o PNG.", "err");
  if (file && file.size > THUMB_MAX) {
    return showMsg(`La miniatura pesa ${(file.size / 1048576).toFixed(1)} MB; YouTube admite como máximo 2 MB.`, "err");
  }
  thumbFile = file || null;
  const img = $("thumbPreview");
  if (img.src) URL.revokeObjectURL(img.src);
  if (thumbFile) img.src = URL.createObjectURL(thumbFile); else img.removeAttribute("src");
  img.hidden = !thumbFile;
  $("thumbText").hidden = !!thumbFile;
  $("thumbRemove").hidden = !thumbFile;
  $("thumbName").textContent = thumbFile ? `${thumbFile.name} · ${(thumbFile.size / 1048576).toFixed(2)} MB` : "";
  if (!thumbFile) $("thumbInput").value = "";
  else if ($("msg").textContent.startsWith("La miniatura")) showMsg("");
}
$("thumbInput").addEventListener("change", (e) => setThumb(e.target.files[0]));
const thumbDrop = $("thumbDrop");
["dragenter", "dragover"].forEach((ev) => thumbDrop.addEventListener(ev, (e) => { e.preventDefault(); thumbDrop.classList.add("over"); }));
["dragleave", "drop"].forEach((ev) => thumbDrop.addEventListener(ev, (e) => { e.preventDefault(); thumbDrop.classList.remove("over"); }));
thumbDrop.addEventListener("drop", (e) => setThumb(e.dataTransfer.files[0]));
$("thumbRemove").addEventListener("click", () => setThumb(null));

// ---------- Programar ----------
document.querySelectorAll("input[name=when]").forEach((r) => r.addEventListener("change", () => {
  const later = document.querySelector("input[name=when]:checked").value === "later";
  $("scheduledAt").hidden = !later;
  if (later && !$("scheduledAt").value) {
    const d = new Date(Date.now() + 60 * 60 * 1000);
    d.setMinutes(0, 0, 0);
    $("scheduledAt").value = localIso(d);
  }
}));
function localIso(d) {
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

// ---------- Enviar ----------
function showMsg(text, kind = "") { $("msg").textContent = text; $("msg").className = `msg ${kind}`; }

$("form").addEventListener("submit", (e) => {
  e.preventDefault();
  const selected = [...document.querySelectorAll("input[name=platforms]:checked")].map((i) => i.value);
  if (!videoFile) return showMsg("Elige un vídeo.", "err");
  if (!$("title").value.trim()) return showMsg("Escribe un título.", "err");
  if (!selected.length) return showMsg("Elige al menos una red.", "err");
  const over = overLimit();
  if (over.length) return showMsg(`El texto es demasiado largo para: ${over.map((p) => p.name).join(", ")}.`, "err");
  const later = document.querySelector("input[name=when]:checked").value === "later";
  if (later && !$("scheduledAt").value) return showMsg("Elige fecha y hora.", "err");
  const tt = ttOptions("single");
  if (tt.error) return showMsg(tt.error, "err");

  const fd = new FormData();
  fd.append("video", videoFile);
  fd.append("title", $("title").value.trim());
  fd.append("description", $("description").value);
  fd.append("hashtags", $("hashtags").value);
  selected.forEach((p) => fd.append("platforms", p));
  if (later) fd.append("scheduled_at", $("scheduledAt").value);
  fd.append("opciones", JSON.stringify(tt.opciones));
  if (thumbFile && ytSelected("platforms")) fd.append("thumbnail", thumbFile);

  const xhr = new XMLHttpRequest();
  xhr.open("POST", "/api/publicaciones");
  xhr.upload.onprogress = (ev) => {
    if (ev.lengthComputable) $("progressBar").style.width = `${(ev.loaded / ev.total) * 100}%`;
  };
  xhr.onload = () => {
    $("submit").disabled = false;
    $("progress").hidden = true;
    let data = {};
    try { data = JSON.parse(xhr.responseText); } catch {}
    if (xhr.status === 201) {
      showMsg(later
        ? "Programado. Facebook y YouTube lo guardan en sus servidores; las demás redes (TikTok incluido) se publican a esa hora si la app está abierta."
        : "¡En cola! Mira el historial.", "ok");
      resetForm();
      refreshHistory();
    } else {
      showMsg(data.error || `Error ${xhr.status}`, "err");
    }
  };
  xhr.onerror = () => { $("submit").disabled = false; $("progress").hidden = true; showMsg("No se pudo conectar con la app.", "err"); };
  $("submit").disabled = true;
  $("progress").hidden = false;
  $("progressBar").style.width = "0";
  showMsg("Subiendo vídeo…");
  xhr.send(fd);
});

function resetForm() {
  videoFile = null;
  $("video").value = "";
  const prev = $("preview");
  if (prev.src) URL.revokeObjectURL(prev.src);
  prev.removeAttribute("src"); prev.hidden = true;
  $("dropText").hidden = false;
  $("fileName").textContent = "";
  ["title", "description", "hashtags"].forEach((id) => ($(id).value = ""));
  setThumb(null);
  updateCounters();
  renderTT("single");  // la privacidad de TikTok se elige de nuevo en cada vídeo
}

// ---------- Historial ----------
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const nameOf = (key, account) =>
  platforms.find((p) => p.key === key && (!account || p.account === account))?.name
  || platforms.find((p) => p.key === key)?.name || key;
const fmtDate = (s) => new Date(s).toLocaleString("es", { dateStyle: "medium", timeStyle: "short" });

// El Historial puede tener cientos de vídeos: no se carga ninguno hasta que lo tocas,
// solo se dibujan las tarjetas que cambian y se muestran de PAGE_SIZE en PAGE_SIZE.
const PAGE_SIZE = 20;
let historyShown = PAGE_SIZE;
let historyPosts = [];
const postCards = new Map();  // id -> { el, info, html }

function postInfoHtml(post, now) {
  const scheduled = post.scheduled_at && post.scheduled_at > now;
  const meta = post.scheduled_at
    ? `${scheduled ? "Programado para" : "Programado:"} ${fmtDate(post.scheduled_at)}`
    : `Creado ${fmtDate(post.created_at)}`;
  const targets = post.targets.map((t) => {
    let status = t.status;
    if (t.status === "pendiente" && scheduled) status = "programado";      // espera a que la laptop lo publique
    if (t.status === "programado") status = scheduled ? "programado_red" : "publicado"; // la red lo publica sola
    if (t.status === "en_nube" && !scheduled) status = "nube_publicando";               // ya es la hora: la nube trabaja
    let extra = "";
    if (status === "publicado" && t.url) {
      extra = `<a href="${esc(t.url)}" target="_blank" rel="noopener">Ver ↗</a>${t.simulated ? '<span class="sim">(simulado)</span>' : ""}`;
    }
    if (t.status === "error") {
      extra = `<button class="ghost" data-retry="${t.id}">Reintentar</button><span class="errtext">${esc(t.error)}</span>`;
    }
    if (t.notes) extra += `<span class="note">ℹ ${esc(t.notes)}</span>`;
    return `<div class="target"><span class="dot ${esc(t.platform)}"></span><span class="pname">${esc(nameOf(t.platform, t.account))}</span>
      <span class="badge ${status}">${STATUS_LABEL[status]}</span>${extra}</div>`;
  }).join("");
  return `<div class="post-head"><h3>${esc(post.title)}</h3><button class="ghost" data-delete="${post.id}">Borrar</button></div>
    <p class="post-meta">${esc(meta)}</p>
    <div class="targets">${targets}</div>`;
}

function postCard(post) {
  let card = postCards.get(post.id);
  if (!card) {
    const el = document.createElement("article");
    el.className = "post";
    const thumb = document.createElement("button");
    thumb.type = "button";
    thumb.className = "thumb";
    thumb.dataset.video = post.video_file;
    thumb.title = "Ver el vídeo";
    thumb.innerHTML = "<span>▶</span>";
    const info = document.createElement("div");
    el.append(thumb, info);
    card = { el, info, html: "" };
    postCards.set(post.id, card);
  }
  return card;
}

function renderHistory(posts) {
  historyPosts = posts;
  const box = $("history");
  if (!posts.length) {
    postCards.clear();
    box.innerHTML = `<p class="empty">Aún no hay publicaciones. Sube tu primer vídeo.</p>`;
    return;
  }
  const now = localIso(new Date());
  const visible = posts.slice(0, historyShown);
  const keep = new Set(visible.map((p) => p.id));
  for (const [id, card] of postCards) {
    if (!keep.has(id)) { card.el.remove(); postCards.delete(id); }
  }
  box.querySelector(".empty")?.remove();
  let prev = null;
  for (const post of visible) {
    const card = postCard(post);
    const html = postInfoHtml(post, now);
    if (html !== card.html) { card.info.innerHTML = html; card.html = html; }  // solo lo que cambió
    const want = prev ? prev.nextSibling : box.firstChild;
    if (want !== card.el) box.insertBefore(card.el, want);
    prev = card.el;
  }
  let more = box.querySelector(".more");
  const left = posts.length - visible.length;
  if (left > 0) {
    if (!more) { more = document.createElement("button"); more.type = "button"; more.className = "ghost more"; }
    more.textContent = `Ver ${Math.min(PAGE_SIZE, left)} más (quedan ${left})`;
    box.append(more);
  } else more?.remove();
}

async function refreshHistory() {
  try {
    const res = await fetch("/api/publicaciones");
    const text = await res.text();
    if (text !== lastHistoryJson) {
      lastHistoryJson = text;
      renderHistory(JSON.parse(text));
    }
  } catch { /* la app puede estar cerrándose */ }
}

$("history").addEventListener("click", async (e) => {
  if (e.target.closest(".more")) { historyShown += PAGE_SIZE; renderHistory(historyPosts); return; }
  const thumb = e.target.closest(".thumb");
  if (thumb) {  // el vídeo se carga solo ahora, al tocarlo
    const v = document.createElement("video");
    v.src = `/videos/${encodeURIComponent(thumb.dataset.video)}`;
    v.controls = true; v.autoplay = true; v.playsInline = true;
    thumb.replaceWith(v);
    return;
  }
  const retry = e.target.closest("[data-retry]");
  const del = e.target.closest("[data-delete]");
  if (retry) {
    await fetch(`/api/destinos/${retry.dataset.retry}/reintentar`, { method: "POST" });
    refreshHistory();
  }
  if (del && confirm("¿Borrar esta publicación y su vídeo de la app?\n\nLo que está «En la nube» se cancela. No se borra de las redes donde ya se publicó, ni se cancela en las redes donde ya quedó «Programado en la red» (eso se cancela desde Meta Business Suite o YouTube Studio).")) {
    const res = await fetch(`/api/publicaciones/${del.dataset.delete}`, { method: "DELETE" });
    if (!res.ok) alert((await res.json()).error);
    refreshHistory();
  }
});

// ---------- Conexiones ----------
const SOON = [
  ["threads", "Threads", "Fase 2 · pendiente"],
];

let fbReconnect = false;

const badge = (on) => `<span class="badge ${on ? "publicado" : "pendiente"}">${on ? "Conectado" : "Sin conectar"}</span>`;

async function renderConnections() {
  const c = await (await fetch("/api/conexiones")).json();
  const fb = c.facebook;
  const ig = c.instagram;
  let html = `<section class="conn">
    <div class="conn-head"><span class="dot facebook"></span><strong>Facebook (Página)</strong>${badge(fb.connected)}</div>`;
  if (fb.connected && !fbReconnect) {
    html += `<p>Publicando como Reels en: <strong>${esc(fb.page_name)}</strong></p>
      <div><button class="ghost" id="fbReconnect">Volver a conectar (nuevos permisos)</button>
      <button class="ghost" data-disconnect="facebook">Desconectar</button></div>`;
  } else {
    html += `<p class="help">Copia estos datos de tu app en
        <a href="https://developers.facebook.com/apps" target="_blank" rel="noopener">developers.facebook.com</a>.
        El token se obtiene en el <a href="https://developers.facebook.com/tools/explorer/" target="_blank" rel="noopener">Explorador de la Graph API</a>.</p>
      <label class="field"><span>Identificador de la app (App ID)</span><input id="fbAppId" autocomplete="off"></label>
      <label class="field"><span>Clave secreta de la app</span><input id="fbSecret" type="password" autocomplete="off"></label>
      <label class="field"><span>Token de acceso de usuario</span><input id="fbToken" type="password" autocomplete="off"></label>
      <button type="button" id="fbFind">Buscar mis Páginas</button>
      <div id="fbPages"></div>
      <p class="msg" id="fbMsg"></p>`;
  }
  html += `</section>`;
  html += `<section class="conn">
    <div class="conn-head"><span class="dot instagram"></span><strong>Instagram</strong>${badge(ig.connected)}</div>`;
  html += ig.connected
    ? `<p>Publicando Reels en: <strong>@${esc(ig.username)}</strong></p>
       <div><button class="ghost" data-disconnect="instagram">Desconectar</button></div>`
    : `<p class="help">Se conecta junto con tu Página de Facebook. Activa los permisos
       <code>instagram_basic</code> e <code>instagram_content_publish</code> en tu app, genera un token nuevo
       y pulsa «Volver a conectar» en Facebook.</p>`;
  html += `</section>`;
  const yt = c.youtube;
  html += `<section class="conn">
    <div class="conn-head"><span class="dot youtube"></span><strong>YouTube</strong>${badge(yt.connected)}</div>`;
  html += yt.accounts.map((a) => `<div class="account"><span>📺</span><strong>${esc(a.title)}</strong>
       <button class="ghost" data-disconnect="youtube" data-account="${esc(a.id)}">Desconectar</button></div>`).join("");
  html += yt.has_client
    ? `<div><button type="button" id="ytConnect">${yt.connected ? "Conectar otro canal" : "Conectar con Google"}</button></div>
       <p class="help">En la ventana de Google puedes elegir «Usar otra cuenta» para un canal de otro Gmail.</p>
       <p class="msg" id="ytMsg"></p>`
    : `<p class="help">Copia el ID de cliente y el secreto de tu proyecto en
         <a href="https://console.cloud.google.com/auth/clients" target="_blank" rel="noopener">Google Cloud → Clientes</a>
         (tipo «App de escritorio»).</p>
       <label class="field"><span>ID de cliente</span><input id="ytClientId" autocomplete="off"></label>
       <label class="field"><span>Secreto del cliente</span><input id="ytSecret" type="password" autocomplete="off"></label>
       <button type="button" id="ytConnect">Conectar con Google</button>
       <p class="msg" id="ytMsg"></p>`;
  html += `</section>`;
  const tk = c.tiktok;
  html += `<section class="conn">
    <div class="conn-head"><span class="dot tiktok"></span><strong>TikTok</strong>${badge(tk.connected)}</div>`;
  if (tk.connected) {
    html += `<div class="account">${tk.avatar ? `<img src="${esc(tk.avatar)}" alt="" style="width:28px;height:28px;border-radius:50%">` : "<span>🎵</span>"}
        <strong>${esc(tk.display_name || "Cuenta de TikTok")}${tk.username ? ` · @${esc(tk.username)}` : ""}</strong>
        <button class="ghost" data-disconnect="tiktok">Desconectar</button></div>
      <p class="help">Para pasar del Sandbox a las claves de producción: Desconectar y volver a conectar con las claves nuevas.</p>`;
  } else {
    html += `<p class="help">Copia el Client Key y el Client Secret de tu app en
        <a href="https://developers.tiktok.com/apps" target="_blank" rel="noopener">developers.tiktok.com</a>
        (mientras pruebas, los del <strong>Sandbox</strong>). En Login Kit, la Redirect URI debe ser
        <code>${esc(tk.redirect_uri)}</code>.</p>
      <label class="field"><span>Client Key</span><input id="ttClientKey" autocomplete="off" ${tk.has_client ? 'placeholder="(guardado)"' : ""}></label>
      <label class="field"><span>Client Secret</span><input id="ttSecret" type="password" autocomplete="off" ${tk.has_client ? 'placeholder="(guardado)"' : ""}></label>
      <button type="button" id="ttConnect">Conectar con TikTok</button>
      <p class="msg" id="ttMsg"></p>`;
  }
  html += `</section>`;
  html += nubeHtml(c.nube, ig);
  const acc = await (await fetch("/api/acceso")).json();
  html += `<section class="conn">
    <div class="conn-head"><span>📱</span><strong>Acceso desde el celular</strong>
      <span class="badge ${acc.pin_set ? "publicado" : "pendiente"}">${acc.pin_set ? "Activado" : "Desactivado"}</span></div>
    ${acc.pin_set
      ? `<p>Con el celular en el mismo Wi-Fi, abre:<br>${acc.urls.map((u) => `<strong>${esc(u)}</strong>`).join("<br>") || "(no encuentro la dirección de red de la laptop)"}</p>
         <p class="help">Te pedirá el PIN una vez. La laptop debe estar encendida con el Publicador abierto.</p>`
      : `<p class="help">Crea un PIN para poder abrir el Publicador desde tu celular en el mismo Wi-Fi.</p>`}
    <label class="field"><span>${acc.pin_set ? "Cambiar PIN" : "Nuevo PIN"} <small>(4 a 32 caracteres)</small></span>
      <input id="pinInput" type="password" inputmode="numeric" autocomplete="new-password"></label>
    <div><button type="button" id="pinSave">${acc.pin_set ? "Cambiar PIN" : "Activar con este PIN"}</button>
      ${acc.pin_set ? `<button type="button" class="ghost" id="pinRemove">Desactivar acceso</button>` : ""}</div>
    <p class="msg" id="pinMsg"></p></section>`;
  html += SOON.map(([key, name, phase]) => `<section class="conn soon">
    <div class="conn-head"><span class="dot ${key}"></span><strong>${name}</strong>
    <span class="badge pendiente">${phase}</span></div></section>`).join("");
  $("connBody").innerHTML = html;
  nubeSalud();
}

// ---------- Nube (Cloudflare): Instagram se publica aunque la laptop esté apagada ----------
let nubeEditar = false;

function nubeHtml(n, ig) {
  let html = `<section class="conn">
    <div class="conn-head"><span>☁</span><strong>Nube · publicar con la laptop apagada</strong>
      <span class="badge ${n.configurada ? "publicado" : "pendiente"}">${n.configurada ? "Configurada" : "Sin configurar"}</span></div>`;
  if (!n.configurada || nubeEditar) {
    html += `<p class="help">Instagram no permite programar: sin la nube, lo publica esta laptop a la hora y tiene que estar encendida.
        Con tu Worker de Cloudflare (carpeta <code>nube/</code> del proyecto) lo publica la nube.</p>
      <label class="field"><span>Dirección de la nube</span><input id="nubeUrl" autocomplete="off" placeholder="https://publicador.tudominio.com" value="${esc(n.url || "")}"></label>
      <label class="field"><span>Clave de la nube</span><input id="nubeClave" type="password" autocomplete="off" ${n.configurada ? 'placeholder="(guardada; déjalo vacío para no cambiarla)"' : ""}></label>
      <div><button type="button" id="nubeGuardar">Guardar y probar</button>
        ${nubeEditar ? '<button type="button" class="ghost" id="nubeCancelar">Cancelar</button>' : ""}</div>
      <p class="msg" id="nubeMsg"></p></section>`;
    return html;
  }
  const on = n.redes.includes("instagram");
  html += `<p>Dirección: <strong>${esc(n.url)}</strong></p>
    <p class="help" id="nubeSalud">Comprobando la nube…</p>
    <label class="platform"><input type="checkbox" id="nubeInstagram" ${on ? "checked" : ""} ${ig.connected ? "" : "disabled"}>
      <span>Instagram: las publicaciones programadas (con 20 min o más de antelación) se envían a la nube</span></label>
    ${ig.connected ? "" : '<p class="help">Conecta primero Instagram (con tu Página de Facebook).</p>'}
    <p class="help">TikTok: se podrá activar cuando TikTok apruebe tu app (ahora solo publica en privado o como borrador).
      YouTube y Facebook no la necesitan: ya guardan la programación en sus servidores.</p>
    <div><button type="button" class="ghost" id="nubeEditar">Cambiar dirección o clave</button></div>
    <p class="msg" id="nubeMsg"></p></section>`;
  return html;
}

async function nubeSalud() {
  const el = $("nubeSalud");
  if (!el) return;
  const res = await fetch("/api/conexiones/nube/salud");
  const d = await res.json();
  if (!$("nubeSalud")) return;
  if (!res.ok) { el.textContent = `⚠ ${d.error}`; el.className = "msg err"; return; }
  const gb = (b) => (b / 1e9).toFixed(2).replace(".", ",");
  el.textContent = `✓ Conectada · ${gb(d.usado)} GB de ${gb(d.tope)} GB usados`
    + (d.simulacion ? " · MODO SIMULACIÓN (no publica de verdad)" : "")
    + (d.cuentas.length ? ` · cuentas en la nube: ${d.cuentas.join(", ")}` : "");
  el.className = "help";
}

$("connBody").addEventListener("click", async (e) => {
  const msg = (t, k = "") => { const m = $("nubeMsg"); if (m) { m.textContent = t; m.className = `msg ${k}`; } };
  if (e.target.id === "nubeEditar") { nubeEditar = true; await renderConnections(); }
  if (e.target.id === "nubeCancelar") { nubeEditar = false; await renderConnections(); }
  if (e.target.id === "nubeGuardar") {
    e.target.disabled = true;
    msg("Probando la conexión con la nube…");
    const res = await fetch("/api/conexiones/nube", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url: $("nubeUrl").value, clave: $("nubeClave").value }),
    });
    const d = await res.json();
    e.target.disabled = false;
    if (!res.ok) return msg(d.error, "err");
    nubeEditar = false;
    await renderConnections();
  }
});

$("connBody").addEventListener("change", async (e) => {
  if (e.target.id !== "nubeInstagram") return;
  const box = e.target;
  box.disabled = true;
  const m = $("nubeMsg");
  m.textContent = box.checked ? "Enviando la conexión de Instagram a la nube (va cifrada)…" : "Quitando Instagram de la nube…";
  m.className = "msg";
  const res = await fetch("/api/conexiones/nube/instagram", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ activar: box.checked }),
  });
  const d = await res.json();
  box.disabled = false;
  if (!res.ok) { box.checked = !box.checked; m.textContent = d.error; m.className = "msg err"; return; }
  m.textContent = box.checked ? "Listo: Instagram se publicará desde la nube." : "Instagram vuelve a publicarse desde la laptop.";
  m.className = "msg ok";
  nubeSalud();
});

function connMsg(text, kind = "") { const el = $("fbMsg"); if (el) { el.textContent = text; el.className = `msg ${kind}`; } }

$("connBody").addEventListener("click", async (e) => {
  if (e.target.id === "fbFind") {
    e.target.disabled = true;
    connMsg("Consultando a Meta…");
    const res = await fetch("/api/conexiones/facebook/paginas", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ app_id: $("fbAppId").value, app_secret: $("fbSecret").value, user_token: $("fbToken").value }),
    });
    const data = await res.json();
    e.target.disabled = false;
    if (!res.ok) return connMsg(data.error, "err");
    connMsg("");
    $("fbPages").innerHTML = `<label class="field"><span>Elige la Página donde publicar</span>
      <select id="fbPage">${data.map((p) => `<option value="${esc(p.id)}">${esc(p.name)}${p.instagram ? ` + Instagram @${esc(p.instagram)}` : " (sin Instagram vinculado)"}</option>`).join("")}</select></label>
      <button type="button" id="fbConnect">Conectar esta Página</button>`;
  }
  if (e.target.id === "fbConnect") {
    const res = await fetch("/api/conexiones/facebook", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ page_id: $("fbPage").value }),
    });
    const data = await res.json();
    if (!res.ok) return connMsg(data.error, "err");
    fbReconnect = false;
    if (data.aviso) alert(data.aviso);
    await renderConnections();
    loadPlatforms();
  }
  if (e.target.id === "ytConnect") {
    const msg = (t, k = "") => { $("ytMsg").textContent = t; $("ytMsg").className = `msg ${k}`; };
    const before = (await (await fetch("/api/conexiones")).json()).youtube.accounts.map((a) => a.id).join();
    const res = await fetch("/api/conexiones/youtube/iniciar", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ client_id: $("ytClientId")?.value || "", client_secret: $("ytSecret")?.value || "" }),
    });
    const data = await res.json();
    if (!res.ok) return msg(data.error, "err");
    window.open(data.auth_url, "_blank");
    msg("Se abrió Google en otra pestaña. Elige la cuenta del canal y acepta; esta ventana se actualizará sola.");
    const until = Date.now() + 5 * 60 * 1000;
    const timer = setInterval(async () => {
      const c = await (await fetch("/api/conexiones")).json();
      const changed = c.youtube.accounts.map((a) => a.id).join() !== before;
      if (changed || Date.now() > until || !$("connDialog").open) {
        clearInterval(timer);
        if (changed) { await renderConnections(); loadPlatforms(); }
      }
    }, 3000);
  }
  if (e.target.id === "ttConnect") {
    const msg = (t, k = "") => { $("ttMsg").textContent = t; $("ttMsg").className = `msg ${k}`; };
    const res = await fetch("/api/conexiones/tiktok/iniciar", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ client_key: $("ttClientKey").value, client_secret: $("ttSecret").value }),
    });
    const data = await res.json();
    if (!res.ok) return msg(data.error, "err");
    window.open(data.auth_url, "_blank");
    msg("Se abrió TikTok en otra pestaña. Inicia sesión y acepta los permisos; esta ventana se actualizará sola.");
    const until = Date.now() + 5 * 60 * 1000;
    const timer = setInterval(async () => {
      const c = await (await fetch("/api/conexiones")).json();
      if (c.tiktok.connected || Date.now() > until || !$("connDialog").open) {
        clearInterval(timer);
        if (c.tiktok.connected) { await renderConnections(); loadPlatforms(); }
      }
    }, 3000);
  }
  if (e.target.id === "pinSave") {
    const res = await fetch("/api/acceso/pin", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ pin: $("pinInput").value }),
    });
    const data = await res.json();
    if (!res.ok) { $("pinMsg").textContent = data.error; $("pinMsg").className = "msg err"; return; }
    await renderConnections();
    $("pinMsg").textContent = "PIN guardado."; $("pinMsg").className = "msg ok";
  }
  if (e.target.id === "pinRemove" && confirm("¿Desactivar el acceso desde el celular? Los dispositivos conectados saldrán.")) {
    await fetch("/api/acceso/pin", { method: "DELETE" });
    await renderConnections();
  }
  if (e.target.id === "fbReconnect") {
    fbReconnect = true;
    await renderConnections();
  }
  const disc = e.target.closest("[data-disconnect]");
  if (disc && confirm("¿Desconectar? Las publicaciones pendientes en ese destino darán error hasta que lo vuelvas a conectar.")) {
    const qs = disc.dataset.account ? `?account=${encodeURIComponent(disc.dataset.account)}` : "";
    await fetch(`/api/conexiones/${disc.dataset.disconnect}${qs}`, { method: "DELETE" });
    await renderConnections();
    loadPlatforms();
  }
});

$("openConn").addEventListener("click", async () => { await renderConnections(); $("connDialog").showModal(); });
$("closeConn").addEventListener("click", () => { fbReconnect = false; $("connDialog").close(); });

// ---------- Pestañas ----------
function showTab(name) {
  document.querySelectorAll(".tab").forEach((t) => t.setAttribute("aria-selected", String(t.dataset.tab === name)));
  $("view-single").hidden = name !== "single";
  $("view-bulk").hidden = name !== "bulk";
  store.set("pestana", name);
}
document.querySelectorAll(".tab").forEach((t) => t.addEventListener("click", () => showTab(t.dataset.tab)));
showTab(store.get("pestana", "single"));

// ---------- Subida masiva ----------
let bulkVideos = [];
let bulkThumbs = [];  // imágenes para las miniaturas de YouTube (archivos o {name, size, drivePath})
let bulkSheetFile = null;
let bulkRows = [];
let bulkSending = false;

const naturalSort = (a, b) => a.name.localeCompare(b.name, "es", { numeric: true, sensitivity: "base" });
const baseName = (s) => String(s || "").trim().toLowerCase().replace(/\.[a-z0-9]{2,4}$/, "");
const ymd = (d) => localIso(d).slice(0, 10);

(function initBulkDefaults() {
  const d = new Date(); d.setDate(d.getDate() + 1);
  $("bulkStart").value = ymd(d);
  $("bulkTimes").value = store.get("horasMasiva", $("bulkTimes").value);
})();

function wireDrop(zone, input, onFiles) {
  input.addEventListener("change", () => onFiles([...input.files]));
  ["dragenter", "dragover"].forEach((ev) => zone.addEventListener(ev, (e) => { e.preventDefault(); zone.classList.add("over"); }));
  ["dragleave", "drop"].forEach((ev) => zone.addEventListener(ev, (e) => { e.preventDefault(); zone.classList.remove("over"); }));
  zone.addEventListener("drop", (e) => onFiles([...e.dataTransfer.files]));
}

wireDrop($("bulkDrop"), $("bulkVideos"), (files) => {
  const videos = files.filter((f) => f.type.startsWith("video/") || /\.(mp4|mov|m4v|webm|mkv|avi)$/i.test(f.name));
  const images = files.filter(isImage);
  // Puedes añadir las miniaturas después de los vídeos: si solo sueltas imágenes, los vídeos se mantienen.
  if (videos.length) setBulkVideos(videos, "", images);
  else if (images.length) setBulkVideos(bulkVideos, bulkVideosLabel, images);
});
wireDrop($("sheetDrop"), $("bulkSheet"), (files) => {
  bulkSheetFile = files.find((f) => /\.(xlsx|xlsm|csv)$/i.test(f.name)) || null;
  $("sheetText").textContent = bulkSheetFile ? bulkSheetFile.name : "Arrastra aquí tu Excel o CSV";
  if (bulkSheetFile) { $("sheetUrl").value = ""; store.set("sheetUrl", ""); }  // se usa el archivo
});
// El enlace del Sheet se recuerda para la próxima vez.
$("sheetUrl").value = store.get("sheetUrl", "");
$("sheetUrl").addEventListener("input", () => {
  store.set("sheetUrl", $("sheetUrl").value.trim());
  if ($("sheetUrl").value.trim() && bulkSheetFile) {  // se usa el enlace
    bulkSheetFile = null; $("bulkSheet").value = "";
    $("sheetText").textContent = "Arrastra aquí tu Excel o CSV";
  }
});
$("bulkPlatforms").addEventListener("change", () => {
  store.set("destinosMasiva", bulkDestinations());
  renderTT("bulk");
  if (bulkRows.length) renderBulkTable();
});
$("bulkTimes").addEventListener("change", () => store.set("horasMasiva", $("bulkTimes").value));

// ---------- Carpeta entera del ordenador ----------
// Como con Drive: se toman todos los vídeos e imágenes de la carpeta (no los de sus subcarpetas).
// El navegador pide confirmar la subida de los archivos; los móviles no permiten elegir carpetas.
const isVideo = (f) => f.type.startsWith("video/") || /\.(mp4|mov|m4v|webm|mkv|avi)$/i.test(f.name);
if (/Android|iPhone|iPad|iPod/i.test(navigator.userAgent) || !("webkitdirectory" in $("localFolder"))) $("openLocal").hidden = true;
$("openLocal").addEventListener("click", () => $("localFolder").click());
$("localFolder").addEventListener("change", () => {
  const files = [...$("localFolder").files].filter((f) => (f.webkitRelativePath || f.name).split("/").length <= 2);
  const folder = (files[0]?.webkitRelativePath || "").split("/")[0] || "Carpeta";
  const videos = files.filter(isVideo);
  $("localFolder").value = "";
  if (!videos.length) return bulkMsg(`La carpeta «${folder}» no tiene vídeos (las subcarpetas no se miran).`, "err");
  bulkMsg("");
  setBulkVideos(videos, `📁 ${folder}`, files.filter(isImage));
});

// ---------- Vídeos desde Google Drive (leídos en la laptop) ----------
let drivePath = "";
let driveListing = null;

let bulkVideosLabel = "";
function setBulkVideos(list, label, thumbs = []) {
  bulkVideos = list.sort(naturalSort);
  bulkVideosLabel = label || "";
  bulkThumbs.forEach((t) => t.url && URL.revokeObjectURL(t.url));
  bulkThumbs = thumbs.map((f) => { if (f instanceof File) f.url = URL.createObjectURL(f); return f; });
  const mb = bulkVideos.reduce((s, f) => s + (f.size || 0), 0) / 1048576;
  const extra = bulkThumbs.length ? ` · ${bulkThumbs.length} ${bulkThumbs.length === 1 ? "miniatura" : "miniaturas"}` : "";
  $("bulkVideosText").textContent = bulkVideos.length
    ? `${label ? label + " · " : ""}${bulkVideos.length} vídeos · ${mb >= 1024 ? (mb / 1024).toFixed(1) + " GB" : mb.toFixed(0) + " MB"}${extra}`
    : bulkThumbs.length ? `${bulkThumbs.length} miniaturas · faltan los vídeos` : "Arrastra aquí todos los vídeos";
}

async function openDriveFolder(path) {
  $("driveMsg").textContent = "Abriendo…"; $("driveMsg").className = "msg";
  const res = await fetch(`/api/drive?path=${encodeURIComponent(path)}`);
  const data = await res.json();
  if (!res.ok) {
    $("driveMsg").textContent = data.error; $("driveMsg").className = "msg err";
    if (path) return openDriveFolder("");  // la carpeta guardada ya no existe: volver al inicio
    return;
  }
  drivePath = data.path; driveListing = data;
  store.set("drivePath", drivePath);
  const parts = drivePath ? drivePath.split("/") : [];
  $("driveCrumbs").innerHTML = `<button data-go="">Drive</button>` + parts.map((p, i) =>
    `<span>›</span><button data-go="${esc(parts.slice(0, i + 1).join("/"))}">${esc(p)}</button>`).join("");
  // Las imágenes que se llaman igual que un vídeo vienen marcadas.
  const videoNames = new Set(data.videos.map((v) => baseName(v.name)));
  $("driveList").innerHTML =
    data.folders.map((f) => `<li><button data-go="${esc((drivePath ? drivePath + "/" : "") + f)}">📁 ${esc(f)}</button></li>`).join("") +
    (data.videos.length > 1
      ? `<li><label class="vid pick all"><input type="checkbox" id="driveAll" checked> <strong>Todos (${data.videos.length})</strong></label></li>` : "") +
    data.videos.map((v, i) => `<li><label class="vid pick"><input type="checkbox" data-v="${i}" checked> 🎬 ${esc(v.name)}</label></li>`).join("") +
    (data.images.length
      ? `<li class="vid sub">Miniaturas de YouTube <small>(marca las que quieras usar)</small></li>` +
        data.images.map((m, i) => `<li><label class="vid pick"><input type="checkbox" data-img="${i}" ${videoNames.has(baseName(m.name)) ? "checked" : ""}>
          <img class="drive-thumb" loading="lazy" src="/api/drive/imagen?path=${encodeURIComponent(`${drivePath}/${m.name}`)}" alt=""> ${esc(m.name)}</label></li>`).join("")
      : "") ||
    `<li class="vid">Carpeta vacía</li>`;
  $("driveMsg").textContent = "";
  updateDriveUse();
}

const driveChecked = () => [...document.querySelectorAll("#driveList input[data-v]:checked")].map((c) => driveListing.videos[+c.dataset.v]);
const driveCheckedImages = () => [...document.querySelectorAll("#driveList input[data-img]:checked")].map((c) => driveListing.images[+c.dataset.img]);

function updateDriveUse() {
  const n = driveListing ? driveChecked().length : 0;
  const total = driveListing ? driveListing.videos.length : 0;
  $("driveUse").disabled = !n;
  const m = driveListing ? driveCheckedImages().length : 0;
  $("driveUse").textContent = !total ? "No hay vídeos en esta carpeta"
    : !n ? "Marca al menos un vídeo"
    : `Usar ${n} ${n === 1 ? "vídeo" : "vídeos"}${m ? ` y ${m} ${m === 1 ? "miniatura" : "miniaturas"}` : ""}`;
  const all = $("driveAll");
  if (all) { all.checked = n === total; all.indeterminate = n > 0 && n < total; }
}

$("driveList").addEventListener("change", (e) => {
  if (e.target.id === "driveAll") {
    document.querySelectorAll("#driveList input[data-v]").forEach((c) => { c.checked = e.target.checked; });
  }
  updateDriveUse();
});

$("openDrive").addEventListener("click", async () => {
  $("driveDialog").showModal();
  await openDriveFolder(store.get("drivePath", ""));
});
$("closeDrive").addEventListener("click", () => $("driveDialog").close());
$("driveDialog").addEventListener("click", (e) => {
  const go = e.target.closest("[data-go]");
  if (go) openDriveFolder(go.dataset.go);
});
$("driveUse").addEventListener("click", () => {
  const folder = drivePath.split("/").at(-1) || "Drive";
  const fromDrive = (f) => ({ name: f.name, size: f.size, drivePath: `${drivePath}/${f.name}` });
  setBulkVideos(driveChecked().map(fromDrive), `📁 ${folder}`, driveCheckedImages().map(fromDrive));
  $("bulkVideos").value = "";
  $("driveDialog").close();
});
// El botón de Drive solo aparece si la laptop tiene Google Drive para escritorio.
fetch("/api/drive").then((r) => { $("openDrive").hidden = !r.ok; }).catch(() => {});

const bulkDestinations = () => [...document.querySelectorAll("input[name=bulkPlatforms]:checked")].map((i) => i.value);
const bulkMsg = (t, k = "") => { $("bulkMsg").textContent = t; $("bulkMsg").className = `msg ${k}`; };

function parseTimes(text) {
  const out = [];
  for (const part of text.split(/[,;\s]+/).filter(Boolean)) {
    const m = part.match(/^(\d{1,2})(?::(\d{2}))?$/);
    if (!m || +m[1] > 23 || +(m[2] || 0) > 59) throw new Error(`Hora «${part}» no válida. Usa el formato 08:00, 14:30…`);
    out.push(`${m[1].padStart(2, "0")}:${m[2] || "00"}`);
  }
  if (!out.length) throw new Error("Escribe al menos una hora de publicación.");
  return [...new Set(out)].sort();
}

// Reparte las filas sin fecha en los huecos libres: día a día, en las horas indicadas.
// Las filas con fecha y hora de la hoja, las editadas a mano y las ya enviadas no se mueven.
// Las filas quitadas (casilla desmarcada) no ocupan hueco.
let bulkSched = null;  // {startDay, times, taken} del último «Preparar tabla»
const fixedWhen = (r) => r.fromSheet || r.manual || r.state !== "listo";

function autoSchedule(rows, startDay, times, taken) {
  const used = new Set(taken);
  rows.forEach((r) => { if ((r.include || r.state !== "listo") && fixedWhen(r) && r.when) used.add(r.when); });
  const minWhen = localIso(new Date(Date.now() + 25 * 60 * 1000));
  const day = new Date(`${startDay}T00:00`);
  let slot = 0;
  const nextFree = () => {
    for (let guard = 0; guard < 365 * 48; guard++) {
      const k = `${ymd(day)}T${times[slot]}`;
      slot++;
      if (slot === times.length) { slot = 0; day.setDate(day.getDate() + 1); }
      if (k >= minWhen && !used.has(k)) return k;
    }
    return "";
  };
  for (const r of rows) {
    if (!r.include || fixedWhen(r)) continue;
    if (r.date) {  // solo fecha: primera hora libre de ese día
      const t = times.find((t) => `${r.date}T${t}` >= minWhen && !used.has(`${r.date}T${t}`));
      if (t) { r.when = `${r.date}T${t}`; used.add(r.when); continue; }
    }
    r.when = nextFree();
    used.add(r.when);
  }
}

$("bulkPrepare").addEventListener("click", async () => {
  $("bulkWarnings").innerHTML = "";
  const dests = bulkDestinations();
  if (!dests.length) return bulkMsg("Elige al menos un destino (paso 1).", "err");
  if (!bulkVideos.length) return bulkMsg("Añade los vídeos (paso 2).", "err");
  let times;
  try { times = parseTimes($("bulkTimes").value); } catch (e) { return bulkMsg(e.message, "err"); }
  if (!$("bulkStart").value) return bulkMsg("Elige el día de inicio (paso 4).", "err");

  const warnings = [];
  let sheetRows = [];
  const sheetUrl = $("sheetUrl").value.trim();
  if (bulkSheetFile || sheetUrl) {
    bulkMsg(sheetUrl ? "Leyendo tu Google Sheet…" : "Leyendo la hoja…");
    let res;
    if (bulkSheetFile) {
      const fd = new FormData(); fd.append("hoja", bulkSheetFile);
      res = await fetch("/api/hoja", { method: "POST", body: fd });
    } else {
      res = await fetch("/api/hoja-enlace", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ url: sheetUrl }),
      });
    }
    const data = await res.json();
    if (!res.ok) return bulkMsg(data.error, "err");
    sheetRows = data.rows;
    warnings.push(...data.warnings);
  }

  // Emparejar filas de la hoja con vídeos: por nombre de archivo, o por orden si la hoja no tiene nombres.
  const byName = new Map(bulkVideos.map((f) => [baseName(f.name), f]));
  const usedFiles = new Set();
  const rows = [];
  const byOrder = sheetRows.length && sheetRows.every((r) => !r.archivo);
  sheetRows.forEach((s, i) => {
    let file = byOrder ? bulkVideos[i] : byName.get(baseName(s.archivo));
    if (file && usedFiles.has(file)) file = null;
    if (!file) {
      warnings.push(byOrder ? `Fila ${s.fila}: hay más filas que vídeos; se ignora.` : `Fila ${s.fila}: no encuentro el vídeo «${s.archivo}» entre los que añadiste.`);
      return;
    }
    usedFiles.add(file);
    const fromSheet = !!(s.fecha && s.hora);
    rows.push({ file, title: s.titulo, description: s.descripcion, hashtags: s.hashtags, date: s.fecha, time: s.hora,
                thumbName: s.miniatura || "", fromSheet, when: fromSheet ? `${s.fecha}T${s.hora}` : "" });
  });
  for (const f of bulkVideos) {
    if (usedFiles.has(f)) continue;
    if (sheetRows.length) warnings.push(`«${f.name}» no aparece en la hoja: se usa el nombre del archivo como título.`);
    rows.push({ file: f, title: f.name.replace(/\.[^.]+$/, "").slice(0, 100), description: "", hashtags: "",
                date: "", time: "", fromSheet: false, when: "" });
  }
  rows.forEach((r) => { r.state = "listo"; r.error = ""; r.include = true; r.manual = false; });

  // Miniaturas: la de la columna «miniatura» de la hoja o, si no, la imagen que se llama igual que el vídeo.
  // Con un solo vídeo y una sola imagen van juntos aunque los nombres no coincidan.
  // Después se puede cambiar a mano en la columna «Miniatura» de la tabla.
  const thumbByName = new Map(bulkThumbs.map((t) => [baseName(t.name), t]));
  const usedThumbs = new Set();
  const onlyPair = rows.length === 1 && bulkThumbs.length === 1 && !rows[0].thumbName;
  rows.forEach((r) => {
    r.thumb = null;
    const t = onlyPair ? bulkThumbs[0] : thumbByName.get(baseName(r.thumbName || r.file.name));
    if (!t) {
      if (r.thumbName) warnings.push(`«${r.file.name}»: no encuentro la miniatura «${r.thumbName}» entre los archivos que añadiste.`);
      return;
    }
    usedThumbs.add(t);
    if (t.size > THUMB_MAX) {
      warnings.push(`La miniatura «${t.name}» pesa ${(t.size / 1048576).toFixed(2)} MB (YouTube admite 2 MB): «${r.file.name}» se sube sin ella.`);
      return;
    }
    r.thumb = t;
  });
  if (bulkThumbs.length) {
    if (!dests.some((d) => d.split("|")[0] === "youtube")) {
      warnings.push("Añadiste miniaturas, pero no elegiste ningún canal de YouTube: solo YouTube las usa.");
    }
    const unused = bulkThumbs.filter((t) => !usedThumbs.has(t));
    if (unused.length && bulkVideos.length) {
      warnings.push(`${unused.length === 1 ? "Esta imagen no se llama" : "Estas imágenes no se llaman"} igual que ningún vídeo: ${unused.map((t) => `«${t.name}»`).join(", ")}. Puedes asignarlas en la columna «Miniatura» de la tabla.`);
    }
  }

  let taken = [];
  if ($("bulkSkipTaken").checked) {
    const qs = dests.map((d) => `destino=${encodeURIComponent(d)}`).join("&");
    taken = await (await fetch(`/api/programados?${qs}`)).json();
  }
  bulkSched = { startDay: $("bulkStart").value, times, taken };
  autoSchedule(rows, bulkSched.startDay, times, taken);

  bulkRows = rows;
  $("bulkWarnings").innerHTML = warnings.map((w) => `<li>${esc(w)}</li>`).join("");
  bulkMsg(`${rows.length} vídeos listos. Revisa la tabla y pulsa «Programar todo».`, "ok");
  renderBulkTable();
  $("bulkTableCard").hidden = false;
  $("bulkTableCard").scrollIntoView({ behavior: "smooth", block: "start" });
});

function rowProblem(r) {
  if (!r.title.trim()) return ["err", "Falta el título"];
  if ([...r.title].length > 100) return ["err", `Título de ${[...r.title].length}/100 caracteres`];
  if (!r.when) return ["err", "Falta fecha y hora"];
  const len = [...[r.description.trim(), r.hashtags.trim()].filter(Boolean).join("\n\n")].length;
  const dests = new Set(bulkDestinations());
  const over = platforms.filter((p) => dests.has(p.value) && p.limit && len > p.limit);
  if (over.length) return ["err", `Texto demasiado largo para ${over.map((p) => p.name).join(", ")} (${len})`];
  const now = localIso(new Date());
  if (r.when <= now) return ["err", "Esa hora ya pasó"];
  if (r.when < localIso(new Date(Date.now() + 20 * 60 * 1000))) return ["warn", "Muy pronto: lo publicará la laptop a esa hora"];
  return ["ok", "Listo"];
}

const activeRows = () => bulkRows.filter((r) => r.state === "listo" && r.include);

function bulkCounts() {
  const counts = { ok: 0, warn: 0, err: 0 };
  activeRows().forEach((r) => counts[rowProblem(r)[0]]++);
  return counts;
}

function renderBulkSummary() {
  const c = bulkCounts();
  const pending = c.ok + c.warn;
  const removed = bulkRows.filter((r) => r.state === "listo" && !r.include).length;
  const whens = activeRows().filter((r) => r.when).map((r) => r.when).sort();
  const days = new Set(whens.map((w) => w.slice(0, 10)));
  $("bulkSummary").textContent = whens.length
    ? `${pending} listos${c.err ? ` · ${c.err} con errores` : ""}${removed ? ` · ${removed} quitados` : ""} · ${days.size} días · del ${fmtDate(whens[0])} al ${fmtDate(whens.at(-1))}`
    : removed ? `${removed} quitados` : "";
  // «Quitar los que no tenían fecha»: solo tiene sentido si hay de los dos tipos.
  const undated = activeRows().filter((r) => !r.fromSheet).length;
  $("bulkOnlyDated").hidden = !(undated && activeRows().some((r) => r.fromSheet));
  $("bulkOnlyDated").textContent = undated === 1
    ? "Quitar el que no tenía fecha y hora en la hoja"
    : `Quitar los ${undated} que no tenían fecha y hora en la hoja`;
  const listos = bulkRows.filter((r) => r.state === "listo");
  const all = $("bulkAll");
  if (all) {
    all.checked = listos.length > 0 && listos.every((r) => r.include);
    all.indeterminate = listos.some((r) => r.include) && !all.checked;
    all.disabled = !listos.length || bulkSending;
  }
  $("bulkSend").textContent = `Programar todo (${pending})`;
  $("bulkSend").disabled = bulkSending || !pending || c.err > 0;
  if (c.err && !bulkSending) $("bulkSendMsg").textContent = "Corrige las filas en rojo para poder programar.";
  else if (!bulkSending && $("bulkSendMsg").textContent.startsWith("Corrige")) $("bulkSendMsg").textContent = "";
}

const thumbSrc = (t) => t.url || (t.drivePath ? `/api/drive/imagen?path=${encodeURIComponent(t.drivePath)}` : "");

function thumbCell(r, disabled) {
  if (!bulkThumbs.length) return "—";
  const options = bulkThumbs.map((t, i) => `<option value="${i}" ${r.thumb === t ? "selected" : ""} ${t.size > THUMB_MAX ? "disabled" : ""}>${esc(t.name)}${t.size > THUMB_MAX ? " (más de 2 MB)" : ""}</option>`);
  return `${r.thumb ? `<img src="${esc(thumbSrc(r.thumb))}" alt="">` : ""}
    <select data-thumb ${disabled}><option value="">— Sin miniatura —</option>${options.join("")}</select>`;
}

function renderBulkTable() {
  $("bulkRows").innerHTML = bulkRows.map((r, i) => {
    const [kind, text] = r.state !== "listo" ? [r.state === "error" ? "err" : "ok", r.state === "error" ? r.error : "En cola ✓"]
      : !r.include ? ["off", "Quitado"] : rowProblem(r);
    const locked = r.state !== "listo" || bulkSending ? "disabled" : "";
    const lockedFields = locked || !r.include ? "disabled" : "";
    return `<tr data-i="${i}" class="${kind === "err" ? "bad" : ""} ${r.state === "enviado" ? "done" : ""} ${!r.include ? "off" : ""}">
      <td class="c-inc"><label><input type="checkbox" data-inc ${r.include ? "checked" : ""} ${locked}> ${i + 1}</label></td>
      <td class="c-file">${esc(r.file.name)}<br><small>${(r.file.size / 1048576).toFixed(1)} MB</small></td>
      <td class="c-thumb">${thumbCell(r, lockedFields)}</td>
      <td class="c-title"><input data-f="title" value="${esc(r.title)}" ${lockedFields}></td>
      <td class="c-desc"><textarea data-f="description" ${lockedFields}>${esc(r.description)}</textarea></td>
      <td class="c-tags"><input data-f="hashtags" value="${esc(r.hashtags)}" ${lockedFields}></td>
      <td class="c-when"><input type="datetime-local" data-f="when" value="${esc(r.include ? r.when : "")}" ${lockedFields}></td>
      <td class="c-status"><span class="row-status ${kind}" data-status>${esc(text)}</span></td>
    </tr>`;
  }).join("");
  renderBulkSummary();
}

$("bulkRows").addEventListener("input", (e) => {
  const tr = e.target.closest("tr[data-i]");
  const f = e.target.dataset.f;
  if (!tr || !f) return;
  const r = bulkRows[+tr.dataset.i];
  r[f] = e.target.value;
  if (f === "when") r.manual = true;  // hora puesta a mano: el reparto automático ya no la mueve
  const [kind, text] = rowProblem(r);
  tr.classList.toggle("bad", kind === "err");
  const st = tr.querySelector("[data-status]");
  st.className = `row-status ${kind}`; st.textContent = text;
  renderBulkSummary();
});

// Quitar / volver a poner filas. Las horas automáticas se reparten de nuevo para no dejar huecos.
function reflowAndRender() {
  if (bulkSched) autoSchedule(bulkRows, bulkSched.startDay, bulkSched.times, bulkSched.taken);
  renderBulkTable();
}
document.querySelector(".bulk-table").addEventListener("change", (e) => {
  if (e.target.matches("[data-thumb]")) {
    const r = bulkRows[+e.target.closest("tr").dataset.i];
    r.thumb = e.target.value === "" ? null : bulkThumbs[+e.target.value];
    e.target.closest("td").innerHTML = thumbCell(r, "");
  } else if (e.target.matches("[data-inc]")) {
    bulkRows[+e.target.closest("tr").dataset.i].include = e.target.checked;
    reflowAndRender();
  } else if (e.target.id === "bulkAll") {
    bulkRows.filter((r) => r.state === "listo").forEach((r) => { r.include = e.target.checked; });
    reflowAndRender();
  }
});
$("bulkOnlyDated").addEventListener("click", () => {
  bulkRows.filter((r) => r.state === "listo" && !r.fromSheet).forEach((r) => { r.include = false; });
  reflowAndRender();
});

$("bulkSend").addEventListener("click", async () => {
  const dests = bulkDestinations();
  const todo = activeRows();
  if (!todo.length || bulkCounts().err) return;
  const tt = ttOptions("bulk");
  if (tt.error) { $("bulkSendMsg").textContent = tt.error; $("bulkSendMsg").className = "msg err"; return; }
  bulkSending = true;
  $("bulkProgress").hidden = false;
  let done = 0, failed = 0;
  const update = () => {
    $("bulkProgressBar").style.width = `${((done + failed) / todo.length) * 100}%`;
    $("bulkSendMsg").textContent = `Preparando vídeos en el Publicador: ${done + failed} de ${todo.length}… No cierres esta pestaña.`;
    $("bulkSendMsg").className = "msg";
  };
  update(); renderBulkSummary();
  for (const r of todo) {
    const fd = new FormData();
    if (r.file.drivePath) fd.append("drive_path", r.file.drivePath);  // lo lee la laptop desde Drive
    else fd.append("video", r.file);
    fd.append("title", r.title.trim());
    fd.append("description", r.description);
    fd.append("hashtags", r.hashtags);
    dests.forEach((d) => fd.append("platforms", d));
    fd.append("scheduled_at", r.when);
    fd.append("opciones", JSON.stringify(tt.opciones));
    if (r.thumb && dests.some((d) => d.split("|")[0] === "youtube")) {
      if (r.thumb.drivePath) fd.append("drive_thumb", r.thumb.drivePath);
      else fd.append("thumbnail", r.thumb);
    }
    try {
      const res = await fetch("/api/publicaciones", { method: "POST", body: fd });
      if (!res.ok) throw new Error((await res.json().catch(() => ({}))).error || `Error ${res.status}`);
      r.state = "enviado"; done++;
    } catch (e) {
      r.state = "error"; r.error = e.message; failed++;
    }
    update(); renderBulkTable();
  }
  bulkSending = false;
  $("bulkProgress").hidden = true;
  $("bulkSendMsg").className = `msg ${failed ? "err" : "ok"}`;
  $("bulkSendMsg").textContent = failed
    ? `${done} en cola, ${failed} con error (mira la columna Estado).`
    : `¡Listo! ${done} vídeos en cola. Ahora se suben uno a uno a la red en segundo plano: deja la laptop encendida hasta que en el Historial todos digan «Programado en la red ✓».`;
  renderBulkSummary();
  refreshHistory();
});

// En el celular no se gestionan las cuentas (solo desde la laptop).
fetch("/api/acceso").then((r) => r.json()).then((a) => { if (!a.local) $("openConn").hidden = true; }).catch(() => {});

loadPlatforms().then(refreshHistory);
setInterval(refreshHistory, 3000);
