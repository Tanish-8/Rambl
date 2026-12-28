import {
  ArrowRight,
  CheckCircle2,
  Database,
  Lock,
  Mic,
  ReceiptText,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  Sun,
  Users,
} from 'lucide-react'
import { motion } from 'motion/react'
import type { LanguageMix } from '../types'
import { LANGUAGE_OPTIONS } from '../utils/languages'

interface LandingPageProps {
  existingCount: number
  onGetStarted: (initialLang?: LanguageMix) => void
  onTryVoice: () => void
  onOpenAdmin: () => void
}

const ELEVEN_LANGUAGES = LANGUAGE_OPTIONS.filter((opt) => opt.value !== 'hi')

const HOW_IT_WORKS = [
  {
    num: '01',
    title: 'Tell Rambl',
    body: 'Tap the orb and speak naturally for up to 25 seconds in Telugu, Hindi, Tamil, English, or any everyday mix.',
    icon: Mic,
  },
  {
    num: '02',
    title: 'It sorts',
    body: 'Tasks, timed reminders, khata amounts, family groceries, and long-term goals route automatically into the right place.',
    icon: Sparkles,
  },
  {
    num: '03',
    title: 'You approve',
    body: 'Khata money entries and family task assignments wait on a clear review card before saving — with instant Undo.',
    icon: CheckCircle2,
  },
] as const

