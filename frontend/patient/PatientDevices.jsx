import React, { useEffect, useState } from 'react';

import { patientApi } from '../shared/patientApi.js';
import { formatLabel } from '../shared/vitalRules.js';

import './patient.css';

const PAGE_SIZE = 50;

const STATUS_LABELS = {
  CONNECTED: 'Connected',
  DISCONNECTED: 'Disconnected',
  LOW_BATTERY: 'Low battery',
  SYNC_ERROR: 'Sync error',
  SENSOR_ERROR: 'Sensor error',
  NOT_WORN: 'Not worn',
};

const DEVICE_TYPE_LABELS = {
  BP_MONITOR: 'BP Monitor',
  SMARTWATCH: 'Smartwatch',
  PULSE_OXIMETER: 'Pulse Oximeter',
  GLUCOSE_METER: 'Glucose Meter',
  CGM: 'Continuous Glucose Monitor',
  THERMOMETER: 'Thermometer',
  SMART_SCALE: 'Smart Scale',
  RESPIRATORY_MONITOR: 'Respiratory Monitor',
  FITNESS_TRACKER: 'Fitness Tracker',
  SLEEP_TRACKER: 'Sleep Tracker',
};

const STATUS_CLASSES = {
  CONNECTED: 'vp-device-status-connected',
  DISCONNECTED: 'vp-device-status-disconnected',
  LOW_BATTERY: 'vp-device-status-warning',
  SYNC_ERROR: 'vp-device-status-error',
  SENSOR_ERROR: 'vp-device-status-error',
  NOT_WORN: 'vp-device-status-warning',
};

function formatDateTime(value) {
  if (!value) return 'Not available';

  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return 'Not available';
  }

  return date.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  });
}

function formatBattery(value) {
  if (value === null || value === undefined) {
    return 'Battery unavailable';
  }

  return `Battery ${value}%`;
}

function getDeviceIdentifier(device) {
  return device.device_identifier || String(device.device_id);
}

