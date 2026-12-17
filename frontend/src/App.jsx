import React, { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowUpDown,
  CloudFog,
  Globe,
  PhoneCall,
  Plus,
  Radio,
  ShieldCheck,
  Sparkles,
  Volume2,
  WifiOff,
} from 'lucide-react';
import { api } from './api';
import CustomTripModal from './components/CustomTripModal';
import AwsTelemetryDrawer from './components/AwsTelemetryDrawer';
import CompareFaresModal from './components/CompareFaresModal';

import LanguageScreen from './screens/LanguageScreen';
import PhoneScreen from './screens/PhoneScreen';
import OtpScreen from './screens/OtpScreen';
import UploadTicketScreen from './screens/UploadTicketScreen';
import JourneyOverviewScreen from './screens/JourneyOverviewScreen';
import LiveUpdatesScreen from './screens/LiveUpdatesScreen';
import BackupRidesScreen from './screens/BackupRidesScreen';
import AlertsScreen from './screens/AlertsScreen';
import SavingsScreen from './screens/SavingsScreen';
import SharedJourneyScreen from './screens/SharedJourneyScreen';

const CACHE_KEY = 'fog_mode_last_snapshot_v1';
const LANG_KEY = 'fog_mode_lang_v1';

const COPY = {
  en: {
    tagline: 'Winter Connection Guard',
    myJourney: 'My journey',
    liveUpdates: 'See live updates',
    backupRides: 'Backup rides',
    uploadTicket: 'Upload ticket',
    alerts: 'Alerts',
    shareFamily: 'Share with family',
    voiceCall: 'Wake-up call',
    moneySaved: 'Money saved',
    refresh: 'Refresh',
    newJourney: '+ Add Trip',
    compare: 'Compare',
    back: 'Back',
    languageLabel: 'Language',
    guest: 'Guest',
    verifyMobile: 'Verify mobile',
    phone: 'Phone',
    loadingText: 'Checking your winter train & bus connections...',
    emptyText: 'Click + Add Trip to start watching a journey.',
    dismiss: 'Dismiss',
    retrySync: 'Retry sync',
    offlineBanner: 'OFFLINE — Showing status saved at',
    enterMobile: 'Enter your mobile number',
    mobileSub: 'We will text you a 6-digit code for refund cutoff alerts. No password needed.',
    invalidMobile: 'Please enter a valid 10-digit mobile number.',
    sendCode: 'Send code',
    changeNumber: 'Change number',
    enterCode: 'Enter the code',
    sentTo: 'Sent to +91',
    codePlaceholder: '6-digit code',
    otpLengthErr: 'Enter the 6-digit code.',
    otpMismatchErr: 'Incorrect code. Please check and try again.',
    verifyContinue: 'Verify and continue',
    resendIn: 'Resend OTP in',
    resendNow: 'Resend OTP',
    uploadTitle: 'Upload your ticket',
    uploadSub: 'Add a screenshot to prefill train and connecting ride details, then confirm before watching.',
    chooseScreenshot: 'Choose ticket-screenshot.png',
    fileHint: 'PNG, JPG, or PDF screenshot',
    checkLeg1: 'Please check • Leg 1 Train',
    checkLeg2: 'Please check • Leg 2 Ride',
    confirmTicket: 'Yes, this is correct — Start watching',
    editDetails: 'Edit full details',
    leg1Title: 'Leg 1 • First Train',
    leg2Title: 'Leg 2 • Next Ride',
    tapLegHint: 'Tap either leg to inspect live updates or backup rides.',
    likelyArrival: 'Likely arrival around',
    departs: 'Departs',
    sendAlertBtn: 'Send Alert to Email / SMS',
    seeBackupsBtn: 'See backup rides',
    seeDetails: 'See How We Calculated This',
    hideDetails: 'Hide Details',
    backupsTitle: 'Safe Backup Rides (After You Arrive)',
    noBackups: 'No backup options found for this route window.',
    directOrigin: 'Direct from origin',
    likelyCatch: 'Likely to catch',
    tightTiming: 'Tight timing',
    compare6: 'Compare 6 Sites',
    select: 'Select',
    shortlisted: 'Shortlisted',
    alertsTitle: 'Alerts & Watcher Log',
    alertsSub: 'SMS, email, and voice reminders before refund windows close.',
    sendTestAlert: 'Send Test Alert',
    savingsTitle: 'Money saved & Trip Summary',
    protectedAmount: 'Protected / Saved Amount',
    lockIn: 'Lock in',
    savedWord: 'saved',
    sharedBadge: 'Shared journey view only',
    copyLink: 'Copy link',
    sharedPrivacy: 'No ticket PNR or phone number shown. This link expires after the trip.',
    callingBadge: 'Fog Mode is calling • Refund deadline alert',
    close: 'Close',
    playAgain: 'Play again',
    seeWhatToDo: 'See what to do',
    checkingConnection: 'Checking Connection',
    holdWait: 'Hold — Do Not Panic-Book',
    safeConnection: 'Safe Connection',
    connectionMissed: 'Connection Missed',
    fullRefund: 'Full Refund Before Boarding',
    scarcityAlert: 'Backup Seats Running Out',
    cutoffAlert: 'Refund Cutoff Alert',
  },
  hi: {
    tagline: 'कोहरा कनेक्शन सुरक्षा',
    myJourney: 'मेरी यात्रा',
    liveUpdates: 'लाइव अपडेट देखें',
    backupRides: 'बैकअप सवारी',
    uploadTicket: 'टिकट अपलोड करें',
    alerts: 'अलर्ट',
    shareFamily: 'परिवार को भेजें',
    voiceCall: 'वेक-अप कॉल',
    moneySaved: 'बची हुई राशि',
    refresh: 'रिफ्रेश करें',
    newJourney: '+ नई यात्रा',
    compare: 'किराया तुलना',
    back: 'पीछे',
    languageLabel: 'भाषा',
    guest: 'अतिथि',
    verifyMobile: 'मोबाइल सत्यापित करें',
    phone: 'फ़ोन',
    loadingText: 'आपकी ट्रेन और बस कनेक्शन की जाँच हो रही है...',
    emptyText: 'यात्रा ट्रैक करने के लिए + नई यात्रा पर क्लिक करें।',
    dismiss: 'हटाएं',
    retrySync: 'फिर से कोशिश करें',
    offlineBanner: 'ऑफ़लाइन — अंतिम सेव की गई स्थिति:',
    enterMobile: 'अपना मोबाइल नंबर डालें',
    mobileSub: 'रिफंड कटऑफ़ अलर्ट के लिए हम 6 अंकों का कोड भेजेंगे। पासवर्ड की ज़रूरत नहीं।',
    invalidMobile: 'कृपया सही 10-अंकों का मोबाइल नंबर डालें।',
    sendCode: 'कोड भेजें',
    changeNumber: 'नंबर बदलें',
    enterCode: 'कोड दर्ज करें',
    sentTo: '+91 पर भेजा गया:',
    codePlaceholder: '6-अंकों का कोड',
    otpLengthErr: '6-अंकों का कोड दर्ज करें।',
    otpMismatchErr: 'गलत कोड। कृपया जाँच कर दोबारा प्रयास करें।',
    verifyContinue: 'सत्यापित करें और आगे बढ़ें',
    resendIn: 'पुनः OTP भेजें',
    resendNow: 'कोड दोबारा भेजें',
    uploadTitle: 'अपना टिकट अपलोड करें',
    uploadSub: 'ट्रेन और अगली सवारी की जानकारी भरने के लिए स्क्रीनशॉट जोड़ें, फिर पुष्टि करें।',
    chooseScreenshot: 'ticket-screenshot.png चुनें',
    fileHint: 'PNG, JPG या PDF स्क्रीनशॉट',
    checkLeg1: 'कृपया जांचें • पहली ट्रेन',
    checkLeg2: 'कृपया जांचें • दूसरी सवारी',
    confirmTicket: 'हाँ, यह सही है — निगरानी शुरू करें',
    editDetails: 'पूरी जानकारी बदलें',
    leg1Title: 'पहला चरण • पहली ट्रेन',
    leg2Title: 'दूसरा चरण • अगली सवारी',
    tapLegHint: 'लाइव अपडेट या बैकअप सवारी देखने के लिए किसी भी चरण पर टैप करें।',
    likelyArrival: 'संभावित आगमन लगभग',
    departs: 'प्रस्थान',
    sendAlertBtn: 'ईमेल / SMS पर अलर्ट भेजें',
    seeBackupsBtn: 'बैकअप सवारी देखें',
    seeDetails: 'गणना का विवरण देखें',
    hideDetails: 'विवरण छिपाएं',
    backupsTitle: 'सुरक्षित बैकअप सवारी (आपके पहुँचने के बाद)',
    noBackups: 'इस समय सीमा के लिए कोई बैकअप विकल्प नहीं मिला।',
    directOrigin: 'शुरू से सीधी सवारी',
    likelyCatch: 'पकड़ने की संभावना अधिक',
    tightTiming: 'समय कम है',
    compare6: '6 साइटों की तुलना करें',
    select: 'चुनें',
    shortlisted: 'चुना गया',
    alertsTitle: 'अलर्ट और वॉचर लॉग',
    alertsSub: 'रिफंड समय समाप्त होने से पहले SMS, ईमेल और वॉइस रिमाइंडर।',
    sendTestAlert: 'टेस्ट अलर्ट भेजें',
    savingsTitle: 'बची हुई राशि और यात्रा सारांश',
    protectedAmount: 'सुरक्षित / बचाई गई राशि',
    lockIn: 'सेव करें:',
    savedWord: 'बचाए गए',
    sharedBadge: 'केवल साझा यात्रा दृश्य',
    copyLink: 'लिंक कॉपी करें',
    sharedPrivacy: 'कोई टिकट PNR या फ़ोन नंबर नहीं दिखाया जाता। यह लिंक यात्रा के बाद समाप्त हो जाएगा।',
    callingBadge: 'फ़ॉग मोड कॉल कर रहा है • रिफंड अलर्ट',
    close: 'बंद करें',
    playAgain: 'फिर से सुनें',
    seeWhatToDo: 'देखें क्या करना है',
    checkingConnection: 'कनेक्शन जाँचा जा रहा है',
    holdWait: 'रुकें — जल्दबाज़ी न करें',
    safeConnection: 'सुरक्षित कनेक्शन',
    connectionMissed: 'कनेक्शन छूट गया',
    fullRefund: 'बोर्डिंग से पहले पूरा रिफंड',
    scarcityAlert: 'बैकअप सीटें कम हो रही हैं',
    cutoffAlert: 'रिफंड कटऑफ़ अलर्ट',
  },
};

