import React, { useState } from 'react';
import { ArrowLeft, BellRing, PhoneCall, ShieldAlert, Volume2 } from 'lucide-react';
import { api } from '../api';
import './Dashboard.css';

export default function AlertsScreen({
  t = {},
  lang = 'en',
  phone = '',
  otpVerified = false,
  selectedTrip,
  ev,
  fmtTime,
  onBack,
}) {
  const [leadMinutes, setLeadMinutes] = useState(30);
  const [triggerConnect, setTriggerConnect] = useState(false);
  const [loading, setLoading] = useState(false);
  const [callResult, setCallResult] = useState(null);

  const tripId = selectedTrip?.id || 'trip-12301';
  const cutoffLabel = fmtTime ? fmtTime(ev?.refund_cutoff_iso) : ev?.refund_cutoff_iso || '--:--';
  const refundable = ev?.refundable_inr ?? selectedTrip?.leg2?.fare_inr ?? 1160;

  const playFallbackSpeech = (text) => {
    try {
      if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
        window.speechSynthesis.cancel();
        const utter = new SpeechSynthesisUtterance(text);
        utter.lang = lang === 'hi' ? 'hi-IN' : 'en-IN';
        window.speechSynthesis.speak(utter);
      }
    } catch {
      // Ignore speech errors in headless browsers
    }
  };

  const handleTestWakeup = async () => {
    setLoading(true);
    const fallbackScript =
      lang === 'hi'
        ? `रिफंड कटऑफ ${cutoffLabel} पर है। ₹${refundable} बचाने के लिए बैकअप विकल्प जांचें।`
        : `Refund cutoff is at ${cutoffLabel}. Review backup rides to protect ₹${refundable}.`;

    try {
      const res = await api.triggerWakeupCall({
        trip_id: tripId,
        phone: phone || undefined,
        lang,
        cutoff_iso: cutoffLabel,
        refundable_inr: refundable,
        lead_minutes: leadMinutes,
        trigger_connect: triggerConnect,
      });

      const script = res?.script || fallbackScript;
      setCallResult({
        engine: res?.engine || 'local-fallback',
        connectStatus: res?.connect_status || 'skipped-demo',
        script,
      });

      if (res?.audio_mp3_b64) {
        const audio = new Audio(`data:audio/mpeg;base64,${res.audio_mp3_b64}`);
        audio.play().catch(() => playFallbackSpeech(script));
      } else {
        playFallbackSpeech(script);
      }
    } catch {
      setCallResult({
        engine: 'local-fallback',
        connectStatus: 'offline-demo',
        script: fallbackScript,
      });
      playFallbackSpeech(fallbackScript);
    } finally {
      setLoading(false);
    }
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
          <span className="fog-badge-amber">
            {otpVerified && phone ? `+91 ${phone}` : t.guest || 'Guest'}
          </span>
        </div>

        <h2 className="fog-card-title" style={{ marginTop: 14 }}>
          {lang === 'hi' ? 'रिफंड कटऑफ वेक-अप कॉल' : 'Refund-cutoff wake-up call'}
        </h2>
        <p className="fog-card-sub">
          {lang === 'hi'
            ? `कटऑफ समय: ${cutoffLabel} • सुरक्षित राशि: ₹${refundable}`
            : `Cutoff at ${cutoffLabel} • Protected fare: ₹${refundable}`}
        </p>

        <div style={{ display: 'flex', gap: 8, marginTop: 14, flexWrap: 'wrap' }}>
          {[15, 30, 45].map((mins) => (
            <button
              key={mins}
              type="button"
              onClick={() => setLeadMinutes(mins)}
              className={`fog-dash-pill ${leadMinutes === mins ? 'active' : ''}`}
            >
              {lang === 'hi' ? `${mins} मिनट पहले` : `${mins}m before`}
            </button>
          ))}
        </div>

        <label
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 8,
            marginTop: 14,
            fontSize: 13,
            cursor: 'pointer',
          }}
        >
          <input
            type="checkbox"
            checked={triggerConnect}
            onChange={(e) => setTriggerConnect(e.target.checked)}
          />
          <span>
            {lang === 'hi'
              ? 'लाइव Amazon Connect कॉल प्रयास करें (यदि सक्षम हो)'
              : 'Attempt live Amazon Connect call (if enabled)'}
          </span>
        </label>

        <div className="fog-leg2-footer" style={{ marginTop: 16 }}>
          <button
            type="button"
            onClick={handleTestWakeup}
            disabled={loading}
            className="fog-btn-blue"
            style={{ width: '100%' }}
          >
            <PhoneCall size={15} />
            <span>
              {loading
                ? lang === 'hi'
                  ? 'कॉल तैयार हो रही है...'
                  : 'Preparing call...'
                : lang === 'hi'
                  ? 'डेमो वेक-अप कॉल चलाएं'
                  : 'Trigger wake-up call'}
            </span>
          </button>
        </div>
      </div>

      {callResult && (
        <div className="fog-card">
          <div className="fog-card-top" style={{ alignItems: 'center' }}>
            <span className="fog-leg-label-blue" style={{ display: 'inline-flex', gap: 6 }}>
              <Volume2 size={14} />
              <span>{callResult.engine.toUpperCase()}</span>
            </span>
            <span className="fog-badge-slate">{callResult.connectStatus}</span>
          </div>

          <div className="fog-cutoff-bar" style={{ marginTop: 10 }}>
            <BellRing size={16} />
            <span>{callResult.script}</span>
          </div>

          {callResult.engine === 'local-fallback' && (
            <p className="fog-card-sub" style={{ marginTop: 10, fontSize: 12 }}>
              <ShieldAlert size={13} style={{ verticalAlign: 'middle', marginRight: 4 }} />
              {lang === 'hi'
                ? 'ब्राउज़र ऑडियो/इन-ऐप फ़ॉलबैक सक्रिय है।'
                : 'Using browser speech / in-app audio fallback.'}
            </p>
          )}
        </div>
      )}
    </div>
  );
}