# VitaNex Clinician User Guide

## Overview

VitaNex provides clinicians with a centralized workspace to monitor assigned patients, review vital readings, manage clinical alerts, document clinical decisions and coordinate follow-up care.

## Getting started

1. Open https://vitanex-h2ze.onrender.com.
2. Select Clinician and sign in with credentials from the project's approved demonstration distribution channel. See the [illustrated clinician guide](clinician_user_guide.pdf) for navigation.
3. Open Clinical Overview and use the navigation menu to access clinical workflows.

## Portal navigation

- **Clinical Overview:** Workload, priority alerts and monitoring summary. The dashboard previews up to two priority alerts; select **View alerts** to access the full queue.
- **Assigned Patients:** Search by name, ID or email and select **View record** or **Monitoring plan**.
- **Patient Record:** Vitals, trends, measurement context, devices, monitoring and clinical history.
- **Monitoring Plans:** Authorized plans, schedules and clinical alert rule management.
- **Alerts:** Filter alerts and inspect clinical evidence.
- **Reviews & Notes:** Review decisions and document observations.
- **Follow-ups:** Create, update, complete and cancel tasks.
- **Notifications:** View delivered notifications and mark them as read.

## Patient record

Select an assigned patient and review the profile. Use the downward chevron to expand a section and the upward chevron to collapse it:

- Vital Readings & Trends
- Devices & Status History
- Monitoring Plan & Schedules
- Clinical History

Vital trend charts interrupt connecting lines when consecutive plotted measurements are more than seven days apart. These gaps do not represent zero measurements.

## Clinical workflow

1. Select an alert and inspect its configured rule and supporting evidence.
2. Acknowledge a new alert and start the review.
3. Record the review outcome and summary.
4. Add clinical notes when appropriate.
5. Create a follow-up if required.
6. Resolve the alert when appropriate.

Alert lifecycle: NEW -> ACKNOWLEDGED -> IN_REVIEW -> RESOLVED.

## Monitoring and alert rules

Clinicians can view assigned monitoring plans and schedules. Supported rule types include threshold, consecutive trend, baseline deviation and persistence.

Inactive plans have read-only alert rules. Steps and sleep remain informational. A passed end date does not automatically change stored plan status.

## Follow-ups

Open Follow-ups, select a patient and task type, enter a description and due date, and save the task.

OPEN follow-ups can be edited, completed or cancelled. COMPLETED and CANCELLED follow-ups cannot be modified. Overdue status is derived from the due date and OPEN status. Patients can view their own follow-ups but cannot update them.

## Notifications

Notifications are recipient-specific. Delivered notifications can be marked as read. Repeated mark-read requests are idempotent.

## Role-specific access

Clinicians perform authorized clinical actions for assigned patients. Patients cannot access internal clinical reviews or notes, manage clinical alert rules or modify clinical follow-up status.

## Clinical safety

VitaNex supports monitoring and documentation. It does not replace clinical judgment or emergency response. Synthetic demonstration values are not clinical recommendations.

Sign out after completing your work.
