import { referenceLabel } from '../shared/clinicalPresentation.js';

import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ArrowLeft,
  RefreshCw,
  AlertCircle,
  Activity,
  ClipboardList,
  Clock,
  FileText,
  UserRound,
} from 'lucide-react';

import { clinicalApi } from '../shared/clinicalApi.js';
import AlertActions from './AlertActions.jsx';
function measurement(value, unit, fallback = 'Not provided') {
  if (value == null) return fallback;
  return unit === '%' ? `${value}%` : [value, unit === 'C' ? '°C' : unit].filter(part => part != null && part !== '').join(' ');
}

function formatLabel(value) {
  if (!value) return 'Not provided';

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

  return new Intl.DateTimeFormat('en-US', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
    timeZone: 'UTC',
    timeZoneName: 'short',
  }).format(date);
}

function DetailField({ label, value }) {
  return (
    <div className="pr-field">
      <span>{label}</span>
      <strong>{value ?? 'Not provided'}</strong>
    </div>
  );
}

function StatusBadge({ value }) {
  return (
    <span
      className={`pr-badge pr-badge-${String(
        value || 'unknown'
      ).toLowerCase()}`}
    >
      {formatLabel(value)}
    </span>
  );
}

function SectionHeading({ icon: Icon, title }) {
  return (
    <div className="pr-record-heading">
      <h2>
        <Icon
          size={20}
          style={{
            verticalAlign: 'middle',
            marginRight: 8,
          }}
        />
        {title}
      </h2>
    </div>
  );
}

