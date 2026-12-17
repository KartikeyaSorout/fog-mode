import React from 'react';
import {
  Bell,
  ChevronDown,
  ChevronRight,
  MessageSquare,
  RefreshCw,
  Share2,
} from 'lucide-react';
import MarginTimeline from '../components/MarginTimeline';
import FogDirector from '../components/FogDirector';

export default function LiveUpdatesScreen({
  t,
  selectedTrip,
  ev,
  theme,
  VerdictIcon,
  timerPillText,
  busy,
  showMath,
  setShowMath,
  routeStops,
  fmtTime,
  onSendAlert,
  onSyncNow,
  onGoBackups,
  onCopyShareLink,
  onMutate,
}) {
  return (
    <div className="mx-auto flex w-full max-w-4xl flex-col gap-5">
      <section
        aria-label="Connection Verdict"
        className={`rounded-[24px] border p-6 shadow-sm md:p-8 ${theme.card}`}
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
              onClick={onSendAlert}
              className={`inline-flex items-center gap-2 rounded-xl px-5 py-3 text-sm font-semibold shadow-sm transition active:scale-95 disabled:opacity-50 ${theme.btn}`}
            >
              <Bell className="h-4 w-4" />
              <span>Send Alert to Email / SMS</span>
            </button>

            <button
              type="button"
              disabled={busy}
              onClick={onSyncNow}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-4 py-3 text-sm font-semibold text-slate-800 transition hover:bg-slate-50 active:scale-95 disabled:opacity-50"
            >
              <RefreshCw className={`h-4 w-4 text-blue-600 ${busy ? 'animate-spin' : ''}`} />
              <span>{t.refresh}</span>
            </button>

            <button
              type="button"
              onClick={onGoBackups}
              className="inline-flex items-center gap-1.5 rounded-xl border border-blue-200 bg-blue-50 px-4 py-3 text-sm font-semibold text-blue-700 transition hover:bg-blue-100"
            >
              <span>See backup rides ({ev.viable_backups?.length || 0})</span>
              <ChevronRight className="h-4 w-4" />
            </button>

            <button
              type="button"
              onClick={onCopyShareLink}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-4 py-3 text-sm font-semibold text-slate-800 transition hover:bg-slate-50"
            >
              <Share2 className="h-4 w-4 text-slate-600" />
              <span>{t.shareFamily}</span>
            </button>

            <button
              type="button"
              onClick={() => setShowMath((s) => !s)}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-4 py-3 text-sm font-semibold text-slate-800 transition hover:bg-slate-50"
            >
              <span>{showMath ? 'Hide Details' : 'See How We Calculated This'}</span>
              <ChevronDown
                className={`h-4 w-4 transition-transform ${showMath ? 'rotate-180' : ''}`}
              />
            </button>
          </div>

          {showMath && (
            <div className="mt-2 space-y-4 border-t border-slate-300/50 pt-4">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <div className="rounded-2xl bg-white/90 p-3.5">
                  <div className="text-xs font-semibold text-slate-500">Likely Arrival Range</div>
                  <div className="mt-1 text-base font-bold text-slate-900">
                    {fmtTime(ev.eta_p10_iso)} – {fmtTime(ev.eta_p90_iso)}
                  </div>
                  <div className="text-xs text-slate-500">
                    App showed +{ev.reported_delay_min}m; actual at least +{ev.implied_min_delay_min}m
                  </div>
                </div>

                <div className="rounded-2xl bg-white/90 p-3.5">
                  <div className="text-xs font-semibold text-slate-500">Station Transfer Needed</div>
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

              <MarginTimeline evaluation={ev} train={selectedTrip.train} leg2={selectedTrip.leg2} />

              {routeStops.length > 0 && (
                <div className="rounded-2xl border border-slate-200 bg-white/95 p-4">
                  <div className="mb-2 flex items-center justify-between">
                    <span className="text-xs font-semibold text-slate-700">
                      Actual Route Stops for Train {selectedTrip.train.train_no} ({routeStops.length}{' '}
                      stations)
                    </span>
                    <span className="text-[11px] text-slate-500">
                      Boarding: {selectedTrip.train.boarding_station} &bull; Transfer:{' '}
                      {selectedTrip.train.interchange_station}
                    </span>
                  </div>
                  <div className="flex gap-2 overflow-x-auto pb-1">
                    {routeStops.map((st) => {
                      const isBoard = st.station_code === selectedTrip.train.boarding_station;
                      const isXfer = st.station_code === selectedTrip.train.interchange_station;
                      const isNext = st.station_code === selectedTrip.train.next_station_code;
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

              {ev.sms_payload && (
                <div className="rounded-2xl border border-slate-200 bg-white/90 p-3.5">
                  <div className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-slate-700">
                    <MessageSquare className="h-3.5 w-3.5 text-emerald-600" />
                    Offline Text Alert (works on weak 2G signal &bull; {ev.sms_payload.length}/320
                    chars)
                  </div>
                  <p className="font-mono text-xs text-slate-600">{ev.sms_payload}</p>
                </div>
              )}
            </div>
          )}
        </div>
      </section>

      <FogDirector trip={selectedTrip} busy={busy} onMutate={onMutate} />
    </div>
  );
}