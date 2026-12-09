
import React, { useEffect, useState } from 'react';
import { patientApi } from '../shared/patientApi';
import './patient.css';

import { DAY_MS, getNextOccurrence, utcMidnight } from '../shared/monitoringSchedule.js';
import { readableLabel, referenceLabel } from '../shared/clinicalPresentation.js';
import { PlanStatusBadge } from '../shared/StatusBadge.jsx';

const planDateFormatter = new Intl.DateTimeFormat(undefined, {
  month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC',
});

function formatPlanDate(value, fallback) {
  return value ? planDateFormatter.format(new Date(`${value}T00:00:00Z`)) : fallback;
}

function PlanField({ label, children }) {
  return <div className="pd-detail"><dt>{label}</dt><dd>{children}</dd></div>;
}

const WEEKDAYS = [
  'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun',
];

// Format a database time using the UTC convention.

function formatTime(value) {
  if (!value) return '—';

  const date = new Date(`2000-01-01T${value}Z`);

  if (Number.isNaN(date.getTime())) return '—';

  return `${date.toLocaleTimeString('en-US', {
    hour: 'numeric',
    minute: '2-digit',
    timeZone: 'UTC',
  })} UTC`;
}

// Group schedules with compatible scheduling rules.

function groupSchedules(schedules) {
  const groups = new Map();

  for (const schedule of schedules) {
    const days = [...(schedule.days_of_week || [])]
      .map(Number)
      .sort((a, b) => a - b);

    const key = [
      schedule.vital_type_id,
      schedule.frequency_type,
      days.join(','),
      schedule.interval_minutes ?? '',
      schedule.expected_source,
      schedule.device_id ?? '',
    ].join('|');

    if (!groups.has(key)) {
      groups.set(key, {
        key,
        vitalTypeId: schedule.vital_type_id,
        vitalName: schedule.vital_name,
        frequencyType: schedule.frequency_type,
        intervalMinutes: schedule.interval_minutes,
        expectedSource: schedule.expected_source,
        daysOfWeek: days,
        schedules: [],
      });
    }

    groups.get(key).schedules.push(schedule);
  }

  return Array.from(groups.values()).sort(
    (a, b) => a.vitalTypeId - b.vitalTypeId
  );
}

// Convert schedule frequency into patient-friendly text.

function formatFrequency(group) {
  const count = group.schedules.length;

  switch (group.frequencyType) {
    case 'DAILY':
      if (count === 1) return 'Once daily';
      if (count === 2) return 'Twice daily';
      if (count === 3) return 'Three times daily';

      return `${count} times daily`;

    case 'SPECIFIC_DAYS': {
      const days = group.daysOfWeek
        .map((day) => WEEKDAYS[day - 1])
        .filter(Boolean)
        .join(', ');

      if (count === 1) {
        return days || 'Specific days';
      }

      return `${count} times on ${days}`;
    }

    case 'INTERVAL': {
      const minutes = Number(group.intervalMinutes);

      if (!Number.isFinite(minutes) || minutes <= 0) {
        return 'Interval monitoring';
      }

      if (minutes === 60) return 'Every hour';

      if (minutes % 60 === 0) {
        return `Every ${minutes / 60} hours`;
      }

      return `Every ${minutes} minutes`;
    }

    default:
      return '—';
  }
}

// Return the UTC midnight timestamp for a calendar date.

// Format the upcoming occurrence in UTC.

function formatNextDate(date, now) {
  const difference =
    (utcMidnight(date) - utcMidnight(now)) / DAY_MS;

  const time = formatTime(date.toISOString().slice(11, 19));

  if (difference === 0) {
    return `Today, ${time}`;
  }

  if (difference === 1) {
    return `Tomorrow, ${time}`;
  }

  const day = date.toLocaleDateString('en-US', {
    weekday: 'short',
    month: 'short',
    day: 'numeric',
    timeZone: 'UTC',
  });

  return `${day}, ${time}`;
}

// Determine the next check for a grouped schedule.

function formatNextCheck(group, plan, now) {
  const today = utcMidnight(now);

  const planEndExclusive = plan.end_date
    ? Date.parse(`${plan.end_date}T00:00:00Z`) + DAY_MS
    : null;

  if (
    planEndExclusive !== null &&
    today >= planEndExclusive
  ) {
    return 'Plan ended';
  }

  const upcoming = group.schedules
    .map((schedule) =>
      getNextOccurrence(schedule, plan, now)
    )
    .filter(Boolean)
    .sort((a, b) => a.getTime() - b.getTime());

  if (!upcoming.length) {
    return 'No upcoming check';
  }

  return formatNextDate(upcoming[0], now);
}

