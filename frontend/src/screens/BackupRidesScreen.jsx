import React from 'react';
import { ArrowLeft, CheckCircle2, ExternalLink } from 'lucide-react';

export default function BackupRidesScreen({
  t,
  ev,
  pickedBackup,
  setPickedBackup,
  fmtTime,
  onBack,
  onOpenCompare,
  onShortlistToast,
}) {
  return (
    <section className="mx-auto flex w-full max-w-4xl flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2 px-1">
        <div>
          <button
            type="button"
            onClick={onBack}
            className="mb-1 inline-flex items-center gap-1 text-xs font-semibold text-slate-600 hover:text-slate-900"
          >
            <ArrowLeft className="h-3.5 w-3.5" /> Back to {t.liveUpdates}
          </button>
          <h1 className="font-display text-2xl font-bold text-slate-900">
            Safe Backup Rides (After You Arrive)
          </h1>
        </div>
        <span className="text-xs font-medium text-slate-600">
          Departing after {fmtTime(ev.eta_p90_iso, true)} + transfer
        </span>
      </div>

      {ev.viable_backups.length === 0 ? (
        <div className="rounded-[24px] border border-slate-200 bg-white p-6 text-sm text-slate-500">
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
                className={`flex flex-col justify-between gap-4 rounded-[24px] border bg-white p-5 shadow-sm transition ${
                  isPicked ? 'border-blue-500 ring-2 ring-blue-500/15' : 'border-slate-200/70'
                }`}
              >
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <h2 className="font-display text-base font-bold text-slate-900">
                      {b.service_name}
                    </h2>
                    <p className="mt-1 text-xs text-slate-500">
                      Leaves <strong>{fmtTime(b.departure_iso, true)}</strong> from {b.origin_hub}{' '}
                      &bull;{' '}
                      <span
                        className={b.seats_left <= 5 ? 'font-semibold text-orange-700' : ''}
                      >
                        {b.seats_left} seats left
                      </span>
                    </p>
                  </div>
                  <span className="font-display text-lg font-bold text-slate-900">
                    Rs.{b.fare_inr}
                  </span>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-3">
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
                          ? 'Likely to catch'
                          : 'Tight timing'}
                    </span>
                  </span>

                  <div className="flex items-center gap-2">
                    {b.ota_comparison && (
                      <button
                        type="button"
                        onClick={() => onOpenCompare(b)}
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
                          Rs.{b.ota_comparison.lowest_total_inr} on {b.ota_comparison.best_provider}
                        </span>
                        <ExternalLink className="h-3 w-3" />
                      </a>
                    ) : (
                      <button
                        type="button"
                        onClick={() => {
                          setPickedBackup(b.service_id);
                          onShortlistToast(b);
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
  );
}