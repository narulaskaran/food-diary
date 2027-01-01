// Draws what the API returns. Totals, averages, pace and advice are all worked out on the server.
import { addDays, awayZone, byMeal, clock, dayName, dayObject, dayShort, esc, fmt, shortDelta, sourceLabel } from './format.js';

const REFRESH_MS = 60000;
const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const LB_PER_KG = 2.2046226218;
const zone = Intl.DateTimeFormat().resolvedOptions().timeZone || undefined; // the device's, so "today" is right when travelling
const state = { today: null, day: null, days: [], totals: null, trends: null, settings: null, openId: null };
const $ = (id) => document.getElementById(id);

/* ---- API ---- */
async function api(method, path, body) {
  const url = new URL(`api${path}`, location.href);
  if (zone) url.searchParams.set('timezone', zone);
  const options = { method, cache: 'no-store' };
  if (body) Object.assign(options, { body: JSON.stringify(body), headers: { 'Content-Type': 'application/json' } });
  const response = await fetch(url, options);
  const answer = await response.json().catch(() => null);
  if (!response.ok) throw Object.assign(new Error(answer?.error?.message || `HTTP ${response.status}`), { code: answer?.error?.code });
  return answer;
}

async function loadAll() {
  try {
    if (!state.settings?.setup_complete) state.settings = await api('GET', '/settings');
    if (!state.settings.setup_complete) {
      $('updated').textContent = '';
      if (!$('sheet').classList.contains('show')) openSettings();
      return;
    }
    const [trends, days] = await Promise.all([api('GET', '/trends'), api('GET', '/days?n=30')]);
    const wasToday = !state.day || state.day === state.today; // follow along past midnight
    Object.assign(state, { trends, days, today: trends.today });
    if (wasToday) state.day = state.today;
    await loadDay(state.day);
    $('main').hidden = false;
    renderStrip();
    renderTrends();
    renderWeight();
    $('updated').textContent = `Updated ${new Date().toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })}`;
  } catch (error) {
    $('updated').textContent = 'Couldn’t load the diary';
    toast(`Couldn’t load: ${error.message}`, { error: true });
  }
}

async function loadDay(day) {
  const totals = await api('GET', `/days/${day}`);
  if (day !== state.day) return; // moved on while this was in flight
  state.totals = totals;
  renderHeader();
  renderSummary();
  renderLog();
}

function goTo(day) {
  if (!state.today || day > state.today) return;
  Object.assign(state, { day, openId: null });
  renderHeader();
  renderStrip();
  renderTrends();
  loadDay(day).catch((e) => toast(`Couldn’t load that day: ${e.message}`, { error: true }));
}

/* ---- header ---- */
function renderHeader() {
  const isToday = state.day === state.today;
  $('day-main').textContent = dayName(state.day, state.today);
  $('day-sub').textContent = dayShort(state.day, !isToday);
  $('next-day').disabled = state.day >= state.today;
  $('day-label').setAttribute('aria-label', isToday ? 'Today' : `${dayShort(state.day)}. Jump to today`);
  document.title = `${isToday ? 'Today' : dayShort(state.day)} · Food diary`;
}

/* ---- summary ---- */
function macroRow(el, name, color, have, target) {
  const pct = target ? Math.min(have / target, 1) * 100 : 0;
  el.innerHTML = `
    <div class="macro-head"><span class="macro-name"><i style="background:${color}"></i>${name}</span>
      <span class="macro-val"><b>${fmt(have)}</b> / ${fmt(target)} g</span></div>
    <div class="bar" role="progressbar" aria-label="${name}" aria-valuemin="0" aria-valuemax="${target}" aria-valuenow="${have}"><div style="width:${pct}%;background:${color}"></div></div>
    ${have >= target ? '<div class="macro-note met">✓ Target met</div>' : ''}`;
}

