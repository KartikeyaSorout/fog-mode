const envBase =
  typeof import.meta !== 'undefined'
    ? import.meta.env?.VITE_API_URL || import.meta.env?.VITE_API_BASE_URL || ''
    : '';
const sameOrigin =
  typeof window !== 'undefined' &&
  window.location?.origin &&
  !window.location.hostname.includes('localhost') &&
  !window.location.hostname.includes('127.0.0.1')
    ? window.location.origin
    : '';
const API_BASE = (envBase || sameOrigin || 'http://localhost:8000').replace(/\/$/, '');

const SESSION_KEY = 'fog_mode_session_v1';
const AUTH_KEY = 'fog_mode_auth_v1';
const DEFAULT_TIMEOUT_MS = 28000;
let _allTrainsIndexPromise = null;

export function getAuthState() {
  try {
    if (typeof window === 'undefined' || !window.localStorage) return null;
    const raw = window.localStorage.getItem(AUTH_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

export function setAuthState(auth) {
  try {
    if (typeof window === 'undefined' || !window.localStorage) return;
    if (auth) {
      window.localStorage.setItem(AUTH_KEY, JSON.stringify(auth));
      if (auth.session_id) window.localStorage.setItem(SESSION_KEY, auth.session_id);
    } else {
      window.localStorage.removeItem(AUTH_KEY);
    }
  } catch {
    // Ignore storage errors
  }
}

export function clearAuthState() {
  setAuthState(null);
  try {
    if (typeof window !== 'undefined' && window.localStorage) {
      const guestSid = `fog_${Math.random().toString(36).slice(2, 10)}${Date.now().toString(36).slice(-4)}`;
      window.localStorage.setItem(SESSION_KEY, guestSid);
    }
  } catch {
    // Ignore storage errors
  }
}

export function getSessionId() {
  try {
    const auth = getAuthState();
    if (auth?.session_id) return auth.session_id;
    if (typeof window === 'undefined' || !window.localStorage) return 'web-public';
    let sid = window.localStorage.getItem(SESSION_KEY);
    if (!sid) {
      sid = `fog_${Math.random().toString(36).slice(2, 10)}${Date.now().toString(36).slice(-4)}`;
      window.localStorage.setItem(SESSION_KEY, sid);
    }
    return sid;
  } catch {
    return 'web-public';
  }
}

export function normalizeEvaluation(rawEv, trip = {}) {
  const ev = rawEv && typeof rawEv === 'object' ? rawEv : {};
  const train = trip.train || {};
  const leg2 = trip.leg2 || {};
  const expectedIso = ev.expected_arrival_iso || ev.eta_p50_iso || train.scheduled_arrival_iso;
  const schedMs = train.scheduled_arrival_iso ? Date.parse(train.scheduled_arrival_iso) : NaN;
  const expMs = expectedIso ? Date.parse(expectedIso) : NaN;
  const leg2DepIso = leg2.departure_iso || leg2.scheduled_dep_iso;
  const depMs = leg2DepIso ? Date.parse(leg2DepIso) : NaN;

  const delayMinutes =
    ev.delay_minutes !== undefined && ev.delay_minutes !== null
      ? Number(ev.delay_minutes)
      : train.reported_delay_min !== undefined
        ? Number(train.reported_delay_min)
        : !Number.isNaN(schedMs) && !Number.isNaN(expMs)
          ? Math.max(0, Math.round((expMs - schedMs) / 60000))
          : 25;

  const bufferMinutes =
    ev.buffer_minutes !== undefined && ev.buffer_minutes !== null
      ? Number(ev.buffer_minutes)
      : ev.p50_buffer_min !== undefined && ev.p50_buffer_min !== null
        ? Math.round(Number(ev.p50_buffer_min))
        : !Number.isNaN(depMs) && !Number.isNaN(expMs)
          ? Math.round((depMs - expMs) / 60000)
          : 60;

  const riskPct =
    ev.risk_pct !== undefined && ev.risk_pct !== null
      ? Number(ev.risk_pct)
      : ev.miss_probability !== undefined && ev.miss_probability !== null
        ? Math.max(0, Math.min(99, Math.round(Number(ev.miss_probability) * 100)))
        : bufferMinutes < 0
          ? 98
          : bufferMinutes < 35
            ? 78
            : bufferMinutes < 75
              ? 35
              : 10;

  let riskLevel = ev.risk_level;
  if (!riskLevel) {
    const state = String(ev.physical_state || '').toUpperCase();
    if (bufferMinutes < 0 || state === 'BROKEN') riskLevel = bufferMinutes < 0 ? 'MISSED' : 'HIGH';
    else if (state === 'AT_RISK' || riskPct >= 65 || bufferMinutes < 35) riskLevel = 'HIGH';
    else if (state === 'TIGHT' || riskPct >= 25 || bufferMinutes < 75) riskLevel = 'TIGHT';
    else riskLevel = 'LOW';
  }

  const fallbackCutoff = !Number.isNaN(depMs)
    ? new Date(depMs - 30 * 60000).toISOString()
    : undefined;

  return {
    ...ev,
    expected_arrival_iso: expectedIso,
    delay_minutes: delayMinutes,
    buffer_minutes: bufferMinutes,
    risk_level: riskLevel,
    risk_pct: riskPct,
    refund_cutoff_iso: ev.refund_cutoff_iso || ev.next_cutoff_iso || fallbackCutoff,
    refundable_inr: Number(
      ev.refundable_inr ?? ev.next_cutoff_refund_inr ?? leg2.fare_inr ?? leg2.ticket_fare_inr ?? 1160
    ),
  };
}

export function normalizeTrip(raw) {
  if (!raw || typeof raw !== 'object') return raw;
  const id = raw.id || raw.trip_id || `trip-${Date.now()}`;
  const train = raw.train || {};
  const leg2Raw = raw.leg2 || {};
  const leg2 = {
    ...leg2Raw,
    departure_iso: leg2Raw.departure_iso || leg2Raw.scheduled_dep_iso,
    fare_inr: Number(leg2Raw.fare_inr ?? leg2Raw.ticket_fare_inr ?? 1160),
  };
  const base = {
    ...raw,
    id,
    trip_id: raw.trip_id || id,
    title:
      raw.title ||
      `${train.train_no || 'Train'} (${train.boarding_station || 'ORIG'} → ${train.interchange_station || 'NDLS'}) → ${leg2.service_id || 'Leg 2'} (${leg2.destination_city || 'Dest'})`,
    train,
    leg2,
  };
  base.evaluation = normalizeEvaluation(raw.evaluation, base);
  return base;
}

async function request(
  path,
  { method = 'GET', body, headers = {}, timeoutMs = DEFAULT_TIMEOUT_MS } = {}
) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);

  const init = {
    method,
    headers: {
      'X-Fog-Session': getSessionId(),
      ...headers,
    },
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
        (data && typeof data === 'object' && (data.detail || data.error || data.message)) ||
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

export async function sendOtp(emailOrPhone) {
  const val = String(emailOrPhone || '').trim();
  if (val.includes('@')) {
    return request('/auth/send-otp', {
      method: 'POST',
      body: { email: val.toLowerCase() },
    });
  }
  const cleanPhone = val.replace(/\D/g, '').slice(-10);
  return request('/auth/send-otp', {
    method: 'POST',
    body: { phone: cleanPhone },
  });
}

export async function listTrips() {
  const data = await request('/trips');
  if (Array.isArray(data)) return data.map(normalizeTrip);
  return {
    ...data,
    trips: (data?.trips || []).map(normalizeTrip),
  };
}

export async function createTrip(tripPayload) {
  const data = await request('/trips', {
    method: 'POST',
    body: tripPayload,
  });
  if (data?.trip) {
    return { ...data, trip: normalizeTrip(data.trip) };
  }
  return normalizeTrip(data);
}

export async function createFromScenario(scenarioId) {
  const data = await request('/trips/from-scenario', {
    method: 'POST',
    body: { scenario_id: scenarioId },
  });
  if (data?.trip) return { ...data, trip: normalizeTrip(data.trip) };
  return normalizeTrip(data);
}

export async function deleteTrip(tripId) {
  return request(`/trips/${encodeURIComponent(tripId)}`, { method: 'DELETE' });
}

export async function patchContext(tripId, patch) {
  const data = await request(`/trips/${encodeURIComponent(tripId)}/context`, {
    method: 'PATCH',
    body: patch,
  });
  if (data?.trip) return { ...data, trip: normalizeTrip(data.trip) };
  return data;
}

export async function subscribeEmail(email) {
  return request('/subscribe', {
    method: 'POST',
    body: { email },
  });
}

export async function searchTrains(query = '', limit = 120) {
  const params = new URLSearchParams({ q: String(query || ''), limit: String(limit) });
  return request(`/catalog/trains?${params.toString()}`);
}

export async function getAllTrainsIndex() {
  if (!_allTrainsIndexPromise) {
    _allTrainsIndexPromise = request('/catalog/index', { timeoutMs: 30000 }).catch((err) => {
      _allTrainsIndexPromise = null;
      throw err;
    });
  }
  return _allTrainsIndexPromise;
}

export async function searchStations(query = '', limit = 60) {
  const params = new URLSearchParams({ q: String(query || ''), limit: String(limit) });
  return request(`/catalog/stations?${params.toString()}`);
}

export async function getTrainStops(trainNo) {
  return request(`/catalog/trains/${encodeURIComponent(String(trainNo || '').trim())}`);
}

export async function getConnections({ from_station, to_station = '', after_hhmm = '' } = {}) {
  const params = new URLSearchParams({
    from_station: String(from_station || 'NDLS').trim().toUpperCase(),
    to_station: String(to_station || '').trim().toUpperCase(),
  });
  if (after_hhmm) params.set('after_hhmm', String(after_hhmm));
  return request(`/catalog/connections?${params.toString()}`);
}

export async function compareFares({
  from_station,
  to_station,
  to_city,
  mode = 'train',
  travel_class = '3A',
  after_hhmm = '',
} = {}) {
  const params = new URLSearchParams({
    from_station: String(from_station || 'NDLS').toUpperCase(),
    to_station: String(to_station || '').toUpperCase(),
    to_city: String(to_city || ''),
    mode: String(mode || 'train'),
    travel_class: String(travel_class || '3A'),
  });
  if (after_hhmm) params.set('after_hhmm', String(after_hhmm));
  return request(`/compare/fares?${params.toString()}`);
}

export async function simulateTrip(tripId, mutation, extra = {}) {
  const id = encodeURIComponent(tripId || 'trip-12301');
  const data = await request(`/trips/${id}/simulate`, {
    method: 'POST',
    body: { mutation, ...extra },
  });
  if (data?.trip) return { ...data, trip: normalizeTrip(data.trip) };
  return data;
}

export async function syncTripNow(tripId) {
  const id = encodeURIComponent(tripId || 'trip-12301');
  const data = await request(`/trips/${id}/sync-now`, { method: 'POST', body: {} });
  if (data?.trip) return { ...data, trip: normalizeTrip(data.trip) };
  return data;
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

export async function verifyOtp(emailOrPhone, otp) {
  const val = String(emailOrPhone || '').trim();
  const cleanOtp = String(otp || '').replace(/\D/g, '').slice(0, 8);
  if (val.includes('@')) {
    return request('/auth/verify-otp', {
      method: 'POST',
      body: { email: val.toLowerCase(), otp: cleanOtp },
    });
  }
  const cleanPhone = val.replace(/\D/g, '').slice(-10);
  return request('/auth/verify-otp', {
    method: 'POST',
    body: { phone: cleanPhone, otp: cleanOtp.slice(0, 6) },
  });
}

export const api = {
  baseUrl: API_BASE,
  getSessionId,
  getAuthState,
  setAuthState,
  clearAuthState,
  normalizeTrip,
  normalizeEvaluation,
  healthCheck,
  sendOtp,
  verifyOtp,
  listTrips,
  createTrip,
  createFromScenario,
  deleteTrip,
  patchContext,
  subscribeEmail,
  evaluateTrip,
  getBackups,
  parseTicket,
  createShareLink,
  getShareLink,
  triggerWakeupCall,
  searchTrains,
  getAllTrainsIndex,
  searchStations,
  getTrainStops,
  getConnections,
  compareFares,
  simulateTrip,
  syncTripNow,
};

export default api;