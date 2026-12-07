import React, { useEffect, useMemo, useState } from 'react';
import {
  CalendarDays,
  ClipboardList,
  Clock,
  CheckCircle2,
  AlertCircle,
  XCircle,
  RefreshCw,
  Plus,
  ChevronLeft,
  ChevronRight,
  UserRound,
} from 'lucide-react';

import { clinicalApi } from '../shared/clinicalApi';
import { patientApi } from '../shared/patientApi';
import './followups.css';

const PAGE_SIZE = 10;
const FETCH_SIZE = 500;

const FOLLOWUP_LABELS = {
  PATIENT_CALL: 'Patient call',
  REMEASURE: 'Repeat measurement',
  MEDICATION_REVIEW: 'Medication review',
  APPOINTMENT: 'Appointment',
  DEVICE_CHECK: 'Device check',
  OTHER: 'Other follow-up',
};

const FILTERS = [
  { value: 'ALL', label: 'All follow-ups' },
  { value: 'OPEN', label: 'Open' },
  { value: 'OVERDUE', label: 'Overdue' },
  { value: 'COMPLETED', label: 'Completed' },
  { value: 'CANCELLED', label: 'Cancelled' },
];

function formatDate(value) {
  if (!value) return '—';

  const date = new Date(value);

  if (Number.isNaN(date.getTime())) return '—';

  return date.toLocaleDateString(undefined, {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  });
}

function isOverdue(followup) {
  return (
    followup.status === 'OPEN' &&
    followup.is_overdue === true
  );
}

function getStatusLabel(followup) {
  if (isOverdue(followup)) return 'Overdue';

  const labels = {
    OPEN: 'Open',
    COMPLETED: 'Completed',
    CANCELLED: 'Cancelled',
  };

  return labels[followup.status] || followup.status;
}

async function fetchAllFollowUps(token, isActive) {
  const records = [];
  let offset = 0;

  while (isActive()) {
    const batch = await clinicalApi.myFollowUps(token, {
      limit: FETCH_SIZE,
      offset,
    });

    if (!isActive()) return [];

    if (!Array.isArray(batch)) {
      throw new Error('Invalid follow-up response.');
    }

    records.push(...batch);

    if (batch.length < FETCH_SIZE) break;

    offset += FETCH_SIZE;
  }

  return records;
}