export default function AlertDetail({ token, alertId }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => {
    let active = true;

    setLoading(true);
    setError('');

    clinicalApi.alert(token, alertId)
      .then(result => {
        if (!active) return;

        if (
          !result?.alert ||
          !Array.isArray(result.evidence) ||
          !Array.isArray(result.status_history) ||
          !Array.isArray(result.reviews)
        ) {
          throw new Error(
            'Unexpected alert detail response.'
          );
        }

        setData(result);
      })
      .catch(err => {
        if (active) setError(err.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [token, alertId, refreshKey]);

  const alert = data?.alert;

  return (
    <section className="pr-page">
      <Link
        to="/clinician/alerts"
        className="pr-back-link"
      >
        <ArrowLeft size={18} />
        Back to Alerts
      </Link>

      <div className="cp-page-heading">
        <div>
          <h1>Alert Detail #{alertId}</h1>
          <p>
            Investigate clinical alerts, supporting
            evidence and review history.
          </p>
        </div>

        <button
          type="button"
          className="pr-refresh"
          disabled={loading}
          onClick={() =>
            setRefreshKey(value => value + 1)
          }
        >
          <RefreshCw size={18} />
          Refresh
        </button>
      </div>
      {loading && data && (
        <div className="cp-card cp-empty" role="status">
            Updating alert details…
        </div>
      )}
      {error && data && (
        <div className="cp-card pr-error" role="alert">
            <AlertCircle size={22} />
            <span>{error}</span>
        </div>
      )}

      {loading && !data ? (
        <div
          className="cp-card cp-empty"
          role="status"
        >
          Loading alert details…
        </div>
      ) : error && !data ? (
        <div
          className="cp-card pr-error"
          role="alert"
        >
          <AlertCircle size={22} />
          <span>{error}</span>
        </div>
      ) : alert && (
        <>
          {/* Alert summary */}

          <section className="cp-card pr-profile">
            <div className="pr-profile-header">
              <div className="pr-avatar">
                <Activity size={30} />
              </div>

              <div>
                <h2>{alert.vital_name}</h2>
                <p>{alert.patient_name}</p>
              </div>

              <StatusBadge value={alert.severity} />
              <StatusBadge value={alert.status} />
            </div>

            <div className="pr-profile-grid">
              <DetailField
                label="Alert ID"
                value={alert.alert_id}
              />

              <DetailField
                label="Patient ID"
                value={alert.patient_id}
              />

              <DetailField
                label="Assigned clinician"
                value={referenceLabel(alert.clinician_id, alert.clinician_name)}
              />

              <DetailField
                label="Triggered at"
                value={formatDate(alert.triggered_at)}
              />

              <DetailField
                label="Last triggered"
                value={formatDate(
                  alert.last_triggered_at
                )}
              />

              <DetailField
                label="Acknowledged at"
                value={formatDate(
                  alert.acknowledged_at
                )}
              />

              <DetailField
                label="Resolved at"
                value={
                  alert.resolved_at
                    ? formatDate(alert.resolved_at)
                    : 'Not resolved'
                }
              />
            </div>

            <Link
              to={`/clinician/patients/${alert.patient_id}`}
              className="pr-back-link"
            >
              <UserRound size={18} />
              View Patient Record
            </Link>
          </section>

          {/* Configured alert rule */}

          <section className="cp-card pr-history">
            <SectionHeading
              icon={ClipboardList}
              title="Configured Alert Rule"
            />

            <p>
              Currently returned rule configuration
              associated with this alert.
            </p>

            <div className="pr-profile-grid">
              <DetailField
                label="Rule ID"
                value={alert.primary_rule_id}
              />

              <DetailField
                label="Rule type"
                value={formatLabel(alert.rule_type)}
              />

              <DetailField
                label="Measured component"
                value={
                  alert.measured_component
                    ? formatLabel(
                        alert.measured_component
                      )
                    : 'Not applicable'
                }
              />

              <DetailField
                label="Lower limit"
                value={
                  measurement(alert.low_limit, alert.canonical_unit, 'Not configured')
                }
              />

              <DetailField
                label="Upper limit"
                value={
                  measurement(alert.high_limit, alert.canonical_unit, 'Not configured')
                }
              />
            </div>

            {alert.rule_parameters &&
              Object.keys(
                alert.rule_parameters
              ).length > 0 && (
                <article className="pr-record-item">
                  <h3>Rule parameters</h3>

                  <div className="pr-profile-grid">
                    {Object.entries(
                      alert.rule_parameters
                    ).map(([key, value]) => (
                      <DetailField
                        key={key}
                        label={formatLabel(key)}
                        value={
                          value !== null &&
                          typeof value === 'object'
                            ? JSON.stringify(value)
                            : key === 'threshold'
                              ? measurement(value, alert.canonical_unit)
                              : String(value ?? 'Not provided')
                        }
                      />
                    ))}
                  </div>
                </article>
              )}
          </section>

          {/* Supporting evidence */}

          <section className="cp-card pr-history">
            <SectionHeading
              icon={Activity}
              title="Supporting Evidence"
            />

            <p>
              Measurements and evaluation records
              associated with this alert.
            </p>

            {data.evidence.length === 0 ? (
              <div className="cp-empty">
                No supporting evidence available.
              </div>
            ) : (
              data.evidence.map(item => (
                <article
                  key={item.evidence_id}
                  className="pr-record-item"
                >
                  <div className="pr-record-heading">
                    <h3>
                      Evidence #{item.evidence_id}
                    </h3>

                    <StatusBadge
                      value={item.evidence_type}
                    />
                  </div>

                  <div className="pr-profile-grid">
                    <DetailField
                      label={item.measured_component ? `Observed ${formatLabel(item.measured_component).toLowerCase()}` : 'Observed value'}
                      value={measurement(item.observed_value, alert.canonical_unit)}
                    />

                    <DetailField
                      label="Baseline value"
                      value={
                        measurement(item.baseline_value, alert.canonical_unit, 'Not recorded')
                      }
                    />

                    <DetailField
                      label="Deviation"
                      value={
                        measurement(item.deviation_value, alert.canonical_unit, 'Not recorded')
                      }
                    />

                    <DetailField
                      label="Reading ID"
                      value={item.reading_id}
                    />

                    <DetailField
                      label="Evidence rule ID"
                      value={item.rule_id}
                    />

                    {Number(alert.vital_type_id) !== 1 && (
                      <DetailField label="Numeric reading" value={measurement(item.numeric_value, alert.canonical_unit)} />
                    )}

                    {item.systolic != null && (
                      <DetailField
                        label="Systolic"
                        value={measurement(item.systolic, alert.canonical_unit)}
                      />
                    )}

                    {item.diastolic != null && (
                      <DetailField
                        label="Diastolic"
                        value={measurement(item.diastolic, alert.canonical_unit)}
                      />
                    )}

                    {item.raw_value != null && (
                      <DetailField
                        label="Raw reading"
                        value={
                          typeof item.raw_value === 'object'
                            ? JSON.stringify(item.raw_value)
                            : String(item.raw_value)
                        }
                      />
                    )}

                    <DetailField
                      label="Recorded at"
                      value={formatDate(
                        item.recorded_at
                      )}
                    />

                    <DetailField
                      label="Evaluated at"
                      value={formatDate(
                        item.evaluated_at
                      )}
                    />
                  </div>

                  {item.within_current_limits && (
                    <p>The displayed measurement is within the currently configured threshold limits. Historical rule settings may have differed.</p>
                  )}

                  {item.evidence_details &&
                    Object.keys(
                      item.evidence_details
                    ).length > 0 && (
                      <details>
                        <summary>
                          Additional evidence details
                        </summary>

                        <div className="pr-profile-grid">
                          {Object.entries(
                            item.evidence_details
                          ).map(([key, value]) => (
                            <DetailField
                              key={key}
                              label={formatLabel(key)}
                              value={
                                value !== null &&
                                typeof value === 'object'
                                  ? JSON.stringify(value)
                                  : ['threshold', 'low_limit', 'high_limit'].includes(key)
                                    ? measurement(value, alert.canonical_unit)
                                    : String(value ?? 'Not provided')
                              }
                            />
                          ))}
                        </div>
                      </details>
                    )}
                </article>
              ))
            )}
          </section>

          {/* Status history */}

          <section className="cp-card pr-history">
            <SectionHeading
              icon={Clock}
              title="Alert Status History"
            />

            {data.status_history.length === 0 ? (
              <div className="cp-empty">
                No status history available.
              </div>
            ) : (
              [...data.status_history]
                .sort(
                  (a, b) =>
                    new Date(a.changed_at) -
                      new Date(b.changed_at) ||
                    a.history_id - b.history_id
                )
                .map(item => (
                  <article
                    key={item.history_id}
                    className="pr-record-item"
                  >
                    <div className="pr-record-heading">
                      <h3>
                        {item.previous_status
                          ? `${formatLabel(
                              item.previous_status
                            )} → ${formatLabel(
                              item.new_status
                            )}`
                          : formatLabel(item.new_status)}
                      </h3>

                      <StatusBadge
                        value={item.new_status}
                      />
                    </div>

                    <p>
                      {formatDate(item.changed_at)}
                    </p>

                    <p>
                      Changed by:{' '}
                      {formatLabel(
                        item.changed_by_actor_type
                      )}

                      {item.changed_by_clinician_id !=
                        null &&
                        ` ${referenceLabel(item.changed_by_clinician_id, item.clinician_name)}`}
                    </p>

                    {item.change_reason && (
                      <div className="pr-record-description">
                        {item.change_reason}
                      </div>
                    )}
                  </article>
                ))
            )}
          </section>

          {/* Clinical reviews */}

          <section className="cp-card pr-history">
            <SectionHeading
              icon={FileText}
              title="Clinical Reviews"
            />

            {data.reviews.length === 0 ? (
              <div className="cp-empty">
                No clinical reviews recorded.
              </div>
            ) : (
              data.reviews.map(item => (
                <article
                  key={item.review_id}
                  className="pr-record-item"
                >
                  <div className="pr-record-heading">
                    <h3>
                      Review #{item.review_id}
                    </h3>

                    <StatusBadge
                      value={item.review_outcome}
                    />
                  </div>

                  <p>
                    Clinician {referenceLabel(item.clinician_id, item.clinician_name)}
                  </p>

                  <p>
                    Reviewed:{' '}
                    {formatDate(item.reviewed_at)}
                  </p>

                  <div className="pr-record-description">
                    {item.review_summary ||
                      'No summary provided.'}
                  </div>
                </article>
              ))
            )}
        </section>

        {/* Clinical actions */}

        <AlertActions
            key={alert.alert_id}
            token={token}
            data={data}
            refreshing={loading || Boolean(error)}
            onRefresh={() =>
              setRefreshKey(value => value + 1)
            }
          />
        </>
      )}
    </section>
  );
}
