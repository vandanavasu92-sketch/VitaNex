import { readableLabel, referenceLabel } from '../shared/clinicalPresentation.js';

import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ArrowLeft,
  RefreshCw,
  UserRound,
  BellRing,
  FileText,
  ClipboardList,
  CalendarCheck,
  Activity,
  Smartphone,
  AlertCircle,
  ChevronDown,
  ChevronUp,
} from 'lucide-react';

import { clinicalApi } from '../shared/clinicalApi.js';
import PatientVitals from './PatientVitals.jsx';
import PatientDevices from './PatientDevices.jsx';
import PatientMonitoring from './PatientMonitoring.jsx';

const PAGE_SIZE = 10;

function formatLabel(value) {
  if (!value) return 'Not provided';

  return String(value)
    .toLowerCase()
    .replaceAll('_', ' ')
    .replace(/\b\w/g, char => char.toUpperCase());
}

function formatDate(value, dateOnly = false) {
  if (!value) return 'Not provided';

  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return 'Not available';
  }

  return new Intl.DateTimeFormat('en-US', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    timeZone: 'UTC',
    ...(!dateOnly && {
      hour: 'numeric',
      minute: '2-digit',
      timeZoneName: 'short',
    }),
  }).format(date);
}

const sections = [
  {
    key: 'alerts',
    label: 'Clinical Alerts',
    icon: BellRing,
    load: (token, id, params) =>
      clinicalApi.alerts(token, {
        patient_id: id,
        include_resolved: true,
        ...params,
      }),
  },
  {
    key: 'reviews',
    label: 'Clinical Reviews',
    icon: ClipboardList,
    load: (token, id, params) =>
      clinicalApi.patientReviews(token, id, params),
  },
  {
    key: 'notes',
    label: 'Clinical Notes',
    icon: FileText,
    load: (token, id, params) =>
      clinicalApi.patientNotes(token, id, params),
  },
  {
    key: 'followups',
    label: 'Follow-up History',
    icon: CalendarCheck,
    load: (token, id, params) =>
      clinicalApi.followUps(token, {
        patient_id: id,
        ...params,
      }),
  },
  {
    key: 'rules',
    label: 'Alert Rules',
    icon: Activity,
    load: (token, id, params) =>
      clinicalApi.alertRules(token, {
        patient_id: id,
        ...params,
      }),
  },
];

