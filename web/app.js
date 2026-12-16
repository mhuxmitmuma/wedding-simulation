// The game screen. Every click becomes one command for the Python engine (see engine.js);
// the engine answers with a ready-to-show view, which this file draws. No game math here.
import { loadEngine } from "./engine.js";

const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const money = n => (n < 0 ? "−$" : "$") + Math.round(Math.abs(n)).toLocaleString("en-US");
const pct = x => `${Math.round(x * 100)}%`;
const num = n => (Math.round(n * 10) / 10).toLocaleString("en-US");
const icon = id => `<svg class="i" aria-hidden="true"><use href="#i-${id}"/></svg>`;
const attr = obj => esc(JSON.stringify(obj));

const STATUS = {
  done: ["s-done", "check", "Done"], ok: ["s-ok", "clock", "On track"], risk: ["s-risk", "alert", "At risk"],
  late: ["s-late", "late", "Late"], wait: ["s-wait", "lock", "Waiting"], closed: ["s-late", "late", "Never finished"],
  held: ["s-done", "check", "Held"], failed: ["s-late", "late", "Failed"],
};
const badge = (s, extra = "") => { const [c, i, w] = STATUS[s] || STATUS.wait; return `<span class="badge ${c}">${icon(i)}${w}${extra}</span>`; };
const stars = v => { let h = ""; for (let k = 1; k <= 5; k++) h += icon(v >= k ? "star" : v >= k - .5 ? "star-h" : "star-o"); return `<span class="stars" aria-label="${v} stars">${h}<b>${v}</b></span>`; };
const wed = (id, text = id) => `<span class="wed ${esc(id)}">${esc(text)}</span>`;
const SKILLS = { planning: "Planning", venue: "Venue", catering: "Catering", design: "Design", entertainment: "Entertainment" };
const skillName = s => SKILLS[s] || s.charAt(0).toUpperCase() + s.slice(1);

const EVENT_ICONS = {
  task_done: "check", option_booked: "check", tier_booked: "check", training_done: "check", risk_bought: "check",
  risk_covered: "check", wedding_held: "check", day_started: "rings", day_over: "rings", week_ended: "clock",
  options_ready: "note", tier_needed: "note", wedding_check: "alert", problem: "alert", fix_result: "note",
  wedding_failed: "late", wedding_postponed: "clock", day_problem: "alert",
  inquiry_arrived: "note", inquiry_accepted: "check", inquiry_declined: "note",
};
const VERDICT = { fits: ["s-ok", "check", "Fits"], tight: ["s-risk", "alert", "Tight"], over: ["s-late", "late", "Over capacity"] };

// --- State of the screen (not of the game) ---------------------------------------------
let engine = null;
let v = null;                 // the latest view from the engine
const ui = {
  filter: "all",              // task table filter
  tab: "week",                // dashboard tab: week or gantt
  gfilter: "all",             // Gantt chart filter
  extras: null,               // wedding id whose Extras popup is open
  deferred: false,            // player chose "Decide later" on the pending popup
  cards: [],                  // wedding ids whose happiness card is still to show
  card: null,                 // wedding id on screen now
};

// --- Talking to the engine ---------------------------------------------------------------
function send(command, from) {
  let result;
  try {
    result = engine.send(command);
  } catch (err) {
    console.error(err);
    showError(from, "The game engine hit a bug. The details are in the browser console.");
    return false;
  }
  if (!result.ok) {
    showError(from, result.error);
    return false;
  }
  v = result.view;
  for (const e of result.events) if (e.type === "day_over" || e.type === "wedding_failed") ui.cards.push(e.wedding);
  if (command.type === "end_week") ui.deferred = false;
  render();
  return true;
}

function newGame() {
  const seed = Math.floor(Math.random() * 100000) + 1;
  v = engine.start(seed).view;
  Object.assign(ui, { filter: "all", gfilter: "all", extras: null, deferred: false, cards: [], card: null });
  render();
}

function showError(from, text) {
  document.querySelectorAll(".err").forEach(e => e.remove());
  const near = from?.closest?.(".dialog, .panel, .top, .page") || $("s-dashboard");
  const p = document.createElement("p");
  p.className = "err";
  p.setAttribute("role", "alert");
  p.innerHTML = `${icon("alert")}<span>${esc(text)}</span>`;
  near.append(p);
}

// --- Drawing ---------------------------------------------------------------------------------
function render() {
  document.querySelectorAll(".err").forEach(e => e.remove());
  if (!ui.card && ui.cards.length && !v.pending.length) ui.card = ui.cards.shift();
  const screen = ui.card ? "happiness" : v.season_over && !v.pending.length ? "season" : "dashboard";
  for (const s of document.querySelectorAll(".screen")) s.hidden = s.id !== "s-" + screen;
  if (screen === "dashboard") drawDashboard();
  if (screen === "happiness") drawHappiness(v.weddings.find(w => w.id === ui.card));
  if (screen === "season") drawSeason();
  drawDialog(screen);
}