function renderSummary() {
  const t = state.totals, target = t.targets, left = t.left.calories, over = left < 0;
  const around = 2 * Math.PI * 52;
  const share = target.calories ? Math.max(0, Math.min(t.calories / target.calories, 1)) : 0;
  $('ring-fill').setAttribute('stroke-dasharray', `${share * around} ${around}`);
  $('ring-fill').style.opacity = share ? 1 : 0; // the round end would show as a dot
  $('ring-fill').classList.toggle('over2', over);
  $('ring-center').classList.toggle('is-over', over);
  $('cal-left').textContent = fmt(Math.abs(left));
  $('cal-left-label').textContent = over ? 'cal over' : 'cal left';
  $('ring').setAttribute('aria-label', `${fmt(t.calories)} of ${fmt(target.calories)} calories, ${fmt(Math.abs(left))} ${over ? 'over' : 'left'}`);
  $('eaten').innerHTML = `<b>${fmt(t.calories)}</b> eaten of <b>${fmt(target.calories)}</b> cal target`;
  macroRow($('macro-protein'), 'Protein', 'var(--protein)', t.protein, target.protein);
  macroRow($('macro-fiber'), 'Fiber', 'var(--fiber)', t.fiber, target.fiber);
  $('advice').hidden = !t.advice;
  if (t.advice) {
    $('advice').className = `advice ${t.advice.tone}`;
    $('advice').innerHTML = `<b>${esc(t.advice.title)}</b>${esc(t.advice.body)}`;
  }
}

/* ---- day strip ---- */
const missing = (d) => (d.count ? 'not tracked' : 'nothing logged');

function renderStrip() {
  // One scale for all 30 days, so a day of feasting looks nothing like a normal one.
  const scale = Math.max(1, ...state.days.map((d) => Math.max(d.calories, d.targets.calories * 1.25)));
  const height = (value) => `${(Math.max(0, value) / scale) * 100}%`;
  $('strip').innerHTML = state.days.map((d) => {
    const target = d.targets.calories, met = d.is_logged && d.protein >= d.targets.protein;
    const active = d.date === state.day;
    const bar = !d.is_logged ? '<span class="mini none"></span>' : `<span class="mini">
      <div class="in" style="height:${height(d.is_over ? target : d.calories)}"></div>
      ${d.is_over ? `<div class="ex" style="bottom:${height(target)};height:${height(d.calories - target)}"></div>` : ''}
      <div class="tick" style="bottom:${height(target)}"></div></span>`;
    const label = `${dayShort(d.date)}: ` + (d.is_logged
      ? `${fmt(d.calories)} of ${fmt(target)} cal${d.is_over ? ' (over)' : ''}, ${fmt(d.protein)} g protein${met ? ' (target met)' : ''}`
      : missing(d));
    return `<button class="daychip${d.date === state.today ? ' today' : ''}${active ? ' active' : ''}" role="option" aria-selected="${active}" data-day="${d.date}" title="${esc(label)}" aria-label="${esc(label)}">
      <span class="dow">${WEEKDAYS[dayObject(d.date).getUTCDay()]}</span>
      <span class="num">${dayObject(d.date).getUTCDate()}</span>${bar}
      <span class="delta${d.is_over ? ' over' : ''}">${d.is_over ? shortDelta(d.calories - target) : d.is_logged ? '' : '–'}</span>
      <span class="pdot${met ? ' met' : ''}"></span></button>`;
  }).join('');
  // Scroll the strip alone; scrollIntoView would also move the page under the reader.
  const strip = $('strip'), chip = strip.querySelector('.active');
  if (!chip) return;
  const box = chip.getBoundingClientRect(), frame = strip.getBoundingClientRect();
  strip.scrollLeft += box.left + box.width / 2 - frame.left - frame.width / 2;
}

/* ---- log, grouped by meal ---- */
function renderLog() {
  const { entries, tracking_status: status, note } = state.totals;
  const parts = [];
  if (entries.length) parts.push(entries.length === 1 ? '1 item' : `${entries.length} items`);
  if (entries.some((e) => e.is_estimate)) parts.push('~ means estimated');
  if (status === 'not_tracked') parts.push(`not tracked${note ? `: ${note}` : ''}`);
  $('log-count').textContent = parts.join(' · ');
  $('log').classList.toggle('long', entries.length > 7);
  $('log').innerHTML = entries.length
    ? byMeal(entries).map((g) => `<div class="meal"><div class="meal-head"><span>${g.name}</span><span>${fmt(g.items.reduce((a, e) => a + e.calories, 0))} cal</span></div>${g.items.map(entryHtml).join('')}</div>`).join('')
    : `<div class="empty"><strong>Nothing logged ${state.day === state.today ? 'yet today' : 'this day'}.</strong>Tell your agent what you ate, or send it a photo. It shows up here within a minute.</div>`;
}

