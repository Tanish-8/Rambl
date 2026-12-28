import { useCallback, useEffect, useRef, useState } from 'react'
import {
  AlertCircle,
  Bell,
  BellRing,
  Clock,
  Globe,
  Loader2,
  RefreshCw,
  SlidersHorizontal,
  Square,
  Volume2,
  X,
} from 'lucide-react'
import { MotionConfig, motion } from 'motion/react'
import {
  ApiRequestError,
  base64ToAudioUrl,
  createLedgerEntry,
  deleteLedgerEntry,
  deleteTask,
  draftDuesReminder,
  fetchBriefing,
  fetchDigest,
  fetchLedger,
  fetchProfiles,
  fetchTasks,
  submitTextTasks,
  toggleTaskDone,
  updateTaskReminder,
  uploadVoiceTasks,
} from './api'
import { AdminPanel } from './components/AdminPanel'
import { BriefingPanel } from './components/BriefingPanel'
import { CaptureDock } from './components/CaptureDock'
import { KhataPanel } from './components/KhataPanel'
import { OnboardingFlow } from './components/OnboardingFlow'
import { TaskBoard } from './components/TaskBoard'
import { type RecordedClip, useAudioRecorder } from './hooks/useAudioRecorder'
import { useReminderNotifications } from './hooks/useReminderNotifications'
import type {
  BriefingResponse,
  DocumentConfirmResponse,
  DuesReminderDraftResponse,
  LanguageMix,
  LedgerEntry,
  LedgerKind,
  LedgerSummary,
  Profile,
  ProfileKind,
  Task,
  VoiceTasksResponse,
} from './types'

const ACTIVE_PROFILE_STORAGE = 'rambl.activeProfileId'

const EMPTY_LEDGER_SUMMARY: LedgerSummary = {
  today_sales_inr: 0,
  yesterday_sales_inr: 0,
  today_expenses_inr: 0,
  total_udhaar_outstanding_inr: 0,
  udhaar_by_party: [],
}

const KIND_LABELS: Record<ProfileKind, string> = {
  business: 'Business',
  student: 'Student',
  family: 'Family',
}

const LANGUAGE_LABELS: Record<LanguageMix, string> = {
  'te-en': 'Telugu + English',
  'hi-en': 'Hinglish',
  hi: 'Hindi',
  en: 'English',
  'ta-en': 'Tamil + English',
  'kn-en': 'Kannada + English',
  'mr-en': 'Marathi + English',
  'bn-en': 'Bengali + English',
}

interface LastCaptureState {
  transcript: string
  languageCode: string | null
  confirmationText: string
  audioBase64: string | null
  audioMimeType: string
  fallbackUsed: boolean
  ttsWarning: string | null
  intentLabel: string | null
  source: 'voice' | 'text'
}

interface DigestBannerState {
  text: string
  audioBase64: string | null
  audioMimeType: string
  cached: boolean
}

function readStoredActiveProfileId(): string | null {
  try {
    const saved = window.localStorage.getItem(ACTIVE_PROFILE_STORAGE)
    if (saved && saved.trim()) {
      return saved.trim()
    }
  } catch {
    // Ignore storage read issues.
  }
  return null
}

function writeStoredActiveProfileId(profileId: string | null): void {
  try {
    if (profileId) {
      window.localStorage.setItem(ACTIVE_PROFILE_STORAGE, profileId)
    } else {
      window.localStorage.removeItem(ACTIVE_PROFILE_STORAGE)
    }
  } catch {
    // Ignore storage write issues.
  }
}