export default function PatientClinical({
  token,
  onAddReading,
}) {
  const [followUps, setFollowUps] = useState([]);
  const [profile, setProfile] = useState(null);
  const [filter, setFilter] = useState('ALL');
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [profileError, setProfileError] = useState('');
  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => {
    if (!token) return;

    let active = true;
    const controller = new AbortController();

    setLoading(true);
    setError('');
    setProfileError('');

    async function loadFollowUps() {
      try {
        const records = await fetchAllFollowUps(
          token,
          () => active
        );

        if (active) {
          setFollowUps(records);
          setPage(1);
        }
      } catch (err) {
        if (active) {
          setFollowUps([]);
          setError(
            err.message || 'Unable to load follow-ups.'
          );
        }
      } finally {
        if (active) setLoading(false);
      }
    }

    async function loadProfile() {
      try {
        const result = await patientApi.profile(
          token,
          controller.signal
        );

        if (active) setProfile(result);
      } catch (err) {
        if (active && err.name !== 'AbortError') {
          setProfile(null);
          setProfileError(
            'Currently assigned clinician information is unavailable.'
          );
        }
      }
    }

    loadFollowUps();
    loadProfile();

    return () => {
      active = false;
      controller.abort();
    };
  }, [token, refreshKey]);

  const counts = useMemo(() => ({
    open: followUps.filter(
      (f) => f.status === 'OPEN'
    ).length,

    overdue: followUps.filter(isOverdue).length,

    completed: followUps.filter(
      (f) => f.status === 'COMPLETED'
    ).length,

    cancelled: followUps.filter(
      (f) => f.status === 'CANCELLED'
    ).length,
  }), [followUps]);

  const filteredFollowUps = useMemo(() => {
    if (filter === 'ALL') return followUps;

    if (filter === 'OVERDUE') {
      return followUps.filter(isOverdue);
    }

    return followUps.filter(
      (f) => f.status === filter
    );
  }, [followUps, filter]);

  const totalPages = Math.max(
    1,
    Math.ceil(filteredFollowUps.length / PAGE_SIZE)
  );

  const currentPage = Math.min(page, totalPages);

  const startIndex = (currentPage - 1) * PAGE_SIZE;

  const visibleFollowUps = filteredFollowUps.slice(
    startIndex,
    startIndex + PAGE_SIZE
  );

  const clinicianName = [
    profile?.clinician_first_name,
    profile?.clinician_last_name,
  ].filter(Boolean).join(' ');

  const summaryCards = [
    {
      label: 'Open follow-ups',
      value: counts.open,
      icon: ClipboardList,
      variant: 'open',
    },
    {
      label: 'Overdue',
      value: counts.overdue,
      icon: AlertCircle,
      variant: 'overdue',
    },
    {
      label: 'Completed',
      value: counts.completed,
      icon: CheckCircle2,
      variant: 'completed',
    },
    {
      label: 'Cancelled',
      value: counts.cancelled,
      icon: XCircle,
      variant: 'cancelled',
    },
  ];

  function changeFilter(value) {
    setFilter(value);
    setPage(1);
  }

  function refresh() {
    setRefreshKey((previous) => previous + 1);
  }

  return (
    <section className="pf-page">
      <header className="pf-header">
        <div>
          <h1>My Follow-ups</h1>
          <p>
            View your assigned care activities,
            upcoming deadlines and follow-up history.
          </p>
        </div>

        <button
          type="button"
          className="pf-refresh"
          onClick={refresh}
          disabled={loading}
        >
          <RefreshCw size={16} aria-hidden="true" />
          Refresh
        </button>
      </header>

      {clinicianName && (
        <section className="pf-clinician">
          <UserRound size={24} aria-hidden="true" />

          <div>
            <span>Currently assigned clinician</span>
            <strong>{clinicianName}</strong>

            {profile?.clinician_specialty && (
              <small>
                {profile.clinician_specialty}
              </small>
            )}
          </div>
        </section>
      )}

      {profileError && (
        <p className="pf-muted" role="status">
          {profileError}
        </p>
      )}

      {loading ? (
        <div className="pf-state" role="status">
          <RefreshCw size={24} aria-hidden="true" />
          <p>Loading your follow-ups...</p>
        </div>
      ) : error ? (
        <div className="pf-state pf-error" role="alert">
          <AlertCircle size={24} aria-hidden="true" />
          <p>{error}</p>

          <button
            type="button"
            className="pf-refresh"
            onClick={refresh}
          >
            Try again
          </button>
        </div>
      ) : (
        <>
          <section
            className="pf-summary"
            aria-label="Follow-up summary"
          >
            {summaryCards.map((card) => {
              const Icon = card.icon;

              return (
                <article
                  key={card.variant}
                  className={`pf-summary-card pf-${card.variant}`}
                >
                  <div className="pf-summary-icon">
                    <Icon size={21} aria-hidden="true" />
                  </div>

                  <div>
                    <span>{card.label}</span>
                    <strong>{card.value}</strong>
                  </div>
                </article>
              );
            })}
          </section>

          <section className="pf-list-panel">
            <div className="pf-list-header">
              <h2>Assigned follow-ups</h2>

              <span className="pf-muted">
                {filteredFollowUps.length} follow-up(s)
              </span>
            </div>

            <div
              className="pf-filters"
              role="group"
              aria-label="Filter follow-ups"
            >
              {FILTERS.map((item) => (
                <button
                  key={item.value}
                  type="button"
                  className={
                    filter === item.value
                      ? 'pf-filter pf-filter-active'
                      : 'pf-filter'
                  }
                  aria-pressed={filter === item.value}
                  onClick={() => changeFilter(item.value)}
                >
                  {item.label}
                </button>
              ))}
            </div>

            {visibleFollowUps.length === 0 ? (
              <div className="pf-state">
                <ClipboardList
                  size={32}
                  aria-hidden="true"
                />

                <h3>No follow-ups found</h3>

                <p>
                  {filter === 'ALL'
                    ? 'You do not have any assigned follow-ups.'
                    : 'No follow-ups match the selected filter.'}
                </p>
              </div>
            ) : (
              <div className="pf-list">
                {visibleFollowUps.map((followup) => {
                  const overdue = isOverdue(followup);

                  const statusClass = overdue
                    ? 'overdue'
                    : followup.status.toLowerCase();

                  return (
                    <article
                      key={followup.followup_id}
                      className="pf-followup-card"
                    >
                      <div className="pf-card-heading">
                        <div>
                          <h3>
                            {FOLLOWUP_LABELS[
                              followup.followup_type
                            ] || followup.followup_type}
                          </h3>

                          <small className="pf-muted">
                            Follow-up #{followup.followup_id}
                          </small>
                        </div>

                        <span
                          className={`pf-status pf-status-${statusClass}`}
                        >
                          {getStatusLabel(followup)}
                        </span>
                      </div>

                      <p className="pf-description">
                        {followup.description}
                      </p>

                      <div className="pf-dates">
                        <div className="pf-date">
                          <CalendarDays
                            size={17}
                            aria-hidden="true"
                          />

                          <div>
                            <span>Assigned date</span>
                            <strong>
                              {formatDate(
                                followup.assigned_at
                              )}
                            </strong>
                          </div>
                        </div>

                        <div className="pf-date">
                          <Clock
                            size={17}
                            aria-hidden="true"
                          />

                          <div>
                            <span>Due date</span>
                            <strong>
                              {formatDate(
                                followup.due_at
                              )}
                            </strong>
                          </div>
                        </div>

                        {followup.completed_at && (
                          <div className="pf-date">
                            <CheckCircle2
                              size={17}
                              aria-hidden="true"
                            />

                            <div>
                              <span>Completed date</span>
                              <strong>
                                {formatDate(
                                  followup.completed_at
                                )}
                              </strong>
                            </div>
                          </div>
                        )}
                      </div>

                      {overdue && (
                        <p className="pf-overdue-message">
                          <AlertCircle
                            size={15}
                            aria-hidden="true"
                          />
                          This open follow-up is past
                          its due date.
                        </p>
                      )}

                      {followup.status === 'OPEN' &&
                        followup.followup_type === 'REMEASURE' &&
                        typeof onAddReading === 'function' && (
                          <div className="pf-card-actions">
                            <button
                              type="button"
                              className="pf-primary-button"
                              onClick={onAddReading}
                            >
                              <Plus
                                size={17}
                                aria-hidden="true"
                              />
                              Add Reading
                            </button>
                          </div>
                        )}
                    </article>
                  );
                })}
              </div>
            )}

            {filteredFollowUps.length > 0 && (
              <footer className="pf-pagination">
                <span>
                  Showing {startIndex + 1}–
                  {Math.min(
                    startIndex + PAGE_SIZE,
                    filteredFollowUps.length
                  )} of {filteredFollowUps.length}
                </span>

                <div className="pf-pagination-controls">
                  <button
                    type="button"
                    aria-label="Previous page"
                    disabled={currentPage <= 1}
                    onClick={() =>
                      setPage(currentPage - 1)
                    }
                  >
                    <ChevronLeft size={18} />
                  </button>

                  <span>
                    Page {currentPage} of {totalPages}
                  </span>

                  <button
                    type="button"
                    aria-label="Next page"
                    disabled={currentPage >= totalPages}
                    onClick={() =>
                      setPage(currentPage + 1)
                    }
                  >
                    <ChevronRight size={18} />
                  </button>
                </div>
              </footer>
            )}
          </section>
        </>
      )}
    </section>
  );
}