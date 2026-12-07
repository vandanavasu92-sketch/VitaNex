import React, { useEffect, useState } from 'react';
import { useSearchParams, Link } from 'react-router-dom';
import { clinicalApi } from '../shared/clinicalApi.js';
import PatientMonitoring from './PatientMonitoring.jsx';
import AlertRules from './AlertRules.jsx';
import './monitoringPlans.css';

function PatientWorkspace({ token, patientId }) {
  const [plan, setPlan] = useState(null);
  return <>
    <PatientMonitoring token={token} patientId={patientId} onPlanChange={setPlan} />
    {plan && String(plan.patient_id) === patientId && <AlertRules key={`${patientId}:${plan.plan_id}`} token={token} patientId={patientId} plan={plan} />}
  </>;
}

export default function MonitoringPlans({ token }) {
  const [params, setParams] = useSearchParams();
  const patientId = params.get('patient_id') || '';
  const [result, setResult] = useState(null);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let active = true;
    clinicalApi.assignedPatients(token).then(rows => {
      if (active) setResult({ rows, revision, token });
    }).catch(error => {
      if (active) setResult({ error: error.message || 'Unable to load assigned patients', revision, token });
    });
    return () => { active = false; };
  }, [token, revision]);
  const current = result?.revision === revision && result?.token === token ? result : null;
  const patient = current?.rows?.find(p => String(p.patient_id) === patientId);
  function selectPatient(value) {
    const next = new URLSearchParams(params);
    if (value) next.set('patient_id', value); else next.delete('patient_id');
    setParams(next);
  }
  return <section className="mp-page">
    <div className="cp-page-heading"><div><h1>Monitoring Plans</h1><p>Review monitoring configurations and clinical alert rules for assigned patients.</p></div></div>
    <div className="mp-panel">
      <div className="mp-row"><h2>Assigned patient</h2><button type="button" onClick={() => setRevision(n => n + 1)}>Refresh patients</button></div>
      {!current ? <p role="status">Loading assigned patients…</p> : current.error ? <p role="alert">{current.error}</p> : <>
        <label>Patient<select value={patient ? patientId : ''} onChange={e => selectPatient(e.target.value)}><option value="">Select an assigned patient</option>{current.rows.map(p => <option key={p.patient_id} value={String(p.patient_id)}>{p.first_name} {p.last_name} (#{p.patient_id})</option>)}</select></label>
        {patientId && !patient && <p role="alert">The requested patient is not in your assigned patient list.</p>}
        {!current.rows.length && <p>No assigned patients found.</p>}
        {patient && <Link to={`/clinician/patients/${patientId}`}>View patient record</Link>}
      </>}
    </div>
    {patient && <PatientWorkspace key={patientId} token={token} patientId={patientId} />}
  </section>;
}
