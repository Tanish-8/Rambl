import {
  ArrowRight,
  Check,
  Globe,
  Mic,
  Play,
  ReceiptText,
  SlidersHorizontal,
  Sparkles,
  Sun,
  Users,
} from 'lucide-react'
import type { MarketingPage } from '../utils/marketingNav'
import { MarketingChrome } from './MarketingChrome'

interface DemoPageProps {
  existingCount: number
  onNavigate: (page: MarketingPage) => void
  onGetStarted: () => void
  onOpenAdmin: () => void
}

export default function DemoPage({
  existingCount,
  onNavigate,
  onGetStarted,
  onOpenAdmin,
}: DemoPageProps) {
  return (
    <MarketingChrome
      currentPage="demo"
      existingCount={existingCount}
      onNavigate={onNavigate}
      onGetStarted={onGetStarted}
      onOpenAdmin={onOpenAdmin}
    >
      {/* Hero */}
      <section className="subpage-hero" aria-label="Rambl demo walkthrough">
        <span className="eyebrow-tag">6-beat walkthrough</span>
        <h1 className="subpage-title">See the full Rambl loop in six beats.</h1>
        <p className="subpage-lead">
          Each preview card below is a styled UI illustration of the exact screen flow — not live
          market or account data. Click <strong>Try live demo</strong> to run the real voice
          pipeline yourself.
        </p>

        <div className="landing-cta-row">
          <button
            type="button"
            className="briefing-button landing-cta-primary"
            onClick={onGetStarted}
          >
            <span>Try live demo</span>
            <ArrowRight size={15} strokeWidth={2.2} />
          </button>
          {existingCount > 0 && (
            <button
              type="button"
              className="subtle-action-button landing-cta-secondary"
              onClick={onOpenAdmin}
            >
              <SlidersHorizontal size={14} strokeWidth={2} />
              <span>
                Switch to an existing space ({existingCount})
              </span>
            </button>
          )}
        </div>
      </section>

      {/* Conditional callout when seeded/existing spaces already exist on this device */}
      {existingCount > 0 && (
        <section className="demo-existing-banner" aria-label="Existing spaces available">
          <div className="demo-existing-copy">
            <span className="pastel-chip is-mint">
              <Check size={15} strokeWidth={2.5} />
            </span>
            <div>
              <strong className="trust-title">
                {existingCount}{' '}
                {existingCount === 1 ? 'space is' : 'spaces are'} already on this device
              </strong>
              <p className="trust-body">
                Open Admin to jump directly into an existing or demo-seeded space (such as
                Jewellery, Student, Kirana, or Family) without running onboarding again.
              </p>
            </div>
          </div>
          <button type="button" className="subtle-action-button" onClick={onOpenAdmin}>
            <SlidersHorizontal size={14} strokeWidth={2} />
            <span>Open Admin</span>
          </button>
        </section>
      )}

      {/* 6 Demo Beats Grid */}
      <section className="demo-beats-grid" aria-label="Six guided demo beats">
        {/* Beat 1: Landing & Language */}
        <article className="demo-beat-card">
          <div className="demo-beat-head">
            <span className="pastel-chip is-violet">
              <Globe size={15} strokeWidth={2} />
            </span>
            <span className="landing-step-num">BEAT 01</span>
          </div>
          <h2 className="landing-step-title">Landing &amp; language choice</h2>
          <p className="landing-step-body">
            New visitors land on an uncluttered overview and pick one of 11 Indian languages with an
            instant native greeting preview. Returning devices skip straight to their locked
            dashboard.
          </p>
          <div className="demo-mock-frame" aria-label="Illustrative preview of language picker">
            <div className="demo-mock-header">
              <span>Illustrative preview</span>
              <span>Step 1 of 4</span>
            </div>
            <div className="demo-mock-pills">
              <span className="demo-mock-pill is-selected">తెలుగు · Selected</span>
              <span className="demo-mock-pill">हिन्दी + En</span>
              <span className="demo-mock-pill">தமிழ்</span>
            </div>
            <p className="demo-mock-line">
              నమస్కారం! మీ రోజువారీ పనులు సహజంగా చెప్పండి — Rambl sort చేస్తుంది.
            </p>
          </div>
        </article>

        {/* Beat 2: Onboarding voice setup */}
        <article className="demo-beat-card">
          <div className="demo-beat-head">
            <span className="pastel-chip is-lilac">
              <Mic size={15} strokeWidth={2} />
            </span>
            <span className="landing-step-num">BEAT 02</span>
          </div>
          <h2 className="landing-step-title">Voice onboarding &amp; confirm</h2>
          <p className="landing-step-body">
            Choose Business, Student, or Family, talk for a few seconds about your routine, and
            confirm the extracted space config (language, topics, briefing time) before saving.
          </p>
          <div className="demo-mock-frame" aria-label="Illustrative preview of space proposal">
            <div className="demo-mock-header">
              <span>Illustrative preview</span>
              <span>Review proposal</span>
            </div>
            <div className="demo-mock-kv">
              <span>Space</span>
              <strong>Sri Lakshmi Kirana · Business</strong>
            </div>
            <div className="demo-mock-kv">
              <span>Language</span>
              <strong>Telugu + English (te-IN)</strong>
            </div>
            <div className="demo-mock-actions">
              <span className="demo-mock-btn is-primary">Confirm &amp; enter</span>
              <span className="demo-mock-btn">Try again</span>
            </div>
          </div>
        </article>

        {/* Beat 3: Voice capture & sorting */}
        <article className="demo-beat-card">
          <div className="demo-beat-head">
            <span className="pastel-chip is-violet">
              <Sparkles size={15} strokeWidth={2} />
            </span>
            <span className="landing-step-num">BEAT 03</span>
          </div>
          <h2 className="landing-step-title">Voice capture, board &amp; goals</h2>
          <p className="landing-step-body">
            Tap the orb and speak freely. Rambl shows the raw code-mixed transcript, Prism intent
            tag, and routes items into Today / Tomorrow / Later or long-term Goals — then speaks a
            short confirmation back.
          </p>
          <div className="demo-mock-frame" aria-label="Illustrative preview of voice capture">
            <div className="demo-mock-header">
              <span>Illustrative preview</span>
              <span>Sorted as: task + goal</span>
            </div>
            <p className="demo-mock-line">
              &ldquo;repu morning 9 ki referee ki mail, by end of year publish paper&rdquo;
            </p>
            <div className="demo-mock-pills">
              <span className="demo-mock-pill is-selected">Tomorrow · 9:00 AM IST</span>
              <span className="demo-mock-pill">Goal · Dec 31</span>
            </div>
          </div>
        </article>

        {/* Beat 4: Morning briefing */}
        <article className="demo-beat-card">
          <div className="demo-beat-head">
            <span className="pastel-chip is-violet">
              <Sun size={15} strokeWidth={2} />
            </span>
            <span className="landing-step-num">BEAT 04</span>
          </div>
          <h2 className="landing-step-title">Sourced morning briefing</h2>
          <p className="landing-step-body">
            One tap fetches live allowlisted data (IBJA bullion for Jewellery, Hacker News AI
            stories for Student, local member summary for Family), checks every number, and plays
            chunked audio in your space language.
          </p>
          <div className="demo-mock-frame" aria-label="Illustrative preview of morning briefing">
            <div className="demo-mock-header">
              <span>Illustrative preview</span>
              <span>Audio · 2/4</span>
            </div>
            <div className="demo-mock-kv">
              <span>Card</span>
              <strong>Gold 22K / 24K &amp; Silver benchmark</strong>
            </div>
            <div className="demo-mock-kv">
              <span>Attribution</span>
              <strong>Source + fetched time + Translate toggle</strong>
            </div>
          </div>
        </article>

        {/* Beat 5: Khata confirm & Undo */}
        <article className="demo-beat-card">
          <div className="demo-beat-head">
            <span className="pastel-chip is-mint">
              <ReceiptText size={15} strokeWidth={2} />
            </span>
            <span className="landing-step-num">BEAT 05</span>
          </div>
          <h2 className="landing-step-title">Khata confirm card &amp; 10s Undo</h2>
          <p className="landing-step-body">
            Dictate sales, expenses, or udhaar — or scan a bill photo. Entries pause on a review
            card with inline rupee edit before touching the ledger, followed by a 10-second Undo
            toast.
          </p>
          <div className="demo-mock-frame" aria-label="Illustrative preview of khata confirm">
            <div className="demo-mock-header">
              <span>Illustrative preview</span>
              <span>Awaiting approval</span>
            </div>
            <div className="demo-mock-kv">
              <span>Sale</span>
              <strong>₹5,000</strong>
            </div>
            <div className="demo-mock-kv">
              <span>Udhaar given · Ramesh</span>
              <strong>₹2,000</strong>
            </div>
            <div className="demo-mock-actions">
              <span className="demo-mock-btn is-primary">Confirm &amp; save</span>
              <span className="demo-mock-btn">Edit amount</span>
            </div>
          </div>
        </article>

        {/* Beat 6: Shared Family loop */}
        <article className="demo-beat-card">
          <div className="demo-beat-head">
            <span className="pastel-chip is-lilac">
              <Users size={15} strokeWidth={2} />
            </span>
            <span className="landing-step-num">BEAT 06</span>
          </div>
          <h2 className="landing-step-title">Shared family invite &amp; task loop</h2>
          <p className="landing-step-body">
            Owner creates a family invite link; Dad/Mom/Son join on their own device with one tap.
            Assigned errands pause for confirmation, appear on everyone&apos;s board within 20s, and
            notify back on Done or Can&apos;t do.
          </p>
          <div className="chat-preview-panel" aria-label="Illustrative preview of family task thread">
            <div className="chat-preview-header">
              <span>Illustrative preview · Family loop</span>
              <span>Shared board</span>
            </div>
            <div className="chat-preview-body">
              <div className="chat-bubble is-out">
                <div className="chat-voice-row">
                  <span className="chat-play-mini" aria-hidden="true">
                    <Play size={11} fill="currentColor" strokeWidth={1.6} />
                  </span>
                  <span className="static-waveform" aria-hidden="true">
                    <span />
                    <span />
                    <span />
                    <span />
                    <span />
                    <span />
                    <span />
                    <span />
                  </span>
                </div>
                <span className="chat-bubble-meta">0:06 · Code-mix · Mom · 6:15 PM</span>
              </div>
              <div className="chat-bubble is-in">
                <strong>Bring groceries → Tanish · Today</strong>
                <span className="chat-bubble-meta">Assigned by Mom · Tap Done or Can&apos;t do</span>
              </div>
            </div>
          </div>
        </article>
      </section>

      {/* Bottom CTA */}
      <section className="subpage-cta-band" aria-label="Launch live demo">
        <div>
          <span className="eyebrow-tag">Hands-on test</span>
          <h2 className="landing-section-title">Ready to try it live?</h2>
        </div>
        <div className="landing-cta-row">
          <button
            type="button"
            className="briefing-button landing-cta-primary"
            onClick={onGetStarted}
          >
            <span>Try live demo</span>
            <ArrowRight size={15} strokeWidth={2.2} />
          </button>
          {existingCount > 0 && (
            <button
              type="button"
              className="subtle-action-button landing-cta-secondary"
              onClick={onOpenAdmin}
            >
              <SlidersHorizontal size={14} strokeWidth={2} />
              <span>Admin switch ({existingCount})</span>
            </button>
          )}
        </div>
      </section>
    </MarketingChrome>
  )
}
