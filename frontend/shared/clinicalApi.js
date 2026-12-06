import { authenticatedFetch } from './authApi.js';
const DEFAULT_API_BASE = '/api';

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
  alerts: (token) => request('/alerts', token),
  alert: (token, id) => request(`/alerts/${id}`, token),
  changeAlertStatus: (token, id, body) => request(`/alerts/${id}/status`, token, { method: 'POST', body: JSON.stringify(body) }),
  createReview: (token, id, body) => request(`/alerts/${id}/reviews`, token, { method: 'POST', body: JSON.stringify(body) }),
  createNote: (token, patientId, body) => request(`/patients/${patientId}/notes`, token, { method: 'POST', body: JSON.stringify(body) }),
  followUps: (token, query = '') => request(`/follow-ups${query}`, token),
  createFollowUp: (token, body) => request('/follow-ups', token, { method: 'POST', body: JSON.stringify(body) }),
  updateFollowUp: (token, id, body) => request(`/follow-ups/${id}`, token, { method: 'PATCH', body: JSON.stringify(body) }),
  notifications: (token) => request('/notifications', token),
  markNotificationRead: (token, id) => request(`/notifications/${id}/read`, token, { method: 'PATCH' }),
  myAlerts: (token) => request('/my/alerts', token),
  myFollowUps: (token) => request('/my/follow-ups', token),
  myNotifications: (token) => request('/my/notifications', token),
};
