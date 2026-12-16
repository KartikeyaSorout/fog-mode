const DEFAULT_API_BASE = import.meta.env.VITE_API_URL || '';

export function getApiBase() {
  return (localStorage.getItem('fog_mode_api_url') || DEFAULT_API_BASE).replace(/\/+$/, '');
}

async function req(path, options = {}) {
  const base = getApiBase();
  if (!base) {
    throw new Error('API URL not configured yet.');
  }
  const res = await fetch(`${base}${path}`, {
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
    ...options,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.error || `Request failed (${res.status})`);
  }
  return data;
}

export const api = {
  health: () => req('/health'),
  scenarios: () => req('/scenarios'),
  searchStations: (q = '') => req(`/catalog/stations?q=${encodeURIComponent(q)}`),
  searchTrains: (q = '') => req(`/catalog/trains?q=${encodeURIComponent(q)}`),
  getTrainStops: (trainNo) => req(`/catalog/trains/${encodeURIComponent(trainNo)}`),
  getConnections: (fromStn, toStn = '') =>
    req(`/catalog/connections?from_station=${encodeURIComponent(fromStn)}&to_station=${encodeURIComponent(toStn)}`),
  compareFares: ({ from_station, to_station, to_city = '', mode = 'train', travel_class = '3A', date = '' }) =>
    req(
      `/compare/fares?from_station=${encodeURIComponent(from_station)}&to_station=${encodeURIComponent(to_station)}&to_city=${encodeURIComponent(to_city)}&mode=${encodeURIComponent(mode)}&travel_class=${encodeURIComponent(travel_class)}&date=${encodeURIComponent(date)}`
    ),
  getLiveSyncConfig: () => req('/live-sync/config'),
  saveLiveSyncConfig: (payload) =>
    req('/live-sync/config', { method: 'POST', body: JSON.stringify(payload) }),
  listTrips: () => req('/trips'),
  createFromScenario: (scenario_id, extra = {}) =>
    req('/trips/from-scenario', { method: 'POST', body: JSON.stringify({ scenario_id, ...extra }) }),
  createTrip: (payload) => req('/trips', { method: 'POST', body: JSON.stringify(payload) }),
  deleteTrip: (id) => req(`/trips/${id}`, { method: 'DELETE' }),
  simulate: (id, mutation, extra = {}) =>
    req(`/trips/${id}/simulate`, { method: 'POST', body: JSON.stringify({ mutation, ...extra }) }),
  syncTripNow: (id) => req(`/trips/${id}/sync-now`, { method: 'POST', body: '{}' }),
  testAlert: (id) => req(`/trips/${id}/test-alert`, { method: 'POST', body: '{}' }),
  subscribeEmail: (email) => req('/subscribe', { method: 'POST', body: JSON.stringify({ email }) }),
  telemetry: () => req('/telemetry'),
};
