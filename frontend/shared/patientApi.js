import { authenticatedFetch } from './authApi.js';
async function get(path, token, signal) {
  const response = await authenticatedFetch(`/api/patients/me${path}`, token, {
    headers: { Authorization: `Bearer ${token}` }, signal,
  });
  if (!response.ok) throw new Error(response.status === 401 ? 'Your session has expired. Please sign out and sign in again.' : 'Unable to load patient data. Please try again.');
  return response.json();
}
async function request(path, token, {signal, method='GET', body}={}) {
  const response = await authenticatedFetch(`/api${path}`, token, {
    method, signal, headers: {Authorization: `Bearer ${token}`, ...(body !== undefined ? {'Content-Type':'application/json'} : {})},
    ...(body !== undefined ? {body: JSON.stringify(body)} : {}),
  });
  const result = await response.json().catch(()=>null);
  if (!response.ok) {
    const detail = result?.detail;
    throw new Error(response.status === 401 ? 'Your session has expired. Please sign out and sign in again.' : typeof detail === 'string' ? detail : Array.isArray(detail) ? detail.map(d=>d.msg).join('; ') : 'Unable to complete the request. Please try again.');
  }
  return result;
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
  profile: (token, signal) => request('/patients/me', token, {signal}),
  updateProfile: (token, body) => request('/patients/me', token, {method:'PATCH', body}),
  notifications: (token, params, signal) => request(`/notifications?${new URLSearchParams(params)}`, token, {signal}),
  markNotificationRead: (token, id) => request(`/my/notifications/${encodeURIComponent(id)}/read`, token, {method:'PATCH'}),
  dashboard: (token, signal) => get('/dashboard', token, signal),
  history: (token, params, signal) => get(`/vitals?${new URLSearchParams(params)}`, token, signal),
  // Vital type catalog
  vitalTypes: (token) =>
    request('/vitals/types', token),

  // Vital entry
  createVital: (token, body) =>
    request('/patients/me/vitals', token, {
      method: 'POST',
      body,
    }),

  // Vital history
  vitalHistory: (token, params = {}, signal) =>
    request(
      `/patients/me/vitals${buildQuery(params)}`,
      token,
      { signal }
    ),

  vitalDetail: (token, readingId) =>
    request(`/patients/me/vitals/${encodeURIComponent(readingId)}`, token),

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
      `/patients/me/devices/${encodeURIComponent(deviceId)}/status-history${buildQuery(params)}`,
      token
    ),
};
export async function loadTrend(token, vitalId, signal, hours = 168) {
  if (![24, 168, 720].includes(hours)) throw new Error('Invalid trend period');
  const base = { vital_type_id: String(vitalId), limit: '100', recorded_to: new Date().toISOString() };
  let cursor, anchor;
  do {
    const page = await patientApi.history(token, { ...base, ...(cursor ? { cursor } : {}) }, signal);
    anchor = page.items.find(r => r.quality_status === 'VALID');
    cursor = page.has_more ? page.next_cursor : null;
  } while (!anchor && cursor);
  if (!anchor) return { readings: [] };
  const end = new Date(anchor.recorded_at), start = new Date(end.getTime() - hours * 3600000);
  const params = { ...base, recorded_from: start.toISOString(), recorded_to: new Date(end.getTime() + 1).toISOString() };
  const readings = [];
  cursor = null;
  do {
    const page = await patientApi.history(token, { ...params, ...(cursor ? { cursor } : {}) }, signal);
    readings.push(...page.items.filter(r => r.quality_status === 'VALID'));
    cursor = page.has_more ? page.next_cursor : null;
  } while (cursor);
  return { start, end, readings: readings.sort((a,b)=>new Date(a.recorded_at)-new Date(b.recorded_at) || Number(a.reading_id)-Number(b.reading_id)) };
}

export async function loadWellnessReadings(
  token,
  vitalId,
  measurementFrom,
  measurementTo,
  signal
) {
  if (![8, 9].includes(vitalId)) {
    throw new Error('Invalid wellness measurement type');
  }

  const params = {
    vital_type_id: vitalId,
    limit: 100,
    ...(vitalId === 8
      ? {
          measurement_from: measurementFrom,
          measurement_to: measurementTo,
        }
      : {}),
  };

  const readings = new Map();
  const seenCursors = new Set();
  let cursor = null;

  do {
    const page = await patientApi.history(
      token,
      {
        ...params,
        ...(cursor ? { cursor } : {}),
      },
      signal
    );

    for (const reading of page.items) {
      if (reading.quality_status === 'VALID') {
        readings.set(reading.reading_id, reading);
      }
    }

    if (!page.has_more) {
      break;
    }

    if (
      !page.next_cursor ||
      seenCursors.has(page.next_cursor)
    ) {
      throw new Error('Unable to complete wellness data retrieval');
    }

    cursor = page.next_cursor;
    seenCursors.add(cursor);
  } while (cursor);

  return Array.from(readings.values());
}
