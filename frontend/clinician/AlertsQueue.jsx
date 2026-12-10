
import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  BellRing,
  AlertTriangle,
  Clock,
  CheckCircle,
  RefreshCw,
  Search,
  ChevronLeft,
  ChevronRight,
  AlertCircle,
} from 'lucide-react';

import { clinicalApi } from '../shared/clinicalApi.js';
import './clinician.css';

const PAGE_SIZE = 10;
const FETCH_SIZE = 500;

const SEVERITIES = [
  'CRITICAL',
  'HIGH',
  'MEDIUM',
  'LOW',
];

function formatLabel(value) {
  if (!value) return 'Not available';

  return String(value)
    .toLowerCase()
    .replaceAll('_', ' ')
    .replace(/\b\w/g, char => char.toUpperCase());
}

function formatDate(value) {
  if (!value) return 'Not available';

  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return 'Not available';
  }

  return `${date.toLocaleString('en-US', {
    timeZone: 'UTC',
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
    second: '2-digit',
  })} UTC`;
}

function SummaryCard({ label, value, icon: Icon, tone }) {
  return (
    <article className={`aq-summary-card aq-tone-${tone}`}>
      <div className="aq-summary-label">
        <Icon size={20} />
        <span>{label}</span>
      </div>

      <strong>{value}</strong>
    </article>
  );
}

function AlertBadge({ value, type }) {
  return (
    <span
      className={`aq-badge aq-${type}-${String(value).toLowerCase()}`}
    >
      {formatLabel(value)}
    </span>
  );
}