function entryHtml(e) {
  const open = state.openId === e.id, source = sourceLabel(e.source), notes = (e.raw_input || '').trim();
  const time = clock(e.eaten_at).label, away = awayZone(e.eaten_at, zone);
  return `<div class="entry${open ? ' open' : ''}">
    <button class="entry-main" aria-expanded="${open}" data-toggle="${e.id}">
      <span class="entry-time">${time}${away ? `<small>${away}</small>` : ''}</span>
      <span><span class="entry-name">${esc(e.name)}</span>
        <span class="entry-macros"><b>${fmt(e.protein)} g</b> protein · <b>${fmt(e.fiber)} g</b> fiber${source === 'Estimate' ? '' : ` <span class="src">${esc(source)}</span>`}</span></span>
      <span class="entry-cal">${e.is_estimate ? '<small>~</small>' : ''}${fmt(e.calories)} <small>cal</small></span>
    </button>
    <div class="entry-detail">
      ${e.diary_date ? `<p><span class="label">Counted toward ${dayShort(e.day)}</span>Eaten ${dayShort(e.eaten_at.slice(0, 10))} at ${time}</p>` : ''}
      ${notes ? `<p><span class="label">Notes</span>${esc(notes)}</p>` : ''}
      <p><span class="label">Source</span>${esc(source)} <span style="color:var(--muted)">(${esc(e.source)})</span></p>
      <button class="btn btn-danger" data-delete="${e.id}">Delete entry</button>
    </div></div>`;
}

/* ---- trends: 14 days of calories against the target ---- */
function renderTrends() {
  const { days, ...stats } = state.trends.nutrition;
  const W = 340, H = 150, padL = 34, padB = 20, padT = 8, plotH = H - padB - padT;
  const target = days[days.length - 1].targets;
  const top = Math.ceil(Math.max(1, ...days.map((d) => Math.max(d.calories, d.targets.calories * 1.25))) / 500) * 500;
  const step = (W - padL) / days.length, bar = Math.max(step - 6, 4), base = padT + plotH;
  const y = (v) => base - (Math.max(0, v) / top) * plotH;
  const targetY = y(target.calories);
  let svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Calories per day for the last 14 days against target">`;
  for (const g of [0, top]) {
    svg += `<line class="gridline" x1="${padL}" x2="${W}" y1="${y(g)}" y2="${y(g)}"/><text class="axis" x="${padL - 6}" y="${y(g) + 3}" text-anchor="end">${fmt(g)}</text>`;
  }
  svg += `<text class="tag" x="${padL - 6}" y="${targetY + 4}" text-anchor="end">${fmt(target.calories)}</text>`;
  days.forEach((d, i) => {
    const left = padL + i * step, x = left + (step - bar) / 2;
    svg += `<rect class="hit" data-day="${d.date}" x="${left}" y="${padT}" width="${step}" height="${plotH + padB}" tabindex="0" role="button" aria-label="${esc(`${dayShort(d.date)}: ${d.is_logged ? `${fmt(d.calories)} cal` : missing(d)}`)}"/>`;
    if (d.is_logged) {
      // Rounded at the top, square at the base
      const height = Math.max(base - y(d.calories), 2), r = Math.min(4, bar / 2, height);
      const path = `M${x},${base}V${base - height + r}q0,-${r} ${r},-${r}H${x + bar - r}q${r},0 ${r},${r}V${base}Z`;
      svg += `<path class="calbar" d="${path}"/>`;
      if (d.is_over) svg += `<clipPath id="over${i}"><rect x="${x}" y="0" width="${bar}" height="${y(d.targets.calories)}"/></clipPath><path class="overbar" clip-path="url(#over${i})" d="${path}"/>`;
      if (d.date === state.day) svg += `<path class="selbox" d="${path}"/>`;
    } else {
      svg += `<rect class="nolog" x="${x}" y="${targetY}" width="${bar}" height="${base - targetY}" rx="3"/>`;
    }
    if (i % 2 === (days.length - 1) % 2) svg += `<text class="axis" x="${x + bar / 2}" y="${H - 5}" text-anchor="middle">${dayObject(d.date).getUTCDate()}</text>`;
  });
  $('cal-chart').innerHTML = `${svg}<line class="target" x1="${padL}" x2="${W}" y1="${targetY}" y2="${targetY}"/></svg>`;

  const logged = stats.logged_days, over = stats.average_over_target > 0;
  $('trend-lead').innerHTML = `<strong class="${!logged ? '' : over ? 'off' : 'good'}">${esc(stats.headline)}</strong>` +
    (logged ? `<span>On target ${stats.on_target_days} of ${logged} logged days</span>` : '');
  $('trend-support').innerHTML = logged ? `Protein: <b>${fmt(stats.average_protein)}</b> of ${fmt(target.protein)} g a day, met ${stats.protein_met_days} of ${logged} days` : '';
  const skipped = stats.finished_days - logged;
  $('trend-details').innerHTML = `<p>${logged ? `Average ${fmt(stats.average_calories)} cal against a ${fmt(target.calories)} target. ` : ''}` +
    `Covers the ${logged} logged days before today; ${skipped} ${skipped === 1 ? 'day wasn’t' : 'days weren’t'} logged. On target allows 5% over.</p>`;
  $('glance-trend').textContent = stats.headline.replace(', on average', '');
  $('glance-trend').className = logged && over ? 'off' : '';
  $('glance-trend-sub').textContent = logged ? 'a day, on average' : '';
}

