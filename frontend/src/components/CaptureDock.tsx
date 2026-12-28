import { useState, type FormEvent } from 'react'
import {
  ArrowRight,
  Loader2,
  Mic,
  Play,
  Square,
  Volume2,
  Waves,
} from 'lucide-react'
import { motion } from 'motion/react'
import { MAX_RECORDING_SECONDS } from '../hooks/useAudioRecorder'
import type { ProfileKind } from '../types'

interface LastCapture {
  transcript: string
  languageCode: string | null
  confirmationText: string
  hasAudio: boolean
  fallbackUsed: boolean
  ttsWarning: string | null
  source: 'voice' | 'text'
}

interface CaptureDockProps {
  profileKind: ProfileKind
  businessType: string
  isRecording: boolean
  isProcessing: boolean
  elapsedMs: number
  isSupported: boolean
  lastCapture: LastCapture | null
  isPlayingConfirmation: boolean
  autoplayBlocked: boolean
  onStartRecording: () => void
  onStopRecording: () => void
  onSubmitText: (text: string) => Promise<void>
  onReplayConfirmation: () => void
}

function formatTimer(ms: number): string {
  const totalSeconds = Math.floor(ms / 1000)
  const mins = Math.floor(totalSeconds / 60)
  const secs = totalSeconds % 60
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`
}

export function CaptureDock({
  profileKind,
  businessType,
  isRecording,
  isProcessing,
  elapsedMs,
  isSupported,
  lastCapture,
  isPlayingConfirmation,
  autoplayBlocked,
  onStartRecording,
  onStopRecording,
  onSubmitText,
  onReplayConfirmation,
}: CaptureDockProps) {
  const [noteText, setNoteText] = useState('')
  const progressPct = Math.min(100, (elapsedMs / (MAX_RECORDING_SECONDS * 1000)) * 100)

  const placeholder =
    profileKind === 'business'
      ? businessType === 'jewellery'
        ? 'Speak or type tasks & khata — e.g. ivvala 5000 sales ayyayi, Ramesh ki 2000 udhaar, repu 9 ki karigar call'
        : 'Speak or type tasks & khata — e.g. ivvala 5000 sales ayyayi, Ramesh ki 2000 udhaar, repu stock order'
      : profileKind === 'family'
        ? 'Or type a quick rambl — e.g. ivvala evening 6 ki electricity bill pay cheyyali, repu groceries'
        : 'Or type a quick rambl — e.g. repu morning 9 ki referee ki mail cheyyali, ivvala evening 6 ki lab commit'

  async function handleTextSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const trimmed = noteText.trim()
    if (!trimmed || isProcessing || isRecording) return
    setNoteText('')
    await onSubmitText(trimmed)
  }

  return (
    <section className="capture-dock" aria-label="Voice and text task capture">
      <div className="capture-primary">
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
            className={`record-button ${isRecording ? 'is-recording' : ''} ${isProcessing ? 'is-processing' : ''}`}
            onClick={isRecording ? onStopRecording : onStartRecording}
            disabled={isProcessing || (!isRecording && !isSupported)}
            whileHover={!isProcessing ? { scale: 1.03 } : undefined}
            whileTap={!isProcessing ? { scale: 0.96 } : undefined}
            transition={{ type: 'spring', stiffness: 420, damping: 28 }}
            aria-label={
              isRecording
                ? 'Stop recording and sort tasks'
                : isProcessing
                  ? 'Sorting your voice note'
                  : 'Start voice recording'
            }
          >
            {isProcessing ? (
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
                ? 'Listening — tap again to sort'
                : isProcessing
                  ? 'Transcribing and sorting your rambl...'
                  : profileKind === 'business'
                    ? 'Tap to speak tasks or khata entries in your mix'
                    : 'Tap to speak — Telugu, Hindi, or English mix'}
            </span>
          </div>

          <div className="timer-row" aria-live="polite">
            <span className={`timer-digits ${isRecording ? 'active' : ''}`}>
              {formatTimer(elapsedMs)}
            </span>
            <span className="timer-cap">/ 00:{String(MAX_RECORDING_SECONDS).padStart(2, '0')}</span>
            <div className="timer-track" aria-hidden="true">
              <div className="timer-fill" style={{ width: `${progressPct}%` }} />
            </div>
          </div>
        </div>
      </div>

      <form className="text-fallback-form" onSubmit={handleTextSubmit}>
        <label htmlFor="rambl-text-input" className="sr-only">
          Type a note if you cannot use the microphone
        </label>
        <input
          id="rambl-text-input"
          type="text"
          className="text-fallback-input"
          value={noteText}
          onChange={(e) => setNoteText(e.target.value)}
          placeholder={placeholder}
          maxLength={2000}
          disabled={isProcessing || isRecording}
        />
        <button
          type="submit"
          className="text-submit-button"
          disabled={!noteText.trim() || isProcessing || isRecording}
        >
          <span>Sort</span>
          <ArrowRight size={15} strokeWidth={2} />
        </button>
      </form>

      {lastCapture && (
        <motion.div
          className="transcript-strip"
          initial={{ opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.2 }}
        >
          <div className="transcript-header">
            <div className="transcript-label-group">
              <Waves size={14} strokeWidth={2} />
              <span className="transcript-label">
                {lastCapture.source === 'voice' ? 'Last transcript' : 'Last note'}
              </span>
              {(lastCapture.languageCode ||
                lastCapture.source === 'voice' ||
                lastCapture.fallbackUsed) && (
                <span className="transcript-meta-inline">
                  {[
                    lastCapture.languageCode,
                    lastCapture.source === 'voice' ? 'codemix' : null,
                    lastCapture.fallbackUsed ? 'saved verbatim' : null,
                  ]
                    .filter(Boolean)
                    .join(' · ')}
                </span>
              )}
            </div>

            {lastCapture.hasAudio && (
              <button
                type="button"
                className="replay-chip"
                onClick={onReplayConfirmation}
              >
                {isPlayingConfirmation ? (
                  <>
                    <Volume2 size={13} strokeWidth={2} />
                    <span>Speaking reply</span>
                  </>
                ) : (
                  <>
                    <Play size={12} strokeWidth={2.2} />
                    <span>{autoplayBlocked ? 'Play confirmation' : 'Replay reply'}</span>
                  </>
                )}
              </button>
            )}
          </div>

          <p className="transcript-body">{lastCapture.transcript}</p>

          <div className="confirmation-line">
            <span className="confirmation-caption">Reply:</span>
            <span className="confirmation-text">{lastCapture.confirmationText}</span>
            {lastCapture.ttsWarning && (
              <span className="confirmation-warning">{lastCapture.ttsWarning}</span>
            )}
          </div>
        </motion.div>
      )}
    </section>
  )
}
