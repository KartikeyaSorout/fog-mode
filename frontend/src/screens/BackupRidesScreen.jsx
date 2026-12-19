import React, { useEffect, useState } from 'react';
import { ArrowLeft, Bus, CheckCircle2, RefreshCw, ShieldCheck, Train } from 'lucide-react';
import { api } from '../api';
import './Dashboard.css';

const FALLBACK_BACKUPS = [
  {
    id: 'bk-1',
    type: 'bus',
    operator: 'RSRTC / NueGo AC Sleeper',
    service: 'VOLVO-2410',
    departs: '2026-12-18T13:15:00+05:30',
    arrives: '2026-12-18T18:10:00+05:30',
    fare_inr: 980,
    seats: 6,
    tag: 'Best Buffer',
  },
  {
    id: 'bk-2',
    type: 'train',
    operator: 'Indian Railways',
    service: '12011 Kalka Shatabdi',
    departs: '2026-12-18T14:00:00+05:30',
    arrives: '2026-12-18T17:30:00+05:30',
    fare_inr: 1120,
    seats: 11,
    tag: 'Fastest',
  },
  {
    id: 'bk-3',
    type: 'bus',
    operator: 'Himachal Volvo Express',
    service: 'HRTC-1905',
    departs: '2026-12-18T15:00:00+05:30',
    arrives: '2026-12-18T20:05:00+05:30',
    fare_inr: 890,
    seats: 4,
    tag: 'Lowest Fare',
  },
];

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

export default function BackupRidesScreen({
  t = {},
  lang = 'en',
  selectedTrip,
  ev,
  fmtTime,
  onBack,
}) {
  const formatTime = typeof fmtTime === 'function' ? fmtTime : safeFmtTime;
  const [options, setOptions] = useState(FALLBACK_BACKUPS);
  const [selectedId, setSelectedId] = useState(null);
  const [loading, setLoading] = useState(false);

  const leg2 = selectedTrip?.leg2 || {};
  const originalFare = leg2.fare_inr || ev?.refundable_inr || 1160;
  const dest = leg2.destination_city || 'Chandigarh';

  const loadBackups = async () => {
    setLoading(true);
    try {
      const tripId = selectedTrip?.id || 'trip-12301';
      const data = await api?.getBackups?.(tripId);
      const list = Array.isArray(data) ? data : data?.backups || data?.rides || [];
      if (list.length > 0) {
        setOptions(list);
      } else {
        setOptions(FALLBACK_BACKUPS);
      }
    } catch {
      setOptions(FALLBACK_BACKUPS);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    let active = true;
    const run = async () => {
      setLoading(true);
      try {
        const tripId = selectedTrip?.id || 'trip-12301';
        const data = await api?.getBackups?.(tripId);
        const list = Array.isArray(data) ? data : data?.backups || data?.rides || [];
        if (active && list.length > 0) {
          setOptions(list);
        }
      } catch {
        if (active) setOptions(FALLBACK_BACKUPS);
      } finally {
        if (active) setLoading(false);
      }
    };
    run();
    return () => {
      active = false;
    };
  }, [selectedTrip?.id]);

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

          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <button
              type="button"
              onClick={loadBackups}
              disabled={loading}
              className="fog-btn-outline"
              style={{ display: 'inline-flex', alignItems: 'center', gap: 5, padding: '6px 10px' }}
            >
              <RefreshCw size={12} className={loading ? 'animate-spin' : ''} />
              <span>{lang === 'hi' ? 'अपडेट' : 'Sync'}</span>
            </button>
            <span className="fog-badge-blue">
              {lang === 'hi' ? 'सुरक्षित विकल्प' : 'SAFE BACKUPS'}
            </span>
          </div>
        </div>

        <h2 className="fog-card-title" style={{ marginTop: 14 }}>
          {lang === 'hi' ? `${dest} के लिए बैकअप सवारी` : `Backup rides to ${dest}`}
        </h2>
        <p className="fog-card-sub">
          {lang === 'hi'
            ? `वर्तमान ₹${originalFare.toLocaleString('en-IN')} टिकट रद्द करें और बिना रिस्क के अगली सवारी पकड़ें।`
            : `Cancel your current ₹${originalFare.toLocaleString('en-IN')} leg before cutoff and switch cleanly.`}
        </p>
      </div>

      {options.map((opt, index) => {
        const optId = opt.id || `bk-${index}`;
        const isPicked = selectedId === optId;
        const fare = Number(opt.fare_inr ?? opt.fare ?? 980);
        return (
          <div
            key={optId}
            className="fog-card"
            style={{
              borderColor: isPicked ? '#2563eb' : '#e2e8f0',
              background: isPicked ? '#eff6ff' : '#ffffff',
            }}
          >
            <div className="fog-card-top" style={{ alignItems: 'center' }}>
              <span
                className="fog-leg-label-blue"
                style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}
              >
                {opt.type === 'train' ? <Train size={14} /> : <Bus size={14} />}
                <span>{opt.service || opt.service_id || 'BACKUP'}</span>
              </span>
              <span className="fog-badge-slate">{opt.tag || 'Recommended'}</span>
            </div>

            <div className="fog-leg-route" style={{ fontSize: 17, marginTop: 8 }}>
              {opt.operator || 'Partner Operator'}
            </div>

            <p className="fog-card-sub">
              {lang === 'hi' ? 'प्रस्थान' : 'Departs'}{' '}
              <strong>{formatTime(opt.departs || opt.departure_iso)}</strong> →{' '}
              {formatTime(opt.arrives || opt.arrival_iso)} • {opt.seats ?? 5}{' '}
              {lang === 'hi' ? 'सीटें बचीं' : 'seats left'}
            </p>

            <div className="fog-leg2-footer" style={{ marginTop: 14 }}>
              <span style={{ fontSize: 16, fontWeight: 800, color: '#0f172a' }}>
                Rs. {fare.toLocaleString('en-IN')}
              </span>
              <button
                type="button"
                onClick={() => setSelectedId(optId)}
                className={isPicked ? 'fog-btn-outline' : 'fog-btn-blue'}
              >
                {isPicked ? (
                  <>
                    <CheckCircle2 size={14} />
                    <span>{lang === 'hi' ? 'चुना गया' : 'Selected'}</span>
                  </>
                ) : (
                  <span>{lang === 'hi' ? 'यह चुनें' : 'Hold backup'}</span>
                )}
              </button>
            </div>
          </div>
        );
      })}

      <div className="fog-savings-banner">
        <ShieldCheck size={18} />
        <span>
          {lang === 'hi'
            ? `ऑटो-बैकअप योजना सक्रिय • ₹${originalFare.toLocaleString('en-IN')} तक की सुरक्षा`
            : `Auto-rescue ready • Up to ₹${originalFare.toLocaleString('en-IN')} protected`}
        </span>
      </div>
    </div>
  );
}