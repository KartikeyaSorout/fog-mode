import React, { useMemo } from 'react';
import { ArrowLeft, IndianRupee, ShieldCheck, Sparkles, TrendingUp } from 'lucide-react';
import './Dashboard.css';

export default function SavingsScreen({
  t = {},
  lang = 'en',
  selectedTrip,
  ev,
  fmtTime,
  onBack,
}) {
  const summary = useMemo(() => {
    const leg2Fare = Number(selectedTrip?.leg2?.fare_inr ?? 1160);
    const protectedFare = Number(ev?.refundable_inr ?? leg2Fare ?? 1160);
    const riskLevel = String(ev?.risk_level || 'LOW').toUpperCase();
    const delayMinutes = Number(ev?.delay_minutes ?? 0);
    const bufferMinutes = Number(ev?.buffer_minutes ?? 0);

    // Estimated last-minute rebooking cost when fog/delay hits
    const isLowRisk = riskLevel === 'LOW' && delayMinutes <= 15;
    const surgeMultiplier =
      riskLevel === 'MISSED' ? 1.45 : riskLevel === 'HIGH' ? 1.32 : riskLevel === 'TIGHT' ? 1.18 : 1.0;

    const estimatedRebookingFare = isLowRisk
      ? leg2Fare
      : Math.max(leg2Fare, Math.round((leg2Fare * surgeMultiplier) / 10) * 10);

    // Backup fare reference (matches RSRTC/NueGo sleeper demo pricing)
    const backupFare = Math.max(780, Math.round(leg2Fare * 0.85));
    const backupSavings = isLowRisk ? 0 : Math.max(0, estimatedRebookingFare - backupFare);
    const totalProtectedAndSaved = isLowRisk
      ? protectedFare
      : protectedFare + backupSavings;

    return {
      leg2Fare,
      protectedFare,
      riskLevel,
      delayMinutes,
      bufferMinutes,
      isLowRisk,
      estimatedRebookingFare,
      backupFare,
      backupSavings,
      totalProtectedAndSaved,
    };
  }, [selectedTrip, ev]);

  const cutoffLabel = fmtTime
    ? fmtTime(ev?.refund_cutoff_iso)
    : ev?.refund_cutoff_iso || '--:--';

  const copy = {
    title: lang === 'hi' ? 'बचाए गए पैसे' : 'Money saved',
    subtitle:
      lang === 'hi'
        ? 'सक्रिय यात्रा, देरी जोखिम और रिफंड कटऑफ के आधार पर लाइव गणना'
        : 'Live calculation from your active trip, delay risk, and refund cutoff',
    totalLabel: lang === 'hi' ? 'कुल सुरक्षित / संभावित बचत' : 'Total protected value',
    protectedFare: lang === 'hi' ? 'सुरक्षित किराया (रिफंड योग्य)' : 'Protected fare (refundable)',
    backupSavings: lang === 'hi' ? 'अनुमानित बैकअप बचत' : 'Estimated backup savings',
    rebookingRef: lang === 'hi' ? 'अनुमानित अंतिम समय किराया' : 'Est. last-minute rebooking',
    backupRef: lang === 'hi' ? 'बैकअप बस/ट्रेन संदर्भ' : 'Backup ride reference',
    lowRiskNote:
      lang === 'hi'
        ? 'जोखिम LOW है, इसलिए बैकअप बचत ₹0 दिखाई गई है — आपका मूल कनेक्शन सुरक्षित है।'
        : 'Risk is LOW, so backup savings are ₹0 — your original connection looks safe.',
    activeRiskNote:
      lang === 'hi'
        ? `जोखिम ${summary.riskLevel} (${summary.delayMinutes} मि. देरी, ${summary.bufferMinutes} मि. बफर) • कटऑफ ${cutoffLabel}`
        : `Risk ${summary.riskLevel} (${summary.delayMinutes}m delay, ${summary.bufferMinutes}m buffer) • Cutoff ${cutoffLabel}`,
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
            <span>{t.back || (lang === 'hi' ? 'पीछे' : 'Back')}</span>
          </button>
          <span className={summary.isLowRisk ? 'fog-badge-slate' : 'fog-badge-blue'}>
            {summary.riskLevel}
          </span>
        </div>

        <h2 className="fog-card-title" style={{ marginTop: 14 }}>
          {copy.title}
        </h2>
        <p className="fog-card-sub">{copy.subtitle}</p>

        <div
          style={{
            marginTop: 14,
            padding: 16,
            borderRadius: 16,
            background: '#eff6ff',
            border: '1px solid #bfdbfe',
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            gap: 12,
          }}
        >
          <div>
            <div style={{ fontSize: 12, color: '#1d4ed8', fontWeight: 600 }}>
              {copy.totalLabel}
            </div>
            <div
              style={{
                fontSize: 28,
                fontWeight: 700,
                color: '#0f172a',
                display: 'flex',
                alignItems: 'center',
                gap: 2,
                marginTop: 4,
              }}
            >
              <IndianRupee size={24} />
              <span>{summary.totalProtectedAndSaved.toLocaleString('en-IN')}</span>
            </div>
          </div>
          <Sparkles size={26} color="#2563eb" />
        </div>

        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))',
            gap: 10,
            marginTop: 14,
          }}
        >
          <div className="fog-card" style={{ padding: 12, background: '#f8fafc' }}>
            <div style={{ fontSize: 12, color: '#475569' }}>{copy.protectedFare}</div>
            <div style={{ fontSize: 20, fontWeight: 700, marginTop: 4 }}>
              ₹{summary.protectedFare.toLocaleString('en-IN')}
            </div>
          </div>

          <div className="fog-card" style={{ padding: 12, background: '#f8fafc' }}>
            <div style={{ fontSize: 12, color: '#475569' }}>{copy.backupSavings}</div>
            <div style={{ fontSize: 20, fontWeight: 700, marginTop: 4 }}>
              ₹{summary.backupSavings.toLocaleString('en-IN')}
            </div>
          </div>
        </div>

        <div className="fog-cutoff-bar" style={{ marginTop: 14 }}>
          {summary.isLowRisk ? <ShieldCheck size={16} /> : <TrendingUp size={16} />}
          <span>{summary.isLowRisk ? copy.lowRiskNote : copy.activeRiskNote}</span>
        </div>

        <div
          style={{
            marginTop: 12,
            display: 'flex',
            justifyContent: 'space-between',
            flexWrap: 'wrap',
            gap: 8,
            fontSize: 12,
            color: '#475569',
          }}
        >
          <span>
            {copy.rebookingRef}: <strong>₹{summary.estimatedRebookingFare.toLocaleString('en-IN')}</strong>
          </span>
          <span>
            {copy.backupRef}: <strong>₹{summary.backupFare.toLocaleString('en-IN')}</strong>
          </span>
        </div>
      </div>
    </div>
  );
}