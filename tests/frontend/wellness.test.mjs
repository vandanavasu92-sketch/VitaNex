import test from 'node:test';
import assert from 'node:assert/strict';

import {
  aggregateDailySteps,
  aggregateDailySleep,
  buildWellnessSummary,
  getWellnessWindow,
} from '../../frontend/shared/wellnessUtils.js';

const NOW = new Date('2026-12-06T12:00:00Z');

function step(id, date, count, status, quality = 'VALID') {
  return {
    reading_id: id,
    vital_type_id: 8,
    quality_status: quality,
    activity_date: date,
    total_steps: count,
    completeness_status: status,
    recorded_at: `${date}T20:00:00Z`,
  };
}

function sleep(id, start, end, type = 'NIGHT') {
  return {
    reading_id: id,
    vital_type_id: 9,
    quality_status: 'VALID',
    sleep_start: start,
    sleep_end: end,
    session_type: type,
  };
}

test('Wellness reporting windows use UTC dates', () => {
  const window = getWellnessWindow(NOW);

  assert.equal(window.today, '2026-12-06');
  assert.equal(window.measurementFrom, '2026-10-31');
  assert.equal(window.measurementTo, '2026-12-07');
  assert.equal(window.weeklyFrom, '2026-11-30');
  assert.equal(window.monthlyFrom, '2026-11-07');
  assert.equal(window.baselineFrom, '2026-10-31');
  assert.equal(window.baselineTo, '2026-11-30');
});

test('Complete daily steps take priority over partial totals', () => {
  const result = aggregateDailySteps([
    step(121, '2026-12-04', 7500, 'COMPLETE'),
    step(9, '2026-12-04', 6500, 'PARTIAL'),
  ]);

  assert.equal(result.length, 1);
  assert.equal(result[0].steps, 7500);
  assert.equal(result[0].completeness, 'COMPLETE');
});

test('Latest complete aggregate is selected', () => {
  const result = aggregateDailySteps([
    step(1, '2026-12-03', 6000, 'COMPLETE'),
    step(2, '2026-12-03', 8000, 'COMPLETE'),
    step(3, '2026-12-03', 9000, 'PARTIAL'),
  ]);

  assert.equal(result.length, 1);
  assert.equal(result[0].steps, 8000);
});

test('Zero steps are preserved and invalid readings excluded', () => {
  const result = aggregateDailySteps([
    step(1, '2026-12-01', 0, 'COMPLETE'),
    step(2, '2026-12-02', 10000, 'COMPLETE', 'INVALID'),
    step(3, '2026-12-03', -100, 'COMPLETE'),
  ]);

  assert.equal(result.length, 1);
  assert.equal(result[0].steps, 0);
});

test('Steps averages exclude partial and missing days', () => {
  const result = buildWellnessSummary([
    step(1, '2026-12-01', 0, 'COMPLETE'),
    step(2, '2026-12-02', 3000, 'PARTIAL'),
    step(3, '2026-12-03', 8000, 'COMPLETE'),
    step(4, '2026-11-20', 5000, 'COMPLETE'),
  ], [], NOW);

  assert.equal(result.steps.weeklySummary.average, 4000);
  assert.equal(result.steps.weeklySummary.recordedDays, 2);
  assert.equal(result.steps.weeklySummary.partialDays, 1);
  assert.equal(result.steps.weeklySummary.missingDays, 4);
  assert.equal(result.steps.baselineSummary.average, 5000);
  assert.equal(result.steps.baselineChangePercent, -20);
});

test('Overlapping overnight sessions are merged', () => {
  const result = aggregateDailySleep([
    sleep(122, '2026-12-04T04:00:00Z',
               '2026-12-04T12:00:00Z'),
    sleep(10, '2026-12-04T06:36:59.782195Z',
              '2026-12-04T14:06:59.782195Z'),
  ]);

  assert.equal(result.length, 1);
  assert.equal(result[0].nightMinutes, 607);
  assert.equal(result[0].sessions.length, 1);
});