export default function App() {
  const [bootState, setBootState] = useState<'loading' | 'ready' | 'error'>('loading')
  const [bootError, setBootError] = useState<string | null>(null)
  const [bootAttempt, setBootAttempt] = useState(0)

  const [profiles, setProfiles] = useState<Profile[]>([])
  const [activeProfileId, setActiveProfileId] = useState<string | null>(null)
  const [showAdmin, setShowAdmin] = useState(false)

  const [tasks, setTasks] = useState<Task[]>([])
  const [isLoadingTasks, setIsLoadingTasks] = useState(false)

  const [ledgerEntries, setLedgerEntries] = useState<LedgerEntry[]>([])
  const [ledgerSummary, setLedgerSummary] = useState<LedgerSummary>(EMPTY_LEDGER_SUMMARY)
  const [isLoadingLedger, setIsLoadingLedger] = useState(false)

  const [isProcessing, setIsProcessing] = useState(false)
  const [isDigestLoading, setIsDigestLoading] = useState(false)
  const [isBriefingLoading, setIsBriefingLoading] = useState(false)
  const [briefingError, setBriefingError] = useState<string | null>(null)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)
  const [pendingTaskIds, setPendingTaskIds] = useState<Set<number>>(new Set())

  const [lastCapture, setLastCapture] = useState<LastCaptureState | null>(null)
  const [digestBanner, setDigestBanner] = useState<DigestBannerState | null>(null)
  const [briefingData, setBriefingData] = useState<BriefingResponse | null>(null)

  const [activeAudioKind, setActiveAudioKind] = useState<
    'confirmation' | 'digest' | 'briefing' | null
  >(null)
  const [segmentIndex, setSegmentIndex] = useState(0)
  const [segmentTotal, setSegmentTotal] = useState(0)
  const [autoplayBlocked, setAutoplayBlocked] = useState(false)

  const audioRef = useRef<HTMLAudioElement | null>(null)
  const audioUrlRef = useRef<string | null>(null)
  const playbackRunIdRef = useRef(0)

  const { permission: notificationPermission, enableReminders } =
    useReminderNotifications(tasks)

  const activeProfile =
    activeProfileId !== null
      ? (profiles.find((p) => p.id === activeProfileId) ?? null)
      : null

  const stopAudio = useCallback(() => {
    playbackRunIdRef.current += 1
    if (audioRef.current) {
      audioRef.current.pause()
      audioRef.current.onended = null
      audioRef.current.onerror = null
      audioRef.current = null
    }
    if (audioUrlRef.current) {
      URL.revokeObjectURL(audioUrlRef.current)
      audioUrlRef.current = null
    }
    setActiveAudioKind(null)
    setSegmentIndex(0)
    setSegmentTotal(0)
  }, [])

  const playAudioSegments = useCallback(
    async (
      segments: string[],
      mimeType: string,
      kind: 'confirmation' | 'digest' | 'briefing',
    ) => {
      stopAudio()
      if (segments.length === 0) return

      const runId = playbackRunIdRef.current
      setAutoplayBlocked(false)
      setActiveAudioKind(kind)
      setSegmentTotal(segments.length)

      const playAt = async (index: number) => {
        if (playbackRunIdRef.current !== runId) return
        if (index >= segments.length) {
          stopAudio()
          return
        }

        if (audioUrlRef.current) {
          URL.revokeObjectURL(audioUrlRef.current)
          audioUrlRef.current = null
        }

        setSegmentIndex(index)
        try {
          const url = base64ToAudioUrl(segments[index], mimeType)
          audioUrlRef.current = url
          const audio = new Audio(url)
          audioRef.current = audio

          audio.onended = () => {
            void playAt(index + 1)
          }
          audio.onerror = () => {
            stopAudio()
            setErrorMessage('Could not play audio in this browser.')
          }

          await audio.play()
        } catch (err) {
          stopAudio()
          if (err instanceof DOMException && err.name === 'NotAllowedError') {
            setAutoplayBlocked(true)
          } else {
            setErrorMessage('Audio playback was interrupted.')
          }
        }
      }

      await playAt(0)
    },
    [stopAudio],
  )

  const playBase64Audio = useCallback(
    async (
      base64Audio: string,
      mimeType: string,
      kind: 'confirmation' | 'digest' | 'briefing',
    ) => {
      await playAudioSegments([base64Audio], mimeType, kind)
    },
    [playAudioSegments],
  )

  const refreshLedger = useCallback(async (profileId: string) => {
    setIsLoadingLedger(true)
    try {
      const data = await fetchLedger(profileId)
      setLedgerEntries(data.entries)
      setLedgerSummary(data.summary)
    } catch {
      setLedgerEntries([])
      setLedgerSummary(EMPTY_LEDGER_SUMMARY)
    } finally {
      setIsLoadingLedger(false)
    }
  }, [])

  // Boot: resolve locked active profile against live /api/profiles without silent fallback
  useEffect(() => {
    let cancelled = false

    async function boot() {
      try {
        const loaded = await fetchProfiles()
        if (cancelled) return
        setProfiles(loaded)

        const storedId = readStoredActiveProfileId()
        if (storedId && loaded.some((p) => p.id === storedId)) {
          setActiveProfileId(storedId)
          setIsLoadingTasks(true)
        } else {
          if (storedId) {
            writeStoredActiveProfileId(null)
          }
          setActiveProfileId(null)
        }
        setBootError(null)
        setBootState('ready')
      } catch (err) {
        if (cancelled) return
        const msg =
          err instanceof ApiRequestError
            ? err.message
            : 'Could not reach the Rambl server on port 8010. Start the backend and try again.'
        setBootError(msg)
        setBootState('error')
      }
    }

    void boot()
    return () => {
      cancelled = true
    }
  }, [bootAttempt])

  // Load locked space tasks (and khata for business spaces)
  const activeProfileKind = activeProfile?.kind ?? null
  useEffect(() => {
    if (!activeProfileId || !activeProfileKind) {
      return
    }
    let cancelled = false
    const isBusiness = activeProfileKind === 'business'
    const currentId = activeProfileId

    async function loadSpaceData() {
      try {
        const loadedTasks = await fetchTasks(currentId)
        if (!cancelled) {
          setTasks(loadedTasks)
        }
      } catch (err) {
        if (!cancelled) {
          const msg =
            err instanceof ApiRequestError
              ? err.message
              : 'Could not load tasks from the Rambl server.'
          setErrorMessage(msg)
        }
      } finally {
        if (!cancelled) {
          setIsLoadingTasks(false)
        }
      }

      if (isBusiness && !cancelled) {
        await refreshLedger(currentId)
      } else if (!cancelled) {
        setLedgerEntries([])
        setLedgerSummary(EMPTY_LEDGER_SUMMARY)
      }
    }

    void loadSpaceData()
    return () => {
      cancelled = true
      stopAudio()
    }
  }, [activeProfileId, activeProfileKind, refreshLedger, stopAudio])

  const lockToProfile = useCallback(
    (nextProfileId: string) => {
      stopAudio()
      setErrorMessage(null)
      setDigestBanner(null)
      setBriefingData(null)
      setBriefingError(null)
      setLastCapture(null)
      setTasks([])
      setLedgerEntries([])
      setLedgerSummary(EMPTY_LEDGER_SUMMARY)
      setIsLoadingTasks(true)
      writeStoredActiveProfileId(nextProfileId)
      setActiveProfileId(nextProfileId)
      setShowAdmin(false)
    },
    [stopAudio],
  )

  const handleOnboardingComplete = useCallback(
    (createdProfile: Profile) => {
      setProfiles((prev) => {
        const filtered = prev.filter((p) => p.id !== createdProfile.id)
        return [...filtered, createdProfile]
      })
      lockToProfile(createdProfile.id)
    },
    [lockToProfile],
  )

  const handleActiveProfileDeleted = useCallback(
    (remainingProfiles: Profile[]) => {
      stopAudio()
      writeStoredActiveProfileId(null)
      setProfiles(remainingProfiles)
      setActiveProfileId(null)
      setTasks([])
      setLedgerEntries([])
      setLedgerSummary(EMPTY_LEDGER_SUMMARY)
      setDigestBanner(null)
      setBriefingData(null)
      setBriefingError(null)
      setLastCapture(null)
      setErrorMessage(null)
      setShowAdmin(false)
    },
    [stopAudio],
  )

  const handleCaptureResponse = useCallback(
    async (result: VoiceTasksResponse, source: 'voice' | 'text') => {
      if (!activeProfileId) return
      if (result.tasks.length > 0) {
        setTasks((prev) => {
          const existingIds = new Set(result.tasks.map((t) => t.id))
          const filtered = prev.filter((t) => !existingIds.has(t.id))
          return [...result.tasks, ...filtered]
        })
      }

      if (result.ledger_entries && result.ledger_entries.length > 0) {
        await refreshLedger(activeProfileId)
      }

      setLastCapture({
        transcript: result.transcript,
        languageCode: result.language_code,
        confirmationText: result.confirmation_text,
        audioBase64: result.confirmation_audio_base64,
        audioMimeType: result.audio_mime_type,
        fallbackUsed: result.fallback_used,
        ttsWarning: result.tts_warning,
        intentLabel: result.intent_label ?? null,
        source,
      })

      if (result.confirmation_audio_base64) {
        await playBase64Audio(
          result.confirmation_audio_base64,
          result.audio_mime_type,
          'confirmation',
        )
      }
    },
    [activeProfileId, playBase64Audio, refreshLedger],
  )

  const handleClipReady = useCallback(
    async (clip: RecordedClip) => {
      if (!activeProfileId) return
      setErrorMessage(null)
      setIsProcessing(true)
      try {
        const result = await uploadVoiceTasks(
          clip.blob,
          clip.filename,
          clip.mimeType,
          activeProfileId,
        )
        await handleCaptureResponse(result, 'voice')
      } catch (err) {
        const msg =
          err instanceof ApiRequestError
            ? err.message
            : 'Could not upload your recording. Please try again.'
        setErrorMessage(msg)
      } finally {
        setIsProcessing(false)
      }
    },
    [activeProfileId, handleCaptureResponse],
  )

  const {
    isRecording,
    isSupported,
    elapsedMs,
    recorderError,
    startRecording,
    stopRecording,
    clearRecorderError,
  } = useAudioRecorder((clip) => {
    void handleClipReady(clip)
  })

  const handleDocumentSaved = useCallback(
    async (result: DocumentConfirmResponse) => {
      if (!activeProfileId) return
      if (result.tasks.length > 0) {
        setTasks((prev) => {
          const existingIds = new Set(result.tasks.map((t) => t.id))
          const filtered = prev.filter((t) => !existingIds.has(t.id))
          return [...result.tasks, ...filtered]
        })
      }
      if (result.ledger_entries.length > 0) {
        await refreshLedger(activeProfileId)
      }
    },
    [activeProfileId, refreshLedger],
  )

  const handleSubmitText = useCallback(
    async (text: string) => {
      if (!activeProfileId) return
      setErrorMessage(null)
      clearRecorderError()
      setIsProcessing(true)
      try {
        const result = await submitTextTasks(text, activeProfileId)
        await handleCaptureResponse(result, 'text')
      } catch (err) {
        const msg =
          err instanceof ApiRequestError
            ? err.message
            : 'Could not extract tasks right now. Please try again.'
        setErrorMessage(msg)
      } finally {
        setIsProcessing(false)
      }
    },
    [activeProfileId, clearRecorderError, handleCaptureResponse],
  )

  const handleToggleDone = useCallback(async (task: Task) => {
    setErrorMessage(null)
    setPendingTaskIds((prev) => new Set(prev).add(task.id))
    try {
      const updated = await toggleTaskDone(task.id, !task.done)
      setTasks((prev) => prev.map((t) => (t.id === updated.id ? updated : t)))
    } catch (err) {
      const msg =
        err instanceof ApiRequestError ? err.message : 'Could not update that task.'
      setErrorMessage(msg)
    } finally {
      setPendingTaskIds((prev) => {
        const next = new Set(prev)
        next.delete(task.id)
        return next
      })
    }
  }, [])

  const handleUpdateReminder = useCallback(
    async (taskId: number, reminderAt: string | null) => {
      setErrorMessage(null)
      setPendingTaskIds((prev) => new Set(prev).add(taskId))
      try {
        const updated = await updateTaskReminder(taskId, reminderAt)
        setTasks((prev) => prev.map((t) => (t.id === updated.id ? updated : t)))
      } catch (err) {
        const msg =
          err instanceof ApiRequestError ? err.message : 'Could not update that reminder.'
        setErrorMessage(msg)
      } finally {
        setPendingTaskIds((prev) => {
          const next = new Set(prev)
          next.delete(taskId)
          return next
        })
      }
    },
    [],
  )

  const handleDeleteTask = useCallback(async (taskId: number) => {
    setErrorMessage(null)
    setPendingTaskIds((prev) => new Set(prev).add(taskId))
    try {
      await deleteTask(taskId)
      setTasks((prev) => prev.filter((t) => t.id !== taskId))
    } catch (err) {
      const msg =
        err instanceof ApiRequestError ? err.message : 'Could not delete that task.'
      setErrorMessage(msg)
    } finally {
      setPendingTaskIds((prev) => {
        const next = new Set(prev)
        next.delete(taskId)
        return next
      })
    }
  }, [])

  const handleAddLedgerEntry = useCallback(
    async (payload: {
      kind: LedgerKind
      amount_inr: number
      party_name?: string | null
      note?: string
    }) => {
      if (!activeProfileId) return
      setErrorMessage(null)
      try {
        await createLedgerEntry({ ...payload, profile_id: activeProfileId })
        await refreshLedger(activeProfileId)
      } catch (err) {
        const msg =
          err instanceof ApiRequestError ? err.message : 'Could not save khata entry.'
        setErrorMessage(msg)
      }
    },
    [activeProfileId, refreshLedger],
  )

  const handleDeleteLedgerEntry = useCallback(
    async (entryId: number) => {
      if (!activeProfileId) return
      setErrorMessage(null)
      try {
        await deleteLedgerEntry(entryId)
        await refreshLedger(activeProfileId)
      } catch (err) {
        const msg =
          err instanceof ApiRequestError ? err.message : 'Could not delete khata entry.'
        setErrorMessage(msg)
      }
    },
    [activeProfileId, refreshLedger],
  )

  const handleDraftDuesReminder = useCallback(
    async (partyName: string): Promise<DuesReminderDraftResponse | null> => {
      if (!activeProfileId) return null
      setErrorMessage(null)
      try {
        return await draftDuesReminder(activeProfileId, partyName)
      } catch (err) {
        const msg =
          err instanceof ApiRequestError ? err.message : 'Could not draft reminder.'
        setErrorMessage(msg)
        return null
      }
    },
    [activeProfileId],
  )

  const handleSpeakDigest = useCallback(async () => {
    if (!activeProfileId) return
    if (activeAudioKind === 'digest') {
      stopAudio()
      return
    }
    setErrorMessage(null)
    setIsDigestLoading(true)
    try {
      const digest = await fetchDigest(activeProfileId)
      setDigestBanner({
        text: digest.digest_text,
        audioBase64: digest.audio_base64,
        audioMimeType: digest.audio_mime_type,
        cached: digest.cached,
      })
      if (digest.audio_base64) {
        await playBase64Audio(digest.audio_base64, digest.audio_mime_type, 'digest')
      }
    } catch (err) {
      const msg =
        err instanceof ApiRequestError
          ? err.message
          : 'Could not generate your spoken digest right now.'
      setErrorMessage(msg)
    } finally {
      setIsDigestLoading(false)
    }
  }, [activeAudioKind, activeProfileId, playBase64Audio, stopAudio])

  const handleMorningBriefing = useCallback(async () => {
    if (!activeProfileId) return
    setErrorMessage(null)
    setBriefingError(null)
    setIsBriefingLoading(true)
    try {
      const result = await fetchBriefing(activeProfileId)
      setBriefingData(result)
      const segments =
        result.audio_segments && result.audio_segments.length > 0
          ? result.audio_segments
          : result.audio_base64
            ? [result.audio_base64]
            : []
      if (segments.length > 0) {
        await playAudioSegments(segments, result.audio_mime_type, 'briefing')
      }
    } catch (err) {
      const msg =
        err instanceof ApiRequestError
          ? err.message
          : 'Could not prepare your morning briefing right now.'
      setBriefingError(msg)
    } finally {
      setIsBriefingLoading(false)
    }
  }, [activeProfileId, playAudioSegments])

  // Boot loading / offline states
  if (bootState === 'loading') {
    return (
      <MotionConfig reducedMotion="user">
        <div className="boot-shell">
          <div className="boot-card">
            <div className="brand-row">
              <span className="brand-mark" aria-hidden="true">
                <span />
                <span />
                <span />
                <span />
              </span>
              <h1 className="brand-name">Rambl</h1>
            </div>
            <p className="boot-caption">Loading your workspace...</p>
          </div>
        </div>
      </MotionConfig>
    )
  }

  if (bootState === 'error') {
    return (
      <MotionConfig reducedMotion="user">
        <div className="boot-shell">
          <div className="boot-card">
            <div className="brand-row">
              <span className="brand-mark" aria-hidden="true">
                <span />
                <span />
                <span />
                <span />
              </span>
              <h1 className="brand-name">Rambl</h1>
            </div>
            <p className="boot-error-text" role="alert">
              {bootError}
            </p>
            <button
              type="button"
              className="briefing-button"
              onClick={() => {
                setBootState('loading')
                setBootAttempt((n) => n + 1)
              }}
            >
              <RefreshCw size={14} strokeWidth={2} />
              <span>Retry connection</span>
            </button>
          </div>
        </div>
      </MotionConfig>
    )
  }

  // First-run onboarding when no active locked space is set (and Admin is not open)
  if (!activeProfile && !showAdmin) {
    return (
      <MotionConfig reducedMotion="user">
        <OnboardingFlow
          existingCount={profiles.length}
          isPlayingAudio={activeAudioKind === 'confirmation'}
          onPlayConfirmationAudio={(b64, mime) => {
            void playBase64Audio(b64, mime, 'confirmation')
          }}
          onStopAudio={stopAudio}
          onComplete={handleOnboardingComplete}
          onOpenAdmin={() => setShowAdmin(true)}
        />
      </MotionConfig>
    )
  }

  const openCount = tasks.filter((t) => !t.done).length
  const visibleError = errorMessage ?? recorderError
  const languageLabel = activeProfile
    ? `${LANGUAGE_LABELS[activeProfile.language_mix]}${activeProfile.script === 'roman' ? ' · Roman' : ''}`
    : ''

  return (
    <MotionConfig reducedMotion="user">
      <div className="page-shell">
        <header className="top-bar">
          <div className="identity-strip">
            <div className="brand-row">
              <span className="brand-mark" aria-hidden="true">
                <span />
                <span />
                <span />
                <span />
              </span>
              <h1 className="brand-name">Rambl</h1>
              {activeProfile && (
                <>
                  <span className="identity-divider" aria-hidden="true">
                    /
                  </span>
                  <span className="identity-space">
                    {activeProfile.name} · {KIND_LABELS[activeProfile.kind]}
                  </span>
                </>
              )}
            </div>

            {activeProfile ? (
              <div className="identity-meta-row">
                <span className="identity-chip">
                  <Globe size={12} strokeWidth={2} />
                  <span>{languageLabel}</span>
                </span>
                {activeProfile.briefing_time && (
                  <span className="identity-meta-item">
                    <Clock size={12} strokeWidth={2} />
                    <span>Briefing {activeProfile.briefing_time} IST</span>
                  </span>
                )}
                {!isLoadingTasks && !showAdmin && (
                  <span className="identity-meta-item">
                    {openCount === 0
                      ? 'All clear'
                      : `${openCount} ${openCount === 1 ? 'task open' : 'tasks open'}`}
                  </span>
                )}
              </div>
            ) : (
              <p className="brand-tagline">Just rambl. We&apos;ll sort it.</p>
            )}
          </div>

          <div className="header-actions">
            {activeProfile && notificationPermission === 'default' && !showAdmin && (
              <button
                type="button"
                className="subtle-action-button"
                onClick={() => void enableReminders()}
              >
                <Bell size={14} strokeWidth={2} />
                <span>Enable reminders</span>
              </button>
            )}

            {activeProfile && notificationPermission === 'granted' && !showAdmin && (
              <span
                className="reminders-on-label"
                title="Browser reminders active while tab is open"
              >
                <BellRing size={13} strokeWidth={2} />
                <span>Reminders on</span>
              </span>
            )}

            <button
              type="button"
              className={`subtle-action-button ${showAdmin ? 'is-active-link' : ''}`}
              onClick={() => {
                stopAudio()
                setShowAdmin((prev) => !prev)
              }}
              disabled={isRecording}
            >
              <SlidersHorizontal size={14} strokeWidth={2} />
              <span>Admin</span>
            </button>

            {activeProfile && !showAdmin && (
              <button
                type="button"
                className={`digest-button ${activeAudioKind === 'digest' ? 'is-speaking' : ''}`}
                onClick={() => void handleSpeakDigest()}
                disabled={isDigestLoading || isRecording}
              >
                {isDigestLoading ? (
                  <>
                    <Loader2 className="icon-spin" size={15} strokeWidth={2} />
                    <span>Preparing...</span>
                  </>
                ) : activeAudioKind === 'digest' ? (
                  <>
                    <Square size={13} fill="currentColor" strokeWidth={2} />
                    <span>Stop digest</span>
                  </>
                ) : (
                  <>
                    <Volume2 size={15} strokeWidth={2} />
                    <span>Speak my day</span>
                  </>
                )}
              </button>
            )}
          </div>
        </header>

        <main className="main-content">
          {showAdmin ? (
            <AdminPanel
              profiles={profiles}
              activeProfileId={activeProfileId}
              onProfilesChanged={(nextList) => setProfiles(nextList)}
              onMakeActive={lockToProfile}
              onActiveProfileDeleted={handleActiveProfileDeleted}
              onPlayConfirmationAudio={(b64, mime) => {
                void playBase64Audio(b64, mime, 'confirmation')
              }}
              onClose={() => setShowAdmin(false)}
            />
          ) : activeProfile ? (
            <>
              {visibleError && (
                <div className="error-banner" role="alert">
                  <AlertCircle size={17} strokeWidth={2} className="error-icon" />
                  <p className="error-text">{visibleError}</p>
                  <button
                    type="button"
                    className="banner-dismiss"
                    onClick={() => {
                      setErrorMessage(null)
                      clearRecorderError()
                    }}
                    aria-label="Dismiss error"
                  >
                    <X size={15} strokeWidth={2} />
                  </button>
                </div>
              )}

              {/* 1. Morning briefing first */}
              <BriefingPanel
                profile={activeProfile}
                briefing={briefingData}
                isLoading={isBriefingLoading}
                isRecording={isRecording}
                error={briefingError}
                isPlaying={activeAudioKind === 'briefing'}
                segmentIndex={segmentIndex}
                segmentTotal={segmentTotal}
                autoplayBlocked={autoplayBlocked}
                onGenerateBriefing={() => void handleMorningBriefing()}
                onToggleAudio={() => {
                  if (!briefingData) return
                  if (activeAudioKind === 'briefing') {
                    stopAudio()
                  } else {
                    const segs =
                      briefingData.audio_segments && briefingData.audio_segments.length > 0
                        ? briefingData.audio_segments
                        : briefingData.audio_base64
                          ? [briefingData.audio_base64]
                          : []
                    if (segs.length > 0) {
                      void playAudioSegments(segs, briefingData.audio_mime_type, 'briefing')
                    }
                  }
                }}
              />

              {digestBanner && (
                <motion.div
                  className="digest-banner"
                  initial={{ opacity: 0, y: -6 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ duration: 0.18 }}
                >
                  <div className="digest-banner-body">
                    <div className="digest-banner-header">
                      <Volume2 size={15} strokeWidth={2} />
                      <span className="digest-banner-label">Daily digest</span>
                      {digestBanner.cached && (
                        <span className="briefing-meta-tag">cached audio</span>
                      )}
                    </div>
                    <p className="digest-banner-text">{digestBanner.text}</p>
                  </div>

                  <div className="digest-banner-actions">
                    {digestBanner.audioBase64 && (
                      <button
                        type="button"
                        className="replay-chip"
                        onClick={() => {
                          if (activeAudioKind === 'digest') {
                            stopAudio()
                          } else if (digestBanner.audioBase64) {
                            void playBase64Audio(
                              digestBanner.audioBase64,
                              digestBanner.audioMimeType,
                              'digest',
                            )
                          }
                        }}
                      >
                        {activeAudioKind === 'digest' ? 'Stop' : 'Replay'}
                      </button>
                    )}
                    <button
                      type="button"
                      className="banner-dismiss"
                      onClick={() => {
                        if (activeAudioKind === 'digest') stopAudio()
                        setDigestBanner(null)
                      }}
                      aria-label="Close daily digest"
                    >
                      <X size={15} strokeWidth={2} />
                    </button>
                  </div>
                </motion.div>
              )}

              {/* 2. Capture dock */}
              <CaptureDock
                key={activeProfile.id}
                profileId={activeProfile.id}
                profileKind={activeProfile.kind}
                businessType={activeProfile.business_type}
                isRecording={isRecording}
                isProcessing={isProcessing}
                elapsedMs={elapsedMs}
                isSupported={isSupported}
                lastCapture={
                  lastCapture
                    ? {
                        transcript: lastCapture.transcript,
                        languageCode: lastCapture.languageCode,
                        confirmationText: lastCapture.confirmationText,
                        hasAudio: Boolean(lastCapture.audioBase64),
                        fallbackUsed: lastCapture.fallbackUsed,
                        ttsWarning: lastCapture.ttsWarning,
                        intentLabel: lastCapture.intentLabel,
                        source: lastCapture.source,
                      }
                    : null
                }
                isPlayingConfirmation={activeAudioKind === 'confirmation'}
                autoplayBlocked={autoplayBlocked}
                onStartRecording={() => {
                  stopAudio()
                  setErrorMessage(null)
                  void startRecording()
                }}
                onStopRecording={stopRecording}
                onSubmitText={handleSubmitText}
                onDocumentSaved={handleDocumentSaved}
                onReplayConfirmation={() => {
                  if (!lastCapture?.audioBase64) return
                  if (activeAudioKind === 'confirmation') {
                    stopAudio()
                  } else {
                    void playBase64Audio(
                      lastCapture.audioBase64,
                      lastCapture.audioMimeType,
                      'confirmation',
                    )
                  }
                }}
              />

              {/* 3. Task board */}
              <TaskBoard
                profileId={activeProfile.id}
                languageMix={activeProfile.language_mix}
                script={activeProfile.script}
                spaceName={activeProfile.name}
                tasks={tasks}
                isLoading={isLoadingTasks}
                pendingTaskIds={pendingTaskIds}
                onToggleDone={(task) => void handleToggleDone(task)}
                onUpdateReminder={handleUpdateReminder}
                onDeleteTask={(id) => void handleDeleteTask(id)}
              />

              {/* 4. Khata below board for business spaces */}
              {activeProfile.kind === 'business' && (
                <KhataPanel
                  profileName={activeProfile.name}
                  entries={ledgerEntries}
                  summary={ledgerSummary}
                  isLoading={isLoadingLedger}
                  onAddEntry={handleAddLedgerEntry}
                  onDeleteEntry={handleDeleteLedgerEntry}
                  onDraftReminder={handleDraftDuesReminder}
                />
              )}
            </>
          ) : null}
        </main>
      </div>
    </MotionConfig>
  )
}
