from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, Field

AlertStatus = Literal['ACKNOWLEDGED', 'IN_REVIEW', 'RESOLVED']
ReviewOutcome = Literal['NO_ACTION_NEEDED', 'CONTINUE_MONITORING', 'FOLLOW_UP_REQUIRED', 'PATIENT_CONTACTED', 'FALSE_ALARM']
NoteType = Literal['OBSERVATION', 'ASSESSMENT', 'PLAN', 'PATIENT_CONTACT', 'GENERAL']
FollowUpType = Literal['PATIENT_CALL', 'REMEASURE', 'MEDICATION_REVIEW', 'APPOINTMENT', 'DEVICE_CHECK', 'OTHER']
FollowUpStatus = Literal['OPEN', 'COMPLETED', 'CANCELLED']

class AlertStatusChange(BaseModel):
    new_status: AlertStatus
    change_reason: str | None = Field(default=None, max_length=2000)

class ClinicalReviewCreate(BaseModel):
    review_outcome: ReviewOutcome
    review_summary: str | None = Field(default=None, max_length=10000)

class ClinicalNoteCreate(BaseModel):
    review_id: int | None = None
    note_type: NoteType
    note_text: str = Field(min_length=1, max_length=20000)
    note_details: dict[str, Any] | None = None

class FollowUpCreate(BaseModel):
    patient_id: int
    review_id: int | None = None
    followup_type: FollowUpType
    description: str = Field(min_length=1, max_length=5000)
    due_at: datetime

class FollowUpUpdate(BaseModel):
    status: FollowUpStatus | None = None
    due_at: datetime | None = None
    description: str | None = Field(default=None, min_length=1, max_length=5000)
