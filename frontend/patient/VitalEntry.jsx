import React, { useEffect, useState, useId } from 'react';
import { patientApi } from '../shared/patientApi';
import {
  getCompatibleDevices,
  getReadingContexts,
  formatLabel,
  STEP_COMPLETENESS,
  STEP_ACTIVITY_TYPES,
  SLEEP_SESSION_TYPES,
  GLUCOSE_RAW_VALUES,
  SCALAR_MEASUREMENT_LIMITS,
  BP_MEASUREMENT_LIMITS,
  STEP_MEASUREMENT_LIMITS,
  SLEEP_DURATION_LIMITS,
} from '../shared/vitalRules';

import './patient.css';

function localDateTime() {
  const now = new Date();
  return new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}

function utcDate(now = new Date()) {
  return now.toISOString().slice(0, 10);
}

function rangeText({ min, max, unit }) {
  return `${min}–${max} ${unit}`;
}

function numberAttributes({ min, max, step }) {
  return { type: 'number', min, max, step, required: true };
}

function initialForm() {
  return {
    vitalTypeId: '1',
    recordedAt: localDateTime(),
    source: 'MANUAL',
    deviceId: '',
    numericValue: '',
    glucoseMode: 'NUMERIC',
    rawValue: '',
    systolic: '',
    diastolic: '',
    activityDate: utcDate(),
    totalSteps: '',
    completenessStatus: 'COMPLETE',
    activityType: '',
    sleepStart: '',
    sleepEnd: '',
    sessionType: '',
    contexts: {},
  };
}

function validateForm(form, now = new Date()) {
  const vitalTypeId = Number(form.vitalTypeId);
  const errors = {};

  function measurement(field, label, limits) {
    const value = Number(form[field]);
    const integer = limits.step === 1;
    if (!form[field]) {
      errors[field] = `${label} is required.`;
    } else if (!Number.isFinite(value) || value < limits.min || value > limits.max) {
      errors[field] = `${label} must be within the supported range of ${rangeText(limits)}.`;
    } else if (integer ? !Number.isInteger(value) : !/^\d+(\.\d{1,2})?$/.test(form[field])) {
      errors[field] = integer ? `${label} must be a whole number.`
        : `${label} must have at most two decimal places.`;
    }
  }

  function timestamp(field, label) {
    const value = new Date(form[field]).getTime();
    if (!form[field] || !Number.isFinite(value)) {
      errors[field] = `${label} is required.`;
    } else if (value > now.getTime()) {
      errors[field] = `${label} cannot be in the future.`;
    }
    return value;
  }

  timestamp('recordedAt', 'Measurement time');
  if (form.source === 'DEVICE' && !form.deviceId) {
    errors.deviceId = 'Please select a compatible device.';
  }

  if (vitalTypeId === 1) {
    measurement('systolic', 'Systolic pressure', BP_MEASUREMENT_LIMITS.systolic);
    measurement('diastolic', 'Diastolic pressure', BP_MEASUREMENT_LIMITS.diastolic);
    if (!errors.systolic && !errors.diastolic && Number(form.systolic) <= Number(form.diastolic)) {
      errors.systolic = 'Systolic pressure must be greater than diastolic pressure.';
    }
  } else if (vitalTypeId === 8) {
    measurement('totalSteps', 'Total steps', STEP_MEASUREMENT_LIMITS);
    if (!form.activityDate) {
      errors.activityDate = 'Activity date is required.';
    } else if (form.activityDate > utcDate(now)) {
      errors.activityDate = 'Activity date cannot be in the future (UTC).';
    }
    if (!STEP_COMPLETENESS.includes(form.completenessStatus)) {
      errors.completenessStatus = 'Select a completeness status.';
    }
  } else if (vitalTypeId === 9) {
    const start = timestamp('sleepStart', 'Sleep start');
    const end = timestamp('sleepEnd', 'Sleep end');
    if (!errors.sleepStart && !errors.sleepEnd) {
      const duration = (end - start) / 60000;
      if (duration <= 0) {
        errors.sleepEnd = 'Sleep end must be later than sleep start.';
      } else if (duration < SLEEP_DURATION_LIMITS.min || duration > SLEEP_DURATION_LIMITS.max) {
        errors.sleepEnd = `Sleep must last ${rangeText(SLEEP_DURATION_LIMITS)}.`;
      }
    }
  } else if (vitalTypeId === 4 && form.glucoseMode === 'RAW') {
    if (!GLUCOSE_RAW_VALUES.includes(form.rawValue)) {
      errors.rawValue = 'Please select HI or LO.';
    }
  } else if (SCALAR_MEASUREMENT_LIMITS[vitalTypeId]) {
    measurement('numericValue', 'Measurement', SCALAR_MEASUREMENT_LIMITS[vitalTypeId]);
  } else {
    errors.vitalTypeId = 'Select a supported measurement type.';
  }

  return errors;
}

