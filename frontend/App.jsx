import ReviewsNotes from './clinician/ReviewsNotes.jsx';
import ClinicianFollowUps from './clinician/ClinicianFollowUps.jsx';
import ClinicianNotifications from './clinician/ClinicianNotifications.jsx';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Navigate, useLocation, useNavigate } from 'react-router-dom';
import { readSession, saveSession, clearSession, sessionExpiry, verifySession } from './shared/authApi.js';
import ClinicalWorkspace from './clinician/ClinicalWorkspace.jsx';
import ClinicianPortal from './clinician/ClinicianPortal.jsx';
import ClinicianDashboard from './clinician/ClinicianDashboard.jsx';
import AssignedPatients from './clinician/AssignedPatients.jsx';
import PatientRecord from './clinician/PatientRecord.jsx';
import AlertDetail from './clinician/AlertDetail.jsx';
import AlertsQueue from './clinician/AlertsQueue.jsx';
import MonitoringPlans from './clinician/MonitoringPlans.jsx';
import PatientClinical from './patient/PatientClinical.jsx';
import { patientApi } from './shared/patientApi.js';
import { ChevronDown, UserRound, LogOut } from 'lucide-react';
import vitanexIcon from './assets/vitanex-icon.png';
import PatientDashboard from './patient/PatientDashboard.jsx';
import PatientProfile from './patient/PatientProfile.jsx';
import PatientNotifications from './patient/PatientNotifications.jsx';
import VitalEntry from './patient/VitalEntry.jsx';
import VitalHistory from './patient/VitalHistory.jsx';
import MonitoringSchedule from './patient/MonitoringSchedule.jsx';
import PatientDevices from './patient/PatientDevices.jsx';
import Wellness from './patient/Wellness.jsx';
import './patient/patient.css';
import LoginPage from './auth/LoginPage.jsx';
import './responsive.css';

const patientRoutes = {Home:'/patient/dashboard', 'My Profile':'/patient/profile', Notifications:'/patient/notifications', 'Add Reading':'/patient/vitals/new', History:'/patient/vitals/history', 'My Plan':'/patient/monitoring-plan', Devices:'/patient/devices', 'Wellness':'/patient/wellness', 'My Follow-ups':'/patient/follow-ups'};
const landing = role => role === 'PATIENT' ? patientRoutes.Home : '/clinician';

