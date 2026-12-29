import type { ReactNode } from 'react'
import { ArrowRight, ExternalLink, SlidersHorizontal } from 'lucide-react'
import type { MarketingPage } from '../utils/marketingNav'
import { PAGE_TO_HASH } from '../utils/marketingNav'

const NAV_ITEMS: ReadonlyArray<{ page: Exclude<MarketingPage, 'home'>; label: string }> = [
  { page: 'how-it-works', label: 'How it works' },
  { page: 'languages', label: 'Languages' },
  { page: 'privacy', label: 'Privacy & Safety' },
  { page: 'demo', label: 'Demo' },
]

const RAMBL_GITHUB_URL = 'https://github.com/Tanish-8/Rambl'
const RAMBL_LIVE_URL = 'https://rambl.onrender.com'

interface MarketingChromeProps {
  currentPage: MarketingPage
  existingCount: number
  onNavigate: (page: MarketingPage) => void
  onGetStarted: () => void
  onOpenAdmin: () => void
  hero?: ReactNode
  children: ReactNode
}

export function MarketingChrome({
  currentPage,
  existingCount,
  onNavigate,
  onGetStarted,
  onOpenAdmin,
  hero,
  children,
}: MarketingChromeProps) {
  return (
    <div className="marketing-page-wrap">
      {/* Clean White Sticky Navbar (Suno structure: logo left, plain links center, outline + navy pills right) */}
      <div className="marketing-header-wrap">
        <div className="landing-shell">
          <header className="landing-header">
            <button
              type="button"
              className="marketing-brand-btn"
              onClick={() => onNavigate('home')}
              aria-label="Rambl overview"
            >
              <span className="brand-mark" aria-hidden="true">
                <span />
                <span />
                <span />
                <span />
              </span>
              <span className="brand-name">Rambl</span>
            </button>

            <nav className="marketing-nav" aria-label="Rambl pages">
              {NAV_ITEMS.map((item) => {
                const isActive = currentPage === item.page
                return (
                  <a
                    key={item.page}
                    href={PAGE_TO_HASH[item.page]}
                    className={`marketing-nav-link ${isActive ? 'is-active' : ''}`}
                    aria-current={isActive ? 'page' : undefined}
                    onClick={(event) => {
                      event.preventDefault()
                      onNavigate(item.page)
                    }}
                  >
                    {item.label}
                  </a>
                )
              })}
            </nav>

            <div className="landing-header-actions">
              <button
                type="button"
                className="nav-outline-pill"
                onClick={onOpenAdmin}
                title={existingCount > 0 ? `Admin (${existingCount} spaces)` : 'Open Admin'}
              >
                <SlidersHorizontal size={14} strokeWidth={1.6} className="nav-btn-icon" />
                <span>Admin</span>
              </button>
              <button type="button" className="briefing-button nav-primary-pill" onClick={onGetStarted}>
                <span>Get started</span>
                <ArrowRight size={14} strokeWidth={1.8} className="nav-btn-icon" />
              </button>
            </div>
          </header>
        </div>
      </div>

      {/* Optional Full-Width Edge-to-Edge Hero */}
      {hero}

      <main className="landing-main">{children}</main>

      {/* Editorial White Footer */}
      <footer className="marketing-footer-wrap">
        <div className="marketing-footer-inner">
          <div className="marketing-footer">
            <div className="marketing-footer-brand">
              <button
                type="button"
                className="marketing-brand-btn"
                onClick={() => onNavigate('home')}
                aria-label="Back to Rambl landing"
              >
                <span className="brand-mark" aria-hidden="true">
                  <span />
                  <span />
                  <span />
                  <span />
                </span>
                <span className="brand-name">Rambl</span>
              </button>
              <p className="marketing-footer-tagline">Rambl your words. The agent does the work.</p>
              <p className="marketing-footer-note">
                Voice-first tasks, khata, goals, family sharing, and sourced morning briefings
                across 11 Indian languages.
              </p>
            </div>

            <nav className="marketing-footer-links" aria-label="Product links">
              <span className="marketing-footer-heading">Product</span>
              <a
                href="#home"
                className="marketing-footer-link"
                onClick={(event) => {
                  event.preventDefault()
                  onNavigate('home')
                }}
              >
                Overview
              </a>
              {NAV_ITEMS.map((item) => (
                <a
                  key={item.page}
                  href={PAGE_TO_HASH[item.page]}
                  className="marketing-footer-link"
                  onClick={(event) => {
                    event.preventDefault()
                    onNavigate(item.page)
                  }}
                >
                  {item.label}
                </a>
              ))}
            </nav>

            <div className="marketing-footer-links">
              <span className="marketing-footer-heading">Resources</span>
              <a
                href={RAMBL_GITHUB_URL}
                className="marketing-footer-link is-external"
                target="_blank"
                rel="noopener noreferrer"
              >
                <span>GitHub repository</span>
                <ExternalLink size={13} strokeWidth={1.6} />
              </a>
              <a
                href={RAMBL_LIVE_URL}
                className="marketing-footer-link is-external"
                target="_blank"
                rel="noopener noreferrer"
              >
                <span>rambl.onrender.com</span>
                <ExternalLink size={13} strokeWidth={1.6} />
              </a>
            </div>
          </div>

          <div className="marketing-footer-bottom">
            <span>Rambl · Voice-first daily agent for Business, Student &amp; Family spaces</span>
            <span>No login clutter · Built with Sarvam AI</span>
          </div>
        </div>
      </footer>
    </div>
  )
}
