import { useEffect, useState } from 'react';
import { readableLabel, notificationMessage } from "../shared/clinicalPresentation.js";
import { ResponsiveContainer, LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, Legend } from 'recharts';
import { patientApi, loadTrend } from '../shared/patientApi.js';
import { nextSchedulePreview } from '../shared/monitoringSchedule.js';
import './patient.css';

const date = (v) => v ? new Date(v).toLocaleDateString(undefined, {month:'short', day:'numeric', year:'numeric'}) : '—';
const stamp = (v) => v ? `${date(v)} · ${new Date(v).toLocaleTimeString(undefined,{hour:'numeric',minute:'2-digit'})}` : '—';
const human = (v) => (v || '').replaceAll('_',' ').toLowerCase().replace(/^./, c => c.toUpperCase());
const name = (v) => v?.vital_type_id === 3 ? 'SpO₂' : human(v?.vital_name);
const number = (v) => v == null ? null : Number(v);
const displayUnit = (v) => v?.vital_type_id === 5 && v?.canonical_unit === 'C' ? '°C' : (v?.canonical_unit || '');
function value(v) {
  if (!v) return '—';

  if (v.systolic != null && v.diastolic != null)
    return `${v.systolic}/${v.diastolic} ${v.canonical_unit || 'mmHg'}`;

  if (v.raw_value === 'HI' || v.raw_value === 'LO')
    return v.raw_value;

  const n = v.numeric_value ?? v.total_steps ?? v.duration_minutes;

  return n == null ? '—' : `${n}${v.canonical_unit === '%' ? '%' : ` ${displayUnit(v)}`}`.trim();
}
const summaryVitals = [{id:3,label:'SpO₂'},{id:4,label:'Blood Glucose'},{id:5,label:'Temperature'}];
const periods = [{hours:24,label:'24 hours'},{hours:168,label:'7 days'},{hours:720,label:'30 days'}];
function VitalIcon({id}) {
  return <svg className="pd-vital-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{id===5 ? <><path d="M10 14.5V5a2 2 0 0 1 4 0v9.5a4 4 0 1 1-4 0Z"/><path d="M12 10v7"/></> : id===4 ? <><rect x="4" y="3" width="16" height="18" rx="3"/><path d="M7 13h3l2-4 2 4h3"/></> : <path d="M12 3C9 7 5 11 5 15a7 7 0 0 0 14 0c0-4-4-8-7-12Z M8 15a4 4 0 0 0 4 4"/>}</svg>;
}
export default function PatientDashboard({ token, onNavigate: go, onPatientLoaded }) {
  const [data,setData] = useState(null), [error,setError] = useState(''), [attempt,setAttempt] = useState(0);
  const [selected,setSelected] = useState(3), [trend,setTrend] = useState(null), [trendError,setTrendError] = useState(''), [trendAttempt,setTrendAttempt] = useState(0);
  const [hours,setHours] = useState(168);
  useEffect(() => {
    const ctrl = new AbortController(); setData(null); setError('');
    patientApi.dashboard(token,ctrl.signal).then(d => {if(!ctrl.signal.aborted) {setData(d); onPatientLoaded(d.patient);}}).catch(e => {if(!ctrl.signal.aborted) setError(e.message);});
    return () => ctrl.abort();
  },[token,attempt,onPatientLoaded]);
  useEffect(() => {
    if (!data) return;
    const ctrl = new AbortController(); setTrend(null); setTrendError('');
    loadTrend(token,selected,ctrl.signal,hours).then(t => {if(!ctrl.signal.aborted) setTrend(t);}).catch(e => {if(!ctrl.signal.aborted) setTrendError(e.message);});
    return () => ctrl.abort();
  },[token,selected,data,trendAttempt,hours]);
  const now = new Date(), hour = now.getHours();
  const greeting = hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening';
  const next = data?.open_followups[0];
  const occurrence = data?.next_scheduled_reading;
  const schedule = occurrence ?? nextSchedulePreview(data?.monitoring_schedules, data?.monitoring_plan, now);
  const vital = data?.latest_vitals.find(v=>v.vital_type_id===selected);
  const activities = data ? [
    ...data.recent_readings.map(r=>({key:`r${r.reading_id}`,title:`${name(r)} reading received`,detail:`${stamp(r.recorded_at)} · ${value(r)}`,at:r.recorded_at})),
    ...data.notifications.recent.map(n=>({key:`n${n.notification_id}`,title:n.title,detail:notificationMessage(n, stamp),at:n.sent_at})),
    ...data.open_followups.map(f=>({key:`f${f.followup_id}`,title:'Follow-up assigned',detail:`${f.description} · Due ${date(f.due_at)}`,at:f.assigned_at})),
  ].sort((a,b)=>new Date(b.at)-new Date(a.at)).slice(0,3) : [];
  const points = trend?.readings.map(r=>({time:new Date(r.recorded_at).getTime(),value:number(r.numeric_value),systolic:number(r.systolic),diastolic:number(r.diastolic)})) || [];
  const spo2Values = points.map(p=>p.value).filter(Number.isFinite);
  const spo2Low = Math.max(0, Math.min(98, Math.floor(Math.min(...spo2Values, 98) / 2) * 2));
  const spo2Step = Math.max(2, Math.ceil((100-spo2Low)/12)*2);
  const spo2Ticks = [100];
  for(let tick=100-spo2Step;tick>=spo2Low;tick-=spo2Step) spo2Ticks.unshift(tick);
  return <main className="pd-content">
    <header className="pd-banner"><div>{now.toLocaleDateString(undefined,{weekday:'long',month:'long',day:'numeric'}).toUpperCase()}</div><h1>{greeting}{data ? `, ${data.patient.first_name}` : ''}</h1><p>Your readings, care tasks, and notifications—all in one place.</p><button onClick={()=>go('Add Reading')}>+ Add a reading</button></header>
    {error ? <div className="pd-card" role="alert">{error} <button onClick={()=>setAttempt(a=>a+1)}>Retry</button></div> : !data ? <p role="status">Loading dashboard…</p> : <>
      <section aria-labelledby="pd-latest-title">
        <h2 id="pd-latest-title" className="pd-section-title">Your latest vitals</h2>
        <div className="pd-three pd-vitals">{summaryVitals.map(({id,label})=>{
          const reading = data.latest_vitals.find(v=>v.vital_type_id===id);
          return <article className="pd-card" key={id}><div className="pd-vital-label"><VitalIcon id={id}/><span>{label}</span></div><strong className="pd-stat">{value(reading)}</strong><p>{reading?.recorded_at ? `Measured · ${stamp(reading.recorded_at)}` : 'No readings available'}</p>{reading?.quality_status && reading.quality_status !== 'VALID' && <p>Quality: {human(reading.quality_status)}</p>}</article>;
        })}</div>
      </section>
      <section className="pd-two pd-summary" aria-label="Care summary">
        <article className="pd-card"><p>Pending follow-ups</p><strong className="pd-stat">{data.followup_summary.open_count}</strong><p>Open actions</p></article>
        <article className="pd-card"><p>Unread notifications</p><strong className="pd-stat">{data.notifications.unread_count}</strong><p>Care team updates</p></article>
      </section>
      <section className="pd-two pd-actions"><article className="pd-card"><h2>Your next action</h2>{next ? <><p>{readableLabel(next.followup_type)}</p><h3>{next.description}</h3><p>{next.is_overdue ? 'Overdue' : 'Due'} {date(next.due_at)}</p></> : <p>No pending actions</p>}<button onClick={()=>go('My Follow-ups')}>View follow-up →</button></article>
      <article className="pd-card"><h2>Monitoring schedule</h2>{schedule ? <><p>{occurrence ? 'Next scheduled reading' : 'Next measurement (calculated from your schedule)'}</p><h3>{name(schedule)} measurement</h3><p>{stamp(schedule.due_at)}</p></> : <p>{data.monitoring_plan?.effective_status==='ACTIVE'?'No upcoming measurements':'No active monitoring plan'}</p>}<button onClick={()=>go('My Plan')}>View monitoring plan →</button></article></section>
      <section className="pd-two pd-bottom"><article className="pd-card"><h2>Your vital trend</h2><div className="pd-chart-header"><select aria-label="Vital type" value={selected} onChange={e=>{setTrend(null);setTrendError('');setSelected(Number(e.target.value));}}>{data.latest_vitals.map(v=><option key={v.vital_type_id} value={v.vital_type_id}>{name(v)}</option>)}</select><div className="pd-periods" role="group" aria-label="Trend time period">{periods.map(p=><button key={p.hours} aria-pressed={hours===p.hours} onClick={()=>{if(hours!==p.hours){setTrend(null);setTrendError('');setHours(p.hours);}}}>{p.label}</button>)}</div></div>
      {trendError ? <p role="alert">{trendError} <button onClick={()=>setTrendAttempt(a=>a+1)}>Retry</button></p> : !trend ? <p role="status">Loading trend…</p> : !points.length ? <p>No valid readings available</p> : <><p className="pd-dates">{stamp(trend.start)} – {stamp(trend.end)} · Ending at latest valid reading</p><div className="pd-chart"><ResponsiveContainer width="100%" height="100%"><LineChart data={points} margin={{top:16,right:34,left:5,bottom:8}}><CartesianGrid vertical={false} stroke="#e0e7e6"/><XAxis dataKey="time" type="number" scale="time" domain={[trend.start.getTime(),trend.end.getTime()]} tickFormatter={t=>hours===24?new Date(t).toLocaleTimeString(undefined,{hour:'numeric',minute:'2-digit'}):new Date(t).toLocaleDateString(undefined,{month:'short',day:'numeric'})} tick={{fontSize:13}}/><YAxis domain={selected===3 ? [spo2Low, 101] : ['auto','auto']} ticks={selected===3 ? spo2Ticks : undefined} tick={{fontSize:13}} width={58} tickFormatter={v=>selected===3?`${v}%`:v}/><Tooltip labelFormatter={t=>stamp(t)} formatter={(v,n)=>[`${v} ${displayUnit(vital)}`,n]}/>{selected===1 ? <><Legend/><Line type="linear" dataKey="systolic" name="Systolic" stroke="#087e78" strokeWidth={2} dot={{r:3}} isAnimationActive={false}/><Line type="linear" dataKey="diastolic" name="Diastolic" stroke="#7559a3" strokeWidth={2} dot={{r:3}} isAnimationActive={false}/></> : <Line type="linear" dataKey="value" name={name(vital)} stroke="#087e78" strokeWidth={3} dot={{r:3,fill:'white',strokeWidth:2}} isAnimationActive={false}/>}</LineChart></ResponsiveContainer></div><p>Latest valid reading: {value(trend.readings.at(-1))}</p></>}
      </article><article className="pd-card"><h2>Recent care activity</h2>{activities.length ? activities.map(a=><div className="pd-activity" key={a.key}><h3>{a.title}</h3><p>{a.detail}</p></div>) : <p>No recent care activity</p>}<button className="pd-link" onClick={()=>go('My Follow-ups')}>View follow-ups →</button></article></section>
    </>}
    </main>;
}