function buildPayload(form) {
  const [error] = Object.values(validateForm(form));
  if (error) throw new Error(error);

  const vitalTypeId = Number(form.vitalTypeId);
  const payload = {
    vital_type_id: vitalTypeId,
    recorded_at: new Date(form.recordedAt).toISOString(),
    source: form.source,
    contexts: Object.entries(form.contexts)
      .filter(([, value]) => value)
      .map(([type, value]) => ({ context_type: type, context_value: value })),
  };

  if (form.source === 'DEVICE') payload.device_id = Number(form.deviceId);
  if (vitalTypeId === 1) {
    payload.blood_pressure = { systolic: Number(form.systolic), diastolic: Number(form.diastolic) };
  } else if (vitalTypeId === 8) {
    payload.steps = {
      activity_date: form.activityDate,
      total_steps: Number(form.totalSteps),
      completeness_status: form.completenessStatus,
      ...(form.activityType && { activity_type: form.activityType }),
    };
  } else if (vitalTypeId === 9) {
    payload.sleep = {
      sleep_start: new Date(form.sleepStart).toISOString(),
      sleep_end: new Date(form.sleepEnd).toISOString(),
      ...(form.sessionType && { session_type: form.sessionType }),
    };
  } else if (vitalTypeId === 4 && form.glucoseMode === 'RAW') {
    payload.raw_value = form.rawValue;
  } else {
    payload.numeric_value = Number(form.numericValue);
  }

  return payload;
}

function Field({ label, children }) {
  return (
    <label className="vp-field">
      <span>{label}</span>
      {children}
    </label>
  );
}

const MAX_TREND_GAP_MS = 7 * 24 * 60 * 60 * 1000;

function recentTrendPath(points, key) {
  const commands = [];
  let previousTime = null;
  for (const { x, y, timestamp } of points) {
    if (y[key] === null || !Number.isFinite(timestamp)) {
      previousTime = null;
      continue;
    }
    const connects = previousTime !== null && timestamp - previousTime <= MAX_TREND_GAP_MS;
    commands.push(`${connects ? 'L' : 'M'}${x} ${y[key]}`);
    previousTime = timestamp;
  }
  return commands.some(command => command.startsWith('L')) ? commands.join(' ') : null;
}

