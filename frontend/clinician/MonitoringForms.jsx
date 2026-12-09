import React, { useEffect, useRef, useState } from 'react';
import { getCompatibleDevices } from '../shared/vitalRules.js';
import { referenceLabel } from '../shared/clinicalPresentation.js';
import { clinicalApi } from '../shared/clinicalApi.js';

const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const MAX_INT = 2147483647;

function Field({ label, children }) {
  return <label className="cpm-form-field">
    <span>{label}</span>
    {children}
  </label>;
}

function Actions({ busy, onCancel }) {
  return <div className="cpm-form-actions">
    <button type="button" disabled={busy} onClick={onCancel}>
      Cancel
    </button>
    <button type="submit" className="cpm-primary" disabled={busy}>
      {busy ? 'Saving…' : 'Save changes'}
    </button>
  </div>;
}

export function PlanForm({
  token, patientId, plan, onSaved, onCancel
}) {
  const [values, setValues] = useState({
    plan_name: plan?.plan_name ?? '',
    start_date: plan?.start_date ?? new Date().toISOString().slice(0, 10),
    end_date: plan?.end_date ?? '',
    status: plan?.status ?? 'ACTIVE'
  });

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const saving = useRef(false);

  function change(name, value) {
    setValues(old => ({ ...old, [name]: value }));
  }

  async function submit(e) {
    e.preventDefault();
    if (saving.current) return;
    setError('');

    const body = {
      plan_name: values.plan_name.trim(),
      start_date: values.start_date,
      end_date: values.end_date || null
    };

    if (!body.plan_name || !body.start_date) {
      setError('Plan name and start date are required.');
      return;
    }

    if (body.end_date && body.end_date < body.start_date) {
      setError('End date cannot precede start date.');
      return;
    }

    if (plan) {
      body.status = values.status;

      if (body.status !== 'ACTIVE' &&
          !window.confirm(
            'This will close the monitoring plan. Closed plans cannot be edited. Continue?'
          )) return;
    }

    saving.current = true;
    setBusy(true);

    try {
      const saved = plan
        ? await clinicalApi.updateMonitoringPlan(
            token, patientId, plan.plan_id, body
          )
        : await clinicalApi.createMonitoringPlan(
            token, patientId, body
          );

      onSaved(saved);
    } catch (err) {
      setError(err.message || 'Unable to save monitoring plan.');
    } finally {
      saving.current = false;
      setBusy(false);
    }
  }

  return <form className="cpm-form" onSubmit={submit}>
    <h3>{plan ? 'Edit monitoring plan' : 'Create monitoring plan'}</h3>

    <fieldset disabled={busy}>
      <div className="cpm-form-grid">
        <Field label="Plan name">
          <input required maxLength={120}
            value={values.plan_name}
            onChange={e => change('plan_name', e.target.value)}
          />
        </Field>

        <Field label="Start date">
          <input type="date" required
            value={values.start_date}
            onChange={e => change('start_date', e.target.value)}
          />
        </Field>

        <Field label="End date (optional)">
          <input type="date" min={values.start_date}
            value={values.end_date}
            onChange={e => change('end_date', e.target.value)}
          />
        </Field>

        {plan && <Field label="Plan status">
          <select value={values.status}
            onChange={e => change('status', e.target.value)}>
            <option value="ACTIVE">Active</option>
            <option value="COMPLETED">Completed</option>
            <option value="CANCELLED">Cancelled</option>
          </select>
        </Field>}
      </div>
    </fieldset>

    {error && <p role="alert" className="cpm-error">{error}</p>}
    <Actions busy={busy} onCancel={onCancel}/>
  </form>;
}