/* ---- weight: pace headline, smoothed line against the plan ---- */
function renderWeight() {
  const w = state.trends.weight, { goal, trend, latest, unit, needed_weekly_rate: needed } = w;
  const one = (v) => v.toFixed(1), signed = (v) => `${v < 0 ? '−' : '+'}${one(Math.abs(v))}`;
  const tone = w.tone === 'slow' ? '' : w.tone || '';
  $('weight-lead').innerHTML = `<strong class="${tone}">${esc(w.headline)}</strong>${w.detail ? `<span>${esc(w.detail)}</span>` : ''}`;
  const steady = trend && Math.abs(trend.weekly_rate) < 0.05;
  $('glance-weight').textContent = !trend ? w.headline : steady ? 'Steady' : `${signed(trend.weekly_rate)} ${unit}/week`;
  $('glance-weight').className = tone;
  const reached = goal && needed !== null && (goal.target_weight > goal.start_weight ? needed <= 0 : needed >= 0);
  $('glance-weight-sub').textContent = needed === null ? '' : reached ? 'at goal' : `need ${signed(needed)} for goal`;

  const from = goal ? goal.start_date : w.readings[0]?.date, to = goal && goal.target_date > state.today ? goal.target_date : state.today;
  $('weight-chart').hidden = $('weight-more').hidden = !goal && !latest;
  if (!goal && !latest) return;
  const W = 340, H = 166, padL = 28, padR = 6, padB = 20, padT = 10;
  const values = [...w.readings.map((p) => p.weight), ...(goal ? [goal.start_weight, goal.target_weight] : [])];
  const low = Math.min(...values) - 3, high = Math.max(...values) + 2;
  const t0 = dayObject(from).getTime(), span = Math.max(dayObject(to).getTime() - t0, 86400000);
  const x = (d) => padL + ((dayObject(d).getTime() - t0) / span) * (W - padL - padR);
  const y = (v) => padT + ((high - v) / (high - low)) * (H - padT - padB);
  let svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(`${w.headline}. ${w.detail || ''}`)}">`;
  const gap = high - low > 14 ? 10 : 5;
  for (let v = Math.ceil(low / gap) * gap; v <= high; v += gap) {
    svg += `<line class="gridline" x1="${padL}" x2="${W - padR}" y1="${y(v)}" y2="${y(v)}"/><text class="axis" x="${padL - 6}" y="${y(v) + 3}" text-anchor="end">${v}</text>`;
  }
  if (goal) {
    svg += `<line class="planned" x1="${x(goal.start_date)}" y1="${y(goal.start_weight)}" x2="${x(goal.target_date)}" y2="${y(goal.target_weight)}"/>` +
      `<circle cx="${x(goal.target_date)}" cy="${y(goal.target_weight)}" r="3.5" style="fill:var(--text-2)"/>`;
  }
  for (const p of w.readings) svg += `<circle class="wraw" cx="${x(p.date)}" cy="${y(p.weight)}" r="2"/>`;
  const line = [...w.smoothed, ...(trend ? [{ date: state.today, weight: trend.current }] : [])];
  if (line.length) {
    const end = line[line.length - 1], endX = x(end.date);
    svg += `<path class="wline" d="${line.map((p, i) => `${i ? 'L' : 'M'}${x(p.date).toFixed(2)},${y(p.weight).toFixed(2)}`).join('')}"/>` +
      `<circle cx="${endX}" cy="${y(end.weight)}" r="3.5" style="fill:var(--accent)"/>`;
    // Name the lines where they are today, on whichever side has room
    const right = endX < W - 90, at = `x="${endX + (right ? 8 : -8)}" text-anchor="${right ? 'start' : 'end'}"`;
    const planned = goal && state.today < goal.target_date ? w.planned_today : null;
    // The heavier of the two is named above its line and the other below, so the names never meet.
    const above = planned === null || end.weight > planned;
    const youY = y(end.weight) + (planned === null ? 4 : above ? -6 : 14);
    const planY = y(planned ?? 0) + (above ? 14 : -6);
    svg += `<text class="tag" ${at} y="${youY}">You, ${one(end.weight)}</text>`;
    if (planned !== null) svg += `<text class="tag plan" ${at} y="${planY}">Plan, ${one(planned)}</text>`;
  }
  svg += `<text class="axis" x="${padL}" y="${H - 4}">${dayShort(from)}</text><text class="axis" x="${W - padR}" y="${H - 4}" text-anchor="end">${goal ? `${one(goal.target_weight)} by ${dayShort(goal.target_date)}` : 'Today'}</text>`;
  for (const p of w.readings) {
    const text = `${one(p.weight)} ${unit}${p.planned === null ? '' : `, planned ${one(p.planned)} ${unit}`}`;
    svg += `<circle class="hit" data-tip="${esc(`${dayShort(p.date)}|${text}`)}" cx="${x(p.date)}" cy="${y(p.weight)}" r="7" tabindex="0" aria-label="${esc(`${dayShort(p.date)}: ${text}`)}"/>`;
  }
  $('weight-chart').innerHTML = `${svg}</svg>`;
  $('weight-details').innerHTML =
    (latest ? `<p>Last weigh-in: ${one(latest.weight)} ${unit} on ${dayShort(latest.date)}.</p>` : '') +
    (goal && trend?.projected ? `<p>At this pace: about ${Math.round(trend.projected)} ${unit} by ${dayShort(goal.target_date)}. An estimate, not a prediction.</p>` : '') +
    (goal ? `<p>Plan: ${one(goal.start_weight)} ${unit} on ${dayShort(goal.start_date)} to ${one(goal.target_weight)} ${unit} by ${dayShort(goal.target_date)}.</p>` : '') +
    (trend ? `<p>Dots are weigh-ins. The line and pace are a straight-line fit over the past 30 days (${trend.days} weigh-in days), which evens out daily swings.</p>` : '');
}