function drawDashboard() {
  $("week-title").textContent = v.season_over ? "Season over" : `Week ${v.week} of ${v.season_weeks}`;
  $("season-note").textContent = `Season seed ${v.seed}`;
  $("weekbar").innerHTML = v.weeks.map(w => {
    const cls = [w.past ? "past" : "", w.now ? "now" : "", ...w.weddings.map(id => "w" + id.toLowerCase())].join(" ");
    const label = `Week ${w.week}${w.weddings.length ? ", wedding " + w.weddings.join(" and ") : ""}`;
    return `<i class="${cls}" title="${label}"></i>`;
  }).join("");
  $("weekbar").setAttribute("aria-label", `Season weeks: week ${v.week} now, ` +
    v.weddings.map(w => `wedding ${w.id} in week ${w.wedding_week}`).join(", "));
  const t = v.totals;
  $("stats").innerHTML = `
    <div class="stat"><b class="num">${money(t.spent)}</b><span>Spent so far</span></div>
    <div class="stat"><b class="num">${money(t.fees)}</b><span>Fees booked</span></div>
    <div class="stat"><b class="num">${money(t.profit)}</b><span>Current profit</span></div>
    <div class="stat"><b class="num">${t.weddings_held} of ${t.weddings_total}</b><span>Weddings held</span></div>`;

  const end = $("end-week");
  end.textContent = `End week ${v.week}`;
  end.disabled = !v.can_end_week;

  const banner = $("banner");
  banner.hidden = !(v.pending.length && ui.deferred);
  banner.innerHTML = `${icon("note")}<span>${v.pending.length === 1 ? "One decision is" : v.pending.length + " decisions are"} waiting before the week can end.</span>
    <button class="small" data-act="answer">Answer now</button>`;

  for (const tab of ["week", "gantt"]) {
    const on = ui.tab === tab;
    $("tab-" + tab).setAttribute("aria-selected", on);
    $("tab-" + tab).tabIndex = on ? 0 : -1;
    $("p-" + tab).hidden = !on;
  }
  if (ui.tab === "gantt") drawGantt();
  $("gantt-hours").textContent = v.rules.base_hours;

  $("weddings").innerHTML = v.weddings.map(drawWeddingCard).join("");
  drawTasks();
  $("staff").innerHTML = v.staff.map(drawPerson).join("");
  $("log-h").textContent = v.week > 1 ? `Week ${v.week - 1}` : "Last week";
  $("log").innerHTML = v.last_week.filter(e => e.type !== "week_ended").map(e => `<li>${icon(EVENT_ICONS[e.type] || "note")}
    ${e.wedding ? wed(e.wedding) : ""}<span>${esc(logText(e))}</span></li>`).join("") || `<li class="muted">Nothing yet. Queue some tasks, then end the week.</li>`;
}

// The wedding chip already shows the letter, so drop a leading "A: " from the event text.
const logText = e => e.wedding && e.text.startsWith(e.wedding + ": ") ? e.text.slice(e.wedding.length + 2) : e.text;
const times = n => n === 1 ? "once" : `up to ${n} times`;

function drawWeddingCard(w) {
  const venue = w.booked.venue ? `${w.booked.venue.stars} stars, ${money(w.booked.venue.price)}` : "Not booked";
  const when = w.status === "planned"
    ? `${w.wedding_week} <span class="muted" style="font-weight:400">(${w.weeks_to_go === 0 ? "this week" : "in " + w.weeks_to_go})</span>`
    : `${w.wedding_week}`;
  const late = w.tasks.filter(t => t.status === "late" && !t.done_week).length;
  const note = w.status === "failed" ? "Client cancelled, no fee"
    : w.happiness ? `Happiness ${num(w.happiness.total)} (${esc(w.happiness.label)})`
    : late ? `${late} task${late > 1 ? "s" : ""} late` : w.postponements ? `Postponed ${w.postponements}×` : "";
  const button = w.status === "planned"
    ? `<button class="small" data-act="extras" data-wedding="${esc(w.id)}">Risk management…</button>`
    : w.happiness ? `<button class="small quiet" data-act="card" data-wedding="${esc(w.id)}">Happiness card</button>` : "";
  return `
    <article class="panel wcard ${esc(w.id)}">
      <div class="row"><span class="wed lg ${esc(w.id)}">${esc(w.id)}</span><h2 style="flex:1">Wedding ${esc(w.id)}</h2>${badge(w.badge)}</div>
      <dl>
        <div><dt>Wedding week</dt><dd class="num">${when}</dd></div>
        <div><dt>Guests</dt><dd class="num">${w.guests}</dd></div>
        <div><dt>Fee</dt><dd class="num">${money(w.fee)}</dd></div>
        <div><dt>Venue</dt><dd>${venue}</dd></div>
      </dl>
      <div class="meter" role="img" aria-label="${w.tasks_done} of ${w.tasks_total} tasks done"><i style="width:${w.tasks_done / w.tasks_total * 100}%"></i></div>
      <div class="foot"><span>${w.tasks_done} of ${w.tasks_total} tasks done · profit ${money(w.profit)}</span><span>${note}</span></div>
      <div class="foot" style="margin-top:10px"><span>${w.outdoor ? "Outdoor" : "Indoor"} · ${coverCount(w)}</span>${button}</div>
      ${w.status === "planned" ? drawReadiness(w) : ""}
    </article>`;
}

// Day readiness: the planning gaps that could cause problems on the day, while there's time to act.
function drawReadiness(w) {
  if (!w.readiness.length) {
    return `<p class="ready ok">${icon("check")}<span><b>Day readiness:</b> no planning gaps so far. Tasks finished on time at Standard or better never cause problems.</span></p>`;
  }
  const rows = w.readiness.map(r => `<li><span><b>${esc(r.task)} ${esc(r.name)}</b> <small class="muted">${esc(r.cause)}${r.finished ? "" : `. Certain problem if still unfinished on the day`}</small></span>
    <span class="badge ${r.odds >= .5 ? "s-late" : "s-risk"}">${icon("alert")}${pct(r.odds)}</span></li>`).join("");
  return `<details class="ready"><summary>${icon("alert")}<b>Day readiness:</b> ${w.readiness.length} planning gap${w.readiness.length === 1 ? "" : "s"} could cause problems</summary>
    <ul class="gaps">${rows}</ul></details>`;
}

function coverCount(w) {
  const n = w.risks.filter(r => r.bought).length;
  return n === 0 ? "No backup plans yet" : n === 1 ? "1 backup plan" : `${n} backup plans`;
}

