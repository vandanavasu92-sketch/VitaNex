import {useEffect, useState} from 'react';
import {patientApi} from '../shared/patientApi.js';

const show = v => v == null || v === '' ? 'Not provided' : String(v);
const utcDate = v => v ? new Date(v).toLocaleDateString(undefined, {timeZone:'UTC',month:'short',day:'numeric',year:'numeric'}) : '—';
const date = v => v ? new Date(v.length === 10 ? `${v}T00:00:00` : v).toLocaleDateString(undefined,{month:'short',day:'numeric',year:'numeric'}) : '—';
function Detail({label,value}) {return <div className="pd-detail"><dt>{label}</dt><dd>{show(value)}</dd></div>;}
export default function PatientProfile({token,onPatientLoaded}) {
  const [profile,setProfile]=useState(null), [error,setError]=useState(''), [attempt,setAttempt]=useState(0);
  const [editing,setEditing]=useState(false), [saving,setSaving]=useState(false), [success,setSuccess]=useState('');
  const [email,setEmail]=useState(''), [phone,setPhone]=useState(''), [password,setPassword]=useState('');
  useEffect(()=>{
    const ctrl=new AbortController();setError('');setProfile(null);
    patientApi.profile(token,ctrl.signal).then(p=>{if(!ctrl.signal.aborted){setProfile(p);onPatientLoaded(p);}}).catch(e=>{if(!ctrl.signal.aborted)setError(e.message);});
    return ()=>ctrl.abort();
  },[token,attempt,onPatientLoaded]);
  function begin(){setEmail(profile.email||'');setPhone(profile.phone||'');setPassword('');setError('');setSuccess('');setEditing(true);}
  function cancel(){setEditing(false);setPassword('');setError('');}
  const emailChanged=!!profile && email.trim().toLowerCase() !== (profile.email||'').toLowerCase();
  async function save(e){
    e.preventDefault();if(saving)return;setError('');setSuccess('');
    const changes={};
    if(phone.trim() !== (profile.phone||'')) changes.phone=phone.trim()||null;
    if(emailChanged){if(!password){setError('Enter your current password to change your email.');return;}changes.email=email.trim().toLowerCase();changes.current_password=password;}
    if(!Object.keys(changes).length){cancel();return;}
    setSaving(true);
    try{const updated=await patientApi.updateProfile(token,changes);setProfile(updated);onPatientLoaded(updated);setEditing(false);setSuccess('Contact information updated successfully.');}
    catch(e){setError(e.message);}finally{setPassword('');setSaving(false);}
  }
  return <main className="pd-content pd-subpage">
    <header className="pd-page-heading"><h1>My Profile</h1><p>View your personal information and assigned care team.</p></header>
    {error && <div className="pd-card pd-feedback pd-feedback-error" role="alert">{error} {!profile && <button onClick={()=>setAttempt(a=>a+1)}>Retry</button>}</div>}
    {success && <div className="pd-notice" role="status">{success}</div>}
    {!profile ? (!error && <p role="status">Loading profile…</p>) : <>
      <section className="pd-card pd-profile-card"><h2>Personal information</h2><dl className="pd-detail-grid">
        <Detail label="Patient ID" value={profile.patient_id}/><Detail label="First name" value={profile.first_name}/><Detail label="Last name" value={profile.last_name}/><Detail label="Date of birth" value={date(profile.date_of_birth)}/><Detail label="Account status" value={profile.account_status}/><Detail label="Member since (UTC)" value={utcDate(profile.created_at)}/>
      </dl></section>
      <section className="pd-card pd-profile-card"><div className="pd-page-toolbar"><h2>Contact information</h2>{!editing && <button onClick={begin}>Edit contact information</button>}</div>
        {!editing ? <dl className="pd-detail-grid"><Detail label="Email address" value={profile.email}/><Detail label="Phone number" value={profile.phone}/></dl> : <form className="pd-profile-form" onSubmit={save}>
          <div className="pd-detail-grid"><label>Email address<input type="email" required maxLength={255} value={email} onChange={e=>setEmail(e.target.value)} disabled={saving} autoComplete="email"/></label><label>Phone number<input type="tel" maxLength={30} value={phone} onChange={e=>setPhone(e.target.value)} disabled={saving} autoComplete="tel"/></label></div>
          <p>Email changes require your current password and are subject to server security settings.</p>
          {emailChanged && <label>Current password<input type="password" required maxLength={128} value={password} onChange={e=>setPassword(e.target.value)} disabled={saving} autoComplete="current-password"/></label>}
          <div className="pd-form-actions"><button type="submit" className="pd-primary" disabled={saving}>{saving?'Saving…':'Save changes'}</button><button type="button" disabled={saving} onClick={cancel}>Cancel</button></div>
        </form>}
      </section>
      <section className="pd-card pd-profile-card"><h2>Assigned clinician</h2><dl className="pd-detail-grid"><Detail label="Clinician ID" value={profile.clinician_id}/><Detail label="Clinician name" value={[profile.clinician_first_name,profile.clinician_last_name].filter(Boolean).join(' ')}/><Detail label="Specialty" value={profile.clinician_specialty}/></dl></section>
    </>}
  </main>;
}
