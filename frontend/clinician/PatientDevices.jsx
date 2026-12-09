import React, { useEffect, useState } from 'react';
import { describeDeviceEvent, isSyncOverdue } from "../shared/clinicalPresentation.js";
import {
  Smartphone, RefreshCw, AlertCircle, ChevronDown,
  ChevronUp, ChevronLeft, ChevronRight, X,
} from 'lucide-react';
import { clinicalApi } from '../shared/clinicalApi.js';
import { StatusBadge } from '../shared/StatusBadge.jsx';
import './patientDevices.css';

const PAGE_SIZE = 10;

function formatLabel(value) {
  if (value == null || value === '') return 'Not provided';
  return String(value).toLowerCase().replaceAll('_', ' ')
    .replace(/\b\w/g, char => char.toUpperCase());
}

function formatDate(value) {
  if (!value) return 'Not provided';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return 'Not available';
  return new Intl.DateTimeFormat('en-US', {
    year: 'numeric', month: 'short', day: 'numeric',
    hour: '2-digit', minute: '2-digit', second: '2-digit',
    timeZone: 'UTC', timeZoneName: 'short',
  }).format(date);
}

function Field({ label, value }) {
  return <div className="pd-field"><span>{label}</span>
    <strong>{value ?? 'Not provided'}</strong></div>;
}

function DeviceHistory({ token, patientId, deviceId, onClose }) {
  const [page, setPage] = useState(0);
  const [retry, setRetry] = useState(0);
  const [result, setResult] = useState(null);
  useEffect(() => {
    let active = true;
    clinicalApi.patientDeviceHistory(token, patientId, deviceId, {
      limit: PAGE_SIZE + 1, offset: page * PAGE_SIZE,
    }).then(data => {
      if (!Array.isArray(data)) throw new Error('Unexpected device history response.');
      if (active) setResult({ page, retry, token, data });
    }).catch(err => {
      if (active) setResult({ page, retry, token, error: err.message });
    });
    return () => { active = false; };
  }, [token, patientId, deviceId, page, retry]);
  const current = result?.page === page && result?.retry === retry && result?.token === token ? result : null;
  const events = current?.data?.slice(0, PAGE_SIZE) ?? [];
  const hasNext = (current?.data?.length ?? 0) > PAGE_SIZE;
  return (
    <section className="pd-history">
      <div className="pd-heading">
        <div><h3>Device Status History</h3><p>Device #{deviceId}</p></div>
        <button type="button" className="pd-button" onClick={onClose}><X size={16} /> Close</button>
      </div>
      {!current ? <div className="pd-empty" role="status">Loading status history…</div>
        : current.error ? <div className="pd-error" role="alert"><AlertCircle size={18} />{current.error}<button type="button" className="pd-button" onClick={() => setRetry(n => n + 1)}>Retry</button></div>
        : events.length === 0 ? <div className="pd-empty">No status events recorded on this page.</div>
        : <div className="pd-events">{events.map(event => (
          <article className="pd-event" key={event.device_event_id}>
            <h4>{formatLabel(event.event_type)}</h4>
            <p>Event #{event.device_event_id}</p>
            <div className="pd-fields">
              <Field label="Occurred at" value={formatDate(event.occurred_at)} />
              <Field label="Received at" value={formatDate(event.received_at)} />
              <Field label="Event details" value={describeDeviceEvent(event, formatDate)} />
            </div>
          </article>
        ))}</div>}
      {current && !current.error && (page > 0 || hasNext) && (
        <div className="pd-pagination">
          <button type="button" className="pd-button" disabled={page === 0} onClick={() => setPage(n => n - 1)}><ChevronLeft size={16} /> Previous</button>
          <span>Page {page + 1}</span>
          <button type="button" className="pd-button" disabled={!hasNext} onClick={() => setPage(n => n + 1)}>Next <ChevronRight size={16} /></button>
        </div>
      )}
    </section>
  );
}

