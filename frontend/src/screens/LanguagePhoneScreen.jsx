import React, { useState } from 'react';
import { ArrowRight, Check, CloudFog, Smartphone } from 'lucide-react';
import './Onboarding.css';

export default function LanguagePhoneScreen({
  t = {},
  lang,
  setLang,
  phone,
  setPhone,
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
          <div className="fog-lang-toggle" role="group" aria-label="Select language">
            <button
              type="button"
              className={`fog-lang-btn ${lang === 'en' ? 'active' : ''}`}
              onClick={() => setLang('en')}
            >
              {lang === 'en' && (
                <span className="fog-lang-check">
                  <Check size={12} strokeWidth={3} />
                </span>
              )}
              <span>English</span>
            </button>

            <button
              type="button"
              className={`fog-lang-btn ${lang === 'hi' ? 'active' : ''}`}
              onClick={() => setLang('hi')}
            >
              {lang === 'hi' && (
                <span className="fog-lang-check">
                  <Check size={12} strokeWidth={3} />
                </span>
              )}
              <span>हिन्दी</span>
            </button>
          </div>

          <form onSubmit={handleSubmit}>
            <div className="fog-section-title-row">
              <Smartphone size={20} className="fog-section-icon" />
              <h2 className="fog-section-title">
                {lang === 'hi' ? 'अपना मोबाइल सत्यापित करें' : 'Verify your mobile'}
              </h2>
            </div>

            <p className="fog-section-sub">
              {t.mobileSub || 'We will text you a 6-digit code for refund cutoff alerts.'}
            </p>

            <div className="fog-phone-box">
              <span className="fog-country-code">+91</span>
              <input
                type="tel"
                maxLength={12}
                value={phone}
                onChange={(e) => {
                  setPhone(e.target.value);
                  if (localErr) setLocalErr('');
                }}
                className="fog-phone-input"
                placeholder={
                  lang === 'hi' ? '10-अंकों का मोबाइल नंबर डालें' : 'Enter 10-digit mobile number'
                }
              />
            </div>

            {localErr && <p className="fog-error-text">{localErr}</p>}

            <button type="submit" disabled={busy} className="fog-primary-btn">
              <span>{busy ? '...' : t.sendCode || 'Send code'}</span>
              {!busy && <ArrowRight size={16} />}
            </button>
          </form>

          <p className="fog-footer-note">
            {lang === 'hi'
              ? 'सुरक्षित कनेक्शन • पासवर्ड की ज़रूरत नहीं • अतिथि मोड उपलब्ध'
              : 'Secure connection • No password needed • Guest mode available'}
          </p>
        </section>
      </div>
    </div>
  );
}