// Small display helpers with no access to the page, so that they can be tested on their own.
// Anything that is a calculation belongs on the server instead.

export const fmt = (n) => Math.round(n || 0).toLocaleString('en-US');

const ESCAPES = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
/** Everything the diary stores came from somewhere else, so it is escaped before it reaches the page. */
export const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ESCAPES[c]);

/* ---- days are plain YYYY-MM-DD strings; noon UTC keeps them from shifting ---- */
export const dayObject = (iso) => new Date(`${iso}T12:00:00Z`);
export function addDays(iso, n) {
  const d = dayObject(iso);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}
export function dayName(iso, today) {
  if (iso === today) return 'Today';
  if (iso === addDays(today, -1)) return 'Yesterday';
  return dayObject(iso).toLocaleDateString(undefined, { weekday: 'long', timeZone: 'UTC' });
}
export const dayShort = (iso, year) =>
  dayObject(iso).toLocaleDateString(undefined, { month: 'short', day: 'numeric', timeZone: 'UTC', ...(year && { year: 'numeric' }) });

/** The clock time as logged. Read from the text, so travel and clock changes never shift it. */
export function clock(iso) {
  const m = /T(\d{2}):(\d{2})/.exec(iso || '');
  if (!m) return { hour: 12, label: '—' };
  const hour = +m[1];
  return { hour, label: `${hour % 12 || 12}:${m[2]}${hour < 12 ? ' am' : ' pm'}` };
}

/** "UTC−8" when a meal was logged away from `zone`, so that travel days read clearly. */
export function awayZone(iso, zone) {
  const m = /([+-])(\d{2}):(\d{2})$/.exec(iso || '');
  if (!m) return '';
  const minutes = (m[1] === '-' ? -1 : 1) * (+m[2] * 60 + +m[3]);
  const at = new Date(iso);
  const wall = `${at.toLocaleString('sv-SE', { timeZone: zone }).replace(' ', 'T')}Z`;
  if (Math.round((Date.parse(wall) - at.getTime()) / 60000) === minutes) return '';
  return `UTC${minutes < 0 ? '−' : '+'}${+m[2]}${m[3] === '00' ? '' : `:${m[3]}`}`;
}

export function shortDelta(n) {
  const size = Math.abs(Math.round(n));
  return (n < 0 ? '−' : '+') + (size < 1000 ? size : `${(size / 1000).toFixed(1)}k`);
}

/** A short label for where the numbers came from. Unknown sources are shown as they are. */
export function sourceLabel(source) {
  const s = (source || '').toLowerCase();
  if (/image|photo/.test(s) && !/label/.test(s)) return 'Photo';
  if (/label|packaged/.test(s)) return 'Label';
  if (/restaurant/.test(s)) return 'Restaurant';
  if (/prior/.test(s)) return 'Repeat';
  if (/user|manual/.test(s)) return 'Your numbers';
  if (/^$|estimate|text/.test(s)) return 'Estimate';
  return source;
}

const MEALS = [['Early', 5], ['Breakfast', 11], ['Lunch', 15], ['Afternoon', 18], ['Dinner', 22], ['Evening', 24]];
/** Entries grouped by time of day. One eaten after midnight that counts toward the day before goes last. */
export function byMeal(entries) {
  const groups = [...MEALS.map(([name]) => name), 'Late night'].map((name) => ({ name, items: [] }));
  for (const e of entries) {
    const late = e.diary_date && e.eaten_at.slice(0, 10) > e.day;
    groups[late ? MEALS.length : MEALS.findIndex(([, before]) => clock(e.eaten_at).hour < before)].items.push(e);
  }
  return groups.filter((g) => g.items.length);
}
