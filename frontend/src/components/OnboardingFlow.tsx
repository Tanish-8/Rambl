import { useState, type FormEvent } from 'react'
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  Check,
  GraduationCap,
  Home,
  Loader2,
  Mic,
  Play,
  SlidersHorizontal,
  Square,
  Store,
  Volume2,
  X,
} from 'lucide-react'
import { motion } from 'motion/react'
import {
  ApiRequestError,
  confirmProfileSetup,
  createProfile,
  proposeProfileSetupText,
  proposeProfileSetupVoice,
} from '../api'
import { MAX_RECORDING_SECONDS, type RecordedClip, useAudioRecorder } from '../hooks/useAudioRecorder'
import type {
  LanguageMix,
  Profile,
  ProfileCreateInput,
  ProfileKind,
  ProfileSetupProposalResponse,
  ScriptMode,
} from '../types'
import { LANGUAGE_OPTIONS } from '../utils/languages'

interface OnboardingFlowProps {
  existingCount: number
  isPlayingAudio: boolean
  onPlayConfirmationAudio: (base64Audio: string, mimeType: string) => void
  onStopAudio: () => void
  onComplete: (profile: Profile) => void
  onOpenAdmin: () => void
}

const KIND_OPTIONS: ReadonlyArray<{
  kind: ProfileKind
  title: string
  description: string
  promptTitle: string
  example: string
}> = [
  {
    kind: 'business',
    title: 'Business',
    description: 'Daily tasks, voice khata for sales & udhaar, and morning market updates.',
    promptTitle: 'Tell Rambl about your business',
    example:
      'e.g. Sri Lakshmi Kirana, Ramesh owner, Telugu-English mix, briefing at 08:30',
  },
  {
    kind: 'student',
    title: 'Student',
    description: 'Classes, project tasks, spoken reminders, and a daily AI news briefing.',
    promptTitle: 'Tell Rambl about your studies',
    example: 'e.g. Tanish B.Tech CSE student, Telugu-English mix, AI models and labs',
  },
  {
    kind: 'family',
    title: 'Family',
    description: 'Household errands, bill reminders, and a calm daily task briefing.',
    promptTitle: 'Tell Rambl about your home space',
    example: 'e.g. Family space for monthly bills, groceries, and errands in Telugu-English',
  },
]

function KindIcon({ kind }: { kind: ProfileKind }) {
  if (kind === 'business') return <Store size={22} strokeWidth={1.9} />
  if (kind === 'student') return <GraduationCap size={22} strokeWidth={1.9} />
  return <Home size={22} strokeWidth={1.9} />
}