export default function MonitoringSchedule({ token }) {
  const [plan, setPlan] = useState(null);
  const [schedules, setSchedules] = useState([]);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [noPlan, setNoPlan] = useState(false);
  const [retry, setRetry] = useState(0);

  const [now, setNow] = useState(() => new Date());

  // Refresh upcoming measurement times every minute.

  useEffect(() => {
    const timer = setInterval(() => {
      setNow(new Date());
    }, 60000);

    return () => clearInterval(timer);
  }, []);

  // Retrieve the authenticated patient's monitoring plan.

  useEffect(() => {
    let active = true;

    setPlan(null);
    setSchedules([]);
    setError('');
    setNoPlan(false);
    setLoading(true);

    async function loadMonitoringPlan() {
      try {
        const planData =
          await patientApi.monitoringPlan(token);

        if (!active) return;

        const scheduleData =
          await patientApi.monitoringSchedules(token);

        if (!active) return;

        setPlan(planData);

        setSchedules(
          scheduleData.filter(
            (schedule) =>
              schedule.plan_id === planData.plan_id &&
              schedule.schedule_status === 'ACTIVE'
          )
        );

        setNow(new Date());
      } catch (err) {
        if (!active) return;

        const message =
          err.message || 'Unable to load monitoring plan.';

        if (/no active monitoring plan found/i.test(message)) {
          setNoPlan(true);
        } else {
          setError(message);
        }
      } finally {
        if (active) {
          setLoading(false);
        }
      }
    }

    loadMonitoringPlan();

    return () => {
      active = false;
    };
  }, [token, retry]);

  const groups = groupSchedules(schedules);
  const planStatus = plan?.effective_status ?? plan?.status;

  return (
    <main className="vp-page vp-monitoring-page">

      <header className="vp-heading">
        <p className="vp-eyebrow">VitaNex</p>

        <h1>My monitoring plan</h1>

        <p className="vp-sub">
          Your current measurement schedule.
        </p>
      </header>

      {!loading && !error && plan && (
        <section className="vp-panel vp-plan-overview" aria-labelledby="current-plan-heading">
          <h2 id="current-plan-heading">{plan.plan_name}</h2>
          <dl className="pd-detail-grid">
            <PlanField label="Status"><PlanStatusBadge status={planStatus}>{readableLabel(planStatus)}</PlanStatusBadge></PlanField>
            <PlanField label="Assigned clinician">{referenceLabel(plan.assigned_clinician_id, plan.assigned_clinician_name, 'Unavailable')}</PlanField>
            <PlanField label="Start date">{formatPlanDate(plan.start_date, 'Unavailable')}</PlanField>
            <PlanField label="End date">{formatPlanDate(plan.end_date, 'No end date')}</PlanField>
            <PlanField label="Scheduled measurement types">{new Set(schedules.map(schedule => schedule.vital_type_id)).size}</PlanField>
          </dl>
        </section>
      )}

      <section className="vp-panel">

        <h2>Measurement schedule</h2>

        {loading && (
          <p role="status">
            Loading your monitoring plan...
          </p>
        )}

        {!loading && error && (
          <div className="vp-error" role="alert">
            <p>{error}</p>

            <button
              type="button"
              className="vp-btn vp-btn-secondary"
              onClick={() =>
                setRetry((value) => value + 1)
              }
            >
              Retry
            </button>
          </div>
        )}

        {!loading && noPlan && (
          <p className="vp-note">
            You do not currently have an active
            monitoring plan.
          </p>
        )}

        {!loading &&
          !error &&
          !noPlan &&
          plan &&
          groups.length === 0 && (
            <p className="vp-note">
              No active measurement schedules have
              been assigned to your monitoring plan.
            </p>
          )}

        {!loading &&
          !error &&
          plan &&
          groups.length > 0 && (
            <>
              <div className="vp-table-wrap">

                <table className="vp-table vp-monitoring-table">

                  <thead>
                    <tr>
                      <th scope="col">Measurement</th>
                      <th scope="col">Schedule (UTC)</th>
                      <th scope="col">Next check (UTC)</th>
                    </tr>
                  </thead>

                  <tbody>
                    {groups.map((group) => {
                      const scheduledTimes = [
                        ...new Set(
                          group.schedules
                            .map((schedule) =>
                              schedule.scheduled_time
                            )
                            .filter(Boolean)
                        ),
                      ].sort();

                      return (
                        <tr key={group.key}>

                          <td>
                            {group.vitalName}
                            {group.schedules[0].device_id != null && (
                              <div className="vp-sub">{referenceLabel(group.schedules[0].device_id, group.schedules[0].device_name)}</div>
                            )}
                          </td>

                          <td>
                            {formatFrequency(group)}

                            {scheduledTimes.length > 0 && (
                              <div className="vp-sub">
                                {scheduledTimes
                                  .map(formatTime)
                                  .join(', ')}
                              </div>
                            )}
                          </td>

                          <td>
                            {formatNextCheck(
                              group,
                              plan,
                              now
                            )}
                          </td>

                        </tr>
                      );
                    })}
                  </tbody>

                </table>

              </div>

              <p className="vp-sub">
                Next checks are calculated from your plan in UTC.
              </p>
            </>
          )}

        <div className="vp-note vp-monitoring-note">
          Your monitoring schedule is assigned by
          your clinician.
        </div>

      </section>
    </main>
  );
}
