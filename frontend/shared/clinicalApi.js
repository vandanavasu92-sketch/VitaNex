import { authenticatedFetch } from './authApi.js';
const DEFAULT_API_BASE = '/api';

function buildQuery(params = {}) {
  const query = new URLSearchParams();

  Object.entries(params).forEach(([key, value]) => {
    if (
      value !== undefined &&
      value !== null &&
      value !== ''
    ) {
      query.set(key, String(value));
    }
  });

  const queryString = query.toString();

  return queryString ? `?${queryString}` : '';
}
async function request(path, token, options = {}) {
  const response = await authenticatedFetch(`${DEFAULT_API_BASE}${path}`, token, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${token}`,
      ...(options.headers || {}),
    },
  });
  const payload = response.status === 204 ? null : await response.json().catch(() => null);
  if (!response.ok) {
    const message = payload?.detail || `Request failed (${response.status})`;
    throw new Error(typeof message === 'string' ? message : JSON.stringify(message));
  }
  return payload;
}

export const clinicalApi = {
  // Clinician profile and dashboard

  clinicianProfile: (token) =>
    request('/clinicians/me', token),

  clinicianDashboard: (token, params = {}, options = {}) =>
    request(
      `/clinicians/me/dashboard${buildQuery(params)}`,
      token,
      options
    ),

  // Assigned patients

  assignedPatients: (token, params = {}) =>
    request(
      `/clinicians/patients${buildQuery(params)}`,
      token
    ),

  patientRecord: (token, patientId) =>
    request(
      `/clinicians/patients/${patientId}`,
      token
    ),

    vitalTypes(token) {
    return request("/vitals/types", token);
  },

  patientVitals(token, patientId, params = {}) {
    return request(
      `/clinicians/patients/${patientId}/vitals${buildQuery(params)}`,
      token
    );
  },

  patientVitalDetail(token, patientId, readingId) {
    return request(
      `/clinicians/patients/${patientId}/vitals/${readingId}`,
      token
    );
  },
    // Assigned patient devices

  patientDevices(token, patientId) {
    return request(
      `/clinicians/patients/${patientId}/devices`,
      token
    );
  },

  patientDeviceHistory(token, patientId, deviceId, params = {}) {
    return request(
      `/clinicians/patients/${patientId}/devices/${deviceId}/status-history${buildQuery(params)}`,
      token
    );
  },

    // Assigned patient monitoring plans and schedules

  patientMonitoringPlans(token, patientId) {
    return request(
      `/clinicians/patients/${patientId}/monitoring-plans`,
      token
    );
  },

  patientMonitoringSchedules(
    token,
    patientId,
    planId,
    params = {}
  ) {
    return request(
      `/clinicians/patients/${patientId}/monitoring-plans/${planId}/schedules${buildQuery(params)}`,
      token
    );
  },
  // Monitoring management

  createMonitoringPlan(token, patientId, body) {
    return request(
      `/clinicians/patients/${patientId}/monitoring-plan`,
      token,
      { method: 'POST', body: JSON.stringify(body) }
    );
  },

  updateMonitoringPlan(token, patientId, planId, body) {
    return request(
      `/clinicians/patients/${patientId}/monitoring-plan/${planId}`,
      token,
      { method: 'PATCH', body: JSON.stringify(body) }
    );
  },

  createMonitoringSchedule(token, patientId, planId, body) {
    return request(
      `/clinicians/patients/${patientId}/monitoring-plans/${planId}/schedules`,
      token,
      { method: 'POST', body: JSON.stringify(body) }
    );
  },

  updateMonitoringSchedule(token, patientId, planId, scheduleId, body) {
    return request(
      `/clinicians/patients/${patientId}/monitoring-plans/${planId}/schedules/${scheduleId}`,
      token,
      { method: 'PATCH', body: JSON.stringify(body) }
    );
  },

  // Alerts

  alerts: (token, params = {}) =>
    request(
      `/alerts${buildQuery(params)}`,
      token
    ),

  alert: (token, id) =>
    request(`/alerts/${id}`, token),

  changeAlertStatus: (token, id, body) =>
    request(`/alerts/${id}/status`, token, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  // Alert rules

  alertRules: (token, params = {}) =>
    request(
      `/alert-rules${buildQuery(params)}`,
      token
    ),

  createAlertRule: (token, body) =>
    request('/alert-rules', token, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  updateAlertRule: (token, ruleId, body) =>
    request(`/alert-rules/${ruleId}`, token, {
      method: 'PATCH',
      body: JSON.stringify(body),
    }),

  // Clinical reviews

  clinicalReviews: (token, params = {}) =>
    request(
      `/clinical-reviews${buildQuery(params)}`,
      token
    ),

  patientReviews: (token, patientId, params = {}) =>
    request(
      `/patients/${patientId}/reviews${buildQuery(params)}`,
      token
    ),

  createReview: (token, id, body) =>
    request(`/alerts/${id}/reviews`, token, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  // Clinical notes

  patientNotes: (token, patientId, params = {}) =>
    request(
      `/patients/${patientId}/notes${buildQuery(params)}`,
      token
    ),

  createNote: (token, patientId, body) =>
    request(`/patients/${patientId}/notes`, token, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  // Clinician follow-ups

  followUps: (token, params = {}) =>
    request(
      `/follow-ups${
        typeof params === 'string'
          ? params
          : buildQuery(params)
      }`,
      token
    ),

  createFollowUp: (token, body) =>
    request('/follow-ups', token, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  updateFollowUp: (token, id, body) =>
    request(`/follow-ups/${id}`, token, {
      method: 'PATCH',
      body: JSON.stringify(body),
    }),

  // Notifications

  notifications: (token, params = {}) =>
    request(
      `/notifications${buildQuery(params)}`,
      token
    ),

  markNotificationRead: (token, id) =>
    request(`/notifications/${id}/read`, token, {
      method: 'PATCH',
    }),

  // Patient-facing clinical workflows

  myAlerts: (token) =>
    request('/my/alerts', token),

  myFollowUps: (token, params = {}) =>
    request(
      `/my/follow-ups${buildQuery(params)}`,
      token
    ),

  myNotifications: (token) =>
    request('/my/notifications', token),
};