/* ---- tooltip (hover and keyboard focus) ---- */
const tip = $('tooltip');
function showTip(el) {
  if (el.dataset.day) {
    const d = state.trends.nutrition.days.find((day) => day.date === el.dataset.day);
    tip.innerHTML = `<b>${dayName(d.date, state.today)}, ${dayShort(d.date)}</b><br>` + (d.is_logged
      ? `${fmt(d.calories)} / ${fmt(d.targets.calories)} cal<br>${fmt(d.protein)} g protein · ${fmt(d.fiber)} g fiber` : missing(d));
  } else {
    const [day, text] = el.dataset.tip.split('|');
    tip.innerHTML = `<b>${esc(day)}</b><br>${esc(text)}`;
  }
  tip.classList.add('show');
  const box = el.getBoundingClientRect();
  tip.style.left = `${Math.min(Math.max(8, box.left + box.width / 2 - tip.offsetWidth / 2), innerWidth - tip.offsetWidth - 8)}px`;
  tip.style.top = `${box.top - tip.offsetHeight - 8 < 60 ? box.bottom + 8 : box.top - tip.offsetHeight - 8}px`;
}
for (const name of ['mouseover', 'focusin']) document.addEventListener(name, (e) => e.target.classList?.contains('hit') && showTip(e.target));
for (const name of ['mouseout', 'focusout', 'scroll']) document.addEventListener(name, () => tip.classList.remove('show'), true);