function drawTasks() {
  const filters = [["all", "All"], ...v.weddings.map(w => [w.id, `Wedding ${w.id}`]), ["attention", "Needs attention"]];
  $("filters").innerHTML = filters.map(([k, label]) =>
    `<button class="small quiet" aria-pressed="${ui.filter === k}" data-act="filter" data-filter="${esc(k)}">${label}</button>`).join("");
  const rows = [];
  for (const w of v.weddings) {
    if (ui.filter !== "all" && ui.filter !== "attention" && ui.filter !== w.id) continue;
    const tasks = w.tasks.filter(t => ui.filter !== "attention" || (!t.done_week && ["late", "risk"].includes(t.status)));
    if (!tasks.length) continue;
    rows.push(`<tr class="group ${esc(w.id)}"><td colspan="6">${wed(w.id)} Wedding ${esc(w.id)} · week ${w.wedding_week}</td></tr>`);
    for (const t of tasks) rows.push(drawTaskRow(t));
  }
  $("tasks").innerHTML = rows.join("") || `<tr><td colspan="6" class="muted">Nothing needs attention.</td></tr>`;
}

function drawTaskRow(t) {
  const notes = [];
  if (t.waiting_on.length && !t.done_week) notes.push(`Needs ${t.waiting_on.join(", ")}`);
  if (t.has_options && t.stars != null) notes.push(`Booked ${t.stars} stars for ${money(t.price)}`);
  else if (t.has_options) notes.push("Two options to pick from when finished");
  if (t.has_tiers && t.done_week) notes.push(t.tier ? `${t.tier} tier${t.price != null ? " for " + money(t.price) : ""}` : "No tier picked yet");
  if (t.rushed) notes.push(`Rushed for ${money(t.rush_spent)}`);
  const open = !t.done_week && t.status !== "closed";
  const levers = [];
  if (t.has_tiers && open) {
    levers.push(`<select class="small" data-act="tier" data-task="${esc(t.key)}" aria-label="Tier for ${esc(t.id)} ${esc(t.name)}"
      title="Charged when the task finishes. You can switch until then.">
      ${t.tier ? "" : `<option value="" selected>Pick a tier…</option>`}
      ${t.tiers.map(r => `<option value="${esc(r.tier)}" ${r.tier === t.tier ? "selected" : ""}>${esc(r.tier)} · ${money(r.price)} · +${r.look_points} look</option>`).join("")}</select>`);
  }
  // Rush shows once someone is assigned, since its price is their rate.
  if (open && t.rush.available) {
    levers.push(`<button class="small quiet" data-cmd='${attr({ type: "rush", task: t.key })}'
      title="Cuts ${pct(v.rules.rush_time_cut)} of the hours left. You pay ${num(v.rules.rush_pay_mult)}× ${esc(t.assigned)}'s rate for the hours saved, charged now. You can rush a task ${times(v.rules.rushes_per_task)}.">Rush · −${num(t.rush.hours_cut)} h for ${money(t.rush.cost)}</button>`);
  }
  let search = "", searchNote = "";
  if (t.has_options && open) {
    // A switch like Overtime, plus what the extra hours have bought so far.
    const gained = `${num(t.extra_search)} of ${num(t.search_cap)} extra hours · nicer option +${num(t.search_stars)} star${t.search_stars === 1 ? "" : "s"} so far (up to +${num(t.search_star_cap)})`;
    const progress = t.keep_searching
      ? `${gained}. Extra hours are paid and can make the task late.`
      : t.extra_search ? `Stopped: ${gained}. It finishes the next time it's worked.` : "";
    search = `<button class="toggle ${t.keep_searching ? "on" : ""}" role="switch" aria-checked="${t.keep_searching}"
      data-cmd='${attr({ type: "search", task: t.key, on: !t.keep_searching })}'
      title="On: keep working after the hours run out, up to ${num(t.search_cap)} more hours, to raise the nicer option by up to ${num(t.search_star_cap)} star. Off: finish as soon as the hours run out."><i></i>Search longer</button>`;
    searchNote = progress ? `<small class="search-note">${esc(progress)}</small>` : "";
  }
  const who = open
    ? `<select data-act="assign" data-task="${esc(t.key)}" data-was="${esc(t.assigned || "")}" aria-label="Who works on ${esc(t.id)} ${esc(t.name)}">
        <option value="">Nobody</option>${v.staff.map(s => `<option ${s.name === t.assigned ? "selected" : ""}>${esc(s.name)}</option>`).join("")}</select>`
    : t.assigned ? `<span class="who"><span class="av">${esc(t.assigned[0])}</span>${esc(t.assigned)}</span>` : `<span class="muted">—</span>`;
  const lateBy = t.status === "late" && !t.done_week ? ` · ${v.week - t.due_week} wk` : "";
  return `<tr>
    <td class="task" data-l="Task"><b>${esc(t.id)} ${esc(t.name)}</b>${t.required ? ` <span class="req">${icon("star")}Required</span>` : ""}
      ${notes.length ? `<small>${esc(notes.join(" · "))}</small>` : ""}${search || levers.length ? `<div class="levers">${search}${levers.join("")}${searchNote}</div>` : ""}</td>
    <td data-l="Skill">${skillName(t.skill)}</td>
    <td class="num" data-l="Hours left">${t.done_week ? "—" : num(t.hours_left) + " h"}</td>
    <td class="num" data-l="Due">Week ${t.due_week}</td>
    <td data-l="Assigned">${who}</td>
    <td data-l="Status">${badge(t.status, lateBy)}</td></tr>`;
}

