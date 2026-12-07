const DAY_MS = 24 * 60 * 60 * 1000;

export function utcDateKey(value = new Date()) {
  return new Date(value).toISOString().slice(0, 10);
}

export function shiftDate(dateKey, days) {
  const date = new Date(`${dateKey}T00:00:00Z`);
  return utcDateKey(date.getTime() + days * DAY_MS);
}

export function getWellnessWindow(now = new Date()) {
  const today = utcDateKey(now);

  return {
    today,
    measurementFrom: shiftDate(today, -36),
    measurementTo: shiftDate(today, 1),
    weeklyFrom: shiftDate(today, -6),
    monthlyFrom: shiftDate(today, -29),
    baselineFrom: shiftDate(today, -36),
    baselineTo: shiftDate(today, -6),
  };
}

function isNewer(candidate, existing) {
  const difference =
    new Date(candidate.recorded_at).getTime() -
    new Date(existing.recorded_at).getTime();

  return (
    difference > 0 ||
    (difference === 0 &&
      Number(candidate.reading_id) >
        Number(existing.reading_id))
  );
}

export function aggregateDailySteps(readings) {
  const daily = new Map();

  for (const reading of readings) {
    if (
      reading.vital_type_id !== 8 ||
      reading.quality_status !== 'VALID' ||
      !reading.activity_date ||
      !Number.isInteger(reading.total_steps) ||
      reading.total_steps < 0 ||
      !['COMPLETE', 'PARTIAL'].includes(
        reading.completeness_status
      )
    ) {
      continue;
    }

    const date = reading.activity_date;
    const existing = daily.get(date);

    if (!existing) {
      daily.set(date, reading);
      continue;
    }

    const candidateComplete =
      reading.completeness_status === 'COMPLETE';

    const existingComplete =
      existing.completeness_status === 'COMPLETE';

    if (
      (candidateComplete && !existingComplete) ||
      (candidateComplete === existingComplete &&
        isNewer(reading, existing))
    ) {
      daily.set(date, reading);
    }
  }

  return Array.from(daily.values())
    .map(reading => ({
      date: reading.activity_date,
      steps: reading.total_steps,
      completeness: reading.completeness_status,
      activityType: reading.activity_type,
      readingId: reading.reading_id,
    }))
    .sort((a, b) => a.date.localeCompare(b.date));
}

function mergeSleepIntervals(intervals) {
  const sorted = [...intervals].sort(
    (a, b) => a.start - b.start || a.end - b.end
  );

  const merged = [];

  for (const interval of sorted) {
    const previous = merged[merged.length - 1];

    if (previous && interval.start <= previous.end) {
      previous.end = Math.max(previous.end, interval.end);
    } else {
      merged.push({ ...interval });
    }
  }

  return merged;
}

function subtractSleepIntervals(intervals, exclusions) {
  let remaining = mergeSleepIntervals(intervals);

  for (const exclusion of mergeSleepIntervals(exclusions)) {
    remaining = remaining.flatMap(interval => {
      if (
        exclusion.end <= interval.start ||
        exclusion.start >= interval.end
      ) {
        return [interval];
      }

      const fragments = [];

      if (interval.start < exclusion.start) {
        fragments.push({
          start: interval.start,
          end: exclusion.start,
        });
      }

      if (interval.end > exclusion.end) {
        fragments.push({
          start: exclusion.end,
          end: interval.end,
        });
      }

      return fragments;
    });
  }

  return remaining;
}

