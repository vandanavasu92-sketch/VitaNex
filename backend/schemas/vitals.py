import json
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

SCALAR_LIMITS = {
    2: (20, 300, "bpm"),
    3: (1, 100, "%"),
    4: (10, 1000, "mg/dL"),
    5: (25, 45, "°C"),
    6: (1, 500, "kg"),
    7: (1, 100, "breaths/min"),
}


class ReadingContext(BaseModel):
    """Context associated with a vital measurement."""

    model_config = ConfigDict(extra="forbid")

    context_type: str = Field(min_length=1, max_length=30)
    context_value: str = Field(min_length=1, max_length=30)


class BloodPressureDetail(BaseModel):
    """Systolic and diastolic blood pressure values."""

    model_config = ConfigDict(extra="forbid")

    systolic: int = Field(ge=40, le=300, strict=True)
    diastolic: int = Field(ge=20, le=200, strict=True)

    @model_validator(mode="after")
    def validate_blood_pressure(self):
        if self.systolic <= self.diastolic:
            raise ValueError(
                "Systolic pressure must be greater than "
                "diastolic pressure"
            )

        return self


class StepDetail(BaseModel):
    """Daily step aggregate."""

    model_config = ConfigDict(extra="forbid")

    activity_date: date

    total_steps: int = Field(ge=0, le=100000, strict=True)

    completeness_status: Literal["PARTIAL", "COMPLETE"]

    activity_type: Literal[
        "WALKING", "RUNNING", "MIXED"
    ] | None = None

    @field_validator("activity_date")
    @classmethod
    def validate_activity_date(cls, value: date) -> date:
        if value > datetime.now(timezone.utc).date():
            raise ValueError("Activity date cannot be in the future (UTC)")
        return value


class SleepDetail(BaseModel):
    """Patient sleep session."""

    model_config = ConfigDict(extra="forbid")

    sleep_start: AwareDatetime
    sleep_end: AwareDatetime

    session_type: Literal["NIGHT", "NAP"] | None = None

    interruption_details: dict[str, Any] | None = None

    @model_validator(mode="after")
    def validate_sleep_interval(self):
        try:
            start = self.sleep_start.astimezone(timezone.utc)
            end = self.sleep_end.astimezone(timezone.utc)
        except OverflowError:
            raise ValueError("Sleep timestamps are outside the supported UTC datetime range") from None
        if end <= start:
            raise ValueError(
                "Sleep end must be after sleep start"
            )
        if end > datetime.now(timezone.utc):
            raise ValueError("Sleep timestamps cannot be in the future")
        if not 60 <= (end - start).total_seconds() <= 86400:
            raise ValueError("Sleep must last 1–1440 minutes")
        return self

    @field_validator("interruption_details")
    @classmethod
    def validate_interruption_details(cls, value):
        if value is not None:
            try:
                json.dumps(value, allow_nan=False)
            except (TypeError, ValueError):
                raise ValueError(
                    "Sleep interruption details must contain finite JSON values"
                ) from None
        return value


class VitalReadingCreate(BaseModel):
    """Request model for manual and simulated device readings."""

    model_config = ConfigDict(extra="forbid")

    vital_type_id: int = Field(ge=1, le=9, strict=True)

    recorded_at: AwareDatetime

    source: Literal["MANUAL", "DEVICE"] = "MANUAL"

    device_id: int | None = Field(
        default=None,
        gt=0,
        le=9223372036854775807,
        strict=True,
    )

    numeric_value: Decimal | None = Field(
        default=None,
        gt=0,
        max_digits=10,
        decimal_places=2,
        allow_inf_nan=False,
    )

    raw_value: Literal["HI", "LO"] | None = None

    blood_pressure: BloodPressureDetail | None = None
    steps: StepDetail | None = None
    sleep: SleepDetail | None = None

    contexts: list[ReadingContext] = Field(
        default_factory=list,
        max_length=3,
    )

    @model_validator(mode="after")
    def validate_reading(self):

        # Validate source and device association.
        if self.source == "DEVICE" and self.device_id is None:
            raise ValueError(
                "Device readings require a device_id"
            )

        if self.source == "MANUAL" and self.device_id is not None:
            raise ValueError(
                "Manual readings cannot include a device_id"
            )

        # Validate measurement-specific detail records.
        details = {
            1: self.blood_pressure,
            8: self.steps,
            9: self.sleep,
        }

        for vital_type, detail in details.items():

            if self.vital_type_id == vital_type:
                if detail is None:
                    raise ValueError(
                        "The selected vital type requires "
                        "its corresponding detail record"
                    )

            elif detail is not None:
                raise ValueError(
                    "Detail record is incompatible "
                    "with the selected vital type"
                )

        # Structured measurements cannot contain scalar values.
        if self.vital_type_id in (1, 8, 9):

            if (
                self.numeric_value is not None
                or self.raw_value is not None
            ):
                raise ValueError(
                    "Blood pressure, steps and sleep "
                    "cannot contain numeric_value or raw_value"
                )

        # Blood glucose supports either a number or HI/LO.
        elif self.vital_type_id == 4:

            if (
                (self.numeric_value is None)
                == (self.raw_value is None)
            ):
                raise ValueError(
                    "Blood glucose requires exactly one "
                    "numeric_value or raw_value"
                )

        # Other numeric measurements require a numeric value.
        else:

            if self.numeric_value is None:
                raise ValueError(
                    "The selected vital type requires "
                    "a numeric_value"
                )

            if self.raw_value is not None:
                raise ValueError(
                    "Raw values are supported only "
                    "for blood glucose"
                )

        if self.numeric_value is not None:
            minimum, maximum, unit = SCALAR_LIMITS[self.vital_type_id]
            if not minimum <= self.numeric_value <= maximum:
                raise ValueError(f"Measurement must be between {minimum} and {maximum} {unit}")

        # Prevent duplicate context types.
        context_types = [
            context.context_type
            for context in self.contexts
        ]

        if len(context_types) != len(set(context_types)):
            raise ValueError(
                "Duplicate context types are not allowed"
            )

        return self