export default function LandingPage({
  existingCount,
  onGetStarted,
  onTryVoice,
  onOpenAdmin,
}: LandingPageProps) {
  return (
    <div className="landing-shell">
      <header className="landing-header">
        <div className="brand-block">
          <div className="brand-row">
            <span className="brand-mark" aria-hidden="true">
              <span />
              <span />
              <span />
              <span />
            </span>
            <span className="brand-name">Rambl</span>
          </div>
        </div>

        <div className="landing-header-actions">
          {existingCount > 0 && (
            <button type="button" className="subtle-action-button" onClick={onOpenAdmin}>
              <SlidersHorizontal size={14} strokeWidth={2} />
              <span>Admin</span>
            </button>
          )}
          <button
            type="button"
            className="briefing-button"
            onClick={() => onGetStarted()}
          >
            <span>Get started</span>
            <ArrowRight size={14} strokeWidth={2.2} />
          </button>
        </div>
      </header>

      <main className="landing-main">
        {/* Hero with subtle lavender wash + interactive orb stage */}
        <section className="landing-hero" aria-label="Introduction">
          <div className="landing-hero-copy">
            <span className="eyebrow-tag">Voice-first daily agent · 11 Indian languages</span>
            <h1 className="landing-headline">
              Rambl your words.
              <br />
              The agent does the work.
            </h1>
            <p className="landing-subline">
              Built for Business, Student, and Family spaces across 11 Indian languages. Speak in
              your natural mix — Rambl sorts tasks, khata, goals, and morning briefings, then talks
              back in your language.
            </p>

            <div className="landing-cta-row">
              <button
                type="button"
                className="briefing-button landing-cta-primary"
                onClick={() => onGetStarted()}
              >
                <span>Get started</span>
                <ArrowRight size={15} strokeWidth={2.2} />
              </button>
              <button
                type="button"
                className="subtle-action-button landing-cta-secondary"
                onClick={onTryVoice}
              >
                <Mic size={15} strokeWidth={2} />
                <span>Try voice</span>
              </button>
            </div>
          </div>

          <div className="landing-hero-visual" aria-label="Rambl voice preview">
            <div className="hero-orb-backdrop">
              <span className="hero-orb-ring outer" aria-hidden="true" />
              <span className="hero-orb-ring inner" aria-hidden="true" />
              <button
                type="button"
                className="voice-orb-button is-idle is-lg hero-orb-trigger"
                onClick={onTryVoice}
                aria-label="Try Rambl voice setup"
              >
                <Mic size={32} strokeWidth={1.9} />
              </button>
            </div>

            <motion.div
              className="hero-float-card card-briefing"
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.35, delay: 0.05 }}
            >
              <span className="pastel-chip is-violet">
                <Sun size={14} strokeWidth={2} />
              </span>
              <div className="hero-float-text">
                <span className="hero-float-eyebrow">Morning briefing</span>
                <strong>22K Gold ₹11,491/g · IBJA</strong>
              </div>
            </motion.div>

            <motion.div
              className="hero-float-card card-khata"
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.35, delay: 0.14 }}
            >
              <span className="pastel-chip is-mint">
                <ReceiptText size={14} strokeWidth={2} />
              </span>
              <div className="hero-float-text">
                <span className="hero-float-eyebrow">Khata confirm</span>
                <strong>Sale ₹5,000 · Review &amp; save</strong>
              </div>
            </motion.div>

            <motion.div
              className="hero-float-card card-family"
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.35, delay: 0.22 }}
            >
              <span className="pastel-chip is-lilac">
                <Users size={14} strokeWidth={2} />
              </span>
              <div className="hero-float-text">
                <span className="hero-float-eyebrow">Family task</span>
                <strong>Bring groceries → Tanish · Today</strong>
              </div>
            </motion.div>
          </div>
        </section>

        {/* 3-Step How It Works */}
        <section className="landing-section" aria-label="How Rambl works">
          <div className="landing-section-head">
            <span className="eyebrow-tag">How it works</span>
            <h2 className="landing-section-title">From messy voice note to sorted day</h2>
          </div>

          <div className="landing-steps-grid">
            {HOW_IT_WORKS.map((item) => {
              const Icon = item.icon
              return (
                <article key={item.num} className="landing-step-card">
                  <div className="landing-step-top">
                    <span className="pastel-chip is-violet">
                      <Icon size={16} strokeWidth={2} />
                    </span>
                    <span className="landing-step-num">{item.num}</span>
                  </div>
                  <h3 className="landing-step-title">{item.title}</h3>
                  <p className="landing-step-body">{item.body}</p>
                </article>
              )
            })}
          </div>
        </section>

        {/* 11-Language Strip */}
        <section className="landing-section" aria-label="Supported Indian languages">
          <div className="landing-section-head">
            <span className="eyebrow-tag">11 Indian languages</span>
            <h2 className="landing-section-title">Speak in your everyday code-mix</h2>
            <p className="landing-section-sub">
              Tap a language below to start onboarding in that script.
            </p>
          </div>

          <div className="landing-lang-strip">
            {ELEVEN_LANGUAGES.map((lang) => (
              <button
                key={lang.value}
                type="button"
                className="landing-lang-tile"
                onClick={() => onGetStarted(lang.value)}
              >
                <span className="landing-lang-native">{lang.nativeName}</span>
                <span className="landing-lang-en">{lang.englishName}</span>
              </button>
            ))}
          </div>
        </section>

        {/* Trust Band */}
        <section className="landing-trust-band" aria-label="Trust and safety guarantees">
          <div className="trust-item">
            <span className="pastel-chip is-mint">
              <ShieldCheck size={16} strokeWidth={2} />
            </span>
            <div>
              <strong className="trust-title">Confirm before saving</strong>
              <p className="trust-body">
                Khata money entries and family assignments wait on a review card, plus 10s Undo.
              </p>
            </div>
          </div>

          <div className="trust-item">
            <span className="pastel-chip is-violet">
              <Database size={16} strokeWidth={2} />
            </span>
            <div>
              <strong className="trust-title">Numbers sourced, never invented</strong>
              <p className="trust-body">
                Live bullion &amp; news cite source and fetch time; unclear amounts become clarify
                tasks.
              </p>
            </div>
          </div>

          <div className="trust-item">
            <span className="pastel-chip is-lilac">
              <Lock size={16} strokeWidth={2} />
            </span>
            <div>
              <strong className="trust-title">One focused space per device</strong>
              <p className="trust-body">
                Zero login clutter — set up once and switch spaces deliberately inside Admin.
              </p>
            </div>
          </div>
        </section>
      </main>
    </div>
  )
}
