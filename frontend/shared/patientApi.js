const DEFAULT_API_BASE = 'http://localhost:8000';

const API_BASE = (
  import.meta.env?.VITE_API_BASE_URL || DEFAULT_API_BASE
).replace(/\/+$/, '');

async function request(path, token, options = {}) {
  if (!token) {
    throw new Error('Authentication is required.');
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${token}`,
      ...(options.headers || {}),
    },
  });

  const payload = response.status === 204
    ? null
    : await response.json().catch(() => null);

  if (!response.ok) {
    const detail = payload?.detail;

    const message = Array.isArray(detail)
      ? detail.map((item) => item.msg || 'Invalid input').join('; ')
      : typeof detail === 'string'
        ? detail
        : `Request failed (${response.status})`;

    throw new Error(message);
  }

  return payload;
}

function buildQuery(params = {}) {
  const query = new URLSearchParams();

  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') {
      query.set(key, String(value));
    }
  });

  const result = query.toString();
  return result ? `?${result}` : '';
}

export const patientApi = {
  // Vital type catalog
  vitalTypes: (token) =>
    request('/vitals/types', token),

  // Vital entry
  createVital: (token, body) =>
    request('/patients/me/vitals', token, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  // Vital history
  vitalHistory: (token, params = {}) =>
    request(
      `/patients/me/vitals${buildQuery(params)}`,
      token
    ),

  vitalDetail: (token, readingId) =>
    request(`/patients/me/vitals/${readingId}`, token),

  // Monitoring
  monitoringPlan: (token) =>
    request('/patients/me/monitoring-plan', token),

  monitoringSchedules: (token) =>
    request('/patients/me/monitoring-schedules', token),

  // Devices
  devices: (token) =>
    request('/patients/me/devices', token),

  deviceStatusHistory: (token, deviceId, params = {}) =>
    request(
      `/patients/me/devices/${deviceId}/status-history${buildQuery(params)}`,
      token
    ),
};