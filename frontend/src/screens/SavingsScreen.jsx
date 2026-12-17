import React from 'react';
import { IndianRupee, Share2 } from 'lucide-react';

export default function SavingsScreen({
  t,
  ev,
  currentSavingsInr,
  lastSavedAt,
  formatAge,
  onLockInSavings,
  onCopyShareLink,
  onNewJourney,
}) {
  return (
    <section className="mx-auto w-full max-w-3xl space-y-5 rounded-[24px] border border-slate-200/80 bg-white p-6 shadow-sm md:p-8">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="font-display text-2xl font-bold text-slate-900">
          {t.moneySaved} &amp; Trip Summary
        </h1>
        <span className="rounded-full bg-slate-100 px-3 py-1 text-xs font-semibold text-slate-600">
          Last saved {formatAge(lastSavedAt)}
        </span>
      </div>

      <div className="rounded-2xl border border-emerald-200 bg-emerald-50/80 p-6">
        <div className="flex items-center gap-2 text-xs font-bold uppercase text-emerald-800">
          <IndianRupee className="h-4 w-4" /> Protected / Saved Amount
        </div>
        <div className="mt-2 font-display text-3xl font-extrabold text-emerald-900">
          Rs.{currentSavingsInr}
        </div>
        <p className="mt-1 text-sm text-emerald-800">
          {ev?.next_cutoff_label
            ? `Cutoff window: ${ev.next_cutoff_label}`
            : 'Acting before refund cutoffs prevents lost fares on fog-delayed legs.'}
        </p>
        <button
          type="button"
          onClick={onLockInSavings}
          className="mt-4 rounded-xl bg-emerald-700 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-800"
        >
          Lock in Rs.{currentSavingsInr} saved
        </button>
      </div>

      <div className="flex flex-wrap gap-3">
        <button
          type="button"
          onClick={onCopyShareLink}
          className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-4 py-2.5 text-xs font-semibold text-slate-800 hover:bg-slate-50"
        >
          <Share2 className="h-4 w-4 text-blue-600" /> {t.shareFamily}
        </button>
        <button
          type="button"
          onClick={onNewJourney}
          className="rounded-xl bg-blue-600 px-4 py-2.5 text-xs font-semibold text-white hover:bg-blue-700"
        >
          {t.newJourney}
        </button>
      </div>
    </section>
  );
}