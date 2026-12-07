import React, { useEffect, useState } from 'react';
import { clinicalApi } from '../shared/clinicalApi.js';
import AlertRuleForm from './AlertRuleForm.jsx';
const PAGE_SIZE = 10;
const label = v => v == null ? 'Not provided' : String(v).replaceAll('_', ' ');
const types = ['THRESHOLD','TREND_CONSECUTIVE','BASELINE_DEVIATION','PERSISTENCE'];
const severities = ['LOW','MEDIUM','HIGH','CRITICAL'];
export default function AlertRules({ token, patientId, plan }) {
  const [editor,setEditor] = useState(null);
  const [filters,setFilters] = useState({rule_type:'',severity:'',enabled:'',vital_type_id:''});
  const [page,setPage] = useState(0);
  const [revision,setRevision] = useState(0);
  const [result,setResult] = useState(null);
  const [catalog,setCatalog] = useState([]);
  const [expanded,setExpanded] = useState(null);
  const requestKey = JSON.stringify([patientId,plan.plan_id,filters,page,revision]);
  useEffect(() => {
    let active = true;
    clinicalApi.vitalTypes(token).then(rows => {if(active) setCatalog(rows.filter(v => Number(v.vital_type_id)>=1 && Number(v.vital_type_id)<=7));}).catch(()=>{if(active)setCatalog([]);});
    return () => {active=false;};
  },[token,revision]);
  useEffect(() => {
    let active=true;
    const query = Object.fromEntries(Object.entries(filters).filter(([,v])=>v!==''));
    clinicalApi.alertRules(token,{...query,patient_id:patientId,plan_id:plan.plan_id,limit:PAGE_SIZE+1,offset:page*PAGE_SIZE}).then(rows=>{if(active)setResult({key:requestKey,rows});}).catch(error=>{if(active)setResult({key:requestKey,error:error.message || 'Unable to load rules'});});
    return ()=>{active=false;};
  },[token,patientId,plan.plan_id,filters,page,revision,requestKey]);
  const current=result?.key===requestKey?result:null;
  function change(name,value){setFilters(old=>({...old,[name]:value}));setPage(0);setExpanded(null);}
  function move(n){setPage(n);setExpanded(null);}
  return <section className="mp-panel">
    <div className="mp-row"><div><h2>Clinical Alert Rules</h2><p>{plan.plan_name} · Plan #{plan.plan_id}</p></div><button type="button" onClick={()=>{setExpanded(null);setRevision(n=>n+1);}}>Refresh rules</button></div>
    {plan.status==='ACTIVE' && !editor && <button type="button" disabled={!catalog.length} onClick={()=>setEditor({rule:null})}>Create alert rule</button>}
    {editor && plan.status==='ACTIVE' && <AlertRuleForm key={editor.rule?.rule_id ?? 'new'} token={token} plan={plan} catalog={catalog} rule={editor.rule} onCancel={()=>setEditor(null)} onSaved={()=>{setEditor(null);setExpanded(null);setPage(0);setRevision(n=>n+1);}}/>}
    {plan.status!=='ACTIVE' && <p>Historical plan — read-only.</p>}
    <div className="mp-filters">
      <label>Vital<select value={filters.vital_type_id} onChange={e=>change('vital_type_id',e.target.value)}><option value="">All clinical vitals</option>{catalog.map(v=><option key={v.vital_type_id} value={v.vital_type_id}>{v.vital_name}</option>)}</select></label>
      <label>Rule type<select value={filters.rule_type} onChange={e=>change('rule_type',e.target.value)}><option value="">All types</option>{types.map(v=><option key={v}>{v}</option>)}</select></label>
      <label>Severity<select value={filters.severity} onChange={e=>change('severity',e.target.value)}><option value="">All severities</option>{severities.map(v=><option key={v}>{v}</option>)}</select></label>
      <label>Status<select value={filters.enabled} onChange={e=>change('enabled',e.target.value)}><option value="">All statuses</option><option value="true">Enabled</option><option value="false">Disabled</option></select></label>
    </div>
    <button type="button" onClick={()=>{setFilters({rule_type:'',severity:'',enabled:'',vital_type_id:''});move(0);}}>Reset filters</button>
    {!current ? <p role="status">Loading alert rules…</p> : current.error ? <p role="alert">{current.error}</p> : <>
      {!current.rows.length && <p>No matching alert rules.</p>}
      {current.rows.length>0 && <div className="mp-table-wrap"><table><thead><tr>{['Rule ID','Vital','Rule type','Severity','Status','Details'].map(h=><th key={h} scope="col">{h}</th>)}</tr></thead><tbody>{current.rows.slice(0,PAGE_SIZE).map(r=><React.Fragment key={r.rule_id}><tr><td>#{r.rule_id}</td><td>{r.vital_name}{r.measured_component ? ` — ${label(r.measured_component)}` : ''}</td><td>{label(r.rule_type)}</td><td>{r.severity}</td><td>{r.enabled?'Enabled':'Disabled'}</td><td><button type="button" aria-expanded={expanded===r.rule_id} onClick={()=>setExpanded(old=>old===r.rule_id?null:r.rule_id)}>{expanded===r.rule_id?'Hide details':'View details'}</button>{plan.status==='ACTIVE' && <button type="button" disabled={!!editor||!catalog.length} onClick={()=>setEditor({rule:r})}>Edit rule</button>}</td></tr>{expanded===r.rule_id && <tr><td colSpan={6}><dl className="mp-details">{Object.entries({'Low limit':r.low_limit,'High limit':r.high_limit,'Unit':r.canonical_unit,'Context type':r.context_type,'Context value':r.context_value,'Evaluation window (minutes)':r.evaluation_window==null?null:r.evaluation_window/60,'Escalation delay (minutes)':r.escalation_delay_minutes,'Rule parameters':r.rule_parameters==null?null:JSON.stringify(r.rule_parameters),'Created (UTC)':r.created_at}).map(([k,v])=><div key={k}><dt>{k}</dt><dd>{v==null?'Not provided':String(v)}</dd></div>)}</dl></td></tr>}</React.Fragment>)}</tbody></table></div>}
      <div className="mp-row"><button type="button" disabled={!page} onClick={()=>move(page-1)}>Previous</button><span>Page {page+1}</span><button type="button" disabled={current.rows.length<=PAGE_SIZE} onClick={()=>move(page+1)}>Next</button></div>
    </>}
  </section>;
}
