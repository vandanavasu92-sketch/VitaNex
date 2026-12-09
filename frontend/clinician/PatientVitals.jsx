import { referenceLabel } from '../shared/clinicalPresentation.js';

import React, { useEffect, useState } from 'react';
import {
  Activity,
  RefreshCw,
  AlertCircle,
  ChevronLeft,
  ChevronRight,
  X,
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
} from 'recharts';

import { clinicalApi } from '../shared/clinicalApi.js';
import './patientVitals.css';

const PAGE_SIZE = 10;
const FETCH_SIZE = 100;

const MAX_CHART_GAP_MS =
  7 * 24 * 60 * 60 * 1000;

function formatLabel(value) {
  if (value == null || value === '') return 'Not provided';

  return String(value)
    .toLowerCase()
    .replaceAll('_', ' ')
    .replace(/\b\w/g, char => char.toUpperCase());
}

function formatDate(value) {
  if (!value) return 'Not provided';

  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return 'Not available';
  }

  return new Intl.DateTimeFormat('en-US', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    timeZone: 'UTC',
    timeZoneName: 'short',
  }).format(date);
}

function formatChartDate(value) {
  return new Intl.DateTimeFormat('en-US', {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    timeZone: 'UTC',
  }).format(new Date(value));
}

function numericValue(value) {
  if (value == null || value === '') return null;

  const number = Number(value);

  return Number.isFinite(number) ? number : null;
}

function insertChartGaps(points) {
  const result = [];

  points.forEach((point, index) => {
    const previous = points[index - 1];

    if (
      previous &&
      point.timestamp - previous.timestamp > MAX_CHART_GAP_MS
    ) {
      result.push({
        timestamp:
          previous.timestamp +
          (point.timestamp - previous.timestamp) / 2,
        readingId: null,
        systolic: null,
        diastolic: null,
        value: null,
        isGap: true,
      });
    }

    result.push(point);
  });

  return result;
}

function measurementValue(reading) {
  switch (Number(reading.vital_type_id)) {
    case 1:
      return reading.systolic != null &&
        reading.diastolic != null
        ? `${reading.systolic}/${reading.diastolic}`
        : 'Not available';

    case 8:
      return reading.total_steps ?? 'Not available';

    case 9:
      return reading.duration_minutes ?? 'Not available';

    default:
      return reading.numeric_value ?? 'Not available';
  }
}

function DetailField({ label, value }) {
  return (
    <div className="pv-detail-field">
      <span>{label}</span>
      <strong>{value ?? 'Not provided'}</strong>
    </div>
  );
}

