from datetime import datetime, timedelta
from typing import Any, Literal
from pydantic import BaseModel, Field
from decimal import Decimal
from pydantic import ConfigDict, model_validator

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
    model_config = ConfigDict(extra='forbid')

    status: FollowUpStatus | None = None
    due_at: datetime | None = None
    description: str | None = Field(default=None, min_length=1, max_length=5000)

    @model_validator(mode='after')
    def validate_update(self):
        if not self.model_fields_set:
            raise ValueError('At least one update field must be provided')

        for field in self.model_fields_set:
            if getattr(self, field) is None:
                raise ValueError(f'{field} cannot be null')

        if self.description is not None:
            self.description = self.description.strip()
            if not self.description:
                raise ValueError('Description cannot be blank')

        if self.due_at is not None:
            if self.due_at.utcoffset() is None:
                raise ValueError('Due date must include a timezone')

        return self

AlertRuleType = Literal[
    'THRESHOLD',
    'TREND_CONSECUTIVE',
    'BASELINE_DEVIATION',
    'PERSISTENCE',
]

AlertRuleSeverity = Literal[
    'LOW',
    'MEDIUM',
    'HIGH',
    'CRITICAL',
]

MeasuredComponent = Literal[
    'SYSTOLIC',
    'DIASTOLIC',
]


class AlertRuleCreate(BaseModel):
    model_config = ConfigDict(extra='forbid')

    plan_id: int = Field(gt=0)
    vital_type_id: int = Field(ge=1, le=7)
    rule_type: AlertRuleType
    measured_component: MeasuredComponent | None = None

    context_type: str | None = Field(
        default=None, min_length=1, max_length=30
    )
    context_value: str | None = Field(
        default=None, min_length=1, max_length=30
    )

    low_limit: Decimal | None = Field(
        default=None,
        max_digits=10,
        decimal_places=2,
        allow_inf_nan=False,
    )
    high_limit: Decimal | None = Field(
        default=None,
        max_digits=10,
        decimal_places=2,
        allow_inf_nan=False,
    )

    rule_parameters: dict[str, Any] | None = None
    severity: AlertRuleSeverity

    evaluation_window: timedelta | None = Field(
        default=None,
        gt=timedelta(0),
    )
    escalation_delay_minutes: int | None = Field(
        default=None,
        gt=0,
        le=2147483647,
    )

    enabled: bool = True

    @model_validator(mode='after')
    def validate_rule_configuration(self):
        if self.vital_type_id == 1:
            if self.measured_component is None:
                raise ValueError(
                    'Blood pressure rules require SYSTOLIC or DIASTOLIC'
                )
        elif self.measured_component is not None:
            raise ValueError(
                'Measured component is only supported for blood pressure'
            )

        if (self.context_type is None) != (self.context_value is None):
            raise ValueError(
                'Context type and context value must be provided together'
            )

        if (
            self.low_limit is not None
            and self.high_limit is not None
            and self.low_limit >= self.high_limit
        ):
            raise ValueError(
                'Low limit must be less than high limit'
            )

        if self.rule_type == 'THRESHOLD':
            if self.low_limit is None and self.high_limit is None:
                raise ValueError(
                    'Threshold rules require at least one limit'
                )

            if self.evaluation_window is not None:
                raise ValueError(
                    'Threshold rules cannot have an evaluation window'
                )

        else:
            if self.rule_parameters is None:
                raise ValueError(
                    'Non-threshold rules require rule parameters'
                )

            params = self.rule_parameters

            direction = str(
                params.get('direction', 'ABOVE')
            ).upper()

            if direction not in ('ABOVE', 'BELOW'):
                raise ValueError(
                    'Direction must be ABOVE or BELOW'
                )

            if self.rule_type in (
                'BASELINE_DEVIATION',
                'PERSISTENCE',
            ):
                if self.evaluation_window is None:
                    raise ValueError(
                        'This rule type requires an evaluation window'
                    )

            if self.rule_type in (
                'TREND_CONSECUTIVE',
                'PERSISTENCE',
            ):
                threshold = params.get('threshold')

                if threshold is None:
                    threshold = (
                        self.high_limit
                        if direction == 'ABOVE'
                        else self.low_limit
                    )

                if threshold is None:
                    raise ValueError(
                        'Trend and persistence rules require a threshold'
                    )

                try:
                    threshold_value = Decimal(str(threshold))
                except (ArithmeticError, ValueError, TypeError):
                    raise ValueError(
                        'Threshold must be numeric'
                    )

                if not threshold_value.is_finite():
                    raise ValueError(
                        'Threshold must be finite'
                    )

                count = params.get(
                    'count',
                    params.get('minimum_count', 3),
                )

                if (
                    isinstance(count, bool)
                    or not isinstance(count, int)
                    or count < 1
                    or count > 2147483647
                ):
                    raise ValueError(
                        'Reading count must be a positive integer '
                        'within the database integer range'
                    )

                params['threshold'] = str(threshold_value)
                params['count'] = count

            if self.rule_type == 'BASELINE_DEVIATION':
                try:
                    deviation = Decimal(
                        str(params.get('deviation_percent', 30))
                    )
                except (ArithmeticError, ValueError, TypeError):
                    raise ValueError(
                        'Deviation percent must be numeric'
                    )

                if not deviation.is_finite() or deviation <= 0:
                    raise ValueError(
                        'Deviation percent must be finite and positive'
                    )

                params['deviation_percent'] = str(deviation)

            params['direction'] = direction

        return self


class AlertRuleUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')

    low_limit: Decimal | None = Field(
        default=None,
        max_digits=10,
        decimal_places=2,
        allow_inf_nan=False,
    )
    high_limit: Decimal | None = Field(
        default=None,
        max_digits=10,
        decimal_places=2,
        allow_inf_nan=False,
    )

    rule_parameters: dict[str, Any] | None = None
    severity: AlertRuleSeverity | None = None

    evaluation_window: timedelta | None = Field(
        default=None,
        gt=timedelta(0),
    )
    escalation_delay_minutes: int | None = Field(
        default=None,
        gt=0,
        le=2147483647,
    )

    enabled: bool | None = None

    context_type: str | None = Field(
        default=None,
        min_length=1,
        max_length=30,
    )
    context_value: str | None = Field(
        default=None,
        min_length=1,
        max_length=30,
    )

    @model_validator(mode='after')
    def validate_update(self):
        if not self.model_fields_set:
            raise ValueError(
                'At least one update field must be provided'
            )

        for field in ('severity', 'enabled'):
            if (
                field in self.model_fields_set
                and getattr(self, field) is None
            ):
                raise ValueError(
                    f'{field} cannot be null'
                )

        return self
