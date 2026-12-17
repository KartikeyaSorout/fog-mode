import React, { useEffect, useState } from 'react';
import { ArrowLeft } from 'lucide-react';

export default function OtpScreen({
  t,
  phone,
  otpInput,
  setOtpInput,
  expectedOtp,
  onChangeNumber,
  onResend,
  onVerify,
}) {
  const [secondsLeft, setSecondsLeft] = useState(30);
  const [otpErr, setOtpErr] = useState('');

  useEffect(() => {
    setSecondsLeft(30);
  }, [phone, expectedOtp]);

  useEffect(() => {
    if (secondsLeft <= 0) return;
    const id = setInterval(() => {
      setSecondsLeft((s) => (s > 0 ? s - 1 : 0));
    }, 1000);
    return () => clearInterval(id);
  }, [secondsLeft]);

  const handleVerifyClick = () => {
    if (otpInput.length !== 6) {
      setOtpErr(t.otpLengthErr || 'Enter the 6-digit code.');
      return;
    }
    if (expectedOtp && otpInput !== expectedOtp) {
      setOtpErr(t.otpMismatchErr || 'Incorrect code. Please check and try again.');
      return;
    }
    setOtpErr('');
    onVerify();
  };

  return (
    <section className="mx-auto w-full max-w-md rounded-[24px] border border-slate-200/80 bg-white p-8 shadow-sm">
      <div className="space-y-4">
        <button
          type="button"
          onClick={onChangeNumber}
          className="inline-flex items-center gap-1 text-xs font-semibold text-slate-600 hover:text-slate-900"
        >
          <ArrowLeft className="h-3.5 w-3.5" /> {t.changeNumber}
        </button>

        <h1 className="font-display text-2xl font-bold text-slate-900">{t.enterCode}</h1>
        <p className="text-xs text-slate-500">
          {t.sentTo} {phone}
        </p>

        <input
          type="text"
          maxLength={6}
          value={otpInput}
          onChange={(e) => {
            setOtpInput(e.target.value.replace(/\D/g, ''));
            if (otpErr) setOtpErr('');
          }}
          placeholder={t.codePlaceholder}
          className="w-full rounded-xl border border-slate-300 px-4 py-3 font-mono text-base tracking-widest text-slate-900 focus:border-blue-600 focus:outline-none"
        />

        {otpErr && <p className="text-xs font-semibold text-rose-600">{otpErr}</p>}

        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <button
            type="button"
            onClick={handleVerifyClick}
            className="w-full rounded-xl bg-blue-600 px-5 py-3 text-sm font-semibold text-white hover:bg-blue-700 sm:w-auto"
          >
            {t.verifyContinue}
          </button>

          {secondsLeft > 0 ? (
            <span className="text-xs text-slate-500">
              {t.resendIn} {secondsLeft}s
            </span>
          ) : (
            <button
              type="button"
              onClick={() => {
                setSecondsLeft(30);
                onResend?.();
              }}
              className="text-xs font-semibold text-blue-600 hover:underline"
            >
              {t.resendNow || 'Resend OTP'}
            </button>
          )}
        </div>
      </div>
    </section>
  );
}