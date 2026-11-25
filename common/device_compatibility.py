"""Shared device compatibility rules for vital measurements."""

COMPATIBLE_DEVICES = {
    1: {"BP_MONITOR"},
    2: {"SMARTWATCH"},
    3: {"PULSE_OXIMETER", "SMARTWATCH"},
    4: {"GLUCOSE_METER", "CGM"},
    5: {"THERMOMETER"},
    6: {"SMART_SCALE"},
    7: {"RESPIRATORY_MONITOR"},
    8: {"FITNESS_TRACKER", "SMARTWATCH"},
    9: {"SLEEP_TRACKER", "SMARTWATCH"},
}


def is_device_compatible(
    vital_type_id: int,
    device_type: str,
) -> bool:
    """Check whether a device supports the specified vital type."""
    return device_type in COMPATIBLE_DEVICES.get(
        vital_type_id, set()
    )
