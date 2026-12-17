import React, { useEffect, useState } from 'react';
import { ArrowRight, Bus, ExternalLink, Search, Sparkles, TrainFront, X } from 'lucide-react';
import { api } from '../api';

export default function CompareFaresModal({ open, onClose, initialBackup = null, defaultFrom = 'NDLS', defaultTo = 'JP' }) {
  const [mode, setMode] = useState(initialBackup?.mode || 'train');
  const [fromQuery, setFromQuery] = useState(defaultFrom);
  const [toQuery, setToQuery] = useState(defaultTo);
  const [fromStations, setFromStations] = useState([]);
  const [toStations, setToStations] = useState([]);
  const [fromCode, setFromCode] = useState(defaultFrom);
  const [toCode, setToCode] = useState(defaultTo);
  const [toCity, setToCity] = useState(defaultTo);
  const [travelClass, setTravelClass] = useState('3A');
  const [date, setDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [services, setServices] = useState([]);
  const [loading, setLoading] = useState(false);
  const [activeServiceIdx, setActiveServiceIdx] = useState(0);

  useEffect(() => {
    if (!open) return;
    setFromCode(defaultFrom);
    setFromQuery(defaultFrom);
    setToCode(defaultTo);
    setToQuery(defaultTo);
    setToCity(defaultTo);
    if (initialBackup?.mode) setMode(initialBackup.mode);
  }, [open, defaultFrom, defaultTo, initialBackup]);

  useEffect(() => {
    if (!open) return;
    if (initialBackup) return; // Single backup view doesn't need route fetch initially
    let active = true;
    (async () => {
      try {
        const [fRes, tRes] = await Promise.all([
          api.searchStations(fromQuery),
          api.searchStations(toQuery),
        ]);
        if (!active) return;
        setFromStations(fRes.stations || []);
        setToStations(tRes.stations || []);
      } catch (_) {}
    })();
    return () => {
      active = false;
    };
  }, [open, initialBackup]);

  useEffect(() => {
    if (!open || initialBackup) return;
    let active = true;
    const t = setTimeout(async () => {
      try {
        const res = await api.searchStations(fromQuery);
        if (!active) return;
        const list = res.stations || [];
        setFromStations(list);
        const qUp = fromQuery.trim().toUpperCase();
        if (qUp && list.length > 0) {
          const exact = list.find((s) => s.code === qUp || s.name.toUpperCase() === qUp);
          const picked = exact || (!list.some((s) => s.code === fromCode) ? list[0] : null);
          if (picked && picked.code !== fromCode) setFromCode(picked.code);
        }
      } catch (_) {}
    }, 220);
    return () => {
      active = false;
      clearTimeout(t);
    };
  }, [fromQuery, open, initialBackup]);

  useEffect(() => {
    if (!open || initialBackup) return;
    let active = true;
    const t = setTimeout(async () => {
      try {
        const res = await api.searchStations(toQuery);
        if (!active) return;
        const list = res.stations || [];
        setToStations(list);
        const qUp = toQuery.trim().toUpperCase();
        if (qUp && list.length > 0) {
          const exact = list.find((s) => s.code === qUp || s.name.toUpperCase() === qUp);
          const picked = exact || (!list.some((s) => s.code === toCode) ? list[0] : null);
          if (picked && picked.code !== toCode) {
            setToCode(picked.code);
            setToCity(picked.name);
          }
        }
      } catch (_) {}
    }, 220);
    return () => {
      active = false;
      clearTimeout(t);
    };
  }, [toQuery, open, initialBackup]);

  const runCompare = async (overrideMode = mode) => {
    setLoading(true);
    try {
      const res = await api.compareFares({
        from_station: fromCode,
        to_station: toCode,
        to_city: toCity,
        mode: overrideMode,
        travel_class: travelClass,
        date,
      });
      setServices(res.services || []);
      setActiveServiceIdx(0);
    } catch (_) {
      setServices([]);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (open && !initialBackup) {
      runCompare(mode);
    }
  }, [open, initialBackup, fromCode, toCode, mode, travelClass]);

  if (!open) return null;

  const focusedComparison = initialBackup
    ? initialBackup.ota_comparison
    : services[activeServiceIdx]?.ota_comparison;

  const focusedTitle = initialBackup
    ? initialBackup.service_name
    : services[activeServiceIdx]?.service_name;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/45 p-4 backdrop-blur-sm">
      <div className="flex max-h-[92vh] w-full max-w-4xl flex-col overflow-hidden rounded-[20px] border border-slate-200 bg-white shadow-2xl">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-slate-200 px-6 py-4">
          <div>
            <h2 className="flex items-center gap-2 font-display text-lg font-bold text-slate-900">
              <Sparkles className="h-5 w-5 text-blue-600" />
              {initialBackup ? 'Compare All Booking Sites' : 'Compare Train & Bus Prices Across All Apps'}
            </h2>
            <p className="text-xs text-slate-500">
              {initialBackup
                ? `Side-by-side price check for ${initialBackup.service_id} with direct booking links.`
                : 'Compare IRCTC, EaseMyTrip, MakeMyTrip, Goibibo, ixigo, ConfirmTkt, redBus & AbhiBus in one place.'}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close fare comparison"
            className="rounded-xl p-2 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="overflow-y-auto p-6 space-y-5">
          {/* Standalone Route Search Bar */}
          {!initialBackup && (
            <div className="rounded-2xl border border-slate-200 bg-slate-50/80 p-4 space-y-3 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="inline-flex rounded-xl bg-slate-200/70 p-1">
                  <button
                    type="button"
                    onClick={() => setMode('train')}
                    className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 font-semibold transition ${
                      mode === 'train' ? 'bg-white text-blue-600 shadow-sm' : 'text-slate-600'
                    }`}
                  >
                    <TrainFront className="h-3.5 w-3.5" /> Trains
                  </button>
                  <button
                    type="button"
                    onClick={() => setMode('bus')}
                    className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 font-semibold transition ${
                      mode === 'bus' ? 'bg-white text-blue-600 shadow-sm' : 'text-slate-600'
                    }`}
                  >
                    <Bus className="h-3.5 w-3.5" /> Buses
                  </button>
                </div>

                <div className="flex items-center gap-2">
                  {mode === 'train' && (
                    <select
                      id="cmp-class"
                      name="travel_class"
                      aria-label="Train travel class"
                      value={travelClass}
                      onChange={(e) => setTravelClass(e.target.value)}
                      className="h-9 rounded-xl border border-slate-300 bg-white px-3 text-xs font-semibold text-slate-800"
                    >
                      <option value="2S">2S (Second Sitting)</option>
                      <option value="SL">SL (Sleeper)</option>
                      <option value="CC">CC (AC Chair Car)</option>
                      <option value="3A">3A (3rd AC)</option>
                      <option value="2A">2A (2nd AC)</option>
                    </select>
                  )}
                  <input
                    id="cmp-date"
                    name="date"
                    aria-label="Travel date"
                    type="date"
                    value={date}
                    onChange={(e) => setDate(e.target.value)}
                    className="h-9 rounded-xl border border-slate-300 bg-white px-3 text-xs text-slate-800"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <label htmlFor="cmp-from-search" className="font-semibold text-slate-700">
                    From Station
                  </label>
                  <input
                    id="cmp-from-search"
                    name="from_search"
                    value={fromQuery}
                    onChange={(e) => setFromQuery(e.target.value)}
                    placeholder="Search origin station..."
                    className="h-9 w-full rounded-xl border border-slate-300 bg-white px-3 text-xs"
                  />
                  <select
                    id="cmp-from-select"
                    name="from_station"
                    aria-label="Select origin station"
                    value={fromCode}
                    onChange={(e) => setFromCode(e.target.value)}
                    className="h-9 w-full rounded-xl border border-slate-300 bg-white px-3 text-xs"
                  >
                    {fromStations.map((st) => (
                      <option key={st.code} value={st.code}>
                        {st.code} — {st.name}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="space-y-1.5">
                  <label htmlFor="cmp-to-search" className="font-semibold text-slate-700">
                    To Station
                  </label>
                  <input
                    id="cmp-to-search"
                    name="to_search"
                    value={toQuery}
                    onChange={(e) => setToQuery(e.target.value)}
                    placeholder="Search destination station..."
                    className="h-9 w-full rounded-xl border border-slate-300 bg-white px-3 text-xs"
                  />
                  <select
                    id="cmp-to-select"
                    name="to_station"
                    aria-label="Select destination station"
                    value={toCode}
                    onChange={(e) => {
                      const code = e.target.value;
                      const st = toStations.find((x) => x.code === code);
                      setToCode(code);
                      setToCity(st ? st.name : code);
                    }}
                    className="h-9 w-full rounded-xl border border-slate-300 bg-white px-3 text-xs"
                  >
                    {toStations.map((st) => (
                      <option key={st.code} value={st.code}>
                        {st.code} — {st.name}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="flex justify-end">
                <button
                  type="button"
                  onClick={() => runCompare(mode)}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-4 py-2 font-semibold text-white hover:bg-blue-700"
                >
                  <Search className="h-3.5 w-3.5" /> Search &amp; Compare All Apps
                </button>
              </div>
            </div>
          )}

          {/* Matching Services List (for Route Explorer) */}
          {!initialBackup && (
            <div>
              <div className="mb-2 flex items-center justify-between">
                <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500">
                  {loading
                    ? 'Searching trains & calculating fares...'
                    : `${services.length} ${mode === 'train' ? 'Trains' : 'Bus Options'} Found (${fromCode} -> ${toCode})`}
                </h3>
              </div>
              {services.length > 0 && (
                <div className="grid max-h-48 grid-cols-1 gap-2 overflow-y-auto pr-1 sm:grid-cols-2">
                  {services.map((srv, idx) => {
                    const active = idx === activeServiceIdx;
                    return (
                      <button
                        key={srv.service_id}
                        type="button"
                        onClick={() => setActiveServiceIdx(idx)}
                        className={`flex items-center justify-between gap-2 rounded-2xl border p-3 text-left transition ${
                          active
                            ? 'border-blue-400 bg-blue-50/70 ring-2 ring-blue-500/15'
                            : 'border-slate-200 bg-white hover:bg-slate-50'
                        }`}
                      >
                        <div className="min-w-0">
                          <div className="truncate text-xs font-bold text-slate-900">{srv.service_name}</div>
                          <div className="mt-0.5 flex items-center gap-1.5 text-[11px] text-slate-500">
                            <span>Dep {srv.dep_time || '--:--'}</span>
                            <ArrowRight className="h-3 w-3" />
                            <span>Arr {srv.arr_time || '--:--'}</span>
                          </div>
                        </div>
                        <div className="shrink-0 text-right">
                          <div className="text-sm font-bold text-emerald-700">
                            Rs.{srv.ota_comparison?.lowest_total_inr}
                          </div>
                          <div className="text-[10px] font-semibold text-slate-500">
                            on {srv.ota_comparison?.best_provider}
                          </div>
                        </div>
                      </button>
                    );
                  })}
                </div>
              )}
            </div>
          )}

          {/* OTA Offer Cards (Skyscanner Comparison Table) */}
          {focusedComparison && (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h3 className="text-sm font-bold text-slate-900">{focusedTitle}</h3>
                  <p className="text-[11px] text-slate-500">{focusedComparison.note}</p>
                </div>
                <span className="rounded-full bg-emerald-100 px-3 py-1 text-xs font-bold text-emerald-800">
                  Lowest: Rs.{focusedComparison.lowest_total_inr} on {focusedComparison.best_provider}
                </span>
              </div>

              <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                {focusedComparison.offers.map((offer) => (
                  <div
                    key={offer.provider}
                    className={`flex items-center justify-between gap-3 rounded-2xl border p-4 ${
                      offer.is_cheapest
                        ? 'border-emerald-300 bg-emerald-50/60'
                        : 'border-slate-200 bg-white'
                    }`}
                  >
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="text-sm font-bold text-slate-900">{offer.provider}</span>
                        {offer.is_cheapest && (
                          <span className="rounded-full bg-emerald-600 px-2 py-0.5 text-[10px] font-bold text-white">
                            Best Price
                          </span>
                        )}
                        <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-semibold text-slate-600">
                          {offer.tag}
                        </span>
                      </div>
                      <p className="mt-1 text-[11px] text-slate-600">{offer.perk}</p>
                      <p className="mt-0.5 text-[10px] text-slate-400">
                        Base Rs.{offer.base_fare_inr}
                        {offer.fee_inr > 0 ? ` + Rs.${offer.fee_inr} fee` : ' + Rs.0 fee'}
                        {offer.discount_inr > 0 ? ` − Rs.${offer.discount_inr} promo` : ''}
                      </p>
                    </div>

                    <div className="shrink-0 text-right">
                      <div className="font-display text-lg font-bold text-slate-900">Rs.{offer.total_inr}</div>
                      <a
                        href={offer.redirect_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className={`mt-1 inline-flex items-center gap-1 rounded-xl px-3 py-1.5 text-xs font-semibold transition ${
                          offer.is_cheapest
                            ? 'bg-emerald-600 text-white hover:bg-emerald-700'
                            : 'bg-blue-600 text-white hover:bg-blue-700'
                        }`}
                      >
                        <span>Book</span>
                        <ExternalLink className="h-3 w-3" />
                      </a>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
