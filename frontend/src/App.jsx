import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  ArrowUpDown,
  Bell,
  Bus,
  CheckCircle2,
  ChevronDown,
  CloudFog,
  ExternalLink,
  MessageSquare,
  Plus,
  Radio,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  TrainFront,
  Trash2,
} from 'lucide-react';
import { api } from './api';
import MarginTimeline from './components/MarginTimeline';
import FogDirector from './components/FogDirector';
import CustomTripModal from './components/CustomTripModal';
import AwsTelemetryDrawer from './components/AwsTelemetryDrawer';
import CompareFaresModal from './components/CompareFaresModal';

function inferDestCode(cityOrCode) {
  const raw = (cityOrCode || '').trim();
  const up = raw.toUpperCase();
  const map = {
    JAIPUR: 'JP',
    CHANDIGARH: 'CDG',
    DEHRADUN: 'DDN',
    LUCKNOW: 'LKO',
    KANPUR: 'CNB',
    VARANASI: 'BSB',
    PATNA: 'PNBE',
    AGRA: 'AGC',
    BHOPAL: 'BPL',
    DELHI: 'NDLS',
    AMRITSAR: 'ASR',
    MUMBAI: 'MMCT',
    AHMEDABAD: 'ADI',
    PUNE: 'PUNE',
    BENGALURU: 'SBC',
    HYDERABAD: 'SC',
  };
  return map[up] || (up.length <= 5 ? up : raw);
}

function fmtTime(iso, showDay = false) {
  if (!iso) return '--:--';
  const d = new Date(iso);
  const t = d.toLocaleTimeString('en-IN', {
    hour: 'numeric',
    minute: '2-digit',
    hour12: true,
    timeZone: 'Asia/Kolkata',
  });
  if (!showDay) return t;
  const fmtDay = (dt) =>
    dt.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', timeZone: 'Asia/Kolkata' });
  const isoDay = fmtDay(d);
  return isoDay === fmtDay(new Date()) ? t : `${isoDay}, ${t}`;
}

function getFriendlyBadge(ev) {
  if (!ev) return { text: 'Checking', pill: 'bg-slate-100 text-slate-700' };
  switch (ev.action) {
    case 'ACT_BEFORE_CUTOFF':
      return {
        text: `Save Rs.${ev.recoverable_refund_inr}`,
        pill: 'bg-orange-100 text-orange-800',
      };
    case 'ACT_SCARCITY':
      return {
        text: `${ev.total_viable_seats} seats left`,
        pill: 'bg-amber-100 text-amber-800',
      };
    case 'RECOVER_NOW':
      return { text: 'Missed — Rebook', pill: 'bg-rose-100 text-rose-800' };
    case 'PREBOARD_TDR_RESCUE':
      return { text: '100% Refund', pill: 'bg-purple-100 text-purple-800' };
    case 'WATCH_CLOSELY':
      return { text: 'Wait — Hold On', pill: 'bg-emerald-100 text-emerald-800' };
    default:
      return { text: 'On Track', pill: 'bg-blue-50 text-blue-700' };
  }
}

function getVerdictTheme(ev) {
  if (!ev) {
    return {
      card: 'bg-white border-slate-200',
      chip: 'bg-slate-100 text-slate-700 border-slate-200',
      chipLabel: 'Checking Connection',
      timerPill: 'bg-slate-800 text-white',
      btn: 'bg-blue-600 hover:bg-blue-700 text-white',
      icon: CloudFog,
    };
  }
  if (ev.action === 'WAIT' || ev.action === 'WATCH_CLOSELY') {
    return {
      card: 'bg-[#ECFDF5] border-[#A7F3D0]',
      chip: 'bg-white border-emerald-200 text-emerald-700',
      chipLabel: ev.action === 'WATCH_CLOSELY' ? 'Hold — Do Not Panic-Book' : 'Safe Connection',
      timerPill: 'bg-emerald-700 text-white',
      btn: 'bg-emerald-700 hover:bg-emerald-800 text-white',
      icon: ShieldCheck,
    };
  }
  if (ev.action === 'RECOVER_NOW') {
    return {
      card: 'bg-[#FEF2F2] border-[#FECACA]',
      chip: 'bg-white border-rose-200 text-rose-700',
      chipLabel: 'Connection Missed',
      timerPill: 'bg-rose-600 text-white',
      btn: 'bg-rose-600 hover:bg-rose-700 text-white',
      icon: AlertTriangle,
    };
  }
  if (ev.action === 'PREBOARD_TDR_RESCUE') {
    return {
      card: 'bg-purple-50 border-purple-200',
      chip: 'bg-white border-purple-200 text-purple-700',
      chipLabel: 'Full Refund Before Boarding',
      timerPill: 'bg-purple-700 text-white',
      btn: 'bg-purple-700 hover:bg-purple-800 text-white',
      icon: Sparkles,
    };
  }
  return {
    card: 'bg-[#FFF7ED] border-[#FED7AA]',
    chip: 'bg-white border-orange-200 text-orange-700',
    chipLabel: ev.action === 'ACT_SCARCITY' ? 'Backup Seats Running Out' : 'Refund Cutoff Alert',
    timerPill: 'bg-[#C04400] text-white',
    btn: 'bg-[#C04400] hover:bg-[#973400] text-white',
    icon: AlertTriangle,
  };
}