function ReadingDetail({
  token,
  patientId,
  readingId,
  onClose,
}) {
  const [reading, setReading] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;

    clinicalApi
      .patientVitalDetail(token, patientId, readingId)
      .then(data => {
        if (active) setReading(data);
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
  }, [token, patientId, readingId]);

  return (
    <section className="pv-reading-detail">
      <div className="pv-heading">
        <div>
          <h3>Reading Details</h3>
          <p>Reading #{readingId}</p>
        </div>

        <button
          type="button"
          className="pv-button"
          aria-label="Close reading details"
          onClick={onClose}
        >
          <X size={18} />
          Close
        </button>
      </div>

      {loading ? (
        <div className="cp-empty" role="status">
          Loading reading details…
        </div>
      ) : error ? (
        <div className="pv-error" role="alert">
          <AlertCircle size={18} />
          {error}
        </div>
      ) : reading && (
        <>
          <div className="pv-detail-grid">
            <DetailField
              label="Vital type"
              value={reading.vital_name}
            />

            <DetailField
              label="Measurement"
              value={`${measurementValue(reading)} ${
                reading.canonical_unit || ''
              }`}
            />

            <DetailField
              label="Recorded at"
              value={formatDate(reading.recorded_at)}
            />

            <DetailField
              label="Received at"
              value={formatDate(reading.received_at)}
            />

            <DetailField
              label="Source"
              value={formatLabel(reading.source)}
            />

            <DetailField
              label="Quality status"
              value={formatLabel(reading.quality_status)}
            />

            <DetailField
              label="Device ID"
              value={referenceLabel(reading.device_id, reading.device_name)}
            />

            <DetailField
              label="Original unit"
              value={reading.original_unit}
            />

            {reading.raw_value != null && (
              <DetailField
                label="Raw value"
                value={
                  typeof reading.raw_value === 'object'
                    ? JSON.stringify(reading.raw_value)
                    : reading.raw_value
                }
              />
            )}

            {Number(reading.vital_type_id) === 1 && (
              <>
                <DetailField
                  label="Systolic"
                  value={reading.systolic}
                />

                <DetailField
                  label="Diastolic"
                  value={reading.diastolic}
                />
              </>
            )}

            {Number(reading.vital_type_id) === 8 && (
              <>
                <DetailField
                  label="Activity date"
                  value={reading.activity_date}
                />

                <DetailField
                  label="Completeness"
                  value={formatLabel(
                    reading.completeness_status
                  )}
                />

                <DetailField
                  label="Activity type"
                  value={formatLabel(reading.activity_type)}
                />
              </>
            )}

            {Number(reading.vital_type_id) === 9 && (
              <>
                <DetailField
                  label="Sleep start"
                  value={formatDate(reading.sleep_start)}
                />

                <DetailField
                  label="Sleep end"
                  value={formatDate(reading.sleep_end)}
                />

                <DetailField
                  label="Session type"
                  value={formatLabel(reading.session_type)}
                />

                <DetailField
                  label="Interruption details"
                  value={
                    reading.interruption_details == null
                      ? 'Not provided'
                      : JSON.stringify(
                          reading.interruption_details
                        )
                  }
                />
              </>
            )}
          </div>

          <div className="pv-context">
            <h3>Measurement Context</h3>

            {reading.contexts?.length > 0 ? (
              <div className="pv-detail-grid">
                {reading.contexts.map(context => (
                  <DetailField
                    key={context.context_type}
                    label={formatLabel(context.context_type)}
                    value={formatLabel(context.context_value)}
                  />
                ))}
              </div>
            ) : (
              <div className="cp-empty">
                No measurement context recorded.
              </div>
            )}
          </div>
        </>
      )}
    </section>
  );
}

