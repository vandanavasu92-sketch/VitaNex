
import React, { useState } from 'react';
import { clinicalApi } from '../shared/clinicalApi.js';
import './clinical.css';

const outcomes = [
  'NO_ACTION_NEEDED',
  'CONTINUE_MONITORING',
  'FOLLOW_UP_REQUIRED',
  'PATIENT_CONTACTED',
  'FALSE_ALARM',
];

const followupTypes = [
  'PATIENT_CALL',
  'REMEASURE',
  'MEDICATION_REVIEW',
  'APPOINTMENT',
  'DEVICE_CHECK',
  'OTHER',
];

const transitions = {
  NEW: {
    status: 'ACKNOWLEDGED',
    label: 'Acknowledge Alert',
  },
  ACKNOWLEDGED: {
    status: 'IN_REVIEW',
    label: 'Start Review',
  },
  IN_REVIEW: {
    status: 'RESOLVED',
    label: 'Resolve Alert',
  },
};

function formatLabel(value) {
  return String(value)
    .toLowerCase()
    .replaceAll('_', ' ')
    .replace(/\b\w/g, char => char.toUpperCase());
}

export default function AlertActions({
  token,
  data,
  refreshing = false,
  onRefresh,
}) {
  const [submitting, setBusy] = useState(false);
  const busy = submitting || refreshing;
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  const [reason, setReason] = useState('');

  const [reviewOutcome, setReviewOutcome] =
    useState('CONTINUE_MONITORING');

  const [reviewSummary, setReviewSummary] =
    useState('');

  const [noteText, setNoteText] = useState('');

  const [followupType, setFollowupType] =
    useState('REMEASURE');

  const [followupDescription, setFollowupDescription] =
    useState('');

  const [followupDue, setFollowupDue] = useState('');

  const alert = data.alert;
  const transition = transitions[alert.status];

  const latestReview =
    [...(data.reviews || [])].sort(
      (a, b) =>
        new Date(b.reviewed_at) -
          new Date(a.reviewed_at) ||
        b.review_id - a.review_id
    )[0]?.review_id ?? null;

  async function execute(action, message) {
    if (busy) return;

    setBusy(true);
    setError('');
    setSuccess('');

    try {
      await action();
      setSuccess(message);
    } catch (err) {
      setError(err.message || 'Unable to complete action.');
    } finally {
      setBusy(false);
    }
  }

  function statusChange() {
    if (!transition) return;

    if (
      transition.status === 'RESOLVED' &&
      !window.confirm('Resolve this clinical alert?')
    ) {
      return;
    }

    execute(async () => {
      await clinicalApi.changeAlertStatus(
        token,
        alert.alert_id,
        {
          new_status: transition.status,
          reason: reason.trim() || null,
        }
      );

      setReason('');
      onRefresh();
    }, 'Alert status updated successfully.');
  }

  function submitReview(event) {
    event.preventDefault();

    if (alert.status === 'NEW') return;

    execute(async () => {
      await clinicalApi.createReview(
        token,
        alert.alert_id,
        {
          review_outcome: reviewOutcome,
          review_summary: reviewSummary.trim() || null,
        }
      );

      setReviewSummary('');
      onRefresh();
    }, 'Clinical review saved successfully.');
  }

  function submitNote(event) {
    event.preventDefault();

    if (!noteText.trim()) return;

    execute(async () => {
      await clinicalApi.createNote(
        token,
        alert.patient_id,
        {
          review_id: latestReview,
          note_type: 'GENERAL',
          note_text: noteText.trim(),
        }
      );

      setNoteText('');
    }, 'Clinical note saved successfully.');
  }

  function submitFollowUp(event) {
    event.preventDefault();

    if (!followupDescription.trim() || !followupDue) {
      return;
    }

    const dueDate = new Date(followupDue);

    if (
      Number.isNaN(dueDate.getTime()) ||
      dueDate.getTime() <= Date.now()
    ) {
      setSuccess('');
      setError('Select a valid future due date.');
      return;
    }

    execute(async () => {
      await clinicalApi.createFollowUp(token, {
        patient_id: alert.patient_id,
        review_id: latestReview,
        followup_type: followupType,
        description: followupDescription.trim(),
        due_at: dueDate.toISOString(),
      });

      setFollowupDescription('');
      setFollowupDue('');
    }, 'Follow-up assigned successfully.');
  }

  return (
    <section className="cp-card pr-history alert-actions">
      <h2>Clinical Actions</h2>

      <p>
        Manage the alert lifecycle, document clinical
        decisions and assign patient follow-ups.
      </p>

      {error && (
        <div className="pr-error" role="alert">
          {error}
        </div>
      )}

      {success && (
        <div className="clinical-message" role="status">
          {success}
        </div>
      )}

      <div className="pr-record-item">
        <h3>Alert Status Management</h3>

        <p>Current status: {formatLabel(alert.status)}</p>

        {transition ? (
          <div className="clinical-form">
            <label htmlFor="alert-change-reason">
              Reason for status change (optional)
            </label>

            <textarea
              id="alert-change-reason"
              value={reason}
              maxLength={2000}
              disabled={busy}
              onChange={e => setReason(e.target.value)}
              placeholder="Enter reason for status change"
            />

            <button
              type="button"
              className="pr-refresh"
              disabled={busy}
              onClick={statusChange}
            >
              {transition.label}
            </button>
          </div>
        ) : (
          <p>No further status transitions available.</p>
        )}
      </div>

      <article className="pr-record-item">
        <h3>Record Clinical Review</h3>

        {alert.status === 'NEW' && (
          <p>Acknowledge this alert before recording a review.</p>
        )}

        <form
          className="clinical-form"
          onSubmit={submitReview}
        >
          <label htmlFor="alert-review-outcome">
            Review outcome
          </label>

          <select
            id="alert-review-outcome"
            value={reviewOutcome}
            disabled={busy || alert.status === 'NEW'}
            onChange={e => setReviewOutcome(e.target.value)}
          >
            {outcomes.map(value => (
              <option key={value} value={value}>
                {formatLabel(value)}
              </option>
            ))}
          </select>

          <label htmlFor="alert-review-summary">
            Review summary
          </label>

          <textarea
            id="alert-review-summary"
            value={reviewSummary}
            maxLength={10000}
            disabled={busy || alert.status === 'NEW'}
            onChange={e => setReviewSummary(e.target.value)}
            placeholder="Document clinical findings"
          />

          <button
            type="submit"
            className="pr-refresh"
            disabled={busy || alert.status === 'NEW'}
          >
            Save Review
          </button>
        </form>
      </article>

      <article className="pr-record-item">
        <h3>Add Clinical Note</h3>

        <p>
          {latestReview
            ? `Linked to review #${latestReview}`
            : 'Patient-level note — no linked review'}
        </p>

        <form
          className="clinical-form"
          onSubmit={submitNote}
        >
          <label htmlFor="alert-note-text">
            Clinical note
          </label>

          <textarea
            id="alert-note-text"
            value={noteText}
            maxLength={20000}
            disabled={busy}
            onChange={e => setNoteText(e.target.value)}
            placeholder="Enter clinical observations"
            required
          />

          <button
            type="submit"
            className="pr-refresh"
            disabled={busy || !noteText.trim()}
          >
            Save Note
          </button>
        </form>
      </article>

      <article className="pr-record-item">
        <h3>Assign Follow-up</h3>

        <p>
          {latestReview
            ? `Linked to review #${latestReview}`
            : 'Patient-level follow-up — no linked review'}
        </p>

        <form
          className="clinical-form"
          onSubmit={submitFollowUp}
        >
          <label htmlFor="alert-followup-type">
            Follow-up type
          </label>

          <select
            id="alert-followup-type"
            value={followupType}
            disabled={busy}
            onChange={e => setFollowupType(e.target.value)}
          >
            {followupTypes.map(value => (
              <option key={value} value={value}>
                {formatLabel(value)}
              </option>
            ))}
          </select>

          <label htmlFor="alert-followup-due">
            Due date and time (local time)
          </label>

          <input
            id="alert-followup-due"
            type="datetime-local"
            value={followupDue}
            disabled={busy}
            onChange={e => setFollowupDue(e.target.value)}
            required
          />

          <label htmlFor="alert-followup-description">
            Follow-up instructions
          </label>

          <textarea
            id="alert-followup-description"
            value={followupDescription}
            maxLength={5000}
            disabled={busy}
            onChange={e =>
              setFollowupDescription(e.target.value)
            }
            placeholder="Enter follow-up instructions"
            required
          />

          <button
            type="submit"
            className="pr-refresh"
            disabled={
              busy ||
              !followupDescription.trim() ||
              !followupDue
            }
          >
            Assign Follow-up
          </button>
        </form>
      </article>
    </section>
  );
}