export function aggregateDailySleep(readings) {
  const sessions = {
    NIGHT: [],
    NAP: [],
    UNSPECIFIED: [],
  };

  for (const reading of readings) {
    if (
      reading.vital_type_id !== 9 ||
      reading.quality_status !== 'VALID' ||
      !reading.sleep_start ||
      !reading.sleep_end
    ) {
      continue;
    }

    const start = new Date(reading.sleep_start).getTime();
    const end = new Date(reading.sleep_end).getTime();

    if (
      !Number.isFinite(start) ||
      !Number.isFinite(end) ||
      end <= start
    ) {
      continue;
    }

    const type = ['NIGHT', 'NAP'].includes(
      reading.session_type
    )
      ? reading.session_type
      : 'UNSPECIFIED';

    sessions[type].push({ start, end });
  }

  sessions.NIGHT = mergeSleepIntervals(sessions.NIGHT);

  sessions.NAP = subtractSleepIntervals(
    sessions.NAP,
    sessions.NIGHT
  );

  sessions.UNSPECIFIED = subtractSleepIntervals(
    sessions.UNSPECIFIED,
    [...sessions.NIGHT, ...sessions.NAP]
  );

  const daily = new Map();

  for (const [type, intervals] of Object.entries(sessions)) {
    const merged = mergeSleepIntervals(intervals);

    for (const interval of merged) {
      const date = utcDateKey(interval.end);

      if (!daily.has(date)) {
        daily.set(date, {
          date,
          nightMinutes: null,
          napMinutes: null,
          unspecifiedMinutes: null,
          sessions: [],
        });
      }

      const day = daily.get(date);
      const duration =
        (interval.end - interval.start) / 60000;

      const field =
        type === 'NIGHT'
          ? 'nightMinutes'
          : type === 'NAP'
            ? 'napMinutes'
            : 'unspecifiedMinutes';

      day[field] = (day[field] ?? 0) + duration;

      day.sessions.push({
        type,
        start: new Date(interval.start).toISOString(),
        end: new Date(interval.end).toISOString(),
        durationMinutes: Math.round(duration),
      });
    }
  }

  return Array.from(daily.values())
    .map(day => ({
      ...day,
      nightMinutes:
        day.nightMinutes === null
          ? null
          : Math.round(day.nightMinutes),
      napMinutes:
        day.napMinutes === null
          ? null
          : Math.round(day.napMinutes),
      unspecifiedMinutes:
        day.unspecifiedMinutes === null
          ? null
          : Math.round(day.unspecifiedMinutes),
      sessions: day.sessions.sort(
        (a, b) => new Date(a.start) - new Date(b.start)
      ),
    }))
    .sort((a, b) => a.date.localeCompare(b.date));
}

function buildDailySeries(daily, from, to, valueField) {
  const byDate = new Map(
    daily.map(day => [day.date, day])
  );

  const series = [];

  for (
    let date = from;
    date < to;
    date = shiftDate(date, 1)
  ) {
    const day = byDate.get(date);

    series.push({
      date,
      value: day?.[valueField] ?? null,
      completeness: day?.completeness ?? null,
      status: day?.[valueField] == null
        ? 'MISSING'
        : day.completeness === 'PARTIAL'
          ? 'PARTIAL'
          : 'RECORDED',
    });
  }

  return series;
}

function summarizeSeries(series, completeOnly = false) {
  const recorded = series.filter(
    day =>
      day.value !== null &&
      (!completeOnly || day.completeness === 'COMPLETE')
  );

  return {
    average: recorded.length
      ? Math.round(
          recorded.reduce(
            (sum, day) => sum + day.value, 0
          ) / recorded.length
        )
      : null,
    recordedDays: recorded.length,
    totalDays: series.length,
    missingDays: series.filter(
      day => day.status === 'MISSING'
    ).length,
    partialDays: series.filter(
      day => day.status === 'PARTIAL'
    ).length,
  };
}

function compareWithBaseline(current, baseline) {
  if (
    current === null ||
    baseline === null ||
    baseline === 0
  ) {
    return null;
  }

  return Math.round(
    ((current - baseline) / baseline) * 100
  );
}

export function buildWellnessSummary(
  stepReadings,
  sleepReadings,
  now = new Date()
) {
  const window = getWellnessWindow(now);

  const steps = aggregateDailySteps(stepReadings)
    .filter(day => day.date <= window.today);

  const sleep = aggregateDailySleep(sleepReadings)
    .filter(day => day.date <= window.today);

  function summarize(daily, field, completeOnly) {
    const weekly = buildDailySeries(
      daily,
      window.weeklyFrom,
      window.measurementTo,
      field
    );

    const monthly = buildDailySeries(
      daily,
      window.monthlyFrom,
      window.measurementTo,
      field
    );

    const baseline = buildDailySeries(
      daily,
      window.baselineFrom,
      window.baselineTo,
      field
    );

    const weeklySummary = summarizeSeries(
      weekly, completeOnly
    );

    const baselineSummary = summarizeSeries(
      baseline, completeOnly
    );

    return {
      latest: [...daily].reverse().find(
        day => day[field] !== null
      ) ?? null,
      weekly,
      monthly,
      weeklySummary,
      baselineSummary,
      baselineChangePercent: compareWithBaseline(
        weeklySummary.average,
        baselineSummary.average
      ),
    };
  }

  return {
    window,
    steps: summarize(steps, 'steps', true),
    sleep: {
      ...summarize(sleep, 'nightMinutes', false),
      dailySessions: sleep,
    },
  };
}
