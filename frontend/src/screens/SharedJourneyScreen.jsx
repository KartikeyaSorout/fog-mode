import React, { useState } from 'react';
import { ArrowLeft, Check, Copy, Link2, ShieldCheck } from 'lucide-react';
import { api } from '../api';
import './Dashboard.css';

export default function SharedJourneyScreen({
  t = {},
  lang = 'en',
  selectedTrip,
  ev,
  onBack,
}) {
  const [shareData, setShareData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [copied, setCopied] = useState(false);

  const tripId = selectedTrip?.id || 'trip-12301';
  const train = selectedTrip?.train || {};
  const leg2 = selectedTrip?.leg2 || {};

  const handleGenerate = async () => {
    setLoading(true);
    setCopied(false);
    try {
      const data = await api?.createShareLink?.(tripId);
      if (data?.share_url) {
        setShareData({ ...data, mode: 'live' });
        setLoading(false);
        return;
      }
      throw new Error('Missing share_url');
    } catch {
      const fallbackToken = `local-${Date.now().toString(36)}`;
      const expiresAt = new Date(Date.now() + 24 * 60 * 60 * 1000).toISOString();
      const origin = typeof window !== 'undefined' && window.location?.origin ? window.location.origin : '';
      setShareData({
        token: fallbackToken,
        share_url: `${origin}/s/${fallbackToken}`,
        expires_at: expiresAt,
        mode: 'offline',
      });
      setLoading(false);
    }
  };

  const handleCopy = async () => {
    if (!shareData?.share_url) return;
    try {
      await navigator.clipboard.writeText(shareData.share_url);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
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
          <span className="fog-badge-blue">
            {lang === 'hi' ? '24 घंटे का लिंक' : '24H PASS'}
          </span>
        </div>

        <h2 className="fog-card-title" style={{ marginTop: 14 }}>
          {lang === 'hi' ? 'परिवार के साथ शेयर करें' : 'Share with family'}
        </h2>
        <p className="fog-card-sub">
          {lang === 'hi'
            ? 'बिना लॉगिन के लाइव देरी और बफर स्थिति साझा करें। PNR और फोन नंबर शामिल नहीं हैं।'
            : 'Login-free live status pass. PNR and phone numbers are strictly omitted.'}
        </p>

        <div className="fog-cutoff-bar" style={{ marginTop: 12 }}>
          <ShieldCheck size={16} />
          <span>
            {`Train ${train.train_no || '12301'} → ${leg2.destination_city || 'Chandigarh'} • Risk ${
              ev?.risk_level || 'TIGHT'
            }`}
          </span>
        </div>

        <div className="fog-leg2-footer" style={{ marginTop: 16 }}>
          <button
            type="button"
            onClick={handleGenerate}
            disabled={loading}
            className="fog-btn-blue"
            style={{ width: '100%' }}
          >
            <Link2 size={15} />
            <span>
              {loading
                ? lang === 'hi'
                  ? 'लिंक बन रहा है...'
                  : 'Generating link...'
                : lang === 'hi'
                  ? '24-घंटे का शेयर लिंक बनाएं'
                  : 'Generate 24h share link'}
            </span>
          </button>
        </div>
      </div>

      {shareData && (
        <div className="fog-card">
          <div className="fog-card-top" style={{ alignItems: 'center' }}>
            <span className="fog-leg-label-blue">
              {shareData.mode === 'live' ? 'BACKEND TOKEN' : 'OFFLINE DRAFT TOKEN'}
            </span>
            <span className="fog-badge-slate">Expires in 24h</span>
          </div>

          <div
            style={{
              marginTop: 10,
              padding: '10px 12px',
              borderRadius: 12,
              background: '#f8fafc',
              border: '1px solid #e2e8f0',
              fontSize: 12,
              wordBreak: 'break-all',
              fontWeight: 600,
            }}
          >
            {shareData.share_url}
          </div>

          <div className="fog-leg2-footer" style={{ marginTop: 12 }}>
            <span className="fog-card-sub" style={{ fontSize: 11 }}>
              {`Valid until ${new Date(shareData.expires_at).toLocaleString('en-IN')}`}
            </span>
            <button type="button" onClick={handleCopy} className="fog-btn-outline">
              {copied ? <Check size={14} /> : <Copy size={14} />}
              <span>{copied ? 'Copied' : 'Copy'}</span>
            </button>
          </div>
        </div>
      )}
    </div>
  );
}