function DeviceIllustration({ type }) {
  const dark = '#1F5F5B';
  const light = '#A8C9C2';
  const soft = '#E3EFEC';
  const white = '#FFFFFF';

  let illustration;

  switch (type) {
    case 'PULSE_OXIMETER':
      illustration = (
        <>
          <rect
            x="32" y="17" width="56" height="76" rx="13"
            fill={white} stroke={dark} strokeWidth="3"
          />
          <rect
            x="40" y="28" width="40" height="32" rx="6"
            fill={soft}
          />
          <path
            d="M45 45 H52 L57 35 L64 51 L70 43 H75"
            fill="none" stroke={dark} strokeWidth="2"
          />
          <circle cx="60" cy="78" r="6" fill={dark} />
        </>
      );
      break;

    case 'SMARTWATCH':
    case 'FITNESS_TRACKER':
      illustration = (
        <>
          <rect
            x="46" y="7" width="28" height="106" rx="12"
            fill={light}
          />
          <rect
            x="32" y="25" width="56" height="70" rx="16"
            fill={dark}
          />
          <rect
            x="42" y="36" width="36" height="48" rx="8"
            fill={soft}
          />
          <path
            d="M46 60 H53 L58 49 L64 70 L69 60 H74"
            fill="none" stroke={dark} strokeWidth="2"
          />
        </>
      );
      break;

    case 'BP_MONITOR':
      illustration = (
        <>
          <rect
            x="20" y="24" width="64" height="66" rx="12"
            fill={white} stroke={dark} strokeWidth="3"
          />
          <rect
            x="29" y="34" width="46" height="30" rx="5"
            fill={soft}
          />
          <path
            d="M35 49 H44 L49 40 L55 56 L62 49 H69"
            fill="none" stroke={dark} strokeWidth="2"
          />
          <circle cx="52" cy="77" r="5" fill={dark} />
          <path
            d="M84 70 C110 70 110 42 96 42"
            fill="none" stroke={dark} strokeWidth="3"
          />
          <rect
            x="91" y="25" width="17" height="35" rx="6"
            fill={light}
          />
        </>
      );
      break;

    case 'GLUCOSE_METER':
      illustration = (
        <>
          <rect
            x="34" y="15" width="52" height="85" rx="13"
            fill={white} stroke={dark} strokeWidth="3"
          />
          <rect
            x="43" y="26" width="34" height="32" rx="5"
            fill={soft}
          />
          <path
            d="M60 32 C54 41 52 44 52 48
               A8 8 0 0 0 68 48
               C68 44 66 41 60 32"
            fill={dark}
          />
          <circle cx="60" cy="78" r="7" fill={light} />
          <rect
            x="55" y="100" width="10" height="14" rx="2"
            fill={dark}
          />
        </>
      );
      break;

    case 'CGM':
      illustration = (
        <>
          <circle
            cx="60" cy="60" r="36"
            fill={white} stroke={dark} strokeWidth="3"
          />
          <circle cx="60" cy="60" r="23" fill={soft} />
          <circle cx="60" cy="60" r="8" fill={dark} />
          <path
            d="M45 45 Q60 31 75 45 M40 38 Q60 19 80 38"
            fill="none" stroke={dark} strokeWidth="2"
            strokeLinecap="round"
          />
        </>
      );
      break;

    case 'THERMOMETER':
      illustration = (
        <>
          <rect
            x="48" y="13" width="24" height="77" rx="12"
            fill={white} stroke={dark} strokeWidth="3"
          />
          <circle
            cx="60" cy="91" r="16"
            fill={soft} stroke={dark} strokeWidth="3"
          />
          <path
            d="M60 43 V91"
            stroke={dark} strokeWidth="7"
            strokeLinecap="round"
          />
          <circle cx="60" cy="91" r="8" fill={dark} />
          <path
            d="M63 29 H70 M63 40 H70 M63 51 H70"
            stroke={dark} strokeWidth="2"
          />
        </>
      );
      break;

    case 'SMART_SCALE':
      illustration = (
        <>
          <rect
            x="16" y="20" width="88" height="80" rx="15"
            fill={white} stroke={dark} strokeWidth="3"
          />
          <rect
            x="41" y="29" width="38" height="22" rx="5"
            fill={soft}
          />
          <path
            d="M47 43 Q60 29 73 43"
            fill="none" stroke={dark} strokeWidth="2"
          />
          <path
            d="M60 43 L65 35"
            stroke={dark} strokeWidth="2"
          />
          <rect
            x="28" y="59" width="22" height="28" rx="8"
            fill={light}
          />
          <rect
            x="70" y="59" width="22" height="28" rx="8"
            fill={light}
          />
        </>
      );
      break;

    case 'RESPIRATORY_MONITOR':
      illustration = (
        <>
          <rect
            x="17" y="24" width="86" height="72" rx="12"
            fill={white} stroke={dark} strokeWidth="3"
          />
          <rect
            x="27" y="35" width="66" height="40" rx="5"
            fill={soft}
          />
          <path
            d="M32 56 Q39 38 46 56
               T60 56 T74 56 T88 56"
            fill="none" stroke={dark} strokeWidth="3"
          />
          <circle cx="60" cy="85" r="4" fill={dark} />
        </>
      );
      break;

    case 'SLEEP_TRACKER':
      illustration = (
        <>
          <rect
            x="17" y="34" width="86" height="52" rx="15"
            fill={white} stroke={dark} strokeWidth="3"
          />
          <path
            d="M65 44 A17 17 0 1 0 79 69
               A18 18 0 0 1 65 44"
            fill={dark}
          />
          <circle cx="80" cy="47" r="3" fill={light} />
          <circle cx="87" cy="57" r="2" fill={light} />
        </>
      );
      break;

    default:
      illustration = (
        <>
          <rect
            x="25" y="25" width="70" height="70" rx="14"
            fill={white} stroke={dark} strokeWidth="3"
          />
          <circle cx="60" cy="60" r="17" fill={soft} />
          <circle cx="60" cy="60" r="7" fill={dark} />
        </>
      );
  }

  return (
    <svg
      viewBox="0 0 120 120"
      className="vp-device-illustration"
      aria-hidden="true"
      focusable="false"
    >
      {illustration}
    </svg>
  );
}

