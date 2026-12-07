import React, {useState, useRef} from 'react';
import {clinicalApi} from '../shared/clinicalApi.js';
const types=['THRESHOLD','TREND_CONSECUTIVE','BASELINE_DEVIATION','PERSISTENCE'];
const contexts={1:{POSTURE:['SEATED','STANDING'],ACTIVITY_STATE:['RESTING','POST_EXERCISE'],MEASUREMENT_ATTEMPT:['INITIAL','REPEAT']},2:{ACTIVITY_STATE:['RESTING','WALKING','EXERCISING','SLEEPING']},4:{MEAL_TIMING:['FASTING','PRE_MEAL','POST_MEAL','BEDTIME']},5:{MEASUREMENT_SITE:['ORAL','AXILLARY','TYMPANIC','TEMPORAL']},6:{TIME_OF_DAY:['MORNING','EVENING'],MEAL_STATE:['BEFORE_MEAL','AFTER_MEAL'],CLOTHING:['CLOTHED','UNCLOTHED']},7:{ACTIVITY_STATE:['RESTING','SLEEPING','EXERCISING']}};
const str=v=>v==null?'':String(v);
export default function AlertRuleForm({token,plan,catalog,rule,onCancel,onSaved}){
 const p=rule?.rule_parameters||{};
 const [f,setF]=useState({vital:str(rule?.vital_type_id),type:rule?.rule_type||'THRESHOLD',component:rule?.measured_component||'',low:str(rule?.low_limit),high:str(rule?.high_limit),direction:p.direction||'ABOVE',threshold:str(p.threshold??(p.direction==='BELOW'?rule?.low_limit:rule?.high_limit)),count:str(p.count??p.minimum_count),deviation:str(p.deviation_percent),window:rule?.evaluation_window==null?'':str(rule.evaluation_window/60),delay:str(rule?.escalation_delay_minutes),severity:rule?.severity||'',context:rule?.context_type||'',value:rule?.context_value||'',enabled:rule?.enabled??false});
 const [busy,setBusy]=useState(false),[error,setError]=useState(''); const lock=useRef(false);
 const set=(k,v)=>setF(old=>({...old,[k]:v}));
 const ctx=contexts[Number(f.vital)]||{}; const threshold=f.type==='THRESHOLD',baseline=f.type==='BASELINE_DEVIATION';
 const select=(name,key,options,required=false,disabled=false)=><label>{name}<select value={f[key]} required={required} disabled={disabled||busy} onChange={e=>set(key,e.target.value)}><option value="">Select / none</option>{options.map(v=><option key={v} value={v}>{v}</option>)}</select></label>;
 const number=(name,key,required=false,min,step='any',max)=><label>{name}<input type="number" value={f[key]} required={required} min={min} max={max} step={step} disabled={busy} onChange={e=>set(key,e.target.value)}/></label>;
 async function submit(e){e.preventDefault();if(lock.current||plan.status!=='ACTIVE')return;setError('');
  try{
   const numeric=(v)=>{if(v==='')return null;const n=Number(v);if(!Number.isFinite(n))throw Error('Enter finite numeric values.');return n;};
   const low=numeric(f.low),high=numeric(f.high);if(low!==null&&high!==null&&low>=high)throw Error('Low limit must be less than high limit.');if(threshold&&low===null&&high===null)throw Error('Enter at least one limit.');
   const params=threshold?null:{...p,direction:f.direction};if(!threshold){if(baseline){if(!(numeric(f.deviation)>0))throw Error('Enter a positive deviation.');params.deviation_percent=f.deviation;}else{if(f.threshold===''||!Number.isInteger(numeric(f.count))||Number(f.count)<1)throw Error('Enter a threshold and positive integer count.');params.threshold=f.threshold;params.count=Number(f.count);}}
   const window=threshold||f.window===''?null:numeric(f.window)*60;if(window!==null&&(!(window>0)||!Number.isFinite(window)))throw Error('Evaluation window must be positive.');if((baseline||f.type==='PERSISTENCE')&&window===null)throw Error('Evaluation window is required.');
   const body={low_limit:f.low||null,high_limit:f.high||null,rule_parameters:params,severity:f.severity,evaluation_window:window,escalation_delay_minutes:numeric(f.delay),enabled:f.enabled,context_type:f.context||null,context_value:f.value||null};
   if(!rule)Object.assign(body,{plan_id:plan.plan_id,vital_type_id:Number(f.vital),rule_type:f.type,measured_component:Number(f.vital)===1?f.component:null});
   lock.current=true;setBusy(true);if(rule)await clinicalApi.updateAlertRule(token,rule.rule_id,body);else await clinicalApi.createAlertRule(token,body);onSaved();
  }catch(e){setError(e.message||'Unable to save rule');}finally{lock.current=false;setBusy(false);}
 }
 return <form className="mp-rule-form" onSubmit={submit}><h3>{rule?`Edit rule #${rule.rule_id}`:'Create alert rule'}</h3><p>{plan.plan_name} · Plan #{plan.plan_id}</p><fieldset disabled={busy}><div className="mp-filters">
 <label>Clinical vital<select required disabled={!!rule} value={f.vital} onChange={e=>setF(old=>({...old,vital:e.target.value,component:'',context:'',value:''}))}><option value="">Select vital</option>{catalog.map(v=><option key={v.vital_type_id} value={v.vital_type_id}>{v.vital_name} ({v.canonical_unit})</option>)}</select></label>
 {select('Rule type','type',types,true,!!rule)}{Number(f.vital)===1&&select('Measured component','component',['SYSTOLIC','DIASTOLIC'],true,!!rule)}
 {number('Low limit','low')}{number('High limit','high')}{!threshold&&<>{select('Direction','direction',['ABOVE','BELOW'],true)}{baseline?number('Deviation percent','deviation',true,0):<>{number('Threshold','threshold',true)}{number('Reading count','count',true,1,1,2147483647)}</>}{number('Evaluation window (minutes)','window',baseline||f.type==='PERSISTENCE',0)}</>}
 {select('Severity','severity',['LOW','MEDIUM','HIGH','CRITICAL'],true)}{number('Escalation delay (minutes)','delay',false,1,1,2147483647)}
 <label>Context type<select value={f.context} onChange={e=>setF(old=>({...old,context:e.target.value,value:''}))}><option value="">None</option>{Object.keys(ctx).map(v=><option key={v}>{v}</option>)}</select></label>{f.context&&select('Context value','value',ctx[f.context]||[],true)}
 </div><label className="mp-check"><input type="checkbox" checked={f.enabled} onChange={e=>set('enabled',e.target.checked)}/>Enabled</label></fieldset><p>Configure limits explicitly. New rules start disabled unless enabled here.</p>{error&&<p role="alert">{error}</p>}<div className="mp-row"><button type="submit" disabled={busy||plan.status!=='ACTIVE'}>{busy?'Saving…':'Save rule'}</button><button type="button" disabled={busy} onClick={onCancel}>Cancel</button></div></form>;
}