export default function App() {
  const [session, setSession] = useState(readSession);
  const [verifiedToken, setVerifiedToken] = useState(null);
  const [verificationError, setVerificationError] = useState('');
  const [attempt, setAttempt] = useState(0);
  const location = useLocation();
  const navigate = useNavigate();
  const signOut = useCallback(() => {
    clearSession(); setSession(null); setVerifiedToken(null); setVerificationError('');
  }, []);

  function onLogin(result) {
    const next = saveSession(result);
    setVerifiedToken(null); setVerificationError(''); setSession(next);
    navigate(landing(next.role), {replace:true});
  }

  useEffect(() => {
    if (!session) return;
    const token = session.access_token;
    let timer;
    function expire() {
      clearTimeout(timer);
      const remaining = sessionExpiry(session) - Date.now();
      if (!(remaining > 0)) signOut();
      else timer = setTimeout(expire, Math.min(remaining, 2147483647));
    }
    function unauthorized(event) { if (event.detail === token) signOut(); }
    window.addEventListener('vitanex:unauthorized', unauthorized);
    window.addEventListener('focus', expire);
    document.addEventListener('visibilitychange', expire);
    expire();
    return () => {
      clearTimeout(timer);
      window.removeEventListener('vitanex:unauthorized', unauthorized);
      window.removeEventListener('focus', expire);
      document.removeEventListener('visibilitychange', expire);
    };
  }, [session, signOut]);

  useEffect(() => {
    if (!session) return;
    const controller = new AbortController();
    setVerificationError('');
    verifySession(session, controller.signal).then(valid => {
      if (controller.signal.aborted) return;
      if (!valid || !(sessionExpiry(session) > Date.now())) signOut();
      else setVerifiedToken(session.access_token);
    }).catch(() => {
      if (!controller.signal.aborted) setVerificationError('Unable to verify your session. Please check your connection and retry.');
    });
    return () => controller.abort();
  }, [session, attempt, signOut]);

  if (!session) {
    if (location.pathname !== '/login') return <Navigate to="/login" replace/>;
    return <LoginPage onLogin={onLogin}/>;
  }
  if (verifiedToken !== session.access_token || !(sessionExpiry(session) > Date.now())) {
    return <main className="pd"><div className="pd-content"><section className="pd-card" role="status">
      <h2>{verificationError || 'Verifying your session…'}</h2>
      {verificationError && <button onClick={() => setAttempt(n=>n+1)}>Retry</button>}
      <button onClick={signOut}>Sign out</button>
    </section></div></main>;
  }
  if (session.role === 'PATIENT') {
    const page = Object.keys(patientRoutes).find(key => patientRoutes[key] === location.pathname);
    if (!page) return <Navigate to={patientRoutes.Home} replace/>;
    return <PatientPortal key={session.access_token} token={session.access_token} page={page} onSignOut={signOut}/>;
  }

  if (session.role !== 'CLINICIAN') {
    return (
      <main className="pd">
        <div className="pd-content">
          <section className="pd-card">
            <h2>Unsupported account role</h2>
            <button type="button" onClick={signOut}>
              Sign out
            </button>
          </section>
        </div>
      </main>
    );
  }

  const clinicianRoutes = {
    '/clinician': 'Clinical Overview',
    '/clinician/patients': 'Assigned Patients',
    '/clinician/monitoring-plans': 'Monitoring Plans',
    '/clinician/alerts': 'Alerts',
    '/clinician/reviews': 'Reviews & Notes',
    '/clinician/follow-ups': 'Follow-ups',
    '/clinician/notifications': 'Notifications',
  };

const patientRecordMatch = location.pathname.match(
  /^\/clinician\/patients\/([1-9]\d*)$/
);

const patientRecordId = patientRecordMatch
  ? patientRecordMatch[1]
  : null;

const alertDetailMatch = location.pathname.match(
  /^\/clinician\/alerts\/([1-9]\d*)$/
);

const alertDetailId = alertDetailMatch
  ? alertDetailMatch[1]
  : null;

const clinicianPage = patientRecordId
  ? 'Patient Record'
  : alertDetailId
    ? 'Alert Detail'
    : clinicianRoutes[location.pathname];
  if (!clinicianPage) {
    return <Navigate to="/clinician" replace />;
  }

  return (
    <ClinicianPortal
      key={session.access_token}
      token={session.access_token}
      onSignOut={signOut}
      logo={vitanexIcon}
    >
      {location.pathname === '/clinician' ? (
        <ClinicianDashboard token={session.access_token} />
      ) : location.pathname === '/clinician/patients' ? (
        <AssignedPatients token={session.access_token} />
      ): patientRecordId ? (
        <PatientRecord
          key={patientRecordId}
          token={session.access_token}
          patientId={patientRecordId}
        />
      ): alertDetailId ? (
        <AlertDetail
          key={alertDetailId}
          token={session.access_token}
          alertId={alertDetailId}
        />
      ) : location.pathname === '/clinician/alerts' ? (
          <AlertsQueue token={session.access_token} />
      ) : location.pathname === '/clinician/monitoring-plans' ? (
          <MonitoringPlans token={session.access_token} />
      ) : location.pathname === '/clinician/reviews' ? (
        <ReviewsNotes token={session.access_token} />
      ) : location.pathname === '/clinician/follow-ups' ? (
        <ClinicianFollowUps token={session.access_token} />
      ) : location.pathname === '/clinician/notifications' ? (
        <ClinicianNotifications token={session.access_token} />
      ) : (
        <section>
          <div className="cp-page-heading">
            <div>
              <h1>{clinicianPage}</h1>
              <p>VitaNex clinical workspace</p>
            </div>
          </div>

          <div className="cp-card cp-empty">
            This page is currently under implementation.
          </div>
        </section>
      )}
    </ClinicianPortal>
  );

}

