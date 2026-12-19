const API_BASE =
  (typeof import.meta !== 'undefined' && import.meta.env?.VITE_API_BASE_URL) ||
  'http://localhost:8000';

const DEFAULT_TIMEOUT_MS = 10000;

async function request(
  path,
  { method = 'GET', body, headers = {}, timeoutMs = DEFAULT_TIMEOUT_MS } = {}
) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);

  const init = {
    method,
    headers: { ...headers },
    signal: controller.signal,
  };

  if (body !== undefined && body !== null) {
    if (body instanceof FormData) {
      init.body = body;
    } else {
      init.headers['Content-Type'] =
        init.headers['Content-Type'] || 'application/json';
      init.body = typeof body === 'string' ? body : JSON.stringify(body);
    }
  }

  try {
    const res = await fetch(`${API_BASE}${path}`, init);
    const contentType = res.headers.get('content-type') || '';
    const data = contentType.includes('application/json')
      ? await res.json().catch(() => ({}))
      : await res.text().catch(() => '');

    if (!res.ok) {
      const detail =
        (data && typeof data === 'object' && (data.detail || data.message)) ||
        `HTTP ${res.status}`;
      const err = new Error(detail);
      err.status = res.status;
      err.data = data;
      throw err;
    }

    return data;
  } finally {
    clearTimeout(timer);
  }
}

export async function healthCheck() {
  return request('/health');
}

export async function sendOtp(phone) {
  const cleanPhone = String(phone || '').replace(/\D/g, '').slice(-10);
  return request('/auth/send-otp', {
    method: 'POST',
    body: { phone: cleanPhone },
  });
}

export async function listTrips() {
  return request('/trips');
}

export async function createTrip(tripPayload) {
  return request('/trips', {
    method: 'POST',
    body: tripPayload,
  });
}

export async function evaluateTrip(tripId, delayMinutes) {
  const id = encodeURIComponent(tripId || 'trip-12301');
  return request(`/trips/${id}/evaluate`, {
    method: 'POST',
    body: { delay_minutes: Number(delayMinutes) || 0 },
  });
}

export async function getBackups(tripId) {
  const id = encodeURIComponent(tripId || 'trip-12301');
  return request(`/trips/${id}/backups`);
}

export async function parseTicket(fileOrFormData, note = '') {
  let formData;
  if (fileOrFormData instanceof FormData) {
    formData = fileOrFormData;
  } else {
    formData = new FormData();
    if (fileOrFormData) {
      formData.append('file', fileOrFormData);
    }
    if (note) {
      formData.append('note', note);
    }
  }

  return request('/tickets/parse', {
    method: 'POST',
    body: formData,
    timeoutMs: 25000,
  });
}

export async function createShareLink(tripId) {
  const id = encodeURIComponent(tripId || 'trip-12301');
  return request(`/trips/${id}/share`, {
    method: 'POST',
  });
}

export async function getShareLink(token) {
  const safeToken = encodeURIComponent(token);
  return request(`/share/${safeToken}`);
}

export async function triggerWakeupCall(payload) {
  return request('/alerts/wakeup-call', {
    method: 'POST',
    body: payload,
    timeoutMs: 20000,
  });
}

export const api = {
  baseUrl: API_BASE,
  healthCheck,
  sendOtp,
  listTrips,
  createTrip,
  evaluateTrip,
  getBackups,
  parseTicket,
  createShareLink,
  getShareLink,
  triggerWakeupCall,
};

export default api;