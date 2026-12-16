import React, { useEffect, useState } from 'react';
import { BellRing, CheckCircle2, Clock, RefreshCw, Sparkles, TrainFront, X } from 'lucide-react';
import { api } from '../api';

function formatFriendlyEvent(ev, tripMap) {
  const d = ev.detail || {};
  switch (ev.kind) {
    case 'EVENTBRIDGE_POLL':
      return {
        title: 'Checked live train positions',
        desc: `Checked ${d.active_trains_polled ?? 1} active train(s) for fresh fog updates.`,
      };
    case 'DDB_STREAM_FANOUT': {
      const count = d.evaluated_count ?? (d.results ? d.results.length : 1);
      return {
        title: 'Recalculated your connections',
        desc: `Updated arrival estimates and backup seats for ${count} active trip(s).`,
      };
    }
    case 'SCHEDULER_CUTOFF_EVAL': {
      const tr = tripMap[d.trip_id];
      return {
        title: 'Automatic deadline check ran',
        desc: tr
          ? `Checked refund & seat cutoff for ${tr.title}.`
          : 'Checked whether action is needed before your refund deadline.',
      };
    }
    case 'SNS_ALERT_DISPATCHED': {
      const tr = tripMap[d.trip_id];
      return {
        title: 'Connection alert sent',
        desc: tr
          ? `Sent a real-time alert for ${tr.title}.`
          : 'Sent a real-time alert to your subscribed email.',
      };
    }
    case 'SIMULATION_STEP': {
      const labels = {
        advance_clock: 'Simulated +20 mins passing',
        fog_blackout: 'Simulated rural fog signal blackout',
        probe_slowdown: 'Simulated slower trains ahead',
        seat_demand_shock: 'Simulated backup seats filling fast',
        leg2_delayed: 'Simulated second train also running late',
        train_recovers: 'Simulated train catching up',
        assign_platforms: 'Updated platform walking distance',
        toggle_pnr_link: 'Updated IRCTC PNR link status',
      };
      return {
        title: labels[d.mutation] || 'Updated delay scenario',
        desc: `Connection miss chance updated to ${Math.round((d.miss_prob || 0) * 100)}%.`,
      };
    }
    case 'LIVE_SYNC':
      return {
        title: `Synced Train ${d.train_no || ''}`,
        desc: `${d.train_name || 'Train'} synced with ${d.stops_count || 0} scheduled stops (${d.sync_source === 'external_live_api' ? 'live feed' : 'timetable clock'}).`,
      };
    case 'TRIP_CREATED':
      return {
        title: 'Started watching a trip',
        desc: `Monitoring Train ${d.train_no || ''} and set ${d.schedules ?? 0} automatic deadline reminder(s).`,
      };
    case 'TRIP_DELETED':
      return {
        title: 'Removed a trip',
        desc: 'Stopped monitoring and cleared its scheduled reminders.',
      };
    case 'SNS_EMAIL_SUBSCRIBE':
      return {
        title: 'Email alert confirmation sent',
        desc: 'Check your inbox and click the confirmation link to activate alerts.',
      };
    default:
      return {
        title: 'Trip watch updated',
        desc: 'Your connection monitor refreshed automatically.',
      };
  }
}

function formatFriendlySchedule(schedName, tripMap) {
  // Format: fog-<tripId>-cutoff0 or fog-<tripId>-preboard
  const parts = schedName.split('-');
  const tripId = parts.length >= 2 ? parts[1] : '';
  const kind = parts.length >= 3 ? parts[2] : '';
  const trip = tripMap[tripId];
  const label = kind.startsWith('preboard')
    ? 'Pre-boarding >3h delay check'
    : 'Refund deadline reminder';

  return {
    title: trip ? trip.title : 'Tracked connection',
    subtitle: label,
  };
}

function fmtIstClock(iso) {
  if (!iso) return '';
  return new Date(iso).toLocaleTimeString('en-IN', {
    hour: 'numeric',
    minute: '2-digit',
    hour12: true,
    timeZone: 'Asia/Kolkata',
  });
}

