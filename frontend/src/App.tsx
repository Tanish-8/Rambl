import { useCallback, useEffect, useRef, useState } from 'react'
import { AlertCircle, Loader2, Square, Volume2, X } from 'lucide-react'
import { MotionConfig, motion } from 'motion/react'
import {
  ApiRequestError,
  base64ToAudioUrl,
  deleteTask,
  fetchDigest,
  fetchTasks,
  submitTextTasks,
  toggleTaskDone,
  uploadVoiceTasks,
} from './api'
import { CaptureDock } from './components/CaptureDock'
import { TaskBoard } from './components/TaskBoard'
import { type RecordedClip, useAudioRecorder } from './hooks/useAudioRecorder'
import type { Task, VoiceTasksResponse } from './types'

interface LastCaptureState {
  transcript: string
  languageCode: string | null
  confirmationText: string
  audioBase64: string | null
  audioMimeType: string
  fallbackUsed: boolean
  ttsWarning: string | null
  source: 'voice' | 'text'
}

interface DigestBannerState {
  text: string
  audioBase64: string | null
  audioMimeType: string
  cached: boolean
}

export default function App() {
  const [tasks, setTasks] = useState<Task[]>([])
  const [isLoadingTasks, setIsLoadingTasks] = useState(true)
  const [isProcessing, setIsProcessing] = useState(false)
  const [isDigestLoading, setIsDigestLoading] = useState(false)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)
  const [pendingTaskIds, setPendingTaskIds] = useState<Set<number>>(new Set())

  const [lastCapture, setLastCapture] = useState<LastCaptureState | null>(null)
  const [digestBanner, setDigestBanner] = useState<DigestBannerState | null>(null)
  const [activeAudioKind, setActiveAudioKind] = useState<'confirmation' | 'digest' | null>(null)
  const [autoplayBlocked, setAutoplayBlocked] = useState(false)

  const audioRef = useRef<HTMLAudioElement | null>(null)
  const audioUrlRef = useRef<string | null>(null)

  const stopAudio = useCallback(() => {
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
  }, [])

  const playBase64Audio = useCallback(
    async (base64Audio: string, mimeType: string, kind: 'confirmation' | 'digest') => {
      stopAudio()
      setAutoplayBlocked(false)
      try {
        const url = base64ToAudioUrl(base64Audio, mimeType)
        audioUrlRef.current = url
        const audio = new Audio(url)
        audioRef.current = audio

        audio.onended = () => {
          stopAudio()
        }
        audio.onerror = () => {
          stopAudio()
          setErrorMessage('Could not play audio in this browser.')
        }

        setActiveAudioKind(kind)
        await audio.play()
      } catch (err) {
        stopAudio()
        if (err instanceof DOMException && err.name === 'NotAllowedError') {
          setAutoplayBlocked(true)
        } else {
          setErrorMessage('Audio playback was interrupted.')
        }
      }
    },
    [stopAudio],
  )

  useEffect(() => {
    let cancelled = false

    async function loadInitialTasks() {
      try {
        const loaded = await fetchTasks()
        if (!cancelled) {
          setTasks(loaded)
        }
      } catch (err) {
        if (!cancelled) {
          const msg =
            err instanceof ApiRequestError
              ? err.message
              : 'Could not reach the Rambl server. Make sure the backend is running.'
          setErrorMessage(msg)
        }
      } finally {
        if (!cancelled) {
          setIsLoadingTasks(false)
        }
      }
    }

    void loadInitialTasks()
    return () => {
      cancelled = true
      stopAudio()
    }
  }, [stopAudio])

  const handleCaptureResponse = useCallback(
    async (result: VoiceTasksResponse, source: 'voice' | 'text') => {
      setTasks((prev) => {
        const existingIds = new Set(result.tasks.map((t) => t.id))
        const filtered = prev.filter((t) => !existingIds.has(t.id))
        return [...result.tasks, ...filtered]
      })

      setLastCapture({
        transcript: result.transcript,
        languageCode: result.language_code,
        confirmationText: result.confirmation_text,
        audioBase64: result.confirmation_audio_base64,
        audioMimeType: result.audio_mime_type,
        fallbackUsed: result.fallback_used,
        ttsWarning: result.tts_warning,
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
    [playBase64Audio],
  )

  const handleClipReady = useCallback(
    async (clip: RecordedClip) => {
      setErrorMessage(null)
      setIsProcessing(true)
      try {
        const result = await uploadVoiceTasks(clip.blob, clip.filename, clip.mimeType)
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
    [handleCaptureResponse],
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

  const handleSubmitText = useCallback(
    async (text: string) => {
      setErrorMessage(null)
      clearRecorderError()
      setIsProcessing(true)
      try {
        const result = await submitTextTasks(text)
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
    [clearRecorderError, handleCaptureResponse],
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

  const handleSpeakDigest = useCallback(async () => {
    if (activeAudioKind === 'digest') {
      stopAudio()
      return
    }
    setErrorMessage(null)
    setIsDigestLoading(true)
    try {
      const digest = await fetchDigest()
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
  }, [activeAudioKind, playBase64Audio, stopAudio])

  const openCount = tasks.filter((t) => !t.done).length
  const visibleError = errorMessage ?? recorderError

  return (
    <MotionConfig reducedMotion="user">
      <div className="page-shell">
        <header className="top-bar">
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

          <div className="header-actions">
            {!isLoadingTasks && (
              <span className="open-summary">
                {openCount === 0
                  ? 'All clear'
                  : `${openCount} ${openCount === 1 ? 'task open' : 'tasks open'}`}
              </span>
            )}
            <button
              type="button"
              className={`digest-button ${activeAudioKind === 'digest' ? 'is-speaking' : ''}`}
              onClick={() => void handleSpeakDigest()}
              disabled={isDigestLoading || isRecording}
            >
              {isDigestLoading ? (
                <>
                  <Loader2 className="icon-spin" size={16} strokeWidth={2} />
                  <span>Preparing...</span>
                </>
              ) : activeAudioKind === 'digest' ? (
                <>
                  <Square size={14} fill="currentColor" strokeWidth={2} />
                  <span>Stop digest</span>
                </>
              ) : (
                <>
                  <Volume2 size={16} strokeWidth={2} />
                  <span>Speak my day</span>
                </>
              )}
            </button>
          </div>
        </header>

        <main className="main-content">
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
                  {digestBanner.cached && <span className="meta-pill">cached audio</span>}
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

          <CaptureDock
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

          <TaskBoard
            tasks={tasks}
            isLoading={isLoadingTasks}
            pendingTaskIds={pendingTaskIds}
            onToggleDone={(task) => void handleToggleDone(task)}
            onDeleteTask={(id) => void handleDeleteTask(id)}
          />
        </main>
      </div>
    </MotionConfig>
  )
}
