import './styles/main.css';
import { api, normalizeEvaluation, normalizeTrip } from './api.js';
import { initWinterScene } from './scene3d.js';

const SCENARIOS = [
  { id: 'silent_fog_trap', label: 'Fog Blackout', fogDensity: 0.032 },
  { id: 'dont_panic_recover', label: 'False Alarm Wait', fogDensity: 0.017 },
  { id: 'burn_rate_cliff', label: 'Seat Sellout', fogDensity: 0.025 },
  { id: 'preboard_tdr_rescue', label: '>3h Origin Refund', fogDensity: 0.029 },
];

const FALLBACK_TRIP = normalizeTrip({
  id: 'trip-demo-12985',
  trip_id: 'trip-demo-12985',
  title: '12985 → ZING-CDG-2345 (Chandigarh)',
  train: {
    train_no: '12985',
    train_name: 'Double Decker / Express',
    boarding_station: 'JP',
    interchange_station: 'NDLS',
    scheduled_arrival_iso: new Date(Date.now() + 90 * 60000).toISOString(),
    reported_delay_min: 105,
  },
  leg2: {
    leg2_type: 'bus',
    service_id: 'ZING-CDG-2345',
    destination_city: 'Chandigarh',
    departure_iso: new Date(Date.now() + 185 * 60000).toISOString(),
    fare_inr: 1160,
  },
  evaluation: {
    physical_state: 'BROKEN',
    action: 'RECOVER_NOW',
    miss_probability: 0.97,
    p50_buffer_min: -42,
    effective_delay_min: 135,
    transfer_required_min: 59,
    transfer_regime: 'ISBT Cab Transfer (59–83m)',
    headline: 'Connection BROKEN — book safe post-backup now',
    explanation: 'Reported arrival plus minimum transfer time misses your departing connection.',
  },
});

const appState = {
  trips: [FALLBACK_TRIP],
  selectedTripId: FALLBACK_TRIP.id,
  activeScenario: 'silent_fog_trap',
  showCalcDrawer: false,
  backups: [],
  backupsLoading: false,
  highlightedBackupId: null,
  otaCompareByCard: {},
  fareCompareCache: null,
  modal: null, // null | 'add_trip' | 'alert' | 'share'
  catalogTotal: 17816,
  allTrains: [],
  trainResults: [],
  trainRenderLimit: 80,
  selectedTrainStops: [],
  draftFileName: '',
  draftTrainQuery: '12417 Prayagraj SF Express',
  draftTrainNo: '12417',
  draftFrom: 'PRYJ',
  draftTo: 'NDLS',
  draftLeg2Type: 'bus',
  draftServiceId: 'VOLVO-2330',
  draftDestCity: 'Chandigarh',
  draftFare: '1160',
  toastTimer: null,
  sceneCtrl: null,
  arcTrainLoopId: 0,
  auth: api.getAuthState(),
  authScreen: api.getAuthState() ? 'done' : 'phone', // 'phone' | 'otp' | 'done'
  authPhone: api.getAuthState()?.phone || '',
  authOtpDigits: ['', '', '', '', '', ''],
  authDemoOtp: '',
  authErr: '',
  authBusy: false,
  otpCooldown: 0,
  otpTimerId: 0,
};

function esc(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function fmtTime(iso) {
  if (!iso) return '--:--';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso);
  return d.toLocaleTimeString('en-IN', {
    hour: 'numeric',
    minute: '2-digit',
    hour12: true,
  });
}

function getSelectedTrip() {
  return (
    appState.trips.find((t) => t.id === appState.selectedTripId) ||
    appState.trips[0] ||
    FALLBACK_TRIP
  );
}

function showToast(msg) {
  let el = document.getElementById('fog-toast');
  if (!el) {
    el = document.createElement('div');
    el.id = 'fog-toast';
    el.className = 'fog-toast';
    document.body.appendChild(el);
  }
  el.textContent = msg;
  el.style.display = 'block';
  clearTimeout(appState.toastTimer);
  appState.toastTimer = setTimeout(() => {
    el.style.display = 'none';
  }, 3400);
}

function buildFallbackOtaLinks(backup, trip) {
  const fromCode = encodeURIComponent(trip.train?.interchange_station || 'NDLS');
  const toDest = encodeURIComponent(trip.leg2?.destination_city || 'Chandigarh');
  const fare = Number(backup.fare_inr || 980);
  if (backup.ota_comparison?.providers?.length) {
    return backup.ota_comparison.providers.map((p) => ({
      name: p.provider,
      total: p.total_inr,
      url: p.booking_url || p.url || 'https://www.irctc.co.in/',
    }));
  }
  if (backup.type === 'bus') {
    return [
      { name: 'RedBus', total: fare, url: `https://www.redbus.in/bus-tickets/${fromCode.toLowerCase()}-to-${toDest.toLowerCase()}` },
      { name: 'AbhiBus', total: Math.max(350, fare - 30), url: `https://www.abhibus.com/` },
      { name: 'MakeMyTrip', total: fare + 25, url: `https://www.makemytrip.com/bus-tickets/` },
      { name: 'Goibibo', total: fare + 20, url: `https://www.goibibo.com/bus/` },
    ];
  }
  return [
    { name: 'IRCTC', total: fare, url: 'https://www.irctc.co.in/nget/train-search' },
    { name: 'EaseMyTrip', total: fare + 20, url: 'https://www.easemytrip.com/railways/' },
    { name: 'MakeMyTrip', total: fare + 35, url: 'https://www.makemytrip.com/railways/' },
    { name: 'Goibibo', total: fare + 35, url: 'https://www.goibibo.com/trains/' },
  ];
}

function badgeMetaForTrip(trip) {
  const ev = normalizeEvaluation(trip.evaluation, trip);
  const risk = String(ev.risk_level || 'TIGHT').toUpperCase();
  const state = String(ev.physical_state || '').toUpperCase();
  if (risk === 'MISSED' || state === 'BROKEN' || ev.buffer_minutes < 0) {
    return { cls: 'badge-rose', sidebarLabel: 'Missed — Rebook', heroLabel: `Connection Missed · ${ev.risk_pct}% miss risk`, broken: true };
  }
  if (risk === 'LOW' || state === 'SAFE') {
    return { cls: 'badge-green', sidebarLabel: 'Wait — Hold On', heroLabel: `Safe Buffer · ${ev.risk_pct}% miss risk`, broken: false };
  }
  if (risk === 'HIGH' || state === 'AT_RISK') {
    return { cls: 'badge-rose', sidebarLabel: 'High Risk', heroLabel: `At Risk · ${ev.risk_pct}% miss risk`, broken: false };
  }
  const fare = ev.refundable_inr || trip.leg2?.fare_inr || 1160;
  return { cls: 'badge-amber', sidebarLabel: `Save Rs.${fare}`, heroLabel: `Tight Connection · ${ev.risk_pct}% miss risk`, broken: false };
}

function buildHeroStrings(trip) {
  const ev = normalizeEvaluation(trip.evaluation, trip);
  const trainNo = trip.train?.train_no || '12301';
  const ic = trip.train?.interchange_station || 'NDLS';
  const l2Id = trip.leg2?.service_id || 'VOLVO-2330';
  const expStr = fmtTime(ev.expected_arrival_iso || trip.train?.scheduled_arrival_iso);
  const l2DepStr = fmtTime(trip.leg2?.departure_iso || trip.leg2?.scheduled_dep_iso);
  const transferMin = Math.max(15, Number(ev.transfer_required_min || 42));
  const transferMax = transferMin + 22;
  const safeAfterTime = fmtTime(
    new Date(
      (Date.parse(ev.expected_arrival_iso || Date.now()) || Date.now()) + transferMax * 60000
    ).toISOString()
  );

  const meta = badgeMetaForTrip(trip);
  let headline = ev.headline;
  if (!headline) {
    if (meta.broken) {
      headline = `Connection BROKEN — book safe post-${safeAfterTime} backup now`;
    } else if (meta.cls === 'badge-green') {
      headline = `Wait & hold ticket — ${ev.buffer_minutes}m cushion stays safe`;
    } else {
      headline = `Tight connection — watch ${trainNo} before ${fmtTime(ev.refund_cutoff_iso)} cutoff`;
    }
  }

  let subline = ev.explanation;
  if (!subline) {
    subline = meta.broken
      ? `Likely arrival (${expStr}) + min transfer (${transferMin}m) misses ${l2Id} (${l2DepStr}).`
      : `Arrival expected around ${expStr} at ${ic}. Next leg ${l2Id} departs at ${l2DepStr}.`;
  }

  return {
    ev,
    meta,
    headline,
    subline,
    expStr,
    l2DepStr,
    transferMin,
    transferMax,
    safeAfterTime,
  };
}

