"use strict";

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const DOW = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

const PRESETS = [
  { name: "Christmas", start_date: "12-01", end_date: "12-26", priority: 20, color: "#e5484d" },
  { name: "New Year", start_date: "12-31", end_date: "01-01", priority: 30, color: "#f5b83d" },
  { name: "Halloween", start_date: "10-01", end_date: "10-31", priority: 20, color: "#ff8b3e" },
  { name: "Valentine's Day", start_date: "02-14", end_date: "02-14", priority: 20, color: "#ff6fb5" },
  { name: "Summer", start_date: "06-21", end_date: "09-21", priority: 10, color: "#46c46e" },
  { name: "Weekend nights", days_of_week: [4, 5], start_time: "18:00", end_time: "02:00", priority: 5, color: "#9b7bff" },
  { name: "Late night", start_time: "23:00", end_time: "06:00", priority: 3, color: "#5b6cff" },
  { name: "Kids weekend mornings", days_of_week: [5, 6], start_time: "06:00", end_time: "12:00", priority: 4, color: "#35d0b0" },
];

let schedules = [];
let settings = {};
let calMonth = new Date(); calMonth.setDate(1);

// ------------------------------------------------------------ helpers
async function api(path, opts = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
    body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    let msg = data.detail ?? res.statusText;
    if (Array.isArray(msg)) msg = msg.map((d) => `${d.loc?.slice(-1)[0]}: ${d.msg}`).join("; ");
    throw new Error(msg);
  }
  return data;
}

let toastTimer;
function toast(msg, isError = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "toast" + (isError ? " error" : "");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.add("hidden"), 4000);
}

// Wall-clock ISO string ("2026-12-01T22:15:00+01:00") -> minutes on a tz-free axis
function wallMinutes(iso) {
  const [d, t] = iso.split("T");
  const [y, mo, da] = d.split("-").map(Number);
  const [h, mi] = t.split(":").map(Number);
  return Date.UTC(y, mo - 1, da, h, mi) / 60000;
}
const fmtMD = (md) => { if (!md) return ""; const p = md.split("-"); const m = +p[p.length - 2], d = +p[p.length - 1]; return (p.length === 3 ? p[0] + " " : "") + `${MONTHS[m - 1]} ${d}`; };
const baseName = (p) => p.split(/[\\/]/).filter(Boolean).pop() || p;

function describeWhen(s) {
  const parts = [];
  if (s.start_date || s.end_date) {
    const a = fmtMD(s.start_date || s.end_date), b = fmtMD(s.end_date || s.start_date);
    parts.push(a === b ? a : `${a} → ${b}`);
    if (s.yearly) parts[parts.length - 1] += " (yearly)";
  }
  if (s.days_of_week?.length) parts.push(s.days_of_week.map((d) => DOW[d]).join(", "));
  if (s.start_time || s.end_time) parts.push(`${s.start_time || "00:00"}–${s.end_time || "24:00"}`);
  return parts.length ? parts.join(" · ") : "Always";
}

// ------------------------------------------------------------ routing
function showPage(name) {
  $$(".page").forEach((p) => p.classList.toggle("hidden", p.id !== "page-" + name));
  $$(".sidebar a").forEach((a) => a.classList.toggle("active", a.dataset.page === name));
  ({ status: loadStatus, schedules: loadSchedules, calendar: loadCalendar, history: loadHistory, settings: loadSettings }[name] || loadStatus)();
}
window.addEventListener("hashchange", () => showPage(location.hash.slice(1) || "status"));

// ------------------------------------------------------------ status
async function loadStatus() {
  try {
    const s = await api("/api/status");
    $("#stActive").textContent = s.desired.schedule;
    $("#stMode").textContent = s.desired.value ? (s.desired.mode === "sequential" ? "Sequential – plays all" : "Random – plays one") : "No pre-roll (cleared)";
    const sync = $("#stSync");
    if (s.plex_error) { sync.textContent = "Unreachable"; sync.className = "card-value err"; }
    else if (s.in_sync) { sync.textContent = "In sync"; sync.className = "card-value ok"; }
    else { sync.textContent = "Pending"; sync.className = "card-value warn"; }
    $("#stLastCheck").textContent = s.last_check ? "Last check " + s.last_check.replace("T", " ").slice(0, 19) : "";
    $("#stScheduler").textContent = s.scheduler_enabled ? "Running" : "Paused";
    $("#stScheduler").className = "card-value " + (s.scheduler_enabled ? "ok" : "warn");
    $("#stTz").textContent = `Server time ${s.now.slice(11, 16)} ${s.timezone || ""}`;
    const err = s.plex_error || s.last_error;
    $("#stError").textContent = err || "";
    $("#stError").classList.toggle("hidden", !err);
    $("#stValue").textContent = (s.plex_value ?? "(unknown)").split(/[;,]/).join("\n") || "(empty – no pre-roll)";
    renderTimeline(await api("/api/timeline?days=7"), s.now);
  } catch (e) { toast(e.message, true); }
}