function PatientPortal({token, page, onSignOut}) {
  const navigateTo = useNavigate();
  const [patient, setPatient] = useState(null);
  const [notice, setNotice] = useState('');
  // Load identity independently so a direct Notifications URL has initials too.
  useEffect(() => {
    const controller = new AbortController();
    patientApi.profile(token, controller.signal).then(p => {
      if (!controller.signal.aborted) setPatient(p);
    }).catch(()=>{});
    return () => controller.abort();
  }, [token]);
  useEffect(()=>{setNotice(''); window.scrollTo(0,0);}, [page]);
  function navigate(next) {
    if (next === 'Sign out') { onSignOut(); return; }
    if (patientRoutes[next]) { setNotice(''); navigateTo(patientRoutes[next]); }
    else setNotice(`${next} will be connected during patient page integration.`);
  }
  return <div className="pd pd-patient-portal">
    <PatientHeader patient={patient} page={page} onNavigate={navigate}/>
    {notice && <div className="pd-content pd-portal-notice"><div className="pd-notice" role="status">{notice} <button onClick={()=>setNotice('')}>Dismiss</button></div></div>}
    {page === 'Home' ? <PatientDashboard token={token} onNavigate={navigate} onPatientLoaded={setPatient}/> : page === 'My Profile' ? <PatientProfile token={token} onPatientLoaded={setPatient}/> : page === 'Notifications' ? <PatientNotifications token={token}/> : page === 'Add Reading' ? <VitalEntry token={token} onViewHistory={()=>navigate('History')}/> : page === 'History' ? <VitalHistory token={token}/> : page === 'My Plan' ? <MonitoringSchedule token={token}/> : page === 'My Follow-ups' ? <PatientClinical token={token} onAddReading={()=>navigate('Add Reading')}/> : page === 'Wellness' ? <Wellness token={token}/> : <PatientDevices token={token}/>}
    <footer className="pd-portal-footer">VitaNex · Demonstration only · Not for emergencies. Seek immediate medical help for severe symptoms.</footer>
  </div>;
}

// Shared patient header, kept in App.jsx to avoid an extra file.
const navigation = ['Home','Add Reading','History','Notifications','My Follow-ups','My Plan','Devices','Wellness'];
function PatientHeader({patient, page, onNavigate}) {
  const [open,setOpen]=useState(false);
  const menu=useRef(null), trigger=useRef(null);
  const fullName=[patient?.first_name,patient?.last_name].filter(Boolean).map(n=>n.trim()).filter(Boolean).join(' ');
  const initials=[patient?.first_name,patient?.last_name].filter(Boolean).map(n=>n.trim().charAt(0).toUpperCase()).join('') || 'P';
  useEffect(()=>{
    if(!open)return;
    function outside(e){if(!menu.current?.contains(e.target))setOpen(false);}
    function escape(e){if(e.key==='Escape'){setOpen(false);trigger.current?.focus();}}
    document.addEventListener('pointerdown',outside);
    document.addEventListener('keydown',escape);
    return ()=>{document.removeEventListener('pointerdown',outside);document.removeEventListener('keydown',escape);};
  },[open]);
  function navigate(next){setOpen(false);onNavigate(next);}
  return <header className="pd-topbar">
    <div className="pd-brand"><img className="pd-logo" src={vitanexIcon} alt=""/><div className="pd-brand-text"><strong>VitaNex</strong><span>Patient portal</span></div></div>
    <nav className="pd-nav" aria-label="Patient navigation">{navigation.map(p=><button key={p} onClick={()=>navigate(p)} aria-current={p===page?'page':undefined}>{p}</button>)}</nav>
    <div className="pd-account" ref={menu} onBlur={e=>{if(!e.currentTarget.contains(e.relatedTarget))setOpen(false);}}>
      <button type="button" ref={trigger} className="pd-account-trigger" aria-label="Patient account options" aria-expanded={open} aria-controls="pd-account-options" onClick={()=>setOpen(v=>!v)}><span className="pd-avatar">{initials}</span><ChevronDown size={14} aria-hidden="true"/></button>
      {open && <div id="pd-account-options" className="pd-account-options"><div className="pd-account-identity"><strong>{fullName||'Patient'}</strong><span>Patient account</span></div><button type="button" aria-current={page==='My Profile'?'page':undefined} onClick={()=>navigate('My Profile')}><UserRound size={16} aria-hidden="true"/>My Profile</button><button type="button" className="pd-account-signout" onClick={()=>navigate('Sign out')}><LogOut size={16} aria-hidden="true"/>Sign out</button></div>}
    </div>
  </header>;
}