test('Naps remain separate from nightly averages', () => {
  const result = buildWellnessSummary([], [
    sleep(1, '2026-12-02T23:00:00Z',
             '2026-12-03T07:00:00Z'),
    sleep(2, '2026-12-03T13:00:00Z',
             '2026-12-03T14:00:00Z', 'NAP'),
    sleep(3, '2026-12-04T13:00:00Z',
             '2026-12-04T14:00:00Z', 'NAP'),
    sleep(4, '2026-11-20T00:00:00Z',
             '2026-11-20T10:00:00Z'),
  ], NOW);

  assert.equal(result.sleep.latest.date, '2026-12-03');
  assert.equal(result.sleep.latest.nightMinutes, 480);
  assert.equal(result.sleep.latest.napMinutes, 60);
  assert.equal(result.sleep.weeklySummary.average, 480);
  assert.equal(result.sleep.baselineSummary.average, 600);
  assert.equal(result.sleep.baselineChangePercent, -20);

  const napOnly = result.sleep.weekly.find(
    day => day.date === '2026-12-04'
  );

  assert.equal(napOnly.value, null);
});

test('Cross-category overlaps and duplicate naps are removed', () => {
  const [day] = aggregateDailySleep([
    sleep(1, '2026-12-04T00:00:00Z',
             '2026-12-04T08:00:00Z'),
    sleep(2, '2026-12-04T07:00:00Z',
             '2026-12-04T09:00:00Z', 'NAP'),
    sleep(3, '2026-12-04T08:30:00Z',
             '2026-12-04T10:00:00Z', null),
    sleep(4, '2026-12-04T13:00:00Z',
             '2026-12-04T14:00:00Z', 'NAP'),
    sleep(5, '2026-12-04T13:00:00Z',
             '2026-12-04T14:00:00Z', 'NAP'),
  ]);

  assert.equal(day.nightMinutes, 480);
  assert.equal(day.napMinutes, 120);
  assert.equal(day.unspecifiedMinutes, 60);

  assert.equal(
    day.nightMinutes +
    day.napMinutes +
    day.unspecifiedMinutes,
    660
  );

  assert.equal(
    day.sessions.filter(s => s.type === 'NAP').length,
    2
  );
});

test('Overlapping sessions across reporting boundaries are merged', () => {
  const result = buildWellnessSummary([], [
    sleep(1, '2026-11-29T20:00:00Z',
             '2026-11-29T23:30:00Z'),
    sleep(2, '2026-11-29T23:00:00Z',
             '2026-11-30T06:00:00Z'),
  ], NOW);

  assert.equal(result.sleep.dailySessions.length, 1);
  assert.equal(result.sleep.latest.date, '2026-11-30');
  assert.equal(result.sleep.latest.nightMinutes, 600);
  assert.equal(result.sleep.weeklySummary.average, 600);
  assert.equal(result.sleep.baselineSummary.average, null);
  assert.equal(result.sleep.weeklySummary.recordedDays, 1);
});

test('Missing measurements remain null rather than zero', () => {
  const result = buildWellnessSummary([], [], NOW);

  for (const summary of [result.steps, result.sleep]) {
    assert.equal(summary.latest, null);
    assert.equal(summary.weeklySummary.average, null);
    assert.equal(summary.weeklySummary.recordedDays, 0);
    assert.equal(summary.weeklySummary.missingDays, 7);
    assert.equal(summary.baselineSummary.average, null);
    assert.equal(summary.baselineChangePercent, null);
    assert.equal(summary.weekly.length, 7);
    assert.equal(summary.monthly.length, 30);

    assert.ok(
      summary.monthly.every(day => day.value === null)
    );
  }
});

test('Zero baseline does not produce an invalid percentage', () => {
  const result = buildWellnessSummary([
    step(1, '2026-11-20', 0, 'COMPLETE'),
    step(2, '2026-12-04', 7500, 'COMPLETE'),
  ], [], NOW);

  assert.equal(result.steps.baselineSummary.average, 0);
  assert.equal(result.steps.baselineChangePercent, null);
});
