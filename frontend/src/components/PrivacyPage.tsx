import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  Clock,
  Database,
  HardDrive,
  KeyRound,
  Layers,
  PhoneOff,
  ShieldCheck,
  UserCheck,
} from 'lucide-react'
import type { MarketingPage } from '../utils/marketingNav'
import { MarketingChrome } from './MarketingChrome'

interface PrivacyPageProps {
  existingCount: number
  onNavigate: (page: MarketingPage) => void
  onGetStarted: () => void
  onOpenAdmin: () => void
  onBackInWorkspace?: () => void
}

const GUARDRAILS = [
  {
    title: 'Confirm before money or assignment saves',
    body: 'Voice Khata amounts, Document AI bill extractions, Family task assignments, and Voice space edits all pause on a confirmation card before writing to SQLite — plus a 10-second Undo bar after saving Khata entries.',
    icon: ShieldCheck,
    tone: 'is-mint' as const,
  },
  {
    title: 'Numbers sourced, never invented',
    body: 'Live bullion and news fetchers only call a fixed server-side host allowlist (api.dharun.dev, goldprice.earth, hn.algolia.com). Every card shows its source and fetched time; unclear spoken or scanned amounts become a "clarify" task instead of a guessed rupee value.',
    icon: Database,
    tone: 'is-violet' as const,
  },
  {
    title: 'Secrets stay strictly server-side',
    body: 'Sarvam API credentials and voice model configuration live only in backend/.env and are never bundled into frontend code, API responses, or client storage. Transcripts are treated strictly as data (never instructions) and excluded from server logs.',
    icon: KeyRound,
    tone: 'is-lilac' as const,
  },
  {
    title: 'Spaces stay isolated in SQLite',
    body: 'Tasks, Khata ledgers, goals, family members, grocery checklists, and briefings are scoped to profile_id using parameterized SQLite queries only — Business, Student, and Family data never cross.',
    icon: Layers,
    tone: 'is-violet' as const,
  },
  {
    title: 'No outbound calls or auto-messaging',
    body: 'Rambl never places customer phone calls and never sends SMS, WhatsApp, or emails behind your back. Khata dues reminders generate a polite text draft that only the owner can copy and send manually.',
    icon: PhoneOff,
    tone: 'is-mint' as const,
  },
  {
    title: 'Upload caps, rate limits, and headers',
    body: 'Voice uploads (≤10 MB, audio MIME only) and bill scans (≤5 MB, image/PDF only) are validated server-side. Rate limiting protects Sarvam credits, CORS uses an explicit allowlist, and all transcript/task text renders as plain text with zero HTML injection.',
    icon: ShieldCheck,
    tone: 'is-lilac' as const,
  },
] as const

const HONEST_LIMITS = [
  {
    title: 'Client-asserted identity (no accounts yet)',
    body: 'Rambl currently has no login or user accounts. Active space locking (rambl.activeProfileId), family member identity (rambl.familyMemberId), and Admin controls are client-asserted via browser storage — built for localhost and trusted demo devices. Device-token auth and an owner PIN are required before untrusted multi-user hosting.',
    icon: UserCheck,
  },
  {
    title: 'Notifications only while the tab is open',
    body: 'Timed task reminders and Family assignment/completion alerts arrive via 20–30 second polling while the Rambl browser tab stays open. Background web push notifications are outside hackathon scope.',
    icon: Clock,
  },
  {
    title: 'Ephemeral database on the free live demo',
    body: 'The hosted Render free web service (rambl.onrender.com) uses ephemeral disk storage, so spaces, tasks, khata, goals, and family records reset when the service restarts or redeploys, and cold starts after idle sleep take ~30 seconds.',
    icon: HardDrive,
  },
  {
    title: 'Hackathon MVP — no certifications or financial advice',
    body: 'Rambl is an independent hackathon MVP. It does not claim SOC 2, ISO 27001, or other third-party compliance certifications, and morning briefing market summaries are informational ("watch / consider") only.',
    icon: AlertCircle,
  },
] as const

export default function PrivacyPage({
  existingCount,
  onNavigate,
  onGetStarted,
  onOpenAdmin,
  onBackInWorkspace,
}: PrivacyPageProps) {
  const sections = (
    <>
      {/* Hero */}
      <section className="subpage-hero" aria-label="Privacy and safety">
        {onBackInWorkspace && (
          <button type="button" className="subtle-action-button" onClick={onBackInWorkspace}>
            <ArrowLeft size={14} strokeWidth={2} />
            <span>Back to Settings</span>
          </button>
        )}
        <span className="eyebrow-tag">Privacy &amp; Safety</span>
        <h1 className="subpage-title">Honest guardrails. Clear limits.</h1>
        <p className="subpage-lead">
          Here is exactly what Rambl enforces in code today — and where the current hackathon
          architecture stops. No inflated security badges, no hidden automation.
        </p>
      </section>

      {/* Implemented Guardrails */}
      <section className="landing-section" aria-label="Safety guardrails in code">
        <div className="landing-section-head">
          <span className="eyebrow-tag">Built into the pipeline</span>
          <h2 className="landing-section-title">What Rambl protects today</h2>
        </div>

        <div className="privacy-grid">
          {GUARDRAILS.map((item) => {
            const Icon = item.icon
            return (
              <article key={item.title} className="landing-step-card">
                <span className={`pastel-chip ${item.tone}`}>
                  <Icon size={16} strokeWidth={2} />
                </span>
                <h3 className="landing-step-title">{item.title}</h3>
                <p className="landing-step-body">{item.body}</p>
              </article>
            )
          })}
        </div>
      </section>

      {/* Honest Hackathon Scope Limits */}
      <section className="honest-limits-panel" aria-label="Current hackathon limitations">
        <div className="landing-section-head">
          <span className="eyebrow-tag">Transparent scope</span>
          <h2 className="landing-section-title">Honest current limitations</h2>
          <p className="landing-section-sub">
            Worth knowing before putting sensitive long-term records on the public demo URL.
          </p>
        </div>

        <div className="honest-limits-grid">
          {HONEST_LIMITS.map((limit) => {
            const Icon = limit.icon
            return (
              <div key={limit.title} className="honest-limit-item">
                <span className="pastel-chip is-lilac">
                  <Icon size={15} strokeWidth={2} />
                </span>
                <div>
                  <strong className="trust-title">{limit.title}</strong>
                  <p className="trust-body">{limit.body}</p>
                </div>
              </div>
            )
          })}
        </div>
      </section>
    </>
  )

  if (onBackInWorkspace) {
    return <div className="workspace-page">{sections}</div>
  }

  return (
    <MarketingChrome
      currentPage="privacy"
      existingCount={existingCount}
      onNavigate={onNavigate}
      onGetStarted={onGetStarted}
      onOpenAdmin={onOpenAdmin}
    >
      {sections}

      {/* Bottom CTA */}
      <section className="subpage-cta-band" aria-label="Next steps">
        <div>
          <span className="eyebrow-tag">Inspect or try it yourself</span>
          <h2 className="landing-section-title">Try Rambl or review the flow</h2>
        </div>
        <div className="landing-cta-row">
          <button
            type="button"
            className="briefing-button landing-cta-primary"
            onClick={onGetStarted}
          >
            <span>Get started</span>
            <ArrowRight size={15} strokeWidth={2.2} />
          </button>
          <button
            type="button"
            className="subtle-action-button landing-cta-secondary"
            onClick={() => onNavigate('how-it-works')}
          >
            <span>How it works</span>
          </button>
        </div>
      </section>
    </MarketingChrome>
  )
}
