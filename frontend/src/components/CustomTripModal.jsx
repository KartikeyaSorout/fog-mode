import React, { useEffect, useState } from 'react';
import { Search, TrainFront, X } from 'lucide-react';
import { api } from '../api';

export default function CustomTripModal({ open, onClose, onCreate, busy }) {
  const [trainQuery, setTrainQuery] = useState('12301');
  const [trainResults, setTrainResults] = useState([]);
  const [selectedTrainInfo, setSelectedTrainInfo] = useState(null);
  const [stops, setStops] = useState([]);

  const [destQuery, setDestQuery] = useState('');
  const [destStations, setDestStations] = useState([]);
  const [connTrains, setConnTrains] = useState([]);
  const [busHubs, setBusHubs] = useState([]);

  const [form, setForm] = useState({
    train_no: '12301',
    train_name: 'Howrah - New Delhi Rajdhani Express',
    boarding_station: 'CNB',
    interchange_station: 'NDLS',
    leg2_type: 'bus',
    leg2_service_id: 'ZING-CDG-2345',
    leg2_departure_station: 'ISBT Kashmiri Gate',
    destination_station: 'CDG',
    destination_city: 'Chandigarh',
    reported_delay_min: 35,
    stale_min: 50,
    ticket_fare_inr: 1400,
    refund_cutoff_in_min: 24,
    recoverable_refund_inr: 1120,
    mobility_profile: 'standard_luggage',
    pnr_linked: false,
    boarded: true,
  });

  const set = (k, v) => setForm((p) => ({ ...p, [k]: v }));

  // Load initial train 12301 stops + search results when modal opens
  useEffect(() => {
    if (!open) return;
    let active = true;
    (async () => {
      try {
        const [trRes, stRes, info] = await Promise.all([
          api.searchTrains(trainQuery),
          api.searchStations(''),
          api.getTrainStops(form.train_no).catch(() => null),
        ]);
        if (!active) return;
        setTrainResults(trRes.trains || []);
        setDestStations(stRes.stations || []);
        if (info && info.stops) {
          setSelectedTrainInfo(info.train);
          const all = info.stops;
          const halts = all.filter((s, idx) => idx === 0 || idx === all.length - 1 || s.arrival !== s.departure);
          setStops(halts.length >= 2 ? halts : all);
        }
      } catch (_) {}
    })();
    return () => {
      active = false;
    };
  }, [open]);

  // Search trains across all 5,208+ real trains and auto-sync selection on exact/single match
  useEffect(() => {
    if (!open) return;
    let active = true;
    const t = setTimeout(async () => {
      try {
        const res = await api.searchTrains(trainQuery);
        if (!active) return;
        const list = res.trains || [];
        setTrainResults(list);
        const qClean = trainQuery.trim();
        const exact = list.find((tr) => tr.number === qClean);
        const curMissing = list.length > 0 && !list.some((tr) => tr.number === form.train_no);
        if (exact && exact.number !== form.train_no) {
          handlePickTrain(exact.number);
        } else if (curMissing) {
          handlePickTrain(list[0].number);
        } else if (list.length === 0 && /^\d{4,5}$/.test(qClean) && qClean !== form.train_no) {
          setSelectedTrainInfo(null);
          setForm((p) => ({
            ...p,
            train_no: qClean,
            train_name: `Train ${qClean}`,
          }));
        }
      } catch (_) {}
    }, 220);
    return () => {
      active = false;
      clearTimeout(t);
    };
  }, [trainQuery, open]);

  // Search stations across all 8,990 real stations and sync destination state
  useEffect(() => {
    if (!open) return;
    let active = true;
    const t = setTimeout(async () => {
      try {
        const res = await api.searchStations(destQuery);
        if (!active) return;
        const list = res.stations || [];
        setDestStations(list);
        const qUp = destQuery.trim().toUpperCase();
        if (qUp && list.length > 0) {
          const exact = list.find((st) => st.code === qUp || st.name.toUpperCase() === qUp);
          const curMissing = !list.some((st) => st.code === form.destination_station);
          const picked = exact || (curMissing ? list[0] : null);
          if (picked && picked.code !== form.destination_station) {
            setForm((p) => ({
              ...p,
              destination_station: picked.code,
              destination_city: picked.name,
            }));
          }
        }
      } catch (_) {}
    }, 220);
    return () => {
      active = false;
      clearTimeout(t);
    };
  }, [destQuery, open]);

  // Refresh connecting trains & bus hubs whenever interchange or destination changes
  useEffect(() => {
    if (!open || !form.interchange_station) return;
    let active = true;
    (async () => {
      try {
        const xferStop = stops.find((s) => s.station_code === form.interchange_station);
        const afterHhmm = xferStop ? (xferStop.arrival || xferStop.departure || '') : '';
        const res = await api.getConnections(form.interchange_station, form.destination_station, afterHhmm);
        if (!active) return;
        const trs = res.trains || [];
        const hubs = res.bus_hubs || [];
        setConnTrains(trs);
        setBusHubs(hubs);
        if (form.leg2_type === 'train') {
          setForm((p) => {
            const updates = { ...p, leg2_departure_station: p.interchange_station };
            if (trs.length > 0 && !trs.some((x) => x.number === p.leg2_service_id)) {
              updates.leg2_service_id = trs[0].number;
            } else if (trs.length === 0 && p.leg2_service_id === 'ZING-CDG-2345') {
              updates.leg2_service_id = '';
            }
            return updates;
          });
        } else if (form.leg2_type === 'bus' && hubs.length) {
          setForm((p) => {
            const validHub = hubs.some((b) => b.hub === p.leg2_departure_station);
            const nextHub = validHub ? p.leg2_departure_station : hubs[0].hub;
            const nextId =
              p.leg2_service_id === 'ZING-CDG-2345' && p.destination_station !== 'CDG'
                ? `BUS-${p.destination_station || 'NEXT'}`
                : p.leg2_service_id;
            return {
              ...p,
              leg2_departure_station: nextHub,
              leg2_service_id: nextId,
            };
          });
        }
      } catch (_) {}
    })();
    return () => {
      active = false;
    };
  }, [form.interchange_station, form.destination_station, form.leg2_type, open, stops]);

  const handlePickTrain = async (trainNo) => {
    try {
      const info = await api.getTrainStops(trainNo);
      if (info && info.stops?.length) {
        setSelectedTrainInfo(info.train);
        const all = info.stops;
        const halts = all.filter((s, idx) => idx === 0 || idx === all.length - 1 || s.arrival !== s.departure);
        const usable = halts.length >= 2 ? halts : all;
        setStops(usable);
        const first = usable[0].station_code;
        const last = usable[usable.length - 1].station_code;
        const midOrFirst = usable.length > 3 ? usable[Math.floor(usable.length / 2)].station_code : first;
        setForm((p) => ({
          ...p,
          train_no: info.train.number,
          train_name: info.train.name,
          boarding_station: midOrFirst,
          interchange_station: last,
        }));
      }
    } catch (_) {}
  };

  if (!open) return null;

  const submit = (e) => {
    e.preventDefault();
    onCreate({
      ...form,
      recoverable_refund_inr: Math.round(form.ticket_fare_inr * 0.8),
    });
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/45 p-4 backdrop-blur-sm">
      <div className="max-h-[92vh] w-full max-w-2xl overflow-y-auto rounded-[20px] border border-slate-200 bg-white p-6 shadow-2xl">
        <div className="mb-4 flex items-center justify-between">
          <div>
            <h2 className="font-display text-lg font-bold text-slate-900">Check Any Indian Train Connection</h2>
            <p className="text-xs text-slate-500">
              Search all 5,208 Indian Railways trains &amp; 8,990 stations with real stop schedules.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close trip form"
            className="rounded-xl p-2 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <form onSubmit={submit} className="space-y-4 text-xs">
          {/* Leg 1 Search & Real Stops */}
          <div className="rounded-2xl border border-slate-200 bg-slate-50/70 p-4 space-y-3">
            <div className="flex items-center justify-between">
              <span className="font-bold text-slate-800">1. First Train (Search by Number or Name)</span>
              {selectedTrainInfo && (
                <span className="rounded-full bg-blue-50 px-2.5 py-0.5 text-[11px] font-semibold text-blue-700">
                  {selectedTrainInfo.number} &bull; {stops.length} stops
                </span>
              )}
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div className="flex flex-col gap-1">
                <label htmlFor="trip-train-search" className="font-semibold text-slate-700">
                  Search Train
                </label>
                <div className="relative">
                  <Search className="pointer-events-none absolute left-3 top-3 h-4 w-4 text-slate-400" />
                  <input
                    id="trip-train-search"
                    name="train_search"
                    className="h-10 w-full rounded-xl border border-slate-300 bg-white pl-9 pr-3 text-xs text-slate-900 focus:border-blue-600 focus:outline-none"
                    placeholder="e.g. 12301, Rajdhani, Shatabdi..."
                    value={trainQuery}
                    onChange={(e) => setTrainQuery(e.target.value)}
                  />
                </div>
              </div>

              <div className="flex flex-col gap-1">
                <label htmlFor="trip-train-select" className="font-semibold text-slate-700">
                  Select Matching Train
                </label>
                <select
                  id="trip-train-select"
                  name="train_no"
                  className="h-10 rounded-xl border border-slate-300 bg-white px-3 text-xs text-slate-900"
                  value={form.train_no}
                  onChange={(e) => handlePickTrain(e.target.value)}
                >
                  {trainResults.length > 0 ? (
                    trainResults.map((tr) => (
                      <option key={tr.number} value={tr.number}>
                        {tr.number} — {tr.name} ({tr.from_code} &rarr; {tr.to_code})
                      </option>
                    ))
                  ) : (
                    <option value={form.train_no}>
                      {form.train_no} — Custom / Unlisted Train
                    </option>
                  )}
                </select>
              </div>
            </div>

            {(stops.length > 0 || destStations.length > 0) && (
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div className="flex flex-col gap-1">
                  <label htmlFor="trip-boarding" className="font-semibold text-slate-700">
                    Your Boarding Stop
                  </label>
                  <select
                    id="trip-boarding"
                    name="boarding_station"
                    className="h-10 rounded-xl border border-slate-300 bg-white px-3 text-xs text-slate-900"
                    value={form.boarding_station}
                    onChange={(e) => {
                      const nextBoard = e.target.value;
                      const activeStops = stops.length > 0 ? stops : destStations.map((s, i) => ({ seq: i, station_code: s.code, station_name: s.name }));
                      const bIdx = activeStops.findIndex((s) => s.station_code === nextBoard);
                      const iIdx = activeStops.findIndex((s) => s.station_code === form.interchange_station);
                      if (stops.length > 0 && bIdx >= 0 && iIdx >= 0 && bIdx >= iIdx) {
                        setForm((p) => ({
                          ...p,
                          boarding_station: nextBoard,
                          interchange_station: activeStops[activeStops.length - 1].station_code,
                        }));
                      } else {
                        set('boarding_station', nextBoard);
                      }
                    }}
                  >
                    {(stops.length > 0
                      ? stops.slice(0, Math.max(1, stops.length - 1))
                      : destStations.map((s, i) => ({ seq: i, station_code: s.code, station_name: s.name }))
                    ).map((s) => (
                      <option key={`${s.seq}-${s.station_code}`} value={s.station_code}>
                        {s.station_code} — {s.station_name}{(s.departure || s.arrival) ? ` (${(s.departure || s.arrival || '').slice(0, 5)})` : ''}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="flex flex-col gap-1">
                  <label htmlFor="trip-interchange" className="font-semibold text-slate-700">
                    Transfer Stop (Get Off Here)
                  </label>
                  <select
                    id="trip-interchange"
                    name="interchange_station"
                    className="h-10 rounded-xl border border-slate-300 bg-white px-3 text-xs text-slate-900"
                    value={form.interchange_station}
                    onChange={(e) => set('interchange_station', e.target.value)}
                  >
                    {(stops.length > 0
                      ? stops.slice(1)
                      : destStations.map((s, i) => ({ seq: i, station_code: s.code, station_name: s.name }))
                    ).map((s) => (
                      <option key={`${s.seq}-${s.station_code}`} value={s.station_code}>
                        {s.station_code} — {s.station_name}{(s.arrival || s.departure) ? ` (${(s.arrival || s.departure || '').slice(0, 5)})` : ''}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
            )}
          </div>

          {/* Leg 2: Real Connecting Train or Bus Hub */}
          <div className="rounded-2xl border border-slate-200 bg-slate-50/70 p-4 space-y-3">
            <div className="font-bold text-slate-800">2. Connecting Ride From {form.interchange_station}</div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div className="flex flex-col gap-1">
                <label htmlFor="trip-leg2-type" className="font-semibold text-slate-700">
                  Second Ride Type
                </label>
                <select
                  id="trip-leg2-type"
                  name="leg2_type"
                  className="h-10 rounded-xl border border-slate-300 bg-white px-3 text-xs text-slate-900"
                  value={form.leg2_type}
                  onChange={(e) => {
                    const mode = e.target.value;
                    set('leg2_type', mode);
                    if (mode === 'train') {
                      set('leg2_departure_station', form.interchange_station);
                      if (connTrains.length > 0) set('leg2_service_id', connTrains[0].number);
                    } else if (busHubs.length > 0) {
                      set('leg2_departure_station', busHubs[0].hub);
                    }
                  }}
                >
                  <option value="bus">Volvo / State Bus</option>
                  <option value="train">Connecting Train</option>
                </select>
              </div>

              <div className="flex flex-col gap-1">
                <label htmlFor="trip-dest-search" className="font-semibold text-slate-700">
                  Search Final Destination Station (8,990 stations)
                </label>
                <input
                  id="trip-dest-search"
                  name="dest_search"
                  className="h-10 rounded-xl border border-slate-300 bg-white px-3 text-xs text-slate-900"
                  placeholder="Type city or code (e.g. Jaipur, BSB, LKO)..."
                  value={destQuery}
                  onChange={(e) => setDestQuery(e.target.value)}
                />
              </div>

              <div className="flex flex-col gap-1">
                <label htmlFor="trip-dest-station" className="font-semibold text-slate-700">
                  Final Destination
                </label>
                <select
                  id="trip-dest-station"
                  name="destination_station"
                  className="h-10 rounded-xl border border-slate-300 bg-white px-3 text-xs text-slate-900"
                  value={form.destination_station}
                  onChange={(e) => {
                    const code = e.target.value;
                    const st = destStations.find((x) => x.code === code);
                    setForm((p) => ({
                      ...p,
                      destination_station: code,
                      destination_city: st ? st.name : code,
                    }));
                  }}
                >
                  {destStations.map((st) => (
                    <option key={st.code} value={st.code}>
                      {st.code} — {st.name}{(st.state || st.zone) ? ` (${st.state || st.zone})` : ''}
                    </option>
                  ))}
                </select>
              </div>

              {form.leg2_type === 'bus' ? (
                <div className="flex flex-col gap-1">
                  <label htmlFor="trip-leg2-pickup" className="font-semibold text-slate-700">
                    Bus Pickup Stand Near {form.interchange_station}
                  </label>
                  <select
                    id="trip-leg2-pickup"
                    name="leg2_departure_station"
                    className="h-10 rounded-xl border border-slate-300 bg-white px-3 text-xs text-slate-900"
                    value={form.leg2_departure_station}
                    onChange={(e) => set('leg2_departure_station', e.target.value)}
                  >
                    {busHubs.map((b) => (
                      <option key={b.hub} value={b.hub}>
                        {b.hub} ({b.city})
                      </option>
                    ))}
                  </select>
                </div>
              ) : (
                <div className="flex flex-col gap-1">
                  <label htmlFor="trip-leg2-train" className="font-semibold text-slate-700">
                    Real Connecting Train ({connTrains.length} found)
                  </label>
                  <select
                    id="trip-leg2-train"
                    name="leg2_service_id"
                    className="h-10 rounded-xl border border-slate-300 bg-white px-3 text-xs text-slate-900"
                    value={form.leg2_service_id}
                    onChange={(e) => set('leg2_service_id', e.target.value)}
                  >
                    {connTrains.length > 0 ? (
                      connTrains.map((ct) => {
                        const xferStop = stops.find((s) => s.station_code === form.interchange_station);
                        const xferHhmm = (xferStop?.arrival || xferStop?.departure || '').slice(0, 5);
                        const depHhmm = (ct.dep_time || '').slice(0, 5);
                        const nextDay = xferHhmm && depHhmm && depHhmm < xferHhmm;
                        return (
                          <option key={ct.number} value={ct.number}>
                            {ct.number} — {ct.name} (Dep {depHhmm}
                            {nextDay ? ', Next day' : ''})
                          </option>
                        );
                      })
                    ) : (
                      <option value={form.leg2_service_id}>{form.leg2_service_id}</option>
                    )}
                  </select>
                </div>
              )}
            </div>
          </div>

          {/* Step 3: Delay & Refund Info */}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <label htmlFor="trip-reported-delay" className="flex flex-col gap-1">
              <span className="font-semibold text-slate-700">Current Delay (mins)</span>
              <input
                id="trip-reported-delay"
                name="reported_delay_min"
                type="number"
                className="h-10 rounded-xl border border-slate-300 bg-white px-3 text-xs text-slate-900"
                value={form.reported_delay_min}
                onChange={(e) => set('reported_delay_min', Number(e.target.value))}
              />
            </label>

            <label htmlFor="trip-stale-min" className="flex flex-col gap-1">
              <span className="font-semibold text-slate-700">Feed Age (mins old)</span>
              <input
                id="trip-stale-min"
                name="stale_min"
                type="number"
                className="h-10 rounded-xl border border-slate-300 bg-white px-3 text-xs text-slate-900"
                value={form.stale_min}
                onChange={(e) => set('stale_min', Number(e.target.value))}
              />
            </label>

            <label htmlFor="trip-mobility" className="flex flex-col gap-1">
              <span className="font-semibold text-slate-700">Traveling With</span>
              <select
                id="trip-mobility"
                name="mobility_profile"
                className="h-10 rounded-xl border border-slate-300 bg-white px-3 text-xs text-slate-900"
                value={form.mobility_profile}
                onChange={(e) => set('mobility_profile', e.target.value)}
              >
                <option value="solo_light">Just me (light bag)</option>
                <option value="standard_luggage">Winter luggage</option>
                <option value="family_elders">Family / seniors</option>
              </select>
            </label>

            <label htmlFor="trip-fare-inr" className="flex flex-col gap-1">
              <span className="font-semibold text-slate-700">2nd Ticket Price (Rs.)</span>
              <input
                id="trip-fare-inr"
                name="ticket_fare_inr"
                type="number"
                className="h-10 rounded-xl border border-slate-300 bg-white px-3 text-xs text-slate-900"
                value={form.ticket_fare_inr}
                onChange={(e) => set('ticket_fare_inr', Number(e.target.value))}
              />
            </label>

            <label htmlFor="trip-refund-cutoff" className="flex flex-col gap-1">
              <span className="font-semibold text-slate-700">Refund Cutoff (mins left)</span>
              <input
                id="trip-refund-cutoff"
                name="refund_cutoff_in_min"
                type="number"
                className="h-10 rounded-xl border border-slate-300 bg-white px-3 text-xs text-slate-900"
                value={form.refund_cutoff_in_min}
                onChange={(e) => set('refund_cutoff_in_min', Number(e.target.value))}
              />
            </label>

            <label htmlFor="trip-service-label" className="flex flex-col gap-1">
              <span className="font-semibold text-slate-700">2nd Ride Label</span>
              <input
                id="trip-service-label"
                name="leg2_service_id"
                className="h-10 rounded-xl border border-slate-300 bg-white px-3 text-xs text-slate-900"
                value={form.leg2_service_id}
                onChange={(e) => set('leg2_service_id', e.target.value)}
              />
            </label>
          </div>

          <div className="flex flex-wrap items-center gap-5 pt-1 text-sm text-slate-700">
            <label htmlFor="trip-boarded" className="flex items-center gap-2">
              <input
                id="trip-boarded"
                name="boarded"
                type="checkbox"
                className="h-4 w-4 rounded border-slate-300 text-blue-600"
                checked={form.boarded}
                onChange={(e) => set('boarded', e.target.checked)}
              />
              Already on the first train
            </label>
            {form.leg2_type === 'train' && (
              <label htmlFor="trip-pnr-linked" className="flex items-center gap-2">
                <input
                  id="trip-pnr-linked"
                  name="pnr_linked"
                  type="checkbox"
                  className="h-4 w-4 rounded border-slate-300 text-blue-600"
                  checked={form.pnr_linked}
                  onChange={(e) => set('pnr_linked', e.target.checked)}
                />
                IRCTC Linked Connecting PNR
              </label>
            )}
          </div>

          <div className="flex justify-end gap-2.5 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded-xl border border-slate-300 bg-white px-5 py-2.5 text-sm font-semibold text-slate-700 hover:bg-slate-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={busy}
              className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
            >
              <TrainFront className="h-4 w-4" />
              <span>{busy ? 'Setting Up...' : 'Start Watching Trip'}</span>
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