function drawPerson(p) {
  const task = key => { const [w, id] = key.split(":"); return v.weddings.find(x => x.id === w)?.tasks.find(t => t.id === id); };
  const queue = p.queue.map((key, i) => {
    const t = task(key);
    const [w] = key.split(":");
    return `<li>${wed(w)}<span class="t">${esc(t ? `${t.id} ${t.name}` : key)}</span>
      <span class="qtools">
        <button class="icon" ${i === 0 ? "disabled" : ""} aria-label="Move ${esc(key)} up" data-cmd='${attr({ type: "move", staff: p.name, task: key, position: i - 1 })}'>↑</button>
        <button class="icon" ${i === p.queue.length - 1 ? "disabled" : ""} aria-label="Move ${esc(key)} down" data-cmd='${attr({ type: "move", staff: p.name, task: key, position: i + 1 })}'>↓</button>
        <button class="icon" aria-label="Take ${esc(key)} off ${esc(p.name)}'s queue" data-cmd='${attr({ type: "unqueue", staff: p.name, task: key })}'>×</button>
      </span></li>`;
  }).join("");
  const train = p.training
    ? `<button class="small" data-cmd='${attr({ type: "untrain", staff: p.name })}'>Cancel training</button>`
    : `<button class="small quiet" ${p.trainings >= p.max_trainings ? "disabled" : ""} data-cmd='${attr({ type: "train", staff: p.name })}'>Train (${p.trainings} of ${p.max_trainings})</button>`;
  return `
    <div class="person">
      <div class="head"><span class="av">${esc(p.name[0])}</span><div><b>${esc(p.name)}</b><small>Speed ${num(p.speed)} · $${num(p.rate)}/h${p.training ? " · training this week" : ""}</small></div></div>
      ${queue ? `<ol class="queue">${queue}</ol>` : `<p class="muted" style="font-size:13px;margin:10px 0">No tasks queued. Pick ${esc(p.name)} in the Assigned column.</p>`}
      <div class="tools">
        <button class="toggle ${p.overtime ? "on" : ""}" role="switch" aria-checked="${p.overtime}" data-cmd='${attr({ type: "overtime", staff: p.name, on: !p.overtime })}'><i></i>Overtime</button>
        <span style="flex:1"></span>${train}
      </div>
    </div>`;
}


// --- Gantt tab -------------------------------------------------------------------------------
// Everything here comes ready-made from view.gantt: windows, worked weeks, forecast, slack.
const weeksWord = n => `${n} week${Math.abs(n) === 1 ? "" : "s"}`;

function drawGantt() {
  const g = v.gantt;
  const filters = [["all", "All"], ...g.weddings.map(w => [w.id, `Wedding ${w.id}`])];
  $("gantt-filters").innerHTML = filters.map(([k, label]) =>
    `<button class="small quiet" aria-pressed="${ui.gfilter === k}" data-act="gfilter" data-filter="${esc(k)}">${label}</button>`).join("");
  $("gantt-legend").innerHTML = `
    <li><span class="key k-window"></span>Planned window</li>
    <li><span class="key k-actual"></span>Worked</li>
    <li><span class="key k-forecast"></span>Forecast</li>
    <li><span class="key k-due" aria-hidden="true">◆</span>Due week</li>
    <li><svg class="i ring" aria-hidden="true"><use href="#i-rings"/></svg>Wedding day</li>
    <li><span class="key k-now"></span>This week</li>
    <li><span class="crit">Critical</span>No spare weeks</li>
    ${g.staff.map(p => `<li><span class="key sc${p.color % 4}">${esc(p.initial)}</span>${esc(p.name)}</li>`).join("")}`;

  const cols = `--weeks:${g.weeks}`;
  const head = [`<div class="gh glabel">Task</div>`];
  for (let n = 1; n <= g.weeks; n++) head.push(`<div class="gh${n === g.now ? " now" : ""}" ${n === g.now ? 'aria-current="true"' : ""}>${n}</div>`);
  const rows = [];
  for (const w of g.weddings) {
    if (ui.gfilter !== "all" && ui.gfilter !== w.id) continue;
    rows.push(`<div class="ggroup ${esc(w.id)}"><div class="glabel">${wed(w.id)} Wedding ${esc(w.id)} · week ${w.wedding_week}${w.status !== "planned" ? " · " + badge(w.status) : ""}</div>
      <div class="gtrack">${trackMarks(g, w)}<svg class="i ring" style="grid-column:${w.wedding_week}" aria-label="Wedding ${esc(w.id)} in week ${w.wedding_week}"><use href="#i-rings"/></svg></div></div>`);
    for (const r of w.rows) rows.push(drawGanttRow(g, w, r));
  }
  $("gantt").setAttribute("style", cols);
  $("gantt").innerHTML = `<div class="ghead">${head.join("")}</div>${rows.join("")}`;
}

function trackMarks(g, w) {
  return `<i class="gnow" style="grid-column:${g.now}"></i><i class="gwed" style="grid-column:${w.wedding_week}"></i>`;
}

function ganttNote(g, r) {
  if (r.done_week) return r.done_week > r.due_week ? `Done week ${r.done_week}, ${weeksWord(r.done_week - r.due_week)} late` : `Done week ${r.done_week}`;
  if (r.status === "closed") return "Never finished";
  if (!r.assigned) return "Not queued";
  if (r.forecast_finish == null) return "Forecast: won't finish in time";
  const late = r.forecast_finish - r.due_week;
  return `Forecast week ${r.forecast_finish}${late > 0 ? `, ${weeksWord(late)} late` : ""}`;
}