function updateSceneFromTrip(trip) {
  if (!appState.sceneCtrl) return;
  const ev = normalizeEvaluation(trip?.evaluation, trip || {});
  const sc = SCENARIOS.find((s) => s.id === appState.activeScenario);
  const meta = badgeMetaForTrip(trip || FALLBACK_TRIP);
  appState.sceneCtrl.setFogState({
    density: meta.broken ? 0.032 : sc?.fogDensity || 0.022,
    delayMin: ev.delay_minutes || 25,
    broken: meta.broken,
  });
}

async function loadBackupsForSelectedTrip() {
  const trip = getSelectedTrip();
  if (!trip?.id) return;
  appState.backupsLoading = true;
  render();
  try {
    const res = await api.getBackups(trip.id);
    const list = Array.isArray(res?.backups) ? res.backups : [];
    appState.backups = list;
  } catch {
    appState.backups = [
      {
        id: 'bk-train-fallback',
        type: 'train',
        operator: 'Indian Railways',
        service: `Morning Express (${trip.train?.interchange_station || 'NDLS'} → ${trip.leg2?.destination_city || 'Chandigarh'})`,
        departs: new Date(Date.now() + 260 * 60000).toISOString(),
        arrives: new Date(Date.now() + 510 * 60000).toISOString(),
        fare_inr: 770,
        seats: 12,
        tag: 'Safe After Delay',
      },
      {
        id: 'bk-bus-fallback',
        type: 'bus',
        operator: `State/Volvo Backup (${trip.train?.interchange_station || 'NDLS'} → ${trip.leg2?.destination_city || 'Chandigarh'})`,
        service: 'VOLVO-AC-SLEEPER',
        departs: new Date(Date.now() + 215 * 60000).toISOString(),
        arrives: new Date(Date.now() + 485 * 60000).toISOString(),
        fare_inr: 1260,
        seats: 6,
        tag: 'Direct Coach',
      },
    ];
  } finally {
    appState.backupsLoading = false;
    render();
  }
}

function startArcTrainAnimation(trip) {
  cancelAnimationFrame(appState.arcTrainLoopId);
  const ev = normalizeEvaluation(trip?.evaluation, trip || {});
  const meta = badgeMetaForTrip(trip || FALLBACK_TRIP);
  // Compute realistic arc progress fraction along Step 1 -> Step 2 -> Step 3
  const baseFrac = meta.broken ? 0.36 : meta.cls === 'badge-green' ? 0.72 : 0.52;
  const maxFrac = meta.broken ? 0.44 : 0.86;
  const speed = Math.max(0.08, 0.22 - (ev.delay_minutes || 0) * 0.0007);

  // Quadratic Bezier: P0(80, 112), P1(420, -10), P2(760, 112)
  const p0 = { x: 80, y: 112 };
  const p1 = { x: 420, y: -10 };
  const p2 = { x: 760, y: 112 };

  const tick = (now) => {
    const trainEl = document.getElementById('arc-moving-train');
    const progEl = document.getElementById('arc-progress-path');
    if (!trainEl) return;

    const wave = (Math.sin(now * 0.001 * speed * Math.PI) + 1) * 0.5;
    const t = baseFrac + (maxFrac - baseFrac) * wave;
    const omt = 1 - t;
    const x = omt * omt * p0.x + 2 * omt * t * p1.x + t * t * p2.x;
    const y = omt * omt * p0.y + 2 * omt * t * p1.y + t * t * p2.y;
    const dx = 2 * omt * (p1.x - p0.x) + 2 * t * (p2.x - p1.x);
    const dy = 2 * omt * (p1.y - p0.y) + 2 * t * (p2.y - p1.y);
    const angle = (Math.atan2(dy, dx) * 180) / Math.PI;

    trainEl.setAttribute('transform', `translate(${x.toFixed(1)}, ${y.toFixed(1)}) rotate(${angle.toFixed(1)})`);
    if (progEl) {
      const len = progEl.getTotalLength?.() || 720;
      progEl.style.strokeDasharray = `${(len * t).toFixed(1)} ${len}`;
    }

    appState.arcTrainLoopId = requestAnimationFrame(tick);
  };

  appState.arcTrainLoopId = requestAnimationFrame(tick);
}

function renderStopsFieldsHtml() {
  const stops = appState.selectedTrainStops || [];
  const firstCode = stops[0]?.station_code || appState.draftFrom || 'PRYJ';
  const lastCode = stops[stops.length - 1]?.station_code || appState.draftTo || 'NDLS';
  return `
    <div>
      <label class="field-label" for="boarding-input">From (Boarding Station)</label>
      ${
        stops.length >= 2
          ? `<select id="boarding-input" class="field-control">
              ${stops
                .map(
                  (s) =>
                    `<option value="${esc(s.station_code)}" ${s.station_code === (appState.draftFrom || firstCode) ? 'selected' : ''}>${esc(s.station_code)} — ${esc(s.station_name)}</option>`
                )
                .join('')}
            </select>`
          : `<input id="boarding-input" class="field-control" value="${esc(appState.draftFrom || firstCode)}" placeholder="e.g. PRYJ" />`
      }
    </div>
    <div>
      <label class="field-label" for="interchange-input">To (Interchange Hub)</label>
      ${
        stops.length >= 2
          ? `<select id="interchange-input" class="field-control">
              ${stops
                .map(
                  (s) =>
                    `<option value="${esc(s.station_code)}" ${s.station_code === (appState.draftTo || lastCode) ? 'selected' : ''}>${esc(s.station_code)} — ${esc(s.station_name)}</option>`
                )
                .join('')}
            </select>`
          : `<input id="interchange-input" class="field-control" value="${esc(appState.draftTo || lastCode)}" placeholder="e.g. NDLS" />`
      }
    </div>
  `;
}

