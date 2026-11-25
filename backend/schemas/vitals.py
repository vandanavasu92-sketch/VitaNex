from datetime import date
from typing import Any, Literal
from decimal import Decimal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
)


class ReadingContext(BaseModel):
    """Context associated with a vital measurement."""

    model_config = ConfigDict(extra="forbid")

    context_type: str = Field(min_length=1, max_length=30)
    context_value: str = Field(min_length=1, max_length=30)


class BloodPressureDetail(BaseModel):
    """Systolic and diastolic blood pressure values."""

    model_config = ConfigDict(extra="forbid")

    systolic: int = Field(gt=0, le=32767, strict=True)
    diastolic: int = Field(gt=0, le=32767, strict=True)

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

    total_steps: int = Field(
        ge=0, le=2147483647, strict=True
    )

    completeness_status: Literal["PARTIAL", "COMPLETE"]

    activity_type: Literal[
        "WALKING", "RUNNING", "MIXED"
    ] | None = None


class SleepDetail(BaseModel):
    """Patient sleep session."""

    model_config = ConfigDict(extra="forbid")

    sleep_start: AwareDatetime
    sleep_end: AwareDatetime

    session_type: Literal["NIGHT", "NAP"] | None = None

    interruption_details: dict[str, Any] | None = None

    @model_validator(mode="after")
    def validate_sleep_interval(self):
        if self.sleep_end <= self.sleep_start:
            raise ValueError(
                "Sleep end must be after sleep start"
            )

        return self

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

        # Validate oxygen saturation.
        if (
            self.vital_type_id == 3
            and self.numeric_value is not None
            and self.numeric_value > 100
        ):
            raise ValueError(
                "SpO2 cannot exceed 100 percent"
            )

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