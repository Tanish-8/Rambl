import { useState, type FormEvent } from 'react'
import {
  ArrowLeft,
  ArrowRight,
  Check,
  Edit3,
  Loader2,
  LogOut,
  Mic,
  Plus,
  RotateCcw,
  Square,
  Trash2,
  X,
} from 'lucide-react'
import {
  ApiRequestError,
  confirmProfileSetup,
  createProfile,
  deleteProfile,
  proposeProfileSetupText,
  proposeProfileSetupVoice,
  resetDemoData,
  updateProfile,
} from '../api'
import {
  formatRecordingElapsed,
  type RecordedClip,
  useAudioRecorder,
} from '../hooks/useAudioRecorder'
import type {
  FamilyMember,
  LanguageMix,
  Profile,
  ProfileCreateInput,
  ProfileKind,
  ProfileSetupProposalResponse,
  ScriptMode,
} from '../types'

import { LANGUAGE_OPTIONS } from '../utils/languages'
import { AdminFamilySection } from './AdminFamilySection'

interface AdminPanelProps {
  profiles: Profile[]
  activeProfileId: string | null
  currentMemberId: number | null
  demoMode: boolean
  onProfilesChanged: (nextProfiles: Profile[]) => void
  onDemoResetComplete: (seededProfiles: Profile[]) => void
  onMakeActive: (profileId: string) => void
  onActiveProfileDeleted: (remainingProfiles: Profile[]) => void
  onFamilyMembersChanged: (profileId: string, members: FamilyMember[]) => void
  onSelectDeviceMember: (profileId: string, member: FamilyMember) => void
  onPlayConfirmationAudio: (base64Audio: string, mimeType: string) => void
  onRequestExit?: () => void
  onClose: () => void
}

function parseCsv(raw: string): string[] {
  return raw
    .split(',')
    .map((s) => s.trim())
    .filter(Boolean)
}