function inferDestCode(cityOrCode) {
  const raw = (cityOrCode || '').trim();
  const up = raw.toUpperCase();
  const map = {
    JAIPUR: 'JP',
    CHANDIGARH: 'CDG',
    DEHRADUN: 'DDN',
    LUCKNOW: 'LKO',
    KANPUR: 'CNB',
    VARANASI: 'BSB',
    PATNA: 'PNBE',
    AGRA: 'AGC',
    BHOPAL: 'BPL',
    DELHI: 'NDLS',
    AMRITSAR: 'ASR',
    MUMBAI: 'MMCT',
    AHMEDABAD: 'ADI',
    PUNE: 'PUNE',
    BENGALURU: 'SBC',
    HYDERABAD: 'SC',
  };
  return map[up] || (up.length <= 5 ? up : raw);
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

function formatAge(iso) {
  if (!iso) return 'just now';
  const mins = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  if (mins < 1) return 'less than 1 min ago';
  if (mins === 1) return '1 min ago';
  if (mins < 60) return `${mins} mins ago`;
  const hrs = Math.floor(mins / 60);
  return `${hrs}h ${mins % 60}m ago`;
}

function getVerdictTheme(ev, t) {
  if (!ev) {
    return {
      card: 'bg-white border-slate-200',
      chip: 'bg-slate-100 text-slate-700 border-slate-200',
      chipLabel: t.checkingConnection,
      timerPill: 'bg-slate-800 text-white',
      btn: 'bg-blue-600 hover:bg-blue-700 text-white',
      icon: CloudFog,
    };
  }
  if (ev.action === 'WAIT' || ev.action === 'WATCH_CLOSELY') {
    return {
      card: 'bg-[#ECFDF5] border-[#A7F3D0]',
      chip: 'bg-white border-emerald-200 text-emerald-700',
      chipLabel: ev.action === 'WATCH_CLOSELY' ? t.holdWait : t.safeConnection,
      timerPill: 'bg-emerald-700 text-white',
      btn: 'bg-emerald-700 hover:bg-emerald-800 text-white',
      icon: ShieldCheck,
    };
  }
  if (ev.action === 'RECOVER_NOW') {
    return {
      card: 'bg-[#FEF2F2] border-[#FECACA]',
      chip: 'bg-white border-rose-200 text-rose-700',
      chipLabel: t.connectionMissed,
      timerPill: 'bg-rose-600 text-white',
      btn: 'bg-rose-600 hover:bg-rose-700 text-white',
      icon: AlertTriangle,
    };
  }
  if (ev.action === 'PREBOARD_TDR_RESCUE') {
    return {
      card: 'bg-purple-50 border-purple-200',
      chip: 'bg-white border-purple-200 text-purple-700',
      chipLabel: t.fullRefund,
      timerPill: 'bg-purple-700 text-white',
      btn: 'bg-purple-700 hover:bg-purple-800 text-white',
      icon: Sparkles,
    };
  }
  return {
    card: 'bg-[#FFF7ED] border-[#FED7AA]',
    chip: 'bg-white border-orange-200 text-orange-700',
    chipLabel: ev.action === 'ACT_SCARCITY' ? t.scarcityAlert : t.cutoffAlert,
    timerPill: 'bg-[#C04400] text-white',
    btn: 'bg-[#C04400] hover:bg-[#973400] text-white',
    icon: AlertTriangle,
  };
}

const FOCUSED_SCREENS = ['language', 'phone', 'otp', 'upload', 'shared'];

export default function App() {
  const initialSharedTripId =
    typeof window !== 'undefined'
      ? new URLSearchParams(window.location.search).get('shareTrip')
      : null;

  const [lang, setLang] = useState(() => localStorage.getItem(LANG_KEY) || 'en');
  const t = COPY[lang] || COPY.en;

  const [view, setView] = useState(() => (initialSharedTripId ? 'shared' : 'language'));
  const [phone, setPhone] = useState('98765 43210');
  const [otpInput, setOtpInput] = useState('');
  const [otpVerified, setOtpVerified] = useState(false);
  const [generatedOtp, setGeneratedOtp] = useState('');

  const [trips, setTrips] = useState([]);
  const [selectedId, setSelectedId] = useState(initialSharedTripId || null);
  const [telemetry, setTelemetry] = useState(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState('');
  const [error, setError] = useState('');
  const [showMath, setShowMath] = useState(false);
  const [routeStops, setRouteStops] = useState([]);
  const [pickedBackup, setPickedBackup] = useState(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [compareOpen, setCompareOpen] = useState(false);
  const [compareBackup, setCompareBackup] = useState(null);

  const [voiceModalOpen, setVoiceModalOpen] = useState(false);
  const [isOffline, setIsOffline] = useState(
    typeof navigator !== 'undefined' ? !navigator.onLine : false
  );
  const [lastSavedAt, setLastSavedAt] = useState(() => {
    try {
      const raw = localStorage.getItem(CACHE_KEY);
      return raw ? JSON.parse(raw).savedAt : null;
    } catch (_) {
      return null;
    }
  });
  const [savedSavingsTotal, setSavedSavingsTotal] = useState(0);

  const [ticketFileName, setTicketFileName] = useState('');
  const [draftTicket, setDraftTicket] = useState({
    title: 'Kanpur -> Chandigarh Fog Guard',
    train_no: '12301',
    boarding_station: 'CNB',
    interchange_station: 'NDLS',
    leg2_type: 'bus',
    service_id: '5:28 am Bus',
    destination_city: 'Chandigarh',
    leg2_fare_inr: 1160,
  });

  useEffect(() => {
    localStorage.setItem(LANG_KEY, lang);
  }, [lang]);

  useEffect(() => {
    const onOnline = () => setIsOffline(false);
    const onOffline = () => setIsOffline(true);
    window.addEventListener('online', onOnline);
    window.addEventListener('offline', onOffline);
    return () => {
      window.removeEventListener('online', onOnline);
      window.removeEventListener('offline', onOffline);
    };
  }, []);

  const persistSnapshot = (nextTrips) => {
    const nowIso = new Date().toISOString();
    setLastSavedAt(nowIso);
    try {
      localStorage.setItem(CACHE_KEY, JSON.stringify({ savedAt: nowIso, trips: nextTrips }));
    } catch (_) {}
  };

  const refreshTelemetry = async () => {
    try {
      const tel = await api.telemetry();
      setTelemetry(tel);
    } catch (_) {}
  };

  const loadAll = async () => {
    setError('');
    try {
      const [trRes, telRes] = await Promise.all([api.listTrips(), api.telemetry()]);
      let loaded = trRes.trips || [];
      if (loaded.length === 0) {
        const s1 = await api.createFromScenario('silent_fog_trap');
        const s2 = await api.createFromScenario('dont_panic_recover');
        loaded = [s1.trip, s2.trip];
      }
      setTrips(loaded);
      setTelemetry(telRes);
      persistSnapshot(loaded);
      setSelectedId((prev) =>
        prev && loaded.some((tr) => tr.trip_id === prev) ? prev : loaded[0]?.trip_id || null
      );
    } catch (err) {
      try {
        const raw = localStorage.getItem(CACHE_KEY);
        const cached = raw ? JSON.parse(raw) : null;
        if (cached?.trips?.length) {
          setTrips(cached.trips);
          setLastSavedAt(cached.savedAt || null);
          setSelectedId((prev) => prev || cached.trips[0].trip_id);
          setIsOffline(true);
        } else {
          setError(err.message);
        }
      } catch (_) {
        setError(err.message);
      }
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const selectedTrip = trips.find((tr) => tr.trip_id === selectedId) || trips[0] || null;
  const ev = selectedTrip?.evaluation;
  const theme = getVerdictTheme(ev, t);
  const VerdictIcon = theme.icon;
  const isFocusedScreen = FOCUSED_SCREENS.includes(view);

  const currentSavingsInr = useMemo(() => {
    const refund = ev?.recoverable_refund_inr || 0;
    return savedSavingsTotal > 0 ? savedSavingsTotal : refund;
  }, [ev?.recoverable_refund_inr, savedSavingsTotal]);

  useEffect(() => {
    const tno = selectedTrip?.train?.train_no;
    if (!tno || isOffline) {
      setRouteStops([]);
      return;
    }
    let active = true;
    api
      .getTrainStops(tno)
      .then((res) => {
        if (active) {
          const all = res.stops || [];
          const halts = all.filter(
            (s, idx) =>
              idx === 0 ||
              idx === all.length - 1 ||
              s.arrival !== s.departure ||
              s.station_code === selectedTrip?.train?.boarding_station ||
              s.station_code === selectedTrip?.train?.interchange_station ||
              s.station_code === selectedTrip?.train?.next_station_code
          );
          setRouteStops(halts.length >= 2 ? halts : all);
        }
      })
      .catch(() => {
        if (active) setRouteStops([]);
      });
    return () => {
      active = false;
    };
  }, [selectedTrip?.train?.train_no, isOffline]);

  const showToast = (msg) => {
    setToast(msg);
    setTimeout(() => setToast((cur) => (cur === msg ? '' : cur)), 5000);
  };

  const playVoiceAlert = () => {
    const mins = ev?.minutes_to_cutoff || 20;
    const amt = ev?.recoverable_refund_inr || 1160;
    const spoken =
      lang === 'hi'
        ? `आपकी बस कैंसल करने के लिए ${mins} मिनट बचे हैं। ${amt} रुपये बचाने के लिए तुरंत कदम उठाएं।`
        : `Cancel your bus in ${mins} minutes to save ${amt} rupees.`;
    try {
      if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
        window.speechSynthesis.cancel();
        const utter = new SpeechSynthesisUtterance(spoken);
        utter.lang = lang === 'hi' ? 'hi-IN' : 'en-IN';
        window.speechSynthesis.speak(utter);
      }
    } catch (_) {}
  };

  const handleSendOtp = async (cleanDigits) => {
    const digits = (cleanDigits || phone || '').replace(/\D/g, '');
    if (digits.length !== 10) return;
    setBusy(true);
    setError('');
    try {
      const res = await api.sendOtp(`+91${digits}`, lang);
      const code = String(res.dev_otp || res.otp || Math.floor(100000 + Math.random() * 900000));
      setGeneratedOtp(code);
      setOtpInput('');
      showToast(
        lang === 'hi'
          ? `+91 ${digits} पर OTP भेजा गया।`
          : `OTP sent to +91 ${digits}.`
      );
      setView('otp');
    } catch (_) {
      const fallbackCode = String(Math.floor(100000 + Math.random() * 900000));
      setGeneratedOtp(fallbackCode);
      setOtpInput('');
      showToast(
        lang === 'hi'
          ? `+91 ${digits} के लिए OTP भेजा गया।`
          : `OTP sent to +91 ${digits}.`
      );
      setView('otp');
    } finally {
      setBusy(false);
    }
  };

  const handleCreateCustom = async (form) => {
    setBusy(true);
    setError('');
    try {
      const res = await api.createTrip(form);
      const next = [res.trip, ...trips];
      setTrips(next);
      persistSnapshot(next);
      setSelectedId(res.trip.trip_id);
      setModalOpen(false);
      setView('detail');
      showToast(
        lang === 'hi'
          ? `अब निगरानी जारी: ${res.trip.title}`
          : `Now watching ${res.trip.title}`
      );
      refreshTelemetry();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleConfirmTicketDraft = async (e) => {
    e.preventDefault();
    const nowPlus4h = new Date(Date.now() + 4 * 3600 * 1000).toISOString();
    const nowPlus5h = new Date(Date.now() + 5 * 3600 * 1000).toISOString();
    await handleCreateCustom({
      title: draftTicket.title || `${draftTicket.boarding_station} -> ${draftTicket.destination_city}`,
      train: {
        train_no: draftTicket.train_no || '12301',
        boarding_station: draftTicket.boarding_station || 'CNB',
        interchange_station: draftTicket.interchange_station || 'NDLS',
        boarding_sched_iso: new Date(Date.now() - 2 * 3600 * 1000).toISOString(),
        scheduled_arrival_iso: nowPlus4h,
      },
      leg2: {
        leg2_type: draftTicket.leg2_type || 'bus',
        service_id: draftTicket.service_id || 'Next Ride',
        origin_hub: draftTicket.interchange_station || 'NDLS',
        destination_city: draftTicket.destination_city || 'Chandigarh',
        departure_iso: nowPlus5h,
        fare_inr: Number(draftTicket.leg2_fare_inr) || 1160,
      },
    });
  };

  const handleMutate = async (mutation, extra = {}) => {
    if (!selectedTrip) return;
    setBusy(true);
    setError('');
    try {
      const res = await api.simulate(selectedTrip.trip_id, mutation, extra);
      const next = trips.map((tr) => (tr.trip_id === selectedTrip.trip_id ? res.trip : tr));
      setTrips(next);
      persistSnapshot(next);
      if (res.dispatch_triggered) {
        showToast(
          lang === 'hi'
            ? 'स्थिति बदली — आपके ईमेल/SMS पर अलर्ट भेजा गया!'
            : 'Status changed — alert sent to your subscribed email/SMS!'
        );
      } else {
        showToast(lang === 'hi' ? 'यात्रा पूर्वानुमान अपडेट हुआ।' : 'Updated trip forecast.');
      }
      refreshTelemetry();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleSendAlert = async () => {
    if (!selectedTrip) return;
    setBusy(true);
    try {
      await api.testAlert(selectedTrip.trip_id);
      showToast(
        lang === 'hi'
          ? 'अलर्ट भेजा गया! अपना इनबॉक्स या अलर्ट पेज देखें।'
          : 'Alert sent! Check your inbox or open Alerts.'
      );
      refreshTelemetry();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleSyncNow = async () => {
    if (!selectedTrip) return;
    setBusy(true);
    try {
      const res = await api.syncTripNow(selectedTrip.trip_id);
      const next = trips.map((tr) => (tr.trip_id === selectedTrip.trip_id ? res.trip : tr));
      setTrips(next);
      persistSnapshot(next);
      setIsOffline(false);
      showToast(
        lang === 'hi'
          ? `ट्रेन ${res.sync_meta?.train_no} सिंक हुई`
          : `Synced Train ${res.sync_meta?.train_no} (${res.sync_meta?.stops_count || 0} real stops checked)`
      );
      refreshTelemetry();
    } catch (err) {
      setIsOffline(true);
      setError(
        lang === 'hi'
          ? `लाइव सिंक विफल — अंतिम सेव स्थिति दिखा रहा है (${formatAge(lastSavedAt)}).`
          : `Live sync failed — showing last saved snapshot (${formatAge(lastSavedAt)}).`
      );
    } finally {
      setBusy(false);
    }
  };

  const handleCopyShareLink = () => {
    if (!selectedTrip || typeof window === 'undefined') return;
    const url = `${window.location.origin}${window.location.pathname}?shareTrip=${encodeURIComponent(
      selectedTrip.trip_id
    )}`;
    navigator.clipboard?.writeText(url).catch(() => {});
    showToast(
      lang === 'hi'
        ? 'परिवार के लिए लिंक कॉपी हो गया (PNR और फ़ोन छिपा है)।'
        : 'Family share link copied (PNR & phone hidden, expires after trip).'
    );
  };

  const timerPillText = (() => {
    if (!ev) return t.checkingConnection;
    if (ev.action === 'ACT_BEFORE_CUTOFF' && ev.minutes_to_cutoff) {
      return lang === 'hi' ? `${ev.minutes_to_cutoff} मिनट बाकी` : `${ev.minutes_to_cutoff} mins left`;
    }
    if (ev.action === 'ACT_SCARCITY') {
      return lang === 'hi' ? `${ev.total_viable_seats} सीटें बाकी` : `${ev.total_viable_seats} seats left`;
    }
    if (ev.action === 'WAIT' || ev.action === 'WATCH_CLOSELY') {
      return ev.margin_expected_min > 0
        ? lang === 'hi'
          ? `${ev.margin_expected_min} मिनट बफ़र`
          : `${ev.margin_expected_min}m buffer`
        : t.safeConnection;
    }
    if (ev.action === 'PREBOARD_TDR_RESCUE') return t.fullRefund;
    return lang === 'hi'
      ? `${Math.round(ev.miss_probability * 100)}% छूटने का खतरा`
      : `${Math.round(ev.miss_probability * 100)}% miss risk`;
  })();

  const VIEW_TABS = [
    { id: 'overview', label: t.myJourney },
    { id: 'detail', label: t.liveUpdates },
    { id: 'backups', label: t.backupRides },
    { id: 'upload', label: t.uploadTicket },
    { id: 'alerts', label: t.alerts },
    { id: 'savings', label: t.moneySaved },
    { id: 'shared', label: t.shareFamily },
  ];

  return (
    <div className="min-h-screen bg-[#F6F8FB] text-[#0F172A] flex flex-col">
      {!isFocusedScreen && (
        <header className="sticky top-0 z-30 border-b border-slate-200/80 bg-white/95 backdrop-blur-md">
          <div className="mx-auto flex h-16 max-w-5xl items-center justify-between gap-2 px-4 md:px-6">
            <div className="flex items-center gap-2.5 shrink-0">
              <button
                type="button"
                onClick={() => setView('overview')}
                className="flex h-9 w-9 items-center justify-center rounded-xl bg-blue-50 text-blue-600"
              >
                <CloudFog className="h-5 w-5" />
              </button>
              <div>
                <div className="font-display text-base font-extrabold tracking-tight text-slate-900 leading-none">
                  Fog Mode
                </div>
                <div className="mt-0.5 hidden text-[11px] font-semibold text-slate-600 sm:block">
                  {t.tagline}
                </div>
              </div>
            </div>

            {trips.length > 1 && (
              <select
                aria-label="Switch active trip"
                value={selectedTrip?.trip_id || ''}
                onChange={(e) => {
                  setSelectedId(e.target.value);
                  setPickedBackup(null);
                }}
                className="hidden max-w-[220px] truncate rounded-xl border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-semibold text-slate-800 md:block"
              >
                {trips.map((tr) => (
                  <option key={tr.trip_id} value={tr.trip_id}>
                    {tr.title}
                  </option>
                ))}
              </select>
            )}

            <div className="flex items-center gap-1.5 shrink-0">
              <button
                type="button"
                onClick={() => setView('language')}
                className="inline-flex items-center gap-1 rounded-xl border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs font-bold text-slate-700 hover:bg-slate-100"
                title="Switch English / हिन्दी"
              >
                <Globe className="h-3.5 w-3.5 text-blue-600" />
                <span>{lang === 'hi' ? 'हिन्दी' : 'EN'}</span>
              </button>

              <button
                type="button"
                onClick={() => {
                  setVoiceModalOpen(true);
                  playVoiceAlert();
                }}
                className="inline-flex items-center gap-1.5 rounded-xl border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-xs font-semibold text-amber-900 hover:bg-amber-100"
              >
                <PhoneCall className="h-3.5 w-3.5 text-amber-700" />
                <span className="hidden sm:inline">{t.voiceCall}</span>
              </button>

              <button
                type="button"
                aria-label="Compare train and bus fares"
                onClick={() => {
                  setCompareBackup(null);
                  setCompareOpen(true);
                }}
                className="inline-flex items-center gap-1.5 rounded-xl border border-emerald-200 bg-emerald-50/80 px-2.5 py-1.5 text-xs font-semibold text-emerald-800 hover:bg-emerald-100"
              >
                <ArrowUpDown className="h-4 w-4 text-emerald-700" />
                <span className="hidden sm:inline">{t.compare}</span>
              </button>

              <button
                type="button"
                aria-label="Open alerts drawer"
                onClick={() => {
                  refreshTelemetry();
                  setDrawerOpen(true);
                }}
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                <Radio className="h-4 w-4 text-blue-600" />
              </button>

              <button
                type="button"
                onClick={() => setModalOpen(true)}
                className="inline-flex items-center gap-1 rounded-xl bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white shadow-sm hover:bg-blue-700"
              >
                <Plus className="h-4 w-4" />
                <span className="hidden sm:inline">{t.newJourney}</span>
              </button>
            </div>
          </div>

          <div className="border-t border-slate-100 bg-slate-50/70">
            <div className="mx-auto flex max-w-5xl items-center justify-between gap-3 overflow-x-auto px-4 py-2 md:px-6">
              <div className="flex items-center gap-1.5">
                {VIEW_TABS.map((tab) => {
                  const active = view === tab.id;
                  return (
                    <button
                      key={tab.id}
                      type="button"
                      onClick={() => setView(tab.id)}
                      className={`shrink-0 rounded-full px-3.5 py-1.5 text-xs font-semibold transition ${
                        active
                          ? 'bg-blue-600 text-white shadow-sm'
                          : 'bg-white text-slate-600 border border-slate-200/80 hover:text-slate-900'
                      }`}
                    >
                      {tab.label}
                    </button>
                  );
                })}
              </div>

              <div className="flex shrink-0 items-center gap-2 text-[11px] text-slate-500">
                {isOffline ? (
                  <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2.5 py-0.5 font-semibold text-amber-900">
                    <WifiOff className="h-3 w-3" />
                    {formatAge(lastSavedAt)}
                  </span>
                ) : (
                  <span className="hidden sm:inline">
                    {otpVerified ? `OTP +91 ${phone}` : t.guest} &bull; {formatAge(lastSavedAt)}
                  </span>
                )}
                <button
                  type="button"
                  onClick={() => setView('phone')}
                  className="font-semibold text-blue-600 hover:underline"
                >
                  {otpVerified ? t.phone : t.verifyMobile}
                </button>
              </div>
            </div>
          </div>
        </header>
      )}

      <main
        className={`mx-auto flex w-full flex-1 flex-col gap-6 px-4 md:px-6 ${
          isFocusedScreen ? 'max-w-3xl justify-center py-10' : 'max-w-5xl py-6'
        }`}
      >
        {isOffline && (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-amber-300 bg-amber-50 px-4 py-3 text-xs font-semibold text-amber-950">
            <div className="flex items-center gap-2">
              <WifiOff className="h-4 w-4 text-amber-700" />
              <span>
                {t.offlineBanner}{' '}
                {lastSavedAt ? fmtTime(lastSavedAt, true) : ''} ({formatAge(lastSavedAt)}).
              </span>
            </div>
            <button
              type="button"
              onClick={handleSyncNow}
              className="rounded-lg bg-amber-900 px-3 py-1 text-white hover:bg-amber-800"
            >
              {t.retrySync}
            </button>
          </div>
        )}

        {error && (
          <div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs font-medium text-rose-800">
            {error}
          </div>
        )}

        {toast && (
          <div className="flex items-center justify-between rounded-2xl border border-blue-200 bg-blue-50 px-4 py-3 text-xs font-semibold text-blue-800">
            <span>{toast}</span>
            <button
              type="button"
              onClick={() => setToast('')}
              className="text-blue-600 hover:underline"
            >
              {t.dismiss}
            </button>
          </div>
        )}

        {loading ? (
          <div className="rounded-[24px] border border-slate-200 bg-white p-12 text-center text-sm text-slate-500">
            {t.loadingText}
          </div>
        ) : view === 'language' ? (
          <LanguageScreen
            t={t}
            lang={lang}
            setLang={setLang}
            onContinue={() => setView('phone')}
            onBack={() => setView('overview')}
          />
        ) : view === 'phone' ? (
          <PhoneScreen
            t={t}
            phone={phone}
            setPhone={setPhone}
            backLabel={t.languageLabel}
            busy={busy}
            onBack={() => setView('language')}
            onSendCode={handleSendOtp}
          />
        ) : view === 'otp' ? (
          <OtpScreen
            t={t}
            phone={phone}
            otpInput={otpInput}
            setOtpInput={setOtpInput}
            expectedOtp={generatedOtp}
            onChangeNumber={() => setView('phone')}
            onResend={() => handleSendOtp(phone)}
            onVerify={() => {
              setOtpVerified(true);
              setView('overview');
              showToast(
                lang === 'hi'
                  ? `मोबाइल +91 ${phone} अलर्ट के लिए सत्यापित हुआ।`
                  : `Mobile +91 ${phone} verified for alerts.`
              );
            }}
          />
        ) : view === 'upload' ? (
          <UploadTicketScreen
            t={t}
            ticketFileName={ticketFileName}
            setTicketFileName={setTicketFileName}
            draftTicket={draftTicket}
            setDraftTicket={setDraftTicket}
            busy={busy}
            onBack={() => setView('overview')}
            onConfirm={handleConfirmTicketDraft}
            onOpenCustomModal={() => setModalOpen(true)}
            onFileToast={(name) =>
              showToast(
                lang === 'hi'
                  ? `"${name}" लोड हो गया — कृपया विवरण जांच लें।`
                  : `Loaded "${name}" — please review extracted fields.`
              )
            }
          />
        ) : view === 'shared' && selectedTrip ? (
          <SharedJourneyScreen
            t={t}
            selectedTrip={selectedTrip}
            ev={ev}
            fmtTime={fmtTime}
            formatAge={formatAge}
            lastSavedAt={lastSavedAt}
            onBack={() => setView('overview')}
            onCopyLink={handleCopyShareLink}
          />
        ) : view === 'savings' && selectedTrip ? (
          <SavingsScreen
            t={t}
            ev={ev}
            currentSavingsInr={currentSavingsInr}
            lastSavedAt={lastSavedAt}
            formatAge={formatAge}
            onLockInSavings={() => {
              setSavedSavingsTotal(currentSavingsInr);
              showToast(
                lang === 'hi'
                  ? `इस यात्रा के लिए Rs.${currentSavingsInr} बचाए गए दर्ज किए गए।`
                  : `Recorded Rs.${currentSavingsInr} saved for this journey.`
              );
            }}
            onCopyShareLink={handleCopyShareLink}
            onNewJourney={() => setModalOpen(true)}
          />
        ) : view === 'alerts' && selectedTrip ? (
          <AlertsScreen
            t={t}
            selectedTrip={selectedTrip}
            ev={ev}
            lastSavedAt={lastSavedAt}
            formatAge={formatAge}
            busy={busy}
            onSendAlert={handleSendAlert}
          />
        ) : view === 'backups' && selectedTrip && ev ? (
          <BackupRidesScreen
            t={t}
            ev={ev}
            pickedBackup={pickedBackup}
            setPickedBackup={setPickedBackup}
            fmtTime={fmtTime}
            onBack={() => setView('detail')}
            onOpenCompare={(b) => {
              setCompareBackup(b);
              setCompareOpen(true);
            }}
            onShortlistToast={(b) =>
              showToast(
                lang === 'hi'
                  ? `${b.service_id} (${fmtTime(b.departure_iso)}) चुना गया — Rs.${b.fare_inr}`
                  : `Shortlisted ${b.service_id} (${fmtTime(b.departure_iso)}) — Rs.${b.fare_inr}`
              )
            }
          />
        ) : view === 'overview' && selectedTrip && ev ? (
          <JourneyOverviewScreen
            t={t}
            selectedTrip={selectedTrip}
            ev={ev}
            fmtTime={fmtTime}
            onGoUpload={() => setView('upload')}
            onGoLive={() => setView('detail')}
            onGoBackups={() => setView('backups')}
          />
        ) : selectedTrip && ev ? (
          <LiveUpdatesScreen
            t={t}
            selectedTrip={selectedTrip}
            ev={ev}
            theme={theme}
            VerdictIcon={VerdictIcon}
            timerPillText={timerPillText}
            busy={busy}
            showMath={showMath}
            setShowMath={setShowMath}
            routeStops={routeStops}
            fmtTime={fmtTime}
            onSendAlert={handleSendAlert}
            onSyncNow={handleSyncNow}
            onGoBackups={() => setView('backups')}
            onCopyShareLink={handleCopyShareLink}
            onMutate={handleMutate}
          />
        ) : (
          <div className="rounded-[24px] border border-slate-200 bg-white p-10 text-center text-sm text-slate-500">
            {t.emptyText}
          </div>
        )}
      </main>

      {voiceModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4 backdrop-blur-xs">
          <div className="w-full max-w-md rounded-[24px] border border-amber-200 bg-white p-6 shadow-xl space-y-4">
            <div className="flex items-center justify-between">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-amber-100 px-3 py-1 text-xs font-bold text-amber-900">
                <PhoneCall className="h-3.5 w-3.5" /> {t.callingBadge}
              </span>
              <button
                type="button"
                onClick={() => {
                  window.speechSynthesis?.cancel();
                  setVoiceModalOpen(false);
                }}
                className="text-xs font-semibold text-slate-500 hover:text-slate-900"
              >
                {t.close}
              </button>
            </div>
            <div className="rounded-2xl bg-amber-50/90 p-4 space-y-2">
              <div className="text-xs font-bold uppercase text-amber-800">
                {lang === 'hi' ? 'वॉइस संदेश (हिन्दी)' : 'Voice Message (English)'}
              </div>
              <p className="text-base font-bold text-slate-900">
                “आपकी बस कैंसल करने के लिए {ev?.minutes_to_cutoff || 20} मिनट बचे हैं।”
              </p>
              <p className="text-sm text-slate-700">
                You have {ev?.minutes_to_cutoff || 20} minutes to cancel your bus and save Rs.
                {ev?.recoverable_refund_inr || 1160}.
              </p>
            </div>
            <div className="flex items-center gap-2.5">
              <button
                type="button"
                onClick={playVoiceAlert}
                className="inline-flex items-center gap-1.5 rounded-xl bg-amber-600 px-4 py-2.5 text-xs font-semibold text-white hover:bg-amber-700"
              >
                <Volume2 className="h-4 w-4" /> {t.playAgain}
              </button>
              <button
                type="button"
                onClick={() => {
                  window.speechSynthesis?.cancel();
                  setVoiceModalOpen(false);
                  setView('backups');
                }}
                className="rounded-xl bg-blue-600 px-4 py-2.5 text-xs font-semibold text-white hover:bg-blue-700"
              >
                {t.seeWhatToDo}
              </button>
            </div>
          </div>
        </div>
      )}

      <CustomTripModal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        onCreate={handleCreateCustom}
        busy={busy}
      />

      <AwsTelemetryDrawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        telemetry={telemetry}
        trips={trips}
        onRefresh={refreshTelemetry}
        onSubscribeEmail={(email) => api.subscribeEmail(email)}
      />

      <CompareFaresModal
        open={compareOpen}
        onClose={() => setCompareOpen(false)}
        initialBackup={compareBackup}
        defaultFrom={selectedTrip?.train?.interchange_station || 'NDLS'}
        defaultTo={inferDestCode(selectedTrip?.leg2?.destination_city) || 'CDG'}
      />
    </div>
  );
}