function renderModal() {
  if (!appState.modal) return '';
  const trip = getSelectedTrip();

  if (appState.modal === 'add_trip') {
    const stops = appState.selectedTrainStops || [];
    return `
      <div class="modal-backdrop" id="modal-backdrop">
        <div class="modal-card" role="dialog" aria-modal="true">
          <div class="modal-head">
            <div>
              <h3>Check &amp; Track Any Train Connection</h3>
              <div style="display:flex; gap:8px; align-items:center; margin-top:6px; flex-wrap:wrap;">
                <span class="badge-pill badge-blue">${appState.catalogTotal.toLocaleString('en-IN')}+ Indian Railways Trains</span>
                <span class="badge-pill badge-green" id="stops-status-pill">${
                  stops.length >= 2
                    ? `Train ${esc(appState.draftTrainNo)} &bull; ${stops.length} halts loaded`
                    : `Ready for train ${esc(appState.draftTrainNo)}`
                }</span>
              </div>
            </div>
            <button type="button" class="btn-frosted" id="btn-close-modal">Close</button>
          </div>

          <label class="upload-dropzone" for="ticket-upload-input">
            <div class="upload-dropzone-left">
              <div class="upload-icon-tile" aria-hidden="true">
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                  <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>
                  <polyline points="17 8 12 3 7 8"/>
                  <line x1="12" y1="3" x2="12" y2="15"/>
                </svg>
              </div>
              <div style="min-width:0;">
                <div class="upload-dropzone-title">${
                  appState.draftFileName ? esc(appState.draftFileName) : 'Upload IRCTC or Bus Ticket Screenshot'
                }</div>
                <div class="upload-dropzone-sub" id="ocr-hint">Optional auto-fill for train number, route &amp; fare (PNG, JPG)</div>
              </div>
            </div>
            <span class="upload-browse-pill">Browse File</span>
            <input type="file" id="ticket-upload-input" accept="image/*" />
          </label>

          <form id="add-trip-form" style="display: flex; flex-direction: column; gap: 14px;">
            <div class="modal-section">
              <div class="modal-section-title">
                <span>1. Leg 1 &bull; Search Any Train in India</span>
                <span id="train-count-caption" style="color: var(--ink-soft); font-weight: 600; text-transform: none; letter-spacing: 0;">${
                  appState.allTrains.length
                    ? `${appState.allTrains.length.toLocaleString('en-IN')} trains indexed`
                    : 'Loading full directory...'
                }</span>
              </div>

              <div>
                <label class="field-label" for="train-search-input">Type train number or name (instant results)</label>
                <div class="search-input-wrap">
                  <svg class="search-input-icon" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    <circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/>
                  </svg>
                  <input
                    id="train-search-input"
                    class="field-control"
                    placeholder="Type e.g. 12417, 22436, 12951, Vande Bharat, Rajdhani..."
                    value="${esc(appState.draftTrainQuery ?? '')}"
                    autocomplete="off"
                  />
                </div>
                <div id="train-dropdown-wrap" class="train-dropdown"></div>
              </div>

              <div class="form-grid-2" id="stops-fields-wrap" style="margin-top: 12px;">
                ${renderStopsFieldsHtml()}
              </div>
            </div>

            <div class="modal-section">
              <div class="modal-section-title">
                <span>2. Leg 2 &bull; Connecting Train or Bus</span>
              </div>

              <div class="form-grid-2">
                <div>
                  <label class="field-label" for="leg2-type-input">Next Ride Mode</label>
                  <select id="leg2-type-input" class="field-control">
                    <option value="bus" ${appState.draftLeg2Type === 'bus' ? 'selected' : ''}>Overnight Bus / Volvo</option>
                    <option value="train" ${appState.draftLeg2Type === 'train' ? 'selected' : ''}>Connecting Train</option>
                  </select>
                </div>
                <div>
                  <label class="field-label" for="leg2-service-input">Leg 2 Train No or Bus Name</label>
                  <input id="leg2-service-input" class="field-control" value="${esc(appState.draftServiceId ?? 'VOLVO-2330')}" placeholder="e.g. 12015 or VOLVO-2330" />
                </div>
              </div>

              <div class="form-grid-2" style="margin-top: 10px;">
                <div>
                  <label class="field-label" for="dest-city-input">Final Destination City</label>
                  <input id="dest-city-input" class="field-control" value="${esc(appState.draftDestCity ?? 'Chandigarh')}" placeholder="e.g. Chandigarh, Jaipur" />
                </div>
                <div>
                  <label class="field-label" for="fare-input">Leg 2 Fare (Rs.)</label>
                  <input id="fare-input" type="number" class="field-control" value="${esc(appState.draftFare ?? '1160')}" />
                </div>
              </div>
            </div>

            <button type="submit" id="btn-submit-trip" class="btn-primary" style="width: 100%; padding: 13px; font-size: 14px;">
              Save &amp; Start Live Fog Watch
            </button>
          </form>
        </div>
      </div>
    `;
  }

  if (appState.modal === 'alert') {
    const ev = normalizeEvaluation(trip.evaluation, trip);
    const cutoffStr = fmtTime(ev.refund_cutoff_iso);
    return `
      <div class="modal-backdrop" id="modal-backdrop">
        <div class="modal-card" role="dialog" aria-modal="true">
          <div class="modal-head">
            <div>
              <h3>Send Alert to Email / SMS</h3>
              <p style="margin: 3px 0 0; font-size: 12.5px; color: var(--ink-muted);">
                Get notified before refund cutoff (${esc(cutoffStr)}) or before backup seats sell out.
              </p>
            </div>
            <button type="button" class="btn-frosted" id="btn-close-modal">Close</button>
          </div>

          <form id="email-sub-form" style="display: flex; flex-direction: column; gap: 10px; margin-bottom: 16px;">
            <div>
              <label class="field-label" for="alert-email-input">Email address for instant connection alerts</label>
              <div style="display: flex; gap: 8px;">
                <input id="alert-email-input" type="email" required class="field-control" placeholder="you@example.com" />
                <button type="submit" class="btn-primary">Subscribe</button>
              </div>
            </div>
          </form>

          <form id="sms-wakeup-form" style="display: flex; flex-direction: column; gap: 10px; padding-top: 14px; border-top: 1px solid #e2e8f0;">
            <div>
              <label class="field-label" for="alert-phone-input">10-digit mobile number for voice/SMS wake-up reminder</label>
              <div style="display: flex; gap: 8px;">
                <input id="alert-phone-input" type="tel" class="field-control" placeholder="9876543210" maxlength="10" />
                <button type="submit" class="btn-frosted">Send Test Reminder</button>
              </div>
            </div>
            <div id="alert-status-box" style="font-size: 12.5px; color: #1e40af; font-weight: 600;"></div>
          </form>
        </div>
      </div>
    `;
  }

  return '';
}

function ensureRootContainers() {
  const root = document.getElementById('app');
  if (!root) return {};
  let shellRoot = document.getElementById('app-shell-root');
  let modalRoot = document.getElementById('app-modal-root');
  if (!shellRoot || !modalRoot) {
    root.innerHTML = '<div id="app-shell-root"></div><div id="app-modal-root"></div>';
    shellRoot = document.getElementById('app-shell-root');
    modalRoot = document.getElementById('app-modal-root');
  }
  return { shellRoot, modalRoot };
}

function renderModalRoot() {
  const { modalRoot } = ensureRootContainers();
  if (!modalRoot) return;
  modalRoot.innerHTML = renderModal();
  bindModalEvents();
}

function startOtpCooldown() {
  clearInterval(appState.otpTimerId);
  appState.otpCooldown = 30;
  appState.otpTimerId = setInterval(() => {
    appState.otpCooldown = Math.max(0, appState.otpCooldown - 1);
    const btn = document.getElementById('btn-resend-otp');
    if (btn) {
      btn.disabled = appState.otpCooldown > 0;
      btn.textContent = appState.otpCooldown > 0 ? `Resend OTP in ${appState.otpCooldown}s` : 'Resend OTP';
    }
    if (appState.otpCooldown === 0) clearInterval(appState.otpTimerId);
  }, 1000);
}

async function reloadUserTrips() {
  try {
    const res = await api.listTrips();
    const list = Array.isArray(res) ? res : res?.trips || [];
    if (list.length > 0) {
      appState.trips = list.map(normalizeTrip);
      appState.selectedTripId = appState.trips[0].id;
    } else {
      const scRes = await api.createFromScenario('silent_fog_trap');
      if (scRes?.trip) {
        const seeded = normalizeTrip(scRes.trip);
        appState.trips = [seeded];
        appState.selectedTripId = seeded.id;
      }
    }
  } catch {
    // Keep existing/fallback trip cleanly
  }
  updateSceneFromTrip(getSelectedTrip());
  render();
  loadBackupsForSelectedTrip();
}

