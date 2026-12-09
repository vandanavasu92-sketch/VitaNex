
import React, { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';

import {
  Users,
  ClipboardList,
  BellRing,
  CalendarClock,
  CalendarDays,
  Clock,
  Bell,
  RefreshCw,
  ChevronRight,
  Activity,
  AlertCircle,
} from 'lucide-react';

import {
  ResponsiveContainer,
  LineChart,
  Line,
  CartesianGrid,
  XAxis,
  YAxis,
  Tooltip,
  Legend,
  ReferenceLine,
} from 'recharts';

import { clinicalApi } from '../shared/clinicalApi';

const trendWindows = { '24h': '24 hours', '7d': '7 days', '30d': '30 days' };

const numberFormat = new Intl.NumberFormat();

function formatNumber(value) {
  return value == null
    ? '—'
    : numberFormat.format(value);
}

function formatDate(value) {
  if (!value) return '—';

  const date = new Date(value);

  if (Number.isNaN(date.getTime())) return '—';

  return date.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    timeZone: 'UTC',
  }) + ' UTC';
}

function formatLabel(value) {
  if (!value) return '—';

  return value
    .toLowerCase()
    .replaceAll('_', ' ')
    .replace(/\b\w/g, char => char.toUpperCase());
}

function numericValue(value) {
  if (value == null || value === '') return null;

  const result = Number(value);

  return Number.isFinite(result) ? result : null;
}

function SummaryCard({
  label,
  value,
  icon: Icon,
  tone = 'default',
  description,
  to,
}) {
  return (
    <Link
      to={to}
      className={`cp-card cp-stat-card cp-stat-${tone}`}
    >
      <div className="cp-stat-label">
        <Icon size={20} />
        <span>{label}</span>
      </div>

      <strong className="cp-stat-value">
        {formatNumber(value)}
      </strong>

      <div className="cp-stat-description">
        <span>{description}</span>
        <ChevronRight size={16} />
      </div>
    </Link>
  );
}