function drawGanttRow(g, w, r) {
  const staff = Object.fromEntries(g.staff.map(p => [p.name, p]));
  const block = (b, kind) => {
    const who = b.staff[0] ? staff[b.staff[0].name] : null;
    const names = b.staff.map(s => `${s.name} ${num(s.hours)} h`).join(", ");
    return `<span class="gb ${kind} sc${who ? who.color % 4 : "x"}" style="grid-column:${b.week}" title="${kind === "actual" ? "Worked" : "Forecast"} week ${b.week}: ${esc(names)}">${who ? `<em>${esc(who.initial)}</em>` : ""}</span>`;
  };
  const note = ganttNote(g, r);
  const details = [
    `${r.id} ${r.name}${r.required ? " (required)" : ""}`,
    `Due week ${r.due_week}; planned window week ${r.window.start}${r.window.end !== r.window.start ? " to " + r.window.end : ""}`,
    r.done_week ? null : `${num(r.hours_left)} h left, ${r.assigned ? "assigned to " + r.assigned : "nobody assigned"}`,
    note,
    r.slack == null ? null : `Slack: ${r.slack < 0 ? weeksWord(-r.slack) + " short" : weeksWord(r.slack) + " spare"}${r.critical ? " (critical)" : ""}, about ${weeksWord(r.weeks_left)} of work left`,
    r.depends_on.length ? `Needs ${r.depends_on.join(", ")} first` : null,
  ].filter(Boolean);
  const warn = r.forecast_late || (r.done_week && r.done_week > r.due_week) || r.status === "closed";
  return `<div class="grow${r.critical ? " critical" : ""}${r.done_week ? " done" : ""}" tabindex="0" aria-label="${esc(details.join(". "))}">
    <div class="glabel"><b>${esc(r.id)} ${esc(r.name)}</b>${r.required ? ` <span class="req">${icon("star")}<span class="sr">Required</span></span>` : ""}${r.critical ? ` <span class="crit">Critical</span>` : ""}
      <small class="${warn ? "warn" : ""}">${warn ? icon("alert") : ""}${esc(note)}</small></div>
    <div class="gtrack">${trackMarks(g, w)}
      <span class="gwin" style="grid-column:${r.window.start} / ${r.window.end + 1}"></span>
      ${r.actual.map(b => block(b, "actual")).join("")}${r.forecast.map(b => block(b, "forecast")).join("")}
      <span class="gdue" style="grid-column:${r.due_week}" aria-hidden="true">◆</span>
    </div>
    <div class="gtip" aria-hidden="true">${details.map(d => `<div>${esc(d)}</div>`).join("")}</div>
  </div>`;
}

// --- Popups ------------------------------------------------------------------------------------
function drawDialog(screen) {
  const overlay = $("overlay"), box = $("dialog");
  const pending = v.pending[0];
  let html = "";
  let wid = null;
  if (screen === "dashboard" && pending && !ui.deferred) {
    ui.extras = null;
    wid = pending.wedding;
    html = drawPending(pending);
  } else if (screen === "dashboard" && ui.extras) {
    wid = ui.extras;
    html = drawExtras(v.weddings.find(w => w.id === ui.extras));
  }
  const wasOpen = overlay.classList.contains("show");
  overlay.classList.toggle("show", !!html);
  box.className = `dialog ${wid || ""}`;
  box.innerHTML = html;
  if (html && !wasOpen) (box.querySelector("button.primary:not([disabled])") || box.querySelector("button:not([disabled])"))?.focus();
}

function drawPending(p) {
  const waiting = v.pending.length > 1 ? `<span class="muted" style="float:right;font-size:13px">1 of ${v.pending.length} decisions</span>` : "";
  const later = `<button class="quiet" data-act="later">Decide later</button>`;
  const w = v.weddings.find(x => x.id === p.wedding);
  if (p.type === "choose_option") {
    const what = p.task.endsWith("T3") ? "venue" : "caterer";
    return `${waiting}${wed(p.wedding, `${p.wedding} · ${w.guests} guests`)}
      <h2 id="dialog-h" style="margin-top:10px">${esc(p.name)} is done. Pick a ${what}.</h2>
      <p>Option 1 is the cheaper one, option 2 the nicer one. More stars score more happiness.</p>
      <div class="options">${p.options.map(o => `
        <div class="option">
          <span class="muted" style="font-size:13px">Option ${o.number}</span>${stars(o.stars)}
          <div><div class="price num">${money(o.price)}</div><span class="muted" style="font-size:13px">${money(o.price / w.guests)} per guest</span></div>
          <button class="${o.number === 1 ? "primary" : ""}" data-cmd='${attr({ type: "choose_option", task: p.task, option: o.number })}'>Book option ${o.number}</button>
        </div>`).join("")}</div>
      <div class="actions">${later}</div>`;
  }
  if (p.type === "set_tier") {
    return `${waiting}${wed(p.wedding, `${p.wedding} · ${w.guests} guests`)}
      <h2 id="dialog-h" style="margin-top:10px">${esc(p.name)} is finished. Pick a tier.</h2>
      <p>No tier was picked before the work finished. The price is charged now.</p>
      ${drawTierOptions(p.task, p.tiers, null, false, true)}
      <div class="actions">${later}</div>`;
  }
  if (p.type === "decide_wedding") {
    return `${waiting}${wed(p.wedding, `${p.wedding} · Week ${w.wedding_week}`)}
      <h2 id="dialog-h" style="margin-top:10px">Wedding ${esc(p.wedding)} is this week, but ${p.missing.length === 1 ? "a task isn't" : p.missing.length + " tasks aren't"} finished</h2>
      <p>None of them is required, so the wedding can go ahead. Each unfinished task will cause a problem on the day.</p>
      <ul class="missing">${p.missing.map(m => `<li><span><b>${esc(m.task)} ${esc(m.name)}</b> <span class="muted">· ${num(m.hours_left)} hours left</span></span>${badge("late")}</li>`).join("")}</ul>
      <div class="options">
        <div class="option">
          <h3>Postpone one week</h3>
          <div class="price num">${money(p.postpone_cost)}</div>
          <ul><li>Moves the wedding to week ${p.postpone_to_week}</li><li>${p.postpone_happiness} happiness</li><li>Tasks finished in the extra week count as late (${pct(v.rules.late_points_share)} of their points)</li><li>Postponements left: ${p.postponements_left}</li></ul>
          <button ${p.postponements_left > 0 ? "" : "disabled"} data-cmd='${attr({ type: "decide_wedding", wedding: p.wedding, choice: "postpone" })}'>Postpone</button>
        </div>
        <div class="option pick">
          <h3>Go ahead</h3>
          <ul><li>${p.missing.length} unfinished task${p.missing.length === 1 ? "" : "s"}</li><li>Each one causes a problem on the day</li><li>Unfinished tasks score no on-time points</li></ul>
          <button class="primary" data-cmd='${attr({ type: "decide_wedding", wedding: p.wedding, choice: "go_ahead" })}'>Hold the wedding</button>
        </div>
      </div>
      <div class="actions">${later}</div>`;
  }
  if (p.type === "answer_fix") {
    const pen = w.day.penalties;
    return `${waiting}${wed(p.wedding, `${p.wedding} · Week ${w.wedding_week} · ${w.guests} guests`)}
      <h2 id="dialog-h" style="margin-top:10px">Wedding ${esc(p.wedding)}'s day</h2>
      <p>${daySummaryLine(w.day)} Each problem names its cause below.</p>
      ${drawDayTimeline(w.day)}
      <h3>Decision ${p.decision_number} of ${p.decisions} · ${p.hour}:00 ${esc(p.name)}</h3>
      <p>${esc(p.text)} <span class="muted">${esc(p.because)}</span></p>
      <div class="options">
        <div class="option pick">
          <h3>Pay to fix it</h3>
          <div class="price num">${money(p.fix_cost)}</div>
          <ul><li>${pct(p.fix_chance)} chance it works</li><li>A fixed problem costs ${pen.fixed} happiness point${pen.fixed === 1 ? "" : "s"}</li><li>If the fix fails, you still pay and it costs ${pen.unfixed} points, as if left unfixed</li></ul>
          <button class="primary" data-cmd='${attr({ type: "answer_fix", wedding: p.wedding, pay: true })}'>Pay ${money(p.fix_cost)}</button>
        </div>
        <div class="option">
          <h3>Let it go</h3>
          <div class="price num">$0</div>
          <ul><li>An unfixed problem costs ${pen.unfixed} happiness points</li></ul>
          <button data-cmd='${attr({ type: "answer_fix", wedding: p.wedding, pay: false })}'>Leave it</button>
        </div>
      </div>
      <div class="actions">${later}</div>`;
  }
  if (p.type === "answer_inquiry") return drawInquiry(p, waiting, later);
  return `<h2 id="dialog-h">Unknown decision: ${esc(p.type)}</h2><div class="actions">${later}</div>`;
}

