import { useEffect, useState } from 'react';

import {
  ResponsiveContainer,
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
} from 'recharts';

import { ChevronDown, ChevronUp, X } from 'lucide-react';

import {
  loadWellnessReadings,
} from '../shared/patientApi.js';

import {
  getWellnessWindow,
  buildWellnessSummary,
} from '../shared/wellnessUtils.js';

import './patient.css';

function formatDate(value) {
  return new Date(`${value}T00:00:00Z`)
    .toLocaleDateString(undefined, {
      month: 'short',
      day: 'numeric',
      timeZone: 'UTC',
    });
}

function formatSteps(value) {
  return value == null
    ? 'Not recorded'
    : Number(value).toLocaleString();
}

function formatSleep(value) {
  if (value == null) return 'Not recorded';

  const hours = Math.floor(value / 60);
  const minutes = value % 60;

  return `${hours} hr ${minutes} min`;
}

function formatTime(value) {
  return new Date(value).toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
    timeZone: 'UTC',
  });
}

function SummaryCard({
  type,
  summary,
  expanded,
  onToggle,
}) {
  const sleep = type === 'Sleep';
  const latest = summary.latest;

  const value = sleep
    ? formatSleep(latest?.nightMinutes)
    : formatSteps(latest?.steps);

  return (
    <button
      type="button"
      id={`wellness-${type.toLowerCase()}-card`}
      className={`pd-card wellness-summary-card ${
        expanded ? 'wellness-selected' : ''
      }`}
      aria-expanded={expanded}
      aria-controls="wellness-details"
      onClick={onToggle}
    >
      <span className="wellness-card-heading">
        <span>{type}</span>

        {expanded
          ? <ChevronUp size={20} aria-hidden="true" />
          : <ChevronDown size={20} aria-hidden="true" />}
      </span>

      <strong className="pd-stat">
        {value}
      </strong>

      <span className="wellness-card-description">
        {sleep
          ? 'Last overnight session'
          : 'Latest daily total'}
      </span>

      {latest && (
        <span className="wellness-muted">
          {formatDate(latest.date)}

          {!sleep && (
            <>
              {' · '}
              {latest.completeness === 'COMPLETE'
                ? 'Complete day'
                : 'Partial day'}
            </>
          )}
        </span>
      )}

      <span className="wellness-muted">
        {sleep
          ? '7-day and monthly summaries'
          : 'Missing days appear as Not recorded.'}
      </span>

      <span className="wellness-card-action">
        {expanded ? 'Hide details' : 'View details'}
      </span>
    </button>
  );
}

function BaselineSummary({ summary, sleep = false }) {
  const baseline = summary.baselineSummary;
  const change = summary.baselineChangePercent;
  const formatter = sleep ? formatSleep : formatSteps;

  return (
    <div className="wellness-baseline">
      <h3>Personal baseline</h3>

      <strong className="wellness-average">
        {baseline.average === null
          ? 'Insufficient recorded data'
          : `${formatter(baseline.average)}${
              sleep ? '' : ' steps/day'
            }`}
      </strong>

      <p className="wellness-muted">
        Previous 30 days, excluding the current
        7-day period.
      </p>

      <p className="wellness-muted">
        {baseline.recordedDays} of {baseline.totalDays}
        {' '}days included.
      </p>

      {change !== null && (
        <p>
          {change === 0
            ? 'No change from your personal baseline.'
            : `${Math.abs(change)}% ${
                change > 0 ? 'above' : 'below'
              } your personal baseline.`}
        </p>
      )}
    </div>
  );
}