function PriorityAttention({ alerts = [] }) {
  return (
    <section className="cp-card">
      <div className="cp-card-heading">
        <div>
          <h2>Priority attention</h2>
          <p>Unresolved alerts requiring clinical attention.</p>
        </div>

        <Link
          to="/clinician/alerts"
          className="cp-text-link"
        >
          View alerts
          <ChevronRight size={16} />
        </Link>
      </div>

      {alerts.length === 0 ? (
        <div className="cp-empty">
          No priority alerts available.
        </div>
      ) : (
        <div className="cp-priority-list">
          {alerts.slice(0, 2).map(alert => (
            <article
              className="cp-priority-row"
              key={alert.alert_id}
            >
              <div className="cp-priority-main">
                <div className="cp-priority-top">
                  <span
                    className={`cp-severity cp-severity-${alert.severity.toLowerCase()}`}
                  >
                    {alert.severity}
                  </span>

                  <span className="cp-muted">
                    Alert #{alert.alert_id}
                  </span>
                </div>

                <h3>{alert.patient_name}</h3>

                <p>
                  {alert.vital_name}
                  {' · '}
                  {formatLabel(alert.status)}
                </p>

                <small>
                  {alert.observed_value != null
                    ? `Observed value: ${alert.observed_value} ${alert.canonical_unit}`
                    : 'Scalar evidence value unavailable'}
                </small>

                <small>
                  Triggered: {formatDate(alert.triggered_at)}
                </small>
              </div>

              <Link
                to={`/clinician/alerts/${alert.alert_id}`}
                className="cp-button cp-priority-button"
              >
                View Alert Details
                <ChevronRight size={15} />
              </Link>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}

function TodaysActions({ actions = {} }) {
  const items = [
    {
      label: 'Alerts awaiting acknowledgement',
      value: actions.alerts_awaiting_acknowledgement,
      icon: BellRing,
      to: '/clinician/alerts',
      tone: 'default',
    },
    {
      label: 'Follow-ups due today',
      value: actions.followups_due_today,
      icon: CalendarDays,
      to: '/clinician/follow-ups',
      tone: 'default',
    },
    {
      label: 'Overdue follow-ups',
      value: actions.overdue_followups,
      icon: Clock,
      to: '/clinician/follow-ups',
      tone: 'warning',
    },
    {
      label: 'Unread notifications',
      value: actions.unread_notifications,
      icon: Bell,
      to: '/clinician/notifications',
      tone: 'default',
    },
  ];

  return (
    <section className="cp-card">
      <div className="cp-card-heading">
        <div>
          <h2>Today's actions</h2>
          <p>Outstanding clinical activities.</p>
        </div>
      </div>

      <div className="cp-action-list">
        {items.map(item => {
          const Icon = item.icon;

          return (
            <Link
              key={item.label}
              to={item.to}
              className={`cp-action-row cp-action-${item.tone}`}
            >
              <div className="cp-action-icon">
                <Icon size={20} />
              </div>

              <span>{item.label}</span>

              <strong>
                {formatNumber(item.value)}
              </strong>

              <ChevronRight size={16} />
            </Link>
          );
        })}
      </div>
    </section>
  );
}

function MonitoringTrend({ trend, type, window }) {
  const isBP = type === 'blood_pressure';

  const title = isBP
    ? 'Blood pressure'
    : 'Oxygen saturation (SpO₂)';

  if (!trend?.readings.length) {
    return (
      <section className="cp-card cp-trend-card">
        <h2>{title}</h2>
        <div className="cp-empty">
          No valid readings in the last {trendWindows[window]}.
        </div>
        {trend?.last_reading_at && (
          <p className="cp-muted">
            Last available reading: {formatDate(trend.last_reading_at)}
          </p>
        )}
      </section>
    );
  }

  const readings = trend.readings.map(reading => ({
    ...reading,
    timestamp: new Date(reading.recorded_at).getTime(),
    numeric_value: numericValue(reading.numeric_value),
    systolic: numericValue(reading.systolic),
    diastolic: numericValue(reading.diastolic),
  })).filter(reading =>
    Number.isFinite(reading.timestamp)
  ).sort((a, b) => a.timestamp - b.timestamp);

  const latest = readings[readings.length - 1];

  const limits = (trend.thresholds || []).flatMap(threshold => {
    const component = isBP ? formatLabel(threshold.measured_component) : 'SpO₂';
    return [
      { suffix: 'low', value: numericValue(threshold.low_limit), color: '#b54708' },
      { suffix: 'high', value: numericValue(threshold.high_limit), color: '#b42318' },
    ].filter(limit => limit.value !== null).map(limit => ({
      ...limit,
      label: `${component} ${limit.suffix} limit`,
    }));
  });

  const chartValues = readings.flatMap(reading =>
    isBP
      ? [reading.systolic, reading.diastolic]
      : [reading.numeric_value]
  ).filter(value => value !== null);
  chartValues.push(...limits.map(limit => limit.value));

  const minimum = chartValues.length
    ? Math.min(...chartValues)
    : 0;

  const maximum = chartValues.length
    ? Math.max(...chartValues)
    : 100;

  const padding = Math.max(
    (maximum - minimum) * 0.1,
    2
  );

  const domain = isBP ? [
    Math.floor(minimum - padding),
    Math.ceil(maximum + padding),
  ] : [Math.max(0, Math.min(98, Math.floor(minimum - padding))), 100];

  const startTime = new Date(trend.from_at).getTime();
  const endTime = new Date(trend.to_at).getTime();

  return (
    <section className="cp-card cp-trend-card">

      <div className="cp-card-heading">
        <div>
          <h2>{title}</h2>
          <p>Last {trendWindows[window]}</p>
        </div>

        <Activity size={21} />
      </div>

      <div className="cp-trend-patient">
        <strong>{trend.patient_name}</strong>

      </div>

      <div className="cp-trend-value">
        {isBP
          ? `${latest?.systolic ?? '—'}/${latest?.diastolic ?? '—'}`
          : formatNumber(latest?.numeric_value)}

        <small>{trend.canonical_unit}</small>
      </div>

      <p className="cp-muted">
        Latest reading: {formatDate(latest?.recorded_at)}
      </p>

      <div className="cp-chart">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart
            data={readings}
            margin={{
              top: 15,
              right: 18,
              bottom: 8,
              left: 0,
            }}
          >
            <CartesianGrid
              stroke="#d8e2df"
              strokeDasharray="3 3"
            />

            <XAxis
              dataKey="timestamp"
              type="number"
              scale="time"
              domain={[startTime, endTime]}
              tickFormatter={value =>
                new Date(value).toLocaleString(undefined, {
                  month: 'short',
                  day: 'numeric',
                  hour: '2-digit',
                  minute: '2-digit',
                  timeZone: 'UTC',
                })
              }
              tick={{ fontSize: 11 }}
              minTickGap={35}
            />

            <YAxis
              domain={domain}
              allowDataOverflow={!isBP}
              tickFormatter={value => isBP ? value : `${value}%`}
              tick={{ fontSize: 11 }}
              width={42}
            />

            <Tooltip
              labelFormatter={value =>
                formatDate(Number(value))
              }
              formatter={(value, name) => [
                `${value} ${trend.canonical_unit}`,
                name,
              ]}
            />

            <Legend />

            {limits.map(limit => (
              <ReferenceLine
                key={limit.label}
                y={limit.value}
                stroke={limit.color}
                strokeDasharray="5 4"
                label={{
                  value: limit.label,
                  position: limit.suffix === 'low' ? 'insideBottomRight' : 'insideTopRight',
                  fontSize: 10,
                  fill: limit.color,
                }}
              />
            ))}

            {isBP ? (
              <>
                <Line
                  type="linear"
                  dataKey="systolic"
                  name="Systolic"
                  stroke="#087e78"
                  strokeWidth={2}
                  dot={{ r: 4 }}
                  connectNulls={false}
                  isAnimationActive={false}
                />

                <Line
                  type="linear"
                  dataKey="diastolic"
                  name="Diastolic"
                  stroke="#64748b"
                  strokeWidth={2}
                  dot={{ r: 4 }}
                  connectNulls={false}
                  isAnimationActive={false}
                />
              </>
            ) : (
              <Line
                type="linear"
                dataKey="numeric_value"
                name="SpO₂"
                stroke="#087e78"
                strokeWidth={2}
                dot={{ r: 5 }}
                connectNulls={false}
                isAnimationActive={false}
              />
            )}
          </LineChart>
        </ResponsiveContainer>
      </div>

      <div className="cp-trend-footer">
        {limits.length > 0 && <span>Configured limits: {limits.map(limit => `${limit.label}: ${limit.value} ${trend.canonical_unit}`).join(' · ')}</span>}
        <span>
          {formatDate(trend.from_at)}
          {' — '}
          {formatDate(trend.to_at)}
        </span>

        <span>
          {readings.length} valid reading
          {readings.length === 1 ? '' : 's'}
        </span>

        {readings.length === 1 && (
          <span>
            Insufficient readings to establish a trend.
          </span>
        )}

        {limits.length > 0 && <span>Current configured limits</span>}

        {trend.truncated && (
          <span>
            Display limited to the latest 200 readings.
          </span>
        )}
      </div>

    </section>
  );
}

function MonitoringAdherence({
  adherence,
  onApply,
  loading,
}) {
  const [fromDate, setFromDate] = useState('');
  const [toDate, setToDate] = useState('');
  const [dateError, setDateError] = useState('');

  useEffect(() => {
    setFromDate(adherence?.from_date || '');
    setToDate(adherence?.to_date || '');
  }, [adherence?.from_date, adherence?.to_date]);

  const percentage = numericValue(adherence?.percentage);

  function submit(event) {
    event.preventDefault();

    if (!fromDate || !toDate) {
      setDateError('Select both dates.');
      return;
    }

    if (fromDate > toDate) {
      setDateError('Start date must not exceed end date.');
      return;
    }

    setDateError('');

    onApply({
      adherence_from: fromDate,
      adherence_to: toDate,
    });
  }

  return (
    <section className="cp-card cp-adherence-card">

      <div className="cp-card-heading">
        <div>
          <h2>Monitoring adherence</h2>
          <p>
            Completed scheduled readings across assigned patients.
          </p>
        </div>
      </div>

      <form
        className="cp-date-filter"
        onSubmit={submit}
      >
        <label>
          From date
          <input
            type="date"
            value={fromDate}
            onChange={event =>
              setFromDate(event.target.value)
            }
            required
          />
        </label>

        <label>
          To date
          <input
            type="date"
            value={toDate}
            min={fromDate || undefined}
            onChange={event =>
              setToDate(event.target.value)
            }
            required
          />
        </label>

        <button
          type="submit"
          className="cp-button cp-button-primary"
          disabled={loading}
        >
          Apply dates
        </button>
      </form>

      {dateError && (
        <p className="cp-error" role="alert">
          {dateError}
        </p>
      )}

      <div className="cp-adherence-result">
        <strong>
          {percentage === null
            ? 'Not available'
            : `${percentage.toFixed(2)}%`}
        </strong>

        <span>
          {percentage === null
            ? 'No evaluated occurrences in this date range.'
            : `${formatNumber(adherence?.evaluated)} evaluated occurrences`}
        </span>
      </div>

      {percentage !== null && (
        <div
          className="cp-progress-track"
          role="progressbar"
          aria-label="Monitoring adherence"
          aria-valuenow={percentage}
          aria-valuemin={0}
          aria-valuemax={100}
        >
          <div
            className="cp-progress-fill"
            style={{
              width: `${Math.max(0, Math.min(100, percentage))}%`,
            }}
          />
        </div>
      )}

      <div className="cp-adherence-stats">
        <div>
          <span>Completed</span>
          <strong>
            {formatNumber(adherence?.completed)}
          </strong>
        </div>

        <div>
          <span>Missed</span>
          <strong>
            {formatNumber(adherence?.missed)}
          </strong>
        </div>

        <div>
          <span>Pending due</span>
          <strong>
            {formatNumber(adherence?.pending_due)}
          </strong>
        </div>
      </div>

      <p className="cp-muted">
        Adherence = completed ÷ (completed + missed).
        Pending occurrences are excluded.
        Date range is inclusive and based on UTC.
      </p>

    </section>
  );
}

export default function ClinicianDashboard({ token }) {
  const [dashboard, setDashboard] = useState(null);
  const [params, setParams] = useState({});
  const selectedPatient = useRef(null);
  const [refreshKey, setRefreshKey] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    const controller = new AbortController();

    setLoading(true);
    setError('');

    clinicalApi.clinicianDashboard(token, {
      limit: 5,
      trend_patient_id: selectedPatient.current,
      ...params,
    }, { signal: controller.signal })
      .then(data => {
        if (active) {
          selectedPatient.current = data.trend_patient_id;
          setDashboard(data);
        }
      })
      .catch(err => {
        if (active) {
          setError(err.message);
        }
      })
      .finally(() => {
        if (active) {
          setLoading(false);
        }
      });

    return () => {
      active = false;
      controller.abort();
    };
  }, [token, params, refreshKey]);

  function refresh() {
    setRefreshKey(value => value + 1);
  }

  function updateParams(changes) {
    setParams(previous => ({ ...previous, ...changes }));
  }

  const trendPatient = params.trend_patient_id ?? dashboard?.trend_patient_id;
  const trendWindow = params.trend_window ?? '7d';
  const trends = !error && dashboard?.trend_patient_id === trendPatient &&
    dashboard?.trend_window === trendWindow ? dashboard.monitoring_trends : null;
  const summary = dashboard?.summary || {};

  const clinicianName = [
    dashboard?.clinician?.first_name,
    dashboard?.clinician?.last_name,
  ].filter(Boolean).join(' ');

  return (
    <section className="cp-dashboard">

      <header className="cp-dashboard-banner">
        <div>
          <span className="cp-dashboard-eyebrow">
            VITANEX · CLINICAL WORKSPACE
          </span>

          <h1>Clinical Overview</h1>

          <p>
            {clinicianName
              ? `Welcome, ${clinicianName}. `
              : ''}
            Monitor assigned patients, clinical priorities
            and care activities.
          </p>
        </div>

        <button
          type="button"
          className="cp-button"
          onClick={refresh}
          disabled={loading}
        >
          <RefreshCw size={17} />
          {loading ? 'Refreshing…' : 'Refresh'}
        </button>
      </header>

      {error && (
        <div className="cp-error" role="alert">
          <div className="cp-error-content">
            <AlertCircle size={20} />

            <span>
              {error}
              {dashboard && ' Previously loaded data is shown.'}
            </span>
          </div>

          <button
            type="button"
            className="cp-button"
            onClick={refresh}
            disabled={loading}
          >
            Retry
          </button>
        </div>
      )}

      {loading && !dashboard && (
        <div className="cp-card cp-loading" role="status">
          Loading clinical overview…
        </div>
      )}

      {dashboard && (
        <>
          <div className="cp-summary-grid">

            <SummaryCard
              label="Assigned patients"
              value={summary.total_patients}
              icon={Users}
              description="View patient directory"
              to="/clinician/patients"
            />

            <SummaryCard
              label="Patients with current plans"
              value={summary.patients_with_current_plan}
              icon={ClipboardList}
              description="View monitoring plans"
              to="/clinician/monitoring-plans"
            />

            <SummaryCard
              label="Critical alerts"
              value={summary.critical_alerts}
              icon={BellRing}
              tone="critical"
              description="Unresolved critical alerts"
              to="/clinician/alerts"
            />

            <SummaryCard
              label="Overdue follow-ups"
              value={summary.overdue_followups}
              icon={CalendarClock}
              tone="warning"
              description="Open overdue activities"
              to="/clinician/follow-ups"
            />

          </div>

          <div className="cp-dashboard-two cp-priority-grid">
            <PriorityAttention
              alerts={dashboard.priority_attention}
            />

            <TodaysActions
              actions={dashboard.todays_actions}
            />
          </div>

          <div className="cp-dashboard-section-heading cp-trend-heading">
            <h2>Monitoring trends</h2>
            {dashboard.trend_patients?.length > 0 && (
              <div className="cp-trend-filters">
                <label>
                  Assigned patient
                  <select
                    value={trendPatient ?? ''}
                    onChange={event => updateParams({ trend_patient_id: Number(event.target.value) })}
                  >
                    {dashboard.trend_patients.map(patient => (
                      <option key={patient.patient_id} value={patient.patient_id}>
                        {patient.patient_name} (#{patient.patient_id})
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  Reading window
                  <select
                    value={trendWindow}
                    onChange={event => updateParams({ trend_window: event.target.value })}
                  >
                    {Object.entries(trendWindows).map(([value, label]) => (
                      <option key={value} value={value}>{label}</option>
                    ))}
                  </select>
                </label>
              </div>
            )}
          </div>

          {trends && trendPatient != null ? (
            <div className="cp-dashboard-two">
              <MonitoringTrend trend={trends.spo2} type="spo2" window={trendWindow} />
              <MonitoringTrend trend={trends.blood_pressure} type="blood_pressure" window={trendWindow} />
            </div>
          ) : (
            <div className="cp-card cp-empty" role="status">
              {error ? 'Monitoring trends unavailable.'
                : loading || !trends ? 'Loading monitoring trends…' : 'No assigned patients.'}
            </div>
          )}

          <MonitoringAdherence
            adherence={dashboard.monitoring_adherence}
            onApply={updateParams}
            loading={loading}
          />
        </>
      )}

    </section>
  );
}
