"use strict";
const $ = (s) => document.querySelector(s),
  all = (s) => [...document.querySelectorAll(s)];
const modal = $("#modal"),
  preview = $("#preview"),
  files = $("#files");
const esc = (x) =>
  String(x ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
const icon = (n) =>
  `<svg class="glyph" aria-hidden="true"><use href="icons.svg#${n}"/></svg>`;
const btn = (act, ico, label, id = "", cls = "", extra = "") =>
  `<button type="button" class="${cls}" data-act="${act}" data-id="${esc(id)}" ${extra}>${icon(ico)}${esc(label)}</button>`;
const ib = (act, ico, label, id = "", cls = "") =>
  btn(
    act,
    ico,
    "",
    id,
    "icon " + cls,
    `title="${esc(label)}" aria-label="${esc(label)}"`,
  );
const val = Object.values,
  keys = Object.keys,
  entries = Object.entries;
const pages = [
  ["Resumen", "layout-dashboard"],
  ["Pantallas", "monitor"],
  ["Biblioteca", "images"],
  ["Playlists", "list-video"],
  ["Programación", "calendar-days"],
  ["Configuración", "settings-2"],
  ["Monitoreo", "radio"],
  ["Fin de año", "timer"],
];
const asset = (id) => data.images[id] || data.sent[id];
const img = (id, kind = "thumb") =>
  asset(id)?.picture === false
    ? icon("radio")
    : `<img loading="lazy" alt="${esc(asset(id)?.name)}" src="image/${id}/${kind}?v=${asset(id)?.rev}">`;
const clip = (id) => data.images[id]?.video;
const usable = (i) => !i.video || i.video.ready;
// What an element lasts inside a playlist, in seconds.
const lasts = (x, p) => x.duration || clip(x.id)?.duration || p.duration;
const clock = (s) => {
  s = Math.round(s);
  const pad = (n) => String(n).padStart(2, "0");
  return (
    (s >= 3600
      ? Math.floor(s / 3600) + ":" + pad(Math.floor(s / 60) % 60)
      : Math.floor(s / 60)) +
    ":" +
    pad(s % 60)
  );
};
const bytes = (n) =>
  n >= 1e9
    ? (n / 1e9).toFixed(1) + " GB"
    : Math.max(1, Math.round(n / 1e6)) + " MB";
const outdated = (e) =>
  data.devices[e]?.video === false && data.devices[e].state !== "unavailable";
const opt = (value, name, sel) =>
  `<option value="${esc(value)}" ${value === sel ? "selected" : ""}>${esc(name)}</option>`;
const listOpts = (pid, empty = "Sin asignar") =>
  opt("", empty, pid) +
  val(data.lists)
    .map((p) => opt(p.id, p.name, pid))
    .join("");
const isTv = (e) => e.startsWith("tv:");
// Screens from earlier versions used Google Cast. They wait for a pairing.
const active = () => keys(data.screens).filter(isTv);
const origin = (e) =>
  isTv(e)
    ? ["Google TV", data.televisions[e]].filter(Boolean).join(" · ")
    : "Google Cast · Ya no funciona";
const readForm = (f) => Object.fromEntries(new FormData(f));
const states = {
  playing: "En reproducción",
  paused: "En pausa",
  idle: "En espera",
  unavailable: "Sin conexión",
  unknown: "Sin datos",
  buffering: "Cargando",
  on: "Encendido",
};
let data,
  page = 0,
  category = "",
  group = "",
  timer,
  previewTimer,
  replacing = "";
function toast(msg) {
  let el = $("#toast");
  if (modal.open) modal.append(el);
  else document.body.append(el);
  el.innerText = msg;
  el.hidden = false;
  clearTimeout(timer);
  timer = setTimeout(() => (el.hidden = true), 4400);
}
modal.onclose = () => {
  let t = $("#toast");
  if (t) document.body.append(t);
};
function update(d) {
  if (JSON.stringify(data) === JSON.stringify(d)) return;
  const old = data;
  data = d;
  if (
    page === 6 &&
    $(".journal") &&
    JSON.stringify(old.screens) === JSON.stringify(d.screens)
  ) {
    const grid = $(".grid.screens");
    if (grid) grid.innerHTML = entries(d.screens).map(diagnostic).join("");
    if (old.history_version !== d.history_version) logRows();
    return;
  }
  if (page === 7 && $("#yearForm")) {
    yearButtons();
    if (JSON.stringify(old.images) !== JSON.stringify(d.images)) {
      const select = $("#yearForm").elements.background;
      const selected = select.value;
      select.innerHTML =
        opt("", "Cielo nocturno", selected) +
        val(d.images)
          .map((i) => opt(i.id, i.name, selected))
          .join("");
      showYear();
    }
    if (
      editing ||
      (JSON.stringify(old.countdown) === JSON.stringify(d.countdown) &&
        old.timezone === d.timezone)
    )
      return;
  }
  draw();
}
async function api(path, body) {
  const r = await fetch(
    path,
    body ? { method: "POST", headers: { "X-HassCast": "1" }, body } : {},
  );
  if (!r.ok)
    throw Error(
      (await r.json().catch(() => ({}))).error ||
        (r.status === 413
          ? "El archivo es demasiado grande."
          : "No se pudo completar la operación."),
    );
  update(await r.json());
}
const cmd = (d) => api("command", JSON.stringify(d));
function live() {
  let url = new URL("ws", document.baseURI);
  url.protocol = location.protocol === "https:" ? "wss:" : "ws:";
  const ws = new WebSocket(url);
  ws.onmessage = (e) => update(JSON.parse(e.data));
  ws.onclose = () =>
    setTimeout(() => {
      api("state").catch(() => toast("Reconectando…"));
      live();
    }, 5000);
}
function theme(dark) {
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  $("#theme").innerHTML = icon(dark ? "sun" : "moon");
}
theme(
  localStorage.hasscastTheme
    ? localStorage.hasscastTheme === "dark"
    : matchMedia("(prefers-color-scheme: dark)").matches,
);
$("#theme").onclick = () => {
  theme(document.documentElement.dataset.theme !== "dark");
  localStorage.hasscastTheme = document.documentElement.dataset.theme;
};
$("#logo").innerHTML = icon("tv");
function head(title, sub, actions = "") {
  return `<div class="row heading"><div><h1>${esc(title)}</h1><p>${esc(sub)}</p></div><div class="tools">${actions}</div></div>`;
}
function empty(ico, title, body, action = "") {
  return `<section class="empty">${icon(ico)}<h2>${title}</h2><p>${body}</p>${action}</section>`;
}
function status(e) {
  const state = data.devices[e]?.state || "unknown";
  return `<span class="badge ${["unavailable", "unknown"].includes(state) ? "muted" : "ok"}">${states[state] || "Disponible"}</span>`;
}
function tools(e) {
  if (data.status[e].countdown)
    return `<div class="controls">${btn("return", "rotate-ccw", "Finalizar cuenta atrás", e, "secondary")}${ib("stop", "square", "Detener", e)}</div>`;
  const mode = data.status[e].mode,
    running = mode !== "stopped";
  return `<div class="controls">${running ? ib("previous", "skip-back", "Anterior", e) : ""}
 ${mode === "playing" ? ib("pause", "pause", "Pausar", e, "primary") : ib(mode === "paused" ? "resume" : "play", "play", mode === "paused" ? "Reanudar" : "Reproducir", e, "primary")}
 ${running ? ib("next", "skip-forward", "Siguiente", e) + ib("stop", "square", "Detener", e) + ib("restart", "rotate-ccw", "Reiniciar", e) + ib("play", "list-video", "Cambiar playlist", e) : btn("assign", "pencil", "Configurar", e, "ghost")}</div>`;
}
function retired(e) {
  const name = data.screens[e].name;
  return (
    btn("pair_tv", "tv", "Pasar a Google TV", e, "primary") +
    ib("remove", "trash-2", "Quitar " + name, e)
  );
}
function card([e, s]) {
  if (!isTv(e))
    return `<article class="screen"><div class="row"><h2>${esc(s.name)}</h2><span class="badge muted">Retirada</span></div>
	 <div class="display">${icon("tv")}</div><p>Usaba Google Cast. Instala HassCast en el televisor y pásala aquí sin perder su playlist ni sus horarios.</p>
	 <div class="controls">${retired(e)}</div></article>`;
  const st = data.status[e],
    p = data.lists[st.playlist || s.playlist],
    id = st.countdown ? null : st.image || p?.items[0].id;
  const detail = st.confirmed
    ? "Confirmada por el TV"
    : st.fetched
      ? "Descarga solicitada"
      : "Estimada";
  return `<article class="screen"><div class="row"><h2>${esc(s.name)}</h2>${status(e)}</div>
 <div class="display">${id ? img(id) : icon("monitor")}<span>${st.mode === "stopped" ? (id ? "Vista previa" : "Sin contenido") : st.mode === "paused" ? "En pausa" : detail}</span></div>
 <div class="row"><div><b>${esc(st.countdown ? "Cuenta atrás" : st.temporary ? "Contenido temporal" : p?.name || "Sin playlist")}</b><small>${esc(st.countdown ? data.new_year?.zone : asset(id)?.name || "Asigna una playlist para empezar")}</small></div>${data.images[id] ? ib("view", "expand", "Ampliar", id) : ""}</div>${st.preparing ? "<p>Preparando el contenido enviado…</p>" : ""}
 ${st.rule && data.rules[st.rule] ? `<small>Horario · ${esc(data.rules[st.rule].name)}</small>` : ""}
 ${data.automatic && data.holds.includes(e) ? "<small>Programación suspendida para esta pantalla</small>" : ""}
 ${data.automatic && val(data.rules).some((r) => r.targets.includes(e)) ? btn("follow", "calendar-days", "Volver al horario", e, "ghost") : ""}
 ${outdated(e) && p?.items.some((x) => clip(x.id)) ? '<p class="warn">Actualiza la app HassCast de este televisor para ver vídeos. Ahora muestra una imagen fija.</p>' : ""}
	 ${st.error ? `<p class="warn">${esc(st.error)}</p>` : ""}${tools(e)}</article>`;
}
function welcome() {
  const steps = [
    [
      "images",
      "Sube imágenes y vídeos",
      "También desde Home Assistant",
      2,
      keys(data.images).length,
    ],
    [
      "list-video",
      "Crea una playlist",
      "Orden y duración",
      3,
      keys(data.lists).length,
    ],
    ["tv", "Añade tus televisores", "Con la app de Google TV", 1, 0],
  ];
  return `<section class="welcome"><div><small>GOOGLE TV</small><h2>Tu primera presentación</h2><p>Elige qué mostrar en cada pantalla. Tú decides cuándo comienza la reproducción.</p><div class="tools">${btn("pair_tv", "tv", "Añadir Google TV", "", "primary")}</div></div><div class="art"><div class="sun"></div><div class="peak"></div><div class="peak second"></div>${icon("tv")}</div></section>
 <div class="grid steps">${steps.map(([ic, t, sub, n, count], i) => `<button data-act="page" data-id="${n}"><span class="step">${icon(count ? "circle-check" : ic)}</span><span><b>${i + 1}. ${t}</b><small>${sub}</small></span>${icon("chevron-right")}</button>`).join("")}</div>`;
}
function groupControls() {
  const groups = [
    ...new Set(
      val(data.screens)
        .map((s) => s.group)
        .filter(Boolean),
    ),
  ];
  if (!groups.includes(group)) group = "";
  return `<div class="row group"><select id="group" aria-label="Grupo de pantallas">${opt("", "Todas las pantallas", group) + groups.map((g) => opt(g, g, group)).join("")}</select>${btn("multi", "list-video", "Controlar selección", "", "secondary")}</div>`;
}
function dashboard() {
  const n = keys(data.screens).length,
    playing = val(data.status).filter((s) => s.mode === "playing").length;
  return (
    head(
      "Resumen",
      n
        ? `${playing} en reproducción · ${n} configuradas`
        : "Cartelería digital",
      n ? btn("pair_tv", "tv", "Añadir Google TV", "", "primary") : "",
    ) +
    (n
      ? groupControls() +
        `<div class="grid screens">${entries(data.screens)
          .filter(([, s]) => !group || s.group === group)
          .map(card)
          .join("")}</div>`
      : welcome())
  );
}
function screens() {
  return (
    head(
      "Pantallas",
      "Gestiona los televisores y sus playlists.",
      ib("discover", "refresh-cw", "Actualizar dispositivos") +
        (active().length
          ? btn("assign", "pencil", "Configurar varias", "", "secondary")
          : "") +
        btn("pair_tv", "tv", "Añadir Google TV", "", "primary"),
    ) +
    (keys(data.screens).some((e) => !isTv(e))
      ? '<p class="warn">HassCast ya no usa Google Cast. Instala la app en esos televisores y pulsa Pasar a Google TV. Conservan su playlist, su grupo y sus horarios.</p>'
      : "") +
    (keys(data.screens).length
      ? groupControls() +
        entries(data.screens)
          .filter(([, s]) => !group || s.group === group)
          .map(([e, s]) =>
            !isTv(e)
              ? `<article class="row line"><div class="name">${icon("tv")}<div><b>${esc(s.name)}</b><small>${esc(origin(e))}</small></div></div><div class="tools">${retired(e)}</div></article>`
              : `<article class="row line"><div class="name">${icon("tv")}<div><b>${esc(s.name)}</b><small>${esc(origin(e))}</small>${access(e)}</div></div>${status(e)}<span>${esc(s.group || "Sin grupo")}</span><b>${esc(data.lists[s.playlist]?.name || "Sin playlist")}</b><div class="tools">${ib("tv_access", s.control === false || s.choose === false ? "lock" : "lock-open", "Permisos del mando", e) + ib("assign", "pencil", "Editar", e) + ib("remove", "trash-2", "Quitar", e)}</div></article>`,
          )
          .join("")
      : empty(
          "monitor",
          "Añade tu primer televisor",
          "Abre la app HassCast en el televisor y escribe aquí el código que muestra. Emparejar no inicia la reproducción.",
          btn("pair_tv", "tv", "Añadir Google TV", "", "secondary"),
        ))
  );
}
function summary() {
  const all = val(data.images),
    videos = all.filter((i) => i.video).length,
    photos = all.length - videos;
  return `${photos} ${photos === 1 ? "imagen" : "imágenes"} · ${videos} ${videos === 1 ? "vídeo" : "vídeos"}`;
}
function mark({ video: v }) {
  if (!v) return "";
  return `<span class="mark">${icon("film")}${v.duration ? clock(v.duration) : ""}${v.uhd && v.width >= 3800 ? " · 4K" : ""}</span>`;
}
function condition({ video: v }) {
  if (!v) return "";
  if (v.pending)
    return `<small>Preparando · ${v.progress} %</small><progress max="100" value="${v.progress}"></progress>`;
  if (v.missing)
    return '<small class="warn">Falta el archivo. Usa Reemplazar para recuperarlo.</small>';
  if (v.error) return `<small class="warn">${esc(v.error)}</small>`;
  if (v.height > 1080 && !v.uhd) return "<small>Se muestra en Full HD</small>";
  return "";
}
function library() {
  const cats = [
    ...new Set(
      val(data.images)
        .map((i) => i.category)
        .filter(Boolean),
    ),
  ];
  if (!cats.includes(category)) category = "";
  return (
    head(
      "Biblioteca",
      summary(),
      btn("local", "folder", "Añadir desde Home Assistant", "", "secondary") +
        btn("upload", "cloud-upload", "Subir archivos", "", "primary"),
    ) +
    `<button id="drop" data-act="upload">${icon("cloud-upload")} Arrastra aquí imágenes y vídeos <small>JPG, PNG, WebP, AVIF o HEIC hasta 20 MB · MP4, MOV, MKV, WebM, AVI y más hasta 4 GB</small></button>
 ${cats.length ? `<select id="category" aria-label="Categoría">${opt("", "Todas las categorías", category) + cats.map((c) => opt(c, c, category)).join("")}</select>` : ""}
 <div class="grid photos">${val(data.images)
   .filter((i) => !category || category === i.category)
   .map(
     (i) =>
       `<article><button class="photo" data-act="view" data-id="${i.id}">${img(i.id)}${mark(i)}</button><b>${esc(i.name)}</b><small>${esc(i.category || "Sin categoría")}</small>${condition(i)}<div class="tools">${ib("edit_image", "pencil", "Editar", i.id)}${i.video?.pending ? ib("cancel_video", "x", "Cancelar preparación", i.id) : ib("replace", "refresh-cw", "Reemplazar", i.id) + ib("delete_image", "trash-2", "Eliminar", i.id)}</div></article>`,
   )
   .join("")}</div>`
  );
}
function playlists() {
  return (
    head(
      "Playlists",
      "Combina imágenes y vídeos y ajusta sus tiempos.",
      btn("playlist", "plus", "Nueva playlist", "", "primary"),
    ) +
    (keys(data.lists).length
      ? `<div class="grid photos">${val(data.lists)
          .map(
            (p) =>
              `<article><button class="photo" data-act="preview" data-id="${p.id}">${img(p.items[0].id)}${icon("circle-play")}</button><b>${esc(p.name)}</b><small>${p.items.length} ${p.items.length === 1 ? "elemento" : "elementos"} · ${clock(p.items.reduce((a, x) => a + lasts(x, p), 0))} · ${p.shuffle ? "Aleatoria" : "En orden"} · ${p.repeat === false ? "Una sola pasada" : "Se repite"}</small><div class="tools">${ib("playlist", "pencil", "Editar", p.id) + ib("preview", "eye", "Previsualizar", p.id) + ib("duplicate", "copy", "Duplicar", p.id) + ib("delete_playlist", "trash-2", "Eliminar", p.id)}</div></article>`,
          )
          .join("")}</div>`
      : empty(
          "list-video",
          "Crea tu primera playlist",
          "Primero añade imágenes o vídeos a la biblioteca.",
          btn("page", "images", "Ir a Biblioteca", "2", "secondary"),
        ))
  );
}
let weekOffset = 0;
const days = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"];
const dayMs = 86400000;
function calendar() {
  if (!data.today)
    return '<p class="warn">Esperando la zona horaria de Home Assistant. Los horarios no se ejecutan sin ella.</p>';
  const today = Date.parse(data.today),
    monday =
      today +
      dayMs * (weekOffset * 7 - ((new Date(today).getUTCDay() + 6) % 7));
  const iso = (t) => new Date(t).toISOString().slice(0, 10);
  const dateLabel = (t) =>
    new Date(t).toLocaleDateString("es", {
      day: "numeric",
      month: "short",
      timeZone: "UTC",
      year:
        new Date(monday).getUTCFullYear() !==
        new Date(monday + 6 * dayMs).getUTCFullYear()
          ? "numeric"
          : undefined,
    });
  const dates = days.map((day, i) => {
    const t = monday + i * dayMs;
    const slots = [];
    for (const r of val(data.rules)) {
      if (r.kind === "default") continue;
      const applies = (date, n) =>
        r.kind === "date" ? r.date === iso(date) : r.days.includes(n);
      const overnight = r.end < r.start;
      if (overnight && r.end !== "00:00" && applies(t - dayMs, (i + 6) % 7))
        slots.push({ r, from: "00:00", to: r.end });
      if (applies(t, i))
        slots.push({ r, from: r.start, to: overnight ? "24:00" : r.end });
    }
    slots.sort(
      (a, b) => a.from.localeCompare(b.from) || b.r.priority - a.r.priority,
    );
    return `<section class="day ${today === t ? "today" : ""}"><div>${day}<strong>${new Date(t).getUTCDate()}</strong></div>
 ${slots.map(({ r, from, to }) => `<button data-act="rule" data-id="${r.id}" class="slot ${r.enabled ? "" : "disabled"}"><small>${from} – ${to}</small><b>${esc(r.name)}</b><small>${r.enabled ? "P" + r.priority : "Pausado"} · ${r.targets.length} TV</small></button>`).join("") || '<span class="free">—</span>'}</section>`;
  });
  return `<article class="calendar"><div class="row"><h2>${dateLabel(monday)} – ${dateLabel(monday + 6 * dayMs)}${new Date(monday).getUTCFullYear() === new Date(monday + 6 * dayMs).getUTCFullYear() ? " · " + new Date(monday).getUTCFullYear() : ""}</h2><div class="tools">${ib("week", "chevron-left", "Semana anterior", "-1")}${btn("week", "calendar-days", "Hoy", "0", "ghost")}${ib("week", "chevron-right", "Semana siguiente", "1")}</div></div><div class="week">${dates.join("")}</div></article>`;
}
function planner() {
  const rules = val(data.rules),
    active = rules.filter((r) => r.enabled);
  return (
    head(
      "Programación",
      data.timezone || "Zona horaria de Home Assistant pendiente",
      btn("rule", "plus", "Nuevo horario", "", "primary"),
    ) +
    `<article class="row schedule-state"><div><b>${data.automatic ? "Agenda semanal activa" : "Agenda semanal desactivada"}</b><small>${data.automatic ? "Los horarios habilitados pueden iniciar la reproducción." : "Puedes preparar horarios sin enviar contenido a ningún TV."}</small></div>
 ${btn("automatic", data.automatic ? "pause" : "play", data.automatic ? "Desactivar programación" : "Activar programación", "", "secondary", !data.automatic && (!active.length || !data.timezone) ? "disabled" : "")}</article>` +
    (data.countdown_schedule
      ? `<article class="row schedule-state"><div><b>Fin de año · ${data.countdown_schedule.started ? "En curso" : "Inicio independiente de la agenda"}</b>${yearSummary(data.countdown_schedule)}</div>${btn("page", "timer", "Ver cuenta atrás", "7", "secondary")}</article>`
      : "") +
    calendar() +
    `<div class="row heading schedules"><h2>Horarios y listas predeterminadas</h2><small>${active.length} de ${rules.length} habilitados</small></div>` +
    (rules.length
      ? rules
          .map((r) => {
            const names = r.targets
              .map((e) => data.screens[e]?.name)
              .join(", ");
            const when =
              r.kind === "default"
                ? "Fuera de horario"
                : (r.kind === "date"
                    ? r.date
                    : r.days.map((n) => days[n]).join(", ")) +
                  " · " +
                  r.start +
                  " – " +
                  r.end +
                  (r.end < r.start ? " (+1 día)" : "");
            return `<article class="row line"><div class="rule-info"><b>${esc(r.name)}</b><small>${esc(when)} · Prioridad ${r.priority}</small></div><div class="rule-info"><b>${esc(data.lists[r.playlist].name)}</b><small>${esc(names)}</small></div><div class="tools">${btn("toggle_rule", r.enabled ? "circle-check" : "pause", r.enabled ? "Habilitado" : "Pausado", r.id, r.enabled ? "secondary" : "ghost")}${ib("rule", "pencil", "Editar horario", r.id)}${ib("delete_rule", "trash-2", "Eliminar horario", r.id)}</div></article>`;
          })
          .join("")
      : empty(
          "calendar-days",
          "Aún no hay horarios",
          "Elige una playlist y una o varias pantallas para preparar tu primera semana.",
          btn("rule", "plus", "Crear horario", "", "secondary"),
        ))
  );
}
function ruleEditor(id) {
  if (!active().length || !keys(data.lists).length) {
    const n = keys(data.lists).length ? 1 : 3;
    form(
      "Prepara el contenido",
      "<p>Para crear un horario necesitas una playlist y al menos una pantalla configurada.</p>",
      () => {
        page = n;
        draw();
      },
      n === 1 ? "Ir a Pantallas" : "Ir a Playlists",
    );
    return;
  }
  const r = data.rules[id] || {
    kind: "weekly",
    days: [0, 1, 2, 3, 4],
    start: "08:00",
    end: "18:00",
    date: data.today,
    priority: 10,
    targets: [],
    enabled: false,
  };
  const groups = [
    ...new Set(
      val(data.screens)
        .map((s) => s.group)
        .filter(Boolean),
    ),
  ];
  const f = form(
    id ? "Editar horario" : "Nuevo horario",
    `
 <label>Nombre del horario<input name="name" required maxlength="100" placeholder="Ej. Desayuno" value="${esc(r.name)}"></label>
 <div class="fields"><label>Frecuencia<select name="kind">${opt("weekly", "Semanal", r.kind) + opt("date", "Fecha concreta", r.kind) + opt("default", "Predeterminada", r.kind)}</select></label>
 <label>Playlist<select required name="playlist">${listOpts(r.playlist, "Elige una playlist")}</select></label></div>
 <div id="weekly"><b>Días de inicio</b><div class="dayPicker">${days.map((day, i) => `<label><input type="checkbox" name="days" value="${i}" ${r.days?.includes(i) ? "checked" : ""}><span>${day}</span></label>`).join("")}</div></div>
 <label id="specific">Fecha de inicio<input type="date" name="date" value="${r.date || data.today || ""}" required></label>
 <div class="fields" id="times"><label>Inicio<input type="time" name="start" value="${r.start || "08:00"}" required></label><label>Fin<input type="time" name="end" value="${r.end || "18:00"}" required></label></div>
 <small id="scheduleHint"></small>
 <label>Prioridad<input name="priority" type="number" min="0" max="100" value="${r.priority}" required></label>
 <small>Gana el número más alto. En caso de empate se aplica el inicio más reciente y después el último horario creado.</small>
 <b>Pantallas</b>${groups.length ? `<label>Marcar grupo<select id="chooseGroup">${opt("", "Selección individual", "") + groups.map((g) => opt(g, g)).join("")}</select></label>` : ""}
 ${entries(data.screens)
   .filter(([e]) => isTv(e) || r.targets.includes(e))
   .map(
     ([e, s]) =>
       `<label class="pick"><input type="checkbox" name="targets" value="${esc(e)}" ${r.targets.includes(e) ? "checked" : ""}>${esc(s.name)}<small>${esc(s.group)}</small></label>`,
   )
   .join("")}
 <label class="pick"><input name="enabled" type="checkbox" ${r.enabled ? "checked" : ""}>Habilitar este horario</label>
 <small>${data.automatic ? "Un horario habilitado puede iniciar la reproducción al guardar." : "La programación general está desactivada. Guardar no envía contenido."}</small>`,
    async (d) => {
      const values = new FormData(f);
      await cmd({
        ...d,
        action: "rule",
        id,
        enabled: !!d.enabled,
        days: values.getAll("days").map(Number),
        targets: values.getAll("targets"),
        priority: +d.priority,
      });
    },
    "Guardar horario",
  );
  function fields() {
    const k = f.elements.kind.value;
    $("#weekly").hidden = k !== "weekly";
    $("#specific").hidden = f.elements.date.disabled = k !== "date";
    $("#times").hidden =
      f.elements.start.disabled =
      f.elements.end.disabled =
        k === "default";
    $("#scheduleHint").textContent =
      k === "default"
        ? "Esta lista se reproduce a cualquier hora sin otro horario activo, también de noche."
        : (data.timezone || "Zona horaria pendiente") +
          " · Si el fin es anterior al inicio, la franja termina al día siguiente.";
  }
  f.onchange = (e) => {
    fields();
    if (e.target.id === "chooseGroup" && e.target.value)
      for (const c of all('[name="targets"]'))
        c.checked = data.screens[c.value].group === e.target.value;
  };
  fields();
}
function scheduleAction(act, id) {
  if (act === "week") {
    weekOffset = +id ? weekOffset + +id : 0;
    draw();
    return;
  }
  if (act === "rule") return ruleEditor(id);
  let r = data.rules[id];
  if (act === "automatic") {
    const enabled = !data.automatic;
    const affected = [
      ...new Set(
        val(data.rules)
          .filter((r) => r.enabled)
          .flatMap((r) => r.targets),
      ),
    ].map((e) => data.screens[e].name);
    form(
      enabled ? "Activar programación" : "Desactivar programación",
      enabled
        ? `<p>Los horarios pueden iniciar la reproducción ahora y tras reiniciar HassCast en estas pantallas.</p><b>${esc(affected.join(", "))}</b>`
        : "<p>Se detendrán las presentaciones programadas. Las manuales continuarán.</p>",
      () => cmd({ action: act, enabled }),
      enabled ? "Activar" : "Desactivar",
    );
  }
  if (act === "toggle_rule" || act === "delete_rule") {
    const remove = act === "delete_rule";
    form(
      remove
        ? "Eliminar horario"
        : r.enabled
          ? "Pausar horario"
          : "Habilitar horario",
      `<p>${esc(r.name)} · ${esc(r.targets.map((e) => data.screens[e].name).join(", "))}</p><p>${data.automatic ? "El cambio puede iniciar, sustituir o detener la presentación actual." : "La programación general sigue desactivada."}</p>`,
      () => cmd({ action: act, id, enabled: !r.enabled }),
      "Confirmar",
    );
  }
  if (act === "follow")
    form(
      "Volver a la programación",
      `<p>${esc(data.screens[id].name)} volverá al punto actual del horario. Si no hay horario aplicable, la presentación se detendrá.</p>`,
      () => cmd({ action: "control", targets: [id], command: "auto" }),
      "Volver al horario",
    );
}

const syncNames = {
  stopped: "Sin reproducción",
  solo: "Una sola pantalla",
  waiting: "Sin datos suficientes",
  live: "Vídeo en directo",
  temporary: "Contenido temporal",
  paused: "Pausas distintas",
  order: "Orden diferente",
  offset: "Desfase",
  aligned: "Relojes alineados",
  confirmed: "Mismo contenido confirmado",
};
const kinds = {
  playback: "Reproducción",
  error: "Errores",
  recovery: "Recuperaciones",
  session: "Sesiones",
  command: "Controles",
};
let hScreen = "",
  hKind = "",
  cursors = [0],
  historyRequest = 0;
function stamp(t) {
  return t
    ? new Date(t * 1000).toLocaleString("es-CR", {
        dateStyle: "short",
        timeStyle: "medium",
        timeZone: data.timezone || undefined,
      })
    : "Sin datos";
}
function videoStatus(v) {
  if (!v) return "";
  return `<div class="videoStats"><b>${v.width} × ${v.height} · ${v.fps} fps</b>
 <small>${v.late ? "Codificador atrasado " + v.late + " s" : "Reserva del servidor · " + v.reserve + " s"}</small>
 <small>${v.last_request === null ? "Esperando la primera solicitud de vídeo" : "Última solicitud hace " + v.last_request + " s · Intervalo máximo " + v.max_gap + " s"}</small></div>`;
}
function diagnostic([e, s]) {
  const r = data.status[e],
    err = r.last_error,
    delta = r.offset_ms,
    ref = data.screens[r.reference]?.name;
  const content = r.countdown
    ? "Cuenta atrás"
    : r.temporary
      ? "Contenido temporal"
      : data.lists[r.playlist]?.name || "Sin reproducción";
  return `<article class="diagnostic"><div class="row"><h2>${esc(s.name)}</h2>${status(e)}</div>
 <small>${esc(origin(e))}</small>
 <div class="signal ${["offset", "order", "paused", "waiting"].includes(r.sync) ? "warn" : ""}">${icon("radio")} ${esc(syncNames[r.sync])}</div>
 ${ref ? `<small>${delta > 0 ? "+" : ""}${delta} ms respecto a ${esc(ref)} · ${r.peers + 1} pantallas</small>` : ""}
 <p><b>${esc(content)}</b>${r.image ? " · " + esc(asset(r.image)?.name) : ""}</p>
 <small>${r.mode === "stopped" ? "Detenida" : r.confirmed ? "El TV confirmó el contenido" : r.fetched ? "Descarga solicitada" : "Pendiente de confirmación"} · ${r.retries} reintentos</small>
 ${videoStatus(r.video)}
 <small>Consulta · ${esc(stamp(r.checked))}</small>
 ${r.error ? `<p class="warn">${esc(r.error)}</p>` : err ? `<p>Último error · ${esc(stamp(err.at))}<small>${esc(err.detail)}</small></p>` : ""}
 ${btn("inspect", "list-filter", "Ver historial", e, "ghost")}</article>`;
}
function monitoring() {
  if (!data.screens[hScreen]) hScreen = "";
  const screens = entries(data.screens).filter(([e]) => isTv(e));
  return (
    head(
      "Monitoreo",
      "Estado y sincronización de cada presentación.",
      screens.length > 1
        ? btn("syncNow", "refresh-cw", "Sincronizar grupo", "", "secondary")
        : "",
    ) +
    (screens.length
      ? `<section class="grid screens">${screens.map(diagnostic).join("")}</section>
 <p class="hint">El desfase compara los relojes de las pantallas con la misma playlist. No mide el instante en que aparece cada imagen en el TV.</p>`
      : empty(
          "monitor-check",
          "Sin pantallas asignadas",
          "Elige los televisores que quieres monitorear.",
          btn("page", "monitor", "Pantallas", "1", "secondary"),
        )) +
    `<article class="journal"><div class="row"><div><h2>Historial</h2><small>Últimos 20 000 eventos · ${esc(data.timezone || "Hora del navegador")}</small></div>
 <div class="tools"><select id="hScreen" aria-label="Filtrar por pantalla">${opt("", "Todas las pantallas", hScreen) + screens.map(([e, s]) => opt(e, s.name, hScreen)).join("")}</select>
 <select id="hKind" aria-label="Filtrar por evento">${
   opt("", "Todos los eventos", hKind) +
   entries(kinds)
     .map(([k, n]) => opt(k, n, hKind))
     .join("")
 }</select>${ib("recent", "refresh-cw", "Más recientes")}</div></div>
 <div id="events">Consultando…</div></article>`
  );
}
async function logRows() {
  const n = ++historyRequest,
    node = $("#events");
  try {
    const res = await fetch(
      "history?" +
        new URLSearchParams({
          screen: hScreen,
          kind: hKind,
          before: cursors.at(-1),
        }),
    );
    if (!res.ok) throw Error();
    const { events, more } = await res.json();
    if (historyRequest !== n || !node.isConnected) return;
    node.innerHTML =
      (events
        .map(
          (
            r,
          ) => `<div class="event"><div><b>${esc(r.name)}</b><small>${esc(stamp(r.at))}</small></div>
 <div><b class="${r.kind === "error" ? "warn" : ""}">${esc(r.detail)}</b><small>${esc([r.playlist, r.image].filter(Boolean).join(" · "))}</small></div>
 <div>${r.kind === "playback" ? `<small>${r.requested ? "Descarga · " + esc(stamp(r.requested)) : "Sin solicitud registrada"}</small><small>${r.confirmed ? "Confirmada · " + esc(stamp(r.confirmed)) : "Sin confirmar"}</small>` : `<span class="badge">${kinds[r.kind]}</span>`}</div></div>`,
        )
        .join("") || "<p>No hay eventos para estos filtros.</p>") +
      `<div class="tools">${cursors.length > 1 ? btn("newer", "chevron-left", "Más recientes") : ""}${more ? btn("older", "chevron-right", "Anteriores", events.at(-1).id) : ""}</div>`;
  } catch {
    node.innerText = "No se pudo consultar el historial.";
  }
}

let zones = [],
  previewSocket,
  frameUrl,
  demo = false,
  refreshTimer,
  editing = false;
function endPreview() {
  clearTimeout(refreshTimer);
  previewSocket?.close();
  previewSocket = null;
  if (frameUrl) URL.revokeObjectURL(frameUrl);
  frameUrl = null;
}
function readYear() {
  return readForm($("#yearForm"));
}
function showYear() {
  endPreview();
  if (page !== 7 || document.hidden) return;
  const msg = $("#eventTime"),
    img = $("#animation"),
    d = readYear();
  if (!d.headline.trim()) {
    msg.innerText = "Escribe el saludo de medianoche.";
    return;
  }
  const url = new URL("preview", document.baseURI);
  url.protocol = location.protocol === "https:" ? "wss:" : "ws:";
  const sock = (previewSocket = new WebSocket(url));
  sock.onopen = () => sock.send(JSON.stringify({ ...d, demo }));
  sock.onmessage = ({ data: r }) => {
    if (previewSocket !== sock) return;
    if (typeof r === "string") {
      const info = JSON.parse(r);
      msg.innerText =
        info.error ||
        (demo ? "Simulación · " : "") +
          "1 de enero de " +
          info.year +
          " · 00:00 · " +
          info.zone;
      return;
    }
    if (frameUrl) URL.revokeObjectURL(frameUrl);
    img.src = frameUrl = URL.createObjectURL(r);
  };
  sock.onclose = () => {
    if (previewSocket === sock && frameUrl)
      msg.innerText = "Vista previa interrumpida. Pulsa Actualizar.";
  };
}
function yearPage() {
  const c = data.countdown;
  return (
    head(
      "Fin de año",
      "Cuenta atrás animada hasta la medianoche de la zona elegida.",
    ) +
    `<section class="yearGrid"><div><article class="stage"><div class="row"><h2>Vista previa</h2><div class="tools">${ib("reconnect", "refresh-cw", "Actualizar")}${ib("enlarge", "maximize-2", "Ampliar")}</div></div>
 <img id="animation" alt="Cuenta atrás animada">
 <p id="eventTime">Preparando la animación…</p>
 <div class="tools">${btn("demo", "timer", "Simular medianoche", "", "secondary")}<small>Solo en este panel</small></div></article>
 <div id="yearPlan"></div>
 <article class="sendYear" id="instantYear"><h2>Emisión inmediata</h2><p>El saludo dura dos minutos. Después vuelve la presentación anterior o el horario vigente.</p>
 <div id="yearActions" class="tools"></div></article></div>
 <article><form id="yearForm"><h2>Personalizar</h2><label>Zona horaria<select name="zone">${zoneOptions(c.zone)}</select></label>
 <small>Este ajuste solo afecta a la cuenta atrás.</small>
 <label>Imagen de fondo<select name="background">${
   opt("", "Cielo nocturno", c.background) +
   val(data.images)
     .map((i) => opt(i.id, i.name, c.background))
     .join("")
 }</select></label>
 ${btn("upload", "image-plus", "Subir a la biblioteca", "", "ghost")}
 <label>Saludo de medianoche<input required maxlength="42" name="headline" value="${esc(c.headline)}"></label>
 <button type="submit" class="primary">${icon("check")}Guardar cuenta atrás</button></form></article></section>`
  );
}
function zoneOptions(selected) {
  return (
    opt("", "Home Assistant · " + (data.timezone || "Sin conexión"), selected) +
    (zones.length ? zones : selected ? [selected] : [])
      .map((z) => opt(z, z.replaceAll("_", " "), selected))
      .join("")
  );
}
function yearSummary(plan) {
  const [y, m, d] = plan.date.split("-");
  const names = plan.targets.map((e) => data.screens[e]?.name || e).join(", ");
  return `<div class="yearSummary"><b>${esc(d + "/" + m + "/" + y + " · " + plan.time)}</b><small>${esc(plan.event.zone)} · ${esc(names)}</small></div>`;
}
function yearPlanCard() {
  const p = data.countdown_schedule;
  const running = val(data.status).some((s) => s.countdown);
  if (p?.started || (!p && running)) return "";
  const configured = active().length;
  return `<article class="sendYear yearPlan"><div class="row"><h2>${icon("calendar-days")} Inicio programado</h2><span class="badge ${p ? "ok" : ""}">${p ? "Programado" : "Sin programar"}</span></div>
 ${p ? yearSummary(p) : `<p>${configured ? "Elige la fecha, la hora y los televisores para una única emisión." : "Añade los televisores para elegir una fecha y hora de inicio. Puedes guardarlos sin playlist."}</p>`}
 <div class="tools">${p ? btn("planYear", "pencil", "Editar inicio", "", "secondary") + btn("cancelYear", "x", "Cancelar inicio", "", "ghost") : configured ? btn("planYear", "clock", "Programar inicio", "", "primary") : btn("assign", "monitor", "Configurar pantallas", "", "secondary")}</div></article>`;
}
function yearChoices(selected = [], ids = active()) {
  return ids
    .map(
      (e) =>
        `<label class="pick"><input type="checkbox" name="target" value="${esc(e)}" ${selected.includes(e) ? "checked" : ""}><span>${esc(data.screens[e].name)}<small>${esc(origin(e))}</small></span>${status(e)}</label>`,
    )
    .join("");
}
function planYear(cancel) {
  const p = data.countdown_schedule;
  if (cancel && p) {
    form(
      "¿Cancelar el inicio programado?",
      yearSummary(p) + "<p>La cuenta atrás no se iniciará automáticamente.</p>",
      async () => {
        await cmd({ action: "cancel_countdown", id: p.id });
        toast("Inicio cancelado");
      },
      "Sí, cancelar inicio",
    );
    return;
  }
  if (editing) return toast("Guarda los cambios antes de programar.");
  const event = p?.event || data.new_year;
  if (!event) return toast("Guarda primero una zona horaria válida.");
  const last = event.year - 1 + "-12-31";
  const f = form(
    p ? "Editar inicio" : "Programar inicio",
    `<div class="yearSummary"><b>Año Nuevo ${event.year} · ${esc(event.zone)}</b><small>La hora corresponde a la zona de la cuenta atrás.</small></div>
 <div class="fields"><label>Fecha de inicio<input type="date" name="date" required max="${last}" value="${p?.date || last}"></label><label>Hora de inicio<input type="time" name="time" required step="60" value="${p?.time || "23:50"}"></label></div>
 <b>Televisores</b>${yearChoices(p?.targets)}
 <small>Inicio único, incluso con la agenda semanal apagada. A la hora elegida, HassCast debe estar abierto en esos televisores.</small>`,
    async (d) => {
      const targets = new FormData(f).getAll("target");
      if (!targets.length) throw Error("Elige al menos una pantalla.");
      await cmd({
        action: "schedule_countdown",
        id: p?.id || null,
        zone: event.zone,
        date: d.date,
        time: d.time,
        targets,
      });
      toast("Inicio programado");
    },
    p ? "Guardar cambios" : "Confirmar programación",
  );
}

function yearButtons() {
  $("#yearPlan").innerHTML = yearPlanCard();
  $("#instantYear").hidden = !active().length;
  const running = keys(data.status).filter((e) => data.status[e].countdown);
  $("#yearActions").innerHTML =
    btn("chooseYear", "monitor", "Elegir pantallas", "", "secondary") +
    (running.length
      ? btn("endYear", "square", "Finalizar (" + running.length + ")")
      : "");
}
async function setupYear() {
  const f = $("#yearForm");
  editing = false;
  demo = false;
  yearButtons();
  f.oninput = () => {
    editing = true;
    clearTimeout(refreshTimer);
    refreshTimer = setTimeout(showYear, 300);
  };
  f.onsubmit = async (e) => {
    e.preventDefault();
    try {
      await cmd({ action: "save_countdown", ...readYear() });
      editing = false;
      toast("Cuenta atrás guardada");
    } catch (err) {
      toast(err.message);
    }
  };
  showYear();
  if (!zones.length)
    try {
      const res = await fetch("zones");
      zones = await res.json();
      if (f.isConnected)
        f.elements.zone.innerHTML = zoneOptions(f.elements.zone.value);
    } catch {
      toast("No se pudieron cargar las zonas horarias.");
    }
}
function sendYear(end) {
  if (!end && editing) return toast("Guarda los cambios antes de emitir.");
  const ids = active().filter((e) => !end || data.status[e].countdown);
  const event = data.new_year;
  const f = form(
    end ? "Finalizar cuenta atrás" : "Emitir cuenta atrás",
    `<p>${end ? "Las pantallas elegidas volverán a la presentación anterior o al horario vigente." : esc("Año " + event?.year + " · " + event?.zone + ". HassCast debe estar abierto en el televisor.")}</p>` +
      yearChoices([], ids),
    async () => {
      await cmd({
        action: "control",
        command: end ? "return" : "countdown",
        targets: new FormData(f).getAll("target"),
      });
      toast(
        end ? "Cuenta atrás finalizada" : "Consulta el estado en Monitoreo.",
      );
    },
    end ? "Finalizar" : "Emitir en selección",
  );
}
document.addEventListener("visibilitychange", () => {
  if (page === 7) showYear();
});

function settings() {
  return (
    head("Configuración", "Conexión de los televisores con HassCast.") +
    `<article class="settings"><h2>Servidor multimedia</h2><p>${esc(data.base || "No se detectó una dirección local")}</p><p>Los televisores necesitan acceso a esta dirección por TCP. Si están en otra VLAN, permite solo este puerto hacia el servidor. Mantenlo fuera de Internet.</p>${btn("network", "pencil", "Configurar red", "", "secondary")}</article><article class="settings"><h2>Confirmación de la reproducción</h2><p>Estimada indica la imagen prevista por el reloj. Una solicitud de descarga prueba que se pidió el archivo. Confirmada indica que la app del televisor informa de ese contenido en reproducción o pausa.</p></article>
	 <article class="settings"><h2>Almacenamiento de vídeos</h2><p id="storage">Consultando…</p><p>Las copias de seguridad de Home Assistant no incluyen los vídeos. Guarda los originales en otro lugar.</p></article>`
  );
}
function draw() {
  endPreview();
  $("nav").innerHTML = [0, 1, 2, 3, 4, 6, 7, 5]
    .map((k) => {
      const [n, i] = pages[k];
      return btn("page", i, n, k, page === k ? "active" : "");
    })
    .join("");
  $("main").innerHTML = [
    dashboard,
    screens,
    library,
    playlists,
    planner,
    settings,
    monitoring,
    yearPage,
  ][page]();
  if (page === 5) storage();
  if (page === 6) logRows();
  if (page === 7) setupYear();
}
async function storage() {
  const node = $("#storage");
  try {
    const r = await (await fetch("storage")).json();
    node.innerText = `${r.used ? bytes(r.used) : "Sin vídeos"}${r.used ? " en uso" : ""} · ${bytes(r.free)} disponibles`;
  } catch {
    node.innerText = "No se pudo consultar.";
  }
}
function form(title, html, save, submit = "Guardar") {
  const toastEl = $("#toast");
  document.body.append(toastEl);
  toastEl.hidden = true;
  modal.innerHTML = `<form><div class="row"><h2>${esc(title)}</h2>${ib("cancel", "x", "Cerrar")}</div>${html}<footer>${btn("cancel", "x", "Cancelar", "", "ghost")}<button class="primary" type="submit">${icon("check")}${esc(submit)}</button></footer></form>`;
  const f = modal.querySelector("form");
  f.onsubmit = async (e) => {
    e.preventDefault();
    let b = f.querySelector("[type=submit]");
    b.disabled = true;
    try {
      await save(readForm(f));
      modal.close();
    } catch (err) {
      toast(err.message);
    } finally {
      b.disabled = false;
    }
  };
  if (!modal.open) modal.showModal();
  return f;
}
function assign(id) {
  const ids = id ? [id] : active();
  if (!ids.length) return pairTv();
  const f = form(
    "Asignar pantallas",
    `<p>Marca los televisores que quieres configurar. Los demás conservarán sus ajustes.</p>
 <label>Playlist común para los marcados<select id="common">${listOpts("", "Usar selección individual")}</select></label>
 ${ids
   .map((e, k) => {
     let s = data.screens[e];
     return `<section class="device">
 <label class="pick"><input type="checkbox" data-e="${esc(e)}" ${id ? "checked" : ""}><span>${esc(data.devices[e]?.name || s?.name)}<small>${esc(origin(e))}</small></span>${status(e)}</label>
 <fieldset ${id ? "" : "hidden disabled"}><label>Nombre<input name="n${k}" maxlength="100" required value="${esc(s?.name || data.devices[e]?.name)}"></label><label>Playlist<select name="p${k}">${listOpts(s?.playlist)}</select></label>
 <label>Grupo<input name="g${k}" placeholder="Opcional" maxlength="60" list="groups" value="${esc(s?.group)}"></label><label>Resolución<select name="q${k}">${opt("hd", "Full HD", s?.quality) + opt("uhd", "4K", s?.quality)}</select></label></fieldset></section>`;
   })
   .join("")}
 <datalist id="groups">${[...new Set(val(data.screens).map((s) => s.group))].map((g) => opt(g, g)).join("")}</datalist>
 <small>Guardar no inicia la reproducción. Puedes quitar una pantalla desde Pantallas.</small>`,
    async (d) => {
      let screens = {};
      ids.forEach((e, k) => {
        if (d["n" + k] !== undefined)
          screens[e] = {
            name: d["n" + k],
            playlist: $("#common").value || d["p" + k],
            quality: d["q" + k],
            group: d["g" + k],
          };
      });
      await cmd({ action: "assign", screens });
      group = "";
      draw();
    },
    "Guardar selección",
  );
  f.onchange = () => {
    for (let el of all("[data-e]")) {
      const box = el.closest("section").querySelector("fieldset");
      box.hidden = box.disabled = !el.checked;
      const playlist = box.querySelector("select");
      if ($("#common").value) {
        if (!playlist.disabled) playlist.dataset.before = playlist.value;
        playlist.value = $("#common").value;
        playlist.disabled = true;
      } else if (playlist.disabled) {
        playlist.disabled = false;
        playlist.value = playlist.dataset.before || "";
      }
    }
  };
}
function access(id) {
  const s = data.screens[id];
  if (s.control !== false && s.choose !== false) return "";
  if (s.choose !== false) return "<small>El mando solo elige playlists</small>";
  return `<small>${s.control === false ? "Mando bloqueado" : "El mando no elige playlists"}</small>`;
}
function accessForm(id) {
  const s = data.screens[id];
  form(
    "Permisos del mando",
    `<p>Decide qué se puede hacer desde «${esc(s.name)}» con su mando. Cada televisor tiene sus propios permisos.</p>
 <label class="pick"><input name="control" type="checkbox" ${s.control === false ? "" : "checked"}><span>Controlar la reproducción<small>Pausar, avanzar, detener y volver al horario</small></span></label>
 <label class="pick"><input name="choose" type="checkbox" ${s.choose === false ? "" : "checked"}><span>Elegir playlists<small>Ver la lista y cambiar la que se reproduce</small></span></label>
 <small>La cuenta atrás de fin de año siempre se puede pausar en el propio televisor.</small>`,
    (d) =>
      cmd({
        action: "tv_access",
        id,
        control: !!d.control,
        choose: !!d.choose,
      }),
  );
}
const transitions = {
  cut: "Corte directo",
  fade: "Fundido",
  slide: "Deslizar",
  wipe: "Barrido",
  zoom: "Acercar",
};
const paces = {
  400: "Rápida",
  800: "Normal",
  1500: "Lenta",
  3000: "Muy lenta",
};
const transitionOf = (p) => p.transition || { type: "fade", duration: 800 };
// The same movement that the Google TV app draws.
function transit({ type, duration }, below, above) {
  const time = { duration, easing: "ease-in-out", fill: "both" };
  const frames = {
    fade: [{ opacity: 0 }, { opacity: 1 }],
    slide: [{ transform: "translateX(100%)" }, { transform: "none" }],
    wipe: [{ clipPath: "inset(0 100% 0 0)" }, { clipPath: "inset(0)" }],
    zoom: [
      { opacity: 0, transform: "scale(1.15)" },
      { opacity: 1, transform: "none" },
    ],
  }[type];
  if (!frames) return;
  if (type === "slide")
    below.animate(
      [{ transform: "none" }, { transform: "translateX(-100%)" }],
      time,
    );
  above.animate(frames, time);
}
function pairTv(old) {
  const s = data.screens[old];
  form(
    s ? "Pasar a Google TV" : "Añadir Google TV",
    `<p>Abre HassCast en el televisor. Escribe aquí el código de 6 cifras que aparece en su pantalla.</p>
 <label>Código<input name="code" required inputmode="numeric" autocomplete="off" pattern="[0-9 ]{6,7}" title="6 cifras" placeholder="000 000"></label>
 <label>Nombre de la pantalla<input name="name" required maxlength="100" placeholder="Recepción" value="${esc(s?.name)}"></label>
 <small>${s ? "Conserva la playlist, el grupo y los horarios de la pantalla anterior." : "Emparejar no inicia la reproducción."}</small>`,
    async (d) => {
      await cmd({
        action: "pair_tv",
        code: d.code.replaceAll(" ", ""),
        name: d.name,
        replace: old || "",
      });
      group = "";
      page = 1;
      draw();
      toast(
        s
          ? "Pantalla actualizada"
          : "Google TV añadido. Asígnale una playlist.",
      );
    },
    "Emparejar",
  );
}
function targets(id, command) {
  let ids = id
    ? [id]
    : active().filter((e) => !group || data.screens[e].group === group);
  const choices = [
    ["play", "Reproducir desde el inicio"],
    ["pause", "Pausar"],
    ["resume", "Reanudar"],
    ["previous", "Anterior"],
    ["next", "Siguiente"],
    ["restart", "Reiniciar"],
    ["sync", "Sincronizar con la primera seleccionada"],
    ["stop", "Detener"],
  ];
  const f = form(
    id ? data.screens[id].name : "Control de pantallas",
    `${ids.map((e) => `<label class="pick"><input type="checkbox" name="target" value="${esc(e)}" ${id || group ? "checked" : ""}><span>${esc(data.screens[e].name)}<small>${esc(data.lists[data.status[e].playlist || data.screens[e].playlist]?.name || "Sin playlist")}</small></span>${status(e)}</label>`).join("")}
 ${id ? "" : `<label>Acción<select name="command">${choices.map(([k, n]) => opt(k, n, command)).join("")}</select></label>`}
 ${id ? "" : "<small>Sincronizar copia la posición, el orden y la pausa de la primera pantalla marcada. Todas deben tener la misma playlist activa.</small>"}
 <div id="start"><label>Playlist<select name="playlist">${listOpts(id ? data.screens[id].playlist : "", "Usar la asignada a cada pantalla")}</select></label>
 ${data.automatic ? "<small>Reproducir o detener manualmente suspende los horarios de las pantallas elegidas hasta que pulses Volver al horario.</small>" : ""}
 <p>Elegir una playlist común también actualiza la asignación.</p></div>`,
    async (d) => {
      await cmd({
        action: "control",
        command: d.command || command,
        targets: new FormData(f).getAll("target"),
        playlist: d.playlist,
      });
      page = 0;
      draw();
    },
    id ? "Reproducir" : "Aplicar",
  );
  if (!id)
    f.onchange = () =>
      ($("#start").hidden = f.elements.command.value !== "play");
}
function editor(id, copy) {
  if (!keys(data.images).length) {
    page = 2;
    draw();
    return toast("Sube imágenes o vídeos antes de crear una playlist.");
  }
  let p = structuredClone(
    data.lists[id] || { name: "", duration: 15, items: [] },
  );
  let items = p.items,
    drag;
  const change = transitionOf(p);
  const f = form(
    copy ? "Duplicar playlist" : id ? "Editar playlist" : "Nueva playlist",
    `
 <div class="fields"><label>Nombre<input name="name" required maxlength="100" placeholder="Ej. Bienvenida" value="${esc(p.name + (copy ? " (copia)" : ""))}"></label><label>Segundos por imagen<input name="duration" required type="number" min="5" max="86400" value="${p.duration}"></label></div>
 <div class="fields"><label>Al terminar<select name="repeat">${opt("1", "Repetir", p.repeat === false ? "" : "1") + opt("", "Una sola pasada", p.repeat === false ? "" : "1")}</select></label><label class="pick"><input name="shuffle" type="checkbox" ${p.shuffle ? "checked" : ""}>Orden aleatorio</label></div>
	 <small id="ending">Con una sola pasada, la pantalla vuelve después al horario vigente o se detiene.</small>
 <div class="fields"><label>Transición<select name="type">${entries(transitions)
   .map(([k, t]) => opt(k, t, change.type))
   .join("")}</select></label><label>Velocidad<select name="pace">${entries(
   paces[change.duration]
     ? paces
     : { ...paces, [change.duration]: `${change.duration / 1000} s` },
 )
   .map(([k, t]) => opt(k, t, String(change.duration)))
   .join("")}</select></label></div>
 <button type="button" id="transition" class="transition" aria-label="Ver la transición"></button>
 <small>Pulsa la muestra para repetirla. Así se verá en el televisor.</small>
 <p>Pulsa para añadir. Arrastra para ordenar. Una imagen sin tiempo propio usa el general. Un vídeo dura lo que dura, salvo que elijas un bucle.</p>
 <div class="picker">${val(data.images)
   .filter(usable)
   .map(
     (i) =>
       `<button type="button" data-add="${i.id}" title="${esc(i.name)}">${img(i.id)}${mark(i)}${icon("plus")}</button>`,
   )
   .join("")}</div>
 <div id="sequence"></div>`,
    async (d) =>
      cmd({
        action: "playlist",
        id: copy ? "" : id,
        name: d.name,
        duration: +d.duration,
        shuffle: !!d.shuffle,
        repeat: !!d.repeat,
        transition: { type: d.type, duration: +d.pace },
        items,
      }),
  );
  let turn = 0;
  function sample() {
    const ids = [...items.map((x) => x.id), ...keys(data.images)];
    const pair = [ids[0], ids.find((x) => x !== ids[0]) || ids[0]];
    const box = $("#transition");
    box.innerHTML = img(pair[turn % 2]) + img(pair[++turn % 2]);
    transit(
      { type: f.elements.type.value, duration: +f.elements.pace.value },
      ...box.children,
    );
  }
  f.onchange = (e) => {
    if (["type", "pace"].includes(e.target.name)) sample();
  };
  function list() {
    $("#sequence").innerHTML = items
      .map(
        (x, k) =>
          `<div class="track" draggable="true" data-pos="${k}">${icon("grip-vertical")}${img(x.id)}<span>${esc(data.images[x.id]?.name)}</span>${clip(x.id) ? film(x, k) : pace(x, k)}${ib("up", "arrow-up", "Subir", k) + ib("down", "arrow-down", "Bajar", k) + ib("cut", "x", "Quitar", k)}</div>`,
      )
      .join("");
  }
  const pace = (x, k) =>
    `<input type="number" aria-label="Segundos del elemento ${k + 1}" min="5" max="86400" value="${x.duration ?? ""}" placeholder="Seg.">`;
  const film = (x, k) =>
    `<select data-loop aria-label="Repetición del elemento ${k + 1}">${opt("", "Una vez · " + clock(clip(x.id).duration), x.duration ? "1" : "") + opt("1", "En bucle durante", x.duration ? "1" : "")}</select>${x.duration ? pace(x, k) : ""}${ib("sound", x.sound ? "volume-2" : "volume-x", x.sound ? "Con sonido" : "Sin sonido", k)}`;
  function move(a, b) {
    if (b >= 0 && b < items.length) {
      items.splice(b, 0, items.splice(a, 1)[0]);
      list();
    }
  }
  f.oninput = (e) => {
    const row = e.target.closest(".track");
    if (!row) return;
    const x = items[row.dataset.pos];
    if (e.target.dataset.loop === undefined)
      x.duration = e.target.value ? +e.target.value : null;
    else {
      // Propose a whole number of repetitions near one minute.
      const length = clip(x.id).duration;
      x.duration = e.target.value
        ? Math.max(5, Math.round(Math.max(1, Math.round(60 / length)) * length))
        : null;
      list();
    }
  };
  f.onclick = (e) => {
    let b = e.target.closest("button");
    if (!b) return;
    if (b.id === "transition") sample();
    if (b.dataset.add) {
      items.push({ id: b.dataset.add });
      list();
    }
    const k = +b.dataset.id;
    if (b.dataset.act === "cut") {
      items.splice(k, 1);
      list();
    }
    if (b.dataset.act === "sound") {
      items[k].sound = !items[k].sound;
      list();
    }
    if (b.dataset.act === "up") move(k, k - 1);
    if (b.dataset.act === "down") move(k, k + 1);
  };
  f.ondragstart = (e) => {
    drag = e.target.closest(".track")?.dataset.pos;
  };
  f.ondragover = (e) => e.preventDefault();
  f.ondrop = (e) => {
    e.preventDefault();
    if (drag != null) move(+drag, +e.target.closest(".track")?.dataset.pos);
  };
  list();
  sample();
}
function show(id, playlist) {
  let p = playlist ? data.lists[id] : { items: [{ id }] },
    i = 0;
  const slides = [...p.items];
  if (p.shuffle)
    for (let k = slides.length - 1; k > 0; k--) {
      let n = Math.floor(Math.random() * (k + 1));
      [slides[k], slides[n]] = [slides[n], slides[k]];
    }
  function step() {
    let x = slides[i++ % slides.length];
    const old = preview.querySelector("img:last-of-type");
    preview.innerHTML =
      img(x.id, "uhd") +
      (clip(x.id)?.ready && !clip(x.id).missing
        ? `<video src="video/${x.id}?v=${data.images[x.id].rev}" poster="image/${x.id}/uhd?v=${data.images[x.id].rev}" autoplay playsinline ${playlist ? (x.sound ? "" : "muted") : "controls"} ${x.duration || slides.length === 1 ? "loop" : ""}></video>`
        : "") +
      ib("closepreview", "x", "Cerrar vista previa");
    if (old && playlist) {
      preview.prepend(old);
      transit(transitionOf(p), old, preview.querySelector("img:last-of-type"));
    }
    if (playlist) previewTimer = setTimeout(step, lasts(x, p) * 1000);
  }
  preview.onclose = () => {
    clearTimeout(previewTimer);
    preview.innerHTML = "";
  };
  preview.innerHTML = "";
  step();
  preview.showModal();
}
async function post(path, body) {
  const r = await fetch(path, {
    method: "POST",
    headers: { "X-HassCast": "1" },
    body,
  });
  const answer = await r.json().catch(() => ({}));
  if (!r.ok) {
    const error = Error(answer.error || "No se pudo subir el archivo.");
    error.final = r.status === 400;
    throw error;
  }
  return answer;
}
// Large files travel in pieces, so a short network failure only repeats one.
async function pieces(file, name, replace) {
  const { id, chunk } = await post(
    "media",
    JSON.stringify({ name, category, replace, size: file.size }),
  );
  try {
    for (let at = 0; at < file.size; at += chunk) {
      sending(file.name, at / file.size);
      for (let attempt = 0; ; attempt++) {
        try {
          await post(`media/${id}?offset=${at}`, file.slice(at, at + chunk));
          break;
        } catch (e) {
          if (e.final || attempt === 4) throw e;
          await new Promise((done) => setTimeout(done, 1500 * (attempt + 1)));
        }
      }
    }
    sending(file.name, 1);
    update(await post(`media/${id}/finish`));
  } catch (e) {
    post(`media/${id}/drop`).catch(() => {});
    throw e;
  }
}
let uploading = 0;
function sending(name, share) {
  const bar = $("#sending");
  bar.hidden = share === undefined;
  if (bar.hidden) return;
  bar.innerHTML = `<span>${esc(name)}</span><small>${share === 1 ? "Comprobando…" : Math.floor(share * 100) + " %"}</small><progress max="1" value="${share}"></progress>`;
}
window.onbeforeunload = (e) => uploading && e.preventDefault();
async function upload(items) {
  const errors = [],
    replace = replacing;
  let ok = 0;
  items = [...items];
  replacing = "";
  files.value = "";
  uploading++;
  for (const file of items) {
    const name = file.name.replace(/[.][^.]+$/, "").slice(0, 100) || "Archivo";
    try {
      if (!file.size) throw Error("El archivo está vacío.");
      if (/^image[/](jpeg|png|webp)$/.test(file.type)) {
        if (file.size > 20 * 1024 * 1024)
          throw Error("Máximo 20 MB por imagen.");
        await api(
          "upload?" + new URLSearchParams({ name, category, replace }),
          file,
        );
      } else {
        if (file.size > 4 * 1024 ** 3) throw Error("Máximo 4 GB por vídeo.");
        await pieces(file, name, replace);
      }
      ok++;
    } catch (e) {
      errors.push(file.name + ": " + e.message);
    }
  }
  uploading--;
  if (!uploading) sending();
  toast(errors.join("\n") || `Archivos guardados · ${ok}`);
}
async function browse(path = "") {
  const res = await fetch("local?" + new URLSearchParams({ path }));
  const r = await res.json();
  if (!res.ok) throw Error(r.error);
  const f = form(
    "Añadir desde Home Assistant",
    `<p>Carpeta Media${r.path ? " / " + esc(r.path.replaceAll("/", " / ")) : ""}. HassCast guarda una copia preparada y no cambia el original.</p>
	 ${r.parent === null ? "" : btn("local", "chevron-left", "Volver", r.parent, "ghost")}
	 <div class="files">${
     r.entries
       .map((x) =>
         x.folder
           ? btn("local", "folder", x.name, x.path, "ghost")
           : `<label class="pick"><input type="checkbox" name="file" value="${esc(x.path)}"><span>${esc(x.name)}<small>${bytes(x.size)}</small></span></label>`,
       )
       .join("") || "<p>No hay imágenes ni vídeos en esta carpeta.</p>"
   }</div>`,
    async () => {
      const chosen = new FormData(f).getAll("file");
      if (!chosen.length) throw Error("Elige al menos un archivo.");
      for (const path of chosen)
        update(await post("local", JSON.stringify({ path, category })));
      toast(`Archivos añadidos · ${chosen.length}`);
    },
    "Añadir",
  );
}
files.onchange = () => upload(files.files);
document.ondragover = (e) => {
  if (page === 2 && !modal.open) e.preventDefault();
};
document.ondrop = (e) => {
  if (page === 2 && !modal.open) {
    e.preventDefault();
    replacing = "";
    upload(e.dataTransfer.files);
  }
};
document.onchange = (e) => {
  if (["hScreen", "hKind"].includes(e.target.id)) {
    hScreen = $("#hScreen").value;
    hKind = $("#hKind").value;
    cursors = [0];
    logRows();
  }
  if (e.target.id === "category") {
    category = e.target.value;
    draw();
  }
  if (e.target.id === "group") {
    group = e.target.value;
    draw();
  }
};
document.onclick = async (event) => {
  const b = event.target.closest("[data-act]");
  if (!b) return;
  const { act, id } = b.dataset;
  try {
    if (
      [
        "week",
        "rule",
        "automatic",
        "toggle_rule",
        "delete_rule",
        "follow",
      ].includes(act)
    )
      return scheduleAction(act, id);
    if (act === "page") {
      if (+id === page) return;
      page = +id;
      draw();
      scrollTo(0, 0);
    }
    if (act === "demo") {
      demo = !demo;
      b.innerHTML =
        icon("timer") + (demo ? "Ver hora real" : "Simular medianoche");
      showYear();
    }
    if (act === "reconnect") showYear();
    if (act === "enlarge") $("#animation").classList.toggle("wide");
    if (act === "planYear" || act === "cancelYear")
      planYear(act === "cancelYear");
    if (act === "chooseYear" || act === "endYear") sendYear(act === "endYear");
    if (act === "inspect") {
      hScreen = id;
      hKind = "";
      cursors = [0];
      draw();
      $(".journal").scrollIntoView({ behavior: "smooth" });
    }
    if (act === "recent") {
      cursors = [0];
      logRows();
    }
    if (act === "newer") {
      cursors.pop();
      logRows();
    }
    if (act === "older") {
      cursors.push(+id);
      logRows();
    }
    if (act === "syncNow") {
      group = "";
      targets("", "sync");
      $("#start").hidden = true;
    }
    if (act === "cancel") modal.close();
    if (act === "closepreview") preview.close();
    if (act === "assign") assign(id);
    if (act === "pair_tv") pairTv(id);
    if (act === "tv_access") accessForm(id);
    if (act === "discover") {
      await cmd({ action: "discover" });
      toast("Dispositivos actualizados");
    }
    if (
      [
        "pause",
        "resume",
        "next",
        "previous",
        "restart",
        "stop",
        "return",
      ].includes(act)
    )
      await cmd({ action: "control", command: act, targets: [id] });
    if (act === "play" || act === "multi") targets(id, "play");
    if (act === "local") await browse(id);
    if (act === "cancel_video") await cmd({ action: act, id });
    if (act === "upload" || act === "replace") {
      replacing = id;
      files.multiple = !id;
      files.click();
    }
    if (act === "view" || act === "preview") show(id, act === "preview");
    if (act === "playlist" || act === "duplicate")
      editor(id, act === "duplicate");
    if (act === "edit_image") {
      const i = data.images[id];
      form(
        i.video ? "Editar vídeo" : "Editar imagen",
        `<label>Nombre<input required name="name" maxlength="100" value="${esc(i.name)}"></label><label>Categoría<input name="category" maxlength="60" value="${esc(i.category)}"></label>`,
        (d) => cmd({ ...d, id, action: act }),
      );
    }
    if (["delete_image", "delete_playlist", "remove"].includes(act)) {
      let name = (data.images[id] || data.lists[id] || data.screens[id]).name;
      form(
        act === "remove" ? "Quitar pantalla" : "Eliminar elemento",
        `<p>¿Quieres quitar «${esc(name)}» de HassCast?</p>${act === "remove" && isTv(id) ? "<p>Para volver a usar este televisor tendrás que emparejarlo otra vez.</p>" : ""}`,
        () => cmd({ action: act, id }),
        "Confirmar",
      );
    }
    if (act === "network")
      form(
        "Configurar red",
        `<label>IPv4 de Home Assistant<input name="host" value="${esc(data.host)}" placeholder="Automática"></label><label>Puerto externo<input type="number" min="1" max="65535" name="port" required value="${data.port}"></label><small>Usa el mismo puerto publicado en Red de la app. Deja la IP vacía para detección automática.</small>`,
        (d) => cmd({ ...d, action: "settings" }),
      );
  } catch (e) {
    toast(e.message);
  }
};
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") $("#animation")?.classList.remove("wide");
});
document.addEventListener("click", (e) => {
  if (e.target.id === "animation") e.target.classList.remove("wide");
});
api("state").catch(() => toast("No se pudo cargar el panel. Reintentando…"));
live();