export function ScheduleForm({
  token, patientId, planId, schedule, onSaved, onCancel
}) {
  const [values, setValues] = useState({
    vital_type_id: String(schedule?.vital_type_id ?? ''),
    frequency_type: schedule?.frequency_type ?? 'DAILY',
    scheduled_time: schedule?.scheduled_time ?? '',
    days_of_week: schedule?.days_of_week ?? [],
    interval_minutes: String(schedule?.interval_minutes ?? ''),
    grace_period_minutes: String(schedule?.grace_period_minutes ?? 30),
    escalation_delay_minutes: String(schedule?.escalation_delay_minutes ?? ''),
    expected_source: schedule?.expected_source ?? 'MANUAL',
    device_id: String(schedule?.device_id ?? ''),
    schedule_status: schedule?.schedule_status ?? 'ACTIVE'
  });

  const [catalog, setCatalog] = useState(null);
  const [devices, setDevices] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [loadError, setLoadError] = useState('');
  const saving = useRef(false);

  useEffect(() => {
    let active = true;

    Promise.all([
      clinicalApi.vitalTypes(token),
      clinicalApi.patientDevices(token, patientId)
    ]).then(([vitals, patientDevices]) => {
      if (!active) return;
      if (!Array.isArray(vitals) || !Array.isArray(patientDevices)) {
        throw new Error('Unexpected catalog or device response.');
      }
      setCatalog(vitals);
      setDevices(patientDevices);
    }).catch(err => {
      if (active) setLoadError(err.message || 'Unable to load form options.');
    });

    return () => { active = false; };
  }, [token, patientId]);

  const compatibleDevices = getCompatibleDevices(values.vital_type_id, devices);
  const selectedDevice = compatibleDevices.find(device => String(device.device_id) === values.device_id);

  function change(name, value) {
    setValues(old => ({
      ...old,
      [name]: value,
      ...((name === 'expected_source' ||
          (name === 'vital_type_id' && !getCompatibleDevices(value, devices)
            .some(device => String(device.device_id) === old.device_id))) ? { device_id: '' } : {})
    }));
  }

  function toggleDay(day) {
    setValues(old => ({
      ...old,
      days_of_week: old.days_of_week.includes(day)
        ? old.days_of_week.filter(d => d !== day)
        : [...old.days_of_week, day].sort((a, b) => a - b)
    }));
  }

  async function submit(e) {
    e.preventDefault();
    if (saving.current || !catalog) return;
    setError('');

    const v = values;
    const body = {
      frequency_type: v.frequency_type,
      scheduled_time: v.frequency_type === 'INTERVAL'
        ? null : v.scheduled_time || null,
      days_of_week: v.frequency_type === 'SPECIFIC_DAYS'
        ? v.days_of_week : null,
      interval_minutes: v.frequency_type === 'INTERVAL'
        ? Number(v.interval_minutes) : null,
      grace_period_minutes: Number(v.grace_period_minutes),
      escalation_delay_minutes: v.escalation_delay_minutes === ''
        ? null : Number(v.escalation_delay_minutes),
      expected_source: v.expected_source,
      device_id: v.expected_source === 'DEVICE'
        ? Number(v.device_id) : null
    };

    const validInteger = (n, min) =>
      Number.isInteger(n) && n >= min && n <= MAX_INT;

    if (!v.vital_type_id ||
        v.grace_period_minutes === '' ||
        !validInteger(body.grace_period_minutes, 0)) {
      setError('Select a vital type and enter a valid grace period.');
      return;
    }

    if (body.frequency_type !== 'INTERVAL' && !body.scheduled_time) {
      setError('Scheduled UTC time is required.');
      return;
    }

    if (body.frequency_type === 'SPECIFIC_DAYS' &&
        !body.days_of_week.length) {
      setError('Select at least one day.');
      return;
    }

    if (body.frequency_type === 'INTERVAL' &&
        !validInteger(body.interval_minutes, 1)) {
      setError('Enter a positive interval in minutes.');
      return;
    }

    if (body.escalation_delay_minutes !== null &&
        !validInteger(body.escalation_delay_minutes, 1)) {
      setError('Escalation delay must be a positive integer.');
      return;
    }

    if (body.expected_source === 'DEVICE' &&
        !selectedDevice) {
      setError('Select a compatible device for this patient.');
      return;
    }

    if (schedule) {
      body.schedule_status = v.schedule_status;

      if (body.schedule_status === 'ENDED' &&
          !window.confirm(
            'Ended schedules cannot be edited. Continue?'
          )) return;
    } else {
      body.vital_type_id = Number(v.vital_type_id);
    }

    saving.current = true;
    setBusy(true);

    try {
      const saved = schedule
        ? await clinicalApi.updateMonitoringSchedule(
            token, patientId, planId, schedule.schedule_id, body
          )
        : await clinicalApi.createMonitoringSchedule(
            token, patientId, planId, body
          );

      onSaved(saved);
    } catch (err) {
      setError(err.message || 'Unable to save monitoring schedule.');
    } finally {
      saving.current = false;
      setBusy(false);
    }
  }

  return <form className="cpm-form" onSubmit={submit}>
    <h3>{schedule ? 'Edit monitoring schedule' : 'Create monitoring schedule'}</h3>

    {loadError && <p role="alert" className="cpm-error">{loadError}</p>}
    {!catalog && !loadError && <p role="status">Loading form options…</p>}

    <fieldset disabled={busy || !catalog}>
      <div className="cpm-form-grid">
        <Field label="Vital type">
          <select required disabled={Boolean(schedule)}
            value={values.vital_type_id}
            onChange={e => change('vital_type_id', e.target.value)}>
            <option value="">Select vital type</option>
            {catalog?.map(v => <option key={v.vital_type_id}
              value={String(v.vital_type_id)}>
              {v.vital_name}
            </option>)}
          </select>
        </Field>

        <Field label="Frequency">
          <select value={values.frequency_type}
            onChange={e => change('frequency_type', e.target.value)}>
            <option value="DAILY">Daily</option>
            <option value="SPECIFIC_DAYS">Specific days</option>
            <option value="INTERVAL">Interval</option>
          </select>
        </Field>

        {values.frequency_type !== 'INTERVAL' &&
          <Field label="Scheduled time (UTC)">
            <input type="time" required step="1"
              value={values.scheduled_time}
              onChange={e => change('scheduled_time', e.target.value)}
            />
          </Field>}

        {values.frequency_type === 'INTERVAL' &&
          <Field label="Interval (minutes)">
            <input type="number" required min="1" max={MAX_INT} step="1"
              value={values.interval_minutes}
              onChange={e => change('interval_minutes', e.target.value)}
            />
          </Field>}

        {values.frequency_type === 'SPECIFIC_DAYS' &&
          <div className="cpm-wide">
            <p>Days of week</p>
            <div className="cpm-days">
              {DAYS.map((day, i) => <label key={day}>
                <input type="checkbox"
                  checked={values.days_of_week.includes(i + 1)}
                  onChange={() => toggleDay(i + 1)}
                />
                {day}
              </label>)}
            </div>
          </div>}

        <Field label="Grace period (minutes)">
          <input type="number" required min="0" max={MAX_INT} step="1"
            value={values.grace_period_minutes}
            onChange={e => change('grace_period_minutes', e.target.value)}
          />
        </Field>

        <Field label="Escalation delay (optional, minutes)">
          <input type="number" min="1" max={MAX_INT} step="1"
            value={values.escalation_delay_minutes}
            onChange={e => change('escalation_delay_minutes', e.target.value)}
          />
        </Field>

        <Field label="Expected source">
          <select value={values.expected_source}
            onChange={e => change('expected_source', e.target.value)}>
            <option value="MANUAL">Manual</option>
            <option value="DEVICE">Device</option>
          </select>
        </Field>

        {values.expected_source === 'DEVICE' &&
          <Field label="Patient device">
            <select required value={selectedDevice ? values.device_id : ''}
              onChange={e => change('device_id', e.target.value)}>
              <option value="">Select device</option>
              {compatibleDevices.map(d => <option key={d.device_id}
                value={String(d.device_id)}>
                {referenceLabel(d.device_id, d.device_name || d.device_type)}
              </option>)}
            </select>
            {catalog && compatibleDevices.length === 0 && <span>No compatible device is available for this measurement.</span>}
          </Field>}

        {schedule && <Field label="Schedule status">
          <select value={values.schedule_status}
            onChange={e => change('schedule_status', e.target.value)}>
            <option value="ACTIVE">Active</option>
            <option value="PAUSED">Paused</option>
            <option value="ENDED">Ended</option>
          </select>
        </Field>}
      </div>
    </fieldset>

    {error && <p role="alert" className="cpm-error">{error}</p>}
    <Actions busy={busy || !catalog} onCancel={onCancel}/>

    {!catalog && <button type="button" onClick={onCancel}>
      Close form
    </button>}
  </form>;
}
