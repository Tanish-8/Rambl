import {
  ArrowRight,
  BellRing,
  CheckCircle2,
  Database,
  FileText,
  GraduationCap,
  Home,
  Link2,
  Mic,
  ShieldCheck,
  Sparkles,
  Store,
  Sun,
  UserCheck,
  Users,
} from 'lucide-react'
import type { MarketingPage } from '../utils/marketingNav'
import { MarketingChrome } from './MarketingChrome'

interface HowItWorksPageProps {
  existingCount: number
  onNavigate: (page: MarketingPage) => void
  onGetStarted: () => void
  onOpenAdmin: () => void
}

const EXPANDED_STEPS = [
  {
    num: '01',
    title: 'Tell Rambl — voice, text, or bill photo',
    body: 'Tap the voice orb and speak up to 25 seconds in everyday code-mix (Saaras v4 transcribes Telugu, Hindi, Tamil, English, and more without forcing pure script). Typing works anytime, and Business or Family spaces can upload a bill, receipt, or notice image/PDF (up to 5 MB) via Document AI.',
    chips: ['25s voice orb', 'Text fallback', 'Bill / PDF scan'],
    icon: Mic,
    tone: 'is-violet' as const,
  },
  {
    num: '02',
    title: 'It sorts — intent, dates, money, and people',
    body: 'Sarvam Prism classifies the intent and routes extraction to Today, Tomorrow, or Later tasks with IST reminder times and recurrence, Business Khata ledger entries, Family grocery items, or long-term Goals. Relative phrases like "repu morning 9 ki" or "kal shaam" resolve deterministically.',
    chips: ['Tasks & reminders', 'Khata & groceries', 'Long-term goals'],
    icon: Sparkles,
    tone: 'is-lilac' as const,
  },
  {
    num: '03',
    title: 'You approve — confirm cards before saving',
    body: 'Money amounts, scanned bills, family task assignments, and voice space edits never write silently. Rambl pauses on a clean review card where you can edit an amount, pick an assignee, confirm, or cancel — plus a 10-second Undo bar after saving Khata entries.',
    chips: ['Review card', 'Inline edit', '10s Khata Undo'],
    icon: CheckCircle2,
    tone: 'is-mint' as const,
  },
] as const

const SPACE_EXAMPLES = [
  {
    kind: 'Business',
    subtitle: 'Shop owners, jewellery, kirana, wholesalers',
    icon: Store,
    tone: 'is-violet' as const,
    rambl:
      '"ivvala 5000 sales ayyayi, Ramesh ki 2000 udhaar ichanu, repu stock order cheyyali"',
    outputs: [
      'Khata review card: Sale ₹5,000 + Udhaar given to Ramesh ₹2,000 (waits for Confirm)',
      'Tomorrow task: Order stock (saved immediately to board)',
      'Morning briefing includes yesterday/today sales, top udhaar dues, and sourced market/news cards',
    ],
  },
  {
    kind: 'Student',
    subtitle: 'College deadlines, labs, placements, AI news',
    icon: GraduationCap,
    tone: 'is-lilac' as const,
    rambl:
      '"repu morning 9 ki referee ki mail cheyyali, ivvala lab commit, by end of year publish paper"',
    outputs: [
      'Tomorrow task with 9:00 AM IST reminder: Email referee',
      'Today task: Lab commit',
      'Long-term Goal card: Publish paper (with target date countdown, kept off Today)',
    ],
  },
  {
    kind: 'Family',
    subtitle: 'Shared home errands, groceries, daily medicine',
    icon: Home,
    tone: 'is-mint' as const,
    rambl:
      '"Tanish, bring milk and eggs; amma ki daily morning 8 ki medicine reminder"',
    outputs: [
      'Shared Grocery list adds Milk & Eggs (merging duplicates cleanly)',
      'Assignment confirm card: "Get groceries → Tanish" (notifies Tanish on confirm)',
      'Recurring daily 8:00 AM IST task for Amma — marking Done creates tomorrow\'s copy',
    ],
  },
] as const

