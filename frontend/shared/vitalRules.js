export const COMPATIBLE_DEVICES = {
  1: ['BP_MONITOR'],
  2: ['SMARTWATCH'],
  3: ['PULSE_OXIMETER', 'SMARTWATCH'],
  4: ['GLUCOSE_METER', 'CGM'],
  5: ['THERMOMETER'],
  6: ['SMART_SCALE'],
  7: ['RESPIRATORY_MONITOR'],
  8: ['FITNESS_TRACKER', 'SMARTWATCH'],
  9: ['SLEEP_TRACKER', 'SMARTWATCH'],
};

export const READING_CONTEXTS = {
  1: {
    POSTURE: ['SEATED', 'STANDING'],
    ACTIVITY_STATE: ['RESTING', 'POST_EXERCISE'],
    MEASUREMENT_ATTEMPT: ['INITIAL', 'REPEAT'],
  },
  2: {
    ACTIVITY_STATE: [
      'RESTING', 'WALKING', 'EXERCISING', 'SLEEPING',
    ],
  },
  4: {
    MEAL_TIMING: [
      'FASTING', 'PRE_MEAL', 'POST_MEAL', 'BEDTIME',
    ],
  },
  5: {
    MEASUREMENT_SITE: [
      'ORAL', 'AXILLARY', 'TYMPANIC', 'TEMPORAL',
    ],
  },
  6: {
    TIME_OF_DAY: ['MORNING', 'EVENING'],
    MEAL_STATE: ['BEFORE_MEAL', 'AFTER_MEAL'],
    CLOTHING: ['CLOTHED', 'UNCLOTHED'],
  },
  7: {
    ACTIVITY_STATE: [
      'RESTING', 'SLEEPING', 'EXERCISING',
    ],
  },
};

export const STRUCTURED_VITAL_TYPES = [1, 8, 9];

export const STEP_COMPLETENESS = ['PARTIAL', 'COMPLETE'];

export const STEP_ACTIVITY_TYPES = [
  'WALKING', 'RUNNING', 'MIXED',
];

export const SLEEP_SESSION_TYPES = ['NIGHT', 'NAP'];

export const GLUCOSE_RAW_VALUES = ['HI', 'LO'];

export function getCompatibleDevices(vitalTypeId, devices = []) {
  const compatibleTypes =
    COMPATIBLE_DEVICES[Number(vitalTypeId)] || [];

  return devices.filter((device) =>
    compatibleTypes.includes(device.device_type)
  );
}

export function getReadingContexts(vitalTypeId) {
  return READING_CONTEXTS[Number(vitalTypeId)] || {};
}

export function formatLabel(value) {
  if (value === null || value === undefined || value === '') {
    return '—';
  }

  return String(value)
    .toLowerCase()
    .replace(/_/g, ' ')
    .replace(/\b\w/g, (letter) => letter.toUpperCase());
}
// Supported input limits for VitaNex. Patient-specific alert limits are separate.
export const SCALAR_MEASUREMENT_LIMITS = {
  2: { min: 20, max: 300, step: 0.01, unit: 'bpm' },
  3: { min: 1, max: 100, step: 0.01, unit: '%' },
  4: { min: 10, max: 1000, step: 0.01, unit: 'mg/dL' },
  5: { min: 25, max: 45, step: 0.01, unit: '°C' },
  6: { min: 1, max: 500, step: 0.01, unit: 'kg' },
  7: { min: 1, max: 100, step: 0.01, unit: 'breaths/min' },
};

export const BP_MEASUREMENT_LIMITS = {
  systolic: { min: 40, max: 300, step: 1, unit: 'mmHg' },
  diastolic: { min: 20, max: 200, step: 1, unit: 'mmHg' },
};
export const STEP_MEASUREMENT_LIMITS = { min: 0, max: 100000, step: 1, unit: 'steps/day' };
export const SLEEP_DURATION_LIMITS = { min: 1, max: 1440, unit: 'minutes' };