function RecentReadings({ vital, readings, loading, error }) {
  const name = vital?.vital_name || 'selected measurement';
  const unit = vital?.canonical_unit;
  const vitalTypeId = Number(vital?.vital_type_id);
  const fields = {
    1: [['Systolic', 'systolic'], ['Diastolic', 'diastolic']],
    8: [['Steps', 'total_steps']],
    9: [['Sleep duration', 'duration_minutes']],
  }[vitalTypeId] || [[name, 'numeric_value']];
  const continuous = vitalTypeId >= 1 && vitalTypeId <= 7;
  const colors = ['#1F5F5B', '#64748b'];
  const numeric = value => value != null && value !== '' && Number.isFinite(Number(value)) ? Number(value) : null;
  const data = [...readings].reverse();
  const values = data.flatMap(reading => fields.map(([, key]) => numeric(reading[key]))).filter(value => value !== null);
  const padding = Math.max(1, (Math.max(...values) - Math.min(...values)) / 10);
  const low = Math.max(0, Math.min(...values) - padding);
  const high = Math.max(...values) + padding;
  const days = new Map();
  const points = data.map((reading, index) => {
    const measuredAt = new Date(reading.sleep_end || reading.recorded_at);
    const day = reading.activity_date || measuredAt.toDateString();
    days.set(day, (days.get(day) || 0) + 1);
    const dateLabel = reading.activity_date || measuredAt.toLocaleDateString(undefined, {
      month: 'short', day: 'numeric',
    });
    const y = Object.fromEntries(fields.map(([, key]) => {
      const value = numeric(reading[key]);
      return [key, value === null ? null : 24 + (high - value) * 176 / (high - low)];
    }));
    return {
      reading, measuredAt, day, dateLabel, y,
      timestamp: measuredAt.getTime(),
      x: data.length === 1 ? 372 : 114 + index * 516 / (data.length - 1),
    };
  });

  return (
    <section className="vp-panel vp-section">
      <div className="vp-panel-head">
        <h2>Your recent {name} readings</h2>
        <span className="vp-pill">Last 5 valid readings</span>
      </div>
      {loading ? <p role="status">Loading recent readings…</p>
        : error ? <p role="alert">{error}</p>
        : data.length === 0 ? <p>No valid {name} readings available yet.</p>
        : (
          <>
            {values.length > 0 && (
              <div className="vp-chart">
                <svg viewBox="0 0 680 248" role="img" aria-label={`Recent ${name} readings in ${unit}`}>
                  {[0, 1, 2, 3, 4].map(index => {
                    const y = 24 + index * 44;
                    const tick = high - index * (high - low) / 4;
                    return (
                      <g key={index}>
                        <line x1="94" x2="650" y1={y} y2={y} stroke="#DDE6E2" />
                        <text x="86" y={y + 4} textAnchor="end" fontSize="12" fill="currentColor">
                          {Number(tick.toFixed(2))} {unit}
                        </text>
                      </g>
                    );
                  })}
                  {continuous && fields.map(([, key], series) => {
                    const path = recentTrendPath(points, key);
                    return path && <path key={key} d={path} fill="none" stroke={colors[series]} strokeWidth="3" />;
                  })}
                  {points.map(({ reading, measuredAt, day, dateLabel, x, y }) => (
                    <g key={reading.reading_id}>
                      {fields.map(([label, key], series) => y[key] !== null && (
                        <circle key={key} cx={x} cy={y[key]} r="5" fill={colors[series]}>
                          <title>{label}: {numeric(reading[key])} {unit} · {measuredAt.toLocaleString()}</title>
                        </circle>
                      ))}
                      <text x={x} y="226" textAnchor="middle" fontSize="11" fill="currentColor">
                        {dateLabel}
                        {days.get(day) > 1 && (
                          <tspan x={x} dy="15">
                            {measuredAt.toLocaleTimeString(undefined, {
                              hour: 'numeric', minute: '2-digit', second: '2-digit',
                            })}
                          </tspan>
                        )}
                      </text>
                    </g>
                  ))}
                </svg>
              </div>
            )}
            {fields.length > 1 && (
              <p className="vp-sub">
                {fields.map(([label], index) => (
                  <span key={label} style={{ color: colors[index] }}>● {label}　</span>
                ))}
              </p>
            )}
            {points.filter(({ reading }) => reading.raw_value).map(({ reading, dateLabel, measuredAt, day }) => (
              <p className="vp-sub" key={reading.reading_id}>
                {days.get(day) > 1 ? measuredAt.toLocaleString() : dateLabel} · Device reported {reading.raw_value}
              </p>
            ))}
          </>
        )}
    </section>
  );
}

