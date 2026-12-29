import { useState, type FormEvent } from 'react'
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  Check,
  GraduationCap,
  Home,
  Play,
  SlidersHorizontal,
  Store,
  Volume2,
  X,
} from 'lucide-react'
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
import { getLanguageOption, LANGUAGE_OPTIONS } from '../utils/languages'
import { RamblLogo } from './RamblLogo'
import { VoiceOrb, type VoiceOrbState } from './VoiceOrb'

interface OnboardingFlowProps {
  existingCount: number
  initialLanguage?: LanguageMix
  initialStep?: 1 | 2
  isPlayingAudio: boolean
  onPlayConfirmationAudio: (base64Audio: string, mimeType: string) => void
  onStopAudio: () => void
  onComplete: (profile: Profile) => void
  onOpenAdmin: () => void
  onBackToLanding?: () => void
}

const PROGRESS_STEPS: ReadonlyArray<{ num: 1 | 2 | 3 | 4; label: string }> = [
  { num: 1, label: 'Language' },
  { num: 2, label: 'Space' },
  { num: 3, label: 'Tell Rambl' },
  { num: 4, label: 'Confirm' },
]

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
    example: 'e.g. Sri Lakshmi Kirana, Ramesh owner, briefing at 08:30',
  },
  {
    kind: 'student',
    title: 'Student',
    description: 'Classes, project tasks, spoken reminders, and a daily AI news briefing.',
    promptTitle: 'Tell Rambl about your studies',
    example: 'e.g. Tanish B.Tech CSE student, AI models and lab deadlines',
  },
  {
    kind: 'family',
    title: 'Family',
    description: 'Shared errands, grocery list, recurring medicine reminders, and family invites.',
    promptTitle: 'Tell Rambl about your home space',
    example: 'e.g. Family space with Dad, Mom, Tanish for groceries and daily medicine',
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

export default function OnboardingFlow({
  existingCount,
  initialLanguage = 'te-en',
  initialStep = 1,
  isPlayingAudio,
  onPlayConfirmationAudio,
  onStopAudio,
  onComplete,
  onOpenAdmin,
  onBackToLanding,
}: OnboardingFlowProps) {
  const [step, setStep] = useState<1 | 2 | 3 | 4>(initialStep)
  const [selectedLang, setSelectedLang] = useState<LanguageMix>(initialLanguage)
  const [selectedKind, setSelectedKind] = useState<ProfileKind | null>(null)
  const [error, setError] = useState<string | null>(null)

  // Step 3 voice/text state
  const [noteText, setNoteText] = useState('')
  const [isProposing, setIsProposing] = useState(false)
  const [showManualForm, setShowManualForm] = useState(false)

  // Step 3 manual form fallback state
  const [manualName, setManualName] = useState('')
  const [manualOwner, setManualOwner] = useState('')
  const [manualBusinessName, setManualBusinessName] = useState('')
  const [manualBusinessType, setManualBusinessType] = useState('')
  const [manualScript, setManualScript] = useState<ScriptMode>('native')
  const [manualTopics, setManualTopics] = useState('')
  const [manualBriefingTime, setManualBriefingTime] = useState('')
  const [isSavingManual, setIsSavingManual] = useState(false)

  // Step 4 proposal state
  const [proposal, setProposal] = useState<ProfileSetupProposalResponse | null>(null)
  const [isConfirming, setIsConfirming] = useState(false)

  const selectedMeta = KIND_OPTIONS.find((item) => item.kind === selectedKind) ?? KIND_OPTIONS[0]
  const langOption = getLanguageOption(selectedLang)

  async function handleVoiceClip(clip: RecordedClip) {
    setError(null)
    setIsProposing(true)
    try {
      const result = await proposeProfileSetupVoice(clip.blob, clip.filename, clip.mimeType, null)
      setProposal(result)
      setStep(4)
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
    isStarting,
    isRecording,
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
    setIsProposing(true)
    try {
      const result = await proposeProfileSetupText(trimmed, null)
      setProposal(result)
      setNoteText('')
      setStep(4)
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
      business_type: selectedKind === 'business' ? manualBusinessType.trim().toLowerCase() : '',
      language_mix: selectedLang,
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

  // Respect user's Step 1 language choice unless voice explicitly extracted a different non-default
  const effectiveProposalLang: LanguageMix =
    proposal && proposal.proposed.language_mix !== 'te-en'
      ? proposal.proposed.language_mix
      : selectedLang

  async function handleConfirmProposal() {
    if (!proposal) return
    setError(null)
    setIsConfirming(true)
    onStopAudio()
    try {
      const needsKindOverride = Boolean(selectedKind && proposal.proposed.kind !== selectedKind)
      const needsLangOverride = proposal.proposed.language_mix !== effectiveProposalLang
      const override: ProfileCreateInput | undefined =
        needsKindOverride || needsLangOverride
          ? {
              id: proposal.proposed.id,
              name: proposal.proposed.name,
              kind: selectedKind ?? proposal.proposed.kind,
              owner_name: proposal.proposed.owner_name,
              business_name: proposal.proposed.business_name,
              business_type: proposal.proposed.business_type,
              language_mix: effectiveProposalLang,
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
  const orbState: VoiceOrbState = isProposing
    ? 'processing'
    : isRecording
      ? 'listening'
      : isPlayingAudio
        ? 'speaking'
        : 'idle'

  return (
    <div className="onboarding-shell">
      <header className="onboarding-header">
        <div className="brand-block">
          <div className="brand-row">
            <RamblLogo variant="navy" size={30} />
            <h1 className="brand-name">rambl</h1>
          </div>
          <p className="brand-tagline">Just rambl. We&apos;ll sort it.</p>
        </div>

        <div className="onboarding-header-right">
          {onBackToLanding && step === 1 && (
            <button
              type="button"
              className="subtle-action-button"
              onClick={onBackToLanding}
              disabled={isRecording || isProposing || isConfirming}
            >
              <ArrowLeft size={14} strokeWidth={2} />
              <span>Overview</span>
            </button>
          )}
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

      {/* Progress Steps Indicator */}
      <nav className="onboarding-stepper" aria-label="Setup progress">
        <ol className="stepper-list">
          {PROGRESS_STEPS.map((s) => {
            const isDone = s.num < step
            const isCurrent = s.num === step
            return (
              <li
                key={s.num}
                className={`stepper-item ${isDone ? 'is-done' : ''} ${isCurrent ? 'is-current' : ''}`}
                aria-current={isCurrent ? 'step' : undefined}
              >
                <span className="stepper-circle" aria-hidden="true">
                  {isDone ? <Check size={12} strokeWidth={2.8} /> : s.num}
                </span>
                <span className="stepper-label">{s.label}</span>
              </li>
            )
          })}
        </ol>
      </nav>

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

        {/* Step 1: Language Cards Grid */}
        {step === 1 && (
          <section className="onboarding-stage" aria-label="Choose your language">
            <div className="onboarding-copy">
              <span className="eyebrow-tag">Step 1 of 4 · Language</span>
              <h2 className="onboarding-heading">Pick your speaking mix</h2>
              <p className="onboarding-subcopy">
                Rambl listens in code-mix and replies in the language you choose below.
              </p>
            </div>

            <div className="lang-preview-banner" role="status" aria-live="polite">
              <span className="lang-preview-code">{langOption.code}</span>
              <p className="lang-preview-greeting">{langOption.greeting}</p>
            </div>

            <div className="lang-cards-grid" role="radiogroup" aria-label="Language mix">
              {LANGUAGE_OPTIONS.map((opt) => {
                const isSelected = selectedLang === opt.value
                return (
                  <button
                    key={opt.value}
                    type="button"
                    role="radio"
                    aria-checked={isSelected}
                    className={`lang-card ${isSelected ? 'is-selected' : ''}`}
                    onClick={() => setSelectedLang(opt.value)}
                  >
                    <span className="lang-card-check" aria-hidden="true">
                      {isSelected && <Check size={12} strokeWidth={3} />}
                    </span>
                    <span className="lang-card-native">{opt.nativeName}</span>
                    <span className="lang-card-en">{opt.englishName}</span>
                  </button>
                )
              })}
            </div>

            <div className="onboarding-step-footer">
              <button
                type="button"
                className="briefing-button"
                onClick={() => {
                  setError(null)
                  setStep(2)
                }}
              >
                <span>Continue with {langOption.englishName}</span>
                <ArrowRight size={15} strokeWidth={2.2} />
              </button>
            </div>
          </section>
        )}

        {/* Step 2: Selectable Space Cards */}
        {step === 2 && (
          <section className="onboarding-stage" aria-label="Choose space type">
            <div className="onboarding-nav-row">
              <button
                type="button"
                className="subtle-action-button"
                onClick={() => {
                  setError(null)
                  setStep(1)
                }}
              >
                <ArrowLeft size={14} strokeWidth={2} />
                <span>Language</span>
              </button>
              <span className="onboarding-chosen-tag">{langOption.nativeName} · {langOption.englishName}</span>
            </div>

            <div className="onboarding-copy">
              <span className="eyebrow-tag">Step 2 of 4 · Space</span>
              <h2 className="onboarding-heading">Who is Rambl for?</h2>
              <p className="onboarding-subcopy">
                Set up your dedicated space once. Rambl stays focused on it until you deliberately
                switch in Admin.
              </p>
            </div>

            <div className="onboarding-kind-grid">
              {KIND_OPTIONS.map((option) => {
                const isSelected = selectedKind === option.kind
                return (
                  <button
                    key={option.kind}
                    type="button"
                    className={`onboarding-kind-card ${isSelected ? 'is-selected' : ''}`}
                    onClick={() => {
                      setSelectedKind(option.kind)
                      setError(null)
                      setShowManualForm(false)
                      setStep(3)
                    }}
                  >
                    <div className="onboarding-kind-top">
                      <span className="onboarding-kind-icon">
                        <KindIcon kind={option.kind} />
                      </span>
                      <span className="lang-card-check" aria-hidden="true">
                        {isSelected && <Check size={12} strokeWidth={3} />}
                      </span>
                    </div>
                    <div className="onboarding-kind-text">
                      <span className="onboarding-kind-title">{option.title}</span>
                      <span className="onboarding-kind-desc">{option.description}</span>
                    </div>
                    <span className="onboarding-kind-cta">
                      <span>Choose {option.title}</span>
                      <ArrowRight size={14} strokeWidth={2} />
                    </span>
                  </button>
                )
              })}
            </div>
          </section>
        )}

        {/* Step 3: Tell Rambl (Voice Orb + Text + Manual Fallback) */}
        {step === 3 && (
          <section className="onboarding-stage" aria-label="Tell Rambl about your space">
            <div className="onboarding-nav-row">
              <button
                type="button"
                className="subtle-action-button"
                onClick={() => {
                  onStopAudio()
                  setShowManualForm(false)
                  setError(null)
                  setStep(2)
                }}
                disabled={isRecording || isProposing}
              >
                <ArrowLeft size={14} strokeWidth={2} />
                <span>Back</span>
              </button>
              <span className="onboarding-chosen-tag">
                {selectedMeta.title} · {langOption.englishName}
              </span>
            </div>

            <div className="onboarding-copy">
              <span className="eyebrow-tag">Step 3 of 4 · Voice setup</span>
              <h2 className="onboarding-heading">{selectedMeta.promptTitle}</h2>
              <p className="onboarding-subcopy">
                Speak naturally — mention your name, business or focus, and morning briefing topics.
              </p>
            </div>

            {!showManualForm ? (
              <div className="onboarding-capture-card">
                <div className="onboarding-record-center">
                  <VoiceOrb
                    state={orbState}
                    size="lg"
                    disabled={isProposing || isStarting}
                    onClick={
                      isRecording
                        ? stopRecording
                        : () => {
                            onStopAudio()
                            setError(null)
                            clearRecorderError()
                            void startRecording()
                          }
                    }
                    showProcessingStages
                    stageLabels={['Listening', 'Sorting', 'Preparing']}
                    ariaLabel={
                      isRecording
                        ? 'Stop recording setup'
                        : isStarting
                          ? 'Starting microphone'
                          : isProposing
                            ? 'Preparing space proposal'
                            : 'Start voice setup recording'
                    }
                  />

                  <div className="record-meta">
                    <div className="record-status-line">
                      {isRecording && <span className="rec-tag">REC</span>}
                      <span className="record-status-text">
                        {isRecording
                          ? 'Listening — tap orb again to review'
                          : isStarting
                            ? 'Starting microphone...'
                            : isProposing
                              ? 'Sorting your space details...'
                              : 'Tap the orb to introduce your space'}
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
                      value={selectedLang}
                      onChange={(e) => setSelectedLang(e.target.value as LanguageMix)}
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

        {/* Step 4: Confirm Proposal */}
        {step === 4 && proposal && (
          <section className="onboarding-stage" aria-label="Confirm space setup">
            <div className="onboarding-nav-row">
              <button
                type="button"
                className="subtle-action-button"
                onClick={() => {
                  onStopAudio()
                  setStep(3)
                }}
                disabled={isConfirming}
              >
                <ArrowLeft size={14} strokeWidth={2} />
                <span>Try again</span>
              </button>
              <span className="onboarding-chosen-tag">Review before saving</span>
            </div>

            <div className="onboarding-copy">
              <span className="eyebrow-tag">Step 4 of 4 · Confirm</span>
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
                    {getLanguageOption(effectiveProposalLang).label} ({proposal.proposed.script})
                  </dd>
                </div>
                <div>
                  <dt>Briefing topics</dt>
                  <dd>{proposal.proposed.briefing_topics.join(', ') || '—'}</dd>
                </div>
                <div>
                  <dt>Briefing time</dt>
                  <dd>
                    {proposal.proposed.briefing_time
                      ? `${proposal.proposed.briefing_time} IST`
                      : '—'}
                  </dd>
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
                    setStep(3)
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
