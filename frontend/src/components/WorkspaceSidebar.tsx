import {
  Bell,
  BookOpen,
  ChevronRight,
  FileUp,
  Globe,
  Home,
  LayoutGrid,
  LogOut,
  Mic,
  PenLine,
  Settings,
  ShoppingBasket,
  SlidersHorizontal,
  Square,
  Target,
} from 'lucide-react'
import type { FamilyMember, Profile, ProfileKind } from '../types'
import { getMemberInitials } from '../utils/family'
import { getLanguageOption } from '../utils/languages'

export type WorkspaceView = 'home' | 'updates' | 'settings' | 'admin' | 'privacy'
export type HomeSectionKey = 'home' | 'board' | 'goals' | 'space-extra'

const KIND_LABELS: Record<ProfileKind, string> = {
  business: 'Business',
  student: 'Student',
  family: 'Family',
}

interface WorkspaceSidebarProps {
  profile: Profile
  currentMember: FamilyMember | null
  activeView: WorkspaceView
  activeHomeSection: HomeSectionKey
  updatesBadgeCount: number
  isRecording: boolean
  isProcessing: boolean
  isVoiceSupported: boolean
  onSelectHomeSection: (section: HomeSectionKey) => void
  onSelectView: (view: Exclude<WorkspaceView, 'home' | 'privacy'>) => void
  onOpenLanguageSettings: () => void
  onQuickNewRambl: () => void
  onQuickVoiceAssistant: () => void
  onQuickAddBill: () => void
  onRequestExit: () => void
}