function renderTimeline(segs, nowIso) {
  const el = $("#timeline");
  if (!segs.length) { el.innerHTML = ""; return; }
  const first = segs[0].start.slice(0, 10);
  const [y, m, d] = first.split("-").map(Number);
  const now = wallMinutes(nowIso);
  let html = `<div class="tl-hours"><div></div><div><span>00</span><span>06</span><span>12</span><span>18</span><span>24</span></div></div>`;
  for (let i = 0; i < 7; i++) {
    const dayStart = Date.UTC(y, m - 1, d + i) / 60000, dayEnd = dayStart + 1440;
    const date = new Date(dayStart * 60000);
    const label = `${DOW[(date.getUTCDay() + 6) % 7]} ${MONTHS[date.getUTCMonth()]} ${date.getUTCDate()}`;
    let bars = "";
    for (const s of segs) {
      const a = Math.max(wallMinutes(s.start), dayStart), b = Math.min(wallMinutes(s.end), dayEnd);
      if (b <= a) continue;
      const left = ((a - dayStart) / 1440) * 100, width = ((b - a) / 1440) * 100;
      const title = `${s.schedule}: ${s.start.slice(11, 16)} – ${s.end.slice(11, 16)}`;
      bars += `<div class="tl-seg" style="left:${left}%;width:${width}%;background:${esc(s.color)}" title="${esc(title)}">${width > 6 ? esc(s.schedule) : ""}</div>`;
    }
    if (now >= dayStart && now < dayEnd) bars += `<div class="tl-now" style="left:${((now - dayStart) / 1440) * 100}%"></div>`;
    html += `<div class="tl-row"><div class="muted">${label}</div><div class="tl-bar">${bars}</div></div>`;
  }
  el.innerHTML = html;
}

$("#applyBtn").onclick = async () => {
  try {
    const r = await api("/api/apply", { method: "POST" });
    toast(`Applied "${r.schedule}" to Plex`);
    loadStatus();
  } catch (e) { toast(e.message, true); }
};

// ------------------------------------------------------------ schedules
async function loadSchedules() {
  try {
    schedules = await api("/api/schedules");
    const rows = schedules.map((s) => `
      <tr class="${s.enabled ? "" : "disabled"}">
        <td><span class="swatch" style="background:${esc(s.color)}"></span></td>
        <td><b>${esc(s.name)}</b>${s.enabled ? "" : ' <span class="tag">disabled</span>'}</td>
        <td>${esc(describeWhen(s))}</td>
        <td class="trunc">${s.paths.map((p) => `<span class="tag" title="${esc(p)}">${esc(baseName(p))}</span>`).join("") || '<span class="muted">none</span>'}</td>
        <td>${s.mode}</td>
        <td>${s.priority}</td>
        <td><button class="btn btn-sm" data-edit="${s.id}">Edit</button></td>
      </tr>`).join("");
    $("#scheduleRows").innerHTML = rows || `<tr><td colspan="7" class="muted">No schedules yet. Add one or start from a preset.</td></tr>`;
    $$("[data-edit]").forEach((b) => (b.onclick = () => openSchedule(schedules.find((s) => s.id == b.dataset.edit))));
  } catch (e) { toast(e.message, true); }
}

$("#presetSelect").innerHTML += PRESETS.map((p, i) => `<option value="${i}">${esc(p.name)}</option>`).join("");
$("#presetSelect").onchange = (e) => {
  if (e.target.value === "") return;
  openSchedule(null, PRESETS[+e.target.value]);
  e.target.value = "";
};
$("#addSchedule").onclick = () => openSchedule(null);

