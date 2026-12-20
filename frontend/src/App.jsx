import React, { useEffect, useState } from 'react';
import { CloudFog } from 'lucide-react';
import { api, normalizeEvaluation, normalizeTrip } from './api';
import './screens/Dashboard.css';
import ErrorBoundary from './components/ErrorBoundary';
import LanguagePhoneScreen from './screens/LanguagePhoneScreen';
import OtpScreen from './screens/OtpScreen';
import JourneyOverviewScreen from './screens/JourneyOverviewScreen';
import LiveUpdatesScreen from './screens/LiveUpdatesScreen';
import BackupRidesScreen from './screens/BackupRidesScreen';
import UploadTicketScreen from './screens/UploadTicketScreen';
import AlertsScreen from './screens/AlertsScreen';
import SavingsScreen from './screens/SavingsScreen';
import SharedJourneyScreen from './screens/SharedJourneyScreen';

const STORAGE_KEY = 'fog_mode_snapshot_v1';

const COPY = {
  en: {
    tagline: 'Winter Connection Guard',
    myJourney: 'My journey',
    liveUpdates: 'See live updates',
    backupRides: 'Backup rides',
    uploadTicket: 'Upload ticket',
    alerts: 'Alerts',
    moneySaved: 'Money saved',
    shareFamily: 'Share with family',
    back: 'Back',
    sendCode: 'Send code',
    mobileSub: 'We will text you a 6-digit code for refund cutoff alerts.',
    invalidMobile: 'Please enter a valid 10-digit mobile number.',
    changeNumber: 'Change number',
    enterCode: 'Enter the code',
    sentTo: 'Sent to +91',
    otpLengthErr: 'Enter the 6-digit code.',
    verifyContinue: 'Verify and continue',
    resendIn: 'Resend OTP in',
    resendNow: 'Resend OTP',
    guest: 'Guest',
    tapLegHint: 'Tap either leg to inspect live updates or backup rides.',
    leg1Title: 'LEG 1 • FIRST TRAIN',
    leg2Title: 'LEG 2 • NEXT RIDE',
    likelyArrival: 'Likely arrival around',
    departs: 'Departs',
  },
  hi: {
    tagline: 'विंटर कनेक्शन गार्ड',
    myJourney: 'मेरी यात्रा',
    liveUpdates: 'लाइव अपडेट देखें',
    backupRides: 'बैकअप सवारी',
    uploadTicket: 'टिकट अपलोड करें',
    alerts: 'अलर्ट',
    moneySaved: 'बचाए गए पैसे',
    shareFamily: 'परिवार के साथ शेयर करें',
    back: 'पीछे',
    sendCode: 'कोड भेजें',
    mobileSub: 'रिफंड कटऑफ अलर्ट के लिए हम आपको 6-अंकों का कोड भेजेंगे।',
    invalidMobile: 'कृपया सही 10-अंकों का मोबाइल नंबर डालें।',
    changeNumber: 'नंबर बदलें',
    enterCode: 'कोड दर्ज करें',
    sentTo: 'भेजा गया +91',
    otpLengthErr: 'कृपया 6-अंकों का कोड दर्ज करें।',
    verifyContinue: 'सत्यापित करें और आगे बढ़ें',
    resendIn: 'OTP फिर से भेजें',
    resendNow: 'OTP दोबारा भेजें',
    guest: 'अतिथि',
    tapLegHint: 'लाइव अपडेट या बैकअप सवारी देखने के लिए किसी भी लेग पर टैप करें।',
    leg1Title: 'लेग 1 • पहली ट्रेन',
    leg2Title: 'लेग 2 • अगली सवारी',
    likelyArrival: 'संभावित आगमन समय',
    departs: 'प्रस्थान समय',
  },
};

const VIEW_TABS = [
  { id: 'overview', key: 'myJourney' },
  { id: 'live', key: 'liveUpdates' },
  { id: 'backups', key: 'backupRides' },
  { id: 'upload', key: 'uploadTicket' },
  { id: 'alerts', key: 'alerts' },
  { id: 'savings', key: 'moneySaved' },
  { id: 'shared', key: 'shareFamily' },
];

const FALLBACK_TRIP = {
  id: 'trip-12301',
  title: '12301 (HWH → NDLS) → VOLVO-2330 (Chandigarh)',
  train: {
    train_no: '12301',
    boarding_station: 'HWH',
    interchange_station: 'NDLS',
    scheduled_arrival_iso: '2026-12-18T10:05:00+05:30',
  },
  leg2: {
    service_id: 'VOLVO-2330',
    destination_city: 'Chandigarh',
    departure_iso: '2026-12-18T11:50:00+05:30',
    fare_inr: 1160,
  },
};

const DEFAULT_EV = {
  expected_arrival_iso: '2026-12-18T10:41:00+05:30',
  delay_minutes: 36,
  buffer_minutes: 69,
  risk_level: 'TIGHT',
  risk_pct: 28,
  refund_cutoff_iso: '2026-12-18T11:20:00+05:30',
  refundable_inr: 1160,
};