const OUTCOME = {
  staff: ["s-risk", "Staff handled"], waiting: ["s-risk", "Your call now"], next: ["s-wait", "Your call next"],
  fixed: ["s-ok", "Fixed"], fix_failed: ["s-late", "Fix failed"], unfixed: ["s-late", "Left unfixed"],
};

function daySummaryLine(d) {
  if (!d.problems) return "The day ran smoothly.";
  const staff = d.staff_handled ? ` Your staff handled ${d.staff_handled} on site (−${d.penalties.staff} happiness each).` : "";
  return `${d.problems} problem${d.problems === 1 ? "" : "s"} on the day. ${d.decisions} need${d.decisions === 1 ? "s" : ""} your call.${staff}`;
}

// The whole day at once: each segment, its problems with their planning cause, and what happened.
function drawDayTimeline(d) {
  return `<ol class="timeline day">${d.segments.map(s => {
    const items = [
      ...s.covered.map(c => `<li class="note ok">${icon("check")}<span>${esc(c.text)}</span></li>`),
      ...s.problems.map(p => {
        const [cls, word] = OUTCOME[p.outcome];
        const cost = p.paid ? ` for ${money(p.fix_cost)}` : "";
        return `<li class="note${p.now ? " now" : ""}">${icon("alert")}<span><b>${esc(p.name)}:</b> ${esc(p.text)}
          <small class="muted">${esc(p.because)}</small></span><span class="badge ${cls}">${word}${cost}</span></li>`;
      }),
    ].join("");
    return `<li><time>${s.hour}:00</time><span style="color:var(--${s.smooth ? "ok" : "risk"}-ink)">${icon(s.smooth ? "check" : "alert")}</span>
      <span>${esc(s.name)}${items ? `<ul class="notes">${items}</ul>` : ""}</span>
      <span class="badge ${s.smooth ? "s-ok" : "s-risk"}">${s.smooth ? icon("check") + "OK" : icon("alert") + "Problem"}</span></li>`;
  }).join("")}</ol>`;
}

function drawInquiry(p, waiting, later) {
  const c = p.capacity, b = c.busiest;
  const [cls, ic, word] = VERDICT[c.verdict];
  const scale = Math.max(1, b.share);                  // bar widths as a share of the longest bar
  const width = h => `${(h / b.capacity / scale) * 100}%`;
  return `${waiting}${wed(p.wedding, `${p.wedding} · Week ${p.wedding_week} · ${p.outdoor ? "outdoor" : "indoor"}`)}
    <h2 id="dialog-h" style="margin-top:10px">A new client wants a wedding in week ${p.wedding_week}</h2>
    <p>${p.guests} guests, ${p.weeks_to_go} weeks from now. Accepting adds all ${v.rules.tasks_per_wedding} tasks, and the first one is due in week ${p.first_due_week}. Declining costs nothing.</p>
    <div class="capacity">
      <div class="row"><b style="flex:1">Can your team take it on?</b><span class="badge ${cls}">${icon(ic)}${word}</span></div>
      <p class="muted">Busiest stretch: the work due by week ${b.week} would take ${num(b.current + b.added)} of the ${num(b.capacity)} hours your team has until then (${pct(b.share)}). Without this wedding it's ${pct(b.share_without)}.</p>
      <div class="load" role="img" aria-label="Work due by week ${b.week}: ${num(b.current)} hours already booked plus ${num(b.added)} for this wedding, against ${num(b.capacity)} hours of capacity">
        <i class="cur" style="width:${width(b.current)}"></i><i class="add" style="width:${width(b.added)}"></i>
        <span class="cap" style="left:${100 / scale}%"></span>
      </div>
      <div class="legend muted"><span><i class="cur"></i>Already booked ${num(b.current)} h</span><span><i class="add"></i>This wedding ${num(b.added)} h</span><span><i class="cap"></i>Team capacity ${num(b.capacity)} h</span></div>
      <p class="muted" style="margin-bottom:0">The whole wedding needs ${c.hours_low}–${c.hours_high} work hours. Your team does about ${c.team_per_week} a week.</p>
    </div>
    <div class="options">
      <div class="option">
        <h3>Decline</h3>
        <div class="price num">$0</div>
        <ul><li>No penalty</li><li>Your team stays on the weddings you have</li></ul>
        <button data-cmd='${attr({ type: "answer_inquiry", wedding: p.wedding, accept: false })}'>Decline</button>
      </div>
      <div class="option">
        <h3>Accept</h3>
        <div class="price num">${money(p.fee)}</div>
        <ul><li>Fee paid if the wedding is held</li><li>A failed wedding pays nothing</li></ul>
        <button class="primary" data-cmd='${attr({ type: "answer_inquiry", wedding: p.wedding, accept: true })}'>Accept wedding ${esc(p.wedding)}</button>
      </div>
    </div>
    <div class="actions">${later}</div>`;
}


