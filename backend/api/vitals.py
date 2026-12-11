import base64
import binascii
from datetime import date, datetime, timezone

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from psycopg.types.json import Jsonb

from backend.auth.security import (
    bearer_scheme,
    get_current_clinician,
    get_current_patient,
)
from backend.db.connection import get_api_connection
from backend.services import patient_reading_evaluation
from backend.auth.access_context import (
    set_patient_context,
    set_patient_access_context,
)
from backend.schemas.vitals import VitalReadingCreate
from common.device_compatibility import is_device_compatible


class VitalReadingRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def handle(request):
            try:
                return await handler(request)
            except RequestValidationError as error:
                if request.method != "POST":
                    raise
                # The original input can contain raw NaN or Infinity, which
                # cannot be serialized in a JSON validation response.
                detail = [{key: issue[key] for key in ("loc", "msg", "type")}
                          for issue in error.errors()]
                raise HTTPException(status_code=422, detail=detail) from None

        return handle


router = APIRouter(
    prefix="/patients/me/vitals",
    tags=["Vital Measurements"],
    route_class=VitalReadingRoute,
)

catalog_router = APIRouter(
    prefix="/vitals",
    tags=["Vital Measurements"],
)

def get_catalog_role(credentials=Depends(bearer_scheme)) -> str:
    """Require an active patient or clinician account."""

    try:
        get_current_patient(credentials)
        return "PATIENT"
    except HTTPException as exc:
        if exc.status_code != status.HTTP_401_UNAUTHORIZED:
            raise

    get_current_clinician(credentials)
    return "CLINICIAN"

@catalog_router.get(
    "/types",
    responses={
        401: {"description": "Invalid or expired authentication token"},
    },
)
def get_vital_types(role: str = Depends(get_catalog_role)):
    """Return the vital-type catalog for an authenticated user."""

    with get_api_connection() as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                if role == "PATIENT":
                    cur.execute("SET LOCAL ROLE vitanex_patient")
                elif role == "CLINICIAN":
                    cur.execute("SET LOCAL ROLE vitanex_clinician")
                else:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="Access denied",
                    )

                cur.execute(
                    """
                    SELECT
                        vital_type_id,
                        vital_name,
                        canonical_unit,
                        category,
                        description
                    FROM public.vital_type
                    ORDER BY vital_type_id
                    """
                )

                return cur.fetchall()


CANONICAL_ORIGINAL_UNITS = {
    4: "mg/dL",
    5: "C",
    6: "kg",
}

def encode_history_cursor(recorded_at: datetime, reading_id: int) -> str:
    """Encode a vital reading's ordering keys as a pagination cursor."""

    timestamp = recorded_at.astimezone(timezone.utc).isoformat()
    payload = f"{timestamp}|{reading_id}"

    return base64.urlsafe_b64encode(
        payload.encode("ascii")
    ).decode("ascii")


def decode_history_cursor(cursor: str) -> tuple[datetime, int]:
    """Decode and validate a vital-history pagination cursor."""

    try:
        decoded = base64.b64decode(
            cursor.encode("ascii"),
            altchars=b"-_",
            validate=True,
        ).decode("ascii")

        timestamp_text, reading_id_text = decoded.rsplit("|", 1)

        recorded_at = datetime.fromisoformat(timestamp_text)
        reading_id = int(reading_id_text)

        if recorded_at.utcoffset() is None:
            raise ValueError("Timestamp must include a timezone")

        if not 1 <= reading_id <= 9223372036854775807:
            raise ValueError("Reading ID is outside the bigint range")

        return recorded_at.astimezone(timezone.utc), reading_id

    except (ValueError, OverflowError, UnicodeError, binascii.Error):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Invalid history cursor",
        ) from None

def validate_recorded_at(recorded_at: datetime) -> datetime:
    """Validate the measurement timestamp and return its received time."""

    received_at = datetime.now(timezone.utc)

    if recorded_at > received_at:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Measurement timestamp cannot be in the future",
        )

    return received_at

