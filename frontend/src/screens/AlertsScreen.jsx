import React from 'react';
import { Bell } from 'lucide-react';

export default function AlertsScreen({
  selectedTrip,
  ev,
  lastSavedAt,
  formatAge,
  busy,
  onSendAlert,
}) {
  return (
    <section className="mx-auto w-full max-w-3xl space-y-5 rounded-[24px] border border-slate-200/80 bg-white p-6 shadow-sm md:p-8">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-bold text-slate-900">Alerts &amp; Watcher Log</h1>
          <p className="text-sm text-slate-600">
            SMS, email, and voice reminders before refund windows close.
          </p>
        </div>
        <button
          type="button"
          disabled={busy}
          onClick={onSendAlert}
          className="inline-flex items-center gap-2 rounded-xl bg-blue-600 px-4 py-2.5 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
        >
          <Bell className="h-4 w-4" /> Send Test Alert
        </button>
      </div>

      <div className="space-y-2 rounded-2xl border border-slate-200 bg-slate-50 p-4 text-xs text-slate-700">
        <div className="font-bold text-slate-900">
          Watching Train {selectedTrip.train.train_no} ({selectedTrip.title})
        </div>
        <div>
          Last evaluation: {ev?.headline || 'Ready'} &bull; Updated {formatAge(lastSavedAt)}
        </div>
        {ev?.sms_payload && (
          <div className="mt-2 rounded-xl border border-slate-200 bg-white p-3 font-mono text-[11px] text-slate-600">
            {ev.sms_payload}
          </div>
        )}
      </div>
    </section>
  );
}