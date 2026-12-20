import React, { useEffect, useState } from 'react';
import {
  ArrowLeft,
  CheckCircle2,
  FileText,
  Search,
  Sparkles,
  Train,
  UploadCloud,
} from 'lucide-react';
import { api, normalizeTrip } from '../api';
import './Dashboard.css';

export default function UploadTicketScreen({
  t = {},
  lang = 'en',
  onBack,
  onTripCreated,
}) {
  const [fileName, setFileName] = useState('');
  const [trainQuery, setTrainQuery] = useState('12301 Howrah Rajdhani');
  const [trainNo, setTrainNo] = useState('12301');
  const [trainLabel, setTrainLabel] = useState('12301 • HOWRAH RAJDHANI');
  const [trainResults, setTrainResults] = useState([]);
  const [catalogTotal, setCatalogTotal] = useState(16512);
  const [showTrainMenu, setShowTrainMenu] = useState(false);

  const [stops, setStops] = useState([]);
  const [stopsLoading, setStopsLoading] = useState(false);
  const [unlistedTrain, setUnlistedTrain] = useState(false);

  const [fromStation, setFromStation] = useState('HWH');
  const [toStation, setToStation] = useState('NDLS');
  const [leg2Type, setLeg2Type] = useState('bus');
  const [serviceId, setServiceId] = useState('VOLVO-2330');
  const [destCity, setDestCity] = useState('Chandigarh');
  const [destStation, setDestStation] = useState('');
  const [fareInr, setFareInr] = useState('1160');
  const [connTrains, setConnTrains] = useState([]);

  const [scheduledArrivalIso, setScheduledArrivalIso] = useState('2026-12-18T10:05:00+05:30');
  const [leg2DepartureIso, setLeg2DepartureIso] = useState('2026-12-18T11:50:00+05:30');
  const [parsing, setParsing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [ocrStatus, setOcrStatus] = useState('');

  // Load initial catalog sample + stats on mount
  useEffect(() => {
    let active = true;
    api
      ?.searchTrains?.('', 120)
      .then((res) => {
        if (!active) return;
        const list = res?.trains || [];
        setTrainResults(list);
        if (res?.catalog?.trains) setCatalogTotal(Number(res.catalog.trains));
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);

  // Debounced search across all 16,500+ trains when user types number or name
  useEffect(() => {
    let active = true;
    const raw = trainQuery.trim();
    const token = raw.split(/\s+/)[0] || '';
    const searchVal =
      /^\d{4,5}$/.test(token) && raw === trainLabel ? token : raw;

    const timer = setTimeout(() => {
      api
        ?.searchTrains?.(searchVal === trainLabel ? '' : searchVal, 120)
        .then((res) => {
          if (!active) return;
          if (Array.isArray(res?.trains)) setTrainResults(res.trains);
          if (res?.catalog?.trains) setCatalogTotal(Number(res.catalog.trains));
        })
        .catch(() => {});
    }, 180);

    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [trainQuery, trainLabel]);

  // Hydrate real commercial stops whenever a 4-5 digit train number is active
  const hydrateStopsForTrain = async (candidateNo) => {
    const clean = String(candidateNo || '').trim();
    if (!/^\d{4,5}$/.test(clean)) return;
    setStopsLoading(true);
    try {
      const info = await api?.getTrainStops?.(clean);
      const list = info?.stops || [];
      if (list.length >= 2) {
        setStops(list);
        setUnlistedTrain(false);
        setTrainLabel(
          `${info.train?.number || clean} • ${info.train?.name || `Train ${clean}`}`
        );
        const firstCode = String(list[0].station_code || '').toUpperCase();
        const lastCode = String(list[list.length - 1].station_code || '').toUpperCase();
        setFromStation((prev) =>
          list.some((s) => s.station_code === prev) ? prev : firstCode
        );
        setToStation((prev) =>
          list.some((s) => s.station_code === prev && s.station_code !== firstCode)
            ? prev
            : lastCode
        );
      } else {
        setStops([]);
        setUnlistedTrain(true);
      }
    } catch {
      setStops([]);
      setUnlistedTrain(true);
    } finally {
      setStopsLoading(false);
    }
  };

  useEffect(() => {
    hydrateStopsForTrain(trainNo);
  }, [trainNo]);

  // Fetch connecting trains when interchange hub changes and leg2 is train
  useEffect(() => {
    if (!toStation || toStation.length < 2) return;
    let active = true;
    api
      ?.getConnections?.({ from_station: toStation, to_station: destStation })
      .then((res) => {
        if (active && Array.isArray(res?.trains)) {
          setConnTrains(res.trains.slice(0, 20));
        }
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [toStation, destStation]);

  const selectTrainFromCatalog = (tr) => {
    const num = String(tr.number || '').trim();
    const label = `${num} • ${tr.name || `Train ${num}`}`;
    setTrainNo(num);
    setTrainLabel(label);
    setTrainQuery(`${num} ${tr.name || ''}`.trim());
    setShowTrainMenu(false);
    if (tr.from_code) setFromStation(String(tr.from_code).toUpperCase());
    if (tr.to_code) setToStation(String(tr.to_code).toUpperCase());
  };

  const handleTrainInputChange = (val) => {
    setTrainQuery(val);
    setShowTrainMenu(true);
    const digitsMatch = val.match(/\b(\d{4,5})\b/);
    if (digitsMatch) {
      setTrainNo(digitsMatch[1]);
    } else if (/^\d{4,5}$/.test(val.trim())) {
      setTrainNo(val.trim());
    }
  };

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

      if (train.train_no || parsed.train_no) {
        const nextNo = String(train.train_no || parsed.train_no);
        setTrainNo(nextNo);
        setTrainQuery(nextNo);
      }
      if (train.boarding_station || parsed.from_station) {
        setFromStation(String(train.boarding_station || parsed.from_station).toUpperCase());
      }
      if (train.interchange_station || parsed.to_station) {
        setToStation(String(train.interchange_station || parsed.to_station).toUpperCase());
      }
      if (train.scheduled_arrival_iso) setScheduledArrivalIso(train.scheduled_arrival_iso);

      if (leg2.service_id || parsed.service_id) {
        const sid = String(leg2.service_id || parsed.service_id).toUpperCase();
        setServiceId(sid);
        if (/^\d{4,5}$/.test(sid)) setLeg2Type('train');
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
          ? 'टिकट विवरण भर दिया गया है — नीचे जांचें।'
          : 'Ticket details extracted — review legs below.'
      );
    } catch {
      setOcrStatus(
        lang === 'hi'
          ? 'ऑफ़लाइन ड्राफ़्ट मोड: नीचे ट्रेन चुनकर यात्रा जोड़ें।'
          : 'Using editable form — search any train below to continue.'
      );
    } finally {
      setParsing(false);
    }
  };

  const handleCreateTrip = async (e) => {
    e.preventDefault();
    setSaving(true);
    const cleanFare = Math.max(0, Number(fareInr) || 1160);
    const digitsMatch = trainQuery.match(/\b(\d{4,5})\b/);
    const cleanTrain = (digitsMatch?.[1] || trainNo || '12301').trim();
    const cleanFrom = (fromStation || 'HWH').trim().toUpperCase();
    const cleanTo = (toStation || 'NDLS').trim().toUpperCase();
    const cleanService = (serviceId || (leg2Type === 'train' ? '12015' : 'VOLVO-2330'))
      .trim()
      .toUpperCase();
    const cleanDest = (destCity || 'Chandigarh').trim();
    const effectiveLeg2Type =
      leg2Type === 'train' || /^\d{4,5}$/.test(cleanService) ? 'train' : 'bus';

    const draftTrip = {
      id: `trip-${Date.now()}`,
      train_no: cleanTrain,
      boarding_station: cleanFrom,
      interchange_station: cleanTo,
      destination_station: destStation.trim().toUpperCase(),
      destination_city: cleanDest,
      leg2_type: effectiveLeg2Type,
      leg2_service_id: cleanService,
      ticket_fare_inr: cleanFare,
      title: `${cleanTrain} (${cleanFrom} → ${cleanTo}) → ${cleanService} (${cleanDest})`,
      train: {
        train_no: cleanTrain,
        boarding_station: cleanFrom,
        interchange_station: cleanTo,
        scheduled_arrival_iso: scheduledArrivalIso,
      },
      leg2: {
        leg2_type: effectiveLeg2Type,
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
        finalTrip = normalizeTrip(saved.trip || saved);
      }
    } catch {
      finalTrip = normalizeTrip(draftTrip);
    } finally {
      setSaving(false);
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
            <span>
              {catalogTotal.toLocaleString('en-IN')}+ {lang === 'hi' ? 'ट्रेनें' : 'TRAINS'}
            </span>
          </span>
        </div>

        <h2 className="fog-card-title" style={{ marginTop: 14 }}>
          {lang === 'hi' ? 'कोई भी ट्रेन जोड़ें या टिकट अपलोड करें' : 'Add any train or upload ticket'}
        </h2>
        <p className="fog-card-sub">
          {lang === 'hi'
            ? 'भारत की 16,500+ ट्रेनों में से कोई भी नंबर या नाम खोजें, या टिकट स्क्रीनशॉट चुनें।'
            : 'Search any of 16,500+ Indian Railways trains below, or drop an IRCTC/bus screenshot.'}
        </p>

        <label
          style={{
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            justifyContent: 'center',
            gap: 8,
            marginTop: 14,
            padding: '16px 14px',
            borderRadius: 16,
            border: '1.5px dashed #93c5fd',
            background: '#eff6ff',
            color: '#1d4ed8',
            cursor: 'pointer',
            textAlign: 'center',
          }}
        >
          <UploadCloud size={24} />
          <span style={{ fontSize: 13, fontWeight: 700 }}>
            {parsing
              ? lang === 'hi'
                ? 'टिकट पढ़ा जा रहा है...'
                : 'Reading ticket details...'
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
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <FileText size={16} color="#2563eb" />
            <span className="fog-leg-label-blue">
              {lang === 'hi' ? 'यात्रा विवरण' : 'JOURNEY DETAILS'}
            </span>
          </div>
          <span className="fog-badge-slate" style={{ fontSize: 11 }}>
            {stopsLoading
              ? 'Loading stops...'
              : stops.length > 0
                ? `${stops.length} stops loaded`
                : unlistedTrain
                  ? `Custom train ${trainNo}`
                  : trainLabel}
          </span>
        </div>

        <div style={{ position: 'relative' }}>
          <label className="fog-card-sub" style={{ fontSize: 11, fontWeight: 700 }}>
            {lang === 'hi' ? 'पहली ट्रेन नंबर या नाम खोजें' : 'Leg 1 Train (Type any train no or name)'}
          </label>
          <div style={{ position: 'relative', marginTop: 4 }}>
            <Search
              size={15}
              style={{
                position: 'absolute',
                left: 11,
                top: '50%',
                transform: 'translateY(-50%)',
                color: '#64748b',
                pointerEvents: 'none',
              }}
            />
            <input
              value={trainQuery}
              onFocus={() => setShowTrainMenu(true)}
              onChange={(e) => handleTrainInputChange(e.target.value)}
              placeholder="e.g. 12417, 22436, Vande Bharat, Rajdhani"
              className="fog-trip-select"
              style={{ width: '100%', padding: '10px 12px 10px 34px', margin: 0 }}
            />
          </div>

          {showTrainMenu && trainResults.length > 0 && (
            <div
              style={{
                marginTop: 6,
                maxHeight: 220,
                overflowY: 'auto',
                borderRadius: 12,
                border: '1px solid #cbd5e1',
                background: '#ffffff',
                boxShadow: '0 10px 24px rgba(15, 23, 42, 0.12)',
                zIndex: 30,
              }}
            >
              <div
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  padding: '6px 10px',
                  fontSize: 11,
                  color: '#64748b',
                  borderBottom: '1px solid #e2e8f0',
                  background: '#f8fafc',
                }}
              >
                <span>
                  Showing {trainResults.length} matching trains ({catalogTotal.toLocaleString('en-IN')}+ catalog)
                </span>
                <button
                  type="button"
                  onClick={() => setShowTrainMenu(false)}
                  style={{
                    border: 'none',
                    background: 'transparent',
                    color: '#2563eb',
                    fontWeight: 700,
                    cursor: 'pointer',
                  }}
                >
                  Close
                </button>
              </div>
              {trainResults.map((tr) => (
                <button
                  key={tr.number}
                  type="button"
                  onClick={() => selectTrainFromCatalog(tr)}
                  style={{
                    width: '100%',
                    textAlign: 'left',
                    padding: '9px 12px',
                    border: 'none',
                    borderBottom: '1px solid #f1f5f9',
                    background: tr.number === trainNo ? '#eff6ff' : '#ffffff',
                    cursor: 'pointer',
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    gap: 8,
                  }}
                >
                  <span style={{ fontSize: 13, fontWeight: 700, color: '#0f172a' }}>
                    {tr.number} • {tr.name}
                  </span>
                  <span style={{ fontSize: 11, color: '#475569', whiteSpace: 'nowrap' }}>
                    {tr.from_code} → {tr.to_code}
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
          <div>
            <label className="fog-card-sub" style={{ fontSize: 11, fontWeight: 700 }}>
              From (Boarding Station)
            </label>
            {stops.length > 0 ? (
              <select
                value={fromStation}
                onChange={(e) => setFromStation(e.target.value)}
                className="fog-trip-select"
                style={{ marginTop: 4, padding: '9px 10px' }}
              >
                {stops.map((s) => (
                  <option key={`from-${s.station_code}-${s.seq}`} value={s.station_code}>
                    {s.station_code} — {s.station_name} ({(s.departure || s.arrival || '').slice(0, 5) || '--'})
                  </option>
                ))}
              </select>
            ) : (
              <input
                value={fromStation}
                onChange={(e) => setFromStation(e.target.value.toUpperCase())}
                placeholder="e.g. PRYJ"
                className="fog-trip-select"
                style={{ marginTop: 4, padding: '9px 10px' }}
              />
            )}
          </div>
          <div>
            <label className="fog-card-sub" style={{ fontSize: 11, fontWeight: 700 }}>
              To (Interchange Hub)
            </label>
            {stops.length > 0 ? (
              <select
                value={toStation}
                onChange={(e) => setToStation(e.target.value)}
                className="fog-trip-select"
                style={{ marginTop: 4, padding: '9px 10px' }}
              >
                {stops.map((s) => (
                  <option key={`to-${s.station_code}-${s.seq}`} value={s.station_code}>
                    {s.station_code} — {s.station_name} ({(s.arrival || s.departure || '').slice(0, 5) || '--'})
                  </option>
                ))}
              </select>
            ) : (
              <input
                value={toStation}
                onChange={(e) => setToStation(e.target.value.toUpperCase())}
                placeholder="e.g. NDLS"
                className="fog-trip-select"
                style={{ marginTop: 4, padding: '9px 10px' }}
              />
            )}
          </div>
        </div>

        <div style={{ display: 'flex', gap: 8 }}>
          <button
            type="button"
            onClick={() => {
              setLeg2Type('bus');
              if (!serviceId || /^\d{4,5}$/.test(serviceId)) setServiceId('VOLVO-2330');
            }}
            className={leg2Type === 'bus' ? 'fog-btn-blue' : 'fog-btn-outline'}
            style={{ flex: 1, height: 36, fontSize: 12 }}
          >
            Connecting Bus / Cab
          </button>
          <button
            type="button"
            onClick={() => {
              setLeg2Type('train');
              if (!/^\d{4,5}$/.test(serviceId)) {
                setServiceId(connTrains[0]?.number || '12015');
              }
            }}
            className={leg2Type === 'train' ? 'fog-btn-blue' : 'fog-btn-outline'}
            style={{ flex: 1, height: 36, fontSize: 12 }}
          >
            <Train size={13} style={{ marginRight: 4 }} />
            <span>Connecting Train</span>
          </button>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
          <div>
            <label className="fog-card-sub" style={{ fontSize: 11, fontWeight: 700 }}>
              {leg2Type === 'train' ? 'Leg 2 Train No / Pickup' : 'Leg 2 Bus / Service ID'}
            </label>
            <input
              value={serviceId}
              onChange={(e) => setServiceId(e.target.value)}
              placeholder={leg2Type === 'train' ? 'e.g. 12015' : 'VOLVO-2330'}
              className="fog-trip-select"
              style={{ marginTop: 4, padding: '9px 10px' }}
            />
            {leg2Type === 'train' && connTrains.length > 0 && (
              <select
                value=""
                onChange={(e) => {
                  const chosen = connTrains.find((c) => c.number === e.target.value);
                  if (chosen) {
                    setServiceId(chosen.number);
                    if (chosen.arr_station_name) setDestCity(chosen.arr_station_name);
                    if (chosen.arr_station) setDestStation(chosen.arr_station);
                  }
                }}
                className="fog-trip-select"
                style={{ marginTop: 6, padding: '7px 8px', fontSize: 11 }}
              >
                <option value="">Pick real train from {toStation}...</option>
                {connTrains.map((c) => (
                  <option key={`${c.number}-${c.dep_station}`} value={c.number}>
                    {c.number} {c.name} ({(c.dep_time || '').slice(0, 5)} → {c.arr_station})
                  </option>
                ))}
              </select>
            )}
          </div>
          <div>
            <label className="fog-card-sub" style={{ fontSize: 11, fontWeight: 700 }}>
              Destination City
            </label>
            <input
              value={destCity}
              onChange={(e) => setDestCity(e.target.value)}
              placeholder="e.g. Chandigarh, Jaipur"
              className="fog-trip-select"
              style={{ marginTop: 4, padding: '9px 10px' }}
            />
          </div>
        </div>

        <div>
          <label className="fog-card-sub" style={{ fontSize: 11, fontWeight: 700 }}>
            Leg 2 Ticket Fare (₹)
          </label>
          <input
            type="number"
            value={fareInr}
            onChange={(e) => setFareInr(e.target.value)}
            className="fog-trip-select"
            style={{ marginTop: 4, padding: '9px 10px' }}
          />
        </div>

        <button
          type="submit"
          disabled={saving}
          className="fog-btn-blue"
          style={{ height: 46, marginTop: 4 }}
        >
          <CheckCircle2 size={16} />
          <span>
            {saving
              ? lang === 'hi'
                ? 'यात्रा बन रही है...'
                : 'Building live trip...'
              : lang === 'hi'
                ? 'यात्रा सहेजें और देखें'
                : 'Save & track this train'}
          </span>
        </button>
      </form>
    </div>
  );
}