def validate_device(
    cur,
    patient_id: int,
    device_id: int,
    vital_type_id: int,
) -> None:
    """Validate device ownership and vital-type compatibility."""

    cur.execute(
        """
        SELECT device_type
        FROM device
        WHERE device_id = %s
          AND patient_id = %s
        """,
        (device_id, patient_id),
    )

    device = cur.fetchone()

    if device is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Device not found",
        )

    if not is_device_compatible(
        vital_type_id,
        device["device_type"],
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Device is incompatible with the selected vital type",
        )

def validate_reading_contexts(
    cur,
    reading: VitalReadingCreate,
) -> None:
    """Validate each reading context against PostgreSQL's rules."""

    for context in reading.contexts:
        cur.execute(
            """
            SELECT vitanex_is_valid_context(
                %s::smallint,
                %s::varchar,
                %s::varchar
            ) AS is_valid
            """,
            (
                reading.vital_type_id,
                context.context_type,
                context.context_value,
            ),
        )

        result = cur.fetchone()

        if result is None or result["is_valid"] is not True:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    f"Invalid reading context: "
                    f"{context.context_type}={context.context_value}"
                ),
            )
def insert_vital_reading(
    cur,
    patient_id: int,
    reading: VitalReadingCreate,
    received_at: datetime,
) -> int:
    """Insert the parent reading and return its generated ID."""

    cur.execute(
        """
        INSERT INTO vital_reading (
            patient_id,
            vital_type_id,
            device_id,
            numeric_value,
            raw_value,
            original_unit,
            recorded_at,
            received_at,
            source,
            quality_status
        )
        VALUES (
            %s, %s, %s, %s, %s,
            %s, %s, %s, %s, %s
        )
        RETURNING reading_id
        """,
        (
            patient_id,
            reading.vital_type_id,
            reading.device_id,
            reading.numeric_value,
            reading.raw_value,
            CANONICAL_ORIGINAL_UNITS.get(reading.vital_type_id),
            reading.recorded_at,
            received_at,
            reading.source,
            "VALID",
        ),
    )

    return cur.fetchone()["reading_id"]

def insert_vital_detail(
    cur,
    reading_id: int,
    reading: VitalReadingCreate,
) -> None:
    """Insert the detail row required by the selected vital type."""

    if reading.vital_type_id == 1:
        detail = reading.blood_pressure

        cur.execute(
            """
            INSERT INTO blood_pressure_detail (
                reading_id, systolic, diastolic
            )
            VALUES (%s, %s, %s)
            """,
            (reading_id, detail.systolic, detail.diastolic),
        )

    elif reading.vital_type_id == 8:
        detail = reading.steps

        cur.execute(
            """
            INSERT INTO step_aggregate (
                reading_id,
                activity_date,
                total_steps,
                completeness_status,
                activity_type
            )
            VALUES (%s, %s, %s, %s, %s)
            """,
            (
                reading_id,
                detail.activity_date,
                detail.total_steps,
                detail.completeness_status,
                detail.activity_type,
            ),
        )

    elif reading.vital_type_id == 9:
        detail = reading.sleep

        cur.execute(
            """
            INSERT INTO sleep_session (
                reading_id,
                sleep_start,
                sleep_end,
                session_type,
                interruption_details
            )
            VALUES (%s, %s, %s, %s, %s)
            """,
            (
                reading_id,
                detail.sleep_start,
                detail.sleep_end,
                detail.session_type,
                (
                    Jsonb(detail.interruption_details)
                    if detail.interruption_details is not None
                    else None
                ),
            ),
        )

def insert_reading_contexts(
    cur,
    reading_id: int,
    reading: VitalReadingCreate,
) -> None:
    """Insert the validated contexts associated with a reading."""

    for context in reading.contexts:
        cur.execute(
            """
            INSERT INTO reading_context (
                reading_id,
                context_type,
                context_value
            )
            VALUES (%s, %s, %s)
            """,
            (
                reading_id,
                context.context_type,
                context.context_value,
            ),
        )