// modal plumbing
$$("[data-close]").forEach((b) => (b.onclick = () => b.closest(".modal").classList.add("hidden")));
$$(".modal").forEach((m) => m.addEventListener("mousedown", (e) => { if (e.target === m) m.classList.add("hidden"); }));

const sf = $("#scheduleForm");
const monthOpts = `<option value="">–</option>` + MONTHS.map((m, i) => `<option value="${String(i + 1).padStart(2, "0")}">${m}</option>`).join("");
sf.sm.innerHTML = monthOpts; sf.em.innerHTML = monthOpts;
$("#dowChips").innerHTML = DOW.map((d, i) => `<span class="chip" data-dow="${i}">${d}</span>`).join("");
$$("#dowChips .chip").forEach((c) => (c.onclick = () => c.classList.toggle("on")));
sf.yearly.onchange = () => {
  $(".yearly-only", sf).classList.toggle("hidden", !sf.yearly.checked);
  $(".once-only", sf).classList.toggle("hidden", sf.yearly.checked);
};

let editing = null;
let schedPaths = [];

function renderPaths(container, list) {
  container.innerHTML = list.map((p, i) => `<div class="path-item"><span>${esc(p)}</span><button type="button" class="btn-x" data-rm="${i}">×</button></div>`).join("");
  $$("[data-rm]", container).forEach((b) => (b.onclick = () => { list.splice(+b.dataset.rm, 1); renderPaths(container, list); }));
}

function openSchedule(s, preset = {}) {
  editing = s;
  const d = { name: "", enabled: true, priority: 0, color: "#35c5f4", yearly: true, days_of_week: [], paths: [], mode: "random", ...preset, ...(s || {}) };
  $("#modalTitle").textContent = s ? "Edit schedule" : "New schedule";
  sf.elements["name"].value = d.name; sf.priority.value = d.priority; sf.enabled.checked = d.enabled; sf.color.value = d.color;
  sf.yearly.checked = d.yearly; sf.yearly.onchange();
  const split = (v) => { if (!v) return ["", ""]; const p = v.split("-"); return [p[p.length - 2], String(+p[p.length - 1])]; };
  [sf.sm.value, sf.sd.value] = split(d.start_date);
  [sf.em.value, sf.ed.value] = split(d.end_date);
  sf.start_full.value = d.start_date?.length === 10 ? d.start_date : "";
  sf.end_full.value = d.end_date?.length === 10 ? d.end_date : "";
  $$("#dowChips .chip").forEach((c) => c.classList.toggle("on", d.days_of_week.includes(+c.dataset.dow)));
  sf.start_time.value = d.start_time || ""; sf.end_time.value = d.end_time || "";
  sf.mode.value = d.mode;
  schedPaths = [...d.paths];
  renderPaths($("#schedPaths"), schedPaths);
  $("#previewOut").classList.add("hidden");
  $("#deleteSchedule").classList.toggle("hidden", !s);
  $("#scheduleModal").classList.remove("hidden");
  sf.elements["name"].focus();
}

function collectSchedule() {
  const md = (m, d) => (m && d ? `${m}-${String(d).padStart(2, "0")}` : null);
  const yearly = sf.yearly.checked;
  return {
    name: sf.elements["name"].value.trim(),
    enabled: sf.enabled.checked,
    priority: +sf.priority.value || 0,
    color: sf.color.value,
    yearly,
    start_date: yearly ? md(sf.sm.value, sf.sd.value) : sf.start_full.value || null,
    end_date: yearly ? md(sf.em.value, sf.ed.value) : sf.end_full.value || null,
    days_of_week: $$("#dowChips .chip.on").map((c) => +c.dataset.dow),
    start_time: sf.start_time.value || null,
    end_time: sf.end_time.value || null,
    paths: schedPaths,
    mode: sf.mode.value,
  };
}

sf.onsubmit = async (e) => {
  e.preventDefault();
  try {
    const body = collectSchedule();
    if (editing) await api(`/api/schedules/${editing.id}`, { method: "PUT", body });
    else await api("/api/schedules", { method: "POST", body });
    $("#scheduleModal").classList.add("hidden");
    toast("Schedule saved");
    loadSchedules();
  } catch (err) { toast(err.message, true); }
};

