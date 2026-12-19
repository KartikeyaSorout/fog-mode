import React, { useState } from 'react';
import { ArrowLeft, CheckCircle2, FileText, Sparkles, UploadCloud } from 'lucide-react';
import { api } from '../api';
import './Dashboard.css';

export default function UploadTicketScreen({
  t = {},
  lang = 'en',
  onBack,
  onTripCreated,
}) {
  const [fileName, setFileName] = useState('');
  const [trainNo, setTrainNo] = useState('12301');
  const [fromStation, setFromStation] = useState('HWH');
  const [toStation, setToStation] = useState('NDLS');
  const [serviceId, setServiceId] = useState('VOLVO-2330');
  const [destCity, setDestCity] = useState('Chandigarh');
  const [fareInr, setFareInr] = useState('1160');
  const [scheduledArrivalIso, setScheduledArrivalIso] = useState('2026-12-18T10:05:00+05:30');
  const [leg2DepartureIso, setLeg2DepartureIso] = useState('2026-12-18T11:50:00+05:30');
  const [parsing, setParsing] = useState(false);
  const [ocrStatus, setOcrStatus] = useState('');

  const handleFileChange = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setFileName(file.name);
    setParsing(true);
    setOcrStatus('');

    const formData = new FormData();
    formData.append('file', file);
    formData.append('ticket', file);

    try {
      const res = await api?.parseTicket?.(formData);
      const parsed = res?.parsed || res?.trip || res || {};
      const train = parsed.train || {};
      const leg2 = parsed.leg2 || {};

      if (train.train_no || parsed.train_no) setTrainNo(String(train.train_no || parsed.train_no));
      if (train.boarding_station || parsed.from_station) {
        setFromStation(String(train.boarding_station || parsed.from_station).toUpperCase());
      }
      if (train.interchange_station || parsed.to_station) {
        setToStation(String(train.interchange_station || parsed.to_station).toUpperCase());
      }
      if (train.scheduled_arrival_iso) setScheduledArrivalIso(train.scheduled_arrival_iso);

      if (leg2.service_id || parsed.service_id) {
        setServiceId(String(leg2.service_id || parsed.service_id).toUpperCase());
      }
      if (leg2.destination_city || parsed.destination_city) {
        setDestCity(String(leg2.destination_city || parsed.destination_city));
      }
      if (leg2.departure_iso) setLeg2DepartureIso(leg2.departure_iso);
      if (leg2.fare_inr || parsed.fare_inr) {
        setFareInr(String(leg2.fare_inr || parsed.fare_inr));
      }

      setOcrStatus(
        lang === 'hi'
          ? 'OCR से टिकट विवरण भर दिया गया है।'
          : 'Parsed via OCR endpoint — review fields below.'
      );
    } catch {
      setOcrStatus(
        lang === 'hi'
          ? 'बैकएंड ऑफ़लाइन है; मौजूदा फ़ॉर्म विवरण का उपयोग करें।'
          : 'OCR server offline; using editable draft values.'
      );
    } finally {
      setParsing(false);
    }
  };

  const handleCreateTrip = async (e) => {
    e.preventDefault();
    const cleanFare = Math.max(0, Number(fareInr) || 1160);
    const cleanTrain = (trainNo || '12301').trim();
    const cleanFrom = (fromStation || 'HWH').trim().toUpperCase();
    const cleanTo = (toStation || 'NDLS').trim().toUpperCase();
    const cleanService = (serviceId || 'VOLVO-2330').trim().toUpperCase();
    const cleanDest = (destCity || 'Chandigarh').trim();

    const draftTrip = {
      id: `trip-${Date.now()}`,
      title: `${cleanTrain} (${cleanFrom} → ${cleanTo}) → ${cleanService} (${cleanDest})`,
      train: {
        train_no: cleanTrain,
        boarding_station: cleanFrom,
        interchange_station: cleanTo,
        scheduled_arrival_iso: scheduledArrivalIso,
      },
      leg2: {
        service_id: cleanService,
        destination_city: cleanDest,
        departure_iso: leg2DepartureIso,
        fare_inr: cleanFare,
      },
    };

    let finalTrip = draftTrip;
    try {
      const saved = await api?.createTrip?.(draftTrip);
      if (saved && typeof saved === 'object') {
        finalTrip = { ...draftTrip, ...(saved.trip || saved) };
      }
    } catch {
      // Offline fallback: keep local trip
    }

    if (typeof onTripCreated === 'function') {
      onTripCreated(finalTrip);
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
            <Sparkles size={11} style={{ marginRight: 4 }} />
            <span>{lang === 'hi' ? 'टिकट पार्सर' : 'TICKET PARSER'}</span>
          </span>
        </div>

        <h2 className="fog-card-title" style={{ marginTop: 14 }}>
          {lang === 'hi' ? 'टिकट अपलोड करें' : 'Upload ticket'}
        </h2>
        <p className="fog-card-sub">
          {lang === 'hi'
            ? 'IRCTC या बस टिकट का स्क्रीनशॉट चुनें, या विवरण जांचकर यात्रा जोड़ें।'
            : 'Drop an IRCTC or bus screenshot for OCR parsing, or verify the legs below.'}
        </p>

        <label
          style={{
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            justifyContent: 'center',
            gap: 8,
            marginTop: 14,
            padding: '20px 14px',
            borderRadius: 16,
            border: '1.5px dashed #93c5fd',
            background: '#eff6ff',
            color: '#1d4ed8',
            cursor: 'pointer',
            textAlign: 'center',
          }}
        >
          <UploadCloud size={26} />
          <span style={{ fontSize: 13, fontWeight: 700 }}>
            {parsing
              ? lang === 'hi'
                ? 'स्क्रीनशॉट पढ़ा जा रहा है...'
                : 'Parsing screenshot with OCR...'
              : fileName
                ? fileName
                : lang === 'hi'
                  ? 'टिकट स्क्रीनशॉट चुनें (PNG / JPG)'
                  : 'Choose ticket screenshot (PNG / JPG)'}
          </span>
          <input
            type="file"
            accept="image/*"
            onChange={handleFileChange}
            style={{ display: 'none' }}
          />
        </label>

        {ocrStatus && (
          <p className="fog-card-sub" style={{ marginTop: 10, fontWeight: 600, color: '#1e40af' }}>
            {ocrStatus}
          </p>
        )}
      </div>

      <form
        onSubmit={handleCreateTrip}
        className="fog-card"
        style={{ display: 'flex', flexDirection: 'column', gap: 12 }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
          <FileText size={16} color="#2563eb" />
          <span className="fog-leg-label-blue">
            {lang === 'hi' ? 'पहचानी गई यात्रा' : 'PARSED JOURNEY LEGS'}
          </span>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 8 }}>
          <div>
            <label className="fog-card-sub" style={{ fontSize: 11, fontWeight: 700 }}>
              Train No
            </label>
            <input
              value={trainNo}
              onChange={(e) => setTrainNo(e.target.value)}
              className="fog-trip-select"
              style={{ marginTop: 4, padding: '9px 10px' }}
            />
          </div>
          <div>
            <label className="fog-card-sub" style={{ fontSize: 11, fontWeight: 700 }}>
              From
            </label>
            <input
              value={fromStation}
              onChange={(e) => setFromStation(e.target.value)}
              className="fog-trip-select"
              style={{ marginTop: 4, padding: '9px 10px' }}
            />
          </div>
          <div>
            <label className="fog-card-sub" style={{ fontSize: 11, fontWeight: 700 }}>
              To
            </label>
            <input
              value={toStation}
              onChange={(e) => setToStation(e.target.value)}
              className="fog-trip-select"
              style={{ marginTop: 4, padding: '9px 10px' }}
            />
          </div>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
          <div>
            <label className="fog-card-sub" style={{ fontSize: 11, fontWeight: 700 }}>
              Leg 2 Service
            </label>
            <input
              value={serviceId}
              onChange={(e) => setServiceId(e.target.value)}
              className="fog-trip-select"
              style={{ marginTop: 4, padding: '9px 10px' }}
            />
          </div>
          <div>
            <label className="fog-card-sub" style={{ fontSize: 11, fontWeight: 700 }}>
              Destination
            </label>
            <input
              value={destCity}
              onChange={(e) => setDestCity(e.target.value)}
              className="fog-trip-select"
              style={{ marginTop: 4, padding: '9px 10px' }}
            />
          </div>
        </div>

        <div>
          <label className="fog-card-sub" style={{ fontSize: 11, fontWeight: 700 }}>
            Leg 2 Fare (₹)
          </label>
          <input
            type="number"
            value={fareInr}
            onChange={(e) => setFareInr(e.target.value)}
            className="fog-trip-select"
            style={{ marginTop: 4, padding: '9px 10px' }}
          />
        </div>

        <button type="submit" className="fog-btn-blue" style={{ height: 46, marginTop: 4 }}>
          <CheckCircle2 size={16} />
          <span>{lang === 'hi' ? 'यात्रा सहेजें और देखें' : 'Save & open journey'}</span>
        </button>
      </form>
    </div>
  );
}