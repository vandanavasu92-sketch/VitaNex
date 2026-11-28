# Clinical workflow integration notes

- API router registration is included in `backend/main.py`.
- Worker state is persisted in PostgreSQL, not in a generated repository file.
- Background notification dispatch currently marks rows SENT; an external email/SMS transport is not implemented.
- React components must be mounted by the existing frontend application; this repository snapshot contains placeholder frontend directories rather than a complete React app.
- Worker access to upstream source tables must be provisioned by the database owner using least privilege.
- Demo data SQL requires upstream demo patients, plans, schedules, and valid readings. Use a disposable database only.
