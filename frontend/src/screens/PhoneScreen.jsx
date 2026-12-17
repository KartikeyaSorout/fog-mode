import React, { useState } from 'react';
import { ArrowLeft } from 'lucide-react';

export default function PhoneScreen({
  t,
  phone,
  setPhone,
  backLabel,
  onBack,
  onSendCode,
  busy = false,
}) {
  const [localErr, setLocalErr] = useState('');

  const cleanDigits = (phone || '').replace(/\D/g, '');

  const handleSubmit = (e) => {
    e.preventDefault();
    if (cleanDigits.length !== 10) {
      setLocalErr(t.invalidMobile || 'Please enter a valid 10-digit mobile number.');
      return;
    }
    setLocalErr('');
    onSendCode(cleanDigits);
  };

  return (
    <section className="mx-auto w-full max-w-md rounded-[24px] border border-slate-200/80 bg-white p-8 shadow-sm">
      <form onSubmit={handleSubmit} className="space-y-4">
        <button
          type="button"
          onClick={onBack}
          className="inline-flex items-center gap-1 text-xs font-semibold text-slate-600 hover:text-slate-900"
        >
          <ArrowLeft className="h-3.5 w-3.5" /> {t.back} ({backLabel})
        </button>

        <h1 className="font-display text-2xl font-bold text-slate-900">{t.enterMobile}</h1>
        <p className="text-sm text-slate-600">{t.mobileSub}</p>

        <div className="flex items-center gap-2">
          <span className="rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-sm font-bold text-slate-700">
            +91
          </span>
          <input
            type="tel"
            maxLength={12}
            value={phone}
            onChange={(e) => {
              setPhone(e.target.value);
              if (localErr) setLocalErr('');
            }}
            className="w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm font-medium text-slate-900 focus:border-blue-600 focus:outline-none"
            placeholder="98765 43210"
          />
        </div>

        {localErr && <p className="text-xs font-semibold text-rose-600">{localErr}</p>}

        <button
          type="submit"
          disabled={busy}
          className="w-full rounded-xl bg-blue-600 px-5 py-3 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
        >
          {busy ? '...' : t.sendCode}
        </button>
      </form>
    </section>
  );
}