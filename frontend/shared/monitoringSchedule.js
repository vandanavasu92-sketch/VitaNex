export const DAY_MS = 86_400_000;

export function utcMidnight(date) {
  return Date.UTC(date.getUTCFullYear(), date.getUTCMonth(), date.getUTCDate());
}

// Apply the same UTC plan dates, activation time and interval anchor as occurrence generation.
export function getNextOccurrence(schedule, plan, now) {
  const planStart = plan.start_date ? Date.parse(`${plan.start_date}T00:00:00Z`) : utcMidnight(now);
  const planEnd = plan.end_date ? Date.parse(`${plan.end_date}T00:00:00Z`) + DAY_MS : Infinity;
  const start = Math.max(now.getTime(), planStart, schedule.effective_from ? Date.parse(schedule.effective_from) : planStart);
  if (!(start < planEnd)) return null;

  if (schedule.frequency_type === 'INTERVAL') {
    const interval = Number(schedule.interval_minutes) * 60_000;
    if (!Number.isFinite(interval) || interval <= 0) return null;
    const due = planStart + Math.ceil((start - planStart) / interval) * interval;
    return due < planEnd ? new Date(due) : null;
  }

  if (!schedule.scheduled_time || !['DAILY', 'SPECIFIC_DAYS'].includes(schedule.frequency_type)) return null;

  const dayStart = utcMidnight(new Date(start));
  for (let offset = 0; offset <= 7; offset += 1) {
    const day = new Date(dayStart + offset * DAY_MS);
    if (day.getTime() >= planEnd) break;

    if (schedule.frequency_type === 'SPECIFIC_DAYS' &&
        !(schedule.days_of_week ?? []).map(Number).includes(day.getUTCDay() || 7)) continue;

    const due = Date.parse(`${day.toISOString().slice(0, 10)}T${schedule.scheduled_time}Z`);
    if (due >= start && due < planEnd) return new Date(due);
  }
  return null;
}

export function nextSchedulePreview(schedules, plan, now) {
  if (plan?.effective_status !== 'ACTIVE') return null;
  let next = null;
  for (const schedule of schedules ?? []) {
    const due = getNextOccurrence(schedule, plan, now);
    if (due && (!next || due < next.due_at)) next = { ...schedule, due_at: due };
  }
  return next;
}