export default function AwsTelemetryDrawer({
  open,
  onClose,
  telemetry,
  trips = [],
  onRefresh,
  onSubscribeEmail,
}) {
  const [email, setEmail] = useState('');
  const [subMsg, setSubMsg] = useState('');
  const [subBusy, setSubBusy] = useState(false);

  const [showFeedForm, setShowFeedForm] = useState(false);
  const [feedMode, setFeedMode] = useState('schedule_clock_sync');
  const [apiUrl, setApiUrl] = useState('');
  const [apiKey, setApiKey] = useState('');
  const [apiHost, setApiHost] = useState('');
  const [feedMsg, setFeedMsg] = useState('');

  useEffect(() => {
    if (!open) return;
    api
      .getLiveSyncConfig()
      .then((res) => {
        setFeedMode(res.mode || 'schedule_clock_sync');
        if (res.api_url) setApiUrl(res.api_url);
        if (res.api_host) setApiHost(res.api_host);
      })
      .catch(() => {});
  }, [open]);

  if (!open) return null;

  const tripMap = {};
  trips.forEach((t) => {
    tripMap[t.trip_id] = t;
  });

  const handleSubscribe = async (e) => {
    e.preventDefault();
    if (!email.trim()) return;
    setSubBusy(true);
    setSubMsg('');
    try {
      const res = await onSubscribeEmail(email.trim());
      setSubMsg(res.message || 'Check your inbox to confirm alerts!');
      setEmail('');
    } catch (err) {
      setSubMsg(`Error: ${err.message}`);
    } finally {
      setSubBusy(false);
    }
  };

  const events = (telemetry?.events || []).slice(0, 10);
  const schedules = telemetry?.active_schedules || [];

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-slate-900/40 backdrop-blur-sm">
      <div className="h-full w-full max-w-lg overflow-y-auto border-l border-slate-200 bg-white p-6 shadow-2xl">
        <div className="mb-5 flex items-center justify-between">
          <div>
            <h2 className="flex items-center gap-2 font-display text-lg font-bold text-slate-900">
              <BellRing className="h-5 w-5 text-blue-600" /> Alerts &amp; Reminders
            </h2>
            <p className="text-xs text-slate-500">
              Manage your email notifications and automatic deadline checks.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onRefresh}
              className="rounded-xl border border-slate-200 p-2 text-slate-600 hover:bg-slate-50"
              aria-label="Refresh alerts status"
              title="Refresh"
            >
              <RefreshCw className="h-4 w-4" />
            </button>
            <button
              type="button"
              onClick={onClose}
              aria-label="Close alerts drawer"
              className="rounded-xl border border-slate-200 p-2 text-slate-600 hover:bg-slate-50"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* Email Alerts */}
        <div className="mb-5 rounded-2xl border border-blue-200 bg-blue-50/60 p-4">
          <h3 className="flex items-center gap-2 text-sm font-bold text-slate-900">
            <BellRing className="h-4 w-4 text-blue-600" /> Get Instant Email Alerts
          </h3>
          <p className="mt-1 text-xs leading-relaxed text-slate-600">
            We will notify you right away if fog stalls your first train or before a cancellation refund window closes.
          </p>
          <p className="mt-1.5 text-[11px] font-medium text-slate-500">
            Active email subscribers: <strong className="text-slate-800">{telemetry?.sns_confirmed_subs ?? 0}</strong>
            {telemetry?.sns_pending_subs ? ` (${telemetry.sns_pending_subs} waiting for inbox confirmation)` : ''}
          </p>
          <form onSubmit={handleSubscribe} className="mt-3 flex gap-2">
            <input
              id="sns-email-input"
              name="email"
              type="email"
              autoComplete="email"
              aria-label="Email address for live Fog Mode alerts"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="Enter your email address"
              className="h-10 flex-1 rounded-xl border border-slate-300 bg-white px-3 text-xs text-slate-900 focus:border-blue-600 focus:outline-none"
              required
            />
            <button
              type="submit"
              disabled={subBusy}
              className="rounded-xl bg-blue-600 px-4 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
            >
              {subBusy ? 'Sending...' : 'Notify Me'}
            </button>
          </form>
          {subMsg && <p className="mt-2 text-xs font-medium text-blue-700">{subMsg}</p>}
        </div>

        {/* Automatic Deadline Checks */}
        <div className="mb-5 rounded-2xl border border-slate-200 bg-slate-50/70 p-4">
          <h3 className="mb-1 flex items-center gap-2 text-sm font-bold text-slate-900">
            <Clock className="h-4 w-4 text-blue-600" /> Automatic Deadline Checks
          </h3>
          <p className="mb-3 text-xs text-slate-500">
            Background timers that re-check your trip 25 minutes before each refund deadline.
          </p>

          {schedules.length > 0 ? (
            <div className="space-y-2">
              {schedules.map((s) => {
                const info = formatFriendlySchedule(s.name, tripMap);
                return (
                  <div
                    key={s.name}
                    className="flex items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white px-3.5 py-2.5"
                  >
                    <div>
                      <div className="text-xs font-semibold text-slate-900">{info.title}</div>
                      <div className="text-[11px] text-slate-500">{info.subtitle}</div>
                    </div>
                    <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-700">
                      <CheckCircle2 className="h-3 w-3" />
                      Active
                    </span>
                  </div>
                );
              })}
            </div>
          ) : (
            <p className="text-xs text-slate-500">No upcoming deadline checks scheduled right now.</p>
          )}
        </div>

        {/* Recent Updates */}
        <div className="rounded-2xl border border-slate-200 bg-slate-50/70 p-4">
          <h3 className="mb-1 flex items-center gap-2 text-sm font-bold text-slate-900">
            <Sparkles className="h-4 w-4 text-emerald-600" /> Recent Trip Watch Updates
          </h3>
          <p className="mb-3 text-xs text-slate-500">
            Live log of background checks and alerts sent for your trips.
          </p>

          {events.length > 0 ? (
            <div className="max-h-72 space-y-2 overflow-y-auto pr-1">
              {events.map((ev, idx) => {
                const item = formatFriendlyEvent(ev, tripMap);
                return (
                  <div key={idx} className="rounded-xl border border-slate-200 bg-white p-3">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-slate-900">{item.title}</span>
                      <span className="shrink-0 text-[11px] text-slate-400">
                        {fmtIstClock(ev.created_at_iso)}
                      </span>
                    </div>
                    <p className="mt-1 text-xs text-slate-600">{item.desc}</p>
                  </div>
                );
              })}
            </div>
          ) : (
            <p className="text-xs text-slate-500">No recent updates yet.</p>
          )}
        </div>

        {/* Real-Time Indian Railways Catalog & Optional Live API Feed */}
        <div className="mt-5 rounded-2xl border border-slate-200 bg-slate-50/70 p-4">
          <div className="flex items-center justify-between gap-2">
            <h3 className="flex items-center gap-2 text-sm font-bold text-slate-900">
              <TrainFront className="h-4 w-4 text-blue-600" /> Train &amp; Station Sync
            </h3>
            <span className="rounded-full bg-blue-50 px-2.5 py-0.5 text-[11px] font-semibold text-blue-700">
              {feedMode === 'external_live_api' ? 'Live API Active' : 'Full Schedule + Clock'}
            </span>
          </div>
          <p className="mt-1 text-xs text-slate-600">
            Synced with <strong>8,990</strong> Indian stations, <strong>5,208</strong> trains, and <strong>417,080</strong> scheduled stops.
          </p>
          <button
            type="button"
            onClick={() => setShowFeedForm((v) => !v)}
            className="mt-2 text-xs font-semibold text-blue-600 hover:underline"
          >
            {showFeedForm ? 'Hide live API key settings' : 'Connect optional external live rail API key'}
          </button>

          {showFeedForm && (
            <form
              onSubmit={async (e) => {
                e.preventDefault();
                setFeedMsg('');
                try {
                  const res = await api.saveLiveSyncConfig({ api_url: apiUrl, api_key: apiKey, api_host: apiHost });
                  setFeedMode(res.mode);
                  setFeedMsg('Saved live rail feed settings!');
                  setApiKey('');
                } catch (err) {
                  setFeedMsg(`Error: ${err.message}`);
                }
              }}
              className="mt-3 space-y-2"
            >
              <input
                id="live-api-url"
                name="api_url"
                value={apiUrl}
                onChange={(e) => setApiUrl(e.target.value)}
                placeholder="Live Rail Status URL (e.g. https://.../liveTrainStatus)"
                className="h-9 w-full rounded-xl border border-slate-300 bg-white px-3 text-xs text-slate-900"
              />
              <input
                id="live-api-host"
                name="api_host"
                value={apiHost}
                onChange={(e) => setApiHost(e.target.value)}
                placeholder="Optional RapidAPI Host header"
                className="h-9 w-full rounded-xl border border-slate-300 bg-white px-3 text-xs text-slate-900"
              />
              <div className="flex gap-2">
                <input
                  id="live-api-key"
                  name="api_key"
                  type="password"
                  value={apiKey}
                  onChange={(e) => setApiKey(e.target.value)}
                  placeholder="API Key"
                  className="h-9 flex-1 rounded-xl border border-slate-300 bg-white px-3 text-xs text-slate-900"
                />
                <button
                  type="submit"
                  className="rounded-xl bg-blue-600 px-3.5 text-xs font-semibold text-white hover:bg-blue-700"
                >
                  Save
                </button>
              </div>
              {feedMsg && <p className="text-xs font-medium text-blue-700">{feedMsg}</p>}
            </form>
          )}
        </div>
      </div>
    </div>
  );
}