export default function AdminPanel({
  profiles,
  activeProfileId,
  currentMemberId,
  demoMode,
  onProfilesChanged,
  onDemoResetComplete,
  onMakeActive,
  onActiveProfileDeleted,
  onFamilyMembersChanged,
  onSelectDeviceMember,
  onPlayConfirmationAudio,
  onRequestExit,
  onClose,
}: AdminPanelProps) {
  const [adminError, setAdminError] = useState<string | null>(null)
  const [adminStatus, setAdminStatus] = useState<string | null>(null)

  // Voice / Text space setup state
  const [setupTarget, setSetupTarget] = useState<'new' | string>('new')
  const [setupText, setSetupText] = useState('')
  const [isProposing, setIsProposing] = useState(false)
  const [proposal, setProposal] = useState<ProfileSetupProposalResponse | null>(null)
  const [isConfirming, setIsConfirming] = useState(false)

  // Manual form state (fallback)
  const [editingProfileId, setEditingProfileId] = useState<string | null>(null)
  const [showManualForm, setShowManualForm] = useState(false)
  const [name, setName] = useState('')
  const [kind, setKind] = useState<ProfileKind>('business')
  const [ownerName, setOwnerName] = useState('')
  const [businessName, setBusinessName] = useState('')
  const [businessType, setBusinessType] = useState('')
  const [languageMix, setLanguageMix] = useState<LanguageMix>('te-en')
  const [script, setScript] = useState<ScriptMode>('native')
  const [ttsSpeaker, setTtsSpeaker] = useState('')
  const [topicsCsv, setTopicsCsv] = useState('')
  const [vocabCsv, setVocabCsv] = useState('')
  const [watchCsv, setWatchCsv] = useState('')
  const [briefingTime, setBriefingTime] = useState('')
  const [isSavingForm, setIsSavingForm] = useState(false)

  // Deliberate switch & delete confirmation states
  const [pendingSwitchId, setPendingSwitchId] = useState<string | null>(null)
  const [pendingDeleteId, setPendingDeleteId] = useState<string | null>(null)
  const [needsForceDeleteId, setNeedsForceDeleteId] = useState<string | null>(null)
  const [showDemoResetConfirm, setShowDemoResetConfirm] = useState(false)
  const [isResettingDemo, setIsResettingDemo] = useState(false)

  const targetIdOrNull = setupTarget === 'new' ? null : setupTarget

  async function handleSetupVoiceReady(clip: RecordedClip) {
    setAdminError(null)
    setAdminStatus(null)
    setIsProposing(true)
    try {
      const result = await proposeProfileSetupVoice(
        clip.blob,
        clip.filename,
        clip.mimeType,
        targetIdOrNull,
      )
      setProposal(result)
      if (result.confirmation_audio_base64) {
        onPlayConfirmationAudio(result.confirmation_audio_base64, result.audio_mime_type)
      }
    } catch (err) {
      setAdminError(
        err instanceof ApiRequestError
          ? err.message
          : 'Could not extract space settings from your recording.',
      )
    } finally {
      setIsProposing(false)
    }
  }

  const {
    isStarting,
    isRecording,
    elapsedMs,
    recorderError,
    startRecording,
    stopRecording,
    clearRecorderError,
  } = useAudioRecorder((clip) => {
    void handleSetupVoiceReady(clip)
  })

  async function handleProposeText(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const trimmed = setupText.trim()
    if (!trimmed || isProposing) return
    setAdminError(null)
    setAdminStatus(null)
    setIsProposing(true)
    try {
      const result = await proposeProfileSetupText(trimmed, targetIdOrNull)
      setProposal(result)
      setSetupText('')
      if (result.confirmation_audio_base64) {
        onPlayConfirmationAudio(result.confirmation_audio_base64, result.audio_mime_type)
      }
    } catch (err) {
      setAdminError(
        err instanceof ApiRequestError
          ? err.message
          : 'Could not prepare space proposal right now.',
      )
    } finally {
      setIsProposing(false)
    }
  }

  async function handleConfirmProposal() {
    if (!proposal) return
    setAdminError(null)
    setIsConfirming(true)
    try {
      const confirmed = await confirmProfileSetup(proposal.proposal_id)
      const saved = confirmed.profile
      const nextList =
        confirmed.mode === 'create'
          ? [...profiles, saved]
          : profiles.map((p) => (p.id === saved.id ? saved : p))
      onProfilesChanged(nextList)
      setProposal(null)
      setAdminStatus(
        confirmed.mode === 'create'
          ? `Created space "${saved.name}". Click "Use this space on this device" below to switch into it.`
          : `Updated space "${saved.name}".`,
      )
    } catch (err) {
      setAdminError(
        err instanceof ApiRequestError ? err.message : 'Could not confirm space changes.',
      )
    } finally {
      setIsConfirming(false)
    }
  }

  async function handleConfirmDemoReset() {
    setAdminError(null)
    setAdminStatus(null)
    setIsResettingDemo(true)
    try {
      const result = await resetDemoData()
      setShowDemoResetConfirm(false)
      setProposal(null)
      setShowManualForm(false)
      onDemoResetComplete(result.profiles)
      setAdminStatus(result.summary)
    } catch (err) {
      setAdminError(
        err instanceof ApiRequestError ? err.message : 'Could not reset demo data.',
      )
    } finally {
      setIsResettingDemo(false)
    }
  }

  function openCreateForm() {
    setEditingProfileId(null)
    setName('')
    setKind('business')
    setOwnerName('')
    setBusinessName('')
    setBusinessType('')
    setLanguageMix('te-en')
    setScript('native')
    setTtsSpeaker('')
    setTopicsCsv('')
    setVocabCsv('')
    setWatchCsv('')
    setBriefingTime('')
    setShowManualForm(true)
  }

  function openEditForm(profile: Profile) {
    setEditingProfileId(profile.id)
    setName(profile.name)
    setKind(profile.kind)
    setOwnerName(profile.owner_name)
    setBusinessName(profile.business_name)
    setBusinessType(profile.business_type)
    setLanguageMix(profile.language_mix)
    setScript(profile.script)
    setTtsSpeaker(profile.tts_speaker ?? '')
    setTopicsCsv(profile.briefing_topics.join(', '))
    setVocabCsv(profile.vocabulary.join(', '))
    setWatchCsv(profile.watch_items.join(', '))
    setBriefingTime(profile.briefing_time ?? '')
    setShowManualForm(true)
  }

  async function handleManualSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!name.trim()) return
    setAdminError(null)
    setAdminStatus(null)
    setIsSavingForm(true)

    const payload: ProfileCreateInput = {
      name: name.trim(),
      kind,
      owner_name: ownerName.trim(),
      business_name: businessName.trim(),
      business_type: businessType.trim().toLowerCase(),
      language_mix: languageMix,
      script,
      tts_speaker: ttsSpeaker.trim() || null,
      briefing_topics: parseCsv(topicsCsv),
      vocabulary: parseCsv(vocabCsv),
      watch_items: parseCsv(watchCsv),
      briefing_time: briefingTime.trim() || null,
    }

    try {
      if (editingProfileId) {
        const updated = await updateProfile(editingProfileId, payload)
        onProfilesChanged(profiles.map((p) => (p.id === updated.id ? updated : p)))
        setAdminStatus(`Saved changes to "${updated.name}".`)
      } else {
        const created = await createProfile(payload)
        onProfilesChanged([...profiles, created])
        setAdminStatus(
          `Created space "${created.name}". Click "Use this space on this device" below to switch into it.`,
        )
      }
      setShowManualForm(false)
      setEditingProfileId(null)
    } catch (err) {
      setAdminError(
        err instanceof ApiRequestError ? err.message : 'Could not save space settings.',
      )
    } finally {
      setIsSavingForm(false)
    }
  }

  async function handleDeleteSpace(profileId: string, force: boolean) {
    setAdminError(null)
    setAdminStatus(null)
    try {
      await deleteProfile(profileId, force)
      const remaining = profiles.filter((p) => p.id !== profileId)
      setPendingDeleteId(null)
      setNeedsForceDeleteId(null)
      setPendingSwitchId(null)
      if (activeProfileId === profileId) {
        onActiveProfileDeleted(remaining)
        return
      }
      onProfilesChanged(remaining)
      setAdminStatus('Space deleted.')
    } catch (err) {
      if (err instanceof ApiRequestError && err.status === 409 && !force) {
        setNeedsForceDeleteId(profileId)
      } else {
        setAdminError(
          err instanceof ApiRequestError ? err.message : 'Could not delete space.',
        )
      }
    }
  }

  const displayedError = adminError ?? recorderError

  return (
    <section className="admin-panel" aria-label="Spaces administration">
      <header className="admin-header">
        <div className="admin-header-left">
          <button type="button" className="subtle-action-button" onClick={onClose}>
            <ArrowLeft size={14} strokeWidth={2} />
            <span>{activeProfileId ? 'Back to dashboard' : 'Back to setup'}</span>
          </button>
          <div>
            <h2 className="admin-title">Spaces &amp; Voice Setup</h2>
            <p className="admin-subtitle">
              Create or customize spaces by talking, or deliberately switch Rambl&apos;s locked
              active space below.
            </p>
          </div>
        </div>

        <div className="admin-header-actions">
          <button type="button" className="subtle-action-button" onClick={openCreateForm}>
            <Plus size={14} strokeWidth={2} />
            <span>New space form</span>
          </button>
          {activeProfileId && onRequestExit && (
            <button
              type="button"
              className="subtle-action-button"
              onClick={onRequestExit}
              disabled={isRecording}
            >
              <LogOut size={14} strokeWidth={2} />
              <span>Exit workspace</span>
            </button>
          )}
        </div>
      </header>

      {displayedError && (
        <div className="error-banner" role="alert">
          <p className="error-text">{displayedError}</p>
          <button
            type="button"
            className="banner-dismiss"
            onClick={() => {
              setAdminError(null)
              clearRecorderError()
            }}
            aria-label="Dismiss error"
          >
            <X size={14} strokeWidth={2} />
          </button>
        </div>
      )}

      {adminStatus && (
        <div className="status-banner" role="status">
          <Check size={15} strokeWidth={2.2} />
          <span>{adminStatus}</span>
        </div>
      )}

      {/* Primary: Voice / Text Setup Proposal */}
      <div className="admin-card">
        <div className="admin-card-header">
          <h3 className="admin-card-title">Set up or customize by talking</h3>
          <div className="setup-target-row">
            <label htmlFor="setup-target-select" className="form-label-inline">
              Target:
            </label>
            <select
              id="setup-target-select"
              className="form-control compact"
              value={setupTarget}
              onChange={(e) => {
                setSetupTarget(e.target.value)
                setProposal(null)
              }}
              disabled={isRecording || isProposing}
            >
              <option value="new">Create a new space</option>
              {profiles.map((p) => (
                <option key={p.id} value={p.id}>
                  Customize: {p.name}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="voice-setup-bar">
          <button
            type="button"
            className={`voice-setup-mic ${isRecording ? 'is-recording' : ''}`}
            onClick={
              isRecording
                ? stopRecording
                : () => {
                    setAdminError(null)
                    clearRecorderError()
                    void startRecording()
                  }
            }
            disabled={isProposing || isStarting}
            aria-label={
              isRecording
                ? 'Stop setup recording'
                : isStarting
                  ? 'Starting microphone'
                  : 'Start setup recording'
            }
          >
            {isProposing || isStarting ? (
              <Loader2 className="icon-spin" size={18} strokeWidth={2} />
            ) : isRecording ? (
              <Square size={15} fill="currentColor" strokeWidth={2} />
            ) : (
              <Mic size={18} strokeWidth={2} />
            )}
            <span>
              {isProposing
                ? 'Extracting proposal...'
                : isStarting
                  ? 'Starting microphone...'
                  : isRecording
                    ? `Listening (${formatRecordingElapsed(elapsedMs)}) — Tap to stop`
                    : 'Speak setup instruction'}
            </span>
          </button>

          <form className="voice-setup-form" onSubmit={handleProposeText}>
            <input
              type="text"
              className="text-fallback-input"
              value={setupText}
              onChange={(e) => setSetupText(e.target.value)}
              placeholder={
                setupTarget === 'new'
                  ? 'e.g. Create a kirana shop space for Ramesh in Hinglish, briefing at 08:30'
                  : 'e.g. naaku Hinglish lo cheppu / English lo matladu'
              }
              disabled={isProposing || isRecording}
            />
            <button
              type="submit"
              className="text-submit-button"
              disabled={!setupText.trim() || isProposing || isRecording}
            >
              <span>Propose</span>
              <ArrowRight size={14} strokeWidth={2} />
            </button>
          </form>
        </div>

        {proposal && (
          <div className="proposal-box">
            <div className="proposal-header">
              <div>
                <h4 className="proposal-title">
                  {proposal.mode === 'create'
                    ? `Proposed new space: ${proposal.proposed.name}`
                    : `Proposed changes for ${proposal.proposed.name}`}
                </h4>
                <p className="proposal-transcript">Heard: &ldquo;{proposal.transcript}&rdquo;</p>
              </div>
              <div className="proposal-actions">
                <button
                  type="button"
                  className="briefing-button"
                  onClick={() => void handleConfirmProposal()}
                  disabled={isConfirming}
                >
                  <Check size={14} strokeWidth={2.2} />
                  <span>{isConfirming ? 'Saving...' : 'Confirm & save'}</span>
                </button>
                <button
                  type="button"
                  className="subtle-action-button"
                  onClick={() => setProposal(null)}
                  disabled={isConfirming}
                >
                  Discard
                </button>
              </div>
            </div>

            {proposal.mode === 'update' && proposal.diff.length > 0 ? (
              <ul className="diff-list">
                {proposal.diff.map((d) => (
                  <li key={d.field} className="diff-row">
                    <span className="diff-field">{d.field}</span>
                    <span className="diff-old">{d.old_value}</span>
                    <ArrowRight size={12} strokeWidth={2} />
                    <span className="diff-new">{d.new_value}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <dl className="proposal-grid">
                <div>
                  <dt>Kind</dt>
                  <dd>{proposal.proposed.kind}</dd>
                </div>
                <div>
                  <dt>Business type</dt>
                  <dd>{proposal.proposed.business_type || '—'}</dd>
                </div>
                <div>
                  <dt>Owner / Business</dt>
                  <dd>
                    {[proposal.proposed.owner_name, proposal.proposed.business_name]
                      .filter(Boolean)
                      .join(' · ') || '—'}
                  </dd>
                </div>
                <div>
                  <dt>Language &amp; script</dt>
                  <dd>
                    {proposal.proposed.language_mix} ({proposal.proposed.script}) ·{' '}
                    {proposal.proposed.tts_language_code}
                  </dd>
                </div>
                <div>
                  <dt>Briefing topics</dt>
                  <dd>{proposal.proposed.briefing_topics.join(', ') || '—'}</dd>
                </div>
                <div>
                  <dt>Watch items</dt>
                  <dd>{proposal.proposed.watch_items.join(', ') || '—'}</dd>
                </div>
                {proposal.proposed.proposed_members &&
                  proposal.proposed.proposed_members.length > 0 && (
                    <div>
                      <dt>Proposed family members</dt>
                      <dd>
                        {proposal.proposed.proposed_members
                          .map((m) => `${m.name} (${m.role})`)
                          .join(', ')}
                      </dd>
                    </div>
                  )}
              </dl>
            )}

            <p className="proposal-confirm-caption">{proposal.confirmation_text}</p>
          </div>
        )}
      </div>

      {/* Spaces List with deliberate space-switch confirmation */}
      <div className="admin-card">
        <h3 className="admin-card-title">Configured spaces ({profiles.length})</h3>
        <ul className="spaces-list">
          {profiles.map((p) => {
            const isActive = p.id === activeProfileId
            const isConfirmingSwitch = pendingSwitchId === p.id
            const isConfirmingDel = pendingDeleteId === p.id
            const needsForce = needsForceDeleteId === p.id

            return (
              <li key={p.id} className={`space-row ${isActive ? 'is-active-space' : ''}`}>
                <div className="space-row-main">
                  <div className="space-row-top">
                    <span className="space-name">{p.name}</span>
                    {isActive && <span className="active-space-marker">Active</span>}
                    <span className="space-meta-mono">
                      {p.kind}
                      {p.business_type ? ` / ${p.business_type}` : ''} · {p.language_mix} (
                      {p.script})
                    </span>
                  </div>
                  <p className="space-details">
                    {p.owner_name && <span>Owner: {p.owner_name} · </span>}
                    {p.business_name && p.business_name !== p.name && (
                      <span>Business: {p.business_name} · </span>
                    )}
                    <span>
                      Topics: {p.briefing_topics.length > 0 ? p.briefing_topics.join(', ') : 'none'}
                    </span>
                    {p.briefing_time && <span> · Briefing: {p.briefing_time} IST</span>}
                  </p>

                  {isConfirmingSwitch && (
                    <div className="switch-confirm-box" role="region" aria-label={`Confirm switch to ${p.name}`}>
                      <p className="switch-confirm-text">
                        Switch Rambl to {p.name}? Tasks, briefing and khata will change.
                      </p>
                      <div className="switch-confirm-actions">
                        <button
                          type="button"
                          className="briefing-button compact-btn"
                          onClick={() => {
                            setPendingSwitchId(null)
                            onMakeActive(p.id)
                          }}
                        >
                          Confirm switch
                        </button>
                        <button
                          type="button"
                          className="subtle-action-button"
                          onClick={() => setPendingSwitchId(null)}
                        >
                          Cancel
                        </button>
                      </div>
                    </div>
                  )}
                </div>

                <div className="space-row-actions">
                  {needsForce ? (
                    <div className="delete-confirm-inline">
                      <span className="delete-warning-text">Has tasks/khata. Delete all?</span>
                      <button
                        type="button"
                        className="reminder-action-clear"
                        onClick={() => void handleDeleteSpace(p.id, true)}
                      >
                        Force delete
                      </button>
                      <button
                        type="button"
                        className="reminder-action-cancel"
                        onClick={() => {
                          setNeedsForceDeleteId(null)
                          setPendingDeleteId(null)
                        }}
                      >
                        Cancel
                      </button>
                    </div>
                  ) : isConfirmingDel ? (
                    <div className="delete-confirm-inline">
                      <button
                        type="button"
                        className="reminder-action-clear"
                        onClick={() => void handleDeleteSpace(p.id, false)}
                      >
                        Confirm delete
                      </button>
                      <button
                        type="button"
                        className="reminder-action-cancel"
                        onClick={() => setPendingDeleteId(null)}
                      >
                        Cancel
                      </button>
                    </div>
                  ) : (
                    <>
                      {!isActive && (
                        <button
                          type="button"
                          className="make-active-button"
                          onClick={() => {
                            setPendingDeleteId(null)
                            setNeedsForceDeleteId(null)
                            setPendingSwitchId(isConfirmingSwitch ? null : p.id)
                          }}
                        >
                          Use this space on this device
                        </button>
                      )}
                      <button
                        type="button"
                        className="subtle-action-button"
                        onClick={() => openEditForm(p)}
                      >
                        <Edit3 size={13} strokeWidth={2} />
                        <span>Edit</span>
                      </button>
                      <button
                        type="button"
                        className="task-delete"
                        onClick={() => {
                          setPendingSwitchId(null)
                          setPendingDeleteId(p.id)
                        }}
                        disabled={profiles.length <= 1}
                        title={
                          profiles.length <= 1
                            ? 'Cannot delete the last space'
                            : `Delete ${p.name}`
                        }
                        aria-label={`Delete space ${p.name}`}
                      >
                        <Trash2 size={15} strokeWidth={1.8} />
                      </button>
                    </>
                  )}
                </div>
              </li>
            )
          })}
        </ul>
      </div>

      {/* Family Members & Invite Links */}
      <AdminFamilySection
        familyProfiles={profiles.filter((p) => p.kind === 'family')}
        activeProfileId={activeProfileId}
        currentMemberId={currentMemberId}
        onMembersUpdated={onFamilyMembersChanged}
        onSelectDeviceMember={onSelectDeviceMember}
        onError={(msg) => setAdminError(msg)}
        onStatus={(msg) => setAdminStatus(msg)}
      />

      {/* Manual Create / Edit Form Fallback */}
      {showManualForm && (
        <form className="admin-card admin-form" onSubmit={handleManualSubmit}>
          <div className="admin-card-header">
            <h3 className="admin-card-title">
              {editingProfileId ? 'Edit space' : 'Create space'}
            </h3>
            <button
              type="button"
              className="banner-dismiss"
              onClick={() => setShowManualForm(false)}
              aria-label="Close form"
            >
              <X size={15} strokeWidth={2} />
            </button>
          </div>

          <div className="admin-form-grid">
            <label className="form-field">
              <span>Space name *</span>
              <input
                type="text"
                className="form-control"
                value={name}
                onChange={(e) => setName(e.target.value)}
                required
                maxLength={80}
              />
            </label>

            <label className="form-field">
              <span>Kind</span>
              <select
                className="form-control"
                value={kind}
                onChange={(e) => setKind(e.target.value as ProfileKind)}
              >
                <option value="business">Business</option>
                <option value="student">Student</option>
                <option value="family">Family</option>
              </select>
            </label>

            <label className="form-field">
              <span>Owner name</span>
              <input
                type="text"
                className="form-control"
                value={ownerName}
                onChange={(e) => setOwnerName(e.target.value)}
                maxLength={80}
              />
            </label>

            <label className="form-field">
              <span>Business name</span>
              <input
                type="text"
                className="form-control"
                value={businessName}
                onChange={(e) => setBusinessName(e.target.value)}
                maxLength={80}
              />
            </label>

            <label className="form-field">
              <span>Business type slug</span>
              <input
                type="text"
                className="form-control"
                value={businessType}
                onChange={(e) => setBusinessType(e.target.value)}
                placeholder="jewellery, kirana, egg-wholesale, pharmacy"
                maxLength={40}
              />
            </label>

            <label className="form-field">
              <span>Language mix</span>
              <select
                className="form-control"
                value={languageMix}
                onChange={(e) => setLanguageMix(e.target.value as LanguageMix)}
              >
                {LANGUAGE_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.adminLabel}
                  </option>
                ))}
              </select>
            </label>

            <label className="form-field">
              <span>Script</span>
              <select
                className="form-control"
                value={script}
                onChange={(e) => setScript(e.target.value as ScriptMode)}
              >
                <option value="native">Native script</option>
                <option value="roman">Roman (Latin)</option>
              </select>
            </label>

            <label className="form-field">
              <span>Briefing time (HH:MM IST)</span>
              <input
                type="time"
                className="form-control"
                value={briefingTime}
                onChange={(e) => setBriefingTime(e.target.value)}
              />
            </label>

            <label className="form-field">
              <span>TTS speaker ID (optional)</span>
              <input
                type="text"
                className="form-control"
                value={ttsSpeaker}
                onChange={(e) => setTtsSpeaker(e.target.value)}
                placeholder="Leave blank for default"
                maxLength={64}
              />
            </label>

            <label className="form-field span-2">
              <span>Briefing topics (comma-separated)</span>
              <input
                type="text"
                className="form-control"
                value={topicsCsv}
                onChange={(e) => setTopicsCsv(e.target.value)}
                placeholder="FMCG, wholesale supply, retail"
              />
            </label>

            <label className="form-field span-2">
              <span>Domain vocabulary (comma-separated)</span>
              <input
                type="text"
                className="form-control"
                value={vocabCsv}
                onChange={(e) => setVocabCsv(e.target.value)}
                placeholder="udhaar, khata, karigar, hallmark"
              />
            </label>

            <label className="form-field span-2">
              <span>Watch items (comma-separated)</span>
              <input
                type="text"
                className="form-control"
                value={watchCsv}
                onChange={(e) => setWatchCsv(e.target.value)}
                placeholder="Daily cash vs udhaar, supplier deliveries"
              />
            </label>
          </div>

          <div className="admin-form-footer">
            <button type="submit" className="briefing-button" disabled={isSavingForm}>
              {isSavingForm ? 'Saving...' : editingProfileId ? 'Save changes' : 'Create space'}
            </button>
            <button
              type="button"
              className="subtle-action-button"
              onClick={() => setShowManualForm(false)}
            >
              Cancel
            </button>
          </div>
        </form>
      )}

      {demoMode && (
        <div className="admin-card demo-reset-card">
          <div className="demo-reset-header">
            <div>
              <h3 className="admin-card-title">Demo data (dev mode)</h3>
              <p className="admin-card-sub">
                Wipes all spaces, tasks, khata, and family data and seeds clean demo spaces
                (Student, Jewellery Business, Sri Sai Kirana, Home Family).
              </p>
            </div>
            {!showDemoResetConfirm && (
              <button
                type="button"
                className="subtle-action-button danger-text"
                onClick={() => {
                  setAdminError(null)
                  setShowDemoResetConfirm(true)
                }}
                disabled={isResettingDemo}
              >
                <RotateCcw size={14} strokeWidth={2} />
                <span>Reset demo data</span>
              </button>
            )}
          </div>

          {showDemoResetConfirm && (
            <div className="demo-reset-confirm" role="alertdialog" aria-label="Confirm demo reset">
              <p className="demo-reset-confirm-text">
                Wipe all current spaces, tasks, khata entries, and family members and re-seed clean
                demo data? This cannot be undone.
              </p>
              <div className="demo-reset-confirm-actions">
                <button
                  type="button"
                  className="briefing-button compact-btn"
                  onClick={() => void handleConfirmDemoReset()}
                  disabled={isResettingDemo}
                >
                  {isResettingDemo ? (
                    <>
                      <Loader2 className="icon-spin" size={13} strokeWidth={2} />
                      <span>Resetting...</span>
                    </>
                  ) : (
                    <>
                      <RotateCcw size={13} strokeWidth={2} />
                      <span>Confirm reset</span>
                    </>
                  )}
                </button>
                <button
                  type="button"
                  className="subtle-action-button"
                  onClick={() => setShowDemoResetConfirm(false)}
                  disabled={isResettingDemo}
                >
                  Cancel
                </button>
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  )
}