@router.post("", status_code=status.HTTP_201_CREATED)
def create_vital_reading(
    reading: VitalReadingCreate,
    patient_id: int = Depends(get_current_patient),
):
    """Create a vital reading for the authenticated patient."""

    received_at = validate_recorded_at(reading.recorded_at)

    evaluation_status = None
    try:
        with get_api_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    set_patient_context(cur, patient_id)

                    if reading.source == "DEVICE":
                        validate_device(
                            cur,
                            patient_id,
                            reading.device_id,
                            reading.vital_type_id,
                        )

                    validate_reading_contexts(cur, reading)

                    reading_id = insert_vital_reading(
                        cur,
                        patient_id,
                        reading,
                        received_at,
                    )

                    insert_vital_detail(cur, reading_id, reading)
                    insert_reading_contexts(cur, reading_id, reading)

                    # Check deferred integrity triggers while the
                    # patient role and RLS context are still active.
                    cur.execute("SET CONSTRAINTS ALL IMMEDIATE")

            if reading.vital_type_id <= 7 and patient_reading_evaluation.enabled():
                evaluation_status = patient_reading_evaluation.evaluate_submission(conn, reading_id)

    except (
        psycopg.IntegrityError,
        psycopg.errors.RaiseException,
    ) as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Reading conflicts with database integrity rules",
        ) from exc

    response = {
        "reading_id": reading_id,
        "message": "Vital reading created successfully",
    }
    if evaluation_status is not None:
        response["evaluation_status"] = evaluation_status
    return response

@router.get("")
def get_vital_reading_history(
    limit: int = Query(default=50, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=256),
    vital_type_id: int | None = Query(default=None, ge=1, le=9),
    recorded_from: datetime | None = Query(default=None),
    recorded_to: datetime | None = Query(default=None),
    measurement_from: date | None = Query(default=None),
    measurement_to: date | None = Query(default=None),
    patient_id: int = Depends(get_current_patient),
    valid_only: bool = Query(default=False),
):
    """Return the authenticated patient's vital history, newest first."""

    return fetch_vital_history(
        patient_id=patient_id,
        limit=limit,
        cursor=cursor,
        vital_type_id=vital_type_id,
        recorded_from=recorded_from,
        recorded_to=recorded_to,
        measurement_from=measurement_from,
        measurement_to=measurement_to,
        valid_only=valid_only,
    )


def fetch_vital_history(
    patient_id: int,
    limit: int = 50,
    cursor: str | None = None,
    vital_type_id: int | None = None,
    recorded_from: datetime | None = None,
    recorded_to: datetime | None = None,
    measurement_from: date | None = None,
    measurement_to: date | None = None,
    *,
    clinician_id: int | None = None,
    valid_only: bool = False,
):
    """Retrieve paginated vital history for an authorized patient."""

    for name, value in (
        ("recorded_from", recorded_from),
        ("recorded_to", recorded_to),
    ):
        if value is not None and value.utcoffset() is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"{name} must include a timezone",
            )

    if (
        recorded_from is not None
        and recorded_to is not None
        and recorded_from >= recorded_to
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="recorded_from must be earlier than recorded_to",
        )
    conditions = ["vr.patient_id = %s"]
    params = [patient_id]
    if valid_only:
        conditions.extend(("vr.quality_status = 'VALID'", "vr.recorded_at <= CURRENT_TIMESTAMP"))

    if vital_type_id is not None:
        conditions.append("vr.vital_type_id = %s")
        params.append(vital_type_id)

    if recorded_from is not None:
        conditions.append("vr.recorded_at >= %s")
        params.append(recorded_from)

    if recorded_to is not None:
        conditions.append("vr.recorded_at < %s")
        params.append(recorded_to)

    if measurement_from is not None or measurement_to is not None:
        if vital_type_id not in (8, 9):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Measurement-date filters require Steps or Sleep",
            )

        if (
            measurement_from is not None
            and measurement_to is not None
            and measurement_from >= measurement_to
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="measurement_from must be earlier than measurement_to",
            )

        measurement_date = (
            "st.activity_date"
            if vital_type_id == 8
            else "(sl.sleep_end AT TIME ZONE 'UTC')::date"
        )

        if measurement_from is not None:
            conditions.append(f"{measurement_date} >= %s")
            params.append(measurement_from)

        if measurement_to is not None:
            conditions.append(f"{measurement_date} < %s")
            params.append(measurement_to)

    if cursor is not None:
        cursor_time, cursor_id = decode_history_cursor(cursor)
        conditions.append(
            "(vr.recorded_at, vr.reading_id) < (%s, %s)"
        )
        params.extend([cursor_time, cursor_id])

    where_clause = " AND ".join(conditions)
    params.append(limit + 1)

    with get_api_connection() as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                set_patient_access_context(cur, patient_id, clinician_id)

                cur.execute(
                    f"""
                    SELECT
                        vr.reading_id,
                        vr.vital_type_id,
                        vt.vital_name,
                        vt.canonical_unit,
                        vr.numeric_value,
                        vr.raw_value,
                        bp.systolic,
                        bp.diastolic,
                        st.activity_date,
                        st.total_steps,
                        st.completeness_status,
                        st.activity_type,
                        sl.sleep_start,
                        sl.sleep_end,
                        sl.duration_minutes,
                        sl.session_type,
                        vr.recorded_at,
                        vr.received_at,
                        vr.source,
                        vr.quality_status
                    FROM public.vital_reading AS vr
                    JOIN public.vital_type AS vt
                        ON vt.vital_type_id = vr.vital_type_id
                    LEFT JOIN public.blood_pressure_detail AS bp
                        ON bp.reading_id = vr.reading_id
                    LEFT JOIN public.step_aggregate AS st
                        ON st.reading_id = vr.reading_id
                    LEFT JOIN public.sleep_session AS sl
                        ON sl.reading_id = vr.reading_id
                    WHERE {where_clause}
                    ORDER BY vr.recorded_at DESC, vr.reading_id DESC
                    LIMIT %s
                    """,
                    params,
                )

                rows = cur.fetchall()

    has_more = len(rows) > limit
    items = rows[:limit]
    next_cursor = None

    if has_more:
        last = items[-1]
        next_cursor = encode_history_cursor(
            last["recorded_at"],
            last["reading_id"],
        )

    return {
        "items": items,
        "has_more": has_more,
        "next_cursor": next_cursor,
    }


