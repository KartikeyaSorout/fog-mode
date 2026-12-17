import React from 'react';
import { ArrowLeft, Upload } from 'lucide-react';

export default function UploadTicketScreen({
  ticketFileName,
  setTicketFileName,
  draftTicket,
  setDraftTicket,
  busy,
  onBack,
  onConfirm,
  onOpenCustomModal,
  onFileToast,
}) {
  return (
    <section className="mx-auto w-full max-w-2xl rounded-[24px] border border-slate-200/80 bg-white p-6 shadow-sm md:p-8">
      <button
        type="button"
        onClick={onBack}
        className="mb-4 inline-flex items-center gap-1 text-xs font-semibold text-slate-600 hover:text-slate-900"
      >
        <ArrowLeft className="h-3.5 w-3.5" /> Back
      </button>

      <h1 className="font-display text-2xl font-bold text-slate-900">Upload your ticket</h1>
      <p className="mt-1 text-sm text-slate-600">
        Add a screenshot to prefill train and connecting ride details, then confirm before watching.
      </p>

      <form onSubmit={onConfirm} className="mt-6 space-y-5">
        <label className="flex cursor-pointer flex-col items-center justify-center rounded-2xl border-2 border-dashed border-slate-300 bg-slate-50/70 p-6 text-center transition hover:border-blue-400 hover:bg-blue-50/40">
          <Upload className="h-6 w-6 text-blue-600" />
          <span className="mt-2 text-sm font-semibold text-slate-800">
            {ticketFileName || 'Choose ticket-screenshot.png'}
          </span>
          <span className="mt-1 text-xs text-slate-500">PNG, JPG, or PDF screenshot</span>
          <input
            type="file"
            accept="image/*,.pdf"
            className="hidden"
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) {
                setTicketFileName(f.name);
                onFileToast?.(f.name);
              }
            }}
          />
        </label>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div className="space-y-3 rounded-2xl border border-slate-200 bg-slate-50/60 p-4">
            <div className="text-xs font-bold uppercase text-blue-700">
              Please check • Leg 1 Train
            </div>
            <input
              value={draftTicket.train_no}
              onChange={(e) => setDraftTicket((d) => ({ ...d, train_no: e.target.value }))}
              placeholder="Train number (e.g. 12301)"
              className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2.5 text-sm"
            />
            <div className="grid grid-cols-2 gap-2">
              <input
                value={draftTicket.boarding_station}
                onChange={(e) =>
                  setDraftTicket((d) => ({ ...d, boarding_station: e.target.value.toUpperCase() }))
                }
                placeholder="From (CNB)"
                className="rounded-xl border border-slate-300 bg-white px-3 py-2.5 text-sm"
              />
              <input
                value={draftTicket.interchange_station}
                onChange={(e) =>
                  setDraftTicket((d) => ({
                    ...d,
                    interchange_station: e.target.value.toUpperCase(),
                  }))
                }
                placeholder="To (NDLS)"
                className="rounded-xl border border-slate-300 bg-white px-3 py-2.5 text-sm"
              />
            </div>
          </div>

          <div className="space-y-3 rounded-2xl border border-slate-200 bg-slate-50/60 p-4">
            <div className="text-xs font-bold uppercase text-orange-700">
              Please check • Leg 2 Ride
            </div>
            <input
              value={draftTicket.destination_city}
              onChange={(e) =>
                setDraftTicket((d) => ({ ...d, destination_city: e.target.value }))
              }
              placeholder="Destination (Chandigarh)"
              className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2.5 text-sm"
            />
            <div className="grid grid-cols-2 gap-2">
              <input
                value={draftTicket.service_id}
                onChange={(e) => setDraftTicket((d) => ({ ...d, service_id: e.target.value }))}
                placeholder="Bus / Ride"
                className="rounded-xl border border-slate-300 bg-white px-3 py-2.5 text-sm"
              />
              <input
                type="number"
                value={draftTicket.leg2_fare_inr}
                onChange={(e) =>
                  setDraftTicket((d) => ({ ...d, leg2_fare_inr: e.target.value }))
                }
                placeholder="Fare (INR)"
                className="rounded-xl border border-slate-300 bg-white px-3 py-2.5 text-sm"
              />
            </div>
          </div>
        </div>

        <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
          <button
            type="submit"
            disabled={busy}
            className="w-full rounded-xl bg-blue-600 px-5 py-3 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-50 sm:w-auto"
          >
            Yes, this is correct — Start watching
          </button>
          <button
            type="button"
            onClick={onOpenCustomModal}
            className="w-full rounded-xl border border-slate-300 bg-white px-4 py-3 text-sm font-semibold text-slate-700 hover:bg-slate-50 sm:w-auto"
          >
            Edit full details
          </button>
        </div>
      </form>
    </section>
  );
}