export function WorkspaceSidebar({
  profile,
  currentMember,
  activeView,
  activeHomeSection,
  updatesBadgeCount,
  isRecording,
  isProcessing,
  isVoiceSupported,
  onSelectHomeSection,
  onSelectView,
  onOpenLanguageSettings,
  onQuickNewRambl,
  onQuickVoiceAssistant,
  onQuickAddBill,
  onRequestExit,
}: WorkspaceSidebarProps) {
  const isBusiness = profile.kind === 'business'
  const isFamily = profile.kind === 'family'
  const canScanBills = isBusiness || isFamily
  const langOption = getLanguageOption(profile.language_mix)
  const displayName =
    currentMember?.name || profile.owner_name.trim() || profile.name
  const initials = getMemberInitials(displayName)

  return (
    <aside className="workspace-sidebar" aria-label="Workspace sidebar">
      {/* Brand + Tagline */}
      <div className="sidebar-brand">
        <div className="brand-row">
          <span className="brand-mark" aria-hidden="true">
            <span />
            <span />
            <span />
            <span />
          </span>
          <span className="brand-name">Rambl</span>
        </div>
        <p className="sidebar-tagline">Rambl your words.</p>
      </div>

      {/* Primary Workspace Navigation */}
      <nav className="sidebar-nav" aria-label="Workspace sections">
        <button
          type="button"
          className={`sidebar-nav-item ${
            activeView === 'home' && activeHomeSection === 'home' ? 'is-active' : ''
          }`}
          onClick={() => onSelectHomeSection('home')}
        >
          <Home size={17} strokeWidth={1.9} />
          <span>Home</span>
        </button>

        <button
          type="button"
          className={`sidebar-nav-item ${
            activeView === 'home' && activeHomeSection === 'board' ? 'is-active' : ''
          }`}
          onClick={() => onSelectHomeSection('board')}
        >
          <LayoutGrid size={17} strokeWidth={1.9} />
          <span>Board</span>
        </button>

        <button
          type="button"
          className={`sidebar-nav-item ${
            activeView === 'home' && activeHomeSection === 'goals' ? 'is-active' : ''
          }`}
          onClick={() => onSelectHomeSection('goals')}
        >
          <Target size={17} strokeWidth={1.9} />
          <span>Goals</span>
        </button>

        {isBusiness && (
          <button
            type="button"
            className={`sidebar-nav-item ${
              activeView === 'home' && activeHomeSection === 'space-extra' ? 'is-active' : ''
            }`}
            onClick={() => onSelectHomeSection('space-extra')}
          >
            <BookOpen size={17} strokeWidth={1.9} />
            <span>Khata</span>
          </button>
        )}

        {isFamily && (
          <button
            type="button"
            className={`sidebar-nav-item ${
              activeView === 'home' && activeHomeSection === 'space-extra' ? 'is-active' : ''
            }`}
            onClick={() => onSelectHomeSection('space-extra')}
          >
            <ShoppingBasket size={17} strokeWidth={1.9} />
            <span>Grocery</span>
          </button>
        )}

        <button
          type="button"
          className={`sidebar-nav-item ${activeView === 'updates' ? 'is-active' : ''}`}
          onClick={() => onSelectView('updates')}
        >
          <Bell size={17} strokeWidth={1.9} />
          <span>Updates</span>
          {updatesBadgeCount > 0 && (
            <span
              className="sidebar-badge"
              aria-label={`${updatesBadgeCount} unread updates`}
            >
              {updatesBadgeCount}
            </span>
          )}
        </button>

        <button
          type="button"
          className={`sidebar-nav-item ${
            activeView === 'settings' || activeView === 'privacy' ? 'is-active' : ''
          }`}
          onClick={() => onSelectView('settings')}
        >
          <Settings size={17} strokeWidth={1.9} />
          <span>Settings</span>
        </button>

        <button
          type="button"
          className={`sidebar-nav-item ${activeView === 'admin' ? 'is-active' : ''}`}
          onClick={() => onSelectView('admin')}
          disabled={isRecording}
        >
          <SlidersHorizontal size={17} strokeWidth={1.9} />
          <span>Admin</span>
        </button>
      </nav>

      {/* Quick Actions */}
      <div className="sidebar-section">
        <span className="sidebar-section-label">Quick actions</span>
        <div className="sidebar-quick-list">
          <button
            type="button"
            className="sidebar-quick-btn"
            onClick={onQuickNewRambl}
            disabled={isRecording}
          >
            <PenLine size={15} strokeWidth={2} />
            <span>New rambl</span>
          </button>

          <button
            type="button"
            className={`sidebar-quick-btn ${isRecording ? 'is-recording' : ''}`}
            onClick={onQuickVoiceAssistant}
            disabled={isProcessing || (!isRecording && !isVoiceSupported)}
          >
            {isRecording ? (
              <Square size={13} fill="currentColor" strokeWidth={2} />
            ) : (
              <Mic size={15} strokeWidth={2} />
            )}
            <span>{isRecording ? 'Stop voice' : 'Voice assistant'}</span>
          </button>

          {canScanBills && (
            <button
              type="button"
              className="sidebar-quick-btn"
              onClick={onQuickAddBill}
              disabled={isRecording || isProcessing}
            >
              <FileUp size={15} strokeWidth={2} />
              <span>Add from bill</span>
            </button>
          )}
        </div>
      </div>

      {/* Language Selector Pill */}
      <div className="sidebar-section">
        <span className="sidebar-section-label">Language</span>
        <button
          type="button"
          className="sidebar-lang-pill"
          onClick={onOpenLanguageSettings}
        >
          <Globe size={14} strokeWidth={2} className="sidebar-lang-icon" />
          <span className="sidebar-lang-text">
            {langOption.nativeName} · {langOption.englishName}
          </span>
          <ChevronRight size={14} strokeWidth={2} className="sidebar-lang-arrow" />
        </button>
      </div>

      {/* Bottom Profile Card + Exit Workspace */}
      <div className="sidebar-footer">
        <button
          type="button"
          className="sidebar-profile-card"
          onClick={() => onSelectView('settings')}
        >
          <span className="sidebar-avatar" aria-hidden="true">
            {initials}
          </span>
          <span className="sidebar-profile-meta">
            <strong className="sidebar-profile-name">{displayName}</strong>
            <span className="sidebar-profile-sub">
              {profile.name} · {KIND_LABELS[profile.kind]}
            </span>
          </span>
        </button>

        <button
          type="button"
          className="sidebar-exit-btn"
          onClick={onRequestExit}
          disabled={isRecording}
        >
          <LogOut size={14} strokeWidth={2} />
          <span>Exit workspace</span>
        </button>
      </div>
    </aside>
  )
}
