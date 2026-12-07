from datetime import date, time
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)


MonitoringPlanStatus = Literal[
    "ACTIVE",
    "COMPLETED",
    "CANCELLED",
]


class MonitoringPlanCreate(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    plan_name: str = Field(min_length=1, max_length=120)
    start_date: date
    end_date: date | None = None

    @model_validator(mode="after")
    def validate_date_range(self):
        if self.end_date is not None:
            if self.end_date < self.start_date:
                raise ValueError(
                    "End date cannot precede start date"
                )
        return self


class MonitoringPlanUpdate(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    plan_name: str | None = Field(
        default=None,
        min_length=1,
        max_length=120,
    )
    start_date: date | None = None
    end_date: date | None = None
    status: MonitoringPlanStatus | None = None

    @field_validator("plan_name", "start_date", "status")
    @classmethod
    def reject_explicit_null(cls, value):
        if value is None:
            raise ValueError("Field cannot be null")
        return value

    @model_validator(mode="after")
    def validate_update(self):
        if not self.model_fields_set:
            raise ValueError(
                "At least one field must be provided"
            )

        if self.start_date is not None and self.end_date is not None:
            if self.end_date < self.start_date:
                raise ValueError(
                    "End date cannot precede start date"
                )

        return self


ScheduleFrequency = Literal[
    "DAILY",
    "SPECIFIC_DAYS",
    "INTERVAL",
]

ScheduleSource = Literal["MANUAL", "DEVICE"]

ScheduleStatus = Literal["ACTIVE", "PAUSED", "ENDED"]


class MonitoringScheduleCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    vital_type_id: int = Field(ge=1, le=9)
    frequency_type: ScheduleFrequency
    scheduled_time: time | None = None
    days_of_week: list[int] | None = None
    interval_minutes: int | None = Field(
        default=None, gt=0, le=2147483647
    )
    grace_period_minutes: int = Field(
        default=30, ge=0, le=2147483647
    )
    escalation_delay_minutes: int | None = Field(
        default=None, gt=0, le=2147483647
    )
    expected_source: ScheduleSource
    device_id: int | None = Field(
        default=None, gt=0, le=9223372036854775807
    )

    @model_validator(mode="after")
    def validate_schedule(self):
        if self.scheduled_time is not None:
            if self.scheduled_time.tzinfo is not None:
                raise ValueError(
                    "Scheduled time must be a timezone-free UTC time"
                )

        if self.frequency_type == "DAILY":
            if (
                self.scheduled_time is None
                or self.days_of_week is not None
                or self.interval_minutes is not None
            ):
                raise ValueError(
                    "DAILY requires scheduled_time only"
                )

        elif self.frequency_type == "SPECIFIC_DAYS":
            if (
                self.scheduled_time is None
                or not self.days_of_week
                or self.interval_minutes is not None
            ):
                raise ValueError(
                    "SPECIFIC_DAYS requires scheduled_time "
                    "and days_of_week"
                )

        elif self.frequency_type == "INTERVAL":
            if (
                self.interval_minutes is None
                or self.scheduled_time is not None
                or self.days_of_week is not None
            ):
                raise ValueError(
                    "INTERVAL requires interval_minutes only"
                )

        if self.days_of_week is not None:
            if any(day < 1 or day > 7 for day in self.days_of_week):
                raise ValueError(
                    "Days of week must be between 1 and 7"
                )

            if len(set(self.days_of_week)) != len(self.days_of_week):
                raise ValueError("Days of week cannot contain duplicates")

        if self.expected_source == "DEVICE":
            if self.device_id is None:
                raise ValueError("DEVICE source requires device_id")

        elif self.device_id is not None:
            raise ValueError("MANUAL source cannot include device_id")

        return self


class MonitoringScheduleUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    frequency_type: ScheduleFrequency | None = None
    scheduled_time: time | None = None
    days_of_week: list[int] | None = None
    interval_minutes: int | None = Field(
        default=None, gt=0, le=2147483647
    )
    grace_period_minutes: int | None = Field(
        default=None, ge=0, le=2147483647
    )
    escalation_delay_minutes: int | None = Field(
        default=None, gt=0, le=2147483647
    )
    expected_source: ScheduleSource | None = None
    device_id: int | None = Field(
        default=None, gt=0, le=9223372036854775807
    )
    schedule_status: ScheduleStatus | None = None

    @field_validator(
        "frequency_type",
        "grace_period_minutes",
        "expected_source",
        "schedule_status",
    )
    @classmethod
    def reject_explicit_null(cls, value):
        if value is None:
            raise ValueError("Field cannot be null")
        return value

    @model_validator(mode="after")
    def validate_update(self):
        if not self.model_fields_set:
            raise ValueError(
                "At least one field must be provided"
            )
        return self
