import React, { useState } from 'react';
import {
  AlertTriangle,
  ArrowLeft,
  ChevronRight,
  Clock,
  RefreshCw,
  Volume2,
  WifiOff,
} from 'lucide-react';
import { api } from '../api';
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

function computeLocalEvaluation(train, leg2, fare, newDelay) {
  const schedArr = new Date(train.scheduled_arrival_iso || '2026-12-18T10:05:00+05:30');
  const depLeg2 = new Date(leg2.departure_iso || '2026-12-18T11:50:00+05:30');
  const expArr = new Date(schedArr.getTime() + newDelay * 60000);
  const nextBuffer = Math.round((depLeg2.getTime() - expArr.getTime()) / 60000);

  let nextRisk = 'LOW';
  let nextPct = 10;
  if (nextBuffer < 0) {
    nextRisk = 'MISSED';
    nextPct = 98;
  } else if (nextBuffer < 40) {
    nextRisk = 'HIGH';
    nextPct = 78;
  } else if (nextBuffer < 75) {
    nextRisk = 'TIGHT';
    nextPct = 35;
  }

  return {
    expected_arrival_iso: expArr.toISOString(),
    delay_minutes: newDelay,
    buffer_minutes: nextBuffer,
    risk_level: nextRisk,
    risk_pct: nextPct,
    refundable_inr: fare,
  };
}

