import { referenceLabel } from '../shared/clinicalPresentation.js';
import React, { useEffect, useState } from 'react';
import { clinicalApi } from '../shared/clinicalApi.js';
import './patientMonitoring.css';
import { PlanForm, ScheduleForm } from './MonitoringForms.jsx';

const PAGE_SIZE = 10;
const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const label = value => value == null ? 'Not provided' : String(value).replaceAll('_', ' ').toLowerCase().replace(/\b\w/g, c => c.toUpperCase());
const minutes = value => value == null ? 'Not provided' : `${value} minutes`;
function date(value) {
  if (!value) return 'Not provided';
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? 'Not provided' : d.toLocaleDateString('en-US', {timeZone:'UTC', year:'numeric', month:'short', day:'numeric'});
}
function time(value) {
  if (!value) return 'Not applicable';
  const d = new Date(`2000-01-01T${value}Z`);
  return Number.isNaN(d.getTime()) ? 'Not provided' : `${d.toLocaleTimeString('en-US',{hour:'numeric',minute:'2-digit',timeZone:'UTC'})} UTC`;
}
function frequency(s) {
  if (s.frequency_type === 'DAILY') return `Daily at ${time(s.scheduled_time)}`;
  if (s.frequency_type === 'SPECIFIC_DAYS') return `${(s.days_of_week || []).map(n => DAYS[n-1]).filter(Boolean).join(', ') || 'Specific days'} at ${time(s.scheduled_time)}`;
  if (s.frequency_type === 'INTERVAL') return s.interval_minutes === 60 ? 'Every hour' : s.interval_minutes > 0 ? `Every ${s.interval_minutes} minutes` : 'Interval monitoring';
  return label(s.frequency_type);
}
function Field({name, children}) { return <div className="cpm-field"><span>{name}</span><strong>{children}</strong></div>; }
function Schedules({token, patientId, planId, revision, planStatus, canManage}) {
  const [editor, setEditor] = useState(null);
  const [notice, setNotice] = useState('');

  function saved() {
    setEditor(null);
    setNotice('Monitoring schedule saved successfully.');
    setPage(0);
    setExpanded(null);
    setRetry(n => n + 1);
  }
  const [page,setPage] = useState(0);
  const [expanded,setExpanded] = useState(null);
  const [result,setResult] = useState(null);
  const [retry,setRetry] = useState(0);
  const requestKey = `${page}:${revision}:${retry}`;
  useEffect(() => {
    let active = true;
    clinicalApi.patientMonitoringSchedules(token,patientId,planId,{limit:PAGE_SIZE+1,offset:page*PAGE_SIZE})
      .then(rows => {if(active) setResult({key:requestKey,rows});})
      .catch(error => {if(active) setResult({key:requestKey,error:error.message || 'Unable to load schedules'});});
    return () => {active=false;};
  },[token,patientId,planId,page,revision,retry,requestKey]);
  const current = result?.key === requestKey ? result : null;
  function move(next) {setExpanded(null);setPage(next);}
  return <div className="cpm-schedules">
    <div className="cpm-row">
      <h3>Monitoring schedules</h3>
      {canManage && !editor &&
        <button type="button" onClick={() => {
          setNotice('');
          setEditor({ mode: 'create' });
        }}>Add schedule</button>}
    </div>

    {notice && <p role="status" className="cpm-success">{notice}</p>}

    {editor && <ScheduleForm
      key={editor.schedule?.schedule_id ?? 'new'}
      token={token}
      patientId={patientId}
      planId={planId}
      schedule={editor.schedule}
      onSaved={saved}
      onCancel={() => setEditor(null)}
    />}
    {!current ? <p role="status">Loading schedules…</p> : current.error ? <div role="alert" className="cpm-error">{current.error} <button type="button" onClick={()=>setRetry(n=>n+1)}>Retry</button></div> : <>
      {current.rows.length===0 && <p>No schedules on this page.</p>}
      {current.rows.slice(0,PAGE_SIZE).map(s=><article className="cpm-schedule" key={s.schedule_id}>
        <div className="cpm-row"><div><strong>{s.vital_name}</strong><p>{frequency(s)} · {label(s.expected_source)}</p></div><span className="cpm-status">{label(s.schedule_status)}</span><button type="button" aria-expanded={expanded===s.schedule_id} onClick={()=>setExpanded(old=>old===s.schedule_id?null:s.schedule_id)}>{expanded===s.schedule_id?'Hide details':'View details'}</button></div>
        {expanded===s.schedule_id && <div className="cpm-grid cpm-details">
          <Field name="Schedule ID">#{s.schedule_id}</Field><Field name="Unit">{s.canonical_unit || 'Not provided'}</Field>
          <Field name="Frequency">{frequency(s)}</Field><Field name="Expected source">{label(s.expected_source)}</Field>
          <Field name="Grace period">{minutes(s.grace_period_minutes)}</Field><Field name="Escalation delay">{minutes(s.escalation_delay_minutes)}</Field>
          <Field name="Associated device">{referenceLabel(s.device_id, s.device_name, 'Not assigned')}</Field><Field name="Plan status">{label(planStatus)}</Field>
          {canManage && s.schedule_status !== 'ENDED' && !editor &&
            <div className="cpm-wide">
              <button type="button" onClick={() => {
                setNotice('');
                setEditor({ mode: 'edit', schedule: s });
              }}>Edit schedule</button>
            </div>}
          {[8,9].includes(Number(s.vital_type_id)) && <p className="cpm-wide">Informational wellness measurement; not a clinical alert-rule vital.</p>}
        </div>}
      </article>)}
      <div className="cpm-pagination"><button type="button" disabled={page===0} onClick={()=>move(page-1)}>Previous</button><span>Page {page+1}</span><button type="button" disabled={current.rows.length<=PAGE_SIZE} onClick={()=>move(page+1)}>Next</button></div>
    </>}
  </div>;
}
export default function PatientMonitoring({token, patientId, refreshKey = 0, onPlanChange,}) {
  const [revision,setRevision] = useState(0);
  const [editor,setEditor] = useState(null);
  const [notice,setNotice] = useState('');
  const [profile,setProfile] = useState(null);

  useEffect(() => {
    let active = true;
    setProfile(null);

    clinicalApi.clinicianProfile(token)
      .then(row => { if (active) setProfile(row); })
      .catch(() => { if (active) setProfile(null); });

    return () => { active = false; };
  }, [token]);

  function saved(row) {
    setEditor(null);
    setNotice('Monitoring plan saved successfully.');
    setSelected(String(row.plan_id));
    setRevision(n => n + 1);
  }
  const [result,setResult] = useState(null);
  const [selected,setSelected] = useState('');
  const requestKey = `${patientId}:${refreshKey}:${revision}`;
  useEffect(()=>{
    let active=true;
    clinicalApi.patientMonitoringPlans(token,patientId).then(rows=>{
      if(active) {setResult({key:requestKey,rows});setSelected(old=>rows.some(p=>String(p.plan_id)===old)?old:String(rows[0]?.plan_id ?? ''));}
    }).catch(error=>{if(active)setResult({key:requestKey,error:error.message || 'Unable to load monitoring plans'});});
    return ()=>{active=false;};
  },[token,patientId,refreshKey,revision,requestKey]);
  const current=result?.key===requestKey?result:null;
  const plan=current?.rows?.find(p=>String(p.plan_id)===selected);

  const canManage = Boolean(
    profile?.clinician_id &&
    plan?.status === 'ACTIVE' &&
    String(profile.clinician_id) === String(plan.clinician_id)
  );

  const hasActivePlan = current?.rows?.some(
    p => p.status === 'ACTIVE'
  );

  useEffect(() => {
    setEditor(null);
    setNotice('');
  }, [patientId, token]);
  useEffect(() => {
    onPlanChange?.(plan ?? null);
  }, [plan, onPlanChange]);
  return <section className="cpm-section">
    <div className="cpm-row"><div><h2>Monitoring Plan &amp; Schedules</h2><p>Review assigned monitoring plans and measurement schedules.</p></div><button type="button" onClick={()=>setRevision(n=>n+1)}>Refresh</button></div>
    {notice && <p role="status" className="cpm-success">{notice}</p>}

    {current?.rows && profile?.clinician_id && !editor &&
      <div className="cpm-form-actions">
        {!hasActivePlan &&
          <button type="button" onClick={() => {
            setNotice('');
            setEditor({ mode: 'create' });
          }}>Create monitoring plan</button>}

        {canManage &&
          <button type="button" onClick={() => {
            setNotice('');
            setEditor({ mode: 'edit', plan });
          }}>Edit monitoring plan</button>}
      </div>}

    {editor && <PlanForm
      key={`${patientId}:${editor.plan?.plan_id ?? 'new'}`}
      token={token}
      patientId={patientId}
      plan={editor.plan}
      onSaved={saved}
      onCancel={() => setEditor(null)}
    />}

    {!current ? <p role="status">Loading monitoring plans…</p> : current.error ? <p role="alert" className="cpm-error">{current.error}</p> : current.rows.length===0 ? <p>No monitoring plans found.</p> : <>
      <label className="cpm-select">Monitoring plan<select value={selected} disabled={Boolean(editor)} onChange={e=>setSelected(e.target.value)}>{current.rows.map(p=><option key={p.plan_id} value={String(p.plan_id)}>{p.plan_name} — {label(p.status)} (#{p.plan_id})</option>)}</select></label>
      {plan && <><div className="cpm-plan"><div className="cpm-row"><h3>{plan.plan_name}</h3><span className="cpm-status">{label(plan.status)}</span></div><div className="cpm-grid"><Field name="Plan ID">#{plan.plan_id}</Field><Field name="Responsible clinician">{referenceLabel(plan.clinician_id, plan.clinician_name)}</Field><Field name="Start date">{date(plan.start_date)}</Field><Field name="End date">{date(plan.end_date)}</Field><Field name="Created date (UTC)">{date(plan.created_at)}</Field></div>{plan.status==='ACTIVE' && plan.end_date && plan.end_date < new Date().toISOString().slice(0,10) && <p className="cpm-warning">The recorded end date has passed; the stored plan status remains Active.</p>}</div>
      <Schedules key={`${patientId}:${plan.plan_id}:${requestKey}`} token={token} patientId={patientId} planId={plan.plan_id}
        revision={requestKey}
        planStatus={plan.status}
        canManage={canManage && !editor}
      /></>}
    </>}
  </section>;
}