function RecordField({ label, value }) {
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

function RecordItem({ section, item }) {
  if (section === 'alerts') {
    return (
      <article className="pr-record-item">
        <div className="pr-record-heading">
          <h3>{item.vital_name}</h3>
          <StatusBadge value={item.severity} />
        </div>

        <p>Alert #{item.alert_id}</p>
        <StatusBadge value={item.status} />

        <p>
          Triggered: {formatDate(item.triggered_at)}
        </p>

        <p>
          Last triggered: {formatDate(item.last_triggered_at)}
        </p>

        {item.resolved_at && (
          <p>Resolved: {formatDate(item.resolved_at)}</p>
        )}

        <Link
          to={`/clinician/alerts/${item.alert_id}`}
          className="pr-back-link"
        >
          View Alert Details →
        </Link>
      </article>
    );
  }

  if (section === 'reviews') {
    return (
      <article className="pr-record-item">
        <div className="pr-record-heading">
          <h3>Review #{item.review_id}</h3>
          <StatusBadge value={item.review_outcome} />
        </div>

        <p>
          Alert #{item.alert_id} · {item.vital_name}
        </p>

        <p>
          Reviewed: {formatDate(item.reviewed_at)} · Clinician {referenceLabel(item.clinician_id, item.clinician_name)}
        </p>

        <div className="pr-record-description">
          {item.review_summary || 'No summary provided.'}
        </div>
      </article>
    );
  }

  if (section === 'notes') {
    return (
      <article className="pr-record-item">
        <div className="pr-record-heading">
          <h3>{formatLabel(item.note_type)}</h3>
          <StatusBadge value={item.note_type} />
        </div>

        <p>Note #{item.note_id}</p>
        <p>Created: {formatDate(item.created_at)} · Clinician {referenceLabel(item.clinician_id, item.clinician_name)}</p>

        {item.review_id && (
          <p>Linked review #{item.review_id}</p>
        )}

        <div className="pr-record-description">
          {item.note_text}
        </div>
      </article>
    );
  }

  if (section === 'followups') {
    const overdue =
      item.status === 'OPEN' &&
      item.due_at &&
      new Date(item.due_at).getTime() < Date.now();

    return (
      <article className="pr-record-item">
        <div className="pr-record-heading">
          <h3>{readableLabel(item.followup_type)}</h3>
          <StatusBadge
            value={overdue ? 'OVERDUE' : item.status}
          />
        </div>

        <p>Follow-up #{item.followup_id}</p>

        <div className="pr-record-description">
          {item.display_description ?? item.description}
        </div>

        <p>Assigned: {formatDate(item.assigned_at)}</p>
        <p>Due: {formatDate(item.due_at)}</p>

        {item.completed_at && (
          <p>
            Completed: {formatDate(item.completed_at)}
          </p>
        )}
      </article>
    );
  }

  if (section === 'rules') {
    return (
      <article className="pr-record-item">
        <div className="pr-record-heading">
          <h3>{item.vital_name}</h3>
          <StatusBadge value={item.severity} />
        </div>

        <p>Rule #{item.rule_id}</p>
        <p>{item.plan_name}</p>
        <p>Plan status: {formatLabel(item.plan_status)}</p>
        <p>Rule type: {formatLabel(item.rule_type)}</p>

        {item.measured_component && (
          <p>
            Component: {formatLabel(item.measured_component)}
          </p>
        )}

        <p>
          Low limit: {item.low_limit ?? 'Not configured'}
          {' · '}
          High limit: {item.high_limit ?? 'Not configured'}
          {' '}
          {item.canonical_unit}
        </p>

        <StatusBadge
          value={item.enabled ? 'ENABLED' : 'DISABLED'}
        />
      </article>
    );
  }

  return null;
}

function ClinicalHistory({ token, patientId, refreshKey }) {
  const [selected, setSelected] = useState('alerts');
  const [records, setRecords] = useState([]);
  const [page, setPage] = useState(0);
  const [hasNext, setHasNext] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);

  const section = sections.find(item => item.key === selected);

  useEffect(() => {
    let active = true;

    setLoading(true);
    setError('');
    setRecords([]);
    setHasNext(false);

    section.load(token, patientId, {
      limit: PAGE_SIZE + 1,
      offset: page * PAGE_SIZE,
    })
      .then(data => {
        if (!active) return;

        if (!Array.isArray(data)) {
          throw new Error('Unexpected clinical record response.');
        }

        setRecords(data.slice(0, PAGE_SIZE));
        setHasNext(data.length > PAGE_SIZE);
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
  }, [token, patientId, section, page, refreshKey, retry]);

  return (
    <section className="cp-card pr-history">
      <h2>Clinical history</h2>
      <p>Review this patient's clinical records.</p>

      <div className="pr-tabs">
        {sections.map(item => {
          const Icon = item.icon;

          return (
            <button
              key={item.key}
              type="button"
              aria-pressed={selected === item.key}
              className={
                selected === item.key
                  ? 'pr-tab pr-tab-active'
                  : 'pr-tab'
              }
              onClick={() => {
                setSelected(item.key);
                setPage(0);
              }}
            >
              <Icon size={18} />
              {item.label}
            </button>
          );
        })}
      </div>

      <div className="pr-history-content">
        <h2>{section.label}</h2>

        {loading ? (
          <div className="cp-empty" role="status">
            Loading clinical records…
          </div>
        ) : error ? (
          <div className="pr-error" role="alert">
            <AlertCircle size={20} />
            <span>{error}</span>

            <button
              type="button"
              onClick={() => setRetry(value => value + 1)}
            >
              Retry
            </button>
          </div>
        ) : records.length === 0 ? (
          <div className="cp-empty">
            No records found in this section.
          </div>
        ) : (
          records.map(item => (
            <RecordItem
              key={
                item.alert_id && selected === 'alerts'
                  ? item.alert_id
                  : item.review_id && selected === 'reviews'
                    ? item.review_id
                    : item.note_id ??
                      item.followup_id ??
                      item.rule_id
              }
              section={selected}
              item={item}
            />
          ))
        )}

        {!loading && !error && (page > 0 || hasNext) && (
          <div className="pr-pagination">
            <button
              type="button"
              disabled={page === 0}
              onClick={() => setPage(value => value - 1)}
            >
              Previous
            </button>

            <span>Page {page + 1}</span>

            <button
              type="button"
              disabled={!hasNext}
              onClick={() => setPage(value => value + 1)}
            >
              Next
            </button>
          </div>
        )}
      </div>
    </section>
  );
}
function ExpandableSection({ title, icon: Icon, children }) {
  const [expanded, setExpanded] = useState(false);
  const [opened, setOpened] = useState(false);
  const contentId = React.useId();

  function toggle() {
    if (!expanded) setOpened(true);
    setExpanded(value => !value);
  }

  return (
    <section className="pr-expandable-section">
      <button
        type="button"
        className="pr-expandable-toggle"
        aria-expanded={expanded}
        aria-controls={contentId}
        onClick={toggle}
      >
        <span className="pr-expandable-title">
          <Icon size={22} aria-hidden="true" />
          <span>{title}</span>
        </span>

        {expanded
          ? <ChevronUp size={22} aria-hidden="true" />
          : <ChevronDown size={22} aria-hidden="true" />}
      </button>

      <div
        id={contentId}
        className="pr-expandable-content"
        hidden={!expanded}
      >
        {opened && children}
      </div>
    </section>
  );
}
export default function PatientRecord({ token, patientId }) {
  const [patient, setPatient] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => {
    let active = true;

    setPatient(null);
    setLoading(true);
    setError('');

    clinicalApi.patientRecord(token, patientId)
      .then(data => {
        if (active) setPatient(data);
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
  }, [token, patientId, refreshKey]);

  return (
    <section className="pr-page">
      <Link
        to="/clinician/patients"
        className="pr-back-link"
      >
        <ArrowLeft size={18} />
        Back to Assigned Patients
      </Link>

      <div className="cp-page-heading">
        <div>
          <h1>Patient Record</h1>
          <p>
            Patient profile and clinical monitoring history.
          </p>
        </div>

        <button
          type="button"
          className="pr-refresh"
          disabled={loading}
          onClick={() => setRefreshKey(value => value + 1)}
        >
          <RefreshCw size={18} />
          Refresh
        </button>
      </div>

      {loading ? (
        <div className="cp-card cp-empty" role="status">
          Loading patient record…
        </div>
      ) : error ? (
        <div className="cp-card pr-error" role="alert">
          <AlertCircle size={22} />
          <span>{error}</span>
        </div>
      ) : patient && (
        <>
          <section className="cp-card pr-profile">
            <div className="pr-profile-header">
              <div className="pr-avatar">
                <UserRound size={30} />
              </div>

              <div>
                <h2>
                  {patient.first_name} {patient.last_name}
                </h2>
                <p>Patient ID: {patient.patient_id}</p>
              </div>

              <StatusBadge value={patient.account_status} />
            </div>

            <div className="pr-profile-grid">
              <RecordField
                label="Date of birth"
                value={formatDate(patient.date_of_birth, true)}
              />

              <RecordField
                label="Email address"
                value={patient.email}
              />

              <RecordField
                label="Phone number"
                value={patient.phone}
              />

              <RecordField
                label="Registered on (UTC)"
                value={formatDate(patient.created_at, true)}
              />

              <RecordField
                label="Assigned clinician"
                value={referenceLabel(patient.clinician_id, patient.clinician_name, 'Unavailable')}
              />

              <RecordField
                label="Account status"
                value={formatLabel(patient.account_status)}
              />
            </div>
          </section>
          <ExpandableSection
            key={`vitals-section-${patientId}`}
            title="Vital Readings & Trends"
            icon={Activity}
          >
            <PatientVitals
              key={`vitals-${patientId}`}
              token={token}
              patientId={patientId}
              refreshKey={refreshKey}
            />
          </ExpandableSection>

          <ExpandableSection
            key={`devices-section-${patientId}`}
            title="Devices & Status History"
            icon={Smartphone}
          >
            <PatientDevices
              key={`devices-${patientId}`}
              token={token}
              patientId={patientId}
              refreshKey={refreshKey}
            />
          </ExpandableSection>

          <ExpandableSection
            key={`monitoring-section-${patientId}`}
            title="Monitoring Plan & Schedules"
            icon={CalendarCheck}
          >
            <PatientMonitoring
              key={`monitoring-${patientId}`}
              token={token}
              patientId={patientId}
              refreshKey={refreshKey}
            />
          </ExpandableSection>

          <ExpandableSection
            key={`history-section-${patientId}`}
            title="Clinical History"
            icon={ClipboardList}
          >
            <ClinicalHistory
              key={patientId}
              token={token}
              patientId={patientId}
              refreshKey={refreshKey}
            />
          </ExpandableSection>
        </>
      )}
    </section>
  );
}