/* ---- delete, with undo ---- */
async function remove(id) {
  try {
    const { entry } = await api('DELETE', `/entries/${id}`);
    state.openId = null;
    toast(`Deleted ${entry.name}`, { undo: () => restore(id) });
  } catch (error) {
    toast(`Couldn’t delete: ${error.message}`, { error: true });
  }
  await loadAll();
}
async function restore(id) {
  try {
    const { entry } = await api('POST', `/entries/${id}/restore`);
    toast(`Restored ${entry.name}`);
  } catch (error) {
    toast(`Couldn’t restore: ${error.message}`, { error: true });
  }
  await loadAll();
}

let toastTimer;
function toast(message, { error = false, undo } = {}) {
  const el = $('toast');
  el.textContent = message;
  el.classList.toggle('error', error);
  if (undo) {
    const button = document.createElement('button');
    button.textContent = 'Undo';
    button.onclick = () => { el.classList.remove('show'); undo(); };
    el.append(button);
  }
  el.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove('show'), undo ? 10000 : 3000);
}

/* ---- settings, which are also the first-run setup ---- */
const form = $('settings');
const GOAL_FIELDS = ['target_weight', 'start_weight', 'start_date', 'target_date'];
let opener, goalBefore;
const goalNow = () => JSON.stringify(GOAL_FIELDS.map((name) => form.elements[name].value));

async function openSettings() {
  try {
    state.settings = await api('GET', '/settings');
  } catch (error) {
    return toast(`Couldn’t load settings: ${error.message}`, { error: true });
  }
  const s = state.settings, chosen = s.timezone || zone || 'UTC';
  const zones = new Set([chosen, 'UTC', ...(Intl.supportedValuesOf?.('timeZone') || [])]);
  form.elements.timezone.innerHTML = [...zones].sort().map((z) => `<option${z === chosen ? ' selected' : ''}>${esc(z)}</option>`).join('');
  for (const name of ['calories', 'protein', 'fiber']) form.elements[name].value = s.target?.[name] ?? '';
  for (const name of GOAL_FIELDS) form.elements[name].value = s.goal?.[name] ?? '';
  form.elements.weight_unit.value = form.dataset.unit = s.weight_unit;
  goalBefore = goalNow();
  $('settings-title').textContent = s.setup_complete ? 'Settings' : 'Welcome';
  $('settings-intro').textContent = s.setup_complete ? '' : 'Set where you live and what you aim for each day. You can change these later.';
  $('settings-intro').hidden = s.setup_complete;
  $('target-note').textContent = s.setup_complete ? 'changes apply from today' : '';
  $('settings-cancel').hidden = !s.setup_complete;
  $('settings-actions').style.gridTemplateColumns = s.setup_complete ? '' : '1fr';
  $('settings-error').hidden = true;
  opener = document.activeElement;
  $('toast').classList.remove('show');
  $('sheet').classList.add('show');
  $('sheet').setAttribute('aria-hidden', 'false');
  form.elements[s.setup_complete ? 'timezone' : 'calories'].focus();
}
function closeSettings() {
  if (!state.settings?.setup_complete) return; // nothing to show until setup is done
  $('sheet').classList.remove('show');
  $('sheet').setAttribute('aria-hidden', 'true');
  opener?.focus();
}
form.elements.weight_unit.onchange = (e) => {
  const untouched = goalNow() === goalBefore, factor = e.target.value === 'kg' ? 1 / LB_PER_KG : LB_PER_KG;
  for (const name of ['target_weight', 'start_weight']) {
    const field = form.elements[name];
    if (field.value && form.dataset.unit !== e.target.value) field.value = Math.round(field.value * factor * 10) / 10;
  }
  form.dataset.unit = e.target.value;
  if (untouched) goalBefore = goalNow();
};
form.onsubmit = async (e) => {
  e.preventDefault();
  const value = (name) => form.elements[name].value, complain = (message) => {
    $('settings-error').textContent = message;
    $('settings-error').hidden = false;
    $('settings-error').scrollIntoView({ block: 'nearest' });
  };
  if (['calories', 'protein', 'fiber'].some((name) => value(name) === '')) return complain('Fill in calories, protein and fiber.');
  const body = { timezone: value('timezone'), weight_unit: value('weight_unit') }, old = state.settings.target;
  const target = { calories: +value('calories'), protein: +value('protein'), fiber: +value('fiber') };
  if (!old || Object.keys(target).some((k) => target[k] !== old[k])) body.target = target;
  if (goalNow() !== goalBefore) { // only when edited, so that saving something else never restarts the goal
    if (!value('target_weight')) body.goal = null;
    else if (!value('target_date')) return complain('Choose a date to reach the goal by.');
    else {
      body.goal = { target_weight: +value('target_weight'), target_date: value('target_date'), unit: value('weight_unit') };
      if (value('start_weight')) body.goal.start_weight = +value('start_weight');
      if (value('start_date')) body.goal.start_date = value('start_date');
    }
  }
  try {
    state.settings = await api('PATCH', '/settings', body);
  } catch (error) {
    return complain(error.code === 'start_weight_required' ? 'Fill in the weight you are starting at.' : error.message);
  }
  closeSettings();
  toast('Saved');
  await loadAll();
};

