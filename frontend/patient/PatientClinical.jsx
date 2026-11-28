import React, { useEffect, useState } from 'react';
import { clinicalApi } from '../shared/clinicalApi';
import '../clinician/clinical.css';

export default function PatientClinical({ token }) {
  const [alerts, setAlerts] = useState([]);
  const [followUps, setFollowUps] = useState([]);
  const [notifications, setNotifications] = useState([]);
  const [error, setError] = useState('');
  async function refresh() {
    try {
      const [a, f, n] = await Promise.all([clinicalApi.myAlerts(token), clinicalApi.myFollowUps(token), clinicalApi.myNotifications(token)]);
      setAlerts(a); setFollowUps(f); setNotifications(n); setError('');
    } catch (e) { setError(e.message); }
  }
  useEffect(() => { if (token) refresh(); }, [token]);
  async function markRead(id) {
    try { await clinicalApi.markNotificationRead(token, id); await refresh(); }
    catch (e) { setError(e.message); }
  }
  return <main className="clinical-workspace">
    <header className="clinical-header"><div><p className="clinical-eyebrow">VITANEX · PATIENT PORTAL</p><h1>My care updates</h1><p>View patient-facing alerts, follow-ups, and notifications.</p></div><button onClick={refresh}>Refresh</button></header>
    {error && <div className="clinical-message" role="alert">{error}</div>}
    <section className="clinical-grid clinical-bottom">
      <article className="clinical-panel"><h2>My alerts</h2>{alerts.map(a => <div className="clinical-row" key={a.alert_id}><div><strong>{a.severity} · {a.status}</strong><small>Alert #{a.alert_id} · {new Date(a.triggered_at).toLocaleString()}</small></div></div>)}{!alerts.length && <p className="clinical-muted">No alerts to display.</p>}</article>
      <article className="clinical-panel"><h2>My follow-ups</h2>{followUps.map(f => <div className="clinical-row" key={f.followup_id}><div><strong>{f.followup_type}</strong><small>{f.description}</small><small>Due {new Date(f.due_at).toLocaleString()} · {f.status}</small></div></div>)}{!followUps.length && <p className="clinical-muted">No follow-ups.</p>}</article>
      <article className="clinical-panel"><h2>Notifications</h2>{notifications.map(n => <div className="clinical-row" key={n.notification_id}><div><strong>{n.title}</strong><small>{n.message}</small><small>{n.status}</small></div>{n.status === 'SENT' && <button onClick={() => markRead(n.notification_id)}>Mark read</button>}</div>)}{!notifications.length && <p className="clinical-muted">No notifications.</p>}</article>
    </section>
  </main>;
}