function drawTierOptions(task, tiers, current, locked = false, suggest = false) {
  return `<div class="options tiers">${tiers.map(t => `
    <div class="option ${t.tier === current ? "pick" : ""}">
      <h3>${esc(t.tier)}</h3>
      <div class="price num">${money(t.price)}</div>
      <ul><li>+${t.look_points} look and feel points</li></ul>
      ${locked ? "" : t.tier === current ? badge("done").replace("Done", "Picked")
        : `<button class="${suggest && t.tier === "Standard" ? "primary" : ""}" data-cmd='${attr({ type: "set_tier", task, tier: t.tier })}'>${current ? "Switch to" : "Pick"} ${esc(t.tier)}</button>`}
    </div>`).join("")}</div>`;
}

function drawExtras(w) {
  const covers = w.risks.map(r => {
    const what = r.odds == null
      ? `Fixing task problems on the day costs ${pct(v.rules.vendor_fix_mult)} of the usual price.`
      : `${pct(r.odds)} chance at ${r.hour}:00. Without a backup plan, fixing costs ${money(r.fix_cost)} and works ${pct(r.fix_chance)} of the time.`;
    const action = r.bought ? badge("done").replace("Done", "Bought")
      : `<button class="small" data-cmd='${attr({ type: "buy_risk", wedding: w.id, risk: r.risk })}'>Buy ${esc(r.cover)} · ${money(r.price)}</button>`;
    return `<li><div><b>${esc(r.name)}</b><small class="muted">${esc(what)}</small></div>${action}</li>`;
  }).join("");
  return `${wed(w.id, `${w.id} · Week ${w.wedding_week} · ${w.outdoor ? "outdoor" : "indoor"}`)}
    <h2 id="dialog-h" style="margin-top:10px">Risk management for wedding ${esc(w.id)}</h2>
    <p>Backup plans cost more as the wedding gets closer. Decor and music tiers are picked on their task rows.</p>
    <ul class="covers">${covers}</ul>
    <div class="actions"><button class="primary" data-act="close">Done</button></div>`;
}

// --- Happiness card and season results -------------------------------------------------------
function drawHappiness(w) {
  const h = w.happiness, max = h.max;
  const parts = [
    ["Tasks finished on time", h.on_time, max.on_time, `Required ${v.rules.required_points} points, optional ${v.rules.optional_points}, late tasks ${pct(v.rules.late_points_share)}`],
    ["Venue and food quality", h.quality, max.quality, "From the stars you booked"],
    ["Look and feel", h.look, max.look, "Decor and music tiers"],
    ["Day ran smoothly", h.day, max.day, "Problems on the day take points off"],
  ];
  const day = w.day ? `<p class="muted">${esc(daySummaryLine(w.day))}</p>${drawDayTimeline(w.day)}` : "";
  const back = v.season_over ? "See season results" : `Back to week ${v.week}`;
  $("s-happiness").innerHTML = `
    <div class="page">
      <div class="panel card-hero ${esc(w.id)}">
        <div class="dial" style="--v:${h.total}"><div><span>Happiness</span><b class="num">${num(h.total)}</b><span>of 100</span></div></div>
        <div>
          ${wed(w.id, `Wedding ${w.id} · Week ${w.wedding_week}`)}
          <h1 style="margin:10px 0 6px">${esc(h.label)}</h1>
          <p class="muted">${w.status === "failed" ? "The client cancelled and paid no fee." : `${w.guests} guests.${w.day ? ` Fixes on the day cost ${money(w.day.fix_spent)}.` : ""}`}</p>
        </div>
      </div>
      <div class="grid2">
        <section class="panel">
          <header><h2>Score</h2></header>
          <div class="scores">${parts.map(([l, val, m, n]) => `
            <div class="score"><span>${l} <small class="muted">· ${n}</small></span><em class="num">${num(val)} / ${m}</em>
            <div class="bar"><i style="width:${m ? val / m * 100 : 0}%"></i></div></div>`).join("")}
            <div class="score neg"><span>Postponing <small class="muted">· ${w.postponements} time${w.postponements === 1 ? "" : "s"}</small></span><em class="num">${num(h.postponed)}</em>
            <div class="bar"><i style="width:${Math.min(100, Math.abs(h.postponed) * 10)}%"></i></div></div>
          </div>
        </section>
        <section class="panel">
          <header><h2>On the day</h2></header>
          ${day || `<p class="muted">The wedding never happened.</p>`}
        </section>
      </div>
      <section class="panel">
        <header><h2>Wedding ${esc(w.id)} money</h2></header>
        <table class="money"><tbody>
          <tr><td>Fee from the couple</td><td>${money(w.fee_earned)}</td></tr>
          <tr><td>Everything spent on this wedding</td><td>${money(-w.spent)}</td></tr>
          <tr class="total"><td>Profit</td><td>${money(w.profit)} (${pct(w.profit_share)})</td></tr>
        </tbody></table>
      </section>
      <div style="display:flex;justify-content:flex-end"><button class="primary" data-act="card-done">${back}</button></div>
    </div>`;
  $("s-happiness").querySelector("button.primary").focus();
}