function renderAuthGate(shellRoot) {
  const isOtpStep = appState.authScreen === 'otp';
  const maskedPhone = appState.authPhone ? `+91 ••••• ${appState.authPhone.slice(-4)}` : '+91';

  shellRoot.innerHTML = `
    <div class="auth-gate-wrap">
      <section class="glass-panel auth-card">
        <div class="auth-header">
          <div class="fog-logo-box" aria-hidden="true">
            <svg class="logo-train-anim" width="24" height="24" viewBox="0 0 24 24" fill="none">
              <rect x="4" y="4" width="16" height="13" rx="4" fill="#2563eb" fill-opacity="0.16" stroke="#2563eb" stroke-width="1.8"/>
              <path d="M7 10h10M8.5 14h.01M15.5 14h.01M8 19l-2 2M16 19l2 2" stroke="#2563eb" stroke-width="1.8" stroke-linecap="round"/>
            </svg>
          </div>
          <div>
            <h1 class="fog-brand-title">Fog Mode</h1>
            <p class="fog-brand-sub">Winter Connection Guard</p>
          </div>
        </div>

        ${
          !isOtpStep
            ? `
              <h2 class="auth-title">Sign in with mobile</h2>
              <p class="auth-sub">Sync your journeys across devices and get timely refund cutoff &amp; backup seat alerts.</p>

              <form id="auth-phone-form">
                <div class="phone-input-group">
                  <span class="country-pill">+91</span>
                  <input
                    id="auth-phone-input"
                    class="phone-input-clean"
                    type="tel"
                    inputmode="numeric"
                    maxlength="10"
                    placeholder="98765 43210"
                    value="${esc(appState.authPhone)}"
                    autocomplete="tel"
                    required
                  />
                </div>

                ${appState.authErr ? `<div class="auth-err">${esc(appState.authErr)}</div>` : ''}

                <button type="submit" id="btn-send-otp" class="btn-primary" style="width: 100%; margin-top: 16px; padding: 12px;" ${appState.authBusy ? 'disabled' : ''}>
                  ${appState.authBusy ? 'Sending OTP...' : 'Send 6-Digit OTP'}
                </button>
              </form>

              <button type="button" id="btn-guest-skip" class="btn-frosted" style="width: 100%; margin-top: 10px;">
                Continue as Guest
              </button>
            `
            : `
              <div style="display:flex; justify-content:space-between; align-items:center; gap:8px;">
                <h2 class="auth-title">Enter OTP</h2>
                <button type="button" id="btn-change-phone" class="account-action-link">Change number</button>
              </div>
              <p class="auth-sub">Sent to <strong>${esc(maskedPhone)}</strong>. Valid for 10 minutes.</p>

              <form id="auth-otp-form">
                <div class="otp-digit-grid" id="otp-digit-grid">
                  ${appState.authOtpDigits
                    .map(
                      (d, i) => `
                      <input
                        class="otp-box"
                        type="text"
                        inputmode="numeric"
                        maxlength="1"
                        data-otp-idx="${i}"
                        value="${esc(d)}"
                        aria-label="OTP digit ${i + 1}"
                      />
                    `
                    )
                    .join('')}
                </div>

                ${
                  appState.authDemoOtp
                    ? `<button type="button" id="btn-fill-demo-otp" class="otp-demo-pill">OTP Code: ${esc(appState.authDemoOtp)} (tap to auto-fill)</button>`
                    : ''
                }

                ${appState.authErr ? `<div class="auth-err">${esc(appState.authErr)}</div>` : ''}

                <button type="submit" id="btn-verify-otp" class="btn-primary" style="width: 100%; margin-top: 16px; padding: 12px;" ${appState.authBusy ? 'disabled' : ''}>
                  ${appState.authBusy ? 'Verifying...' : 'Verify & Open Trips'}
                </button>
              </form>

              <div style="display:flex; justify-content:space-between; align-items:center; margin-top: 12px;">
                <button type="button" id="btn-resend-otp" class="account-action-link" ${appState.otpCooldown > 0 ? 'disabled' : ''}>
                  ${appState.otpCooldown > 0 ? `Resend OTP in ${appState.otpCooldown}s` : 'Resend OTP'}
                </button>
                <button type="button" id="btn-guest-skip" class="account-action-link" style="color: var(--ink-muted);">
                  Skip as Guest
                </button>
              </div>
            `
        }
      </section>
    </div>
  `;

  bindAuthEvents();
}

function bindAuthEvents() {
  const sendCode = async (digits) => {
    appState.authBusy = true;
    appState.authErr = '';
    render();
    try {
      const res = await api.sendOtp(digits);
      appState.authPhone = res?.phone || digits;
      appState.authDemoOtp = res?.otp ? String(res.otp) : '';
      appState.authOtpDigits = ['', '', '', '', '', ''];
      appState.authScreen = 'otp';
      startOtpCooldown();
      showToast(`OTP sent to +91 ${appState.authPhone}`);
    } catch (err) {
      appState.authErr = err?.message || 'Could not send OTP. Please check your mobile number.';
    } finally {
      appState.authBusy = false;
      render();
      document.querySelector('[data-otp-idx="0"]')?.focus();
    }
  };

  document.getElementById('auth-phone-form')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const raw = document.getElementById('auth-phone-input')?.value || '';
    const digits = raw.replace(/\D/g, '').slice(-10);
    appState.authPhone = digits;
    if (digits.length !== 10) {
      appState.authErr = 'Please enter a valid 10-digit Indian mobile number.';
      render();
      return;
    }
    await sendCode(digits);
  });

  document.getElementById('btn-guest-skip')?.addEventListener('click', () => {
    clearInterval(appState.otpTimerId);
    appState.authErr = '';
    appState.authScreen = 'done';
    render();
  });

  document.getElementById('btn-change-phone')?.addEventListener('click', () => {
    clearInterval(appState.otpTimerId);
    appState.authErr = '';
    appState.authScreen = 'phone';
    render();
  });

  document.getElementById('btn-resend-otp')?.addEventListener('click', async () => {
    if (appState.otpCooldown > 0 || !appState.authPhone) return;
    await sendCode(appState.authPhone);
  });

  document.getElementById('btn-fill-demo-otp')?.addEventListener('click', () => {
    const code = String(appState.authDemoOtp || '').replace(/\D/g, '').slice(0, 6);
    if (code.length === 6) {
      appState.authOtpDigits = code.split('');
      document.querySelectorAll('.otp-box').forEach((inp, idx) => {
        inp.value = appState.authOtpDigits[idx] || '';
      });
    }
  });

  const boxes = Array.from(document.querySelectorAll('.otp-box'));
  boxes.forEach((box, idx) => {
    box.addEventListener('input', (e) => {
      const val = e.target.value.replace(/\D/g, '');
      if (val.length > 1) {
        const chars = val.slice(0, 6).split('');
        chars.forEach((ch, cIdx) => {
          appState.authOtpDigits[cIdx] = ch;
          if (boxes[cIdx]) boxes[cIdx].value = ch;
        });
        boxes[Math.min(5, chars.length - 1)]?.focus();
        return;
      }
      appState.authOtpDigits[idx] = val;
      box.value = val;
      if (val && boxes[idx + 1]) boxes[idx + 1].focus();
    });

    box.addEventListener('keydown', (e) => {
      if (e.key === 'Backspace' && !box.value && boxes[idx - 1]) {
        boxes[idx - 1].focus();
      }
    });

    box.addEventListener('paste', (e) => {
      const pasted = (e.clipboardData?.getData('text') || '').replace(/\D/g, '').slice(0, 6);
      if (pasted) {
        e.preventDefault();
        pasted.split('').forEach((ch, cIdx) => {
          appState.authOtpDigits[cIdx] = ch;
          if (boxes[cIdx]) boxes[cIdx].value = ch;
        });
        boxes[Math.min(5, pasted.length - 1)]?.focus();
      }
    });
  });

  document.getElementById('auth-otp-form')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const code = appState.authOtpDigits.join('');
    if (code.length !== 6) {
      appState.authErr = 'Please enter all 6 digits of your OTP.';
      render();
      return;
    }
    appState.authBusy = true;
    appState.authErr = '';
    render();
    try {
      const res = await api.verifyOtp(appState.authPhone, code);
      clearInterval(appState.otpTimerId);
      const authObj = {
        phone: res.phone || appState.authPhone,
        masked_phone: res.masked_phone || `+91 ••••• ${appState.authPhone.slice(-4)}`,
        session_id: res.session_id,
      };
      api.setAuthState(authObj);
      appState.auth = authObj;
      appState.authScreen = 'done';
      showToast(`Signed in as ${authObj.masked_phone}`);
      await reloadUserTrips();
    } catch (err) {
      appState.authErr = err?.message || 'Verification failed. Please check the OTP code.';
      appState.authBusy = false;
      render();
    } finally {
      appState.authBusy = false;
    }
  });
}

