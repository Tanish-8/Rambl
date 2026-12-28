import { ArrowRight, Globe, Languages, Mic, Volume2 } from 'lucide-react'
import type { LanguageMix } from '../types'
import { LANGUAGE_OPTIONS } from '../utils/languages'
import type { MarketingPage } from '../utils/marketingNav'
import { MarketingChrome } from './MarketingChrome'

interface LanguagesPageProps {
  existingCount: number
  onNavigate: (page: MarketingPage) => void
  onSelectLanguage: (lang: LanguageMix) => void
  onGetStarted: () => void
  onOpenAdmin: () => void
}

// The 11 distinct Sarvam TTS/Translate language codes (hi-en covers Hindi + Hinglish; pure Hindi also selectable in Admin/onboarding)
const ELEVEN_LANGUAGES = LANGUAGE_OPTIONS.filter((opt) => opt.value !== 'hi')

export default function LanguagesPage({
  existingCount,
  onNavigate,
  onSelectLanguage,
  onGetStarted,
  onOpenAdmin,
}: LanguagesPageProps) {
  return (
    <MarketingChrome
      currentPage="languages"
      existingCount={existingCount}
      onNavigate={onNavigate}
      onGetStarted={onGetStarted}
      onOpenAdmin={onOpenAdmin}
    >
      {/* Hero */}
      <section className="subpage-hero" aria-label="Supported languages">
        <span className="eyebrow-tag">11 Indian languages</span>
        <h1 className="subpage-title">Speak in your everyday code-mix.</h1>
        <p className="subpage-lead">
          Rambl transcribes natural Indian speech with English words kept intact (Saaras v4
          codemix), then responds, briefs, and translates in each space&apos;s chosen language. Tap
          any language card below to launch onboarding with that language preselected.
        </p>
      </section>

      {/* 11-Language Interactive Cards Grid (static text; tapping preselects onboarding) */}
      <section className="landing-section" aria-label="All 11 Sarvam languages">
        <div className="lang-directory-grid">
          {ELEVEN_LANGUAGES.map((lang) => (
            <button
              key={lang.value}
              type="button"
              className="lang-directory-card"
              onClick={() => onSelectLanguage(lang.value)}
            >
              <div className="lang-directory-top">
                <span className="lang-directory-native">{lang.nativeName}</span>
                <span className="lang-preview-code">{lang.code}</span>
              </div>

              <span className="lang-directory-en">{lang.englishName}</span>
              <p className="lang-directory-greeting">{lang.greeting}</p>
              <p className="lang-directory-hint">{lang.voicePromptHint}</p>

              <span className="lang-directory-cta">
                <span>Start in {lang.englishName}</span>
                <ArrowRight size={14} strokeWidth={2.2} />
              </span>
            </button>
          ))}
        </div>
      </section>

      {/* Per-space language / script / voice customization note */}
      <section className="landing-section" aria-label="Per-space language customization">
        <div className="landing-section-head">
          <span className="eyebrow-tag">Per-space flexibility</span>
          <h2 className="landing-section-title">Language, script, and voice stay customizable</h2>
        </div>

        <div className="landing-steps-grid">
          <article className="landing-step-card">
            <span className="pastel-chip is-violet">
              <Globe size={16} strokeWidth={2} />
            </span>
            <h3 className="landing-step-title">Native script or Roman</h3>
            <p className="landing-step-body">
              Each space chooses its own language mix and script mode (native script by default, or
              Roman Latin for Hinglish / pure Hindi in Admin). Script guards stop unwanted
              cross-script drift in spoken replies.
            </p>
          </article>

          <article className="landing-step-card">
            <span className="pastel-chip is-lilac">
              <Mic size={16} strokeWidth={2} />
            </span>
            <h3 className="landing-step-title">Switch by voice or Admin</h3>
            <p className="landing-step-body">
              Say &ldquo;Hindi lo cheppu&rdquo;, &ldquo;English lo matladu&rdquo;, or pick any of
              the 11 languages (+ pure Hindi) in Admin. Voice setup edits always show a diff review
              card before updating your space.
            </p>
          </article>

          <article className="landing-step-card">
            <span className="pastel-chip is-mint">
              <Languages size={16} strokeWidth={2} />
            </span>
            <h3 className="landing-step-title">On-card Mayura translate &amp; chunked TTS</h3>
            <p className="landing-step-body">
              Tap <strong>Translate</strong> on any briefing or task card for cached display
              translation via Sarvam Mayura. Briefings play via chunked Bulbul TTS with automatic
              fallback if a voice chunk fails.
            </p>
          </article>
        </div>
      </section>

      {/* Subtle Voice Note */}
      <section className="subpage-cta-band" aria-label="Start with your language">
        <div className="subpage-cta-copy">
          <span className="pastel-chip is-violet">
            <Volume2 size={16} strokeWidth={2} />
          </span>
          <div>
            <h2 className="landing-section-title">Hear Rambl in your language</h2>
            <p className="landing-section-sub">
              Voice playback runs once you create your space — pick any card above or start with the
              guided setup.
            </p>
          </div>
        </div>
        <button
          type="button"
          className="briefing-button landing-cta-primary"
          onClick={onGetStarted}
        >
          <span>Get started</span>
          <ArrowRight size={15} strokeWidth={2.2} />
        </button>
      </section>
    </MarketingChrome>
  )
}