function drawSeason() {
  const t = v.totals;
  const avg = t.average_happiness;
  const title = `${t.weddings_held} of ${t.weddings_total} weddings held and a ${money(t.profit)} ${t.profit >= 0 ? "profit" : "loss"}`;
  $("s-season").innerHTML = `
    <div class="page">
      <div class="panel" style="border-top:4px solid var(--accent)">
        <span class="muted">Season over · ${v.weeks_played} weeks · seed ${v.seed}</span>
        ${v.offers.length ? `<p class="muted" style="margin:6px 0 0">Client offers: ${v.offers.map(o => `wedding ${esc(o.wedding)} ${o.status}`).join(", ")}</p>` : ""}
        <h1 style="margin:8px 0 14px">${esc(title)}</h1>
        <div class="stats">
          <div class="stat"><b class="big num">${money(t.profit)}</b><span>Season profit, ${pct(t.profit_share)} of fees earned</span></div>
          <div class="stat"><b class="big num">${avg == null ? "—" : num(avg)}</b><span>Average happiness</span></div>
          <div class="stat"><b class="big num">${t.postponements}</b><span>Postponements</span></div>
        </div>
      </div>
      <section class="panel">
        <header><h2>Happiness by wedding</h2></header>
        <div class="scores">${v.weddings.map(w => `
          <div class="score ${esc(w.id)}"><span>${wed(w.id)} Wedding ${esc(w.id)}${w.happiness ? ` <small class="muted">· ${esc(w.happiness.label)}</small>` : ""}</span><em class="num">${w.happiness ? num(w.happiness.total) : "—"}</em>
          <div class="bar"><i style="width:${w.happiness ? w.happiness.total : 0}%;background:var(--w)"></i></div></div>`).join("")}</div>
      </section>
      <section class="panel">
        <header><h2>Money by wedding</h2></header>
        <div class="scroll"><table class="stack">
          <thead><tr><th>Wedding</th><th>Week</th><th>Guests</th><th>Fee</th><th>Costs</th><th>Profit</th></tr></thead>
          <tbody>${v.weddings.map(w => `
            <tr><td data-l="Wedding">${wed(w.id)} ${w.status === "failed" ? badge("failed") : ""}</td><td class="num" data-l="Week">${w.wedding_week}</td><td class="num" data-l="Guests">${w.guests}</td>
            <td class="num" data-l="Fee">${money(w.fee_earned)}</td><td class="num" data-l="Costs">${money(w.spent)}</td><td class="num" data-l="Profit"><b>${money(w.profit)}</b></td></tr>`).join("")}
            <tr><td><b>Season</b></td><td></td><td class="num">${v.weddings.reduce((a, w) => a + w.guests, 0)}</td><td class="num">${money(t.fees_earned)}</td><td class="num">${money(t.spent)}</td><td class="num"><b>${money(t.profit)}</b></td></tr>
          </tbody>
        </table></div>
      </section>
      <div style="display:flex;justify-content:flex-end;gap:8px;flex-wrap:wrap">
        ${v.weddings.filter(w => w.happiness).map(w => `<button class="quiet" data-act="card" data-wedding="${esc(w.id)}">Wedding ${esc(w.id)} card</button>`).join("")}
        <button class="primary" data-act="new-game">Play another season</button>
      </div>
    </div>`;
}

// --- Clicks and keys -----------------------------------------------------------------------------
document.addEventListener("click", e => {
  const el = e.target.closest("[data-cmd], [data-act]");
  if (!el || el.disabled) return;
  if (el.dataset.cmd) return void send(JSON.parse(el.dataset.cmd), el);
  const act = el.dataset.act;
  if (act === "new-game") {
    if (v.season_over || confirmInline(el)) newGame();
  } else if (act === "extras") { ui.extras = el.dataset.wedding; render(); }
  else if (act === "close") { ui.extras = null; render(); }
  else if (act === "later") { ui.deferred = true; render(); }
  else if (act === "answer") { ui.deferred = false; render(); }
  else if (act === "filter") { ui.filter = el.dataset.filter; render(); }
  else if (act === "gfilter") { ui.gfilter = el.dataset.filter; render(); }
  else if (act === "tab") { ui.tab = el.dataset.tab; render(); $("tab-" + ui.tab).focus(); }
  else if (act === "card") { ui.card = el.dataset.wedding; render(); }
  else if (act === "card-done") { ui.card = null; render(); }
});

// "New game" mid-season asks once by changing its own label, instead of a browser dialog.
function confirmInline(el) {
  if (el.dataset.armed) return true;
  el.dataset.armed = "1";
  el.textContent = "Click again to start over";
  setTimeout(() => { if (el.isConnected) { delete el.dataset.armed; el.textContent = "New game"; } }, 4000);
  return false;
}

document.addEventListener("change", e => {
  const el = e.target;
  if (el.dataset.act === "tier") return void (el.value && send({ type: "set_tier", task: el.dataset.task, tier: el.value }, el));
  if (el.dataset.act !== "assign") return;
  const task = el.dataset.task, was = el.dataset.was, to = el.value;
  if (was && !send({ type: "unqueue", staff: was, task }, el)) return;
  if (to && !send({ type: "queue", staff: to, task }, el) && was) send({ type: "queue", staff: was, task });
});

// Arrow keys move between the two tabs, as a tablist should.
document.addEventListener("keydown", e => {
  if (!e.target.matches?.('[role="tab"]') || !["ArrowLeft", "ArrowRight"].includes(e.key)) return;
  ui.tab = ui.tab === "week" ? "gantt" : "week";
  render();
  $("tab-" + ui.tab).focus();
});

document.addEventListener("keydown", e => {
  if (e.key !== "Escape" || !$("overlay").classList.contains("show")) return;
  if (ui.extras && !(v.pending.length && !ui.deferred)) ui.extras = null;
  else ui.deferred = true;
  render();
});

// --- Start ---------------------------------------------------------------------------------------
try {
  engine = await loadEngine({ onStatus: text => { $("load-status").textContent = text; } });
  newGame();
} catch (err) {
  console.error(err);
  $("load-status").innerHTML = `${icon("alert")} The game couldn't load: ${esc(err.message)}<br>
    Open the page through a web address (see README), not by double-clicking the file.`;
}