$("#deleteSchedule").onclick = async () => {
  if (!editing || !confirm(`Delete schedule "${editing.name}"?`)) return;
  await api(`/api/schedules/${editing.id}`, { method: "DELETE" });
  $("#scheduleModal").classList.add("hidden");
  toast("Schedule deleted");
  loadSchedules();
};

$("#schedPreview").onclick = async () => {
  try {
    const r = await api("/api/preview", { method: "POST", body: { ...collectSchedule(), name: "preview" } });
    const out = $("#previewOut");
    out.textContent = r.plex_paths.length ? `${r.plex_paths.length} video(s) – as Plex will see them:\n` + r.plex_paths.join("\n") : "No videos found in the selected paths.";
    out.classList.remove("hidden");
  } catch (e) { toast(e.message, true); }
};

// ------------------------------------------------------------ file browser
let browseList = null, browseRender = null, browseRel = "", browseAbs = "";

function openBrowser(list, render) {
  browseList = list; browseRender = render;
  $("#browserModal").classList.remove("hidden");
  browse("");
}

async function browse(rel) {
  try {
    const r = await api("/api/browse?path=" + encodeURIComponent(rel));
    browseRel = r.rel; browseAbs = r.path;
    const parts = r.rel ? r.rel.split("/") : [];
    $("#crumbs").innerHTML = `<a data-rel="">${esc(r.root)}</a>` + parts.map((p, i) => ` / <a data-rel="${esc(parts.slice(0, i + 1).join("/"))}">${esc(p)}</a>`).join("");
    $$("#crumbs a").forEach((a) => (a.onclick = () => browse(a.dataset.rel)));
    const add = (p) => (browseList.includes(p) ? `<span class="muted">added</span>` : `<button class="btn btn-sm" data-add="${esc(p)}">Add</button>`);
    $("#browserList").innerHTML =
      r.dirs.map((d) => `<li class="dir"><span data-into="${esc((r.rel ? r.rel + "/" : "") + d.name)}">📁 ${esc(d.name)}</span>${add(d.path)}</li>`).join("") +
      r.files.map((f) => `<li><span>🎬 ${esc(f.name)} <small class="muted">${(f.size / 1048576).toFixed(1)} MB</small></span>${add(f.path)}</li>`).join("") ||
      `<li class="muted">No folders or videos here</li>`;
    $$("[data-into]").forEach((s) => (s.onclick = () => browse(s.dataset.into)));
    $$("[data-add]").forEach((b) => (b.onclick = () => { browseList.push(b.dataset.add); browseRender(); browse(browseRel); }));
  } catch (e) { toast(e.message, true); }
}

$("#selectFolder").onclick = () => {
  if (!browseList.includes(browseAbs)) { browseList.push(browseAbs); browseRender(); }
  $("#browserModal").classList.add("hidden");
};
$("#schedBrowse").onclick = () => openBrowser(schedPaths, () => renderPaths($("#schedPaths"), schedPaths));