function DeviceCard({ device, selected, onSelect }) {
  const statusLabel =
    STATUS_LABELS[device.current_status] ||
    formatLabel(device.current_status || 'UNKNOWN');

  const statusClass =
    STATUS_CLASSES[device.current_status] ||
    'vp-device-status-disconnected';
  const lastSync = device.last_sync_at ? Date.parse(device.last_sync_at) : NaN;
  const syncOverdue = ['CONNECTED', 'LOW_BATTERY'].includes(device.current_status) &&
    device.sync_timeout_minutes > 0 &&
    Date.now() - lastSync > device.sync_timeout_minutes * 60_000;

  return (
    <button
      type="button"
      className={`vp-device-card ${
        selected ? 'vp-device-card-selected' : ''
      }`}
      onClick={onSelect}
      aria-expanded={selected}
      aria-controls={selected ? `device-history-${device.device_id}` : undefined}
    >
      <div className="vp-device-image">
        <DeviceIllustration type={device.device_type} />
      </div>

      <div className="vp-device-information">
        <h3>
          {device.device_name ||
            DEVICE_TYPE_LABELS[device.device_type] ||
            formatLabel(device.device_type)}
        </h3>

        <div className="vp-device-meta">
          <span className={statusClass}>
            {statusLabel}
          </span>

          {' · '}

          {formatBattery(device.battery_level)}
        </div>

        <div className="vp-device-meta">
          Last sync: {formatDateTime(device.last_sync_at)}
          {syncOverdue && ' · Sync overdue'}

          {' · '}

          Device ID: {getDeviceIdentifier(device)}
        </div>
      </div>
      <svg
        className={`vp-device-chevron ${selected ? 'vp-device-chevron-expanded' : ''}`}
        width="20"
        height="20"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden="true"
      >
        <path d="M6 9 L12 15 L18 9" />
      </svg>
    </button>
  );
}

function formatEventDetails(details) {
  if (details === null || details === undefined) {
    return '—';
  }

  if (typeof details !== 'object') {
    return String(details);
  }

  const entries = Object.entries(details);

  if (!entries.length) return '—';

  return entries
    .map(([key, value]) => {
      const formattedValue =
        value !== null && typeof value === 'object'
          ? JSON.stringify(value)
          : String(value ?? '—');

      return `${formatLabel(key)}: ${formattedValue}`;
    })
    .join(' · ');
}