const SCENARIO_CHIPS = [
  { id: 'silent_fog_trap', label: 'Delayed / No GPS' },
  { id: 'dont_panic_recover', label: 'Wait & Watch' },
  { id: 'burn_rate_cliff', label: 'Seats Running Low' },
  { id: 'preboard_tdr_rescue', label: 'Full Refund Window' },
];

export default function App() {
  const [trips, setTrips] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [telemetry, setTelemetry] = useState(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState('');
  const [error, setError] = useState('');
  const [showMath, setShowMath] = useState(false);
  const [routeStops, setRouteStops] = useState([]);
  const [pickedBackup, setPickedBackup] = useState(null);
  const [tripFilter, setTripFilter] = useState('');
  const [modalOpen, setModalOpen] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [compareOpen, setCompareOpen] = useState(false);
  const [compareBackup, setCompareBackup] = useState(null);

  const refreshTelemetry = async () => {
    try {
      const t = await api.telemetry();
      setTelemetry(t);
    } catch (_) {}
  };

  const loadAll = async () => {
    setError('');
    try {
      const [trRes, telRes] = await Promise.all([api.listTrips(), api.telemetry()]);
      let loaded = trRes.trips || [];
      if (loaded.length === 0) {
        const s1 = await api.createFromScenario('silent_fog_trap');
        const s2 = await api.createFromScenario('dont_panic_recover');
        loaded = [s1.trip, s2.trip];
      }
      setTrips(loaded);
      setTelemetry(telRes);
      setSelectedId((prev) =>
        prev && loaded.some((t) => t.trip_id === prev) ? prev : loaded[0]?.trip_id || null
      );
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const selectedTrip = trips.find((t) => t.trip_id === selectedId) || trips[0] || null;
  const ev = selectedTrip?.evaluation;
  const theme = getVerdictTheme(ev);
  const VerdictIcon = theme.icon;

  useEffect(() => {
    const tno = selectedTrip?.train?.train_no;
    if (!tno) {
      setRouteStops([]);
      return;
    }
    let active = true;
    api
      .getTrainStops(tno)
      .then((res) => {
        if (active) {
          const all = res.stops || [];
          const halts = all.filter(
            (s, idx) =>
              idx === 0 ||
              idx === all.length - 1 ||
              s.arrival !== s.departure ||
              s.station_code === selectedTrip?.train?.boarding_station ||
              s.station_code === selectedTrip?.train?.interchange_station ||
              s.station_code === selectedTrip?.train?.next_station_code
          );
          setRouteStops(halts.length >= 2 ? halts : all);
        }
      })
      .catch(() => {
        if (active) setRouteStops([]);
      });
    return () => {
      active = false;
    };
  }, [selectedTrip?.train?.train_no]);

  const showToast = (msg) => {
    setToast(msg);
    setTimeout(() => setToast((cur) => (cur === msg ? '' : cur)), 5000);
  };

  const SCENARIO_TITLES = {
    silent_fog_trap: 'Fog Delay & Missed Bus',
    dont_panic_recover: 'Fog Delay — Wait & Watch',
    burn_rate_cliff: 'Low Backup Seats',
    preboard_tdr_rescue: 'Full Refund Before Boarding',
  };

  const handleLaunchScenario = async (scenarioId) => {
    const existing = trips.find((t) => t.title === SCENARIO_TITLES[scenarioId]);
    if (existing) {
      setSelectedId(existing.trip_id);
      setPickedBackup(null);
      showToast(`Switched to "${existing.title}"`);
      return;
    }
    setBusy(true);
    setPickedBackup(null);
    setError('');
    try {
      const res = await api.createFromScenario(scenarioId);
      setTrips((prev) => [res.trip, ...prev]);
      setSelectedId(res.trip.trip_id);
      showToast(`Loaded "${res.trip.title}"`);
      refreshTelemetry();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleClearExtraTrips = async () => {
    if (trips.length <= 2) return;
    setBusy(true);
    try {
      const keep = new Set([selectedTrip?.trip_id, trips[0]?.trip_id].filter(Boolean));
      const toDelete = trips.filter((t) => !keep.has(t.trip_id));
      await Promise.all(toDelete.map((t) => api.deleteTrip(t.trip_id).catch(() => {})));
      setTrips((prev) => prev.filter((t) => keep.has(t.trip_id)));
      showToast(`Cleared ${toDelete.length} older trip(s).`);
      refreshTelemetry();
    } finally {
      setBusy(false);
    }
  };

  const handleCreateCustom = async (form) => {
    setBusy(true);
    setError('');
    try {
      const res = await api.createTrip(form);
      setTrips((prev) => [res.trip, ...prev]);
      setSelectedId(res.trip.trip_id);
      setModalOpen(false);
      showToast(`Now watching ${res.trip.title}`);
      refreshTelemetry();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async (id) => {
    setBusy(true);
    try {
      await api.deleteTrip(id);
      const next = trips.filter((t) => t.trip_id !== id);
      setTrips(next);
      if (selectedId === id) setSelectedId(next[0]?.trip_id || null);
      refreshTelemetry();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleMutate = async (mutation, extra = {}) => {
    if (!selectedTrip) return;
    setBusy(true);
    setError('');
    try {
      const res = await api.simulate(selectedTrip.trip_id, mutation, extra);
      setTrips((prev) => prev.map((t) => (t.trip_id === selectedTrip.trip_id ? res.trip : t)));
      if (res.dispatch_triggered) {
        showToast('Status changed — alert sent to your subscribed email/SMS!');
      } else {
        showToast('Updated trip forecast.');
      }
      refreshTelemetry();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleSendAlert = async () => {
    if (!selectedTrip) return;
    setBusy(true);
    try {
      await api.testAlert(selectedTrip.trip_id);
      showToast('Alert sent! Check your inbox or open Alerts.');
      refreshTelemetry();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleSyncNow = async () => {
    if (!selectedTrip) return;
    setBusy(true);
    try {
      const res = await api.syncTripNow(selectedTrip.trip_id);
      setTrips((prev) => prev.map((t) => (t.trip_id === selectedTrip.trip_id ? res.trip : t)));
      showToast(
        `Synced Train ${res.sync_meta?.train_no} (${res.sync_meta?.stops_count || 0} real stops checked)`
      );
      refreshTelemetry();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const timerPillText = (() => {
    if (!ev) return 'Checking';
    if (ev.action === 'ACT_BEFORE_CUTOFF' && ev.minutes_to_cutoff) {
      return `${ev.minutes_to_cutoff} mins left`;
    }
    if (ev.action === 'ACT_SCARCITY') {
      return `${ev.total_viable_seats} seats left`;
    }
    if (ev.action === 'WAIT' || ev.action === 'WATCH_CLOSELY') {
      return ev.margin_expected_min > 0 ? `${ev.margin_expected_min}m buffer` : 'Safe to wait';
    }
    if (ev.action === 'PREBOARD_TDR_RESCUE') return '100% refundable';
    return `${Math.round(ev.miss_probability * 100)}% miss risk`;
  })();

  return (
    <div className="min-h-screen bg-[#F6F8FB] text-[#0F172A] flex flex-col">
      {/* Top Navbar */}
      <header className="sticky top-0 z-30 border-b border-slate-200/80 bg-white/95 backdrop-blur-md">
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between gap-2 px-3 sm:gap-4 sm:px-4 md:h-20 md:px-8">
          <div className="flex items-center gap-2.5 shrink-0 sm:gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-blue-50 text-blue-600 sm:h-10 sm:w-10">
              <CloudFog className="h-5 w-5" />
            </div>
            <div>
              <div className="font-display text-base font-extrabold tracking-tight text-slate-900 leading-none sm:text-lg">
                Fog Mode
              </div>
              <div className="mt-0.5 hidden text-[11px] font-semibold text-slate-600 sm:block">
                Winter Connection Guard
              </div>
            </div>
          </div>

          {/* Center Scenario Chips */}
          <nav
            aria-label="Winter Demo Scenarios"
            className="hidden items-center gap-1.5 rounded-full bg-slate-100 p-1.5 lg:flex"
          >
            {SCENARIO_CHIPS.map((c) => (
              <button
                key={c.id}
                type="button"
                disabled={busy}
                onClick={() => handleLaunchScenario(c.id)}
                className="rounded-full px-3.5 py-1.5 text-xs font-semibold text-slate-600 transition hover:bg-white hover:text-blue-600 hover:shadow-sm active:scale-95 disabled:opacity-50"
              >
                {c.label}
              </button>
            ))}
          </nav>

          {/* Right Actions */}
          <div className="flex items-center gap-1.5 shrink-0 sm:gap-2">
            <button
              type="button"
              aria-label="Compare train and bus fares"
              onClick={() => {
                setCompareBackup(null);
                setCompareOpen(true);
              }}
              className="inline-flex items-center gap-1.5 rounded-xl border border-emerald-200 bg-emerald-50/80 px-2.5 py-2 text-xs font-semibold text-emerald-800 transition hover:bg-emerald-100 sm:px-3"
            >
              <ArrowUpDown className="h-4 w-4 text-emerald-700" />
              <span className="hidden sm:inline">Compare Fares</span>
            </button>

            <button
              type="button"
              aria-label="Open alerts and reminders"
              onClick={() => {
                refreshTelemetry();
                setDrawerOpen(true);
              }}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-2.5 py-2 text-xs font-semibold text-slate-700 transition hover:bg-slate-50 sm:px-3"
            >
              <Radio className="h-4 w-4 text-blue-600" />
              <span className="hidden sm:inline">Alerts</span>
            </button>

            <button
              type="button"
              onClick={() => setModalOpen(true)}
              className="inline-flex items-center gap-1 rounded-xl bg-blue-600 px-3 py-2 text-xs font-semibold text-white shadow-sm transition hover:bg-blue-700 active:scale-95 sm:gap-1.5 sm:px-3.5 sm:py-2.5 sm:text-sm"
            >
              <Plus className="h-4 w-4" />
              <span className="sm:hidden">+ Add Trip</span>
              <span className="hidden sm:inline">+ Add Trip</span>
            </button>
          </div>
        </div>

        {/* Mobile Scenario Chips Strip */}
        <nav
          aria-label="Mobile Winter Scenarios"
          className="flex items-center gap-1.5 overflow-x-auto border-t border-slate-100 px-4 py-2 lg:hidden"
        >
          {SCENARIO_CHIPS.map((c) => (
            <button
              key={c.id}
              type="button"
              disabled={busy}
              onClick={() => handleLaunchScenario(c.id)}
              className="shrink-0 rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs font-semibold text-slate-700 active:scale-95 disabled:opacity-50"
            >
              {c.label}
            </button>
          ))}
        </nav>
      </header>

      {/* Main Content */}
      <div className="mx-auto flex w-full max-w-7xl flex-1 flex-col gap-6 px-4 py-6 md:px-8 lg:flex-row">
        {/* Left Sidebar: My Trips (sticky & independently scrollable so main page never gets blank space) */}
        <aside className="w-full shrink-0 lg:sticky lg:top-24 lg:w-72 lg:self-start">
          <div className="rounded-[20px] border border-slate-200/70 bg-[#EEF2F9] p-4">
            <div className="mb-3 flex items-center justify-between gap-2 px-1">
              <div>
                <h2 className="font-display text-base font-bold text-slate-900">My Trips</h2>
                <p className="text-xs text-slate-600">Live connection watch</p>
              </div>
              <div className="flex items-center gap-1.5">
                <span className="rounded-full bg-white px-2.5 py-0.5 text-[11px] font-semibold text-slate-600 shadow-sm">
                  {trips.length} Active
                </span>
                {trips.length > 4 && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={handleClearExtraTrips}
                    className="rounded-full bg-white px-2 py-0.5 text-[10px] font-semibold text-slate-500 hover:text-rose-600 shadow-sm"
                    title="Keep current trip and remove older ones"
                  >
                    Clean up
                  </button>
                )}
              </div>
            </div>

            {trips.length > 4 && (
              <div className="mb-2.5">
                <input
                  id="trip-sidebar-filter"
                  name="trip_filter"
                  aria-label="Filter your trips"
                  value={tripFilter}
                  onChange={(e) => setTripFilter(e.target.value)}
                  placeholder="Filter by train or city..."
                  className="h-8 w-full rounded-xl border border-slate-200 bg-white px-3 text-xs text-slate-800 focus:border-blue-500 focus:outline-none"
                />
              </div>
            )}

            <div className="flex max-h-[320px] flex-col gap-2.5 overflow-y-auto pr-1 lg:max-h-[calc(100vh-16rem)]">
              {trips
                .filter((tr) => {
                  const q = tripFilter.trim().toLowerCase();
                  if (!q) return true;
                  return (
                    (tr.title || '').toLowerCase().includes(q) ||
                    (tr.train?.train_no || '').toLowerCase().includes(q) ||
                    (tr.leg2?.destination_city || '').toLowerCase().includes(q)
                  );
                })
                .map((tr) => {
                  const badge = getFriendlyBadge(tr.evaluation);
                  const active = selectedTrip?.trip_id === tr.trip_id;
                  return (
                    <div
                      key={tr.trip_id}
                      onClick={() => {
                        setSelectedId(tr.trip_id);
                        setPickedBackup(null);
                      }}
                      className={`group cursor-pointer rounded-2xl border p-3.5 transition ${
                        active
                          ? 'border-blue-300 bg-white shadow-sm ring-2 ring-blue-600/10'
                          : 'border-slate-200/60 bg-white/75 hover:bg-white'
                      }`}
                    >
                      <div className="mb-1.5 flex items-center justify-between gap-2">
                        <div className="flex items-center gap-1.5 text-[11px] font-bold text-blue-700">
                          <TrainFront className="h-3.5 w-3.5" />
                          <span>
                            {tr.train.interchange_station} &rarr; {tr.leg2.destination_city}
                          </span>
                        </div>
                        <span
                          className={`shrink-0 whitespace-nowrap rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${badge.pill}`}
                        >
                          {badge.text}
                        </span>
                      </div>

                      <div className="flex items-center justify-between gap-2">
                        <p className="text-sm font-semibold text-slate-900 leading-snug">{tr.title}</p>
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            handleDelete(tr.trip_id);
                          }}
                          className="rounded-lg p-1 text-slate-400 opacity-0 transition hover:bg-slate-100 hover:text-rose-600 group-hover:opacity-100"
                          title="Remove trip"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </div>
                  );
                })}
            </div>
          </div>
        </aside>

        {/* Main Center Column */}
        <main className="flex min-w-0 flex-1 flex-col gap-6">
          {error && (
            <div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs font-medium text-rose-800">
              {error}
            </div>
          )}
          {toast && (
            <div className="flex items-center justify-between rounded-2xl border border-blue-200 bg-blue-50 px-4 py-3 text-xs font-semibold text-blue-800">
              <span>{toast}</span>
              <button
                type="button"
                onClick={() => setToast('')}
                className="text-blue-600 hover:underline"
              >
                Dismiss
              </button>
            </div>
          )}

          {loading ? (
            <div className="rounded-[20px] border border-slate-200 bg-white p-12 text-center text-sm text-slate-500 ambient-card">
              Checking your winter train &amp; bus connections...
            </div>
          ) : selectedTrip && ev ? (
            <>
              {/* 1. Hero Verdict Card */}
              <section
                aria-label="Connection Verdict"
                className={`ambient-card rounded-[20px] border p-6 md:p-8 ${theme.card}`}
              >
                <div className="flex flex-col gap-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span
                      className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold ${theme.chip}`}
                    >
                      <VerdictIcon className="h-3.5 w-3.5" />
                      <span>{theme.chipLabel}</span>
                    </span>
                    <span className={`rounded-full px-3.5 py-1 text-xs font-bold ${theme.timerPill}`}>
                      {timerPillText}
                    </span>
                  </div>

                  <h1 className="font-display text-2xl font-bold tracking-tight text-slate-900 md:text-[30px] md:leading-tight">
                    {ev.headline}
                  </h1>

                  <p className="max-w-2xl text-sm leading-relaxed text-slate-700 md:text-base">
                    {ev.explanation[0]}
                    {ev.is_stale &&
                      ` (Train updates stopped ${ev.staleness_min} mins ago, so we calculated your true minimum delay from the clock.)`}
                  </p>

                  {ev.earlier_intercept_hint && (
                    <div className="rounded-xl border border-blue-200 bg-white/80 px-4 py-2.5 text-xs text-slate-700">
                      <strong className="text-blue-700">Helpful Shortcut:</strong>{' '}
                      {ev.earlier_intercept_hint}
                    </div>
                  )}

                  <div className="flex flex-wrap items-center gap-3 pt-1">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={handleSendAlert}
                      className={`inline-flex items-center gap-2 rounded-xl px-5 py-3 text-sm font-semibold shadow-sm transition active:scale-95 disabled:opacity-50 ${theme.btn}`}
                    >
                      <Bell className="h-4 w-4" />
                      <span>Send Alert to Email / SMS</span>
                    </button>

                    <button
                      type="button"
                      disabled={busy}
                      onClick={handleSyncNow}
                      className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-4 py-3 text-sm font-semibold text-slate-800 transition hover:bg-slate-50 active:scale-95 disabled:opacity-50"
                    >
                      <RefreshCw
                        className={`h-4 w-4 text-blue-600 ${busy ? 'animate-spin' : ''}`}
                      />
                      <span>Refresh Status</span>
                    </button>

                    <button
                      type="button"
                      onClick={() => setShowMath((s) => !s)}
                      className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-5 py-3 text-sm font-semibold text-slate-800 transition hover:bg-slate-50 active:scale-95"
                    >
                      <span>{showMath ? 'Hide Details' : 'See How We Calculated This'}</span>
                      <ChevronDown
                        className={`h-4 w-4 transition-transform ${showMath ? 'rotate-180' : ''}`}
                      />
                    </button>
                  </div>

                  {/* Collapsible Details Drawer */}
                  {showMath && (
                    <div className="mt-2 space-y-4 border-t border-slate-300/50 pt-4">
                      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                        <div className="rounded-2xl bg-white/90 p-3.5">
                          <div className="text-xs font-semibold text-slate-500">
                            Likely Arrival Range
                          </div>
                          <div className="mt-1 text-base font-bold text-slate-900">
                            {fmtTime(ev.eta_p10_iso)} – {fmtTime(ev.eta_p90_iso)}
                          </div>
                          <div className="text-xs text-slate-500">
                            App showed +{ev.reported_delay_min}m; actual at least +
                            {ev.implied_min_delay_min}m
                          </div>
                        </div>

                        <div className="rounded-2xl bg-white/90 p-3.5">
                          <div className="text-xs font-semibold text-slate-500">
                            Station Transfer Needed
                          </div>
                          <div className="mt-1 text-base font-bold text-slate-900">
                            {ev.transfer_min_min}–{ev.transfer_max_min} mins
                          </div>
                          <div className="text-xs text-slate-500">{ev.transfer_regime}</div>
                        </div>

                        <div className="rounded-2xl bg-white/90 p-3.5">
                          <div className="text-xs font-semibold text-slate-500">Money at Stake</div>
                          <div className="mt-1 text-base font-bold text-emerald-700">
                            Rs.{ev.recoverable_refund_inr}
                          </div>
                          <div className="text-xs text-slate-500">
                            {ev.next_cutoff_label || 'Cutoff passed'}
                          </div>
                        </div>
                      </div>

                      <MarginTimeline
                        evaluation={ev}
                        train={selectedTrip.train}
                        leg2={selectedTrip.leg2}
                      />

                      {routeStops.length > 0 && (
                        <div className="rounded-2xl border border-slate-200 bg-white/95 p-4">
                          <div className="mb-2 flex items-center justify-between">
                            <span className="text-xs font-semibold text-slate-700">
                              Actual Route Stops for Train {selectedTrip.train.train_no} (
                              {routeStops.length} stations)
                            </span>
                            <span className="text-[11px] text-slate-500">
                              Boarding: {selectedTrip.train.boarding_station} &bull; Transfer:{' '}
                              {selectedTrip.train.interchange_station}
                            </span>
                          </div>
                          <div className="flex gap-2 overflow-x-auto pb-1">
                            {routeStops.map((st) => {
                              const isBoard =
                                st.station_code === selectedTrip.train.boarding_station;
                              const isXfer =
                                st.station_code === selectedTrip.train.interchange_station;
                              const isNext =
                                st.station_code === selectedTrip.train.next_station_code;
                              return (
                                <div
                                  key={`${st.seq}-${st.station_code}`}
                                  className={`shrink-0 rounded-xl border px-3 py-2 text-[11px] ${
                                    isXfer
                                      ? 'border-orange-300 bg-orange-50 text-orange-900'
                                      : isBoard
                                        ? 'border-blue-300 bg-blue-50 text-blue-900'
                                        : isNext
                                          ? 'border-amber-300 bg-amber-50 text-amber-900'
                                          : 'border-slate-200 bg-slate-50 text-slate-700'
                                  }`}
                                >
                                  <div className="font-bold">
                                    {st.station_code}{' '}
                                    {isBoard
                                      ? '• Board'
                                      : isXfer
                                        ? '• Transfer'
                                        : isNext
                                          ? '• Next'
                                          : ''}
                                  </div>
                                  <div className="max-w-[120px] truncate text-[10px] opacity-80">
                                    {st.station_name}
                                  </div>
                                  <div className="mt-0.5 font-mono text-[10px] opacity-75">
                                    {isBoard || st.seq === 1
                                      ? `Dep ${(st.departure || st.arrival || '--:--').slice(0, 5)}`
                                      : isXfer || !st.departure
                                        ? `Arr ${(st.arrival || st.departure || '--:--').slice(0, 5)}`
                                        : `${(st.arrival || '--:--').slice(0, 5)} / ${(st.departure || '--:--').slice(0, 5)}`}
                                  </div>
                                </div>
                              );
                            })}
                          </div>
                        </div>
                      )}

                      <div className="rounded-2xl border border-slate-200 bg-white/90 p-3.5">
                        <div className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-slate-700">
                          <MessageSquare className="h-3.5 w-3.5 text-emerald-600" />
                          Offline Text Alert (works on weak 2G signal &bull; {ev.sms_payload.length}
                          /320 chars)
                        </div>
                        <p className="font-mono text-xs text-slate-600">{ev.sms_payload}</p>
                      </div>
                    </div>
                  )}
                </div>
              </section>

              {/* 2. Clean 3-Step Horizontal Journey Strip */}
              <section
                aria-label="Journey Steps"
                className="ambient-card rounded-[20px] border border-slate-200/70 bg-white p-6"
              >
                <div className="grid grid-cols-1 gap-5 md:grid-cols-3">
                  <div className="flex items-start gap-3">
                    <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-blue-50 text-blue-600">
                      <TrainFront className="h-5 w-5" />
                    </div>
                    <div>
                      <div className="text-xs font-semibold text-blue-600">
                        Step 1 &bull; First Train
                      </div>
                      <div className="mt-0.5 text-sm font-bold text-slate-900">
                        Train {selectedTrip.train.train_no} reaches{' '}
                        {selectedTrip.train.interchange_station}
                      </div>
                      <div className="mt-0.5 text-xs text-slate-500">
                        Dep {selectedTrip.train.boarding_station}{' '}
                        {fmtTime(selectedTrip.train.boarding_sched_iso, true)} &bull; Sched{' '}
                        {fmtTime(selectedTrip.train.scheduled_arrival_iso, true)} &rarr; Likely{' '}
                        {fmtTime(ev.eta_p50_iso)} (up to {fmtTime(ev.eta_p90_iso)})
                      </div>
                    </div>
                  </div>

                  <div className="flex items-start gap-3">
                    <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-slate-100 text-slate-700">
                      <CloudFog className="h-5 w-5" />
                    </div>
                    <div>
                      <div className="text-xs font-semibold text-slate-500">
                        Step 2 &bull; Transfer
                      </div>
                      <div className="mt-0.5 text-sm font-bold text-slate-900">
                        {ev.transfer_min_min}–{ev.transfer_max_min} mins needed
                      </div>
                      <div className="mt-0.5 text-xs text-slate-500">{ev.transfer_regime}</div>
                    </div>
                  </div>

                  <div className="flex items-start gap-3">
                    <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-orange-50 text-orange-700">
                      {selectedTrip.leg2.leg2_type === 'bus' ? (
                        <Bus className="h-5 w-5" />
                      ) : (
                        <TrainFront className="h-5 w-5" />
                      )}
                    </div>
                    <div>
                      <div className="text-xs font-semibold text-orange-700">
                        Step 3 &bull; Next Ride
                      </div>
                      <div className="mt-0.5 text-sm font-bold text-slate-900">
                        {selectedTrip.leg2.service_id} leaves {fmtTime(ev.leg2_etd_iso, true)}
                      </div>
                      <div className="mt-0.5 text-xs text-slate-500">
                        {ev.minutes_to_cutoff
                          ? `Refund cliff in ${ev.minutes_to_cutoff} mins`
                          : ev.next_cutoff_label || 'Check booking details'}
                      </div>
                    </div>
                  </div>
                </div>
              </section>

              {/* 3. Safe Backup Rides (After You Arrive) */}
              <section aria-label="Safe Backup Rides" className="flex flex-col gap-3">
                <div className="flex flex-wrap items-center justify-between gap-2 px-1">
                  <h2 className="font-display text-lg font-bold text-slate-900">
                    Safe Backup Rides (After You Arrive)
                  </h2>
                  <span className="text-xs font-medium text-slate-600">
                    Only showing options departing after {fmtTime(ev.eta_p90_iso, true)} + transfer
                  </span>
                </div>

                {ev.viable_backups.length === 0 ? (
                  <div className="rounded-[20px] border border-slate-200 bg-white p-6 text-sm text-slate-500">
                    No backup options found for this route window.
                  </div>
                ) : (
                  <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                    {ev.viable_backups.map((b) => {
                      const isDirect = b.recommended_safety === 'DIRECT_ORIGIN';
                      const isSafe =
                        b.recommended_safety === 'SAFE_POST_P90' ||
                        b.recommended_safety === 'CATCHABLE_FOG_DELAYED';
                      const isPicked = pickedBackup === b.service_id;
                      return (
                        <div
                          key={b.service_id}
                          className={`ambient-card flex flex-col justify-between gap-4 rounded-[20px] border bg-white p-5 transition ${
                            isPicked
                              ? 'border-blue-500 ring-2 ring-blue-500/15'
                              : 'border-slate-200/70'
                          }`}
                        >
                          <div className="flex items-start justify-between gap-3">
                            <div>
                              <h3 className="font-display text-base font-bold text-slate-900">
                                {b.service_name}
                              </h3>
                              <p className="mt-1 text-xs text-slate-500">
                                Leaves <strong>{fmtTime(b.departure_iso, true)}</strong> from{' '}
                                {b.origin_hub} &bull;{' '}
                                <span
                                  className={
                                    b.seats_left <= 5 ? 'font-semibold text-orange-700' : ''
                                  }
                                >
                                  {b.seats_left} seats left
                                </span>
                              </p>
                            </div>
                            <span className="font-display text-lg font-bold text-slate-900">
                              Rs.{b.fare_inr}
                            </span>
                          </div>

                          <div className="flex items-center justify-between border-t border-slate-100 pt-3">
                            <span
                              className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold ${
                                isDirect
                                  ? 'bg-purple-100 text-purple-800'
                                  : isSafe
                                    ? 'bg-emerald-100 text-emerald-800'
                                    : 'bg-amber-100 text-amber-800'
                              }`}
                            >
                              <CheckCircle2 className="h-3.5 w-3.5" />
                              <span>
                                {isDirect
                                  ? 'Direct from origin'
                                  : isSafe
                                    ? 'Guaranteed to catch'
                                    : 'Tight timing'}
                              </span>
                            </span>

                            <div className="flex items-center gap-2">
                              {b.ota_comparison && (
                                <button
                                  type="button"
                                  onClick={() => {
                                    setCompareBackup(b);
                                    setCompareOpen(true);
                                  }}
                                  className="rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-100"
                                >
                                  Compare 6 Sites
                                </button>
                              )}
                              {b.ota_comparison?.best_redirect_url ? (
                                <a
                                  href={b.ota_comparison.best_redirect_url}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  onClick={() => setPickedBackup(b.service_id)}
                                  className="inline-flex items-center gap-1 rounded-lg bg-blue-600 px-3 py-1 text-xs font-semibold text-white hover:bg-blue-700"
                                >
                                  <span>
                                    Rs.{b.ota_comparison.lowest_total_inr} on{' '}
                                    {b.ota_comparison.best_provider}
                                  </span>
                                  <ExternalLink className="h-3 w-3" />
                                </a>
                              ) : (
                                <button
                                  type="button"
                                  onClick={() => {
                                    setPickedBackup(b.service_id);
                                    showToast(
                                      `Shortlisted ${b.service_id} (${fmtTime(b.departure_iso)}) — Rs.${b.fare_inr}`
                                    );
                                  }}
                                  className="text-sm font-semibold text-blue-600 hover:underline"
                                >
                                  {isPicked ? 'Shortlisted' : 'Select'}
                                </button>
                              )}
                            </div>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </section>

              {/* 4. Compact Bottom Simulation Bar */}
              <FogDirector trip={selectedTrip} busy={busy} onMutate={handleMutate} />
            </>
          ) : (
            <div className="rounded-[20px] border border-slate-200 bg-white p-10 text-center text-sm text-slate-500">
              Click <strong>+ Add Trip</strong> or pick one of the winter scenarios above to start.
            </div>
          )}
        </main>
      </div>

      <CustomTripModal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        onCreate={handleCreateCustom}
        busy={busy}
      />

      <AwsTelemetryDrawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        telemetry={telemetry}
        trips={trips}
        onRefresh={refreshTelemetry}
        onSubscribeEmail={(email) => api.subscribeEmail(email)}
      />

      <CompareFaresModal
        open={compareOpen}
        onClose={() => setCompareOpen(false)}
        initialBackup={compareBackup}
        defaultFrom={selectedTrip?.train?.interchange_station || 'NDLS'}
        defaultTo={inferDestCode(selectedTrip?.leg2?.destination_city) || 'CDG'}
      />
    </div>
  );
}