import React from 'react';
import { ArrowLeft, Copy } from 'lucide-react';

export default function SharedJourneyScreen({
  t,
  selectedTrip,
  ev,
  fmtTime,
  formatAge,
  lastSavedAt,
  onBack,
  onCopyLink,
}) {
  return (
    <section className="mx-auto w-full max-w-2xl space-y-5 rounded-[24px] border border-slate-200/80 bg-white p-6 shadow-sm md:p-8">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <button
          type="button"
          onClick={onBack}
          className="inline-flex items-center gap-1 text-xs font-semibold text-slate-600 hover:text-slate-900"
        >
          <ArrowLeft className="h-3.5 w-3.5" /> Back to {t.myJourney}
        </button>
        <span className="rounded-full bg-blue-50 px-3 py-1 text-xs font-bold text-blue-700">
          Shared journey view only
        </span>
        <button
          type="button"
          onClick={onCopyLink}
          className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
        >
          <Copy className="h-3.5 w-3.5" /> Copy link
        </button>
      </div>

      <div>
        <h1 className="font-display text-2xl font-bold text-slate-900">
          {selectedTrip.train.boarding_station} &rarr; {selectedTrip.leg2.destination_city}
        </h1>
        <p className="mt-1 text-xs text-slate-500">
          Updated {formatAge(lastSavedAt)} &bull; No ticket PNR or phone number shown. This link
          expires after the trip.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div className="rounded-2xl border border-slate-200 bg-slate-50 p-4">
          <div className="text-xs font-bold text-blue-700">LEG 1</div>
          <div className="mt-1 text-sm font-bold text-slate-900">
            Train {selectedTrip.train.train_no} &rarr; {selectedTrip.train.interchange_station}
          </div>
          <p className="mt-1 text-xs text-slate-600">
            Likely arrival around {fmtTime(ev?.eta_p50_iso)} (up to {fmtTime(ev?.eta_p90_iso)})
          </p>
        </div>
        <div className="rounded-2xl border border-slate-200 bg-slate-50 p-4">
          <div className="text-xs font-bold text-orange-700">LEG 2</div>
          <div className="mt-1 text-sm font-bold text-slate-900">
            {selectedTrip.leg2.service_id} at {fmtTime(ev?.leg2_etd_iso)}
          </div>
          <p className="mt-1 text-xs text-slate-600">
            {ev?.headline || 'Monitoring connection status'}
          </p>
        </div>
      </div>
    </section>
  );
}