export default function PatientVitals({
  token,
  patientId,
  refreshKey,
}) {
  const [types, setTypes] = useState([]);
  const [selectedType, setSelectedType] = useState('');
  const [catalogLoading, setCatalogLoading] = useState(true);
  const [catalogError, setCatalogError] = useState('');

  const [fromDate, setFromDate] = useState('');
  const [toDate, setToDate] = useState('');

  const [readings, setReadings] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const [page, setPage] = useState(0);
  const [retry, setRetry] = useState(0);
  const [selectedReading, setSelectedReading] = useState(null);

  useEffect(() => {
    let active = true;

    setCatalogLoading(true);
    setCatalogError('');

    clinicalApi
      .vitalTypes(token)
      .then(data => {
        if (!active) return;

        if (!Array.isArray(data)) {
          throw new Error('Unexpected vital catalog response.');
        }

        setTypes(data);

        setSelectedType(current => {
          if (
            data.some(
              item => String(item.vital_type_id) === current
            )
          ) {
            return current;
          }

          const preferred =
            data.find(item => Number(item.vital_type_id) === 1)
            || data[0];

          return preferred
            ? String(preferred.vital_type_id)
            : '';
        });
      })
      .catch(err => {
        if (active) setCatalogError(err.message);
      })
      .finally(() => {
        if (active) setCatalogLoading(false);
      });

    return () => {
      active = false;
    };
  }, [token, retry, refreshKey]);

  useEffect(() => {
    if (!selectedType) return;

    let active = true;

    setLoading(true);
    setError('');
    setReadings([]);
    setPage(0);
    setSelectedReading(null);

    async function loadReadings() {
      try {
        if (fromDate && toDate && fromDate > toDate) {
          throw new Error(
            'Start date must not be after end date.'
          );
        }

        const params = {
          vital_type_id: selectedType,
          limit: FETCH_SIZE,
        };

        if (fromDate) {
          params.recorded_from =
            new Date(`${fromDate}T00:00:00Z`).toISOString();
        }

        if (toDate) {
          const end = new Date(`${toDate}T00:00:00Z`);

          end.setUTCDate(end.getUTCDate() + 1);

          params.recorded_to = end.toISOString();
        }

        const records = new Map();
        const seenCursors = new Set();

        let cursor = null;

        while (true) {
          const data = await clinicalApi.patientVitals(
            token,
            patientId,
            {
              ...params,
              cursor,
            }
          );

          if (!active) return;

          if (!Array.isArray(data?.items)) {
            throw new Error(
              'Unexpected vital reading response.'
            );
          }

          data.items.forEach(item => {
            records.set(item.reading_id, item);
          });

          if (!data.has_more) break;

          if (
            !data.next_cursor ||
            seenCursors.has(data.next_cursor)
          ) {
            throw new Error(
              'Invalid vital history pagination response.'
            );
          }

          cursor = data.next_cursor;
          seenCursors.add(cursor);
        }

        const sorted = Array.from(records.values()).sort(
          (a, b) =>
            new Date(b.recorded_at).getTime() -
            new Date(a.recorded_at).getTime() ||
            b.reading_id - a.reading_id
        );

        if (active) setReadings(sorted);
      } catch (err) {
        if (active) setError(err.message);
      } finally {
        if (active) setLoading(false);
      }
    }

    loadReadings();

    return () => {
      active = false;
    };
  }, [
    token,
    patientId,
    selectedType,
    fromDate,
    toDate,
    retry,
    refreshKey,
  ]);

  const selectedVital = types.find(
    item => String(item.vital_type_id) === selectedType
  );

  const isBloodPressure = selectedType === '1';

  const isWellness =
    selectedType === '8' || selectedType === '9';

  const validReadings = readings.filter(
    item => item.quality_status === 'VALID'
  );

  const chartData = validReadings
    .map(item => ({
      readingId: item.reading_id,
      timestamp: new Date(item.recorded_at).getTime(),
      systolic: numericValue(item.systolic),
      diastolic: numericValue(item.diastolic),
      value: numericValue(
        selectedType === '8'
          ? item.total_steps
          : selectedType === '9'
            ? item.duration_minutes
            : item.numeric_value
      ),
    }))
    .filter(item =>
      Number.isFinite(item.timestamp) &&
      (
        isBloodPressure
          ? item.systolic != null &&
            item.diastolic != null
          : item.value != null
      )
    )
    .sort(
      (a, b) =>
        a.timestamp - b.timestamp ||
        a.readingId - b.readingId
    );

  const plotData = insertChartGaps(chartData);
  const latest = chartData.length
    ? chartData[chartData.length - 1]
    : null;

  const totalPages = Math.max(
    1,
    Math.ceil(readings.length / PAGE_SIZE)
  );

  const currentPage = Math.min(page, totalPages - 1);

  const visibleReadings = readings.slice(
    currentPage * PAGE_SIZE,
    (currentPage + 1) * PAGE_SIZE
  );

  const unit = selectedVital?.canonical_unit || '';

  return (
    <section className="cp-card pv-section">
      <div className="pv-heading">
        <div>
          <h2>
            <Activity size={22} />
            Vital Readings &amp; Trends
          </h2>

          <p>
            Review recorded measurements and historical
            trends for this patient.
          </p>
        </div>

        <button
          type="button"
          className="pv-button"
          disabled={catalogLoading || (loading && !!selectedType)}
          onClick={() => setRetry(value => value + 1)}
        >
          <RefreshCw size={17} />
          Refresh
        </button>
      </div>

      {catalogLoading ? (
        <div className="cp-empty" role="status">
          Loading vital types…
        </div>
      ) : catalogError ? (
        <div className="pv-error" role="alert">
          <AlertCircle size={18} />
          {catalogError}
        </div>
      ) : types.length === 0 ? (
        <div className="cp-empty">
          No vital types available.
        </div>
      ) : (
        <>
          <div className="pv-filters">
            <label>
              Vital type

              <select
                value={selectedType}
                onChange={event => {
                  setSelectedType(event.target.value);
                  setSelectedReading(null);
                  setPage(0);
                }}
              >
                {types.map(item => (
                  <option
                    key={item.vital_type_id}
                    value={item.vital_type_id}
                  >
                    {item.vital_name}
                  </option>
                ))}
              </select>
            </label>

            <label>
              From date (UTC)

              <input
                type="date"
                value={fromDate}
                onChange={event =>
                  setFromDate(event.target.value)
                }
              />
            </label>

            <label>
              To date (UTC)

              <input
                type="date"
                value={toDate}
                onChange={event =>
                  setToDate(event.target.value)
                }
              />
            </label>

            <button
              type="button"
              className="pv-button"
              onClick={() => {
                setFromDate('');
                setToDate('');
                setPage(0);
              }}
            >
              Clear dates
            </button>
          </div>

          <p className="pv-muted">
            {!fromDate && !toDate
              ? 'Showing all available dates.'
              : 'Showing readings within the selected UTC dates.'}
          </p>

          {isWellness && (
            <div className="pv-information">
              Wellness measurement — informational only.
              Not used for clinical alert rules.
            </div>
          )}

          {loading ? (
            <div className="cp-empty" role="status">
              Loading vital readings…
            </div>
          ) : error ? (
            <div className="pv-error" role="alert">
              <AlertCircle size={18} />
              {error}
            </div>
          ) : readings.length === 0 ? (
            <div className="cp-empty">
              No readings found for the selected filters.
            </div>
          ) : (
            <>
              <div className="pv-summary-grid">
                {isBloodPressure ? (
                  <>
                    <div className="pv-summary">
                      <span>Latest valid systolic</span>

                      <strong>
                        {latest?.systolic ?? '—'}
                        <small>{unit}</small>
                      </strong>
                    </div>

                    <div className="pv-summary">
                      <span>Latest valid diastolic</span>

                      <strong>
                        {latest?.diastolic ?? '—'}
                        <small>{unit}</small>
                      </strong>
                    </div>
                  </>
                ) : (
                  <div className="pv-summary">
                    <span>Latest valid measurement</span>

                    <strong>
                      {latest?.value ?? '—'}
                      <small>{unit}</small>
                    </strong>
                  </div>
                )}

                <div className="pv-summary">
                  <span>Total readings</span>
                  <strong>{readings.length}</strong>
                </div>

                <div className="pv-summary">
                  <span>Valid readings</span>
                  <strong>{validReadings.length}</strong>
                </div>
              </div>

              {latest && (
                <p className="pv-muted">
                  Latest plotted measurement:{' '}
                  {formatDate(latest.timestamp)}
                </p>
              )}

              <div className="pv-chart">
                <h3>{selectedVital?.vital_name} Trend</h3>

                <p className="pv-muted">
                    {chartData.length} valid measurements plotted.
                    All timestamps are UTC.
                    Lines are interrupted when consecutive plotted
                    measurements are more than seven days apart.
                    Gaps do not represent zero measurements.
                </p>

                {chartData.length === 0 ? (
                  <div className="cp-empty">
                    No valid numeric measurements to plot.
                  </div>
                ) : (
                  <>
                    {chartData.length === 1 && (
                      <p className="pv-muted">
                        Only one valid measurement is available.
                        A trend requires additional readings.
                      </p>
                    )}

                    <div className="pv-chart-container">
                      <ResponsiveContainer
                        width="100%"
                        height="100%"
                      >
                        <LineChart
                          data={plotData}
                          margin={{
                            top: 15,
                            right: 28,
                            bottom: 15,
                            left: 8,
                          }}
                        >
                          <CartesianGrid
                            strokeDasharray="3 3"
                            stroke="#e2e8f0"
                          />

                          <XAxis
                            dataKey="timestamp"
                            type="number"
                            scale="time"
                            domain={['dataMin', 'dataMax']}
                            tickFormatter={formatChartDate}
                            tick={{ fontSize: 11 }}
                            minTickGap={40}
                          />

                          <YAxis
                            tickFormatter={value => selectedType === '3' ? `${value}%` : value}
                            domain={selectedType === '3' ? [0, 100] : ['auto', 'auto']}
                            allowDataOverflow={selectedType === '3'}
                            tick={{ fontSize: 12 }}
                            width={60}
                          />

                          <Tooltip
                            labelFormatter={formatDate}
                            formatter={(value, name) => [
                              `${value} ${unit}`,
                              name,
                            ]}
                          />

                          <Legend />

                          {isBloodPressure ? (
                            <>
                              <Line
                                type="linear"
                                dataKey="systolic"
                                name="Systolic"
                                stroke="#0d9488"
                                strokeWidth={2}
                                dot={{ r: 3 }}
                                connectNulls={false}
                                isAnimationActive={false}
                              />

                              <Line
                                type="linear"
                                dataKey="diastolic"
                                name="Diastolic"
                                stroke="#64748b"
                                strokeWidth={2}
                                dot={{ r: 3 }}
                                connectNulls={false}
                                isAnimationActive={false}
                              />
                            </>
                          ) : (
                            <Line
                              type="linear"
                              dataKey="value"
                              name={selectedVital?.vital_name}
                              stroke="#0d9488"
                              strokeWidth={2}
                              dot={{ r: 3 }}
                              connectNulls={false}
                              isAnimationActive={false}
                            />
                          )}
                        </LineChart>
                      </ResponsiveContainer>
                    </div>
                  </>
                )}
              </div>

              <div className="pv-history">
                <h3>Reading History</h3>

                <p className="pv-muted">
                  Showing all reading quality statuses.
                  Select a reading to view its details.
                </p>

                <div className="pv-table-scroll">
                  <table className="pv-table">
                    <thead>
                      <tr>
                        <th>Reading ID</th>
                        <th>Recorded at (UTC)</th>
                        <th>Measurement</th>
                        <th>Source</th>
                        <th>Quality</th>
                        <th>Details</th>
                      </tr>
                    </thead>

                    <tbody>
                      {visibleReadings.map(reading => (
                        <React.Fragment key={reading.reading_id}>
                          <tr>
                            <td>#{reading.reading_id}</td>

                            <td>
                              {formatDate(reading.recorded_at)}
                            </td>

                            <td>
                              <strong>
                                {measurementValue(reading)}
                              </strong>
                              {' '}
                              {reading.canonical_unit}
                            </td>

                            <td>
                              {formatLabel(reading.source)}
                            </td>

                            <td>
                              <span
                                className={
                                  reading.quality_status === 'VALID'
                                    ? 'pv-quality pv-quality-valid'
                                    : 'pv-quality'
                                }
                              >
                                {formatLabel(
                                  reading.quality_status
                                )}
                              </span>
                            </td>

                            <td>
                              <button
                                type="button"
                                className="pv-button pv-detail-button"
                                aria-expanded={
                                  selectedReading ===
                                  reading.reading_id
                                }
                                onClick={() =>
                                  setSelectedReading(current =>
                                    current === reading.reading_id
                                      ? null
                                      : reading.reading_id
                                  )
                                }
                              >
                                {selectedReading ===
                                reading.reading_id
                                  ? 'Hide details'
                                  : 'View details'}
                              </button>
                            </td>
                          </tr>

                          {selectedReading === reading.reading_id && (
                            <tr className="pv-expanded-row">
                              <td colSpan={6}>
                                <ReadingDetail
                                  key={reading.reading_id}
                                  token={token}
                                  patientId={patientId}
                                  readingId={reading.reading_id}
                                  onClose={() => setSelectedReading(null)}
                                />
                              </td>
                            </tr>
                          )}
                        </React.Fragment>
                      ))}
                    </tbody>
                  </table>
                </div>

                <div className="pv-pagination">
                  <span>
                    Showing {currentPage * PAGE_SIZE + 1}–
                    {Math.min(
                      (currentPage + 1) * PAGE_SIZE,
                      readings.length
                    )}{' '}
                    of {readings.length} readings
                  </span>

                  <div>
                    <button
                      type="button"
                      className="pv-button"
                      disabled={currentPage === 0}
                      onClick={() => {
                        setSelectedReading(null);
                        setPage(currentPage - 1);
                      }}
                    >
                      <ChevronLeft size={16} />
                      Previous
                    </button>

                    <span>
                      Page {currentPage + 1} of {totalPages}
                    </span>

                    <button
                      type="button"
                      className="pv-button"
                      disabled={
                        currentPage >= totalPages - 1
                      }
                      onClick={() => {
                        setSelectedReading(null);
                        setPage(currentPage + 1);
                      }}
                    >
                      Next
                      <ChevronRight size={16} />
                    </button>
                  </div>
                </div>
              </div>

            </>
          )}
        </>
      )}
    </section>
  );
}
