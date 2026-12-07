# VitaNex Clinician User Guide

## Portal navigation

- Clinical Overview: workload, priority alerts and monitoring summary.
- Assigned Patients: search and access assigned patient records.
- Patient Record: vitals, trends, measurement context, devices and clinical history.
- Monitoring Plans: plans, schedules and clinical alert rule management.
- Alerts: filter alerts and inspect clinical evidence.
- Reviews & Notes: review decisions and document observations.
- Follow-ups: create, update, complete and cancel tasks.
- Notifications: view delivered notifications and mark them as read.

## Clinical workflow

1. Select an alert and inspect its evidence.
2. Acknowledge the alert and start the review.
3. Record the review outcome and summary.
4. Add clinical notes when appropriate.
5. Create a follow-up if required.
6. Resolve the alert.

Alert lifecycle: NEW -> ACKNOWLEDGED -> IN_REVIEW -> RESOLVED.

## Monitoring and alert rules

Clinicians can view assigned monitoring plans and schedules.
Supported rule types include threshold, consecutive trend,
baseline deviation and persistence.

Inactive plans have read-only alert rules.
Steps and sleep remain informational.
A passed end date does not automatically change stored plan status.

## Follow-ups

OPEN follow-ups can be edited, completed or cancelled.
COMPLETED and CANCELLED follow-ups cannot be modified.
Overdue status is derived from the due date and OPEN status.
Patients can view their own follow-ups but cannot update them.

## Notifications

Notifications are recipient-specific.
Delivered notifications can be marked as read.
Repeated mark-read requests are idempotent.

## Clinical safety

VitaNex supports monitoring and documentation.
It does not replace clinical judgment or emergency response.
Synthetic demonstration values are not clinical recommendations.
