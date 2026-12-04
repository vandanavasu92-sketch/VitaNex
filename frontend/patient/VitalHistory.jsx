
import React, { useEffect, useRef, useState } from 'react';
import { patientApi } from '../shared/patientApi';
import { formatLabel } from '../shared/vitalRules';
import './patient.css';

const PAGE_SIZE = 50;

function formatDate(value) {
  if (!value) return '—';
  return new Date(value).toLocaleString();
}

function formatRecordedDate(value) {
  if (!value) return '—';

  return new Date(value).toLocaleString([], {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  });
}

function formatReceivedTime(value) {
  if (!value) return '—';

  return new Date(value).toLocaleTimeString([], {
    hour: 'numeric',
    minute: '2-digit',
  });
}

function formatReading(reading) {
  switch (Number(reading.vital_type_id)) {
    case 1:
      return `${reading.systolic ?? '—'}/${reading.diastolic ?? '—'} mmHg`;

    case 8:
      return `${reading.total_steps ?? '—'} steps`;

    case 9:
      return `${reading.duration_minutes ?? '—'} minutes`;

    default:
      return [
        reading.raw_value ?? reading.numeric_value ?? '—',
        reading.canonical_unit,
      ].filter(Boolean).join(' ');
  }
}

export default function VitalHistory({ token }) {
  const [vitalTypes, setVitalTypes] = useState([]);
  const [vitalType, setVitalType] = useState('');
  const [dateRange, setDateRange] = useState('7');

  const [items, setItems] = useState([]);
  const [nextCursor, setNextCursor] = useState(null);
  const [hasMore, setHasMore] = useState(false);

  const [currentPage, setCurrentPage] = useState(1);
  const [pageCursors, setPageCursors] = useState([null]);

  const [loading, setLoading] = useState(true);
  const [loadingPage, setLoadingPage] = useState(false);
  const [error, setError] = useState('');
  const [catalogError, setCatalogError] = useState('');

  const [selectedId, setSelectedId] = useState(null);
  const [detail, setDetail] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState('');

  const [query, setQuery] = useState({});
  const [retry, setRetry] = useState(0);

  const tableRef = useRef(null);
  const requestVersion = useRef(0);
  const pageRequestPending = useRef(false);

  // Load the measurement catalog.

  useEffect(() => {
    let active = true;

    setVitalTypes([]);
    setCatalogError('');

    patientApi.vitalTypes(token)
      .then((data) => {
        if (active) setVitalTypes(data);
      })
      .catch((err) => {
        if (active) setCatalogError(err.message);
      });

    return () => {
      active = false;
    };
  }, [token]);

  // Load the first page whenever filters change.

  useEffect(() => {
    let active = true;
    const version = ++requestVersion.current;

    pageRequestPending.current = false;

    const params = {
      limit: PAGE_SIZE,
    };

    if (vitalType) {
      params.vital_type_id = Number(vitalType);
    }

    if (dateRange !== 'all') {
      params.recorded_from = new Date(
        Date.now() - Number(dateRange) * 86400000
      ).toISOString();
    }

    setQuery(params);
    setItems([]);
    setNextCursor(null);
    setHasMore(false);

    setCurrentPage(1);
    setPageCursors([null]);

    setSelectedId(null);
    setDetail(null);
    setDetailError('');

    setError('');
    setLoading(true);
    setLoadingPage(false);

    patientApi.vitalHistory(token, params)
      .then((data) => {
        if (!active || version !== requestVersion.current) {
          return;
        }

        setItems(data.items);
        setHasMore(data.has_more);
        setNextCursor(data.next_cursor);
      })
      .catch((err) => {
        if (active && version === requestVersion.current) {
          setError(err.message);
        }
      })
      .finally(() => {
        if (active && version === requestVersion.current) {
          setLoading(false);
        }
      });

    return () => {
      active = false;
      requestVersion.current += 1;
    };
  }, [token, vitalType, dateRange, retry]);

  // Reset the table scroll position after navigation.

  useEffect(() => {
    if (tableRef.current) {
      tableRef.current.scrollTop = 0;
    }
  }, [currentPage, vitalType, dateRange, items]);

  // Load details for the selected reading.

  useEffect(() => {
    if (selectedId === null) {
      setDetail(null);
      setDetailLoading(false);
      setDetailError('');
      return;
    }

    let active = true;

    setDetail(null);
    setDetailError('');
    setDetailLoading(true);

    patientApi.vitalDetail(token, selectedId)
      .then((data) => {
        if (active) setDetail(data);
      })
      .catch((err) => {
        if (active) setDetailError(err.message);
      })
      .finally(() => {
        if (active) setDetailLoading(false);
      });

    return () => {
      active = false;
    };
  }, [token, selectedId]);

  // Retrieve a specific page using its saved cursor.

  async function loadPage(targetPage, cursor) {
    if (
      loading ||
      loadingPage ||
      pageRequestPending.current ||
      targetPage < 1
    ) {
      return;
    }

    pageRequestPending.current = true;

    const version = ++requestVersion.current;

    setLoadingPage(true);
    setError('');

    try {
      const params = { ...query };

      if (cursor !== null && cursor !== undefined) {
        params.cursor = cursor;
      }

      const data = await patientApi.vitalHistory(
        token,
        params
      );

      if (version !== requestVersion.current) {
        return;
      }

      setItems(data.items);
      setHasMore(data.has_more);
      setNextCursor(data.next_cursor);
      setCurrentPage(targetPage);

      setPageCursors((previous) => {
        const updated = previous.slice(0, targetPage);

        updated[targetPage - 1] = cursor;

        return updated;
      });

      setSelectedId(null);
      setDetail(null);
      setDetailError('');
    } catch (err) {
      if (version === requestVersion.current) {
        setError(err.message);
      }
    } finally {
      if (version === requestVersion.current) {
        pageRequestPending.current = false;
        setLoadingPage(false);
      }
    }
  }

  function goToNextPage() {
    if (!hasMore || !nextCursor || loadingPage) {
      return;
    }

    loadPage(currentPage + 1, nextCursor);
  }

  function goToPreviousPage() {
    if (currentPage <= 1 || loadingPage) {
      return;
    }

    const previousCursor =
      pageCursors[currentPage - 2];

    if (previousCursor === undefined) {
      return;
    }

    loadPage(currentPage - 1, previousCursor);
  }

  const firstRecord = items.length
    ? (currentPage - 1) * PAGE_SIZE + 1
    : 0;

  const lastRecord = items.length
    ? firstRecord + items.length - 1
    : 0;

  return (
    <main className="vp-page vp-history-page">

      <header className="vp-heading">
        <p className="vp-eyebrow">VitaNex</p>

        <h1>Reading history</h1>

        <p className="vp-sub">
          Your recent monitoring readings.
        </p>
      </header>

      <section className="vp-panel">
        <h2>Recent measurements</h2>

        <div className="vp-history-filters">

          <div className="vp-field">
            <label htmlFor="history-vital-type">
              Measurement
            </label>

            <select
              id="history-vital-type"
              value={vitalType}
              disabled={loadingPage}
              onChange={(event) =>
                setVitalType(event.target.value)
              }
            >
              <option value="">All readings</option>

              {vitalTypes.map((type) => (
                <option
                  key={type.vital_type_id}
                  value={type.vital_type_id}
                >
                  {type.vital_name}
                </option>
              ))}
            </select>
          </div>

          <div className="vp-field">
            <label htmlFor="history-date-range">
              Date range
            </label>

            <select
              id="history-date-range"
              value={dateRange}
              disabled={loadingPage}
              onChange={(event) =>
                setDateRange(event.target.value)
              }
            >
              <option value="1">Last 24 hours</option>
              <option value="7">Last 7 days</option>
              <option value="31">Last 31 days</option>
              <option value="all">All dates</option>
            </select>
          </div>

        </div>

        {catalogError && (
          <p className="vp-error" role="alert">
            Unable to load measurement types: {catalogError}
          </p>
        )}

        {error && (
          <div className="vp-error" role="alert">
            <p>{error}</p>

            {!items.length && (
              <button
                type="button"
                className="vp-btn vp-btn-secondary"
                onClick={() =>
                  setRetry((value) => value + 1)
                }
              >
                Retry
              </button>
            )}
          </div>
        )}

        {loading ? (
          <p role="status">
            Loading your readings...
          </p>
        ) : items.length === 0 ? (
          !error && (
            <p className="vp-note">
              No readings found for the selected filters.
            </p>
          )
        ) : (
          <>
            <div
              className="vp-history-table-wrap"
              ref={tableRef}
              aria-busy={loadingPage}
            >
              <table className="vp-table vp-history-table">

                <thead>
                  <tr>
                    <th>Reading</th>
                    <th>Value</th>
                    <th>Recorded</th>
                    <th>Received</th>
                    <th>Source</th>
                  </tr>
                </thead>

                <tbody>
                  {items.map((reading) => (
                    <tr
                      key={reading.reading_id}
                      onClick={() => {
                        if (!loadingPage) {
                          setSelectedId(reading.reading_id);
                        }
                      }}
                      style={
                        selectedId === reading.reading_id
                          ? {
                              background: 'var(--vp-teal-soft)',
                            }
                          : undefined
                      }
                    >
                      <td>
                        <button
                          type="button"
                          className="vp-history-reading-link"
                          disabled={loadingPage}
                          aria-label={`View details for ${
                            reading.vital_name
                          }, recorded ${
                            formatDate(reading.recorded_at)
                          }`}
                          onClick={(event) => {
                            event.stopPropagation();

                            setSelectedId(reading.reading_id);
                          }}
                        >
                          {reading.vital_name}
                        </button>
                      </td>

                      <td>
                        {formatReading(reading)}
                      </td>

                      <td>
                        {formatRecordedDate(
                          reading.recorded_at
                        )}
                      </td>

                      <td>
                        {formatReceivedTime(
                          reading.received_at
                        )}
                      </td>

                      <td>
                        {reading.source === 'DEVICE'
                          ? 'Device'
                          : formatLabel(reading.source || '')}
                      </td>
                    </tr>
                  ))}
                </tbody>

              </table>
            </div>

            <div className="vp-history-pagination">

              <span aria-live="polite">
                Showing {firstRecord}–{lastRecord} readings
              </span>

              <div
                className="vp-history-page-controls"
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  flexWrap: 'wrap',
                  gap: '10px',
                }}
              >
                <button
                  type="button"
                  className="vp-btn vp-btn-secondary"
                  disabled={
                    currentPage === 1 || loadingPage
                  }
                  onClick={goToPreviousPage}
                >
                  ← Previous
                </button>

                <span>
                  Page {currentPage}
                </span>

                <button
                  type="button"
                  className="vp-btn vp-btn-secondary"
                  disabled={
                    !hasMore || !nextCursor || loadingPage
                  }
                  onClick={goToNextPage}
                >
                  Next →
                </button>
              </div>

            </div>

            {loadingPage && (
              <p className="vp-sub" role="status">
                Loading readings...
              </p>
            )}
          </>
        )}
      </section>

      {selectedId !== null && (
        <section className="vp-panel">

          <h2>Reading details</h2>

          <button
            type="button"
            className="vp-link"
            onClick={() => setSelectedId(null)}
          >
            Close details
          </button>

          {detailLoading && (
            <p role="status">
              Loading reading details...
            </p>
          )}

          {detailError && (
            <p className="vp-error" role="alert">
              {detailError}
            </p>
          )}

          {detail && (
            <>
              <table className="vp-table">
                <tbody>

                  <tr>
                    <th>Measurement</th>
                    <td>{detail.vital_name}</td>
                  </tr>

                  <tr>
                    <th>Value</th>
                    <td>{formatReading(detail)}</td>
                  </tr>

                  <tr>
                    <th>Recorded at</th>
                    <td>{formatDate(detail.recorded_at)}</td>
                  </tr>

                  <tr>
                    <th>Received at</th>
                    <td>{formatDate(detail.received_at)}</td>
                  </tr>

                  <tr>
                    <th>Source</th>
                    <td>
                      {formatLabel(detail.source || '')}
                    </td>
                  </tr>

                  <tr>
                    <th>Quality status</th>
                    <td>
                      {detail.quality_status
                        ? formatLabel(detail.quality_status)
                        : '—'}
                    </td>
                  </tr>

                  {detail.device_id != null && (
                    <tr>
                      <th>Device ID</th>
                      <td>{detail.device_id}</td>
                    </tr>
                  )}

                  {detail.original_unit && (
                    <tr>
                      <th>Original unit</th>
                      <td>{detail.original_unit}</td>
                    </tr>
                  )}

                  {detail.activity_date && (
                    <tr>
                      <th>Activity date</th>
                      <td>{detail.activity_date}</td>
                    </tr>
                  )}

                  {detail.activity_type && (
                    <tr>
                      <th>Activity type</th>
                      <td>
                        {formatLabel(detail.activity_type)}
                      </td>
                    </tr>
                  )}

                  {detail.completeness_status && (
                    <tr>
                      <th>Completeness</th>
                      <td>
                        {formatLabel(
                          detail.completeness_status
                        )}
                      </td>
                    </tr>
                  )}

                  {detail.sleep_start && (
                    <tr>
                      <th>Sleep start</th>
                      <td>{formatDate(detail.sleep_start)}</td>
                    </tr>
                  )}

                  {detail.sleep_end && (
                    <tr>
                      <th>Sleep end</th>
                      <td>{formatDate(detail.sleep_end)}</td>
                    </tr>
                  )}

                  {detail.session_type && (
                    <tr>
                      <th>Session type</th>
                      <td>
                        {formatLabel(detail.session_type)}
                      </td>
                    </tr>
                  )}

                </tbody>
              </table>

              <h3>Reading context</h3>

              {detail.contexts?.length ? (
                <table className="vp-table">
                  <tbody>
                    {detail.contexts.map((context) => (
                      <tr key={context.context_type}>
                        <th>
                          {formatLabel(context.context_type)}
                        </th>

                        <td>
                          {formatLabel(context.context_value)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : (
                <p>
                  No additional reading context recorded.
                </p>
              )}
            </>
          )}

        </section>
      )}

      <footer className="vp-footer">
        VitaNex • Demonstration only • Not for emergencies.
        Seek immediate medical help for severe symptoms.
      </footer>

    </main>
  );
}