// ------------------------------------------------------------ calendar
async function loadCalendar() {
  try {
    schedules = await api("/api/schedules");
    const y = calMonth.getFullYear(), m = calMonth.getMonth();
    const data = await api(`/api/calendar?year=${y}&month=${m + 1}`);
    $("#calTitle").textContent = `${calMonth.toLocaleString(undefined, { month: "long" })} ${y}`;
    const byId = Object.fromEntries(schedules.map((s) => [s.id, s]));
    const lead = (new Date(y, m, 1).getDay() + 6) % 7;
    const days = new Date(y, m + 1, 0).getDate();
    const todayKey = new Date().toLocaleDateString("sv");
    let html = DOW.map((d) => `<div class="cal-h">${d}</div>`).join("");
    for (let i = 0; i < lead; i++) html += `<div class="cal-d other"></div>`;
    for (let d = 1; d <= days; d++) {
      const key = `${y}-${String(m + 1).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
      const evs = (data[key] || []).map((id) => byId[id]).filter(Boolean)
        .map((s) => `<div class="cal-ev" style="background:${esc(s.color)}" data-edit-cal="${s.id}" title="${esc(s.name + " – " + describeWhen(s))}">${esc(s.name)}</div>`).join("");
      html += `<div class="cal-d ${key === todayKey ? "today" : ""}"><div class="cal-num">${d}</div>${evs}</div>`;
    }
    const trail = (7 - ((lead + days) % 7)) % 7;
    for (let i = 0; i < trail; i++) html += `<div class="cal-d other"></div>`;
    $("#calendar").innerHTML = html;
    $$("[data-edit-cal]").forEach((el) => (el.onclick = () => openSchedule(byId[el.dataset.editCal])));
    $("#calLegend").innerHTML = `<span><span class="swatch" style="background:#5d6670"></span> Days without a label use the default pre-roll</span>` +
      schedules.filter((s) => s.enabled).map((s) => `<span><span class="swatch" style="background:${esc(s.color)}"></span> ${esc(s.name)} (p${s.priority})</span>`).join("");
  } catch (e) { toast(e.message, true); }
}
$("#calPrev").onclick = () => { calMonth.setMonth(calMonth.getMonth() - 1); loadCalendar(); };
$("#calNext").onclick = () => { calMonth.setMonth(calMonth.getMonth() + 1); loadCalendar(); };
$("#calToday").onclick = () => { calMonth = new Date(); calMonth.setDate(1); loadCalendar(); };

// ------------------------------------------------------------ history
async function loadHistory() {
  try {
    const rows = await api("/api/history");
    $("#historyRows").innerHTML = rows.map((h) => `
      <tr>
        <td>${esc(h.ts.replace("T", " ").slice(0, 19))}</td>
        <td>${esc(h.schedule)}</td>
        <td class="${h.status === "ok" ? "ok" : "err"}">${esc(h.status)}${h.status !== "ok" ? `<br><small>${esc(h.message)}</small>` : ""}</td>
        <td><div class="code" style="max-height:90px">${esc((h.value || "(cleared)").split(/[;,]/).join("\n"))}</div></td>
      </tr>`).join("") || `<tr><td colspan="4" class="muted">Nothing has been applied yet.</td></tr>`;
  } catch (e) { toast(e.message, true); }
}

// ------------------------------------------------------------ settings
const stf = $("#settingsForm");
let defaultPaths = [];
async function loadSettings() {
  try {
    settings = await api("/api/settings");
    for (const k of ["plex_url", "plex_token", "local_preroll_root", "plex_preroll_root", "check_interval", "default_mode"]) stf[k].value = settings[k] ?? "";
    stf.plex_verify_ssl.checked = settings.plex_verify_ssl;
    stf.scheduler_enabled.checked = settings.scheduler_enabled;
    defaultPaths = [...settings.default_paths];
    renderPaths($("#defaultPaths"), defaultPaths);
  } catch (e) { toast(e.message, true); }
}
const collectSettings = () => ({
  plex_url: stf.plex_url.value.trim(),
  plex_token: stf.plex_token.value.trim(),
  plex_verify_ssl: stf.plex_verify_ssl.checked,
  local_preroll_root: stf.local_preroll_root.value.trim(),
  plex_preroll_root: stf.plex_preroll_root.value.trim(),
  check_interval: +stf.check_interval.value || 60,
  scheduler_enabled: stf.scheduler_enabled.checked,
  default_paths: defaultPaths,
  default_mode: stf.default_mode.value,
});
stf.onsubmit = async (e) => {
  e.preventDefault();
  try { await api("/api/settings", { method: "PUT", body: collectSettings() }); toast("Settings saved"); loadSettings(); }
  catch (err) { toast(err.message, true); }
};
$("#testPlex").onclick = async () => {
  const out = $("#testResult");
  out.textContent = "Testing…"; out.className = "muted";
  const r = await api("/api/settings/test", { method: "POST", body: collectSettings() }).catch((e) => ({ ok: false, error: e.message }));
  if (r.ok) { out.textContent = `Connected to ${r.server.name} (v${r.server.version})`; out.className = "ok"; }
  else { out.textContent = r.error; out.className = "err"; }
};
$("#defaultBrowse").onclick = () => openBrowser(defaultPaths, () => renderPaths($("#defaultPaths"), defaultPaths));

// ------------------------------------------------------------ boot
setInterval(() => { $("#clock").textContent = new Date().toLocaleString(); }, 1000);
setInterval(() => { if (!$("#page-status").classList.contains("hidden")) loadStatus(); }, 30000);
showPage(location.hash.slice(1) || "status");