export default function AlertsQueue({ token }) {
  const [alerts, setAlerts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [refreshKey, setRefreshKey] = useState(0);

  const [search, setSearch] = useState('');
  const [severity, setSeverity] = useState('ALL');
  const [status, setStatus] = useState('UNRESOLVED');
  const [page, setPage] = useState(0);

  useEffect(() => {
    let active = true;

    async function loadAlerts() {
      setLoading(true);
      setError('');

      try {
        const records = [];
        let offset = 0;

        while (active) {
          const batch = await clinicalApi.alerts(token, {
            include_resolved: true,
            limit: FETCH_SIZE,
            offset,
          });

          if (!active) return;

          if (!Array.isArray(batch)) {
            throw new Error('Unexpected alert response.');
          }

          records.push(...batch);

          if (batch.length < FETCH_SIZE) {
            break;
          }

          offset += batch.length;
        }

        if (active) {
          const uniqueRecords = [
            ...new Map(
              records.map(alert => [alert.alert_id, alert])
            ).values(),
          ];

          setAlerts(uniqueRecords);
          setPage(0);
        }
      } catch (err) {
        if (active) {
          setError(
            err.message || 'Unable to load clinical alerts.'
          );
        }
      } finally {
        if (active) {
          setLoading(false);
        }
      }
    }

    loadAlerts();

    return () => {
      active = false;
    };
  }, [token, refreshKey]);

  const unresolvedCount = alerts.filter(
    alert => alert.status !== 'RESOLVED'
  ).length;

  const criticalCount = alerts.filter(
    alert =>
      alert.severity === 'CRITICAL' &&
      alert.status !== 'RESOLVED'
  ).length;

  const newCount = alerts.filter(
    alert => alert.status === 'NEW'
  ).length;

  const resolvedCount = alerts.filter(
    alert => alert.status === 'RESOLVED'
  ).length;

  const query = search.trim().toLowerCase();

  const filteredAlerts = alerts.filter(alert => {
    const matchesSearch =
      !query ||
      String(alert.alert_id).includes(query) ||
      String(alert.patient_id).includes(query) ||
      String(alert.patient_name || '')
        .toLowerCase()
        .includes(query) ||
      String(alert.vital_name || '')
        .toLowerCase()
        .includes(query);

    const matchesSeverity =
      severity === 'ALL' ||
      alert.severity === severity;

    const matchesStatus =
      status === 'ALL' ||
      (status === 'UNRESOLVED'
        ? alert.status !== 'RESOLVED'
        : alert.status === status);

    return (
      matchesSearch &&
      matchesSeverity &&
      matchesStatus
    );
  });

  const totalPages = Math.max(
    1,
    Math.ceil(filteredAlerts.length / PAGE_SIZE)
  );

  const currentPage = Math.min(page, totalPages - 1);

  const visibleAlerts = filteredAlerts.slice(
    currentPage * PAGE_SIZE,
    (currentPage + 1) * PAGE_SIZE
  );

  function resetFilters() {
    setSearch('');
    setSeverity('ALL');
    setStatus('UNRESOLVED');
    setPage(0);
  }

  function refresh() {
    setRefreshKey(value => value + 1);
  }

  function summaryValue(value) {
    return loading || error ? '—' : value;
  }

  return (
    <section className="aq-page">
      <header className="aq-page-header">
        <div>
          <h1>Alerts</h1>
          <p>
            Monitor and investigate clinical alerts
            for assigned patients.
          </p>
        </div>

        <button
          type="button"
          className="pr-refresh"
          onClick={refresh}
          disabled={loading}
        >
          <RefreshCw size={18} />
          {loading ? 'Refreshing…' : 'Refresh'}
        </button>
      </header>

      <div className="aq-summary-grid">
        <SummaryCard
          label="Unresolved alerts"
          value={summaryValue(unresolvedCount)}
          icon={BellRing}
          tone="teal"
        />

        <SummaryCard
          label="Critical alerts"
          value={summaryValue(criticalCount)}
          icon={AlertTriangle}
          tone="red"
        />

        <SummaryCard
          label="Awaiting acknowledgement"
          value={summaryValue(newCount)}
          icon={Clock}
          tone="orange"
        />

        <SummaryCard
          label="Resolved alerts"
          value={summaryValue(resolvedCount)}
          icon={CheckCircle}
          tone="green"
        />
      </div>

      <section className="cp-card aq-filter-card">
        <div className="aq-filter-heading">
          <h2>Filter alerts</h2>

          <button
            type="button"
            className="pr-refresh"
            onClick={resetFilters}
          >
            Reset filters
          </button>
        </div>

        <div className="aq-filter-grid">
          <div className="aq-filter-field">
            <label htmlFor="aq-search">
              Search alerts
            </label>

            <div className="aq-search">
              <Search size={18} />

              <input
                id="aq-search"
                type="search"
                value={search}
                placeholder="Patient name, ID or vital type"
                onChange={event => {
                  setSearch(event.target.value);
                  setPage(0);
                }}
              />
            </div>
          </div>

          <div className="aq-filter-field">
            <label htmlFor="aq-severity">
              Severity
            </label>

            <select
              id="aq-severity"
              value={severity}
              onChange={event => {
                setSeverity(event.target.value);
                setPage(0);
              }}
            >
              <option value="ALL">
                All severities
              </option>

              {SEVERITIES.map(value => (
                <option key={value} value={value}>
                  {formatLabel(value)}
                </option>
              ))}
            </select>
          </div>

          <div className="aq-filter-field">
            <label htmlFor="aq-status">
              Status
            </label>

            <select
              id="aq-status"
              value={status}
              onChange={event => {
                setStatus(event.target.value);
                setPage(0);
              }}
            >
              <option value="UNRESOLVED">
                Unresolved
              </option>

              <option value="ALL">
                All statuses
              </option>

              <option value="NEW">
                New
              </option>

              <option value="ACKNOWLEDGED">
                Acknowledged
              </option>

              <option value="IN_REVIEW">
                In Review
              </option>

              <option value="RESOLVED">
                Resolved
              </option>
            </select>
          </div>
        </div>
      </section>

      <section className="cp-card aq-results">
        <div className="aq-results-heading">
          <div>
            <h2>Clinical alerts</h2>

            <p>
              Select an alert to investigate its
              evidence and clinical history.
            </p>
          </div>

          {!loading && !error && (
            <span className="aq-result-count">
              {filteredAlerts.length} alerts
            </span>
          )}
        </div>

        {loading ? (
          <div className="cp-empty" role="status">
            Loading clinical alerts…
          </div>
        ) : error ? (
          <div className="pr-error" role="alert">
            <AlertCircle size={20} />
            <p>{error}</p>

            <button
              type="button"
              className="pr-refresh"
              onClick={refresh}
            >
              Retry
            </button>
          </div>
        ) : filteredAlerts.length === 0 ? (
          <div className="cp-empty">
            No alerts match the selected filters.
          </div>
        ) : (
          <>
            <div className="aq-table-wrapper">
              <table className="aq-table">
                <thead>
                  <tr>
                    <th scope="col">Patient / Alert</th>
                    <th scope="col">Vital type</th>
                    <th scope="col">Severity</th>
                    <th scope="col">Status</th>
                    <th scope="col">Trigger times</th>
                    <th scope="col">Action</th>
                  </tr>
                </thead>

                <tbody>
                  {visibleAlerts.map(alert => (
                    <tr key={alert.alert_id}>
                      <td>
                        <strong>
                          {alert.patient_name ||
                            `Patient #${alert.patient_id}`}
                        </strong>

                        <small>
                          Patient ID: {alert.patient_id}
                        </small>

                        <small>
                          Alert #{alert.alert_id}
                        </small>
                      </td>

                      <td>{alert.vital_name}</td>

                      <td>
                        <AlertBadge
                          value={alert.severity}
                          type="severity"
                        />
                      </td>

                      <td>
                        <AlertBadge
                          value={alert.status}
                          type="status"
                        />
                      </td>

                      <td>
                        <div>First triggered: {formatDate(alert.triggered_at)}</div>
                        {alert.last_triggered_at && alert.last_triggered_at !== alert.triggered_at && (
                          <div>Last triggered: {formatDate(alert.last_triggered_at)}</div>
                        )}
                      </td>

                      <td>
                        <Link
                          to={`/clinician/alerts/${alert.alert_id}`}
                          className="aq-detail-link"
                        >
                          View details
                          <ChevronRight size={16} />
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="aq-pagination">
              <span>
                Showing {currentPage * PAGE_SIZE + 1}–
                {Math.min(
                  (currentPage + 1) * PAGE_SIZE,
                  filteredAlerts.length
                )}{' '}
                of {filteredAlerts.length} alerts
              </span>

              <div className="aq-pagination-controls">
                <button
                  type="button"
                  className="pr-refresh"
                  disabled={currentPage === 0}
                  onClick={() =>
                    setPage(currentPage - 1)
                  }
                >
                  <ChevronLeft size={16} />
                  Previous
                </button>

                <span>
                  Page {currentPage + 1} of {totalPages}
                </span>

                <button
                  type="button"
                  className="pr-refresh"
                  disabled={
                    currentPage >= totalPages - 1
                  }
                  onClick={() =>
                    setPage(currentPage + 1)
                  }
                >
                  Next
                  <ChevronRight size={16} />
                </button>
              </div>
            </div>
          </>
        )}
      </section>
    </section>
  );
}
