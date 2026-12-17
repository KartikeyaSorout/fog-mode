import React from 'react';
import { ChevronRight } from 'lucide-react';

export default function JourneyOverviewScreen({
  t,
  selectedTrip,
  ev,
  fmtTime,
  onGoUpload,
  onGoLive,
  onGoBackups,
}) {
  return (
    <section className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-[24px] border border-slate-200/80 bg-white p-6 shadow-sm">
        <div>
          <div className="text-xs font-bold uppercase tracking-wider text-blue-600">
            {t.myJourney}
          </div>
          <h1 className="mt-1 font-display text-2xl font-bold text-slate-900">
            {selectedTrip.title}
          </h1>
          <p className="mt-0.5 text-xs text-slate-500">
            Tap either leg to inspect live updates or backup rides.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={onGoUpload}
            className="rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-100"
          >
            {t.uploadTicket}
          </button>
          <button
            type="button"
            onClick={onGoLive}
            className="inline-flex items-center gap-1 rounded-xl bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-700"
          >
            <span>{t.liveUpdates}</span>
            <ChevronRight className="h-4 w-4" />
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <div
          onClick={onGoLive}
          className="cursor-pointer rounded-[24px] border border-slate-200/80 bg-white p-6 shadow-sm transition hover:border-blue-300"
        >
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold uppercase text-blue-700">Leg 1 • First Train</span>
            <span className="rounded-full bg-blue-50 px-2.5 py-0.5 text-[11px] font-semibold text-blue-700">
              Train {selectedTrip.train.train_no}
            </span>
          </div>
          <div className="mt-3 font-display text-xl font-bold text-slate-900">
            {selectedTrip.train.boarding_station} &rarr; {selectedTrip.train.interchange_station}
          </div>
          <p className="mt-1.5 text-sm text-slate-600">
            Likely arrival around <strong>{fmtTime(ev.eta_p50_iso)}</strong> (Sched{' '}
            {fmtTime(selectedTrip.train.scheduled_arrival_iso)})
          </p>
        </div>

        <div
          onClick={onGoBackups}
          className="cursor-pointer rounded-[24px] border border-slate-200/80 bg-white p-6 shadow-sm transition hover:border-orange-300"
        >
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold uppercase text-orange-700">Leg 2 • Next Ride</span>
            <span className="rounded-full bg-orange-50 px-2.5 py-0.5 text-[11px] font-semibold text-orange-800">
              Rs.{selectedTrip.leg2.fare_inr}
            </span>
          </div>
          <div className="mt-3 font-display text-xl font-bold text-slate-900">
            {selectedTrip.leg2.service_id} &rarr; {selectedTrip.leg2.destination_city}
          </div>
          <p className="mt-1.5 text-sm text-slate-600">
            Departs <strong>{fmtTime(ev.leg2_etd_iso, true)}</strong> &bull; {ev.headline}
          </p>
        </div>
      </div>
    </section>
  );
}