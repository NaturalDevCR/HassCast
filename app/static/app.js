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
];
const img = (id, kind = "thumb") =>
  `<img loading="lazy" alt="${esc(data.images[id]?.name)}" src="image/${id}/${kind}?v=${data.images[id]?.rev}">`;
const opt = (value, name, sel) =>
  `<option value="${esc(value)}" ${value === sel ? "selected" : ""}>${esc(name)}</option>`;
const listOpts = (pid, empty = "Sin asignar") =>
  opt("", empty, pid) +
  val(data.lists)
    .map((p) => opt(p.id, p.name, pid))
    .join("");
const readForm = (f) => Object.fromEntries(new FormData(f));
const states = {
  playing: "En reproducción",
  paused: "En pausa",
  idle: "En espera",
  off: "Cast inactivo",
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
  data = d;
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
          ? "La imagen supera los 20 MB."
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
$("#logo").innerHTML = icon("cast");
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
  const mode = data.status[e].mode,
    active = mode !== "stopped";
  return `<div class="controls">${active ? ib("previous", "skip-back", "Anterior", e) : ""}
 ${mode === "playing" ? ib("pause", "pause", "Pausar", e, "primary") : ib(mode === "paused" ? "resume" : "play", "play", mode === "paused" ? "Reanudar" : "Reproducir", e, "primary")}
 ${active ? ib("next", "skip-forward", "Siguiente", e) + ib("stop", "square", "Detener", e) + ib("restart", "rotate-ccw", "Reiniciar", e) + ib("play", "list-video", "Cambiar playlist", e) : btn("assign", "pencil", "Configurar", e, "ghost")}</div>`;
}
function card([e, s]) {
  const st = data.status[e],
    p = data.lists[st.playlist || s.playlist],
    id = st.image || p?.items[0].id;
  const detail = st.confirmed
    ? "Confirmada por Cast"
    : st.fetched
      ? "Descarga solicitada"
      : "Estimada";
  return `<article class="screen"><div class="row"><h2>${esc(s.name)}</h2>${status(e)}</div>
 <div class="display">${id ? img(id) : icon("monitor")}<span>${st.mode === "stopped" ? (id ? "Vista previa" : "Sin contenido") : st.mode === "paused" ? "En pausa" : detail}</span></div>
 <div class="row"><div><b>${esc(st.temporary ? "Imagen temporal" : p?.name || "Sin playlist")}</b><small>${esc(data.images[id]?.name || "Asigna una playlist para empezar")}</small></div>${id ? ib("view", "expand", "Ampliar", id) : ""}</div>
 ${st.rule && data.rules[st.rule] ? `<small>Horario · ${esc(data.rules[st.rule].name)}</small>` : ""}
 ${data.automatic && data.holds.includes(e) ? "<small>Programación suspendida para esta pantalla</small>" : ""}
 ${data.automatic && val(data.rules).some((r) => r.targets.includes(e)) ? btn("follow", "calendar-days", "Volver al horario", e, "ghost") : ""}
 ${st.error ? `<p class="warn">${esc(st.error)}</p>` : ""}${tools(e)}</article>`;
}
function welcome() {
  const steps = [
    [
      "images",
      "Sube tus imágenes",
      "JPG, PNG o WebP",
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
    ["monitor", "Elige tus pantallas", "Uno o varios TV", 1, 0],
  ];
  return `<section class="welcome"><div><small>GOOGLE CAST</small><h2>Tu primera presentación</h2><p>Elige qué mostrar en cada pantalla. Tú decides cuándo comienza la reproducción.</p>${btn("assign", "plus", "Elegir pantallas", "", "primary")}</div><div class="art"><div class="sun"></div><div class="peak"></div><div class="peak second"></div>${icon("cast")}</div></section>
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
  return `<div class="row group"><select id="group" aria-label="Grupo de pantallas">${opt("", "Todas las pantallas", group) + groups.map((g) => opt(g, g, group)).join("")}</select>${btn("multi", "cast", "Controlar selección", "", "secondary")}</div>`;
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
      n ? btn("assign", "plus", "Añadir pantallas", "", "primary") : "",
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
        btn("assign", "plus", "Elegir pantallas", "", "primary"),
    ) +
    (keys(data.screens).length
      ? groupControls() +
        entries(data.screens)
          .filter(([, s]) => !group || s.group === group)
          .map(
            ([e, s]) =>
              `<article class="row line"><div class="name">${icon("monitor")}<div><b>${esc(s.name)}</b><small>${esc(e)}</small></div></div>${status(e)}<span>${esc(s.group || "Sin grupo")}</span><b>${esc(data.lists[s.playlist]?.name || "Sin playlist")}</b><div class="tools">${ib("assign", "pencil", "Editar", e) + ib("remove", "trash-2", "Quitar", e)}</div></article>`,
          )
          .join("")
      : empty(
          "monitor",
          "Elige uno o varios televisores",
          `Hay ${keys(data.devices).length} dispositivos Google Cast detectados. Guardar una asignación no inicia la reproducción.`,
          btn(
            "assign",
            "monitor-check",
            "Configurar pantallas",
            "",
            "secondary",
          ),
        ))
  );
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
      `${keys(data.images).length} imágenes guardadas en este dispositivo`,
      btn("upload", "image-plus", "Subir imágenes", "", "primary"),
    ) +
    `<button id="drop" data-act="upload">${icon("cloud-upload")} Arrastra aquí tus imágenes <small>JPG, PNG o WebP · 20 MB por archivo</small></button>
 ${cats.length ? `<select id="category" aria-label="Categoría">${opt("", "Todas las categorías", category) + cats.map((c) => opt(c, c, category)).join("")}</select>` : ""}
 <div class="grid photos">${val(data.images)
   .filter((i) => !category || category === i.category)
   .map(
     (i) =>
       `<article><button class="photo" data-act="view" data-id="${i.id}">${img(i.id)}</button><b>${esc(i.name)}</b><small>${esc(i.category || "Sin categoría")}</small><div class="tools">${ib("edit_image", "pencil", "Editar", i.id) + ib("replace", "refresh-cw", "Reemplazar", i.id) + ib("delete_image", "trash-2", "Eliminar", i.id)}</div></article>`,
   )
   .join("")}</div>`
  );
}
function playlists() {
  return (
    head(
      "Playlists",
      "Organiza secuencias en bucle y ajusta sus tiempos.",
      btn("playlist", "plus", "Nueva playlist", "", "primary"),
    ) +
    (keys(data.lists).length
      ? `<div class="grid photos">${val(data.lists)
          .map(
            (p) =>
              `<article><button class="photo" data-act="preview" data-id="${p.id}">${img(p.items[0].id)}${icon("circle-play")}</button><b>${esc(p.name)}</b><small>${p.items.length} imágenes · ${p.items.reduce((a, x) => a + (x.duration || p.duration), 0)} s · ${p.shuffle ? "Aleatoria" : "En orden"}</small><div class="tools">${ib("playlist", "pencil", "Editar", p.id) + ib("preview", "eye", "Previsualizar", p.id) + ib("duplicate", "copy", "Duplicar", p.id) + ib("delete_playlist", "trash-2", "Eliminar", p.id)}</div></article>`,
          )
          .join("")}</div>`
      : empty(
          "list-video",
          "Crea tu primera playlist",
          "Primero añade imágenes a la biblioteca.",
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
    `<article class="row schedule-state"><div><b>${data.automatic ? "Programación activa" : "Programación desactivada"}</b><small>${data.automatic ? "Los horarios habilitados pueden iniciar la reproducción." : "Puedes preparar horarios sin enviar contenido a ningún TV."}</small></div>
 ${btn("automatic", data.automatic ? "pause" : "play", data.automatic ? "Desactivar programación" : "Activar programación", "", "secondary", !data.automatic && (!active.length || !data.timezone) ? "disabled" : "")}</article>` +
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
  if (!keys(data.screens).length || !keys(data.lists).length) {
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
        ? `<p>Los horarios pueden iniciar la reproducción ahora y tras reiniciar HassCast en estas pantallas.</p><b>${esc(affected.join(", "))}</b><p>El televisor podría cambiar de entrada.</p>`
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

function settings() {
  return (
    head("Configuración", "Conexión de los televisores con HassCast.") +
    `<article class="settings"><h2>Servidor de imágenes</h2><p>${esc(data.base || "No se detectó una dirección local")}</p><p>Los televisores necesitan acceso a esta dirección por TCP. Si están en otra VLAN, permite solo este puerto hacia el servidor. Mantenlo fuera de Internet.</p>${btn("network", "pencil", "Configurar red", "", "secondary")}</article><article class="settings"><h2>Confirmación de la reproducción</h2><p>Estimada indica la imagen prevista por el reloj. Una solicitud de descarga prueba que se pidió el archivo. Confirmada indica que Cast informa de esa imagen en reproducción o pausa.</p><p>Cast inactivo describe el receptor. El televisor podría estar mostrando otra entrada.</p></article>`
  );
}
function draw() {
  $("nav").innerHTML = pages
    .map(([n, i], k) => btn("page", i, n, k, page === k ? "active" : ""))
    .join("");
  $("main").innerHTML =
    (data.warning ? `<p class="warn">${esc(data.warning)}</p>` : "") +
    [dashboard, screens, library, playlists, planner, settings][page]();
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
  modal.showModal();
  return f;
}
function assign(id) {
  const ids = id
    ? [id]
    : [...new Set([...keys(data.devices), ...keys(data.screens)])];
  if (!ids.length)
    return toast(
      "No hay dispositivos Cast. Revisa la integración y actualiza.",
    );
  const f = form(
    "Asignar pantallas",
    `<p>Marca los televisores que quieres configurar. Los demás conservarán sus ajustes.</p>
 <label>Playlist común para los marcados<select id="common">${listOpts("", "Usar selección individual")}</select></label>
 ${ids
   .map((e, k) => {
     let s = data.screens[e];
     return `<section class="device">
 <label class="pick"><input type="checkbox" data-e="${esc(e)}" ${id ? "checked" : ""}><span>${esc(data.devices[e]?.name || s?.name)}<small>${esc(e)}</small></span>${status(e)}</label>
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
function targets(id, command) {
  let ids = id
    ? [id]
    : keys(data.screens).filter(
        (e) => !group || data.screens[e].group === group,
      );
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
 <p>Al reproducir puedes cambiar la entrada del TV. Elegir una playlist común también actualiza la asignación.</p></div>`,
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
    return toast("Sube imágenes antes de crear una playlist.");
  }
  let p = structuredClone(
    data.lists[id] || { name: "", duration: 15, items: [] },
  );
  let items = p.items,
    drag;
  const f = form(
    copy ? "Duplicar playlist" : id ? "Editar playlist" : "Nueva playlist",
    `
 <div class="fields"><label>Nombre<input name="name" required maxlength="100" placeholder="Ej. Bienvenida" value="${esc(p.name + (copy ? " (copia)" : ""))}"></label><label>Segundos por imagen<input name="duration" required type="number" min="5" max="86400" value="${p.duration}"></label></div>
 <label class="pick"><input name="shuffle" type="checkbox" ${p.shuffle ? "checked" : ""}>Orden aleatorio</label>
 <p>Pulsa para añadir imágenes. Arrastra para ordenarlas y deja en blanco los tiempos individuales para usar el general.</p>
 <div class="picker">${val(data.images)
   .map(
     (i) =>
       `<button type="button" data-add="${i.id}" title="${esc(i.name)}">${img(i.id)}${icon("plus")}</button>`,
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
        items,
      }),
  );
  function list() {
    $("#sequence").innerHTML = items
      .map(
        (x, k) =>
          `<div class="track" draggable="true" data-pos="${k}">${icon("grip-vertical")}${img(x.id)}<span>${esc(data.images[x.id]?.name)}</span><input type="number" aria-label="Segundos de imagen ${k + 1}" min="5" max="86400" value="${x.duration ?? ""}" placeholder="Seg.">${ib("up", "arrow-up", "Subir", k) + ib("down", "arrow-down", "Bajar", k) + ib("cut", "x", "Quitar", k)}</div>`,
      )
      .join("");
  }
  function move(a, b) {
    if (b >= 0 && b < items.length) {
      items.splice(b, 0, items.splice(a, 1)[0]);
      list();
    }
  }
  f.oninput = (e) => {
    const row = e.target.closest(".track");
    if (row)
      items[row.dataset.pos].duration = e.target.value ? +e.target.value : null;
  };
  f.onclick = (e) => {
    let b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.add) {
      items.push({ id: b.dataset.add });
      list();
    }
    const k = +b.dataset.id;
    if (b.dataset.act === "cut") {
      items.splice(k, 1);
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
    preview.innerHTML =
      img(x.id, "uhd") + ib("closepreview", "x", "Cerrar vista previa");
    if (playlist)
      previewTimer = setTimeout(step, (x.duration || p.duration) * 1000);
  }
  preview.onclose = () => clearTimeout(previewTimer);
  step();
  preview.showModal();
}
async function upload(items) {
  let errors = [],
    ok = 0;
  for (let file of [...items]) {
    try {
      if (file.size > 20 * 1024 * 1024) throw Error("Máximo 20 MB.");
      const q = new URLSearchParams({
        name: file.name.slice(0, 100),
        category,
        replace: replacing,
      });
      await api("upload?" + q, file);
      ok++;
    } catch (e) {
      errors.push(file.name + ": " + e.message);
    }
  }
  replacing = "";
  files.value = "";
  toast(errors.join("\n") || `Imágenes guardadas · ${ok}`);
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
      page = +id;
      draw();
      scrollTo(0, 0);
    }
    if (act === "cancel") modal.close();
    if (act === "closepreview") preview.close();
    if (act === "assign") assign(id);
    if (act === "discover") {
      await cmd({ action: "discover" });
      toast(data.warning || "Dispositivos actualizados");
    }
    if (
      ["pause", "resume", "next", "previous", "restart", "stop"].includes(act)
    )
      await cmd({ action: "control", command: act, targets: [id] });
    if (act === "play" || act === "multi") targets(id, "play");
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
        "Editar imagen",
        `<label>Nombre<input required name="name" maxlength="100" value="${esc(i.name)}"></label><label>Categoría<input name="category" maxlength="60" value="${esc(i.category)}"></label>`,
        (d) => cmd({ ...d, id, action: act }),
      );
    }
    if (["delete_image", "delete_playlist", "remove"].includes(act)) {
      let name = (data.images[id] || data.lists[id] || data.screens[id]).name;
      form(
        act === "remove" ? "Quitar pantalla" : "Eliminar elemento",
        `<p>¿Quieres quitar «${esc(name)}» de HassCast?</p>`,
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
api("state").catch(() => toast("No se pudo cargar el panel. Reintentando…"));
live();