export default function LiveUpdatesScreen({
  t = {},
  lang = 'en',
  selectedTrip,
  ev,
  setEv,
  fmtTime,
  onBack,
  onGoBackups,
}) {
  const formatTime = typeof fmtTime === 'function' ? fmtTime : safeFmtTime;
  const [checking, setChecking] = useState(false);
  const [callPlayed, setCallPlayed] = useState(false);
  const [sourceMode, setSourceMode] = useState('cached'); // 'live' | 'offline' | 'cached'

  const train = selectedTrip?.train || {};
  const leg2 = selectedTrip?.leg2 || {};
  const delayMin = ev?.delay_minutes ?? 36;
  const bufferMin = ev?.buffer_minutes ?? 69;
  const bufferH = Math.floor(Math.max(bufferMin, 0) / 60);
  const bufferM = Math.max(bufferMin, 0) % 60;
  const riskLevel = ev?.risk_level || 'TIGHT';
  const riskPct = ev?.risk_pct ?? 28;
  const fare = leg2.fare_inr || ev?.refundable_inr || 1160;

  const isCritical = riskLevel === 'HIGH' || riskLevel === 'MISSED' || bufferMin < 30;

  const evaluateDelay = async (newDelay) => {
    setChecking(true);
    try {
      const tripId = selectedTrip?.id || 'trip-12301';
      const data = await api?.evaluateTrip?.(tripId, newDelay);
      const nextEv = data?.evaluation || data;

      if (nextEv && typeof nextEv === 'object' && typeof setEv === 'function') {
        setEv({
          ...ev,
          ...nextEv,
          delay_minutes: nextEv.delay_minutes ?? newDelay,
          refundable_inr: nextEv.refundable_inr ?? fare,
        });
        setSourceMode('live');
        setChecking(false);
        return;
      }
      throw new Error('Empty evaluation payload');
    } catch {
      const fallbackEv = computeLocalEvaluation(train, leg2, fare, newDelay);
      if (typeof setEv === 'function') {
        setEv({ ...ev, ...fallbackEv });
      }
      setSourceMode('offline');
      setChecking(false);
    }
  };

  const handleWakeupCall = () => {
    setCallPlayed(true);
    setTimeout(() => setCallPlayed(false), 3500);
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <div className="fog-card">
        <div className="fog-card-top" style={{ alignItems: 'center' }}>
          <button
            type="button"
            onClick={onBack}
            className="fog-btn-outline"
            style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}
          >
            <ArrowLeft size={14} />
            <span>{t.back || 'Back'}</span>
          </button>
          <span className="fog-meta-chip" style={{ marginTop: 0, gap: 6 }}>
            <WifiOff size={12} />
            <span>
              {sourceMode === 'live'
                ? lang === 'hi'
                  ? 'लाइव API सिंक'
                  : 'Live API synced'
                : lang === 'hi'
                  ? 'अंतिम सेव स्थिति'
                  : 'Last saved status'}
            </span>
          </span>
        </div>

        <div style={{ marginTop: 14 }}>
          <span className="fog-badge-blue">
            {lang === 'hi' ? 'लाइव फ़ॉग ट्रैकर' : 'LIVE FOG TRACKER'}
          </span>
          <h2 className="fog-card-title">
            Train {train.train_no || '12301'} ({train.boarding_station || 'HWH'} →{' '}
            {train.interchange_station || 'NDLS'})
          </h2>
          <p className="fog-card-sub">
            {lang === 'hi'
              ? `संभावित आगमन: ${formatTime(ev?.expected_arrival_iso || train.scheduled_arrival_iso)}`
              : `Expected arrival: ${formatTime(
                  ev?.expected_arrival_iso || train.scheduled_arrival_iso
                )} (Sched ${formatTime(train.scheduled_arrival_iso)})`}
          </p>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10, marginTop: 14 }}>
          <div style={{ background: '#f8fafc', border: '1px solid #e2e8f0', borderRadius: 14, padding: 12 }}>
            <div style={{ fontSize: 11, fontWeight: 700, color: '#64748b' }}>
              {lang === 'hi' ? 'वर्तमान देरी' : 'CURRENT DELAY'}
            </div>
            <div
              style={{
                fontSize: 22,
                fontWeight: 800,
                color: delayMin > 45 ? '#e11d48' : '#0f172a',
                marginTop: 2,
              }}
            >
              +{delayMin}m
            </div>
          </div>

          <div style={{ background: '#f8fafc', border: '1px solid #e2e8f0', borderRadius: 14, padding: 12 }}>
            <div style={{ fontSize: 11, fontWeight: 700, color: '#64748b' }}>
              {lang === 'hi' ? 'बफर समय' : 'BUFFER LEFT'}
            </div>
            <div
              style={{
                fontSize: 22,
                fontWeight: 800,
                color: isCritical ? '#b45309' : '#0f172a',
                marginTop: 2,
              }}
            >
              {bufferMin < 0 ? 'Missed' : `${bufferH}h ${String(bufferM).padStart(2, '0')}m`}
            </div>
          </div>
        </div>
      </div>

      <div className={`fog-card ${isCritical ? 'fog-card-amber' : ''}`}>
        <div className="fog-card-top" style={{ alignItems: 'center' }}>
          <span className={isCritical ? 'fog-leg-label-amber' : 'fog-leg-label-blue'}>
            {lang === 'hi' ? 'कनेक्शन जोखिम' : 'CONNECTION RISK'}
          </span>
          <span className={isCritical ? 'fog-badge-amber' : 'fog-badge-slate'}>
            {riskLevel} • {riskPct}%
          </span>
        </div>

        <div className="fog-cutoff-bar" style={{ marginTop: 12 }}>
          {isCritical ? <AlertTriangle size={16} /> : <Clock size={16} />}
          <span>
            {lang === 'hi'
              ? `₹${fare.toLocaleString('en-IN')} रिफंड कटऑफ से पहले सुरक्षित`
              : `₹${fare.toLocaleString('en-IN')} refundable before cutoff (${formatTime(
                  ev?.refund_cutoff_iso
                )})`}
          </span>
        </div>

        <div className="fog-leg2-footer">
          <button type="button" onClick={handleWakeupCall} className="fog-btn-amber">
            <Volume2 size={15} />
            <span>
              {callPlayed
                ? lang === 'hi'
                  ? 'कॉल अलर्ट बज रहा है...'
                  : 'Playing wake-up alert...'
                : lang === 'hi'
                  ? 'वेक-अप कॉल चलाएँ'
                  : 'Test wake-up call'}
            </span>
          </button>

          <button type="button" onClick={onGoBackups} className="fog-link-dark">
            <span>{t.backupRides || 'Backup rides'}</span>
            <ChevronRight size={15} />
          </button>
        </div>
      </div>

      <div className="fog-card">
        <div className="fog-card-top" style={{ alignItems: 'center', marginBottom: 10 }}>
          <span className="fog-leg-label-blue">
            {lang === 'hi' ? 'फ़ॉग देरी सिम्युलेटर (डेमो)' : 'SIMULATE FOG DELAY (DEMO)'}
          </span>
          <button
            type="button"
            onClick={() => evaluateDelay(delayMin)}
            disabled={checking}
            className="fog-btn-outline"
            style={{ display: 'inline-flex', alignItems: 'center', gap: 5, padding: '5px 10px' }}
          >
            <RefreshCw size={12} className={checking ? 'animate-spin' : ''} />
            <span>{checking ? '...' : lang === 'hi' ? 'रीफ्रेश' : 'Refresh'}</span>
          </button>
        </div>

        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          {[15, 36, 75, 120].map((m) => (
            <button
              key={m}
              type="button"
              onClick={() => evaluateDelay(m)}
              className={`fog-dash-pill ${delayMin === m ? 'active' : ''}`}
            >
              +{m}m delay
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}