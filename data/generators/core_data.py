import random
from datetime import date, timedelta

from data.generators.export_data import export_to_csv
from data.generators.generate_dataset import OUTPUT_DIR, PATIENT_COUNT, SEED


CLINICIAN_COUNT = 60
CREATED_AT = "2025-09-01T00:00:00+00:00"
SECONDARY_DEVICES = (
    "BP_MONITOR", "PULSE_OXIMETER", "GLUCOSE_METER",
    "THERMOMETER", "SMART_SCALE", "RESPIRATORY_MONITOR",
)
FINAL_EVENTS = {
    0: "LOW_BATTERY",
    1: "DISCONNECTED",
    2: "SYNC_FAILURE",
    3: "SENSOR_ERROR",
    4: "NOT_WORN",
}

CORE_FIELDS = {
    "clinician": ("clinician_id", "first_name", "last_name", "email", "created_at"),
    "patient": (
        "patient_id", "clinician_id", "first_name", "last_name",
        "date_of_birth", "email", "created_at",
    ),
    "user_account": (
        "email", "password_hash", "role", "patient_id", "clinician_id", "created_at",
    ),
    "device": (
        "device_id", "patient_id", "device_type", "device_name",
        "device_identifier", "battery_level", "registered_at",
    ),
    "device_status_history": ("device_id", "event_type", "occurred_at", "received_at"),
}


def generate_core_data():
    rng = random.Random(SEED)
    clinicians = [
        {
            "clinician_id": clinician_id,
            "first_name": "Clinician",
            "last_name": f"Demo {clinician_id:03d}",
            "email": f"clinician{clinician_id:03d}@vitanex.example",
            "created_at": CREATED_AT,
        }
        for clinician_id in range(1, CLINICIAN_COUNT + 1)
    ]
    patients = [
        {
            "patient_id": patient_id,
            "clinician_id": 1 + (patient_id - 1) % CLINICIAN_COUNT,
            "first_name": "Patient",
            "last_name": f"Demo {patient_id:04d}",
            "date_of_birth": date(1945, 1, 1) + timedelta(days=rng.randrange(365 * 60)),
            "email": f"patient{patient_id:04d}@vitanex.example",
            "created_at": CREATED_AT,
        }
        for patient_id in range(1, PATIENT_COUNT + 1)
    ]

    devices = []
    events = []
    for patient in patients:
        patient_id = patient["patient_id"]
        secondary_type = SECONDARY_DEVICES[(patient_id - 1) % len(SECONDARY_DEVICES)]
        device_types = ["SMARTWATCH", secondary_type]

        # Two out of every five patients on each clinician's roster get a third device.
        roster_position = (patient_id - 1) // CLINICIAN_COUNT
        if roster_position % 5 < 2:
            third_type = "FITNESS_TRACKER" if patient_id % 2 else "SLEEP_TRACKER"
            device_types.append(third_type)

        for device_type in device_types:
            device_id = len(devices) + 1
            final_event = FINAL_EVENTS.get(device_id % 20, "SYNC_SUCCESS")
            battery_range = (5, 19) if final_event == "LOW_BATTERY" else (25, 100)

            devices.append({
                "device_id": device_id,
                "patient_id": patient_id,
                "device_type": device_type,
                "device_name": device_type.replace("_", " ").title(),
                "device_identifier": f"VITANEX-SYNTH-{device_id:05d}",
                "battery_level": rng.randint(*battery_range),
                "registered_at": "2026-08-01T00:00:00+00:00",
            })

            for event_type, day in (
                ("SYNC_SUCCESS", "2026-09-17"),
                (final_event, "2026-09-18"),
            ):
                events.append({
                    "device_id": device_id,
                    "event_type": event_type,
                    "occurred_at": f"{day}T12:00:00+00:00",
                    "received_at": f"{day}T12:00:30+00:00",
                })

    accounts = []
    for role, profiles in (("CLINICIAN", clinicians), ("PATIENT", patients)):
        for profile in profiles:
            accounts.append({
                "email": profile["email"],
                "password_hash": "!vitanex-synthetic-login-disabled",
                "role": role,
                "patient_id": profile["patient_id"] if role == "PATIENT" else None,
                "clinician_id": profile["clinician_id"] if role == "CLINICIAN" else None,
                "created_at": CREATED_AT,
            })

    return {
        "clinician": clinicians,
        "patient": patients,
        "device": devices,
        "device_status_history": events,
        "user_account": accounts,
    }


if __name__ == "__main__":
    for table, rows in generate_core_data().items():
        count = export_to_csv(rows, OUTPUT_DIR / f"{table}.csv", CORE_FIELDS[table])
        print(f"{table}: {count:,}")