"use strict";
const $ = (s) => document.querySelector(s),
  all = (s) => [...document.querySelectorAll(s)];
// The text in this file is English. ES holds the Spanish version of each one.
const spanish = localStorage.hasscastLanguage
    ? localStorage.hasscastLanguage === "es"
    : navigator.language.startsWith("es"),
  locale = spanish ? "es-CR" : "en-US";
const fill = (text, args) => {
  let n = 0;
  return text.replace(/\{\}/g, () => args[n++]);
};
const t = (text, ...args) => fill((spanish && ES[text]) || text, args);
const patterns = Object.entries(ES)
  .flat()
  .filter((text) => text.includes("{}"))
  .map((text) => [
    text,
    RegExp(
      `^${text
        .split("{}")
        .map((part) => part.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"))
        .join("(.+)")}$`,
    ),
  ]);
const english = Object.fromEntries(
  Object.entries(ES).map(([en, es]) => [es, en]),
);
// The server writes in English. Its history may keep Spanish from older versions.
const say = (text) => {
  if (!text) return text;
  const known = english[text] || text;
  if (known in ES) return t(known);
  for (const [pattern, test] of patterns) {
    const found = text.match(test);
    if (found)
      return t(english[pattern] || pattern, ...found.slice(1).map(say));
  }
  return text;
};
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
  [t("Overview"), "layout-dashboard"],
  [t("Screens"), "monitor"],
  [t("Library"), "images"],
  ["Playlists", "list-video"],
  [t("Schedule"), "calendar-days"],
  [t("Settings"), "settings-2"],
  [t("Monitoring"), "radio"],
  [t("New Year"), "timer"],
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
const listOpts = (pid, empty = t("Not assigned")) =>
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
    : t("Google Cast · No longer works");
