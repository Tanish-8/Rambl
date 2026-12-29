import {
  ArrowRight,
  CheckCircle2,
  Database,
  GraduationCap,
  Home,
  Lock,
  Mic,
  ReceiptText,
  ShieldCheck,
  Sparkles,
  Store,
  Sun,
  Users,
} from 'lucide-react'
import { motion } from 'motion/react'
import type { LanguageMix } from '../types'
import { LANGUAGE_OPTIONS } from '../utils/languages'
import type { MarketingPage } from '../utils/marketingNav'
import { MarketingChrome } from './MarketingChrome'

interface LandingPageProps {
  existingCount: number
  onNavigate: (page: MarketingPage) => void
  onGetStarted: (initialLang?: LanguageMix) => void
  onTryVoice: () => void
  onOpenAdmin: () => void
}

const ELEVEN_LANGUAGES = LANGUAGE_OPTIONS.filter((opt) => opt.value !== 'hi')

const THREE_SPACES = [
  {
    eyebrow: '01 · Business',
    title: 'Shop & daily khata',
    body: 'Dictate counter sales, expenses, udhaar, and bill photos alongside tasks. Every rupee pauses on a confirm card with 10-second Undo, plus sourced market and topic briefings.',
    tint: 'is-blue' as const,
    chip: 'is-blue' as const,
    icon: Store,
  },
  {
    eyebrow: '02 · Student',
    title: 'Classes, goals & AI news',
    body: 'Turn spoken deadlines into timed Today, Tomorrow, and Later reminders, keep long-horizon goals off your daily list, and listen to curated Hacker News AI briefings.',
    tint: 'is-peach' as const,
    chip: 'is-peach' as const,
    icon: GraduationCap,
  },
  {
    eyebrow: '03 · Family',
    title: 'Shared home & invites',
    body: 'Share an invite link with no login so every member joins on their own device. Assign errands with confirmation, maintain a shared grocery list, and schedule recurring medicine reminders.',
    tint: 'is-lavender' as const,
    chip: 'is-lilac' as const,
    icon: Home,
  },
] as const

const HOW_IT_WORKS = [
  {
    num: '01',
    title: 'Tell Rambl',
    body: 'Tap the record disc and speak naturally for up to 25 seconds across 11 Indian languages, type a quick note, or drop a bill photo.',
    icon: Mic,
    chip: 'is-blue' as const,
  },
  {
    num: '02',
    title: 'It sorts',
    body: 'Tasks, timed reminders, khata amounts, family groceries, and long-term goals route cleanly into the right place.',
    icon: Sparkles,
    chip: 'is-peach' as const,
  },
  {
    num: '03',
    title: 'You approve',
    body: 'Khata money entries, bill scans, and family task assignments wait on a clear review card before saving — with instant Undo.',
    icon: CheckCircle2,
    chip: 'is-mint' as const,
  },
] as const

