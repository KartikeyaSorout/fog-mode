import React from 'react';
import { ArrowLeft } from 'lucide-react';

export default function LanguageScreen({ t, lang, setLang, onContinue, onBack }) {
  return (
    <section className="mx-auto w-full max-w-md rounded-[24px] border border-slate-200/80 bg-white p-8 shadow-sm">
      <div className="space-y-5">
        {onBack && (
          <button
            type="button"
            onClick={onBack}
            className="inline-flex items-center gap-1 text-xs font-semibold text-slate-600 hover:text-slate-900"
          >
            <ArrowLeft className="h-3.5 w-3.5" /> {t.back}
          </button>
        )}

        <div>
          <div className="text-xs font-bold uppercase tracking-wider text-blue-600">
            Fog Mode
          </div>
          <h1 className="mt-1 font-display text-2xl font-bold text-slate-900">
            Choose your language / अपनी भाषा चुनें
          </h1>
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <button
            type="button"
            onClick={() => setLang('en')}
            className={`rounded-2xl border p-4 text-left transition ${
              lang === 'en'
                ? 'border-blue-600 bg-blue-50 ring-2 ring-blue-600/15'
                : 'border-slate-200 bg-white hover:bg-slate-50'
            }`}
          >
            <div className="text-base font-bold text-slate-900">English</div>
            <div className="text-xs text-slate-500">Alerts &amp; voice prompts</div>
          </button>

          <button
            type="button"
            onClick={() => setLang('hi')}
            className={`rounded-2xl border p-4 text-left transition ${
              lang === 'hi'
                ? 'border-blue-600 bg-blue-50 ring-2 ring-blue-600/15'
                : 'border-slate-200 bg-white hover:bg-slate-50'
            }`}
          >
            <div className="text-base font-bold text-slate-900">हिन्दी</div>
            <div className="text-xs text-slate-500">अलर्ट और वॉइस संदेश</div>
          </button>
        </div>

        <button
          type="button"
          onClick={onContinue}
          className="w-full rounded-xl bg-blue-600 px-5 py-3 text-sm font-semibold text-white hover:bg-blue-700"
        >
          {lang === 'hi' ? 'आगे बढ़ें' : 'Continue'}
        </button>
      </div>
    </section>
  );
}