async function authRequest(path, data) {
  let response;

  try {
    response = await fetch(`/api/auth${path}`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(data),
    });
  } catch {
    throw new Error(
      'Unable to connect to VitaNex. Please check your connection and try again.'
    );
  }

  const result = await response.json().catch(() => null);

  if (!response.ok) {
    const status = response.status;

    // Backend unavailable
    if ([502, 503, 504].includes(status)) {
      throw new Error(
        'The service is temporarily unavailable. Please try again later.'
      );
    }

    // Internal server error
    if (status >= 500) {
      throw new Error(
        'Something went wrong. Please try again later.'
      );
    }

    const detail = result?.detail;

    // Preserve backend authentication errors
    if (typeof detail === 'string' && detail.trim()) {
      throw new Error(detail);
    }

    // Handle FastAPI validation errors
    if (Array.isArray(detail)) {
      const message = detail
        .map((item) => item?.msg)
        .filter(Boolean)
        .join('. ');

      if (message) {
        throw new Error(message);
      }
    }

    // General fallback
    throw new Error(
      'Unable to complete your request. Please try again.'
    );
  }

  // Handle invalid API responses
  if (!result || typeof result !== 'object' || Array.isArray(result)) {
    throw new Error(
      'An unexpected response was received. Please try again.'
    );
  }

  return result;
}

export const authApi = {
  login: (data) =>
    authRequest('/login', data),

  registerPatient: (data) =>
    authRequest('/register/patient', data),

  resetPassword: (data) =>
    authRequest('/forgot-password/reset', data),
};

// Tab-scoped bearer session. JWT decoding below is for expiry/shape only;
// the backend verifies the signature, role and active account on protected APIs.
const SESSION_KEY = 'vitanex.session.v1';
export function sessionExpiry(session) {
  try {
    const parts = session.access_token.split('.');
    if (parts.length !== 3) return null;
    const claims = JSON.parse(atob(parts[1].replace(/-/g, '+').replace(/_/g, '/')));
    const id = session.role === 'PATIENT' ? session.patient_id : session.clinician_id;
    if (!['PATIENT', 'CLINICIAN'].includes(session.role) || claims.role !== session.role ||
        !Number.isSafeInteger(id) || id <= 0 || typeof claims.sub !== 'string' ||
        !claims.sub || !Number.isFinite(claims.exp) || claims.exp <= 0) return null;
    return claims.exp * 1000;
  } catch { return null; }
}
export function readSession() {
  try {
    const session = JSON.parse(sessionStorage.getItem(SESSION_KEY));
    if (sessionExpiry(session) > Date.now()) return session;
    clearSession();
  } catch { clearSession(); }
  return null;
}
export function saveSession(session) {
  // Never store credentials or profile/clinical records.
  const {access_token, role, patient_id, clinician_id} = session;
  const value = {access_token, role, ...(role === 'PATIENT' ? {patient_id} : {clinician_id})};
  if (!(sessionExpiry(value) > Date.now())) throw new Error('Invalid or expired authentication response.');
  try { sessionStorage.setItem(SESSION_KEY, JSON.stringify(value)); } catch { /* memory-only fallback */ }
  return value;
}
export function clearSession() {
  try { sessionStorage.removeItem(SESSION_KEY); } catch { /* storage unavailable */ }
}
export async function authenticatedFetch(url, token, options) {
  const response = await fetch(url, options);
  if (response.status === 401) {
    window.dispatchEvent(new CustomEvent('vitanex:unauthorized', {detail: token}));
  }
  return response;
}
export async function verifySession(session, signal) {
  const path = session.role === 'PATIENT' ? 'patients' : 'clinicians';
  const response = await fetch(`/api/${path}/me`, {
    signal, headers: {Authorization: `Bearer ${session.access_token}`}, cache: 'no-store',
  });
  if ([401,403,404].includes(response.status)) return false;
  if (!response.ok) throw new Error('Unable to verify your session. Please try again.');
  const profile = await response.json();
  const field = session.role === 'PATIENT' ? 'patient_id' : 'clinician_id';
  return profile[field] === session[field] && profile.account_status === 'ACTIVE';
}