const fmtTime = (iso) => {
  if (!iso) return '--:--';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso);
  return d.toLocaleTimeString('en-IN', {
    hour: 'numeric',
    minute: '2-digit',
    hour12: true,
  });
};

export default function App() {
  const [lang, setLang] = useState('en');
  const [view, setView] = useState('language');
  const [phone, setPhone] = useState('');
  const [otpInput, setOtpInput] = useState('');
  const [generatedOtp, setGeneratedOtp] = useState('123456');
  const [otpVerified, setOtpVerified] = useState(false);

  const [trips, setTrips] = useState([FALLBACK_TRIP]);
  const [selectedTripId, setSelectedTripId] = useState(FALLBACK_TRIP.id);
  const [ev, setEv] = useState(DEFAULT_EV);
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState('');
  const [boundaryKey, setBoundaryKey] = useState(0);

  const t = COPY[lang] || COPY.en;
  const selectedTrip = trips.find((tr) => tr.id === selectedTripId) || trips[0] || FALLBACK_TRIP;
  const isAuthScreen = view === 'language' || view === 'phone' || view === 'otp';

  const showToast = (msg) => {
    setToast(msg);
    setTimeout(() => setToast(''), 3200);
  };

  useEffect(() => {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return;
      const saved = JSON.parse(raw);
      if (Array.isArray(saved.trips) && saved.trips.length > 0) {
        const normalized = saved.trips.map(normalizeTrip);
        setTrips(normalized);
        const nextId = saved.selectedTripId && normalized.some((tr) => tr.id === saved.selectedTripId)
          ? saved.selectedTripId
          : normalized[0].id;
        setSelectedTripId(nextId);
        const chosen = normalized.find((tr) => tr.id === nextId) || normalized[0];
        setEv(chosen?.evaluation || saved.ev || DEFAULT_EV);
      } else if (saved.ev) {
        setEv(saved.ev);
      }
    } catch {
      // Ignore malformed storage
    }
  }, []);

  useEffect(() => {
    try {
      localStorage.setItem(
        STORAGE_KEY,
        JSON.stringify({
          trips,
          selectedTripId,
          ev,
          savedAt: new Date().toISOString(),
        })
      );
    } catch {
      // Ignore quota errors
    }
  }, [trips, selectedTripId, ev]);

  useEffect(() => {
    let mounted = true;
    const loadTrips = async () => {
      try {
        if (api?.listTrips) {
          const data = await api.listTrips();
          const rawList = Array.isArray(data) ? data : data?.trips || [];
          const list = rawList.map(normalizeTrip);
          if (mounted && list.length > 0) {
            setTrips(list);
            setSelectedTripId((prev) => {
              const target = list.find((tr) => tr.id === prev) || list[0];
              if (target?.evaluation) setEv(target.evaluation);
              return target.id;
            });
          }
        }
      } catch {
        // Keep fallback or cached snapshot when running offline
      }
    };
    loadTrips();
    return () => {
      mounted = false;
    };
  }, []);

  const handleSelectTrip = (nextId) => {
    setSelectedTripId(nextId);
    const chosen = trips.find((tr) => tr.id === nextId);
    if (chosen) {
      setEv(normalizeEvaluation(chosen.evaluation, chosen));
    }
  };

  const handleUpdateEv = (nextEv) => {
    const normalizedEv = normalizeEvaluation(nextEv, selectedTrip);
    setEv(normalizedEv);
    setTrips((prev) =>
      prev.map((tr) => (tr.id === selectedTrip.id ? { ...tr, evaluation: normalizedEv } : tr))
    );
  };

  const handleSendOtp = async (cleanDigits) => {
    setBusy(true);
    setPhone(cleanDigits);
    setOtpInput('');
    let nextOtp = '123456';
    try {
      if (api?.sendOtp) {
        const res = await api.sendOtp(cleanDigits);
        if (res?.otp) nextOtp = String(res.otp);
      }
    } catch {
      nextOtp = '123456';
    } finally {
      setGeneratedOtp(nextOtp);
      setBusy(false);
      setView('otp');
      showToast(
        lang === 'hi'
          ? `+91 ${cleanDigits} पर कोड भेजा गया (डेमो OTP: ${nextOtp})`
          : `Code sent to +91 ${cleanDigits} (Demo OTP: ${nextOtp})`
      );
    }
  };

  const handleVerifyOtp = () => {
    setOtpVerified(true);
    setView('overview');
    showToast(
      lang === 'hi'
        ? phone
          ? `मोबाइल +91 ${phone} अलर्ट के लिए सत्यापित हुआ।`
          : 'अतिथि मोड में आगे बढ़ गए।'
        : phone
          ? `Mobile +91 ${phone} verified for alerts.`
          : 'Continuing as Guest.'
    );
  };

  const handleBoundaryReset = () => {
    setBoundaryKey((k) => k + 1);
    setView('overview');
  };

  const content = isAuthScreen ? (
    <>
      {view === 'otp' ? (
        <OtpScreen
          t={t}
          lang={lang}
          phone={phone}
          otpInput={otpInput}
          setOtpInput={setOtpInput}
          expectedOtp={generatedOtp}
          onChangeNumber={() => setView('language')}
          onResend={() => handleSendOtp(phone)}
          onVerify={handleVerifyOtp}
        />
      ) : (
        <LanguagePhoneScreen
          t={t}
          lang={lang}
          setLang={setLang}
          phone={phone}
          setPhone={setPhone}
          busy={busy}
          onSendCode={handleSendOtp}
        />
      )}
      {toast && <div className="fog-toast">{toast}</div>}
    </>
  ) : (
    <div className="fog-dash-page">
      <div className="fog-dash-frame">
        <header className="fog-dash-header">
          <div className="fog-dash-logo">
            <CloudFog size={22} />
          </div>
          <div>
            <h1 className="fog-dash-title">Fog Mode</h1>
            <p className="fog-dash-sub">{t.tagline}</p>
          </div>
        </header>

        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <select
            value={selectedTripId}
            onChange={(e) => handleSelectTrip(e.target.value)}
            className="fog-trip-select"
            style={{ flex: 1 }}
          >
            {trips.map((tr) => (
              <option key={tr.id} value={tr.id}>
                {tr.title}
              </option>
            ))}
          </select>
          <button
            type="button"
            onClick={() => setView('upload')}
            className="fog-btn-blue"
            style={{ whiteSpace: 'nowrap', height: 42, padding: '0 14px' }}
          >
            + {lang === 'hi' ? 'ट्रेन चुनें' : 'Add Train'}
          </button>
        </div>

        <nav className="fog-dash-nav">
          {VIEW_TABS.map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setView(tab.id)}
              className={`fog-dash-pill ${view === tab.id ? 'active' : ''}`}
            >
              {t[tab.key]}
            </button>
          ))}
        </nav>

        <main>
          {view === 'overview' ? (
            <JourneyOverviewScreen
              t={t}
              lang={lang}
              selectedTrip={selectedTrip}
              ev={ev || DEFAULT_EV}
              fmtTime={fmtTime}
              onGoUpload={() => setView('upload')}
              onGoLive={() => setView('live')}
              onGoBackups={() => setView('backups')}
            />
          ) : view === 'live' ? (
            <LiveUpdatesScreen
              t={t}
              lang={lang}
              selectedTrip={selectedTrip}
              ev={ev || DEFAULT_EV}
              setEv={handleUpdateEv}
              fmtTime={fmtTime}
              onBack={() => setView('overview')}
              onGoBackups={() => setView('backups')}
            />
          ) : view === 'backups' ? (
            <BackupRidesScreen
              t={t}
              lang={lang}
              selectedTrip={selectedTrip}
              ev={ev || DEFAULT_EV}
              fmtTime={fmtTime}
              onBack={() => setView('overview')}
            />
          ) : view === 'upload' ? (
            <UploadTicketScreen
              t={t}
              lang={lang}
              fmtTime={fmtTime}
              onBack={() => setView('overview')}
              onTripCreated={(newTrip) => {
                if (newTrip) {
                  const clean = normalizeTrip(newTrip);
                  setTrips((prev) => [clean, ...prev.filter((tr) => tr.id !== clean.id)]);
                  setSelectedTripId(clean.id);
                  setEv(normalizeEvaluation(clean.evaluation, clean));
                }
                setView('overview');
                showToast(lang === 'hi' ? 'नई यात्रा जोड़ी गई।' : 'New journey added.');
              }}
            />
          ) : view === 'alerts' ? (
            <AlertsScreen
              t={t}
              lang={lang}
              phone={phone}
              otpVerified={otpVerified}
              selectedTrip={selectedTrip}
              ev={ev || DEFAULT_EV}
              fmtTime={fmtTime}
              onBack={() => setView('overview')}
            />
          ) : view === 'savings' ? (
            <SavingsScreen
              t={t}
              lang={lang}
              selectedTrip={selectedTrip}
              ev={ev || DEFAULT_EV}
              fmtTime={fmtTime}
              onBack={() => setView('overview')}
            />
          ) : view === 'shared' ? (
            <SharedJourneyScreen
              t={t}
              lang={lang}
              selectedTrip={selectedTrip}
              ev={ev || DEFAULT_EV}
              fmtTime={fmtTime}
              onBack={() => setView('overview')}
            />
          ) : null}
        </main>
      </div>

      {toast && <div className="fog-toast">{toast}</div>}
    </div>
  );

  return (
    <ErrorBoundary key={boundaryKey} onReset={handleBoundaryReset}>
      {content}
    </ErrorBoundary>
  );
}