function TrendChart({ series, sleep = false }) {
  const formatter = sleep ? formatSleep : formatSteps;

  if (!series.some(day => day.value !== null)) {
    return (
      <div className="wellness-empty">
        No recorded measurements for this period.
      </div>
    );
  }

  return (
    <div className="pd-chart">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart
          data={series}
          margin={{
            top: 12,
            right: 30,
            left: 0,
            bottom: 8,
          }}
        >
          <CartesianGrid
            vertical={false}
            stroke="#e0e7e6"
          />

          <XAxis
            dataKey="date"
            tickFormatter={formatDate}
            tick={{ fontSize: 12 }}
            minTickGap={25}
          />

          <YAxis
            domain={[0, 'auto']}
            width={55}
            tick={{ fontSize: 12 }}
            tickFormatter={value =>
              sleep
                ? `${Number((value / 60).toFixed(1))}h`
                : value.toLocaleString()
            }
          />

          <Tooltip
            labelFormatter={formatDate}
            formatter={(value, name, item) => [
              `${formatter(value)}${
                item.payload.status === 'PARTIAL'
                  ? ' (Partial)'
                  : ''
              }`,
              sleep ? 'Nightly sleep' : 'Steps',
            ]}
          />

          <Line
            type="linear"
            dataKey="value"
            stroke="#087e78"
            strokeWidth={2.5}
            connectNulls={false}
            isAnimationActive={false}
            dot={({ cx, cy, payload }) =>
              Number.isFinite(cx) &&
              Number.isFinite(cy) ? (
                <circle
                  key={payload.date}
                  cx={cx}
                  cy={cy}
                  r={3.5}
                  stroke="#087e78"
                  strokeWidth={2}
                  fill={
                    payload.status === 'PARTIAL'
                      ? '#ffffff'
                      : '#087e78'
                  }
                />
              ) : null
            }
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

function WeeklyAverage({ summary, sleep = false }) {
  const formatter = sleep ? formatSleep : formatSteps;
  const weekly = summary.weeklySummary;

  return (
    <div className="wellness-weekly-average">
      <h3>7-day average</h3>

      <strong className="wellness-average">
        {formatter(weekly.average)}

        {!sleep && weekly.average !== null
          ? ' steps/day'
          : ''}
      </strong>

      <p className="wellness-muted">
        Average based on {weekly.recordedDays} of 7
        {' '}{sleep ? 'recorded nights' : 'complete days'}.
      </p>
    </div>
  );
}

function WeeklySummary({ summary, sleep = false }) {
  const formatter = sleep ? formatSleep : formatSteps;

  return (
    <div className="wellness-section">
      <h3>7-day summary</h3>

      <div className="wellness-week">
        {summary.weekly.map(day => (
          <div className="wellness-day" key={day.date}>
            <span>{formatDate(day.date)}</span>

            <span>
              {formatter(day.value)}

              {day.status === 'PARTIAL' && (
                <small className="wellness-partial">
                  {' '}(Partial)
                </small>
              )}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

function SleepSessions({ summary, window }) {
  const recentSessions = summary.dailySessions
    .filter(day => day.date >= window.weeklyFrom)
    .slice()
    .reverse();

  return (
    <div className="wellness-section">
      <h3>Recent sleep sessions</h3>

      {recentSessions.length === 0 ? (
        <p>
          No sleep sessions recorded in the last 7 days.
        </p>
      ) : (
        <div className="wellness-sessions">
          {recentSessions.map(day => (
            <details key={day.date}>
              <summary>
                {formatDate(day.date)}
                {' · '}
                {day.sessions.length}
                {' '}
                {day.sessions.length === 1
                  ? 'session'
                  : 'sessions'}
              </summary>

              {day.sessions.map(session => (
                <div
                  className="wellness-session"
                  key={`${session.type}-${session.start}`}
                >
                  <strong>
                    {session.type === 'NIGHT'
                      ? 'Overnight sleep'
                      : session.type === 'NAP'
                        ? 'Nap'
                        : 'Unspecified session'}
                  </strong>

                  <p>
                    {formatSleep(session.durationMinutes)}
                  </p>

                  <p className="wellness-muted">
                    {formatTime(session.start)}
                    {' – '}
                    {formatTime(session.end)} UTC
                  </p>
                </div>
              ))}
            </details>
          ))}
        </div>
      )}

      <p className="wellness-muted">
        Overlapping sessions are consolidated
        to avoid double counting.
      </p>
    </div>
  );
}

function WellnessDetails({
  type,
  summary,
  window,
  onClose,
}) {
  const sleep = type === 'Sleep';

  return (
    <section
      id="wellness-details"
      className="pd-card wellness-details"
      aria-labelledby="wellness-details-title"
    >
      <header className="wellness-details-heading">
        <h2 id="wellness-details-title">
          {type} details
        </h2>

        <button
          type="button"
          className="wellness-close"
          aria-label={`Close ${type.toLowerCase()} details`}
          onClick={onClose}
        >
          <X size={20} aria-hidden="true" />
        </button>
      </header>

      <div className="wellness-detail-summary">
        <WeeklyAverage
          summary={summary}
          sleep={sleep}
        />

        <BaselineSummary
          summary={summary}
          sleep={sleep}
        />
      </div>

      <div className="wellness-section">
        <h3>Monthly trend</h3>

        <TrendChart
          series={summary.monthly}
          sleep={sleep}
        />

        <p className="wellness-muted">
          {sleep
            ? 'Last 30 calendar days. Naps are excluded from nightly averages.'
            : 'Last 30 calendar days. Hollow markers indicate partial records.'}
        </p>
      </div>

      <WeeklySummary
        summary={summary}
        sleep={sleep}
      />

      {sleep && (
        <SleepSessions
          summary={summary}
          window={window}
        />
      )}
    </section>
  );
}

export default function Wellness({ token }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);
  const [expanded, setExpanded] = useState(null);

  useEffect(() => {
    const controller = new AbortController();
    const now = new Date();
    const window = getWellnessWindow(now);

    setData(null);
    setError('');
    setExpanded(null);

    Promise.all([
      loadWellnessReadings(
        token,
        8,
        window.measurementFrom,
        window.measurementTo,
        controller.signal
      ),
      loadWellnessReadings(
        token,
        9,
        window.measurementFrom,
        window.measurementTo,
        controller.signal
      ),
    ])
      .then(([steps, sleep]) => {
        if (!controller.signal.aborted) {
          setData(
            buildWellnessSummary(steps, sleep, now)
          );
        }
      })
      .catch(error => {
        if (!controller.signal.aborted) {
          setError(error.message);
          controller.abort();
        }
      });

    return () => controller.abort();
  }, [token, attempt]);

  function toggleDetails(type) {
    setExpanded(current =>
      current === type ? null : type
    );
  }

  function closeDetails() {
    const card = document.getElementById(
      `wellness-${expanded.toLowerCase()}-card`
    );

    setExpanded(null);
    card?.focus();
  }

  return (
    <main className="pd-content wellness-page">
      <header className="pd-page-heading">
        <h1>Wellness</h1>
        <p>Steps and sleep are for information only.</p>
      </header>

      {error ? (
        <div className="pd-card" role="alert">
          <p>{error}</p>

          <button
            type="button"
            onClick={() => setAttempt(value => value + 1)}
          >
            Retry
          </button>
        </div>
      ) : !data ? (
        <p role="status">Loading wellness data…</p>
      ) : (
        <>
          <section
            className="pd-two wellness-grid"
            aria-label="Wellness summaries"
          >
            <SummaryCard
              type="Steps"
              summary={data.steps}
              expanded={expanded === 'Steps'}
              onToggle={() => toggleDetails('Steps')}
            />

            <SummaryCard
              type="Sleep"
              summary={data.sleep}
              expanded={expanded === 'Sleep'}
              onToggle={() => toggleDetails('Sleep')}
            />
          </section>

          <div id="wellness-details-container">
            {expanded && (
              <WellnessDetails
                key={expanded}
                type={expanded}
                summary={
                  expanded === 'Steps'
                    ? data.steps
                    : data.sleep
                }
                window={data.window}
                onClose={closeDetails}
              />
            )}
          </div>

          {expanded && (
            <p className="wellness-muted">
              Reporting dates and sleep session times
              use UTC. Wellness measurements do not
              generate clinical alerts.
            </p>
          )}
        </>
      )}
    </main>
  );
}