/* ---- events ---- */
const calm = matchMedia('(prefers-reduced-motion: reduce)');
const reveal = (id) => $(id).scrollIntoView({ behavior: calm.matches ? 'auto' : 'smooth', block: 'start' });
document.addEventListener('click', (e) => {
  const t = e.target.closest('[data-jump],[data-toggle],[data-delete],[data-day]');
  if (!t) return;
  if (t.dataset.jump) reveal(t.dataset.jump);
  else if (t.dataset.toggle) {
    state.openId = state.openId === +t.dataset.toggle ? null : +t.dataset.toggle;
    renderLog();
    document.querySelector(`[data-toggle="${t.dataset.toggle}"]`)?.focus({ preventScroll: true });
  } else if (t.dataset.delete) remove(t.dataset.delete);
  else {
    goTo(t.dataset.day);
    if (t.closest('#cal-chart') && innerWidth < 900) reveal('log-card');
  }
});
document.addEventListener('keydown', (e) => {
  if ($('sheet').classList.contains('show')) {
    if (e.key === 'Escape') closeSettings();
    if (e.key === 'Tab') { // keep focus inside the dialog
      const all = [...form.querySelectorAll('input,select,button')].filter((el) => !el.hidden);
      const edge = e.shiftKey ? all[0] : all[all.length - 1];
      if (document.activeElement === edge) { e.preventDefault(); (e.shiftKey ? all[all.length - 1] : all[0]).focus(); }
    }
    return;
  }
  if ((e.key === 'Enter' || e.key === ' ') && e.target.matches?.('.hit[data-day]')) { e.preventDefault(); goTo(e.target.dataset.day); }
  if (e.altKey || e.ctrlKey || e.metaKey || !state.day || e.target.closest?.('.strip')) return;
  if (e.key === 'ArrowLeft') goTo(addDays(state.day, -1));
  if (e.key === 'ArrowRight') goTo(addDays(state.day, 1));
});
$('prev-day').onclick = () => state.day && goTo(addDays(state.day, -1));
$('next-day').onclick = () => state.day && goTo(addDays(state.day, 1));
$('day-label').onclick = () => state.day !== state.today && goTo(state.today);
$('refresh').onclick = loadAll;
$('open-settings').onclick = openSettings;
$('settings-cancel').onclick = closeSettings;
$('sheet').addEventListener('click', (e) => e.target === $('sheet') && closeSettings());
addEventListener('scroll', () => $('topbar').classList.toggle('scrolled', scrollY > 4), { passive: true });

// Entries arrive from an agent, so look for new ones while the page is visible and when it comes back.
setInterval(() => document.hidden || loadAll(), REFRESH_MS);
document.addEventListener('visibilitychange', () => document.hidden || loadAll());
loadAll();
