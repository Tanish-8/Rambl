import { useEffect, useState, type FormEvent } from 'react'
import {
  AlertCircle,
  ArrowLeft,
  Bell,
  BellRing,
  Check,
  Clock,
  Globe,
  Loader2,
  LogOut,
  ShieldCheck,
  SlidersHorizontal,
  Sun,
  Volume2,
  VolumeX,
  X,
} from 'lucide-react'
import { ApiRequestError, updateProfile } from '../api'
import type { ReminderPermissionState } from '../hooks/useReminderNotifications'
import type {
  FamilyMember,
  LanguageMix,
  Profile,
  ProfileKind,
  ScriptMode,
} from '../types'
import { FAMILY_ROLE_LABELS, getMemberInitials } from '../utils/family'
import { getLanguageOption, LANGUAGE_OPTIONS } from '../utils/languages'

const KIND_LABELS: Record<ProfileKind, string> = {
  business: 'Business',
  student: 'Student',
  family: 'Family',
}

interface SettingsPageProps {
  profile: Profile
  currentMember: FamilyMember | null
  focusSection: 'language' | null
  notificationPermission: ReminderPermissionState
  isFamilySpace: boolean
  speakAlerts: boolean
  isRecording: boolean
  onEnableReminders: () => Promise<void>
  onToggleSpeakAlerts: () => void
  onProfileUpdated: (updated: Profile) => void
  onBackHome: () => void
  onOpenAdmin: () => void
  onOpenPrivacy: () => void
  onRequestExit: () => void
}