function render() {
  const { shellRoot } = ensureRootContainers();
  if (!shellRoot) return;

  if (appState.authScreen !== 'done') {
    renderAuthGate(shellRoot);
    return;
  }

  const trip = getSelectedTrip();
  const s = buildHeroStrings(trip);
  const fogDensityLabel = s.meta.broken
    ? 'Fog Density: High (Vis < 150m)'
    : s.meta.cls === 'badge-green'
      ? 'Fog Density: Light (Vis ~650m)'
      : 'Fog Density: Moderate (Vis < 350m)';

  shellRoot.innerHTML = `
    <div class="fog-shell">
      <header class="glass-panel fog-topbar">
        <div class="fog-brand">
          <div class="fog-logo-box" aria-hidden="true">
            <svg class="logo-train-anim" width="24" height="24" viewBox="0 0 24 24" fill="none">
              <rect x="4" y="4" width="16" height="13" rx="4" fill="#2563eb" fill-opacity="0.16" stroke="#2563eb" stroke-width="1.8"/>
              <path d="M7 10h10M8.5 14h.01M15.5 14h.01M8 19l-2 2M16 19l2 2" stroke="#2563eb" stroke-width="1.8" stroke-linecap="round"/>
            </svg>
          </div>
          <div>
            <h1 class="fog-brand-title">Fog Mode</h1>
            <p class="fog-brand-sub">Winter Connection Guard</p>
          </div>
        </div>

        <div class="fog-density-pill">
          <span>&#8779;</span>
          <span>${esc(fogDensityLabel)}</span>
        </div>

        <div class="fog-scenario-tabs" role="tablist" aria-label="Winter Fog Scenarios">
          ${SCENARIOS.map(
            (sc) => `
              <button
                type="button"
                class="fog-tab-btn ${appState.activeScenario === sc.id ? 'active' : ''}"
                data-scenario="${esc(sc.id)}"
              >${esc(sc.label)}</button>
            `
          ).join('')}
        </div>

        <div class="fog-top-actions">
          <button type="button" class="btn-frosted" id="btn-open-add-trip">
            <span>+</span>
            <span>Check My Trip</span>
          </button>
          ${
            appState.auth
              ? `
                <div class="account-pill">
                  <span>${esc(appState.auth.masked_phone || `+91 ••••• ${String(appState.auth.phone || '').slice(-4)}`)}</span>
                  <button type="button" class="account-action-link" id="btn-signout-auth">Sign out</button>
                </div>
              `
              : `<button type="button" class="btn-frosted" id="btn-open-login">Sign In</button>`
          }
        </div>
      </header>

      <div class="fog-grid">
        <aside class="glass-panel trips-sidebar">
          <div class="sidebar-head">
            <div>
              <h2>My Trips</h2>
              <p>Live connection watch</p>
            </div>
            <span class="active-count-pill">${appState.trips.length} Active</span>
          </div>

          <div class="trips-list">
            ${appState.trips
              .map((tr) => {
                const badge = badgeMetaForTrip(tr);
                const selected = tr.id === trip.id;
                const ic = tr.train?.interchange_station || 'NDLS';
                const dest = tr.leg2?.destination_city || 'Dest';
                return `
                  <div
                    role="button"
                    tabindex="0"
                    class="trip-item ${selected ? 'selected' : ''}"
                    data-select-trip="${esc(tr.id)}"
                  >
                    <div class="trip-item-top">
                      <span class="trip-route-mini">
                        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="#3b5bdb" stroke-width="2">
                          <rect x="4" y="4" width="16" height="13" rx="3"/>
                          <path d="M8 19l-2 2M16 19l2 2"/>
                        </svg>
                        <span>${esc(ic)} &rarr; ${esc(dest)}</span>
                      </span>
                      <span class="badge-pill ${badge.cls}">${esc(badge.sidebarLabel)}</span>
                    </div>
                    <p class="trip-title-mini">${esc(tr.title)}</p>
                    ${
                      appState.trips.length > 1
                        ? `<button type="button" class="trip-delete-btn" data-delete-trip="${esc(tr.id)}" title="Remove trip">&times;</button>`
                        : ''
                    }
                  </div>
                `;
              })
              .join('')}
          </div>
        </aside>

        <main class="main-col">
          <section class="glass-panel hero-card">
            <div class="hero-top-row">
              <span class="badge-pill ${s.meta.cls}">
                <span>${s.meta.broken ? '&#9888;' : '&#9679;'}</span>
                <span>${esc(s.meta.heroLabel)}</span>
              </span>
              <span class="badge-pill badge-blue">
                Train ${esc(trip.train?.train_no || '12301')} &bull; Delay ${s.ev.delay_minutes}m
              </span>
            </div>

            <h2 class="hero-headline">${esc(s.headline)}</h2>
            <p class="hero-sub">${esc(s.subline)}</p>

            <div class="arc-stage">
              <svg class="arc-svg" viewBox="0 0 840 150" aria-label="Journey connection timeline">
                <defs>
                  <linearGradient id="arcGrad" x1="0%" y1="0%" x2="100%" y2="0%">
                    <stop offset="0%" stop-color="#60a5fa" />
                    <stop offset="50%" stop-color="#4f46e5" />
                    <stop offset="100%" stop-color="#94a3b8" />
                  </linearGradient>
                  <filter id="softGlow" x="-30%" y="-30%" width="160%" height="160%">
                    <feGaussianBlur stdDeviation="4" result="blur" />
                    <feMerge>
                      <feMergeNode in="blur" />
                      <feMergeNode in="SourceGraphic" />
                    </feMerge>
                  </filter>
                </defs>

                <!-- Background smooth arc -->
                <path
                  d="M 80 112 Q 420 -10 760 112"
                  fill="none"
                  stroke="rgba(148, 163, 184, 0.36)"
                  stroke-width="3.5"
                  stroke-linecap="round"
                />

                <!-- Dotted snow rail track ticks -->
                <path
                  d="M 80 112 Q 420 -10 760 112"
                  fill="none"
                  stroke="rgba(255, 255, 255, 0.8)"
                  stroke-width="2"
                  stroke-dasharray="3 9"
                  stroke-linecap="round"
                />

                <!-- Animated progress beam -->
                <path
                  id="arc-progress-path"
                  d="M 80 112 Q 420 -10 760 112"
                  fill="none"
                  stroke="url(#arcGrad)"
                  stroke-width="4"
                  stroke-linecap="round"
                  filter="url(#softGlow)"
                />

                <!-- Step 1 node -->
                <circle class="arc-pulse-dot" cx="80" cy="112" r="10" fill="#60a5fa" />
                <circle cx="80" cy="112" r="5.5" fill="#ffffff" stroke="#3b82f6" stroke-width="2.5" />

                <!-- Step 2 apex node -->
                <circle cx="420" cy="51" r="6" fill="#ffffff" stroke="#6366f1" stroke-width="2" />

                <!-- Step 3 destination node -->
                <circle cx="760" cy="112" r="5.5" fill="#ffffff" stroke="#64748b" stroke-width="2" />

                <!-- Animated gliding Express Train icon -->
                <g id="arc-moving-train" transform="translate(260, 56)">
                  <ellipse cx="0" cy="6" rx="18" ry="5" fill="rgba(59,91,219,0.22)" />
                  <circle cx="19" cy="0" r="9" fill="rgba(254, 240, 138, 0.55)" />
                  <rect x="-15" y="-8" width="28" height="14" rx="5" fill="#ffffff" stroke="#3b5bdb" stroke-width="2" />
                  <path d="M 10 -7 L 19 -1 L 10 5 Z" fill="#4f46e5" />
                  <rect x="-11" y="-4" width="6" height="4" rx="1" fill="#60a5fa" />
                  <rect x="-2" y="-4" width="6" height="4" rx="1" fill="#60a5fa" />
                  <rect x="6" y="-4" width="4" height="4" rx="1" fill="#fef08a" />
                </g>
              </svg>

              <div class="arc-labels">
                <div>
                  <div class="arc-step-kicker">Step 1</div>
                  <div class="arc-step-title">Train ${esc(trip.train?.train_no || '12301')} reaches ${esc(trip.train?.interchange_station || 'NDLS')}</div>
                  <div class="arc-step-sub">Likely ${esc(s.expStr)}</div>
                </div>
                <div>
                  <div class="arc-step-kicker">Step 2</div>
                  <div class="arc-step-title">${s.transferMin}–${s.transferMax} mins transfer</div>
                  <div class="arc-step-sub">${esc(s.ev.transfer_regime || 'Platform & station walk')}</div>
                </div>
                <div>
                  <div class="arc-step-kicker">Step 3</div>
                  <div class="arc-step-title">${esc(trip.leg2?.service_id || 'VOLVO-2330')} leaves ${esc(s.l2DepStr)}</div>
                  <div class="arc-step-sub">To ${esc(trip.leg2?.destination_city || 'Chandigarh')}</div>
                </div>
              </div>
            </div>

            <div class="hero-actions">
              <button type="button" class="btn-primary" id="btn-lock-backup">
                <span>&#128274;</span>
                <span>Lock ${esc(s.safeAfterTime)} Backup</span>
              </button>
              <button type="button" class="btn-frosted" id="btn-open-alerts">
                Send Alert to Email / SMS
              </button>
              <button type="button" class="btn-frosted" id="btn-toggle-calc">
                <span>See How We Calculated This</span>
                <span>${appState.showCalcDrawer ? '&#9652;' : '&#9662;'}</span>
              </button>
            </div>

            ${
              appState.showCalcDrawer
                ? `
                  <div class="calc-drawer">
                    <div class="calc-metrics-grid">
                      <div class="calc-metric-box">
                        <div class="calc-metric-label">Reported vs Fog Delay</div>
                        <div class="calc-metric-val">${s.ev.delay_minutes}m delay</div>
                      </div>
                      <div class="calc-metric-box">
                        <div class="calc-metric-label">Connection Buffer</div>
                        <div class="calc-metric-val">${s.ev.buffer_minutes < 0 ? `Missed by ${Math.abs(s.ev.buffer_minutes)}m` : `${s.ev.buffer_minutes}m left`}</div>
                      </div>
                      <div class="calc-metric-box">
                        <div class="calc-metric-label">Refund Cutoff Deadline</div>
                        <div class="calc-metric-val">${esc(fmtTime(s.ev.refund_cutoff_iso))}</div>
                      </div>
                      <div class="calc-metric-box">
                        <div class="calc-metric-label">Refundable Fare</div>
                        <div class="calc-metric-val">Rs.${Number(s.ev.refundable_inr || 1160).toLocaleString('en-IN')}</div>
                      </div>
                    </div>

                    <div class="sim-controls-row">
                      <span style="font-size: 12px; font-weight: 700; color: var(--ink-muted);">Test Live Delay:</span>
                      <button type="button" class="sim-chip-btn" data-eval-delay="${Math.max(15, s.ev.delay_minutes + 30)}">+30m Fog</button>
                      <button type="button" class="sim-chip-btn" data-eval-delay="${Math.max(30, s.ev.delay_minutes + 60)}">+60m Fog</button>
                      <button type="button" class="sim-chip-btn" data-eval-delay="${Math.max(5, s.ev.delay_minutes - 45)}">Train Recovers</button>
                      <button type="button" class="sim-chip-btn" id="btn-sync-live">Sync Live Feed</button>
                      <button type="button" class="sim-chip-btn" id="btn-share-family">Copy 24h Family Link</button>
                    </div>
                  </div>
                `
                : ''
            }
          </section>

          <section class="backups-section" id="backups-section">
            <div class="backups-head">
              <h3>Safe Backup Rides (After You Arrive)</h3>
              <span class="backups-caption">Only showing options departing after ${esc(s.safeAfterTime)} + transfer</span>
            </div>

            <div class="backups-grid">
              ${
                appState.backupsLoading
                  ? `<div class="glass-panel backup-card"><p class="backup-meta">Finding safe connecting trains &amp; coaches after your arrival...</p></div>`
                  : appState.backups.length === 0
                    ? `<div class="glass-panel backup-card"><p class="backup-meta">No post-arrival backup options needed right now.</p></div>`
                    : appState.backups
                        .slice(0, 4)
                        .map((b, idx) => {
                          const bkKey = String(b.id || idx);
                          const isExpanded = Boolean(appState.otaCompareByCard[bkKey]);
                          const otaLinks = buildFallbackOtaLinks(b, trip);
                          const isHighlighted = appState.highlightedBackupId === bkKey;
                          return `
                            <article class="glass-panel backup-card ${isHighlighted ? 'highlighted' : ''}">
                              <div>
                                <div class="backup-top">
                                  <h4 class="backup-name">${esc(b.service || b.operator)}</h4>
                                  <span class="backup-fare">Rs.${Number(b.fare_inr || 980).toLocaleString('en-IN')}</span>
                                </div>
                                <div class="backup-meta" style="margin-top: 6px;">
                                  Leaves <strong>${esc(fmtTime(b.departs))}</strong> &bull; ${Number(b.seats || 6)} seats left
                                </div>
                                ${b.transfer_note ? `<div class="backup-meta" style="margin-top: 3px;">${esc(b.transfer_note)}</div>` : ''}
                              </div>

                              <div>
                                <div class="backup-footer">
                                  <span class="badge-pill badge-green">${esc(b.tag || 'Safe Backup')}</span>
                                  <button type="button" class="btn-frosted" data-toggle-ota="${esc(bkKey)}" style="padding: 6px 12px; font-size: 12px;">
                                    ${isExpanded ? 'Hide Booking Sites' : 'Compare & Book'}
                                  </button>
                                </div>

                                ${
                                  isExpanded
                                    ? `
                                      <div class="ota-links-bar">
                                        ${otaLinks
                                          .map(
                                            (p) => `
                                              <a class="ota-pill" href="${esc(p.url)}" target="_blank" rel="noopener noreferrer">
                                                <span>${esc(p.name)}</span>
                                                <span>Rs.${Number(p.total || b.fare_inr || 980)}</span>
                                                <span>&nearr;</span>
                                              </a>
                                            `
                                          )
                                          .join('')}
                                      </div>
                                    `
                                    : ''
                                }
                              </div>
                            </article>
                          `;
                        })
                        .join('')
              }
            </div>
          </section>
        </main>
      </div>
    </div>
  `;

  bindShellEvents();
  startArcTrainAnimation(trip);
}

