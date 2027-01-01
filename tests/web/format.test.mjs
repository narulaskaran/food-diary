import assert from 'node:assert/strict';
import { test } from 'node:test';
import { addDays, awayZone, byMeal, clock, dayName, esc, shortDelta, sourceLabel } from '../../web/format.js';

test('text from the diary cannot become markup', () => {
  assert.equal(esc(`<img src=x onerror="a('b')">&`), '&lt;img src=x onerror=&quot;a(&#39;b&#39;)&quot;&gt;&amp;');
  assert.equal(esc(null), '');
});

test('days move by calendar date, across months and clock changes', () => {
  assert.equal(addDays('2026-03-08', 1), '2026-03-09');
  assert.equal(addDays('2026-03-01', -1), '2026-02-28');
  assert.equal(dayName('2026-03-19', '2026-03-20'), 'Yesterday');
});

test('times show as logged, and travel is named', () => {
  assert.equal(clock('2026-03-20T00:05:00-05:00').label, '12:05 am');
  assert.equal(clock('2026-03-20T13:30:00+09:00').label, '1:30 pm');
  assert.equal(awayZone('2026-03-20T13:00:00-05:00', 'America/Chicago'), '');
  assert.equal(awayZone('2026-01-20T13:00:00-06:00', 'America/Chicago'), '');
  assert.equal(awayZone('2026-03-20T13:00:00+05:30', 'America/Chicago'), 'UTC+5:30');
});

test('entries group by time of day, with a counted-back snack last', () => {
  const entry = (eaten_at, diary_date = null) => ({ eaten_at, diary_date, day: diary_date || eaten_at.slice(0, 10) });
  const groups = byMeal([
    entry('2026-03-21T01:00:00-05:00', '2026-03-20'),
    entry('2026-03-20T08:00:00-05:00'),
    entry('2026-03-20T23:30:00-05:00'),
  ]);
  assert.deepEqual(groups.map((g) => g.name), ['Breakfast', 'Evening', 'Late night']);
});

test('labels', () => {
  assert.equal(shortDelta(1240), '+1.2k');
  assert.equal(sourceLabel('photo_estimate'), 'Photo');
  assert.equal(sourceLabel('restaurant_lookup'), 'Restaurant');
  assert.equal(sourceLabel('recipe'), 'recipe');
});