export default function PatientDevices({ token, patientId, refreshKey }) {
  const [retry, setRetry] = useState(0);
  const [selected, setSelected] = useState(null);
  const [result, setResult] = useState(null);
  useEffect(() => {
    let active = true;
    setSelected(null);
    clinicalApi.patientDevices(token, patientId).then(data => {
      if (!Array.isArray(data)) throw new Error('Unexpected device response.');
      if (active) setResult({ token, patientId, refreshKey, retry, data });
    }).catch(err => {
      if (active) setResult({ token, patientId, refreshKey, retry, error: err.message });
    });
    return () => { active = false; };
  }, [token, patientId, refreshKey, retry]);
  const current = result?.token === token && result?.patientId === patientId && result?.refreshKey === refreshKey && result?.retry === retry ? result : null;
  const devices = current?.data ?? [];
  return (
    <section className="cp-card pd-section">
      <div className="pd-heading">
        <div><h2><Smartphone size={22} /> Devices &amp; Status History</h2><p>Review registered devices, connectivity and synchronization history.</p></div>
        <button type="button" className="pd-button" disabled={!current} onClick={() => { setSelected(null); setRetry(n => n + 1); }}><RefreshCw size={17} /> Refresh</button>
      </div>
      {!current ? <div className="pd-empty" role="status">Loading devices…</div>
        : current.error ? <div className="pd-error" role="alert"><AlertCircle size={18} />{current.error}</div>
        : <>
          <div className="pd-summary">
            <Field label="Registered devices" value={devices.length} />
            <Field label="Disconnected or error status" value={devices.filter(d => ['DISCONNECTED', 'SYNC_ERROR', 'SENSOR_ERROR'].includes(d.current_status)).length} />
          </div>
          {devices.length === 0 ? <div className="pd-empty">No registered devices found.</div> : devices.map(device => {
            const expanded = selected === device.device_id;
            const battery = device.battery_level == null ? null : Number(device.battery_level);
            const validBattery = battery !== null && Number.isFinite(battery) && battery >= 0 && battery <= 100;
            return <article className="pd-device" key={device.device_id}>
              <div className="pd-heading">
                <div><h3>{device.device_name || formatLabel(device.device_type)}</h3><p>Device #{device.device_id}</p></div>
                <span className="pd-status">{formatLabel(device.current_status)}</span>
              </div>
              <div className="pd-battery"><div><span>Battery level</span><strong>{validBattery ? `${battery}%` : 'Not provided'}</strong></div>
                {validBattery && <div className="pd-battery-track" role="progressbar" aria-label="Battery level" aria-valuemin={0} aria-valuemax={100} aria-valuenow={battery}><div style={{ width: `${battery}%` }} /></div>}
              </div>
              <div className="pd-fields">
                <Field label="Device type" value={formatLabel(device.device_type)} />
                <Field label="Device identifier" value={device.device_identifier} />
                <Field label="Last synchronization" value={formatDate(device.last_sync_at)} />
                {isSyncOverdue(device) && <Field label="Synchronization freshness" value={<StatusBadge tone="warning">Sync overdue</StatusBadge>} />}
                <Field label="Sync timeout" value={device.sync_timeout_minutes == null ? null : `${device.sync_timeout_minutes} minutes`} />
                <Field label="Registered at" value={formatDate(device.registered_at)} />
              </div>
              <button type="button" className="pd-button pd-toggle" aria-expanded={expanded} onClick={() => setSelected(expanded ? null : device.device_id)}>{expanded ? 'Hide status history' : 'View status history'}{expanded ? <ChevronUp size={16} /> : <ChevronDown size={16} />}</button>
              {expanded && <DeviceHistory key={device.device_id} token={token} patientId={patientId} deviceId={device.device_id} onClose={() => setSelected(null)} />}
            </article>;
          })}
        </>}
    </section>
  );
}
