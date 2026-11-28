import unittest
from datetime import datetime, timezone
from pydantic import ValidationError
from backend.schemas.clinical import (
    AlertStatusChange, ClinicalReviewCreate, ClinicalNoteCreate,
    FollowUpCreate, FollowUpUpdate,
)

class ClinicalSchemaTests(unittest.TestCase):
    def test_alert_transition_payload(self):
        self.assertEqual(AlertStatusChange(new_status='ACKNOWLEDGED').new_status, 'ACKNOWLEDGED')
        with self.assertRaises(ValidationError):
            AlertStatusChange(new_status='NEW')

    def test_review_outcome_is_constrained(self):
        self.assertEqual(ClinicalReviewCreate(review_outcome='FALSE_ALARM').review_outcome, 'FALSE_ALARM')
        with self.assertRaises(ValidationError):
            ClinicalReviewCreate(review_outcome='MAYBE')

    def test_note_requires_text(self):
        self.assertEqual(ClinicalNoteCreate(note_type='GENERAL', note_text='Reviewed').note_text, 'Reviewed')
        with self.assertRaises(ValidationError):
            ClinicalNoteCreate(note_type='GENERAL', note_text='')

    def test_followup_requires_due_date(self):
        body = FollowUpCreate(patient_id=10, followup_type='REMEASURE', description='Repeat BP', due_at=datetime.now(timezone.utc))
        self.assertEqual(body.patient_id, 10)

    def test_followup_patch_rejects_unknown_status(self):
        with self.assertRaises(ValidationError):
            FollowUpUpdate(status='IN_PROGRESS')

if __name__ == '__main__':
    unittest.main()