const readForm = (f) => Object.fromEntries(new FormData(f));
const states = {
  playing: t("Playing"),
  paused: t("Paused"),
  idle: t("Idle"),
  unavailable: t("Offline"),
  unknown: t("No data"),
  buffering: t("Loading"),
  on: t("On"),
};
let data,
  page = 0,
  category = "",
  group = "",
  search = "",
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
  const node = $("#toast");
  if (node) document.body.append(node);
};
// What each page draws. Times and counters change all the time, and drawing the
// page again for them would close its menus and move the focus.
const visible = (d) => {
  if (!d) return "";
  const { status, devices, history_version, ...rest } = d;
  if (page === 2) return JSON.stringify(d.images);
  if ([3, 4, 5].includes(page)) return JSON.stringify(rest);
  const rows = entries(status).map(
    ([e, { checked, video, offset_ms, retries, last_error, ...s }]) => [e, s],
  );
  return JSON.stringify([rest, devices, rows]);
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
        opt("", t("Night sky"), selected) +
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
  if (page !== 6 && page !== 7 && visible(old) === visible(d)) return;
  draw();
}
async function api(path, body) {
  const r = await fetch(
    path,
    body ? { method: "POST", headers: { "X-HassCast": "1" }, body } : {},
  );
  if (!r.ok)
    throw Error(
      say((await r.json().catch(() => ({}))).error) ||
        (r.status === 413
          ? t("The file is too large.")
          : t("The operation could not be completed.")),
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
      api("state").catch(() => toast(t("Reconnecting…")));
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
document.documentElement.lang = spanish ? "es" : "en";
$("#theme").title = $("#theme").ariaLabel = t("Change theme");
$("#language").ariaLabel = t("Language");
$("#language").value = spanish ? "es" : "en";
$("#language").onchange = (e) => {
  localStorage.hasscastLanguage = e.target.value;
  location.reload();
};
$("main").innerHTML = `<p>${t("Connecting to HassCast…")}</p>`;
function head(title, sub, actions = "") {
  return `<div class="row heading"><div><h1>${esc(title)}</h1><p>${esc(sub)}</p></div><div class="tools">${actions}</div></div>`;
}
function empty(ico, title, body, action = "") {
  return `<section class="empty">${icon(ico)}<h2>${title}</h2><p>${body}</p>${action}</section>`;
}
function status(e) {
  const state = data.devices[e]?.state || "unknown";
  return `<span class="badge ${["unavailable", "unknown"].includes(state) ? "muted" : "ok"}">${states[state] || t("Available")}</span>`;
}
function tools(e) {
  if (data.status[e].countdown)
    return `<div class="controls">${btn("return", "rotate-ccw", t("End countdown"), e, "secondary")}${ib("stop", "square", t("Stop"), e)}</div>`;
  const mode = data.status[e].mode,
    running = mode !== "stopped";
  return `<div class="controls">${running ? ib("previous", "skip-back", t("Previous"), e) : ""}
 ${mode === "playing" ? ib("pause", "pause", t("Pause"), e, "primary") : ib(mode === "paused" ? "resume" : "play", "play", mode === "paused" ? t("Resume") : t("Play"), e, "primary")}
 ${running ? ib("next", "skip-forward", t("Next"), e) + ib("stop", "square", t("Stop"), e) + ib("restart", "rotate-ccw", t("Restart"), e) + ib("play", "list-video", t("Change playlist"), e) : btn("assign", "pencil", t("Configure"), e, "ghost")}</div>`;
}
function retired(e) {
  const name = data.screens[e].name;
  return (
    btn("pair_tv", "tv", t("Move to Google TV"), e, "primary") +
    ib("remove", "trash-2", t("Remove {}", name), e)
  );
}
function card([e, s]) {
  if (!isTv(e))
    return `<article class="screen"><div class="row"><h2>${esc(s.name)}</h2><span class="badge muted">${t("Retired")}</span></div>
	 <div class="display">${icon("tv")}</div><p>${t("It used Google Cast. Install HassCast on the TV and move it here. It keeps its playlist and schedules.")}</p>
	 <div class="controls">${retired(e)}</div></article>`;
  const st = data.status[e],
    p = data.lists[st.playlist || s.playlist],
    id = st.countdown ? null : st.image || p?.items[0].id;
  const detail = st.confirmed
    ? t("Confirmed by the TV")
    : st.fetched
      ? t("Download requested")
      : t("Estimated");
  return `<article class="screen"><div class="row"><h2>${esc(s.name)}</h2>${status(e)}</div>
 <div class="display">${id ? img(id) : icon("monitor")}<span>${st.mode === "stopped" ? (id ? t("Preview") : t("No content")) : st.mode === "paused" ? t("Paused") : detail}</span></div>
 <div class="row"><div><b>${esc(st.countdown ? t("Countdown") : st.temporary ? t("Temporary content") : p?.name || t("No playlist"))}</b><small>${esc(st.countdown ? data.new_year?.zone : asset(id)?.name || t("Assign a playlist to begin"))}</small></div>${data.images[id] ? ib("view", "expand", t("Enlarge"), id) : ""}</div>${st.preparing ? t("<p>Preparing the sent content…</p>") : ""}
 ${st.rule && data.rules[st.rule] ? `<small>${t("Active schedule")} · ${esc(data.rules[st.rule].name)}</small>` : ""}
 ${data.automatic && data.holds.includes(e) ? t("<small>Scheduling is suspended for this screen</small>") : ""}
 ${data.automatic && val(data.rules).some((r) => r.targets.includes(e)) ? btn("follow", "calendar-days", t("Return to schedule"), e, "ghost") : ""}
 ${outdated(e) && p?.items.some((x) => clip(x.id)) ? t('<p class="warn">Update the HassCast app on this TV to watch videos. It shows a still picture for now.</p>') : ""}
	 ${st.error ? `<p class="warn">${esc(say(st.error))}</p>` : ""}${tools(e)}</article>`;
}
function welcome() {
  const steps = [
    [
      "images",
      t("Upload images and videos"),
      t("Also from Home Assistant"),
      2,
      keys(data.images).length,
    ],
    [
      "list-video",
      t("Create a playlist"),
      t("Order and duration"),
      3,
      keys(data.lists).length,
    ],
    ["tv", t("Add your TVs"), t("With the Google TV app"), 1, 0],
  ];
  return `<section class="welcome"><div><small>GOOGLE TV</small><h2>${t("Your first presentation")}</h2><p>${t("Choose what each screen shows. You decide when playback starts.")}</p><div class="tools">${btn("pair_tv", "tv", t("Add Google TV"), "", "primary")}</div></div><div class="art"><div class="sun"></div><div class="peak"></div><div class="peak second"></div>${icon("tv")}</div></section>
 <div class="grid steps">${steps.map(([ic, name, sub, n, count], i) => `<button data-act="page" data-id="${n}"><span class="step">${icon(count ? "circle-check" : ic)}</span><span><b>${i + 1}. ${name}</b><small>${sub}</small></span>${icon("chevron-right")}</button>`).join("")}</div>`;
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
  return `<div class="row group"><select id="group" aria-label="${t("Screen group")}">${opt("", t("All screens"), group) + groups.map((g) => opt(g, g, group)).join("")}</select>${btn("multi", "list-video", t("Control selection"), "", "secondary")}</div>`;
}
function dashboard() {
  const n = keys(data.screens).length,
    playing = val(data.status).filter((s) => s.mode === "playing").length;
  return (
    head(
      t("Overview"),
      n
        ? `${playing} ${t("playing · {} configured", n)}`
        : t("Digital signage"),
      n ? btn("pair_tv", "tv", t("Add Google TV"), "", "primary") : "",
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
      t("Screens"),
      t("Manage your TVs and their playlists."),
      ib("discover", "refresh-cw", t("Refresh devices")) +
        (active().length
          ? ib("identify", "eye", t("Show the name on each TV")) +
            btn("assign", "pencil", t("Configure several"), "", "secondary")
          : "") +
        btn("pair_tv", "tv", t("Add Google TV"), "", "primary"),
    ) +
    (keys(data.screens).some((e) => !isTv(e))
      ? t(
          '<p class="warn">HassCast no longer uses Google Cast. Install the app on those TVs and press Move to Google TV. They keep their playlist, group and schedules.</p>',
        )
      : "") +
    (keys(data.screens).length
      ? groupControls() +
        entries(data.screens)
          .filter(([, s]) => !group || s.group === group)
          .map(([e, s]) =>
            !isTv(e)
              ? `<article class="row line"><div class="name">${icon("tv")}<div><b>${esc(s.name)}</b><small>${esc(origin(e))}</small></div></div><div class="tools">${retired(e)}</div></article>`
              : `<article class="row line"><div class="name">${icon("tv")}<div><b>${esc(s.name)}</b><small>${esc(origin(e))}</small>${access(e)}</div></div>${status(e)}<span>${esc(s.group || t("No group"))}</span><b>${esc(data.lists[s.playlist]?.name || t("No playlist"))}</b><div class="tools">${ib("tv_access", s.control === false || s.choose === false ? "lock" : "lock-open", t("Remote permissions"), e) + ib("tv_display", "monitor-play", t("Rotation and volume"), e) + ib("assign", "pencil", t("Edit"), e) + ib("pair_tv", "refresh-cw", t("Replace the TV"), e) + ib("remove", "trash-2", t("Remove"), e)}</div></article>`,
          )
          .join("")
      : empty(
          "monitor",
          t("Add your first TV"),
          t(
            "Open the HassCast app on the TV and enter the code that it shows. Pairing does not start playback.",
          ),
          btn("pair_tv", "tv", t("Add Google TV"), "", "secondary"),
        ))
  );
}
function summary() {
  const all = val(data.images),
    videos = all.filter((i) => i.video).length,
    photos = all.length - videos;
  return `${photos} ${photos === 1 ? t("image") : t("images")} · ${videos} ${videos === 1 ? t("video") : t("videos")}`;
}
function mark({ video: v }) {
  if (!v) return "";
  return `<span class="mark">${icon("film")}${v.duration ? clock(v.duration) : ""}${v.uhd && v.width >= 3800 ? " · 4K" : ""}</span>`;
}
function condition({ video: v }) {
  if (!v) return "";
  if (v.pending)
    return `<small>${t("Preparing · {}%", v.progress)}</small><progress max="100" value="${v.progress}"></progress>`;
  if (v.missing)
    return t(
      '<small class="warn">The file is missing. Use Replace to restore it.</small>',
    );
  if (v.error) return `<small class="warn">${esc(say(v.error))}</small>`;
  if (v.height > 1080 && !v.uhd) return t("<small>Shown in Full HD</small>");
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
  const total = keys(data.images).length;
  if (total < 2) search = "";
  return (
    head(
      t("Library"),
      summary(),
      btn("local", "folder", t("Add from Home Assistant"), "", "secondary") +
        btn("upload", "cloud-upload", t("Upload files"), "", "primary"),
    ) +
    `<button id="drop" data-act="upload">${icon("cloud-upload")} ${t("Drop images and videos here")} <small>${t("JPG, PNG, WebP, AVIF or HEIC up to 20 MB · MP4, MOV, MKV, WebM, AVI and more up to 4 GB")}</small></button>
 <div class="filters">${total > 1 ? `<input type="search" id="search" value="${esc(search)}" placeholder="${t("Search by name")}" aria-label="${t("Search by name")}">` : ""}
 ${cats.length ? `<select id="category" aria-label="${t("Category")}">${opt("", t("All categories"), category) + cats.map((c) => opt(c, c, category)).join("")}</select>` : ""}</div>
 <div class="grid photos">${val(data.images)
   .filter((i) => !category || category === i.category)
   .map(
     (i) =>
       `<article data-name="${esc(i.name)}"><button class="photo" data-act="view" data-id="${i.id}">${img(i.id)}${mark(i)}</button><b>${esc(i.name)}</b><small>${esc(i.category || t("No category"))}</small>${condition(i)}<div class="tools">${ib("edit_image", "pencil", t("Edit"), i.id)}${i.video?.pending ? ib("cancel_video", "x", t("Cancel preparation"), i.id) : ib("replace", "refresh-cw", t("Replace"), i.id) + ib("delete_image", "trash-2", t("Delete"), i.id)}</div></article>`,
   )
   .join("")}</div><p id="nothing" hidden>${t("Nothing matches this search.")}</p>`
  );
}
// Without case or accents, so "montana" finds "Montaña".
const plain = (s) =>
  s
    .normalize("NFD")
    .replace(/\p{M}/gu, "")
    .toLowerCase();
function filter(nodes, text) {
  const words = plain(text).split(/\s+/).filter(Boolean);
  let found = 0;
  for (const node of nodes) {
    const name = plain(node.dataset.name);
    node.hidden = !words.every((word) => name.includes(word));
    found += !node.hidden;
  }
  return found;
}
function searchLibrary() {
  const nodes = all(".photos [data-name]");
  const found = filter(nodes, search);
  $("#nothing").hidden = !nodes.length || !!found;
}
function playlists() {
  return (
    head(
      "Playlists",
      t("Combine images and videos and set their timing."),
      btn("playlist", "plus", t("New playlist"), "", "primary"),
    ) +
    (keys(data.lists).length
      ? `<div class="grid photos">${val(data.lists)
          .map(
            (p) =>
              `<article><button class="photo" data-act="preview" data-id="${p.id}">${img(p.items[0].id)}${icon("circle-play")}</button><b>${esc(p.name)}</b><small>${p.items.length} ${p.items.length === 1 ? t("item") : t("items")} · ${clock(p.items.reduce((a, x) => a + lasts(x, p), 0))} · ${p.shuffle ? t("Shuffled") : t("In order")} · ${p.repeat === false ? t("Play once") : t("Repeats")}</small><div class="tools">${ib("playlist", "pencil", t("Edit"), p.id) + ib("preview", "eye", t("Preview playlist"), p.id) + ib("duplicate", "copy", t("Duplicate"), p.id) + ib("delete_playlist", "trash-2", t("Delete"), p.id)}</div></article>`,
          )
          .join("")}</div>`
      : empty(
          "list-video",
          t("Create your first playlist"),
          t("First add images or videos to the library."),
          btn("page", "images", t("Go to Library"), "2", "secondary"),
        ))
  );
}
let weekOffset = 0;
const days = [
  t("Mon"),
  t("Tue"),
  t("Wed"),
  t("Thu"),
  t("Fri"),
  t("Sat"),
  t("Sun"),
];
const dayMs = 86400000;
function calendar() {
  if (!data.today)
    return t(
      '<p class="warn">Waiting for the time zone of Home Assistant. Schedules do not run without it.</p>',
    );
  const today = Date.parse(data.today),
    monday =
      today +
      dayMs * (weekOffset * 7 - ((new Date(today).getUTCDay() + 6) % 7));
  const iso = (at) => new Date(at).toISOString().slice(0, 10);
  const dateLabel = (at) =>
    new Date(at).toLocaleDateString(locale, {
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
    const at = monday + i * dayMs;
    const slots = [];
    for (const r of val(data.rules)) {
      if (r.kind === "default") continue;
      const applies = (date, n) =>
        r.kind === "date"
          ? r.date === iso(date)
          : r.days.includes(n) &&
            iso(date) >= (r.since || "") &&
            iso(date) <= (r.until || "9999");
      const overnight = r.end < r.start;
      if (overnight && r.end !== "00:00" && applies(at - dayMs, (i + 6) % 7))
        slots.push({ r, from: "00:00", to: r.end });
      if (applies(at, i))
        slots.push({ r, from: r.start, to: overnight ? "24:00" : r.end });
    }
    slots.sort(
      (a, b) => a.from.localeCompare(b.from) || b.r.priority - a.r.priority,
    );
    return `<section class="day ${today === at ? "today" : ""}"><div>${day}<strong>${new Date(at).getUTCDate()}</strong></div>
 ${slots.map(({ r, from, to }) => `<button data-act="rule" data-id="${r.id}" class="slot ${r.enabled ? "" : "disabled"}"><small>${from} – ${to}</small><b>${esc(r.name)}</b><small>${r.enabled ? "P" + r.priority : t("On hold")} · ${r.targets.length} TV</small></button>`).join("") || '<span class="free">—</span>'}</section>`;
  });
  return `<article class="calendar"><div class="row"><h2>${dateLabel(monday)} – ${dateLabel(monday + 6 * dayMs)}${new Date(monday).getUTCFullYear() === new Date(monday + 6 * dayMs).getUTCFullYear() ? " · " + new Date(monday).getUTCFullYear() : ""}</h2><div class="tools">${ib("week", "chevron-left", t("Previous week"), "-1")}${btn("week", "calendar-days", t("Today"), "0", "ghost")}${ib("week", "chevron-right", t("Next week"), "1")}</div></div><div class="week">${dates.join("")}</div></article>`;
}
const season = (r) =>
  (r.since ? t(" from {}", r.since) : "") +
  (r.until ? t(" until {}", r.until) : "");
function planner() {
  const rules = val(data.rules),
    active = rules.filter((r) => r.enabled);
  return (
    head(
      t("Schedule"),
      data.timezone || t("Waiting for the Home Assistant time zone"),
      btn("rule", "plus", t("New schedule"), "", "primary"),
    ) +
    `<article class="row schedule-state"><div><b>${data.automatic ? t("Weekly schedule on") : t("Weekly schedule off")}</b><small>${data.automatic ? t("Enabled schedules may start playback.") : t("You can prepare schedules without sending anything to a TV.")}</small></div>
 ${btn("automatic", data.automatic ? "pause" : "play", data.automatic ? t("Turn scheduling off") : t("Turn scheduling on"), "", "secondary", !data.automatic && (!active.length || !data.timezone) ? "disabled" : "")}</article>` +
    (data.countdown_schedule
      ? `<article class="row schedule-state"><div><b>${t("New Year")} · ${data.countdown_schedule.started ? t("In progress") : t("Starts apart from the weekly schedule")}</b>${yearSummary(data.countdown_schedule)}</div>${btn("page", "timer", t("View countdown"), "7", "secondary")}</article>`
      : "") +
    calendar() +
    `<div class="row heading schedules"><h2>${t("Schedules and default playlists")}</h2><small>${active.length} ${t("of {} enabled", rules.length)}</small></div>` +
    (rules.length
      ? rules
          .map((r) => {
            const names = r.targets
              .map((e) => data.screens[e]?.name)
              .join(", ");
            const when =
              r.kind === "default"
                ? t("Outside scheduled hours")
                : (r.kind === "date"
                    ? r.date
                    : r.days.map((n) => days[n]).join(", ") + season(r)) +
                  " · " +
                  r.start +
                  " – " +
                  r.end +
                  (r.end < r.start ? t(" (+1 day)") : "");
            return `<article class="row line"><div class="rule-info"><b>${esc(r.name)}</b><small>${esc(when)} · ${t("Priority")} ${r.priority}</small></div><div class="rule-info"><b>${esc(data.lists[r.playlist].name)}</b><small>${esc(names)}</small></div><div class="tools">${btn("toggle_rule", r.enabled ? "circle-check" : "pause", r.enabled ? t("Enabled") : t("On hold"), r.id, r.enabled ? "secondary" : "ghost")}${ib("rule", "pencil", t("Edit schedule"), r.id)}${ib("delete_rule", "trash-2", t("Delete schedule"), r.id)}</div></article>`;
          })
          .join("")
      : empty(
          "calendar-days",
          t("No schedules yet"),
          t(
            "Choose a playlist and one or more screens to prepare your first week.",
          ),
          btn("rule", "plus", t("Create schedule"), "", "secondary"),
        ))
  );
}
function ruleEditor(id) {
  if (!active().length || !keys(data.lists).length) {
    const n = keys(data.lists).length ? 1 : 3;
    form(
      t("Prepare the content"),
      t(
        "<p>A schedule needs a playlist and at least one configured screen.</p>",
      ),
      () => {
        page = n;
        draw();
      },
      n === 1 ? t("Go to Screens") : t("Go to Playlists"),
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
    id ? t("Edit schedule") : t("New schedule"),
    `
 <label>${t("Schedule name")}<input name="name" required maxlength="100" placeholder="${t("E.g. Breakfast")}" value="${esc(r.name)}"></label>
 <div class="fields"><label>${t("Frequency")}<select name="kind">${opt("weekly", t("Weekly"), r.kind) + opt("date", t("Specific date"), r.kind) + opt("default", t("Default"), r.kind)}</select></label>
 <label>Playlist<select required name="playlist">${listOpts(r.playlist, t("Choose a playlist"))}</select></label></div>
 <div id="weekly"><b>${t("Start days")}</b><div class="dayPicker">${days.map((day, i) => `<label><input type="checkbox" name="days" value="${i}" ${r.days?.includes(i) ? "checked" : ""}><span>${day}</span></label>`).join("")}</div>
 <div class="fields"><label>${t("First day (optional)")}<input type="date" name="since" value="${r.since || ""}"></label><label>${t("Last day (optional)")}<input type="date" name="until" value="${r.until || ""}"></label></div></div>
 <label id="specific">${t("Start date")}<input type="date" name="date" value="${r.date || data.today || ""}" required></label>
 <div class="fields" id="times"><label>${t("Start")}<input type="time" name="start" value="${r.start || "08:00"}" required></label><label>${t("End")}<input type="time" name="end" value="${r.end || "18:00"}" required></label></div>
 <small id="scheduleHint"></small>
 <label>${t("Priority")}<input name="priority" type="number" min="0" max="100" value="${r.priority}" required></label>
 <small>${t("The highest number wins. In a tie, the latest start applies, then the newest schedule.")}</small>
 <b>${t("Screens")}</b>${groups.length ? `<label>${t("Select group")}<select id="chooseGroup">${opt("", t("Individual selection"), "") + groups.map((g) => opt(g, g)).join("")}</select></label>` : ""}
 ${entries(data.screens)
   .filter(([e]) => isTv(e) || r.targets.includes(e))
   .map(
     ([e, s]) =>
       `<label class="pick"><input type="checkbox" name="targets" value="${esc(e)}" ${r.targets.includes(e) ? "checked" : ""}>${esc(s.name)}<small>${esc(s.group)}</small></label>`,
   )
   .join("")}
 <label class="pick"><input name="enabled" type="checkbox" ${r.enabled ? "checked" : ""}>${t("Enable this schedule")}</label>
 <small>${data.automatic ? t("An enabled schedule may start playback when you save.") : t("Scheduling is off. Saving does not send anything.")}</small>`,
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
    t("Save schedule"),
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
        ? t(
            "This playlist plays whenever no other schedule is active, also at night.",
          )
        : (data.timezone || t("Time zone pending")) +
          t(" · If the end is before the start, it ends the next day.");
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
      enabled ? t("Turn scheduling on") : t("Turn scheduling off"),
      enabled
        ? `<p>${t("Schedules may start playback on these screens now and after HassCast restarts.")}</p><b>${esc(affected.join(", "))}</b>`
        : t("<p>Scheduled presentations stop. Manual ones continue.</p>"),
      () => cmd({ action: act, enabled }),
      enabled ? t("Turn on") : t("Turn off"),
    );
  }
  if (act === "toggle_rule" || act === "delete_rule") {
    const remove = act === "delete_rule";
    form(
      remove
        ? t("Delete schedule")
        : r.enabled
          ? t("Pause schedule")
          : t("Enable schedule"),
      `<p>${esc(r.name)} · ${esc(r.targets.map((e) => data.screens[e].name).join(", "))}</p><p>${data.automatic ? t("This change may start, replace or stop the current presentation.") : t("Scheduling is still off.")}</p>`,
      () => cmd({ action: act, id, enabled: !r.enabled }),
      t("Confirm"),
    );
  }
  if (act === "follow")
    form(
      t("Return to scheduling"),
      `<p>${esc(data.screens[id].name)} ${t("returns to the current point of its schedule. If no schedule applies, the presentation stops.")}</p>`,
      () => cmd({ action: "control", targets: [id], command: "auto" }),
      t("Return to schedule"),
    );
}

const syncNames = {
  stopped: t("Not playing"),
  solo: t("Single screen"),
  waiting: t("Not enough data"),
  live: t("Live video"),
  temporary: t("Temporary content"),
  paused: t("Different pauses"),
  order: t("Different order"),
  offset: t("Offset"),
  aligned: t("Clocks aligned"),
  confirmed: t("Same content confirmed"),
};
const kinds = {
  playback: t("Playback"),
  error: t("Errors"),
  recovery: t("Recoveries"),
  session: t("Sessions"),
  command: t("Controls"),
};
let hScreen = "",
  hKind = "",
  cursors = [0],
  historyRequest = 0;
function stamp(at) {
  return at
    ? new Date(at * 1000).toLocaleString(locale, {
        dateStyle: "short",
        timeStyle: "medium",
        timeZone: data.timezone || undefined,
      })
    : t("No data");
}
function videoStatus(v) {
  if (!v) return "";
  return `<div class="videoStats"><b>${v.width} × ${v.height} · ${v.fps} fps</b>
 <small>${v.late ? t("Encoder behind by ") + v.late + " s" : t("Server buffer · ") + v.reserve + " s"}</small>
 <small>${v.last_request === null ? t("Waiting for the first video request") : t("Last request, seconds ago: ") + v.last_request + t(" · Longest gap ") + v.max_gap + " s"}</small></div>`;
}
const heats = [t("Normal temperature"), t("Slightly warm"), t("Warm")];
function appStatus(e) {
  const a = data.devices[e]?.app;
  if (!a) return "";
  const facts = [
    a.version && t("App {}", esc(a.version)),
    a.total && t("{} free of {}", bytes(a.free), bytes(a.total)),
    a.heat != null && (heats[a.heat] || t("Too hot")),
  ].filter(Boolean);
  return `${facts.length ? `<small>${facts.join(" · ")}</small>` : ""}${a.old ? `<p class="warn">${t("Update the HassCast app on this TV to use everything in this version.")}</p>` : ""}${a.heat > 2 ? `<p class="warn">${t("The TV is too hot and may slow down. Check its ventilation.")}</p>` : ""}`;
}
function diagnostic([e, s]) {
  const r = data.status[e],
    err = r.last_error,
    delta = r.offset_ms,
    ref = data.screens[r.reference]?.name;
  const content = r.countdown
    ? t("Countdown")
    : r.temporary
      ? t("Temporary content")
      : data.lists[r.playlist]?.name || t("Not playing");
  return `<article class="diagnostic"><div class="row"><h2>${esc(s.name)}</h2>${status(e)}</div>
 <small>${esc(origin(e))}</small>
 <div class="signal ${["offset", "order", "paused", "waiting"].includes(r.sync) ? "warn" : ""}">${icon("radio")} ${esc(syncNames[r.sync])}</div>
 ${ref ? `<small>${delta > 0 ? "+" : ""}${delta} ${t("ms from {} · {} screens", esc(ref), r.peers + 1)}</small>` : ""}
 <p><b>${esc(content)}</b>${r.image ? " · " + esc(asset(r.image)?.name) : ""}</p>
 <small>${r.mode === "stopped" ? t("Stopped") : r.confirmed ? t("The TV confirmed the content") : r.fetched ? t("Download requested") : t("Waiting for confirmation")} · ${r.retries} ${t("retries")}</small>
 ${videoStatus(r.video)}
 <small>${t("Checked")} · ${esc(stamp(r.checked))}</small>
 ${appStatus(e)}
 ${r.error ? `<p class="warn">${esc(say(r.error))}</p>` : err ? `<p>${t("Last error")} · ${esc(stamp(err.at))}<small>${esc(say(err.detail))}</small></p>` : ""}
 ${btn("inspect", "list-filter", t("View history"), e, "ghost")}</article>`;
}
function monitoring() {
  if (!data.screens[hScreen]) hScreen = "";
  const screens = entries(data.screens).filter(([e]) => isTv(e));
  return (
    head(
      t("Monitoring"),
      t("State and synchronization of each presentation."),
      screens.length > 1
        ? btn("syncNow", "refresh-cw", t("Synchronize group"), "", "secondary")
        : "",
    ) +
    (screens.length
      ? `<section class="grid screens">${screens.map(diagnostic).join("")}</section>
 <p class="hint">${t("The offset compares the clocks of screens that share a playlist. It does not measure when each picture appears on the TV.")}</p>`
      : empty(
          "monitor-check",
          t("No assigned screens"),
          t("Choose the TVs that you want to monitor."),
          btn("page", "monitor", t("Screens"), "1", "secondary"),
        )) +
    `<article class="journal"><div class="row"><div><h2>${t("History")}</h2><small>${t("Last 20,000 events")} · ${esc(data.timezone || t("Browser time"))}</small></div>
 <div class="tools"><select id="hScreen" aria-label="${t("Filter by screen")}">${opt("", t("All screens"), hScreen) + screens.map(([e, s]) => opt(e, s.name, hScreen)).join("")}</select>
 <select id="hKind" aria-label="${t("Filter by event")}">${
   opt("", t("All events"), hKind) +
   entries(kinds)
     .map(([k, n]) => opt(k, n, hKind))
     .join("")
 }</select>${ib("recent", "refresh-cw", t("Most recent"))}</div></div>
 <div id="events">${t("Checking…")}</div></article>`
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
 <div><b class="${r.kind === "error" ? "warn" : ""}">${esc(say(r.detail))}</b><small>${esc([r.playlist, r.image].filter(Boolean).join(" · "))}</small></div>
 <div>${r.kind === "playback" ? `<small>${r.requested ? t("Download · ") + esc(stamp(r.requested)) : t("No request recorded")}</small><small>${r.confirmed ? t("Confirmed · ") + esc(stamp(r.confirmed)) : t("Not confirmed")}</small>` : `<span class="badge">${kinds[r.kind]}</span>`}</div></div>`,
        )
        .join("") || t("<p>No events match these filters.</p>")) +
      `<div class="tools">${cursors.length > 1 ? btn("newer", "chevron-left", t("Most recent")) : ""}${more ? btn("older", "chevron-right", t("Older"), events.at(-1).id) : ""}</div>`;
  } catch {
    node.innerText = t("The history could not be read.");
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
    msg.innerText = t("Write the midnight greeting.");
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
        say(info.error) ||
        (demo ? t("Simulation · ") : "") +
          t("January 1, ") +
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
      msg.innerText = t("Preview interrupted. Press Refresh.");
  };
}
function yearPage() {
  const c = data.countdown;
  return (
    head(
      t("New Year"),
      t("Animated countdown to midnight in the chosen time zone."),
    ) +
    `<section class="yearGrid"><div><article class="stage"><div class="row"><h2>${t("Preview")}</h2><div class="tools">${ib("reconnect", "refresh-cw", t("Refresh"))}${ib("enlarge", "maximize-2", t("Enlarge"))}</div></div>
 <img id="animation" alt="${t("Animated countdown")}">
 <p id="eventTime">${t("Preparing the animation…")}</p>
 <div class="tools">${btn("demo", "timer", t("Simulate midnight"), "", "secondary")}<small>${t("Only in this panel")}</small></div></article>
 <div id="yearPlan"></div>
 <article class="sendYear" id="instantYear"><h2>${t("Start now")}</h2><p>${t("The greeting lasts two minutes. Then the previous presentation or the current schedule returns.")}</p>
 <div id="yearActions" class="tools"></div></article></div>
 <article><form id="yearForm"><h2>${t("Customize")}</h2><label>${t("Time zone")}<select name="zone">${zoneOptions(c.zone)}</select></label>
 <small>${t("This setting only affects the countdown.")}</small>
 <label>${t("Background image")}<select name="background">${
   opt("", t("Night sky"), c.background) +
   val(data.images)
     .map((i) => opt(i.id, i.name, c.background))
     .join("")
 }</select></label>
 ${btn("upload", "image-plus", t("Upload to the library"), "", "ghost")}
 <label>${t("Language of the countdown")}<select name="language">${opt("en", "English", c.language || "es") + opt("es", "Español", c.language || "es")}</select></label>
 <label>${t("Midnight greeting")}<input required maxlength="42" name="headline" value="${esc(c.headline)}"></label>
 <button type="submit" class="primary">${icon("check")}${t("Save countdown")}</button></form></article></section>`
  );
}
function zoneOptions(selected) {
  return (
    opt("", "Home Assistant · " + (data.timezone || t("Offline")), selected) +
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
  return `<article class="sendYear yearPlan"><div class="row"><h2>${icon("calendar-days")} ${t("Scheduled start")}</h2><span class="badge ${p ? "ok" : ""}">${p ? t("Scheduled") : t("Not scheduled")}</span></div>
 ${p ? yearSummary(p) : `<p>${configured ? t("Choose the date, the time and the TVs for a single show.") : t("Add the TVs to choose a start date and time. You can save them without a playlist.")}</p>`}
 <div class="tools">${p ? btn("planYear", "pencil", t("Edit start"), "", "secondary") + btn("cancelYear", "x", t("Cancel start"), "", "ghost") : configured ? btn("planYear", "clock", t("Schedule start"), "", "primary") : btn("assign", "monitor", t("Configure screens"), "", "secondary")}</div></article>`;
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
      t("Cancel the scheduled start?"),
      yearSummary(p) + t("<p>The countdown will not start automatically.</p>"),
      async () => {
        await cmd({ action: "cancel_countdown", id: p.id });
        toast(t("Start cancelled"));
      },
      t("Yes, cancel start"),
    );
    return;
  }
  if (editing) return toast(t("Save the changes before scheduling."));
  const event = p?.event || data.new_year;
  if (!event) return toast(t("First save a valid time zone."));
  const last = event.year - 1 + "-12-31";
  const f = form(
    p ? t("Edit start") : t("Schedule start"),
    `<div class="yearSummary"><b>${t("New Year's Day")} ${event.year} · ${esc(event.zone)}</b><small>${t("The time belongs to the time zone of the countdown.")}</small></div>
 <div class="fields"><label>${t("Start date")}<input type="date" name="date" required max="${last}" value="${p?.date || last}"></label><label>${t("Start time")}<input type="time" name="time" required step="60" value="${p?.time || "23:50"}"></label></div>
 <b>${t("TVs")}</b>${yearChoices(p?.targets)}
 <small>${t("It starts once, even with the weekly schedule off. HassCast must be open on those TVs at that time.")}</small>`,
    async (d) => {
      const targets = new FormData(f).getAll("target");
      if (!targets.length) throw Error(t("Choose at least one screen."));
      await cmd({
        action: "schedule_countdown",
        id: p?.id || null,
        zone: event.zone,
        date: d.date,
        time: d.time,
        targets,
      });
      toast(t("Scheduled start"));
    },
    p ? t("Save changes") : t("Confirm schedule"),
  );
}

function yearButtons() {
  $("#yearPlan").innerHTML = yearPlanCard();
  $("#instantYear").hidden = !active().length;
  const running = keys(data.status).filter((e) => data.status[e].countdown);
  $("#yearActions").innerHTML =
    btn("chooseYear", "monitor", t("Choose screens"), "", "secondary") +
    (running.length
      ? btn("endYear", "square", t("End (") + running.length + ")")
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
      toast(t("Countdown saved"));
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
      toast(t("The time zones could not be loaded."));
    }
}
function sendYear(end) {
  if (!end && editing) return toast(t("Save the changes before starting."));
  const ids = active().filter((e) => !end || data.status[e].countdown);
  const event = data.new_year;
  const f = form(
    end ? t("End countdown") : t("Show countdown"),
    `<p>${end ? t("The chosen screens return to the previous presentation or the current schedule.") : esc(t("Year ") + event?.year + " · " + event?.zone + t(". HassCast must be open on the TV."))}</p>` +
      yearChoices([], ids),
    async () => {
      await cmd({
        action: "control",
        command: end ? "return" : "countdown",
        targets: new FormData(f).getAll("target"),
      });
      toast(end ? t("Countdown ended") : t("See the state in Monitoring."));
    },
    end ? t("Finish") : t("Show on selection"),
  );
}
document.addEventListener("visibilitychange", () => {
  if (page === 7) showYear();
});

function settings() {
  return (
    head(t("Settings"), t("How the TVs connect to HassCast.")) +
    `<article class="settings"><h2>${t("Media server")}</h2><p>${esc(data.base || t("No local address was found"))}</p><p>${t("The TVs need TCP access to this address. If they are on another VLAN, allow only this port to the server. Keep it off the Internet.")}</p>${btn("network", "pencil", t("Configure network"), "", "secondary")}</article><article class="settings"><h2>${t("Playback confirmation")}</h2><p>${t("Estimated is the content expected by the clock. A download request proves that the file was asked for. Confirmed means that the TV app reports that content as playing or paused.")}</p></article>
	 <article class="settings"><h2>${t("Video storage")}</h2><p id="storage">${t("Checking…")}</p><p>${t("Home Assistant backups do not include the videos. Keep the originals somewhere else.")}</p></article>`
  );
}
function draw() {
  endPreview();
  const typing = document.activeElement?.id === "search";
  const caret = typing && document.activeElement.selectionStart;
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
  if (page === 2) {
    searchLibrary();
    if (typing && $("#search")) {
      $("#search").focus();
      $("#search").setSelectionRange(caret, caret);
    }
  }
  if (page === 5) storage();
  if (page === 6) logRows();
  if (page === 7) setupYear();
}
async function storage() {
  const node = $("#storage");
  try {
    const r = await (await fetch("storage")).json();
    node.innerText = `${r.used ? bytes(r.used) : t("No videos")}${r.used ? t(" in use") : ""} · ${bytes(r.free)} ${t("available")}`;
  } catch {
    node.innerText = t("It could not be checked.");
  }
}
function form(title, html, save, submit = t("Save")) {
  const toastEl = $("#toast");
  document.body.append(toastEl);
  toastEl.hidden = true;
  modal.innerHTML = `<form><div class="row"><h2>${esc(title)}</h2>${ib("cancel", "x", t("Close"))}</div>${html}<footer>${btn("cancel", "x", t("Cancel"), "", "ghost")}<button class="primary" type="submit">${icon("check")}${esc(submit)}</button></footer></form>`;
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
    t("Assign screens"),
    `<p>${t("Select the TVs to configure. The others keep their settings.")}</p>
 <label>${t("Playlist for all selected")}<select id="common">${listOpts("", t("Use individual selection"))}</select></label>
 ${ids
   .map((e, k) => {
     let s = data.screens[e];
     return `<section class="device">
 <label class="pick"><input type="checkbox" data-e="${esc(e)}" ${id ? "checked" : ""}><span>${esc(data.devices[e]?.name || s?.name)}<small>${esc(origin(e))}</small></span>${status(e)}</label>
 <fieldset ${id ? "" : "hidden disabled"}><label>${t("Name")}<input name="n${k}" maxlength="100" required value="${esc(s?.name || data.devices[e]?.name)}"></label><label>Playlist<select name="p${k}">${listOpts(s?.playlist)}</select></label>
 <label>${t("Group")}<input name="g${k}" placeholder="${t("Optional")}" maxlength="60" list="groups" value="${esc(s?.group)}"></label><label>${t("Resolution")}<select name="q${k}">${opt("hd", "Full HD", s?.quality) + opt("uhd", "4K", s?.quality)}</select></label></fieldset></section>`;
   })
   .join("")}
 <datalist id="groups">${[...new Set(val(data.screens).map((s) => s.group))].map((g) => opt(g, g)).join("")}</datalist>
 <small>${t("Saving does not start playback. You can remove a screen from Screens.")}</small>`,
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
    t("Save selection"),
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
  if (s.choose !== false)
    return t("<small>The remote only chooses playlists</small>");
  return `<small>${s.control === false ? t("Remote locked") : t("The remote cannot choose playlists")}</small>`;
}
function accessForm(id) {
  const s = data.screens[id];
  form(
    t("Remote permissions"),
    `<p>${t("Decide what the remote of “{}” can do. Each TV has its own permissions.", esc(s.name))}</p>
 <label class="pick"><input name="control" type="checkbox" ${s.control === false ? "" : "checked"}><span>${t("Control playback")}<small>${t("Pause, skip, stop and return to the schedule")}</small></span></label>
 <label class="pick"><input name="choose" type="checkbox" ${s.choose === false ? "" : "checked"}><span>${t("Choose playlists")}<small>${t("See the list and change what plays")}</small></span></label>
 <small>${t("The New Year countdown can always be paused on the TV itself.")}</small>`,
    (d) =>
      cmd({
        action: "tv_access",
        id,
        control: !!d.control,
        choose: !!d.choose,
      }),
  );
}
function displayForm(id) {
  const s = data.screens[id];
  const f = form(
    t("Rotation and volume"),
    `<label>${t("Rotation of “{}”", esc(s.name))}<select name="rotation">${[
      [0, t("Horizontal")],
      [90, t("Vertical, content turned 90° clockwise")],
      [270, t("Vertical, content turned 90° counterclockwise")],
    ]
      .map(([n, name]) => opt(String(n), name, String(s.rotation || 0)))
      .join("")}</select></label>
 <label>${t("Volume of the videos")} <output>${s.volume ?? 100}</output><input name="volume" type="range" min="0" max="100" step="5" value="${s.volume ?? 100}"></label>
 <small>${t("The volume applies to videos that have sound in their playlist. It does not change the volume of the TV.")}</small>
 <small>${t("Needs version 1.2.0 of the app on the TV.")}</small>`,
    (d) =>
      cmd({
        action: "tv_display",
        id,
        rotation: +d.rotation,
        volume: +d.volume,
      }),
  );
  f.oninput = () => (f.querySelector("output").value = f.volume.value);
}
const transitions = {
  cut: t("Cut"),
  fade: t("Fade"),
  slide: t("Slide"),
  wipe: t("Wipe"),
  zoom: t("Zoom"),
};
const paces = {
  400: t("Fast"),
  800: t("Normal"),
  1500: t("Slow"),
  3000: t("Very slow"),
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
  const s = data.screens[old],
    swap = s && isTv(old);
  form(
    swap
      ? t("Replace the TV")
      : s
        ? t("Move to Google TV")
        : t("Add Google TV"),
    `<p>${t("Open HassCast on the TV. Enter the 6-digit code that appears on its screen.")}</p>
 <label>${t("Code")}<input name="code" required inputmode="numeric" autocomplete="off" pattern="[0-9 ]{6,7}" title="${t("6 digits")}" placeholder="000 000"></label>
 <label>${t("Screen name")}<input name="name" required maxlength="100" placeholder="${t("Reception")}" value="${esc(s?.name)}"></label>
 <small>${swap ? t("Use it for a new TV, or after installing the app again. It keeps the playlist, group, permissions and schedules, and disconnects the previous TV.") : s ? t("It keeps the playlist, group and schedules of the previous screen.") : t("Pairing does not start playback.")}</small>`,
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
        s ? t("Screen updated") : t("Google TV added. Assign it a playlist."),
      );
    },
    t("Pair"),
  );
}
function targets(id, command) {
  let ids = id
    ? [id]
    : active().filter((e) => !group || data.screens[e].group === group);
  const choices = [
    ["play", t("Play from the beginning")],
    ["pause", t("Pause")],
    ["resume", t("Resume")],
    ["previous", t("Previous")],
    ["next", t("Next")],
    ["restart", t("Restart")],
    ["sync", t("Synchronize with the first selected")],
    ["stop", t("Stop")],
  ];
  const f = form(
    id ? data.screens[id].name : t("Screen control"),
    `${ids.map((e) => `<label class="pick"><input type="checkbox" name="target" value="${esc(e)}" ${id || group ? "checked" : ""}><span>${esc(data.screens[e].name)}<small>${esc(data.lists[data.status[e].playlist || data.screens[e].playlist]?.name || t("No playlist"))}</small></span>${status(e)}</label>`).join("")}
 ${id ? "" : `<label>${t("Action")}<select name="command">${choices.map(([k, n]) => opt(k, n, command)).join("")}</select></label>`}
 ${id ? "" : t("<small>Synchronize copies the position, order and pause of the first selected screen. All must have the same playlist active.</small>")}
 <div id="start"><label>Playlist<select name="playlist">${listOpts(id ? data.screens[id].playlist : "", t("Use the one assigned to each screen"))}</select></label>
 ${data.automatic ? t("<small>Playing or stopping by hand suspends the schedules of the chosen screens until you press Return to schedule.</small>") : ""}
 <p>${t("Choosing a shared playlist also updates the assignment.")}</p></div>`,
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
    id ? t("Play") : t("Apply"),
  );
  if (!id)
    f.onchange = () =>
      ($("#start").hidden = f.elements.command.value !== "play");
}
function editor(id, copy) {
  if (!keys(data.images).length) {
    page = 2;
    draw();
    return toast(t("Upload images or videos before creating a playlist."));
  }
  let p = structuredClone(
    data.lists[id] || { name: "", duration: 15, items: [] },
  );
  let items = p.items,
    drag;
  const change = transitionOf(p);
  const f = form(
    copy
      ? t("Duplicate playlist")
      : id
        ? t("Edit playlist")
        : t("New playlist"),
    `
 <div class="fields"><label>${t("Name")}<input name="name" required maxlength="100" placeholder="${t("E.g. Welcome")}" value="${esc(p.name + (copy ? t(" (copy)") : ""))}"></label><label>${t("Seconds per image")}<input name="duration" required type="number" min="5" max="86400" value="${p.duration}"></label></div>
 <div class="fields"><label>${t("At the end")}<select name="repeat">${opt("1", t("Repeat"), p.repeat === false ? "" : "1") + opt("", t("Play once"), p.repeat === false ? "" : "1")}</select></label><label class="pick"><input name="shuffle" type="checkbox" ${p.shuffle ? "checked" : ""}>${t("Shuffle")}</label></div>
	 <small id="ending">${t("With Play once, the screen then returns to the current schedule or stops.")}</small>
 <div class="fields"><label>${t("Transition")}<select name="type">${entries(
   transitions,
 )
   .map(([k, name]) => opt(k, name, change.type))
   .join("")}</select></label><label>${t("Speed")}<select name="pace">${entries(
   paces[change.duration]
     ? paces
     : { ...paces, [change.duration]: `${change.duration / 1000} s` },
 )
   .map(([k, name]) => opt(k, name, String(change.duration)))
   .join("")}</select></label></div>
 <button type="button" id="transition" class="transition" aria-label="${t("Watch the transition")}"></button>
 <small>${t("Press the sample to repeat it. This is how the TV shows it.")}</small>
 <p>${t("Press to add. Drag to sort. An image without its own time uses the general one. A video lasts its own length, unless you choose a loop.")}</p>
 ${keys(data.images).length > 8 ? `<input type="search" id="find" placeholder="${t("Search by name")}" aria-label="${t("Search by name")}">` : ""}
 <div class="picker">${val(data.images)
   .filter(usable)
   .map(
     (i) =>
       `<button type="button" data-add="${i.id}" data-name="${esc(i.name)}" title="${esc(i.name)}">${img(i.id)}${mark(i)}${icon("plus")}</button>`,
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
          `<div class="track" draggable="true" data-pos="${k}">${icon("grip-vertical")}${img(x.id)}<span>${esc(data.images[x.id]?.name)}</span>${clip(x.id) ? film(x, k) : pace(x, k)}${ib("up", "arrow-up", t("Move up"), k) + ib("down", "arrow-down", t("Move down"), k) + ib("cut", "x", t("Remove"), k)}</div>`,
      )
      .join("");
  }
  const pace = (x, k) =>
    `<input type="number" aria-label="${t("Seconds of item")} ${k + 1}" min="5" max="86400" value="${x.duration ?? ""}" placeholder="${t("Sec.")}">`;
  const film = (x, k) =>
    `<select data-loop aria-label="${t("Repetition of item")} ${k + 1}">${opt("", t("Once · ") + clock(clip(x.id).duration), x.duration ? "1" : "") + opt("1", t("Loop for"), x.duration ? "1" : "")}</select>${x.duration ? pace(x, k) : ""}${ib("sound", x.sound ? "volume-2" : "volume-x", x.sound ? t("Sound on") : t("Sound off"), k)}`;
  function move(a, b) {
    if (b >= 0 && b < items.length) {
      items.splice(b, 0, items.splice(a, 1)[0]);
      list();
    }
  }
  f.onkeydown = (e) => {
    if (e.target.id === "find" && e.key === "Enter") e.preventDefault();
  };
  f.oninput = (e) => {
    if (e.target.id === "find") filter(all("[data-add]"), e.target.value);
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
      ib("closepreview", "x", t("Close preview"));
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
    const error = Error(
      say(answer.error) || t("The file could not be uploaded."),
    );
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
  bar.innerHTML = `<span>${esc(name)}</span><small>${share === 1 ? t("Verifying…") : Math.floor(share * 100) + " %"}</small><progress max="1" value="${share}"></progress>`;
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
    const name = file.name.replace(/[.][^.]+$/, "").slice(0, 100) || t("File");
    try {
      if (!file.size) throw Error(t("The file is empty."));
      if (/^image[/](jpeg|png|webp)$/.test(file.type)) {
        if (file.size > 20 * 1024 * 1024)
          throw Error(t("20 MB per image at most."));
        await api(
          "upload?" + new URLSearchParams({ name, category, replace }),
          file,
        );
      } else {
        if (file.size > 4 * 1024 ** 3)
          throw Error(t("4 GB per video at most."));
        await pieces(file, name, replace);
      }
      ok++;
    } catch (e) {
      errors.push(file.name + ": " + e.message);
    }
  }
  uploading--;
  if (!uploading) sending();
  toast(errors.join("\n") || `${t("Files saved")} · ${ok}`);
}
async function browse(path = "") {
  const res = await fetch("local?" + new URLSearchParams({ path }));
  const r = await res.json();
  if (!res.ok) throw Error(say(r.error));
  const f = form(
    t("Add from Home Assistant"),
    `<p>${t("Media folder{}. HassCast keeps a prepared copy and does not change the original.", r.path ? " / " + esc(r.path.replaceAll("/", " / ")) : "")}</p>
	 ${r.parent === null ? "" : btn("local", "chevron-left", t("Back"), r.parent, "ghost")}
	 <div class="files">${
     r.entries
       .map((x) =>
         x.folder
           ? btn("local", "folder", x.name, x.path, "ghost")
           : `<label class="pick"><input type="checkbox" name="file" value="${esc(x.path)}"><span>${esc(x.name)}<small>${bytes(x.size)}</small></span></label>`,
       )
       .join("") || t("<p>This folder has no images or videos.</p>")
   }</div>${r.more ? `<p class="warn">${t("{} more are not listed. Use smaller folders.", r.more)}</p>` : ""}`,
    async () => {
      const chosen = new FormData(f).getAll("file");
      if (!chosen.length) throw Error(t("Choose at least one file."));
      for (const path of chosen)
        update(await post("local", JSON.stringify({ path, category })));
      toast(`${t("Files added")} · ${chosen.length}`);
    },
    t("Add"),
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
document.oninput = (e) => {
  if (e.target.id !== "search") return;
  search = e.target.value;
  searchLibrary();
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
        icon("timer") + (demo ? t("View real time") : t("Simulate midnight"));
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
    if (act === "tv_display") displayForm(id);
    if (act === "identify") {
      await cmd({ action: "identify" });
      toast(t("Each TV shows its name for 10 seconds"));
    }
    if (act === "discover") {
      await cmd({ action: "discover" });
      toast(t("Devices refreshed"));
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
        i.video ? t("Edit video") : t("Edit image"),
        `<label>${t("Name")}<input required name="name" maxlength="100" value="${esc(i.name)}"></label><label>${t("Category")}<input name="category" maxlength="60" value="${esc(i.category)}"></label>`,
        (d) => cmd({ ...d, id, action: act }),
      );
    }
    if (["delete_image", "delete_playlist", "remove"].includes(act)) {
      let name = (data.images[id] || data.lists[id] || data.screens[id]).name;
      form(
        act === "remove" ? t("Remove screen") : t("Delete item"),
        `<p>${t("Remove “{}” from HassCast?", esc(name))}</p>${act === "remove" && isTv(id) ? t("<p>To use this TV again you will have to pair it once more.</p>") : ""}`,
        () => cmd({ action: act, id }),
        t("Confirm"),
      );
    }
    if (act === "network")
      form(
        t("Configure network"),
        `<label>${t("Home Assistant IPv4")}<input name="host" value="${esc(data.host)}" placeholder="${t("Automatic")}"></label><label>${t("External port")}<input type="number" min="1" max="65535" name="port" required value="${data.port}"></label><small>${t("Use the port published in the Network section of the app. Leave the IP empty to detect it automatically.")}</small>`,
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
api("state").catch(() => toast(t("The panel could not load. Retrying…")));
live();
