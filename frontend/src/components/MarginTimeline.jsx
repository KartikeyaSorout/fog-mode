import React from 'react';

function toMin(iso) {
  return new Date(iso).getTime() / 60000;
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

export default function MarginTimeline({ evaluation, train, leg2 }) {
  if (!evaluation) return null;

  const p10 = toMin(evaluation.eta_p10_iso);
  const p50 = toMin(evaluation.eta_p50_iso);
  const p90 = toMin(evaluation.eta_p90_iso);
  const xferEndP90 = p90 + evaluation.transfer_max_min;
  const leg2Etd = toMin(evaluation.leg2_etd_iso);
  const hasRealCliff =
    Boolean(evaluation.next_cutoff_iso) &&
    !evaluation.is_sunk_cost &&
    evaluation.minutes_to_cutoff !== null;
  const cutoff = hasRealCliff ? toMin(evaluation.next_cutoff_iso) : null;

  const points = [p10 - 20, xferEndP90 + 25, leg2Etd + 25];
  const cutoffInWindow = cutoff !== null && cutoff >= p10 - 150 && cutoff <= xferEndP90 + 150;
  if (cutoffInWindow) points.push(cutoff - 10, cutoff + 15);
  const minT = Math.min(...points);
  const maxT = Math.max(...points);
  const span = Math.max(30, maxT - minT);

  const x = (t) => 56 + ((t - minT) / span) * 648;

  const xP10 = x(p10);
  const xP50 = x(p50);
  const xP90 = x(p90);
  const xXferMax = x(xferEndP90);
  const xLeg2 = x(leg2Etd);
  const xCutoff = cutoffInWindow ? x(cutoff) : null;

  const barEndColor =
    evaluation.physical_state === 'BROKEN'
      ? '#DC2626'
      : evaluation.physical_state === 'AT_RISK_UNCERTAIN' || evaluation.physical_state === 'TIGHT'
        ? '#EA580C'
        : '#059669';

  return (
    <div className="rounded-2xl border border-slate-200/80 bg-white p-4">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <span className="text-xs font-semibold text-slate-700">
          Arrival Window &amp; Transfer vs. {leg2.service_id} Departure
        </span>
        <div className="flex items-center gap-3 text-[11px] text-slate-500">
          <span className="flex items-center gap-1">
            <span className="inline-block h-2.5 w-2.5 rounded-sm bg-blue-500/80" /> Train Arrival Window
          </span>
          <span className="flex items-center gap-1">
            <span className="inline-block h-2.5 w-2.5 rounded-sm bg-amber-400/70" /> + Transfer
          </span>
          <span className="flex items-center gap-1">
            <span className="inline-block h-2.5 w-0.5 bg-emerald-600" /> Next Ride Leaves
          </span>
        </div>
      </div>

      <svg viewBox="0 0 760 142" className="w-full overflow-visible">
        <defs>
          <linearGradient id="mistEtaGrad" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0%" stopColor="#2563EB" stopOpacity="0.85" />
            <stop offset="100%" stopColor={barEndColor} stopOpacity="0.9" />
          </linearGradient>
        </defs>

        <line x1="40" y1="80" x2="720" y2="80" stroke="#E2E8F0" strokeWidth="2" />

        {xCutoff !== null && (
          <g>
            <line x1={xCutoff} y1="26" x2={xCutoff} y2="112" stroke="#E11D48" strokeWidth="1.5" strokeDasharray="4 3" />
            <rect x={xCutoff - 46} y="4" width="92" height="20" rx="6" fill="#FFF1F2" stroke="#FDA4AF" />
            <text x={xCutoff} y="17" textAnchor="middle" fill="#BE123C" fontSize="10" fontWeight="600">
              Cliff {fmtTime(evaluation.next_cutoff_iso)}
            </text>
          </g>
        )}

        <rect x={xP10} y="66" width={Math.max(10, xP90 - xP10)} height="22" rx="6" fill="url(#mistEtaGrad)" />
        <rect
          x={xP90}
          y="66"
          width={Math.max(8, xXferMax - xP90)}
          height="22"
          rx="6"
          fill="#FEF3C7"
          stroke="#F59E0B"
          strokeWidth="1"
        />

        <circle cx={xP50} cy="77" r="4.5" fill="#FFFFFF" stroke="#1D4ED8" strokeWidth="2.5" />

        <text x={xP10} y="106" textAnchor="end" fill="#2563EB" fontSize="10" fontWeight="600">
          Best {fmtTime(evaluation.eta_p10_iso)}
        </text>
        <text x={xP50} y="126" textAnchor="middle" fill="#0F172A" fontSize="10.5" fontWeight="700">
          Likely {fmtTime(evaluation.eta_p50_iso)}
        </text>
        <text x={xXferMax} y="106" textAnchor="start" fill="#B45309" fontSize="10" fontWeight="600">
          Worst Ready {fmtTime(new Date(xferEndP90 * 60000).toISOString())}
        </text>

        <line x1={xLeg2} y1="40" x2={xLeg2} y2="108" stroke="#059669" strokeWidth="2.5" />
        <rect x={xLeg2 - 50} y="22" width="100" height="20" rx="6" fill="#ECFDF5" stroke="#6EE7B7" />
        <text x={xLeg2} y="35" textAnchor="middle" fill="#047857" fontSize="10" fontWeight="700">
          Leaves {fmtTime(evaluation.leg2_etd_iso)}
        </text>
      </svg>
    </div>
  );
}