function computeFilteredTrains(query) {
  const source = appState.allTrains.length
    ? appState.allTrains
    : (appState.trainResults || []).map((t) => [
        String(t.number || ''),
        String(t.name || ''),
        String(t.from_code || ''),
        String(t.to_code || ''),
      ]);

  const raw = String(query || '').trim();
  if (!raw) return source;
  const q = raw.toLowerCase();
  const tokens = q.split(/\s+/).filter(Boolean);

  const exact = [];
  const numPrefix = [];
  const others = [];

  for (let i = 0; i < source.length; i++) {
    const row = source[i];
    const num = String(row[0] || '').toLowerCase();
    const nm = String(row[1] || '').toLowerCase();
    const fc = String(row[2] || '').toLowerCase();
    const tc = String(row[3] || '').toLowerCase();

    if (num === q) {
      exact.push(row);
    } else if (num.startsWith(q)) {
      numPrefix.push(row);
    } else {
      const hay = `${num} ${nm} ${fc} ${tc}`;
      if (hay.includes(q) || (tokens.length > 1 && tokens.every((tok) => hay.includes(tok)))) {
        others.push(row);
      }
    }
  }
  return [...exact, ...numPrefix, ...others];
}

function renderTrainDropdownItems() {
  const wrap = document.getElementById('train-dropdown-wrap');
  if (!wrap) return;
  const query = document.getElementById('train-search-input')?.value ?? appState.draftTrainQuery ?? '';
  const allMatches = computeFilteredTrains(query);
  const limit = appState.trainRenderLimit || 80;
  const visible = allMatches.slice(0, limit);
  const hasMore = allMatches.length > visible.length;

  wrap.style.display = 'block';
  wrap.innerHTML =
    `<div class="train-dropdown-head">
      <span>Showing ${visible.length.toLocaleString('en-IN')} of ${allMatches.length.toLocaleString('en-IN')} trains${query ? ` matching "${esc(query)}"` : ' (all catalog trains)'}</span>
      <span style="color:#2563eb;">Scroll for more</span>
    </div>` +
    (visible.length === 0
      ? `<div style="padding: 12px; font-size: 12.5px; color: #475569;">No exact catalog match for "${esc(query)}" — you can still enter custom train number &amp; stations below.</div>`
      : visible
          .map(
            (row) => `
          <button type="button" class="train-option-btn ${row[0] === appState.draftTrainNo ? 'selected' : ''}" data-pick-train="${esc(row[0])}">
            <span style="font-size: 13px; font-weight: 700; color: #0f172a; display:flex; align-items:center;">
              <span class="train-num-chip">${esc(row[0])}</span>
              <span>${esc(row[1])}</span>
            </span>
            <span style="font-size: 11.5px; color: #475569; white-space:nowrap;">${esc(row[2] || 'ORIG')} &rarr; ${esc(row[3] || 'DEST')}</span>
          </button>
        `
          )
          .join('')) +
    (hasMore
      ? `<button type="button" id="btn-load-more-trains" style="width:100%; padding:10px; border:none; background:#f8fafc; color:#2563eb; font-weight:700; font-size:12.5px; cursor:pointer;">Load next 150 trains (${(allMatches.length - visible.length).toLocaleString('en-IN')} remaining)</button>`
      : '');

  wrap.onscroll = () => {
    if (hasMore && wrap.scrollTop + wrap.clientHeight >= wrap.scrollHeight - 40) {
      appState.trainRenderLimit = (appState.trainRenderLimit || 80) + 150;
      renderTrainDropdownItems();
    }
  };

  document.getElementById('btn-load-more-trains')?.addEventListener('click', () => {
    appState.trainRenderLimit = (appState.trainRenderLimit || 80) + 150;
    renderTrainDropdownItems();
  });

  wrap.querySelectorAll('[data-pick-train]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const num = btn.getAttribute('data-pick-train');
      const found = allMatches.find((r) => String(r[0]) === String(num));
      appState.draftTrainNo = num;
      appState.draftTrainQuery = found ? `${found[0]} ${found[1]}` : num;
      if (found?.[2]) appState.draftFrom = found[2];
      if (found?.[3]) appState.draftTo = found[3];
      const inp = document.getElementById('train-search-input');
      if (inp) inp.value = appState.draftTrainQuery;
      renderTrainDropdownItems();
      await fetchStopsForDraftTrain(num);
    });
  });
}

