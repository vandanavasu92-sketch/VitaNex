import { readableLabel } from '../shared/clinicalPresentation.js';
import React,{useEffect,useState} from 'react';
import {clinicalApi} from '../shared/clinicalApi.js';
import './clinicalPages.css';
export const label = readableLabel;
export const date=v=>v?new Date(v).toLocaleString(undefined,{timeZone:'UTC'})+' UTC':'—';
export const types=['PATIENT_CALL','REMEASURE','MEDICATION_REVIEW','APPOINTMENT','DEVICE_CHECK','OTHER'];
export const outcomes=['NO_ACTION_NEEDED','CONTINUE_MONITORING','FOLLOW_UP_REQUIRED','PATIENT_CONTACTED','FALSE_ALARM'];
export const notes=['OBSERVATION','ASSESSMENT','PLAN','PATIENT_CONTACT','GENERAL'];
export function useRows(token,method,params={},patient=null,enabled=true,paged=true){
 const [page,setPage]=useState(0),[revision,setRevision]=useState(0),[result,setResult]=useState(null);
 const query=JSON.stringify(params),key=JSON.stringify([token,method,query,patient,enabled,page,revision]);
 useEffect(()=>{if(!enabled)return;let active=true;const args={...JSON.parse(query),...(paged?{limit:11,offset:page*10}:{})};
 Promise.resolve().then(()=>patient===null?clinicalApi[method](token,args):clinicalApi[method](token,patient,args)).then(rows=>{if(active)setResult({key,rows});}).catch(e=>{if(active)setResult({key,error:e.message});});return()=>{active=false;};},[key]);
 const current=result?.key===key?result:null;const rows=current?.rows||[];
 return {rows:paged?rows.slice(0,10):rows,page,setPage,more:rows.length>10,loading:enabled&&!current,error:current?.error,refresh:()=>setRevision(n=>n+1)};
}
export function Select({title,value,onChange,options,empty='All',required=false}){return <label>{title}<select value={value} required={required} onChange={e=>onChange(e.target.value)}>{empty!==null&&<option value="">{empty}</option>}{options.map(o=>typeof o==='string'?<option key={o} value={o}>{label(o)}</option>:<option key={o.value} value={o.value}>{o.label}</option>)}</select></label>}
export function PatientSelect({patients,value,onChange,empty='All patients',required=false}){return <Select title="Patient" value={value} onChange={onChange} empty={empty} required={required} options={patients.map(p=>({value:p.patient_id,label:`${p.first_name} ${p.last_name} (#${p.patient_id})`}))}/>}
export function Page({title,description,children}){return <section className="clp-page"><div className="cp-page-heading"><div><h1>{title}</h1><p>{description}</p></div></div>{children}</section>}
export function Results({data,children}){return <div className="cp-card clp-card"><button onClick={data.refresh}>Refresh</button>{data.loading?<p role="status">Loading…</p>:data.error?<p role="alert">{data.error}</p>:data.rows.length?children:<p>No matching records.</p>}<div className="clp-nav"><button disabled={data.loading||data.page===0} onClick={()=>data.setPage(p=>p-1)}>Previous</button><span>Page {data.page+1}</span><button disabled={data.loading||!data.more} onClick={()=>data.setPage(p=>p+1)}>Next</button></div></div>}
export function useWrite(refresh){const [busy,setBusy]=useState(false),[message,setMessage]=useState(''),[error,setError]=useState('');async function run(fn){if(busy)return;setBusy(true);setMessage('');setError('');try{await fn();setMessage('Saved successfully.');refresh();}catch(e){setError(e.message);}finally{setBusy(false);}}return {busy,run,message,error};}
export function Feedback({write}){return <>{write.error&&<p role="alert">{write.error}</p>}{write.message&&<p role="status">{write.message}</p>}</>}
