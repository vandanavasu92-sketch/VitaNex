
import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { clinicalApi } from '../shared/clinicalApi';
import './clinical.css';

const outcomes = [
  'NO_ACTION_NEEDED',
  'CONTINUE_MONITORING',
  'FOLLOW_UP_REQUIRED',
  'PATIENT_CONTACTED',
  'FALSE_ALARM'
];

export default function ClinicalWorkspace({ token }) {
  const navigate = useNavigate();
  const [alerts, setAlerts] = useState([]);
  const [followUps, setFollowUps] = useState([]);
  const [notifications, setNotifications] = useState([]);
  const [selected, setSelected] = useState(null);
  const [reviewOutcome, setReviewOutcome] = useState('CONTINUE_MONITORING');
  const [reviewSummary, setReviewSummary] = useState('');
  const [noteText, setNoteText] = useState('');
  const [followupType, setFollowupType] = useState('REMEASURE');
  const [followupDescription, setFollowupDescription] = useState('');
  const [followupDue, setFollowupDue] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function refresh() {
    try {
      setError('');
      const [a, f, n] = await Promise.all([
        clinicalApi.alerts(token),
        clinicalApi.followUps(token),
        clinicalApi.notifications(token)
      ]);

      setAlerts(a);
      setFollowUps(f);
      setNotifications(n);
    } catch (e) {
      setError(e.message);
    }
  }

  useEffect(() => {
    if (token) refresh();
  }, [token]);

  async function openAlert(id) {
    try {
      setSelected(await clinicalApi.alert(token, id));
      setError('');
    } catch (e) {
      setError(e.message);
    }
  }

  async function statusChange(next) {
    if (!selected) return;

    setBusy(true);
    try {
      await clinicalApi.changeAlertStatus(
        token,
        selected.alert.alert_id,
        { new_status: next }
      );

      await openAlert(selected.alert.alert_id);
      await refresh();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function submitReview(e) {
    e.preventDefault();
    if (!selected) return;

    setBusy(true);
    try {
      await clinicalApi.createReview(
        token,
        selected.alert.alert_id,
        {
          review_outcome: reviewOutcome,
          review_summary: reviewSummary || null
        }
      );

      setReviewSummary('');
      await openAlert(selected.alert.alert_id);
      await refresh();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function submitNote(e) {
    e.preventDefault();
    if (!selected || !noteText.trim()) return;

    setBusy(true);
    try {
      const latestReview = selected.reviews?.[0]?.review_id || null;

      await clinicalApi.createNote(
        token,
        selected.alert.patient_id,
        {
          review_id: latestReview,
          note_type: 'GENERAL',
          note_text: noteText
        }
      );

      setNoteText('');
      setError('Note saved.');
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function markRead(id) {
    try {
      await clinicalApi.markNotificationRead(token, id);
      await refresh();
    } catch (e) {
      setError(e.message);
    }
  }

  async function submitFollowUp(e) {
    e.preventDefault();

    if (!selected || !followupDescription.trim() || !followupDue) {
      return;
    }

    setBusy(true);
    try {
      await clinicalApi.createFollowUp(token, {
        patient_id: selected.alert.patient_id,
        review_id: selected.reviews?.[0]?.review_id || null,
        followup_type: followupType,
        description: followupDescription,
        due_at: new Date(followupDue).toISOString()
      });

      setFollowupDescription('');
      setFollowupDue('');
      await refresh();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function completeFollowUp(id) {
    try {
      await clinicalApi.updateFollowUp(token, id, {
        status: 'COMPLETED'
      });
      await refresh();
    } catch (e) {
      setError(e.message);
    }
  }

  return (
    <main className="clinical-workspace">
      <header className="clinical-header">
        <div>
          <p className="clinical-eyebrow">
            VITANEX · CLINICAL WORKFLOW
          </p>
          <h1>Clinical workspace</h1>
          <p>Review alerts, document care, and track follow-ups.</p>
        </div>
        <button onClick={refresh}>Refresh</button>
      </header>

      {error && (
        <div className="clinical-message" role="status">
          {error}
        </div>
      )}

      <section className="clinical-grid">
        <article className="clinical-panel clinical-alert-list">
          <h2>
            Alert queue <span>{alerts.length}</span>
          </h2>

          {alerts.map(a => (
            <button
              className={`clinical-alert ${
                selected?.alert?.alert_id === a.alert_id ? 'selected' : ''
              }`}
              key={a.alert_id}
              onClick={() => navigate(`/clinician/alerts/${a.alert_id}`)}
            >
              <span className={`clinical-severity ${a.severity.toLowerCase()}`}>
                {a.severity}
              </span>
              <strong>{a.patient_name}</strong>
              <small>{a.vital_name} · {a.status}</small>
              <small>Alert #{a.alert_id}</small>
            </button>
          ))}

          {!alerts.length && (
            <p className="clinical-muted">No open alerts.</p>
          )}
        </article>

        <article className="clinical-panel clinical-investigation">
          <h2>Investigate</h2>

          {!selected ? (
            <p className="clinical-muted">
              Select an alert to see its evidence and timeline.
            </p>
          ) : (
            <>
              <h3>
                {selected.alert.patient_name} · {selected.alert.vital_name}
              </h3>

              <p>
                {selected.alert.severity} priority · {selected.alert.status}
                {' · '}Alert #{selected.alert.alert_id}
              </p>

              <div className="clinical-actions">
                {selected.alert.status === 'NEW' && (
                  <button
                    disabled={busy}
                    onClick={() => statusChange('ACKNOWLEDGED')}
                  >
                    Acknowledge
                  </button>
                )}

                {selected.alert.status === 'ACKNOWLEDGED' && (
                  <button
                    disabled={busy}
                    onClick={() => statusChange('IN_REVIEW')}
                  >
                    Start review
                  </button>
                )}

                {selected.alert.status === 'IN_REVIEW' && (
                  <button
                    disabled={busy}
                    onClick={() => statusChange('RESOLVED')}
                  >
                    Resolve
                  </button>
                )}
              </div>

              <h4>Evidence</h4>
              <ul>
                {selected.evidence.map(e => (
                  <li key={e.evidence_id}>
                    {e.evidence_type}: {e.observed_value ?? '—'}
                    {e.baseline_value != null
                      ? ` (baseline ${e.baseline_value})`
                      : ''}
                    {' · '}reading {e.reading_id ?? 'baseline'}
                  </li>
                ))}
              </ul>

              <h4>Status timeline</h4>
              <ol>
                {selected.status_history.map(h => (
                  <li key={h.history_id}>
                    {h.new_status} · {new Date(h.changed_at).toLocaleString()}
                  </li>
                ))}
              </ol>

              <form onSubmit={submitReview} className="clinical-form">
                <h4>Record clinical review</h4>

                <select
                  value={reviewOutcome}
                  onChange={e => setReviewOutcome(e.target.value)}
                >
                  {outcomes.map(x => (
                    <option key={x}>{x}</option>
                  ))}
                </select>

                <textarea
                  value={reviewSummary}
                  onChange={e => setReviewSummary(e.target.value)}
                  placeholder="Review summary"
                />

                <button disabled={busy || selected.alert.status === 'NEW'}>
                  Save review
                </button>
              </form>

              <form onSubmit={submitNote} className="clinical-form">
                <h4>Add clinical note</h4>

                <textarea
                  value={noteText}
                  onChange={e => setNoteText(e.target.value)}
                  placeholder="Clinical note"
                  required
                />

                <button disabled={busy}>Save note</button>
              </form>

              <form onSubmit={submitFollowUp} className="clinical-form">
                <h4>Assign follow-up</h4>

                <select
                  value={followupType}
                  onChange={e => setFollowupType(e.target.value)}
                >
                  {[
                    'PATIENT_CALL',
                    'REMEASURE',
                    'MEDICATION_REVIEW',
                    'APPOINTMENT',
                    'DEVICE_CHECK',
                    'OTHER'
                  ].map(x => (
                    <option key={x}>{x}</option>
                  ))}
                </select>

                <input
                  type="datetime-local"
                  value={followupDue}
                  onChange={e => setFollowupDue(e.target.value)}
                  required
                />

                <textarea
                  value={followupDescription}
                  onChange={e => setFollowupDescription(e.target.value)}
                  placeholder="Follow-up instructions"
                  required
                />

                <button disabled={busy}>Assign follow-up</button>
              </form>
            </>
          )}
        </article>
      </section>

      <section className="clinical-grid clinical-bottom">
        <article className="clinical-panel">
          <h2>Follow-ups</h2>

          {followUps.map(f => (
            <div className="clinical-row" key={f.followup_id}>
              <div>
                <strong>{f.patient_name}</strong>
                <small>
                  {f.followup_type} · due {new Date(f.due_at).toLocaleString()}
                </small>
                <small>{f.description}</small>
              </div>

              {f.status === 'OPEN' && (
                <button onClick={() => completeFollowUp(f.followup_id)}>
                  Complete
                </button>
              )}
            </div>
          ))}

          {!followUps.length && (
            <p className="clinical-muted">No follow-ups.</p>
          )}
        </article>

        <article className="clinical-panel">
          <h2>Notifications</h2>

          {notifications.map(n => (
            <div className="clinical-row" key={n.notification_id}>
              <div>
                <strong>{n.title}</strong>
                <small>{n.message}</small>
              </div>

              {n.status === 'SENT' && (
                <button onClick={() => markRead(n.notification_id)}>
                  Mark read
                </button>
              )}
            </div>
          ))}

          {!notifications.length && (
            <p className="clinical-muted">No notifications.</p>
          )}
        </article>
      </section>
    </main>
  );
}
