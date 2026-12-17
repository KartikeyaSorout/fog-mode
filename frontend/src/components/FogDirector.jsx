import React from 'react';
import { SlidersHorizontal } from 'lucide-react';

export default function FogDirector({ trip, busy, onMutate }) {
  if (!trip) return null;

  const pills = [
    { id: 'advance_clock', label: '20 mins pass', extra: { minutes: 20 } },
    { id: 'fog_blackout', label: 'Fog blocks signal', extra: {} },
    { id: 'probe_slowdown', label: 'Ahead trains slow down', extra: { added_delay_min: 75 } },
    { id: 'seat_demand_shock', label: 'Backup seats filling fast', extra: {} },
    { id: 'leg2_delayed', label: '2nd train also late', extra: {} },
    { id: 'train_recovers', label: 'Train catches up', extra: {}, green: true },
    { id: 'assign_platforms', label: 'Cross-platform walk (PF 1 -> 16)', extra: { leg1_platform: 1, leg2_platform: 16 } },
    { id: 'toggle_pnr_link', label: trip.leg2?.pnr_linked ? 'Unlink PNR' : 'Link IRCTC PNR', extra: {} },
  ];

  return (
    <section
      aria-label="Simulate Winter Delays"
      className="flex flex-col gap-3 rounded-[20px] border border-slate-200/80 bg-[#EFF3FA] p-4 sm:flex-row sm:items-center sm:justify-between"
    >
      <div className="flex shrink-0 items-center gap-2 text-slate-700">
        <SlidersHorizontal className="h-4 w-4 text-blue-600" />
        <div>
          <span className="text-sm font-semibold text-slate-900">Simulate Winter Delays</span>
          <p className="text-[11px] text-slate-600">Try real fog scenarios</p>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        {pills.map((p) => (
          <button
            key={p.id}
            type="button"
            disabled={busy}
            onClick={() => onMutate(p.id, p.extra)}
            className={`rounded-full border px-3.5 py-1.5 text-xs font-semibold transition active:scale-95 disabled:opacity-50 ${
              p.green
                ? 'border-emerald-200 bg-emerald-50 text-emerald-800 hover:bg-emerald-100'
                : 'border-slate-200 bg-white text-slate-700 hover:border-blue-300 hover:bg-blue-50 hover:text-blue-700'
            }`}
          >
            {p.label}
          </button>
        ))}
      </div>
    </section>
  );
}
