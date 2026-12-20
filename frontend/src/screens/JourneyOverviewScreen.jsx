import React from 'react';
import { AlertTriangle, CheckCircle2, ChevronRight, Volume2 } from 'lucide-react';
import './Dashboard.css';

const safeFmtTime = (iso) => {
  if (!iso) return '--:--';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso);
  return d.toLocaleTimeString('en-IN', {
    hour: 'numeric',
    minute: '2-digit',
    hour12: true,
  });
};

export default function JourneyOverviewScreen({
  t = {},
  selectedTrip,
  ev,
  fmtTime,
  onGoUpload,
  onGoLive,
  onGoBackups,
}) {
  const formatTime = typeof fmtTime === 'function' ? fmtTime : safeFmtTime;

  const train = selectedTrip?.train || {};
  const leg2 = selectedTrip?.leg2 || {};
  const delayMin = ev?.delay_minutes ?? 36;
  const rawBufferMin = ev?.buffer_minutes ?? 69;
  const absBuffer = Math.abs(Math.round(rawBufferMin));
  const bufferH = Math.floor(absBuffer / 60);
  const bufferM = absBuffer % 60;
  const bufferText =
    rawBufferMin < 0
      ? `Missed by ${bufferH > 0 ? `${bufferH}h ` : ''}${String(bufferM).padStart(2, '0')}m`
      : `Buffer: ${bufferH}h ${String(bufferM).padStart(2, '0')}m`;
  const riskPct = ev?.risk_pct ?? 28;
  const fare = leg2.fare_inr || ev?.refundable_inr || 1160;
  const cutoffIso = ev?.refund_cutoff_iso;
  const cutoffMinsLeft = cutoffIso ? Math.round((Date.parse(cutoffIso) - Date.now()) / 60000) : null;
  const cutoffLabel =
    cutoffMinsLeft !== null && !Number.isNaN(cutoffMinsLeft)
      ? cutoffMinsLeft > 0
        ? `Refund Cutoff • ${formatTime(cutoffIso)} (${cutoffMinsLeft}m left)`
        : `Refund Cutoff passed (${formatTime(cutoffIso)})`
      : `Refund Cutoff • ${formatTime(cutoffIso)}`;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <div className="fog-card">
        <div className="fog-card-top">
          <div>
            <span className="fog-badge-blue">{t.myJourney || 'MY JOURNEY'}</span>
            <h2 className="fog-card-title">{selectedTrip?.title}</h2>
            <p className="fog-card-sub">
              {t.tapLegHint || 'Tap either leg to inspect live updates or backup rides.'}
            </p>
          </div>
          <div className="fog-hero-actions">
            <button type="button" onClick={onGoUpload} className="fog-btn-outline">
              {t.uploadTicket || 'Upload ticket'}
            </button>
            <button type="button" onClick={onGoLive} className="fog-btn-blue">
              <span>{t.liveUpdates || 'See live updates'}</span>
              <ChevronRight size={14} />
            </button>
          </div>
        </div>
      </div>

      <button type="button" onClick={onGoLive} className="fog-card fog-leg-btn">
        <div className="fog-card-top" style={{ alignItems: 'center' }}>
          <span className="fog-leg-label-blue">{t.leg1Title || 'LEG 1 • FIRST TRAIN'}</span>
          <span className="fog-badge-slate">Train {train.train_no || '12301'}</span>
        </div>
        <div className="fog-leg-route">
          {train.boarding_station || 'HWH'} → {train.interchange_station || 'NDLS'}
        </div>
        <p className="fog-card-sub">
          {t.likelyArrival || 'Likely arrival around'}{' '}
          <strong>{formatTime(ev?.expected_arrival_iso || train.scheduled_arrival_iso)}</strong>{' '}
          (Sched {formatTime(train.scheduled_arrival_iso)})
        </p>
        <div className="fog-meta-chip">
          Delay: {delayMin}m • {bufferText}
        </div>
      </button>

      <div className="fog-card fog-card-amber">
        <div className="fog-card-top" style={{ alignItems: 'center' }}>
          <span className="fog-leg-label-amber">{t.leg2Title || 'LEG 2 • NEXT RIDE'}</span>
          <span className="fog-badge-amber">Rs. {fare.toLocaleString('en-IN')}</span>
        </div>
        <div className="fog-leg-route">
          {leg2.service_id || 'VOLVO-2330'} → {leg2.destination_city || 'Chandigarh'}
        </div>
        <p className="fog-card-sub">
          {t.departs || 'Departs'} <strong>{formatTime(leg2.departure_iso)}</strong> •{' '}
          <strong>{ev?.risk_level || 'TIGHT'}</strong> ({riskPct}% risk)
        </p>

        <div className="fog-cutoff-bar">
          <AlertTriangle size={16} />
          <span>{cutoffLabel}</span>
        </div>

        <div className="fog-leg2-footer">
          <button type="button" onClick={onGoLive} className="fog-btn-amber">
            <Volume2 size={15} />
            <span>Wake-up call</span>
          </button>
          <button type="button" onClick={onGoBackups} className="fog-link-dark">
            <span>{t.backupRides || 'See backup rides'}</span>
            <ChevronRight size={15} />
          </button>
        </div>
      </div>

      <div className="fog-savings-banner">
        <CheckCircle2 size={18} />
        <span>₹{fare.toLocaleString('en-IN')} Protected / Refundable before boarding</span>
      </div>
    </div>
  );
}