let trainSearchDebounce = 0;

async function fetchStopsForDraftTrain(trainNo) {
  const clean = String(trainNo || '').trim();
  if (!/^\d{4,5}$/.test(clean)) return;
  try {
    const res = await api.getTrainStops(clean);
    const list = res?.stops || [];
    if (list.length >= 2) {
      appState.selectedTrainStops = list;
      appState.draftFrom = list[0].station_code;
      appState.draftTo = list[list.length - 1].station_code;
    } else {
      appState.selectedTrainStops = [];
    }
  } catch {
    appState.selectedTrainStops = [];
  }
  const stopsWrap = document.getElementById('stops-fields-wrap');
  if (stopsWrap) stopsWrap.innerHTML = renderStopsFieldsHtml();
  const pill = document.getElementById('stops-status-pill');
  if (pill) {
    pill.textContent =
      appState.selectedTrainStops.length >= 2
        ? `Train ${clean} • ${appState.selectedTrainStops.length} halts loaded`
        : `Custom / Express ${clean}`;
  }
}

function bindShellEvents() {
  // Preset scenario pills
  document.querySelectorAll('[data-scenario]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const scId = btn.getAttribute('data-scenario');
      const scObj = SCENARIOS.find((s) => s.id === scId);
      appState.activeScenario = scId;
      btn.disabled = true;
      showToast(`Loading ${scObj?.label || 'scenario'}...`);
      try {
        const res = await api.createFromScenario(scId);
        const created = normalizeTrip(res.trip || res);
        appState.trips = [created, ...appState.trips.filter((t) => t.id !== created.id)];
        appState.selectedTripId = created.id;
        updateSceneFromTrip(created);
        render();
        loadBackupsForSelectedTrip();
      } catch (err) {
        showToast(err?.message ? `Scenario error: ${err.message}` : 'Could not load scenario from server.');
      } finally {
        btn.disabled = false;
      }
    });
  });

  // Trip list selection & deletion
  document.querySelectorAll('[data-select-trip]').forEach((card) => {
    card.addEventListener('click', (e) => {
      if (e.target.closest('[data-delete-trip]')) return;
      const id = card.getAttribute('data-select-trip');
      appState.selectedTripId = id;
      const chosen = getSelectedTrip();
      updateSceneFromTrip(chosen);
      render();
      loadBackupsForSelectedTrip();
    });
  });

  document.querySelectorAll('[data-delete-trip]').forEach((btn) => {
    btn.addEventListener('click', async (e) => {
      e.stopPropagation();
      const id = btn.getAttribute('data-delete-trip');
      appState.trips = appState.trips.filter((t) => t.id !== id);
      if (appState.selectedTripId === id && appState.trips.length > 0) {
        appState.selectedTripId = appState.trips[0].id;
      }
      render();
      try {
        await api.deleteTrip(id);
      } catch {
        // Ignore local/fallback removal
      }
    });
  });

  // Hero actions
  document.getElementById('btn-lock-backup')?.addEventListener('click', () => {
    const first = appState.backups[0];
    if (first) {
      const k = String(first.id || '0');
      appState.highlightedBackupId = k;
      appState.otaCompareByCard[k] = true;
      render();
    }
    document.getElementById('backups-section')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  });

  document.getElementById('btn-open-alerts')?.addEventListener('click', () => {
    appState.modal = 'alert';
    renderModalRoot();
  });

  document.getElementById('btn-toggle-calc')?.addEventListener('click', () => {
    appState.showCalcDrawer = !appState.showCalcDrawer;
    render();
  });

  // Live simulation chips inside drawer
  document.querySelectorAll('[data-eval-delay]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const delay = Number(btn.getAttribute('data-eval-delay') || 45);
      const trip = getSelectedTrip();
      try {
        const res = await api.evaluateTrip(trip.id, delay);
        const updated = res?.trip ? normalizeTrip(res.trip) : { ...trip, evaluation: normalizeEvaluation(res.evaluation, trip) };
        appState.trips = appState.trips.map((t) => (t.id === trip.id ? updated : t));
        updateSceneFromTrip(updated);
        render();
        loadBackupsForSelectedTrip();
      } catch {
        showToast('Updated delay simulation locally.');
      }
    });
  });

  document.getElementById('btn-sync-live')?.addEventListener('click', async () => {
    const trip = getSelectedTrip();
    try {
      const res = await api.syncTripNow(trip.id);
      if (res?.trip) {
        const updated = normalizeTrip(res.trip);
        appState.trips = appState.trips.map((t) => (t.id === trip.id ? updated : t));
        updateSceneFromTrip(updated);
        render();
        showToast('Synced live train schedule.');
      }
    } catch {
      showToast('Live sync not available right now.');
    }
  });

  document.getElementById('btn-share-family')?.addEventListener('click', async () => {
    const trip = getSelectedTrip();
    try {
      const res = await api.createShareLink(trip.id);
      const url = res?.share_url || `${window.location.origin}/s/${res?.token || 'demo'}`;
      await navigator.clipboard?.writeText?.(url);
      showToast('24-hour family link copied!');
    } catch {
      showToast('Could not generate share link.');
    }
  });

  // Backup card OTA comparison toggles
  document.querySelectorAll('[data-toggle-ota]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const key = btn.getAttribute('data-toggle-ota');
      appState.otaCompareByCard[key] = !appState.otaCompareByCard[key];
      render();
    });
  });

  // Open + Check My Trip modal
  document.getElementById('btn-open-login')?.addEventListener('click', () => {
    appState.authErr = '';
    appState.authScreen = 'phone';
    render();
  });

  document.getElementById('btn-signout-auth')?.addEventListener('click', async () => {
    api.clearAuthState();
    appState.auth = null;
    appState.authOtpDigits = ['', '', '', '', '', ''];
    appState.authDemoOtp = '';
    appState.authErr = '';
    appState.authScreen = 'phone';
    showToast('Signed out.');
    render();
  });

  document.getElementById('btn-open-add-trip')?.addEventListener('click', async () => {
    appState.modal = 'add_trip';
    appState.trainRenderLimit = 80;
    if (!appState.draftTrainNo) appState.draftTrainNo = '12417';
    renderModalRoot();
    try {
      if (!appState.allTrains.length) {
        const idxRes = await api.getAllTrainsIndex();
        if (Array.isArray(idxRes?.trains)) {
          appState.allTrains = idxRes.trains;
          appState.catalogTotal = Number(idxRes.count || idxRes.trains.length);
          const cap = document.getElementById('train-count-caption');
          if (cap) cap.textContent = `${appState.catalogTotal.toLocaleString('en-IN')} trains loaded`;
          renderTrainDropdownItems();
        }
      }
      await fetchStopsForDraftTrain(appState.draftTrainNo);
    } catch (err) {
      // Fallback to searchTrains if full index fetch failed
      try {
        const catRes = await api.searchTrains('', 400);
        if (Array.isArray(catRes?.trains)) {
          appState.trainResults = catRes.trains;
          const cap = document.getElementById('train-count-caption');
          if (cap) cap.textContent = `${catRes.trains.length} trains ready`;
        }
        renderTrainDropdownItems();
      } catch {
        const cap = document.getElementById('train-count-caption');
        if (cap) cap.textContent = err?.message || 'Unable to load server directory';
      }
    }
  });
}