export default function VitalEntry({ token, onViewHistory }) {
  const [form, setForm] = useState(initialForm);
  const formId = useId();
  const fieldErrors = validateForm(form);
  const [vitalTypes, setVitalTypes] = useState([]);
  const [devices, setDevices] = useState([]);
  const [recent, setRecent] = useState(null);

  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);

  const [loadError, setLoadError] = useState('');
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const [refreshKey, setRefreshKey] = useState(0);

  const vitalTypeId = Number(form.vitalTypeId);
  const currentRecent = recent?.vitalTypeId === vitalTypeId && recent.token === token &&
    recent.refreshKey === refreshKey ? recent : null;

  const selectedVital = vitalTypes.find(
    (vital) => Number(vital.vital_type_id) === vitalTypeId
  );

  const compatibleDevices = getCompatibleDevices(
    vitalTypeId, devices
  );

  const readingContexts = getReadingContexts(vitalTypeId);

  useEffect(() => {
    let active = true;

    setLoading(true);
    setLoadError('');
    setSuccess('');
    setError('');
    setVitalTypes([]);
    setDevices([]);
    setForm(initialForm());

    Promise.all([
      patientApi.vitalTypes(token),
      patientApi.devices(token),
    ])
      .then(([types, patientDevices]) => {
        if (!active) return;

        setVitalTypes(types);
        setDevices(patientDevices);
      })
      .catch((err) => {
        if (active) setLoadError(err.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [token]);

  useEffect(() => {
    const controller = new AbortController();
    const request = { token, vitalTypeId, refreshKey };

    patientApi.vitalHistory(token, {
      vital_type_id: vitalTypeId,
      limit: 5,
      valid_only: true,
    }, controller.signal)
      .then(result => {
        if (!controller.signal.aborted) setRecent({ ...request, readings: result.items || [] });
      })
      .catch(err => {
        if (!controller.signal.aborted) setRecent({ ...request, error: err.message });
      });

    return () => controller.abort();
  }, [token, vitalTypeId, refreshKey]);

  function updateField(name, value) {
    setForm((previous) => ({
      ...previous,
      [name]: value,
    }));

    setError('');
    setSuccess('');
  }

  function changeVitalType(value) {
    setForm((previous) => ({
      ...initialForm(),
      vitalTypeId: value,
      recordedAt: previous.recordedAt,
      source: previous.source,
    }));

    setError('');
    setSuccess('');
  }

  function changeSource(value) {
    setForm((previous) => ({
      ...previous,
      source: value,
      deviceId: '',
    }));

    setError('');
    setSuccess('');
  }

  function updateContext(type, value) {
    setForm((previous) => ({
      ...previous,
      contexts: {
        ...previous.contexts,
        [type]: value,
      },
    }));

    setError('');
    setSuccess('');
  }

  async function handleSubmit(event) {
    event.preventDefault();

    if (submitting || loading || loadError) return;

    setError('');
    setSuccess('');
    setSubmitting(true);

    try {
      const payload = buildPayload(form);
      const result = await patientApi.createVital(token, payload);

      setSuccess(
        result.message || 'Vital reading saved successfully.'
      );

      setForm(current => current.vitalTypeId === form.vitalTypeId
        ? { ...initialForm(), vitalTypeId: current.vitalTypeId }
        : current);

      setRefreshKey((previous) => previous + 1);

    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  function inputField(name, label, options = {}, hint) {
    const issue = form[name] ? fieldErrors[name] : '';
    const hintId = `${formId}-${name}-hint`;
    const errorId = `${formId}-${name}-error`;
    const describedBy = [hint && hintId, issue && errorId].filter(Boolean).join(' ');

    return (
      <div className="vp-field">
        <Field label={label}>
          <input
            {...options}
            aria-invalid={issue ? true : undefined}
            aria-describedby={describedBy || undefined}
            value={form[name]}
            onChange={(event) => updateField(name, event.target.value)}
          />
        </Field>
        {hint && <small id={hintId} className="vp-field-hint">{hint}</small>}
        {issue && <small id={errorId} className="vp-field-error" role="alert">{issue}</small>}
      </div>
    );
  }

  function measurementField(name, label, limits) {
    return inputField(name, label, numberAttributes(limits), `Supported range: ${rangeText(limits)}.`);
  }

  function selectField(name, label, options, required = false) {
    return (
      <Field label={label}>
        <select
          value={form[name]}
          required={required}
          onChange={(event) =>
            updateField(name, event.target.value)
          }
        >
          {!required && <option value="">Not specified</option>}

          {options.map((option) => (
            <option key={option} value={option}>
              {formatLabel(option)}
            </option>
          ))}
        </select>
      </Field>
    );
  }

  return (
    <main className="vp-page">
      <div className="vp-heading">
        <p className="vp-eyebrow">My monitoring</p>
        <h1>Add a reading</h1>
        <p className="vp-sub">
          Enter your measurements manually or simulate a device
          reading. Choose the measurement type to see relevant fields.
        </p>
      </div>

      <div className="vp-grid-two">
        <section className="vp-panel">
          <h2>New measurement</h2>

          {loading && <p>Loading measurement types...</p>}

          {loadError && (
            <div className="vp-error" role="alert">
              {loadError}
            </div>
          )}

          {!loading && !loadError && (
            <form onSubmit={handleSubmit}>
              <fieldset
                className="vp-stack vp-fieldset"
                disabled={submitting}
              >
                <Field label="Measurement type">
                  <select
                    value={form.vitalTypeId}
                    onChange={(event) =>
                      changeVitalType(event.target.value)
                    }
                    required
                  >
                    {vitalTypes.map((vital) => (
                      <option
                        key={vital.vital_type_id}
                        value={vital.vital_type_id}
                      >
                        {vital.vital_name}
                      </option>
                    ))}
                  </select>
                </Field>

                {vitalTypeId === 1 && (
                  <>
                    {measurementField('systolic', 'Systolic (mmHg)', BP_MEASUREMENT_LIMITS.systolic)}
                    {measurementField('diastolic', 'Diastolic (mmHg)', BP_MEASUREMENT_LIMITS.diastolic)}
                  </>
                )}

                {vitalTypeId === 4 && (
                  <Field label="Glucose reading format">
                    <select
                      value={form.glucoseMode}
                      onChange={(event) =>
                        updateField('glucoseMode', event.target.value)
                      }
                    >
                      <option value="NUMERIC">Numeric value</option>
                      <option value="RAW">Device HI / LO</option>
                    </select>
                  </Field>
                )}

                {vitalTypeId === 4 &&
                  form.glucoseMode === 'RAW' && (
                    <Field label="Device display">
                      <select
                        value={form.rawValue}
                        required
                        onChange={(event) =>
                          updateField('rawValue', event.target.value)
                        }
                      >
                        <option value="">Select value</option>
                        {GLUCOSE_RAW_VALUES.map((value) => (
                          <option key={value} value={value}>
                            {value}
                          </option>
                        ))}
                      </select>
                    </Field>
                )}

                {![1, 8, 9].includes(vitalTypeId) &&
                  !(vitalTypeId === 4 &&
                    form.glucoseMode === 'RAW') &&
                  measurementField(
                    'numericValue',
                    `${selectedVital?.vital_name || 'Measurement'} (${
                      selectedVital?.canonical_unit || 'value'
                    })`,
                    SCALAR_MEASUREMENT_LIMITS[vitalTypeId]
                  )
                }

                {vitalTypeId === 8 && (
                  <>
                    {inputField('activityDate', 'Activity date', {
                      type: 'date', max: utcDate(), required: true,
                    }, 'Use the UTC calendar date.')}

                    {measurementField('totalSteps', 'Total steps', STEP_MEASUREMENT_LIMITS)}

                    {selectField(
                      'completenessStatus',
                      'Completeness',
                      STEP_COMPLETENESS,
                      true
                    )}

                    {selectField(
                      'activityType',
                      'Activity type (optional)',
                      STEP_ACTIVITY_TYPES
                    )}
                  </>
                )}

                {vitalTypeId === 9 && (
                  <>
                    {inputField('sleepStart', 'Sleep start', {
                      type: 'datetime-local',
                      max: localDateTime(),
                      required: true,
                    })}

                    {inputField('sleepEnd', 'Sleep end', {
                      type: 'datetime-local', max: localDateTime(), required: true,
                    }, `Supported duration: ${rangeText(SLEEP_DURATION_LIMITS)} per session.`)}

                    {selectField(
                      'sessionType',
                      'Sleep session (optional)',
                      SLEEP_SESSION_TYPES
                    )}
                  </>
                )}

                {inputField('recordedAt', 'Measured at', {
                  type: 'datetime-local',
                  max: localDateTime(),
                  required: true,
                })}

                <Field label="Reading source">
                  <select
                    value={form.source}
                    onChange={(event) =>
                      changeSource(event.target.value)
                    }
                  >
                    <option value="MANUAL">Manual entry</option>
                    <option value="DEVICE">
                      Simulated device reading
                    </option>
                  </select>
                </Field>

                {form.source === 'DEVICE' && (
                  <>
                    <Field label="Select device">
                      <select
                        value={form.deviceId}
                        required
                        onChange={(event) =>
                          updateField('deviceId', event.target.value)
                        }
                      >
                        <option value="">Select a compatible device</option>

                        {compatibleDevices.map((device) => (
                          <option
                            key={device.device_id}
                            value={device.device_id}
                          >
                            {device.device_name} — {
                              formatLabel(device.current_status)
                            }
                          </option>
                        ))}
                      </select>
                    </Field>

                    {compatibleDevices.length === 0 && (
                      <div className="vp-note">
                        No compatible registered devices are available.
                        Please use manual entry.
                      </div>
                    )}
                  </>
                )}

                {Object.keys(readingContexts).length > 0 && (
                  <div className="vp-stack">
                    <h3>Reading context (optional)</h3>

                    {Object.entries(readingContexts).map(
                      ([type, values]) => (
                        <Field key={type} label={formatLabel(type)}>
                          <select
                            value={form.contexts[type] || ''}
                            onChange={(event) =>
                              updateContext(type, event.target.value)
                            }
                          >
                            <option value="">Not specified</option>

                            {values.map((value) => (
                              <option key={value} value={value}>
                                {formatLabel(value)}
                              </option>
                            ))}
                          </select>
                        </Field>
                      )
                    )}
                  </div>
                )}

                {error && (
                  <div className="vp-error" role="alert">
                    {error}
                  </div>
                )}

                {success && (
                  <div className="vp-success" role="status">
                    {success}
                  </div>
                )}

                <button
                  className="vp-btn"
                  type="submit"
                  disabled={
                    submitting ||
                    !selectedVital ||
                    Object.keys(fieldErrors).length > 0 ||
                    (
                      form.source === 'DEVICE' &&
                      compatibleDevices.length === 0
                    )
                  }
                >
                  {submitting ? 'Saving reading...' : 'Submit reading'}
                </button>
              </fieldset>
            </form>
          )}
        </section>

        <section className="vp-panel">
          <h2>Before you submit</h2>

          <div className="vp-note">
            Enter the value displayed by your device. Your clinician
            can review submitted readings and any associated alerts.
          </div>

          <div className="vp-divider" />

          <p className="vp-sub">
            Review your reading and measurement time before submitting.
          </p>

          <p className="vp-sub">
            Simulated device readings are demonstration inputs and
            are not transmitted from physical devices.
          </p>

          {onViewHistory && (
            <button
              type="button"
              className="vp-link"
              onClick={onViewHistory}
            >
              View readings →
            </button>
          )}
        </section>
      </div>

      <RecentReadings
        vital={selectedVital}
        readings={currentRecent?.readings || []}
        loading={!currentRecent || loading}
        error={currentRecent?.error}
      />

    </main>
  );
}
