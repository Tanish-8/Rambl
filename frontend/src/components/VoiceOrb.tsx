import { useEffect, useState } from 'react'
import { Check, Loader2, Mic, Square, Volume2 } from 'lucide-react'
import { motion } from 'motion/react'

export type VoiceOrbState = 'idle' | 'listening' | 'processing' | 'speaking'

interface VoiceOrbProps {
  state: VoiceOrbState
  disabled?: boolean
  size?: 'md' | 'lg'
  ariaLabel: string
  onClick?: () => void
  showProcessingStages?: boolean
  stageLabels?: [string, string, string]
}

const DEFAULT_STAGES: [string, string, string] = ['Listening', 'Sorting', 'Saving']

function ProcessingChecklist({ stageLabels }: { stageLabels: [string, string, string] }) {
  const [step, setStep] = useState<1 | 2>(1)

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setStep(2)
    }, 850)
    return () => {
      window.clearTimeout(timer)
    }
  }, [])

  return (
    <ol className="orb-stage-checklist" aria-live="polite" aria-label="Processing steps">
      {stageLabels.map((label, idx) => {
        const status = idx < step ? 'done' : idx === step ? 'active' : 'pending'
        return (
          <li key={label} className={`orb-stage-item is-${status}`}>
            <span className="orb-stage-dot" aria-hidden="true">
              {status === 'done' ? (
                <Check size={10} strokeWidth={2.8} />
              ) : status === 'active' ? (
                <Loader2 className="icon-spin" size={10} strokeWidth={2.5} />
              ) : null}
            </span>
            <span>{label}</span>
          </li>
        )
      })}
    </ol>
  )
}

export function VoiceOrb({
  state,
  disabled = false,
  size = 'md',
  ariaLabel,
  onClick,
  showProcessingStages = false,
  stageLabels = DEFAULT_STAGES,
}: VoiceOrbProps) {
  const isListening = state === 'listening'
  const isProcessing = state === 'processing'
  const isSpeaking = state === 'speaking'
  const iconSize = size === 'lg' ? 30 : 26

  return (
    <div className={`voice-orb-wrap is-${size}`}>
      <div className={`voice-orb-stage is-${state}`}>
        <span className="voice-orb-halo" aria-hidden="true" />
        {(isListening || isSpeaking) && (
          <>
            <motion.span
              className={`voice-orb-ring ${isSpeaking ? 'is-speaking-ring' : ''}`}
              aria-hidden="true"
              initial={{ scale: 0.96, opacity: 0.55 }}
              animate={{ scale: 1.34, opacity: 0 }}
              transition={{ duration: 1.6, repeat: Infinity, ease: 'easeOut' }}
            />
            <motion.span
              className={`voice-orb-ring ${isSpeaking ? 'is-speaking-ring' : ''}`}
              aria-hidden="true"
              initial={{ scale: 0.96, opacity: 0.4 }}
              animate={{ scale: 1.52, opacity: 0 }}
              transition={{ duration: 1.6, delay: 0.55, repeat: Infinity, ease: 'easeOut' }}
            />
          </>
        )}

        <motion.button
          type="button"
          className={`voice-orb-button is-${state} is-${size}`}
          onClick={onClick}
          disabled={disabled}
          whileHover={!disabled && !isProcessing ? { scale: 1.04 } : undefined}
          whileTap={!disabled && !isProcessing ? { scale: 0.96 } : undefined}
          transition={{ type: 'spring', stiffness: 400, damping: 26 }}
          aria-label={ariaLabel}
        >
          {isProcessing ? (
            <Loader2 className="icon-spin" size={iconSize} strokeWidth={2.1} />
          ) : isListening ? (
            <Square size={iconSize - 6} fill="currentColor" strokeWidth={2} />
          ) : isSpeaking ? (
            <Volume2 size={iconSize} strokeWidth={2} />
          ) : (
            <Mic size={iconSize} strokeWidth={1.9} />
          )}
        </motion.button>
      </div>

      {showProcessingStages && isProcessing && <ProcessingChecklist stageLabels={stageLabels} />}
    </div>
  )
}