function formatTimer(ms: number): string {
  const totalSeconds = Math.floor(ms / 1000)
  const mins = Math.floor(totalSeconds / 60)
  const secs = totalSeconds % 60
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`
}

function parseCsv(raw: string): string[] {
  return raw
    .split(',')
    .map((item) => item.trim())
    .filter(Boolean)
}

export function OnboardingFlow({
  existingCount,
  isPlayingAudio,
  onPlayConfirmationAudio,
  onStopAudio,
  onComplete,
  onOpenAdmin,
}: OnboardingFlowProps) {
  const [step, setStep] = useState<1 | 2 | 3>(1)
  const [selectedKind, setSelectedKind] = useState<ProfileKind | null>(null)
  const [error, setError] = useState<string | null>(null)

  // Step 2 voice/text state
  const [noteText, setNoteText] = useState('')
  const [isProposing, setIsProposing] = useState(false)
  const [showManualForm, setShowManualForm] = useState(false)

  // Step 2 manual form fallback state
  const [manualName, setManualName] = useState('')
  const [manualOwner, setManualOwner] = useState('')
  const [manualBusinessName, setManualBusinessName] = useState('')
  const [manualBusinessType, setManualBusinessType] = useState('')
  const [manualLang, setManualLang] = useState<LanguageMix>('te-en')
  const [manualScript, setManualScript] = useState<ScriptMode>('native')
  const [manualTopics, setManualTopics] = useState('')
  const [manualBriefingTime, setManualBriefingTime] = useState('')
  const [isSavingManual, setIsSavingManual] = useState(false)

  // Step 3 proposal state
  const [proposal, setProposal] = useState<ProfileSetupProposalResponse | null>(null)
  const [isConfirming, setIsConfirming] = useState(false)

  const selectedMeta = KIND_OPTIONS.find((item) => item.kind === selectedKind) ?? KIND_OPTIONS[0]

  async function handleVoiceClip(clip: RecordedClip) {
    setError(null)
    setIsProposing(true)
    try {
      const result = await proposeProfileSetupVoice(clip.blob, clip.filename, clip.mimeType, null)
      setProposal(result)
      setStep(3)
      if (result.confirmation_audio_base64) {
        onPlayConfirmationAudio(result.confirmation_audio_base64, result.audio_mime_type)
      }
    } catch (err) {
      setError(
        err instanceof ApiRequestError
          ? err.message
          : 'Could not extract your space setup from that recording. Please try again.',
      )
    } finally {
      setIsProposing(false)
    }
  }

  const {
    isRecording,
    isSupported,
    elapsedMs,
    recorderError,
    startRecording,
    stopRecording,
    clearRecorderError,
  } = useAudioRecorder((clip) => {
    void handleVoiceClip(clip)
  })

  async function handleTextSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const trimmed = noteText.trim()
    if (!trimmed || isProposing || isRecording) return
    setError(null)
    clearRecorderError()
    setIsProposing(true)
    try {
      const result = await proposeProfileSetupText(trimmed, null)
      setProposal(result)
      setStep(3)
      if (result.confirmation_audio_base64) {
        onPlayConfirmationAudio(result.confirmation_audio_base64, result.audio_mime_type)
      }
    } catch (err) {
      setError(
        err instanceof ApiRequestError
          ? err.message
          : 'Could not prepare your space proposal right now.',
      )
    } finally {
      setIsProposing(false)
    }
  }

  async function handleManualSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!manualName.trim() || !selectedKind) return
    setError(null)
    setIsSavingManual(true)
    const payload: ProfileCreateInput = {
      name: manualName.trim(),
      kind: selectedKind,
      owner_name: manualOwner.trim(),
      business_name: selectedKind === 'business' ? manualBusinessName.trim() : '',
      business_type:
        selectedKind === 'business' ? manualBusinessType.trim().toLowerCase() : '',
      language_mix: manualLang,
      script: manualScript,
      briefing_topics: parseCsv(manualTopics),
      briefing_time: manualBriefingTime.trim() || null,
    }
    try {
      const created = await createProfile(payload)
      onComplete(created)
    } catch (err) {
      setError(
        err instanceof ApiRequestError ? err.message : 'Could not create your space right now.',
      )
    } finally {
      setIsSavingManual(false)
    }
  }

  async function handleConfirmProposal() {
    if (!proposal) return
    setError(null)
    setIsConfirming(true)
    onStopAudio()
    try {
      const override: ProfileCreateInput | undefined =
        selectedKind && proposal.proposed.kind !== selectedKind
          ? {
              id: proposal.proposed.id,
              name: proposal.proposed.name,
              kind: selectedKind,
              owner_name: proposal.proposed.owner_name,
              business_name: proposal.proposed.business_name,
              business_type: proposal.proposed.business_type,
              language_mix: proposal.proposed.language_mix,
              script: proposal.proposed.script,
              tts_speaker: proposal.proposed.tts_speaker,
              briefing_topics: proposal.proposed.briefing_topics,
              vocabulary: proposal.proposed.vocabulary,
              watch_items: proposal.proposed.watch_items,
              briefing_time: proposal.proposed.briefing_time,
            }
          : undefined
      const confirmed = await confirmProfileSetup(proposal.proposal_id, override)
      onComplete(confirmed.profile)
    } catch (err) {
      setError(
        err instanceof ApiRequestError
          ? err.message
          : 'Could not save your space. Please try again.',
      )
    } finally {
      setIsConfirming(false)
    }
  }

  const visibleError = error ?? recorderError
  const progressPct = Math.min(100, (elapsedMs / (MAX_RECORDING_SECONDS * 1000)) * 100)

  return (
    <div className="onboarding-shell">
      <header className="onboarding-header">
        <div className="brand-block">
          <div className="brand-row">
            <span className="brand-mark" aria-hidden="true">
              <span />
              <span />
              <span />
              <span />
            </span>
            <h1 className="brand-name">Rambl</h1>
          </div>
          <p className="brand-tagline">Just rambl. We&apos;ll sort it.</p>
        </div>

        <div className="onboarding-header-right">
          <span className="onboarding-step-label">Step {step} of 3</span>
          {existingCount > 0 && (
            <button
              type="button"
              className="subtle-action-button"
              onClick={() => {
                onStopAudio()
                onOpenAdmin()
              }}
              disabled={isRecording || isProposing || isConfirming}
            >
              <SlidersHorizontal size={14} strokeWidth={2} />
              <span>Admin</span>
            </button>
          )}
        </div>
      </header>

      <main className="onboarding-main">
        {visibleError && (
          <div className="error-banner" role="alert">
            <AlertCircle size={17} strokeWidth={2} className="error-icon" />
            <p className="error-text">{visibleError}</p>
            <button
              type="button"
              className="banner-dismiss"
              onClick={() => {
                setError(null)
                clearRecorderError()
              }}
              aria-label="Dismiss error"
            >
              <X size={15} strokeWidth={2} />
            </button>
          </div>
        )}

        {step === 1 && (
          <section className="onboarding-stage" aria-label="Choose space type">
            <div className="onboarding-copy">
              <h2 className="onboarding-heading">Who is Rambl for?</h2>
              <p className="onboarding-subcopy">
                Set up your dedicated space once. Rambl stays focused on it until you deliberately
                switch in Admin.
              </p>
            </div>

            <div className="onboarding-kind-grid">
              {KIND_OPTIONS.map((option) => (
                <button
                  key={option.kind}
                  type="button"
                  className={`onboarding-kind-card ${selectedKind === option.kind ? 'is-selected' : ''}`}
                  onClick={() => {
                    setSelectedKind(option.kind)
                    setError(null)
                    setShowManualForm(false)
                    setStep(2)
                  }}
                >
                  <span className="onboarding-kind-icon">
                    <KindIcon kind={option.kind} />
                  </span>
                  <div className="onboarding-kind-text">
                    <span className="onboarding-kind-title">{option.title}</span>
                    <span className="onboarding-kind-desc">{option.description}</span>
                  </div>
                  <span className="onboarding-kind-cta">
                    <span>Choose</span>
                    <ArrowRight size={14} strokeWidth={2} />
                  </span>
                </button>
              ))}
            </div>
          </section>
        )}

        {step === 2 && (
          <section className="onboarding-stage" aria-label="Tell Rambl about your space">
            <div className="onboarding-nav-row">
              <button
                type="button"
                className="subtle-action-button"
                onClick={() => {
                  onStopAudio()
                  setShowManualForm(false)
                  setError(null)
                  setStep(1)
                }}
                disabled={isRecording || isProposing}
              >
                <ArrowLeft size={14} strokeWidth={2} />
                <span>Back</span>
              </button>
              <span className="onboarding-chosen-tag">{selectedMeta.title} space</span>
            </div>

            <div className="onboarding-copy">
              <h2 className="onboarding-heading">{selectedMeta.promptTitle}</h2>
              <p className="onboarding-subcopy">
                Speak naturally — mention your name, business or focus, preferred language, and
                briefing topics.
              </p>
            </div>

            {!showManualForm ? (
              <div className="onboarding-capture-card">
                <div className="onboarding-record-center">
                  <div className="record-stage">
                    {isRecording && (
                      <motion.span
                        className="record-pulse-ring"
                        aria-hidden="true"
                        initial={{ scale: 0.96, opacity: 0.45 }}
                        animate={{ scale: 1.24, opacity: 0 }}
                        transition={{ duration: 1.5, repeat: Infinity, ease: 'easeOut' }}
                      />
                    )}
                    <motion.button
                      type="button"
                      className={`record-button ${isRecording ? 'is-recording' : ''} ${isProposing ? 'is-processing' : ''}`}
                      onClick={isRecording ? stopRecording : () => void startRecording()}
                      disabled={isProposing || (!isRecording && !isSupported)}
                      whileHover={!isProposing ? { scale: 1.03 } : undefined}
                      whileTap={!isProposing ? { scale: 0.96 } : undefined}
                      transition={{ type: 'spring', stiffness: 420, damping: 28 }}
                      aria-label={
                        isRecording
                          ? 'Stop recording setup'
                          : isProposing
                            ? 'Preparing proposal'
                            : 'Start voice setup recording'
                      }
                    >
                      {isProposing ? (
                        <Loader2 className="icon-spin" size={28} strokeWidth={2} />
                      ) : isRecording ? (
                        <Square size={22} fill="currentColor" strokeWidth={2} />
                      ) : (
                        <Mic size={28} strokeWidth={1.9} />
                      )}
                    </motion.button>
                  </div>

                  <div className="record-meta">
                    <div className="record-status-line">
                      {isRecording && <span className="rec-tag">REC</span>}
                      <span className="record-status-text">
                        {isRecording
                          ? 'Listening — tap again to review proposal'
                          : isProposing
                            ? 'Understanding your setup...'
                            : 'Tap to introduce your space'}
                      </span>
                    </div>

                    <div className="timer-row" aria-live="polite">
                      <span className={`timer-digits ${isRecording ? 'active' : ''}`}>
                        {formatTimer(elapsedMs)}
                      </span>
                      <span className="timer-cap">
                        / 00:{String(MAX_RECORDING_SECONDS).padStart(2, '0')}
                      </span>
                      <div className="timer-track" aria-hidden="true">
                        <div className="timer-fill" style={{ width: `${progressPct}%` }} />
                      </div>
                    </div>
                  </div>
                </div>

                <form className="text-fallback-form" onSubmit={handleTextSubmit}>
                  <label htmlFor="onboarding-text-input" className="sr-only">
                    Describe your space in text
                  </label>
                  <input
                    id="onboarding-text-input"
                    type="text"
                    className="text-fallback-input"
                    value={noteText}
                    onChange={(e) => setNoteText(e.target.value)}
                    placeholder={selectedMeta.example}
                    maxLength={2000}
                    disabled={isProposing || isRecording}
                  />
                  <button
                    type="submit"
                    className="text-submit-button"
                    disabled={!noteText.trim() || isProposing || isRecording}
                  >
                    <span>Continue</span>
                    <ArrowRight size={15} strokeWidth={2} />
                  </button>
                </form>

                <div className="onboarding-fallback-row">
                  <button
                    type="button"
                    className="inline-text-link"
                    onClick={() => setShowManualForm(true)}
                    disabled={isRecording || isProposing}
                  >
                    Prefer filling in fields manually? Open setup form
                  </button>
                </div>
              </div>
            ) : (
              <form className="admin-card admin-form" onSubmit={handleManualSubmit}>
                <div className="admin-card-header">
                  <h3 className="admin-card-title">Manual space setup</h3>
                  <button
                    type="button"
                    className="inline-text-link"
                    onClick={() => setShowManualForm(false)}
                  >
                    Back to voice setup
                  </button>
                </div>

                <div className="admin-form-grid">
                  <label className="form-field">
                    <span>Space name *</span>
                    <input
                      type="text"
                      className="form-control"
                      value={manualName}
                      onChange={(e) => setManualName(e.target.value)}
                      placeholder={
                        selectedKind === 'business'
                          ? 'Sri Lakshmi Kirana'
                          : selectedKind === 'student'
                            ? 'B.Tech CSE'
                            : 'Home'
                      }
                      required
                      maxLength={80}
                    />
                  </label>

                  <label className="form-field">
                    <span>Your name</span>
                    <input
                      type="text"
                      className="form-control"
                      value={manualOwner}
                      onChange={(e) => setManualOwner(e.target.value)}
                      maxLength={80}
                    />
                  </label>

                  {selectedKind === 'business' && (
                    <>
                      <label className="form-field">
                        <span>Business name</span>
                        <input
                          type="text"
                          className="form-control"
                          value={manualBusinessName}
                          onChange={(e) => setManualBusinessName(e.target.value)}
                          maxLength={80}
                        />
                      </label>

                      <label className="form-field">
                        <span>Business type slug</span>
                        <input
                          type="text"
                          className="form-control"
                          value={manualBusinessType}
                          onChange={(e) => setManualBusinessType(e.target.value)}
                          placeholder="jewellery, kirana, egg-wholesale, pharmacy"
                          maxLength={40}
                        />
                      </label>
                    </>
                  )}

                  <label className="form-field">
                    <span>Language mix</span>
                    <select
                      className="form-control"
                      value={manualLang}
                      onChange={(e) => setManualLang(e.target.value as LanguageMix)}
                    >
                      {LANGUAGE_OPTIONS.map((opt) => (
                        <option key={opt.value} value={opt.value}>
                          {opt.label}
                        </option>
                      ))}
                    </select>
                  </label>

                  <label className="form-field">
                    <span>Script</span>
                    <select
                      className="form-control"
                      value={manualScript}
                      onChange={(e) => setManualScript(e.target.value as ScriptMode)}
                    >
                      <option value="native">Native script</option>
                      <option value="roman">Roman (Latin)</option>
                    </select>
                  </label>

                  <label className="form-field">
                    <span>Briefing time (IST, optional)</span>
                    <input
                      type="time"
                      className="form-control"
                      value={manualBriefingTime}
                      onChange={(e) => setManualBriefingTime(e.target.value)}
                    />
                  </label>

                  <label className="form-field span-2">
                    <span>Briefing topics (comma-separated, optional)</span>
                    <input
                      type="text"
                      className="form-control"
                      value={manualTopics}
                      onChange={(e) => setManualTopics(e.target.value)}
                      placeholder="Leave blank to use starter defaults"
                    />
                  </label>
                </div>

                <div className="admin-form-footer">
                  <button type="submit" className="briefing-button" disabled={isSavingManual}>
                    {isSavingManual ? 'Creating space...' : 'Create & enter Rambl'}
                  </button>
                </div>
              </form>
            )}
          </section>
        )}

        {step === 3 && proposal && (
          <section className="onboarding-stage" aria-label="Confirm space setup">
            <div className="onboarding-nav-row">
              <button
                type="button"
                className="subtle-action-button"
                onClick={() => {
                  onStopAudio()
                  setStep(2)
                }}
                disabled={isConfirming}
              >
                <ArrowLeft size={14} strokeWidth={2} />
                <span>Try again</span>
              </button>
              <span className="onboarding-chosen-tag">Review before saving</span>
            </div>

            <div className="onboarding-copy">
              <h2 className="onboarding-heading">Confirm your Rambl space</h2>
              <p className="onboarding-subcopy">
                Nothing is saved yet. Check the details Rambl heard and confirm to open your
                dashboard.
              </p>
            </div>

            <div className="proposal-box onboarding-proposal-box">
              <div className="proposal-header">
                <div>
                  <h3 className="proposal-title">{proposal.proposed.name}</h3>
                  <p className="proposal-transcript">Heard: &ldquo;{proposal.transcript}&rdquo;</p>
                </div>

                {proposal.confirmation_audio_base64 && (
                  <button
                    type="button"
                    className="replay-chip"
                    onClick={() => {
                      if (isPlayingAudio) {
                        onStopAudio()
                      } else if (proposal.confirmation_audio_base64) {
                        onPlayConfirmationAudio(
                          proposal.confirmation_audio_base64,
                          proposal.audio_mime_type,
                        )
                      }
                    }}
                  >
                    {isPlayingAudio ? (
                      <>
                        <Volume2 size={13} strokeWidth={2} />
                        <span>Stop reply</span>
                      </>
                    ) : (
                      <>
                        <Play size={12} strokeWidth={2.2} />
                        <span>Replay reply</span>
                      </>
                    )}
                  </button>
                )}
              </div>

              <dl className="proposal-grid">
                <div>
                  <dt>Kind</dt>
                  <dd>{selectedKind ?? proposal.proposed.kind}</dd>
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
                  <dt>Briefing time</dt>
                  <dd>{proposal.proposed.briefing_time ? `${proposal.proposed.briefing_time} IST` : '—'}</dd>
                </div>
                {proposal.proposed.proposed_members &&
                  proposal.proposed.proposed_members.length > 0 && (
                    <div>
                      <dt>Family members</dt>
                      <dd>
                        {proposal.proposed.proposed_members
                          .map((m) => `${m.name} (${m.role})`)
                          .join(', ')}
                      </dd>
                    </div>
                  )}
              </dl>

              <p className="proposal-confirm-caption">{proposal.confirmation_text}</p>

              <div className="onboarding-confirm-actions">
                <button
                  type="button"
                  className="briefing-button"
                  onClick={() => void handleConfirmProposal()}
                  disabled={isConfirming}
                >
                  <Check size={15} strokeWidth={2.2} />
                  <span>{isConfirming ? 'Opening dashboard...' : 'Confirm & enter Rambl'}</span>
                </button>
                <button
                  type="button"
                  className="subtle-action-button"
                  onClick={() => {
                    onStopAudio()
                    setStep(2)
                  }}
                  disabled={isConfirming}
                >
                  Record again
                </button>
              </div>
            </div>
          </section>
        )}
      </main>
    </div>
  )
}