const FAMILY_LOOP_STEPS = [
  {
    step: '1',
    title: 'Create & share link',
    detail: 'Owner adds Dad, Mom, or Son in Admin and generates a 7-day hashed /join/<token> link.',
    icon: Link2,
  },
  {
    step: '2',
    title: 'Join on own device',
    detail: 'Family member opens the link, taps who they are (no login), and claims their card once.',
    icon: UserCheck,
  },
  {
    step: '3',
    title: 'Assign with confirm',
    detail: 'Mom rambls an errand, confirms the review card, and one real task lands on the shared board.',
    icon: Users,
  },
  {
    step: '4',
    title: 'Notify & close loop',
    detail: 'Assignee\'s open tab alerts within 20s; tapping Done or Can\'t do notifies the assigner.',
    icon: BellRing,
  },
] as const

export default function HowItWorksPage({
  existingCount,
  onNavigate,
  onGetStarted,
  onOpenAdmin,
}: HowItWorksPageProps) {
  return (
    <MarketingChrome
      currentPage="how-it-works"
      existingCount={existingCount}
      onNavigate={onNavigate}
      onGetStarted={onGetStarted}
      onOpenAdmin={onOpenAdmin}
    >
      {/* Page Intro */}
      <section className="subpage-hero" aria-label="How Rambl works">
        <span className="eyebrow-tag">How it works</span>
        <h1 className="subpage-title">Speak once. Rambl sorts, checks, and talks back.</h1>
        <p className="subpage-lead">
          One voice-first workspace tailored to your Business, Student, or Family routine — built
          with explicit confirmation gates wherever money or another person is involved.
        </p>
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
            onClick={() => onNavigate('demo')}
          >
            <span>See 6-beat walkthrough</span>
          </button>
        </div>
      </section>

      {/* 3 Expanded Steps */}
      <section className="landing-section" aria-label="Three-step pipeline">
        <div className="landing-section-head">
          <span className="eyebrow-tag">The capture loop</span>
          <h2 className="landing-section-title">Three calm steps from rambl to action</h2>
        </div>

        <div className="landing-steps-grid">
          {EXPANDED_STEPS.map((step) => {
            const Icon = step.icon
            return (
              <article key={step.num} className="landing-step-card">
                <div className="landing-step-top">
                  <span className={`pastel-chip ${step.tone}`}>
                    <Icon size={16} strokeWidth={2} />
                  </span>
                  <span className="landing-step-num">{step.num}</span>
                </div>
                <h3 className="landing-step-title">{step.title}</h3>
                <p className="landing-step-body">{step.body}</p>
                <div className="subpage-chip-row">
                  {step.chips.map((chip) => (
                    <span key={chip} className="identity-chip">
                      {chip}
                    </span>
                  ))}
                </div>
              </article>
            )
          })}
        </div>
      </section>

      {/* Per-Space Cards with Example Rambls */}
      <section className="landing-section" aria-label="Spaces and example rambls">
        <div className="landing-section-head">
          <span className="eyebrow-tag">Three dedicated spaces</span>
          <h2 className="landing-section-title">One space locked per device, shaped to your day</h2>
          <p className="landing-section-sub">
            Switch spaces deliberately in Admin whenever needed. Tasks, ledgers, groceries, and
            briefings never cross between spaces.
          </p>
        </div>

        <div className="space-examples-grid">
          {SPACE_EXAMPLES.map((space) => {
            const Icon = space.icon
            return (
              <article key={space.kind} className="space-example-card">
                <div className="space-example-head">
                  <span className={`pastel-chip ${space.tone}`}>
                    <Icon size={17} strokeWidth={2} />
                  </span>
                  <div>
                    <h3 className="landing-step-title">{space.kind}</h3>
                    <p className="space-example-sub">{space.subtitle}</p>
                  </div>
                </div>

                <div className="example-rambl-quote">
                  <span className="example-quote-label">Example rambl</span>
                  <p>{space.rambl}</p>
                </div>

                <ul className="space-output-list">
                  {space.outputs.map((line) => (
                    <li key={line}>{line}</li>
                  ))}
                </ul>
              </article>
            )
          })}
        </div>
      </section>

      {/* Morning Briefing Explainer */}
      <section className="explainer-card" aria-label="Morning briefing and sourced numbers">
        <div className="explainer-head">
          <span className="pastel-chip is-violet">
            <Sun size={18} strokeWidth={2} />
          </span>
          <div>
            <span className="eyebrow-tag">Morning briefing</span>
            <h2 className="landing-section-title">Live sourced numbers, never invented by AI</h2>
          </div>
        </div>

        <p className="subpage-lead">
          Each morning briefing builds a deterministic facts block from your overdue tasks, today&apos;s
          schedule, active goals, Khata totals, and allowlisted live feeds before phrasing a short
          spoken summary (&le;120 words, synthesized in &le;350-character cached audio chunks).
        </p>

        <div className="explainer-pillars">
          <div className="explainer-pillar">
            <span className="pastel-chip is-mint">
              <Database size={15} strokeWidth={2} />
            </span>
            <div>
              <strong className="trust-title">Fixed allowlisted sources</strong>
              <p className="trust-body">
                Jewellery spaces fetch IBJA gold/silver rates via India API (GoldPrice.earth retail
                fallback); Student &amp; custom Business spaces fetch Hacker News Algolia; Family
                briefings stay 100% local to your members and grocery list.
              </p>
            </div>
          </div>

          <div className="explainer-pillar">
            <span className="pastel-chip is-violet">
              <ShieldCheck size={15} strokeWidth={2} />
            </span>
            <div>
              <strong className="trust-title">Strict number &amp; script guard</strong>
              <p className="trust-body">
                Every spoken number is verified against the facts block. If the LLM alters a digit
                or drifts into the wrong script, Rambl falls back to a deterministic template — and
                stale or failed fetches are clearly marked.
              </p>
            </div>
          </div>

          <div className="explainer-pillar">
            <span className="pastel-chip is-lilac">
              <FileText size={15} strokeWidth={2} />
            </span>
            <div>
              <strong className="trust-title">Informational framing only</strong>
              <p className="trust-body">
                Market cards include source, fetch timestamp, and &ldquo;excl. GST &amp; making
                charges&rdquo; notes where applicable. Suggestions stay &ldquo;watch / consider&rdquo;,
                never financial advice.
              </p>
            </div>
          </div>
        </div>
      </section>

      {/* Family Invite Loop Diagram */}
      <section className="landing-section" aria-label="Shared family invite loop">
        <div className="landing-section-head">
          <span className="eyebrow-tag">Shared family loop</span>
          <h2 className="landing-section-title">One task on the board, targeted to the right device</h2>
          <p className="landing-section-sub">
            No passwords or accounts required — each family member claims their identity once from
            an invite link.
          </p>
        </div>

        <ol className="flow-diagram-grid">
          {FAMILY_LOOP_STEPS.map((item) => {
            const Icon = item.icon
            return (
              <li key={item.step} className="flow-diagram-card">
                <div className="flow-diagram-top">
                  <span className="flow-step-badge">{item.step}</span>
                  <span className="pastel-chip is-lilac">
                    <Icon size={15} strokeWidth={2} />
                  </span>
                </div>
                <h3 className="flow-diagram-title">{item.title}</h3>
                <p className="flow-diagram-body">{item.detail}</p>
              </li>
            )
          })}
        </ol>
      </section>

      {/* Bottom CTA Band */}
      <section className="subpage-cta-band" aria-label="Get started with Rambl">
        <div>
          <span className="eyebrow-tag">Ready in under a minute</span>
          <h2 className="landing-section-title">Set up your space by talking</h2>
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
            onClick={() => onNavigate('languages')}
          >
            <span>Browse 11 languages</span>
          </button>
        </div>
      </section>
    </MarketingChrome>
  )
}
