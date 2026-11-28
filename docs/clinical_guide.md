# VitaNex clinician guide — alerts and follow-ups

## 1. Open the alert queue

Sign in with a clinician account. The Clinical Workspace lists unresolved alerts for patients assigned to that clinician. Critical and high-severity alerts appear first. Select an alert to inspect its evidence and status timeline.

## 2. Acknowledge and investigate

For a new alert, select **Acknowledge**. This records an `alert_status_history` row; the database trigger updates the alert's current status. Start the review after acknowledgement. The status lifecycle is forward-only: NEW → ACKNOWLEDGED → IN_REVIEW → RESOLVED.

## 3. Record a clinical review

Choose one of the configured outcomes: NO_ACTION_NEEDED, CONTINUE_MONITORING, FOLLOW_UP_REQUIRED, PATIENT_CONTACTED, or FALSE_ALARM. Add a concise summary and save. A review is linked to the alert and the authenticated clinician.

## 4. Add a clinical note

Add a note to the patient record. Select an appropriate note type (OBSERVATION, ASSESSMENT, PLAN, PATIENT_CONTACT, or GENERAL). Notes linked to a review must belong to the same patient; the database trigger checks this.

## 5. Create and complete follow-ups

Use the Follow-ups API to assign a task such as PATIENT_CALL, REMEASURE, MEDICATION_REVIEW, APPOINTMENT, DEVICE_CHECK, or OTHER. Set a due date. Update the task to COMPLETED when done or CANCELLED when no longer required. The clinician can view overdue tasks from `GET /follow-ups?overdue_only=true`.

## 6. Notifications

The inbox is recipient-specific. Clinicians see notifications addressed to their clinician identity; patients see only notifications addressed to their patient identity. Marking a notification read is allowed only after it has been sent.

## Important

This guide describes the clinical workflow workflow. Follow clinical judgment and your organization's procedures; the application is a monitoring and documentation aid, not a substitute for emergency response or clinical decision-making.