export default function PatientDevices({ token }) {
  const [devices, setDevices] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);

  const [selectedId, setSelectedId] = useState(null);

  const [events, setEvents] = useState([]);
  const [page, setPage] = useState(0);
  const [hasMore, setHasMore] = useState(false);

  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyError, setHistoryError] = useState('');
  const [historyRetry, setHistoryRetry] = useState(0);

  // Retrieve devices assigned to the authenticated patient.

  useEffect(() => {
    let active = true;

    setLoading(true);
    setError('');
    setDevices([]);
    setSelectedId(null);
    setEvents([]);
    setPage(0);
    setHasMore(false);
    setHistoryError('');

    async function loadDevices() {
      try {
        const result = await patientApi.devices(token);

        if (active) {
          setDevices(Array.isArray(result) ? result : []);
        }
      } catch (err) {
        if (active) {
          setError(err.message || 'Unable to load devices.');
        }
      } finally {
        if (active) {
          setLoading(false);
        }
      }
    }

    loadDevices();

    return () => {
      active = false;
    };
  }, [token, retry]);

  // Retrieve the selected device's status history.

  useEffect(() => {
    if (selectedId === null) return;

    let active = true;

    setHistoryLoading(true);
    setHistoryError('');
    setEvents([]);
    setHasMore(false);

    async function loadHistory() {
      try {
        const result = await patientApi.deviceStatusHistory(
          token,
          selectedId,
          {
            limit: PAGE_SIZE + 1,
            offset: page * PAGE_SIZE,
          }
        );

        const records = Array.isArray(result) ? result : [];

        if (active) {
          setEvents(records.slice(0, PAGE_SIZE));
          setHasMore(records.length > PAGE_SIZE);
        }
      } catch (err) {
        if (active) {
          setHistoryError(
            err.message || 'Unable to load device history.'
          );
        }
      } finally {
        if (active) {
          setHistoryLoading(false);
        }
      }
    }

    loadHistory();

    return () => {
      active = false;
    };
  }, [token, selectedId, page, historyRetry]);

  const selectedDevice = devices.find(
    (device) => device.device_id === selectedId
  );

  function closeHistory() {
    setSelectedId(null);
    setEvents([]);
    setPage(0);
    setHasMore(false);
    setHistoryError('');
  }

  function selectDevice(deviceId) {
    if (selectedId === deviceId) {
      closeHistory();
      return;
    }

    setEvents([]);
    setPage(0);
    setHasMore(false);
    setHistoryError('');
    setSelectedId(deviceId);
  }

  function renderDeviceHistory() {
    if (!selectedDevice) return null;

    return (
      <section
        id={`device-history-${selectedDevice.device_id}`}
        className="vp-device-history vp-device-history-inline"
      >

        <h2>Device status history</h2>

        <button
          type="button"
          className="vp-link"
          onClick={closeHistory}
        >
          Close details
        </button>

        <div className="vp-device-detail-summary">
          <h3>
            {selectedDevice.device_name}
          </h3>

          <p className="vp-sub">
            Device ID: {getDeviceIdentifier(selectedDevice)}
          </p>

          <p className="vp-sub">
            Device type: {
            DEVICE_TYPE_LABELS[selectedDevice.device_type] ||
            formatLabel(selectedDevice.device_type)
          }
          </p>

          <p className="vp-sub">
            Registered: {formatDateTime(
              selectedDevice.registered_at
            )}
          </p>

          <p className="vp-sub">
            Sync timeout: {
              selectedDevice.sync_timeout_minutes ?? '—'
            } minutes
          </p>
        </div>

        {historyLoading && (
          <p className="vp-sub" role="status">
            Loading device status history...
          </p>
        )}

        {!historyLoading && historyError && (
          <div className="vp-error" role="alert">
            <p>{historyError}</p>

            <button
              type="button"
              className="vp-btn vp-btn-secondary"
              onClick={() =>
                setHistoryRetry((value) => value + 1)
              }
            >
              Retry
            </button>
          </div>
        )}

        {!historyLoading &&
          !historyError &&
          events.length === 0 && (
            <div className="vp-note">
              No status events have been recorded for this device.
            </div>
          )}

        {!historyLoading &&
          !historyError &&
          events.length > 0 && (
            <div className="vp-table-wrap vp-device-history-table-wrap">
              <table className="vp-table vp-device-history-table">
                <thead>
                  <tr>
                    <th>Event</th>
                    <th>Occurred</th>
                    <th>Received</th>
                    <th>Details</th>
                  </tr>
                </thead>

                <tbody>
                  {events.map((event) => (
                    <tr key={event.device_event_id}>
                      <td>
                        {formatLabel(event.event_type)}
                      </td>

                      <td>
                        {formatDateTime(event.occurred_at)}
                      </td>

                      <td>
                        {formatDateTime(event.received_at)}
                      </td>

                      <td>
                        {formatEventDetails(event.event_details)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

        {!historyLoading &&
          !historyError &&
          (events.length > 0 || page > 0) && (
            <div className="vp-device-pagination">

              <span>
                {events.length > 0
                  ? `Showing ${
                      page * PAGE_SIZE + 1
                    }–${
                      page * PAGE_SIZE + events.length
                    } events`
                  : 'No events on this page'}
              </span>

              <div className="vp-device-pagination-controls">
                <button
                  type="button"
                  className="vp-btn vp-btn-secondary"
                  disabled={page === 0}
                  onClick={() =>
                    setPage((value) => Math.max(0, value - 1))
                  }
                >
                  ← Previous
                </button>

                <span>Page {page + 1}</span>

                <button
                  type="button"
                  className="vp-btn vp-btn-secondary"
                  disabled={!hasMore}
                  onClick={() =>
                    setPage((value) => value + 1)
                  }
                >
                  Next →
                </button>
              </div>
            </div>
          )}
      </section>
    );
  }

  return (
    <main className="vp-page vp-devices-page">

      <header className="vp-heading">
        <div className="vp-eyebrow">VitaNex</div>

        <h1>My devices</h1>

        <p className="vp-sub">
          View the devices in your monitoring plan.
        </p>
      </header>

      <section className="vp-panel">
        <h2>My monitoring devices</h2>

        {loading && (
          <p className="vp-sub" role="status">
            Loading your monitoring devices...
          </p>
        )}

        {!loading && error && (
          <div className="vp-error" role="alert">
            <p>{error}</p>

            <button
              type="button"
              className="vp-btn vp-btn-secondary"
              onClick={() => setRetry((value) => value + 1)}
            >
              Retry
            </button>
          </div>
        )}

        {!loading && !error && devices.length === 0 && (
          <div className="vp-note">
            No monitoring devices have been assigned to you.
          </div>
        )}

        {!loading && !error && devices.length > 0 && (
          <div className="vp-device-list">
            {devices.map((device) => (
              <React.Fragment key={device.device_id}>
                <DeviceCard
                  device={device}
                  selected={selectedId === device.device_id}
                  onSelect={() => selectDevice(device.device_id)}
                />
                {selectedId === device.device_id && renderDeviceHistory()}
              </React.Fragment>
            ))}
          </div>
        )}
      </section>
    </main>
  );
}