export default function SettingsPage({
  profile,
  currentMember,
  focusSection,
  notificationPermission,
  isFamilySpace,
  speakAlerts,
  isRecording,
  onEnableReminders,
  onToggleSpeakAlerts,
  onProfileUpdated,
  onBackHome,
  onOpenAdmin,
  onOpenPrivacy,
  onRequestExit,
}: SettingsPageProps) {
  // Profile card editable fields (saved via PATCH /api/profiles/{id})
  const [ownerName, setOwnerName] = useState(profile.owner_name)
  const [spaceName, setSpaceName] = useState(profile.name)
  const [businessType, setBusinessType] = useState(profile.business_type)
  const [briefingTime, setBriefingTime] = useState(profile.briefing_time ?? '')
  const [isSavingProfile, setIsSavingProfile] = useState(false)
  const [profileSavedMsg, setProfileSavedMsg] = useState<string | null>(null)
  const [profileError, setProfileError] = useState<string | null>(null)

  // Language & script selection (confirm-save via PATCH /api/profiles/{id})
  const [selectedLang, setSelectedLang] = useState<LanguageMix>(profile.language_mix)
  const [selectedScript, setSelectedScript] = useState<ScriptMode>(profile.script)
  const [isSavingLang, setIsSavingLang] = useState(false)
  const [langSavedMsg, setLangSavedMsg] = useState<string | null>(null)
  const [langError, setLangError] = useState<string | null>(null)

  // Scroll to language section when opened via sidebar Language pill
  useEffect(() => {
    if (focusSection === 'language') {
      window.setTimeout(() => {
        document
          .getElementById('settings-language')
          ?.scrollIntoView({ behavior: 'smooth', block: 'start' })
      }, 60)
    }
  }, [focusSection])

  const displayName =
    currentMember?.name || ownerName.trim() || profile.name
  const initials = getMemberInitials(displayName)
  const selectedLangOption = getLanguageOption(selectedLang)

  const hasProfileChanges =
    ownerName.trim() !== profile.owner_name.trim() ||
    spaceName.trim() !== profile.name.trim() ||
    (profile.kind === 'business' &&
      businessType.trim().toLowerCase() !== profile.business_type.trim().toLowerCase()) ||
    (briefingTime.trim() || null) !== (profile.briefing_time ?? null)

  const hasLanguageChanges =
    selectedLang !== profile.language_mix || selectedScript !== profile.script

  async function handleSaveProfile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!spaceName.trim() || isSavingProfile || !hasProfileChanges) return
    setProfileError(null)
    setProfileSavedMsg(null)
    setIsSavingProfile(true)
    try {
      const updated = await updateProfile(profile.id, {
        name: spaceName.trim(),
        owner_name: ownerName.trim(),
        ...(profile.kind === 'business'
          ? { business_type: businessType.trim().toLowerCase() }
          : {}),
        briefing_time: briefingTime.trim() || null,
      })
      onProfileUpdated(updated)
      setProfileSavedMsg('Space profile saved.')
    } catch (err) {
      setProfileError(
        err instanceof ApiRequestError
          ? err.message
          : 'Could not save space settings right now.',
      )
    } finally {
      setIsSavingProfile(false)
    }
  }

  async function handleSaveLanguage() {
    if (isSavingLang || !hasLanguageChanges) return
    setLangError(null)
    setLangSavedMsg(null)
    setIsSavingLang(true)
    try {
      const updated = await updateProfile(profile.id, {
        language_mix: selectedLang,
        script: selectedScript,
      })
      onProfileUpdated(updated)
      setLangSavedMsg(
        `Language updated to ${selectedLangOption.nativeName} (${selectedLangOption.englishName}).`,
      )
    } catch (err) {
      setLangError(
        err instanceof ApiRequestError
          ? err.message
          : 'Could not update language right now.',
      )
    } finally {
      setIsSavingLang(false)
    }
  }

  return (
    <section className="workspace-page" aria-label="Settings and Profile">
      <header className="workspace-page-header">
        <div className="workspace-page-title-block">
          <button type="button" className="subtle-action-button" onClick={onBackHome}>
            <ArrowLeft size={14} strokeWidth={2} />
            <span>Back to Home</span>
          </button>
          <h1 className="workspace-page-title">Settings &amp; Profile</h1>
          <p className="workspace-page-sub">
            {profile.name} · {KIND_LABELS[profile.kind]} space · Local device workspace (no account
            or email required)
          </p>
        </div>

        <button
          type="button"
          className="subtle-action-button"
          onClick={onRequestExit}
          disabled={isRecording}
        >
          <LogOut size={14} strokeWidth={2} />
          <span>Exit workspace</span>
        </button>
      </header>

      {/* Card 1: Space & Profile Details */}
      <form className="settings-card" onSubmit={handleSaveProfile}>
        <div className="settings-profile-hero">
          <span className="settings-avatar-lg" aria-hidden="true">
            {initials}
          </span>
          <div className="settings-profile-summary">
            <div className="settings-profile-title-row">
              <h2 className="settings-card-title">{displayName}</h2>
              <span className="identity-chip">{KIND_LABELS[profile.kind]}</span>
              {profile.business_type && (
                <span className="identity-chip">{profile.business_type}</span>
              )}
              {currentMember && (
                <span className="identity-chip is-member-identity">
                  Device identity: {currentMember.name} · {FAMILY_ROLE_LABELS[currentMember.role]}
                </span>
              )}
            </div>
            <p className="settings-honest-note">
              Rambl has no user accounts or email login yet. Changes below update this space
              directly.
            </p>
          </div>
        </div>

        {profileError && (
          <div className="error-banner" role="alert">
            <AlertCircle size={16} strokeWidth={2} className="error-icon" />
            <p className="error-text">{profileError}</p>
            <button
              type="button"
              className="banner-dismiss"
              onClick={() => setProfileError(null)}
              aria-label="Dismiss error"
            >
              <X size={14} strokeWidth={2} />
            </button>
          </div>
        )}

        {profileSavedMsg && (
          <div className="status-banner" role="status">
            <span className="toast-check-chip" aria-hidden="true">
              <Check size={12} strokeWidth={2.8} />
            </span>
            <span style={{ flex: 1 }}>{profileSavedMsg}</span>
            <button
              type="button"
              className="banner-dismiss"
              onClick={() => setProfileSavedMsg(null)}
              aria-label="Dismiss notice"
            >
              <X size={14} strokeWidth={2} />
            </button>
          </div>
        )}

        <div className="admin-form-grid">
          <label className="form-field">
            <span>Owner / display name</span>
            <input
              type="text"
              className="form-control"
              value={ownerName}
              onChange={(e) => {
                setOwnerName(e.target.value)
                setProfileSavedMsg(null)
              }}
              placeholder="e.g. Tanish"
              maxLength={80}
              disabled={isSavingProfile}
            />
          </label>

          <label className="form-field">
            <span>Space name *</span>
            <input
              type="text"
              className="form-control"
              value={spaceName}
              onChange={(e) => {
                setSpaceName(e.target.value)
                setProfileSavedMsg(null)
              }}
              required
              maxLength={80}
              disabled={isSavingProfile}
            />
          </label>

          {profile.kind === 'business' && (
            <label className="form-field">
              <span>Business type slug</span>
              <input
                type="text"
                className="form-control"
                value={businessType}
                onChange={(e) => {
                  setBusinessType(e.target.value)
                  setProfileSavedMsg(null)
                }}
                placeholder="jewellery, kirana, egg-wholesale, pharmacy"
                maxLength={40}
                disabled={isSavingProfile}
              />
            </label>
          )}

          <label className="form-field">
            <span className="settings-label-inline">
              <Clock size={12} strokeWidth={2} />
              <span>Morning briefing time (IST)</span>
            </span>
            <div className="settings-time-row">
              <input
                type="time"
                className="form-control"
                value={briefingTime}
                onChange={(e) => {
                  setBriefingTime(e.target.value)
                  setProfileSavedMsg(null)
                }}
                disabled={isSavingProfile}
              />
              {briefingTime && (
                <button
                  type="button"
                  className="subtle-action-button"
                  onClick={() => {
                    setBriefingTime('')
                    setProfileSavedMsg(null)
                  }}
                  disabled={isSavingProfile}
                >
                  Clear
                </button>
              )}
            </div>
          </label>
        </div>

        <div className="settings-card-footer">
          <button
            type="submit"
            className="briefing-button"
            disabled={!hasProfileChanges || !spaceName.trim() || isSavingProfile}
          >
            {isSavingProfile ? (
              <>
                <Loader2 className="icon-spin" size={14} strokeWidth={2} />
                <span>Saving...</span>
              </>
            ) : (
              <>
                <Check size={14} strokeWidth={2.3} />
                <span>Save profile changes</span>
              </>
            )}
          </button>
        </div>
      </form>

      {/* Card 2: Language & Script Grid */}
      <section id="settings-language" className="settings-card" aria-label="Space language">
        <div className="settings-card-head">
          <div className="settings-head-left">
            <span className="pastel-chip is-violet">
              <Globe size={16} strokeWidth={2} />
            </span>
            <div>
              <h2 className="settings-card-title">Language &amp; script</h2>
              <p className="settings-honest-note">
                Choose how Rambl speaks confirmations, morning briefings, digests, and on-card
                translations for <strong>{profile.name}</strong>.
              </p>
            </div>
          </div>

          <div className="settings-script-toggle" role="group" aria-label="Script mode">
            <button
              type="button"
              className={`filter-pill ${selectedScript === 'native' ? 'is-active' : ''}`}
              onClick={() => {
                setSelectedScript('native')
                setLangSavedMsg(null)
              }}
              disabled={isSavingLang}
            >
              Native script
            </button>
            <button
              type="button"
              className={`filter-pill ${selectedScript === 'roman' ? 'is-active' : ''}`}
              onClick={() => {
                setSelectedScript('roman')
                setLangSavedMsg(null)
              }}
              disabled={isSavingLang}
            >
              Roman (Latin)
            </button>
          </div>
        </div>

        <div className="lang-preview-banner" role="status" aria-live="polite">
          <span className="lang-preview-code">{selectedLangOption.code}</span>
          <p className="lang-preview-greeting">{selectedLangOption.greeting}</p>
        </div>

        {langError && (
          <div className="error-banner" role="alert">
            <AlertCircle size={16} strokeWidth={2} className="error-icon" />
            <p className="error-text">{langError}</p>
            <button
              type="button"
              className="banner-dismiss"
              onClick={() => setLangError(null)}
              aria-label="Dismiss error"
            >
              <X size={14} strokeWidth={2} />
            </button>
          </div>
        )}

        {langSavedMsg && (
          <div className="status-banner" role="status">
            <span className="toast-check-chip" aria-hidden="true">
              <Check size={12} strokeWidth={2.8} />
            </span>
            <span style={{ flex: 1 }}>{langSavedMsg}</span>
            <button
              type="button"
              className="banner-dismiss"
              onClick={() => setLangSavedMsg(null)}
              aria-label="Dismiss notice"
            >
              <X size={14} strokeWidth={2} />
            </button>
          </div>
        )}

        <div className="lang-cards-grid" role="radiogroup" aria-label="Select space language">
          {LANGUAGE_OPTIONS.map((opt) => {
            const isSelected = selectedLang === opt.value
            return (
              <button
                key={opt.value}
                type="button"
                role="radio"
                aria-checked={isSelected}
                className={`lang-card ${isSelected ? 'is-selected' : ''}`}
                onClick={() => {
                  setSelectedLang(opt.value)
                  setLangSavedMsg(null)
                }}
                disabled={isSavingLang}
              >
                <span className="lang-card-check" aria-hidden="true">
                  {isSelected && <Check size={12} strokeWidth={3} />}
                </span>
                <span className="lang-card-native">{opt.nativeName}</span>
                <span className="lang-card-en">
                  {opt.englishName} · {opt.code}
                </span>
              </button>
            )
          })}
        </div>

        <div className="settings-card-footer">
          <span className="settings-honest-note">
            {hasLanguageChanges
              ? `Ready to switch from ${getLanguageOption(profile.language_mix).englishName} to ${selectedLangOption.englishName}.`
              : `Active language: ${getLanguageOption(profile.language_mix).nativeName} (${getLanguageOption(profile.language_mix).englishName})`}
          </span>
          <button
            type="button"
            className="briefing-button"
            onClick={() => void handleSaveLanguage()}
            disabled={!hasLanguageChanges || isSavingLang}
          >
            {isSavingLang ? (
              <>
                <Loader2 className="icon-spin" size={14} strokeWidth={2} />
                <span>Saving language...</span>
              </>
            ) : (
              <>
                <Check size={14} strokeWidth={2.3} />
                <span>Confirm language</span>
              </>
            )}
          </button>
        </div>
      </section>

      {/* Card 3: Reminders & Alerts */}
      <section className="settings-card" aria-label="Reminders and notifications">
        <div className="settings-row">
          <div className="settings-head-left">
            <span className="pastel-chip is-mint">
              {notificationPermission === 'granted' ? (
                <BellRing size={16} strokeWidth={2} />
              ) : (
                <Bell size={16} strokeWidth={2} />
              )}
            </span>
            <div>
              <h2 className="settings-card-title">Browser reminders</h2>
              <p className="settings-honest-note">
                {notificationPermission === 'granted'
                  ? 'Enabled — timed task reminders and family alerts pop up while this tab is open.'
                  : notificationPermission === 'denied'
                    ? 'Blocked in your browser settings. Overdue tasks and updates still show in-page.'
                    : notificationPermission === 'unsupported'
                      ? 'Not supported in this browser. Overdue markers stay visible on your board.'
                      : 'Allow browser notifications for due task reminders while this tab stays open.'}
              </p>
            </div>
          </div>

          {notificationPermission === 'default' ? (
            <button
              type="button"
              className="briefing-button compact-btn"
              onClick={() => void onEnableReminders()}
            >
              <Bell size={14} strokeWidth={2} />
              <span>Enable reminders</span>
            </button>
          ) : (
            <span className="identity-chip">
              {notificationPermission === 'granted'
                ? 'Active'
                : notificationPermission === 'denied'
                  ? 'Blocked'
                  : 'In-page only'}
            </span>
          )}
        </div>

        {isFamilySpace && currentMember && (
          <div className="settings-row settings-row-divider">
            <div className="settings-head-left">
              <span className="pastel-chip is-lilac">
                {speakAlerts ? (
                  <Volume2 size={16} strokeWidth={2} />
                ) : (
                  <VolumeX size={16} strokeWidth={2} />
                )}
              </span>
              <div>
                <h3 className="settings-card-title">Spoken family alerts</h3>
                <p className="settings-honest-note">
                  Optionally announce new family notifications aloud via browser speech synthesis.
                </p>
              </div>
            </div>

            <button
              type="button"
              className={`filter-pill ${speakAlerts ? 'is-active' : ''}`}
              onClick={onToggleSpeakAlerts}
              aria-pressed={speakAlerts}
            >
              {speakAlerts ? 'Speak alerts: On' : 'Speak alerts: Off'}
            </button>
          </div>
        )}
      </section>

      {/* Card 4: Appearance, Privacy & Space Admin */}
      <section className="settings-card" aria-label="Appearance, privacy, and workspace management">
        <div className="settings-row">
          <div className="settings-head-left">
            <span className="pastel-chip is-lilac">
              <Sun size={16} strokeWidth={2} />
            </span>
            <div>
              <h2 className="settings-card-title">Appearance</h2>
              <p className="settings-honest-note">
                Light theme only (pale lavender &amp; violet). Animations automatically respect your
                device&apos;s reduced-motion preference.
              </p>
            </div>
          </div>
          <span className="identity-chip">Light only</span>
        </div>

        <div className="settings-row settings-row-divider">
          <div className="settings-head-left">
            <span className="pastel-chip is-mint">
              <ShieldCheck size={16} strokeWidth={2} />
            </span>
            <div>
              <h2 className="settings-card-title">Privacy &amp; Safety</h2>
              <p className="settings-honest-note">
                Confirm-before-save for money &amp; assignments, sourced numbers, server-side
                secrets, and honest hackathon limits.
              </p>
            </div>
          </div>
          <button type="button" className="subtle-action-button" onClick={onOpenPrivacy}>
            <span>Read Privacy &amp; Safety</span>
          </button>
        </div>

        <div className="settings-row settings-row-divider">
          <div className="settings-head-left">
            <span className="pastel-chip is-violet">
              <SlidersHorizontal size={16} strokeWidth={2} />
            </span>
            <div>
              <h2 className="settings-card-title">Spaces &amp; family invites</h2>
              <p className="settings-honest-note">
                Create spaces by voice, switch your locked active space, or manage family invites in
                Admin.
              </p>
            </div>
          </div>
          <button
            type="button"
            className="subtle-action-button"
            onClick={onOpenAdmin}
            disabled={isRecording}
          >
            <span>Open Admin</span>
          </button>
        </div>

        <div className="settings-row settings-row-divider">
          <div className="settings-head-left">
            <span className="pastel-chip is-violet">
              <LogOut size={16} strokeWidth={2} />
            </span>
            <div>
              <h2 className="settings-card-title">Exit workspace on this device</h2>
              <p className="settings-honest-note">
                Clears only your local active space selection and returns to the landing overview.
                All spaces and data stay saved.
              </p>
            </div>
          </div>
          <button
            type="button"
            className="subtle-action-button"
            onClick={onRequestExit}
            disabled={isRecording}
          >
            <LogOut size={14} strokeWidth={2} />
            <span>Exit workspace</span>
          </button>
        </div>
      </section>
    </section>
  )
}