@router.get(
    "/{reading_id}",
    responses={
        404: {"description": "Vital reading not found"},
    },
)
def get_vital_reading(
    reading_id: int,
    patient_id: int = Depends(get_current_patient),
):
    """Return one vital reading belonging to the authenticated patient."""

    return fetch_vital_reading(
        patient_id=patient_id,
        reading_id=reading_id,
    )


def fetch_vital_reading(
    patient_id: int,
    reading_id: int,
    *,
    clinician_id: int | None = None,
):
    """Retrieve a vital reading for an authorized patient."""

    if not 1 <= reading_id <= 9223372036854775807:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Vital reading not found",
        )

    with get_api_connection() as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                set_patient_access_context(cur, patient_id, clinician_id)

                cur.execute(
                    """
                    SELECT
                        vr.reading_id,
                        vr.vital_type_id,
                        vt.vital_name,
                        vt.canonical_unit,
                        vr.device_id, d.device_name,
                        vr.numeric_value,
                        vr.raw_value,
                        vr.original_unit,
                        vr.recorded_at,
                        vr.received_at,
                        vr.source,
                        vr.quality_status,
                        bp.systolic,
                        bp.diastolic,
                        st.activity_date,
                        st.total_steps,
                        st.completeness_status,
                        st.activity_type,
                        sl.sleep_start,
                        sl.sleep_end,
                        sl.duration_minutes,
                        sl.session_type,
                        sl.interruption_details
                    FROM public.vital_reading AS vr
                    JOIN public.vital_type AS vt
                        ON vt.vital_type_id = vr.vital_type_id
                    LEFT JOIN public.device d ON d.device_id = vr.device_id AND d.patient_id = vr.patient_id
                    LEFT JOIN public.blood_pressure_detail AS bp
                        ON bp.reading_id = vr.reading_id
                    LEFT JOIN public.step_aggregate AS st
                        ON st.reading_id = vr.reading_id
                    LEFT JOIN public.sleep_session AS sl
                        ON sl.reading_id = vr.reading_id
                    WHERE vr.patient_id = %s
                        AND vr.reading_id = %s
                    """,
                    (patient_id, reading_id),
                )

                reading = cur.fetchone()

                if reading is None:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail="Vital reading not found",
                    )

                cur.execute(
                    """
                    SELECT context_type, context_value
                    FROM public.reading_context
                    WHERE reading_id = %s
                    ORDER BY context_type
                    """,
                    (reading_id,),
                )

                reading["contexts"] = cur.fetchall()

    return reading