export default function LandingPage({
  existingCount,
  onNavigate,
  onGetStarted,
  onTryVoice,
  onOpenAdmin,
}: LandingPageProps) {
  const heroSection = (
    <section className="landing-hero" aria-label="Introduction">
      <div className="landing-hero-inner">
        <div className="landing-hero-copy">
          <div className="hero-filigree-row">
            <span className="hero-filigree-line" aria-hidden="true" />
            <span className="eyebrow-tag">
              ✦ 11 Indian languages · Business, Student &amp; Family spaces ✦
            </span>
            <span className="hero-filigree-line" aria-hidden="true" />
          </div>

          <h1 className="landing-headline">
            Rambl your words.
            <br />
            The agent does the work.
          </h1>
          <p className="landing-subline">
            Three focused spaces — Business, Student, and Family — across 11 Indian languages.
            Speak in your natural mix; Rambl sorts tasks, voice khata, shared errands, goals, and
            sourced morning briefings, then talks back in your language.
          </p>

          <div className="landing-cta-row">
            <button
              type="button"
              className="briefing-button landing-cta-primary"
              onClick={() => onGetStarted()}
            >
              <span>Get started</span>
              <ArrowRight size={16} strokeWidth={1.8} />
            </button>
            <button
              type="button"
              className="subtle-action-button landing-cta-secondary"
              onClick={onTryVoice}
            >
              <Mic size={16} strokeWidth={1.6} />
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
              <Mic size={30} strokeWidth={1.6} />
            </button>
          </div>
          <p className="hero-orb-caption">Tap the disc to set up your space by voice</p>

          <motion.div
            className="hero-float-card card-briefing"
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.35, delay: 0.05 }}
          >
            <span className="pastel-chip is-blue">
              <Sun size={16} strokeWidth={1.6} />
            </span>
            <div className="hero-float-text">
              <span className="hero-float-eyebrow">Morning briefing</span>
              <strong>Live sourced rates &amp; AI news</strong>
            </div>
          </motion.div>

          <motion.div
            className="hero-float-card card-khata"
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.35, delay: 0.14 }}
          >
            <span className="pastel-chip is-mint">
              <ReceiptText size={16} strokeWidth={1.6} />
            </span>
            <div className="hero-float-text">
              <span className="hero-float-eyebrow">Khata confirm</span>
              <strong>Review amounts · 10s Undo</strong>
            </div>
          </motion.div>

          <motion.div
            className="hero-float-card card-family"
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.35, delay: 0.22 }}
          >
            <span className="pastel-chip is-lilac">
              <Users size={16} strokeWidth={1.6} />
            </span>
            <div className="hero-float-text">
              <span className="hero-float-eyebrow">Family loop</span>
              <strong>Invite link · Shared tasks &amp; groceries</strong>
            </div>
          </motion.div>
        </div>
      </div>
    </section>
  )

  return (
    <MarketingChrome
      currentPage="home"
      existingCount={existingCount}
      onNavigate={onNavigate}
      onGetStarted={() => onGetStarted()}
      onOpenAdmin={onOpenAdmin}
      hero={heroSection}
    >

      {/* Three Spaces Showcase (01 Business / 02 Student / 03 Family) */}
      <section className="landing-section" aria-label="Three dedicated spaces">
        <div className="landing-section-head">
          <span className="eyebrow-tag">Three locked spaces</span>
          <h2 className="landing-section-title">One calm home for the work that matters</h2>
          <p className="landing-section-sub">
            Pick the space that fits your device once. Switch spaces deliberately inside Admin
            whenever you need to.
          </p>
        </div>

        <div className="spaces-showcase-grid">
          {THREE_SPACES.map((space) => {
            const Icon = space.icon
            return (
              <button
                key={space.eyebrow}
                type="button"
                className={`space-tier-card ${space.tint}`}
                onClick={() => onGetStarted()}
              >
                <div className="space-tier-head">
                  <span className={`pastel-chip ${space.chip}`}>
                    <Icon size={18} strokeWidth={1.6} />
                  </span>
                  <span className="space-tier-eyebrow">{space.eyebrow}</span>
                </div>
                <h3 className="space-tier-title">{space.title}</h3>
                <p className="space-tier-body">{space.body}</p>
                <span className="space-tier-cta">
                  <span>Set up space</span>
                  <ArrowRight size={15} strokeWidth={1.8} />
                </span>
              </button>
            )
          })}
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
                  <span className={`pastel-chip ${item.chip}`}>
                    <Icon size={18} strokeWidth={1.6} />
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
            Tap any language below to start onboarding with that script preselected.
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
            <ShieldCheck size={18} strokeWidth={1.6} />
          </span>
          <div>
            <strong className="trust-title">Confirm before saving</strong>
            <p className="trust-body">
              Khata money entries, scanned bills, and family assignments wait on a review card, plus
              10s Undo.
            </p>
          </div>
        </div>

        <div className="trust-item">
          <span className="pastel-chip is-blue">
            <Database size={18} strokeWidth={1.6} />
          </span>
          <div>
            <strong className="trust-title">Numbers sourced, never invented</strong>
            <p className="trust-body">
              Live rates &amp; news cite source and fetch time; unclear amounts become clarify
              tasks.
            </p>
          </div>
        </div>

        <div className="trust-item">
          <span className="pastel-chip is-lilac">
            <Lock size={18} strokeWidth={1.6} />
          </span>
          <div>
            <strong className="trust-title">One focused space per device</strong>
            <p className="trust-body">
              Zero login clutter — set up once and switch spaces deliberately inside Admin.
            </p>
          </div>
        </div>
      </section>
    </MarketingChrome>
  )
}
