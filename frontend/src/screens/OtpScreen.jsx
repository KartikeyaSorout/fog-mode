import React, { useEffect, useRef, useState } from 'react';
import { ArrowLeft, CloudFog } from 'lucide-react';
import './Onboarding.css';

export default function OtpScreen({
  t,
  lang,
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
  const inputRefs = useRef([]);

  const digits = Array.from({ length: 6 }, (_, i) => otpInput[i] || '');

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

  const updateDigit = (index, rawVal) => {
    const clean = rawVal.replace(/\D/g, '').slice(-1);
    const next = [...digits];
    next[index] = clean;
    setOtpInput(next.join(''));
    if (otpErr) setOtpErr('');
    if (clean && index < 5) {
      inputRefs.current[index + 1]?.focus();
    }
  };

  const handleKeyDown = (index, e) => {
    if (e.key === 'Backspace' && !digits[index] && index > 0) {
      inputRefs.current[index - 1]?.focus();
    }
  };

  const handlePaste = (e) => {
    const pasted = e.clipboardData.getData('text').replace(/\D/g, '').slice(0, 6);
    if (pasted) {
      e.preventDefault();
      setOtpInput(pasted);
      if (otpErr) setOtpErr('');
      const focusIdx = Math.min(pasted.length, 5);
      inputRefs.current[focusIdx]?.focus();
    }
  };

  const handleVerifyClick = () => {
    if (otpInput.length !== 6) {
      setOtpErr(t.otpLengthErr || 'Enter the 6-digit code.');
      return;
    }
    setOtpErr('');
    onVerify();
  };

  return (
    <div className="fog-auth-page">
      <div className="fog-phone-frame">
        <div className="fog-brand-header">
          <div className="fog-brand-icon-wrap">
            <CloudFog size={30} strokeWidth={2.2} />
          </div>
          <h1 className="fog-brand-title">Fog Mode</h1>
          <p className="fog-brand-tagline">{t.tagline || 'Winter Connection Guard'}</p>
        </div>

        <section className="fog-auth-card">
          <button type="button" onClick={onChangeNumber} className="fog-back-pill">
            <ArrowLeft size={14} />
            <span>{t.changeNumber || 'Change number'}</span>
          </button>

          <h2 className="fog-section-title">{t.enterCode || 'Enter the code'}</h2>
          <p className="fog-section-sub" style={{ marginBottom: 4 }}>
            {t.sentTo || 'Sent to +91'} {phone}
          </p>

          <div className="fog-otp-grid" onPaste={handlePaste}>
            {digits.map((digit, idx) => (
              <input
                key={idx}
                ref={(el) => {
                  inputRefs.current[idx] = el;
                }}
                type="text"
                inputMode="numeric"
                maxLength={1}
                value={digit}
                onChange={(e) => updateDigit(idx, e.target.value)}
                onKeyDown={(e) => handleKeyDown(idx, e)}
                className="fog-otp-digit"
                placeholder="–"
                aria-label={`Digit ${idx + 1}`}
              />
            ))}
          </div>

          {otpErr && <p className="fog-error-text">{otpErr}</p>}

          <div className="fog-otp-actions">
            <button type="button" onClick={handleVerifyClick} className="fog-primary-btn">
              {t.verifyContinue || 'Verify and continue'}
            </button>

            {secondsLeft > 0 ? (
              <span className="fog-resend-text">
                {t.resendIn || 'Resend OTP in'} {secondsLeft}s
              </span>
            ) : (
              <button
                type="button"
                onClick={() => {
                  setSecondsLeft(30);
                  onResend?.();
                }}
                className="fog-resend-btn"
              >
                {t.resendNow || 'Resend OTP'}
              </button>
            )}
          </div>

          <button type="button" onClick={onVerify} className="fog-guest-btn">
            {lang === 'hi'
              ? 'अभी छोड़ें — अतिथि के रूप में जारी रखें'
              : 'Skip for now — Continue as Guest'}
          </button>
        </section>
      </div>
    </div>
  );
}