function bindModalEvents() {
  if (!appState.modal) return;

  // Modal close handlers
  document.getElementById('btn-close-modal')?.addEventListener('click', () => {
    appState.modal = null;
    renderModalRoot();
  });
  document.getElementById('modal-backdrop')?.addEventListener('click', (e) => {
    if (e.target.id === 'modal-backdrop') {
      appState.modal = null;
      renderModalRoot();
    }
  });

  // Instant train search input inside Check My Trip modal (never blows focus!)
  const trainInput = document.getElementById('train-search-input');
  if (trainInput) {
    renderTrainDropdownItems();
    trainInput.addEventListener('input', (e) => {
      const val = e.target.value;
      appState.draftTrainQuery = val;
      appState.trainRenderLimit = 80;
      // Show matching options instantly (0ms) from indexed 17.8k trains
      renderTrainDropdownItems();

      const m = val.match(/\b(\d{4,5})\b/);
      if (m) {
        appState.draftTrainNo = m[1];
        clearTimeout(trainSearchDebounce);
        trainSearchDebounce = setTimeout(() => {
          fetchStopsForDraftTrain(m[1]);
        }, 180);
      } else if (!appState.allTrains.length) {
        clearTimeout(trainSearchDebounce);
        trainSearchDebounce = setTimeout(async () => {
          try {
            const res = await api.searchTrains(val.trim(), 200);
            if (Array.isArray(res?.trains)) appState.trainResults = res.trains;
            renderTrainDropdownItems();
          } catch {
            // Ignore search errors
          }
        }, 180);
      }
    });
  }

  // OCR ticket screenshot input inside modal
  document.getElementById('ticket-upload-input')?.addEventListener('change', async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    appState.draftFileName = file.name;
    const hint = document.getElementById('ocr-hint');
    if (hint) hint.textContent = 'Reading ticket file...';
    try {
      const res = await api.parseTicket(file);
      const parsed = res?.parsed || {};
      const tr = parsed.train || {};
      const l2 = parsed.leg2 || {};
      if (tr.train_no) {
        appState.draftTrainNo = tr.train_no;
        appState.draftTrainQuery = tr.train_no;
        await fetchStopsForDraftTrain(tr.train_no);
      }
      if (tr.boarding_station) appState.draftFrom = tr.boarding_station;
      if (tr.interchange_station) appState.draftTo = tr.interchange_station;
      if (l2.service_id) appState.draftServiceId = l2.service_id;
      if (l2.destination_city) appState.draftDestCity = l2.destination_city;
      if (l2.fare_inr) appState.draftFare = String(l2.fare_inr);
      renderModalRoot();
      showToast('Ticket details extracted.');
    } catch {
      renderModalRoot();
      showToast('Could not auto-read image; pick train below.');
    }
  });

  // Add trip submit
  document.getElementById('add-trip-form')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const qVal = document.getElementById('train-search-input')?.value || appState.draftTrainQuery || '12417';
    const digitsMatch = qVal.match(/\b(\d{4,5})\b/);
    const trainNo = (digitsMatch?.[1] || appState.draftTrainNo || '12417').trim();
    const fromCode = (document.getElementById('boarding-input')?.value || 'PRYJ').trim().toUpperCase();
    const toCode = (document.getElementById('interchange-input')?.value || 'NDLS').trim().toUpperCase();
    const leg2Type = document.getElementById('leg2-type-input')?.value || 'bus';
    const serviceId = (document.getElementById('leg2-service-input')?.value || 'VOLVO-2330').trim().toUpperCase();
    const destCity = (document.getElementById('dest-city-input')?.value || 'Chandigarh').trim();
    const fareInr = Math.max(0, Number(document.getElementById('fare-input')?.value || 1160));

    const submitBtn = document.getElementById('btn-submit-trip');
    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.textContent = 'Setting up connection watch...';
    }

    const payload = {
      train_no: trainNo,
      boarding_station: fromCode,
      interchange_station: toCode,
      destination_city: destCity,
      leg2_type: leg2Type,
      leg2_service_id: serviceId,
      ticket_fare_inr: fareInr,
      train: {
        train_no: trainNo,
        boarding_station: fromCode,
        interchange_station: toCode,
      },
      leg2: {
        leg2_type: leg2Type,
        service_id: serviceId,
        destination_city: destCity,
        fare_inr: fareInr,
      },
    };

    try {
      const saved = await api.createTrip(payload);
      const created = normalizeTrip(saved.trip || saved);
      appState.trips = [created, ...appState.trips.filter((t) => t.id !== created.id)];
      appState.selectedTripId = created.id;
      appState.modal = null;
      updateSceneFromTrip(created);
      renderModalRoot();
      render();
      loadBackupsForSelectedTrip();
      showToast(`Now watching Train ${trainNo} → ${destCity}`);
    } catch {
      const localFallback = normalizeTrip({
        id: `trip-${Date.now()}`,
        title: `${trainNo} (${fromCode} → ${toCode}) → ${serviceId} (${destCity})`,
        ...payload,
      });
      appState.trips = [localFallback, ...appState.trips];
      appState.selectedTripId = localFallback.id;
      appState.modal = null;
      renderModalRoot();
      render();
      showToast(`Added Train ${trainNo} locally.`);
    }
  });

  // Email alert subscribe
  document.getElementById('email-sub-form')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const email = document.getElementById('alert-email-input')?.value?.trim();
    const box = document.getElementById('alert-status-box');
    if (!email) return;
    try {
      const res = await api.subscribeEmail(email);
      if (box) box.textContent = res?.message || 'Alert subscription confirmed! Check your inbox.';
    } catch {
      if (box) box.textContent = 'Subscription could not complete right now.';
    }
  });

  // SMS/Wakeup call test
  document.getElementById('sms-wakeup-form')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const phone = (document.getElementById('alert-phone-input')?.value || '').replace(/\D/g, '').slice(-10);
    const box = document.getElementById('alert-status-box');
    const trip = getSelectedTrip();
    const ev = normalizeEvaluation(trip.evaluation, trip);
    try {
      const res = await api.triggerWakeupCall({
        trip_id: trip.id,
        phone: phone || undefined,
        lang: 'en',
        cutoff_iso: fmtTime(ev.refund_cutoff_iso),
        refundable_inr: ev.refundable_inr || 1160,
      });
      if (box) box.textContent = res?.script || 'Wake-up alert queued.';
    } catch {
      if (box) box.textContent = 'Alert queued in preview mode.';
    }
  });
}

async function bootstrap() {
  render();

  // Start Three.js + Rapier winter scene in background canvas
  const canvas = document.getElementById('bg-canvas');
  initWinterScene(canvas).then((ctrl) => {
    appState.sceneCtrl = ctrl;
    updateSceneFromTrip(getSelectedTrip());
  });

  // Preload full 17,816-train directory in parallel so typing in Check My Trip is instant
  api
    .getAllTrainsIndex()
    .then((idxRes) => {
      if (Array.isArray(idxRes?.trains)) {
        appState.allTrains = idxRes.trains;
        appState.catalogTotal = Number(idxRes.count || idxRes.trains.length);
        const cap = document.getElementById('train-count-caption');
        if (cap) cap.textContent = `${appState.catalogTotal.toLocaleString('en-IN')} trains loaded`;
        if (appState.modal === 'add_trip') renderTrainDropdownItems();
      }
    })
    .catch(() => {
      api
        .searchTrains('', 300)
        .then((catRes) => {
          if (Array.isArray(catRes?.trains)) {
            appState.trainResults = catRes.trains;
            const cap = document.getElementById('train-count-caption');
            if (cap) cap.textContent = `${catRes.trains.length} trains ready`;
            if (appState.modal === 'add_trip') renderTrainDropdownItems();
          }
        })
        .catch(() => {});
    });

  await reloadUserTrips();
}

bootstrap();
