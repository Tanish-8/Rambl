import { useState } from 'react'
import {
  AlertCircle,
  ExternalLink,
  Languages,
  Loader2,
  Play,
  RefreshCw,
  Square,
  Sunrise,
  Volume2,
  VolumeX,
} from 'lucide-react'
import { motion } from 'motion/react'
import { ApiRequestError, translateText } from '../api'
import type { BriefingCard, BriefingResponse, Profile } from '../types'
import { formatFetchedTime, isSafeHttpUrl } from '../utils/time'

interface CardTranslationState {
  open: boolean
  loading: boolean
  translatedTitle: string | null
  translatedBody: string | null
  targetLang: string | null
  cached: boolean
  warning: string | null
  error: string | null
}

interface BriefingPanelProps {
  profile: Profile
  briefing: BriefingResponse | null
  isLoading: boolean
  isRecording: boolean
  error: string | null
  isPlaying: boolean
  segmentIndex: number
  segmentTotal: number
  autoplayBlocked: boolean
  onGenerateBriefing: () => void
  onToggleAudio: () => void
}

function briefingReadySubtitle(profile: Profile): string {
  if (profile.kind === 'business' && profile.business_type === 'jewellery') {
    return 'Live IBJA gold & silver rates, khata summary, and today’s tasks in one spoken update.'
  }
  if (profile.kind === 'student') {
    return 'Top Hacker News AI stories, overdue reminders, and today’s tasks in one spoken update.'
  }
  if (profile.kind === 'family') {
    return 'Overdue items, reminders, and today’s household errands read back to you.'
  }
  return 'Khata summary, watchlist, topic updates, and today’s tasks in one spoken update.'
}

export function BriefingPanel({
  profile,
  briefing,
  isLoading,
  isRecording,
  error,
  isPlaying,
  segmentIndex,
  segmentTotal,
  autoplayBlocked,
  onGenerateBriefing,
  onToggleAudio,
}: BriefingPanelProps) {
  const [cardTranslations, setCardTranslations] = useState<Record<string, CardTranslationState>>({})

  const hasAudio = Boolean(
    briefing &&
      ((briefing.audio_segments && briefing.audio_segments.length > 0) ||
        briefing.audio_base64),
  )

  async function handleToggleCardTranslate(card: BriefingCard, cardKey: string) {
    const existing = cardTranslations[cardKey]
    if (existing?.loading) return
    if (existing && (existing.translatedTitle || existing.translatedBody)) {
      setCardTranslations((prev) => ({
        ...prev,
        [cardKey]: { ...existing, open: !existing.open },
      }))
      return
    }

    setCardTranslations((prev) => ({
      ...prev,
      [cardKey]: {
        open: true,
        loading: true,
        translatedTitle: null,
        translatedBody: null,
        targetLang: null,
        cached: false,
        warning: null,
        error: null,
      },
    }))

    try {
      const [titleRes, bodyRes] = await Promise.all([
        translateText(card.title, profile.id),
        card.body.trim() ? translateText(card.body, profile.id) : Promise.resolve(null),
      ])
      setCardTranslations((prev) => ({
        ...prev,
        [cardKey]: {
          open: true,
          loading: false,
          translatedTitle: titleRes.translated_text,
          translatedBody: bodyRes ? bodyRes.translated_text : null,
          targetLang: titleRes.target_language_code,
          cached: Boolean(titleRes.cached && (!bodyRes || bodyRes.cached)),
          warning: titleRes.warning ?? bodyRes?.warning ?? null,
          error: null,
        },
      }))
    } catch (err) {
      const msg =
        err instanceof ApiRequestError
          ? err.message
          : 'Could not translate this card right now.'
      setCardTranslations((prev) => ({
        ...prev,
        [cardKey]: {
          open: true,
          loading: false,
          translatedTitle: null,
          translatedBody: null,
          targetLang: null,
          cached: false,
          warning: null,
          error: msg,
        },
      }))
    }
  }

  return (
    <motion.section
      className="briefing-panel"
      aria-label={`Morning briefing for ${profile.name}`}
      initial={{ opacity: 0, y: -4 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.18 }}
    >
      <header className="briefing-header">
        <div className="briefing-title-group">
          <Sunrise size={16} strokeWidth={2} className="briefing-icon" />
          <h2 className="briefing-heading">Morning briefing</h2>
          <span className="briefing-profile-tag">{profile.name}</span>
          {profile.briefing_time && (
            <span className="briefing-meta-tag">{profile.briefing_time} IST</span>
          )}
          {briefing?.cached && <span className="briefing-meta-tag">cached audio</span>}
          {isPlaying && segmentTotal > 1 && (
            <span className="briefing-segment-progress" aria-live="polite">
              {segmentIndex + 1}/{segmentTotal}
            </span>
          )}
        </div>

        <div className="briefing-header-actions">
          {briefing && hasAudio && !isLoading && (
            <button type="button" className="replay-chip" onClick={onToggleAudio}>
              {isPlaying ? (
                <>
                  <Square size={11} fill="currentColor" strokeWidth={2} />
                  <span>Stop</span>
                </>
              ) : (
                <>
                  <Play size={12} strokeWidth={2.2} />
                  <span>{autoplayBlocked ? 'Play briefing' : 'Replay'}</span>
                </>
              )}
            </button>
          )}

          <button
            type="button"
            className={`briefing-button ${isPlaying ? 'is-speaking' : ''}`}
            onClick={briefing && isPlaying ? onToggleAudio : onGenerateBriefing}
            disabled={isLoading || isRecording}
          >
            {isLoading ? (
              <>
                <Loader2 className="icon-spin" size={14} strokeWidth={2} />
                <span>Preparing...</span>
              </>
            ) : briefing ? (
              <>
                <RefreshCw size={13} strokeWidth={2} />
                <span>Refresh briefing</span>
              </>
            ) : (
              <>
                <Play size={13} fill="currentColor" strokeWidth={2} />
                <span>Play morning briefing</span>
              </>
            )}
          </button>
        </div>
      </header>

      {isLoading ? (
        <div className="briefing-loading" aria-busy="true">
          <p className="briefing-loading-caption">
            Fetching live updates and preparing your spoken briefing for {profile.name}...
          </p>
          <div className="briefing-cards-grid">
            <div className="briefing-skeleton" />
            <div className="briefing-skeleton" />
          </div>
        </div>
      ) : error ? (
        <div className="briefing-error-box" role="alert">
          <AlertCircle size={16} strokeWidth={2} className="error-icon" />
          <p className="briefing-error-text">{error}</p>
          <button type="button" className="replay-chip" onClick={onGenerateBriefing}>
            <RefreshCw size={12} strokeWidth={2} />
            <span>Try again</span>
          </button>
        </div>
      ) : briefing ? (
        <div className="briefing-body">
          {briefing.cards.length === 0 ? (
            <p className="briefing-empty-note">
              No external briefing cards for {profile.name} right now.
            </p>
          ) : (
            <div className="briefing-cards-grid">
              {briefing.cards.map((card, index) => {
                const fetchedLabel = formatFetchedTime(card.fetched_at)
                const cardKey = `${profile.id}:${profile.language_mix}:${profile.script}:${index}:${card.title}`
                const tr = cardTranslations[cardKey]

                return (
                  <article key={`${card.title}-${index}`} className="briefing-card">
                    <div className="briefing-card-top">
                      <h3 className="briefing-card-title">{card.title}</h3>
                      <div className="briefing-card-top-right">
                        {card.stale && <span className="stale-marker">Stale</span>}
                        <button
                          type="button"
                          className={`translate-toggle-btn ${tr?.open ? 'is-active' : ''}`}
                          onClick={() => void handleToggleCardTranslate(card, cardKey)}
                          disabled={tr?.loading}
                          aria-pressed={Boolean(tr?.open)}
                        >
                          {tr?.loading ? (
                            <Loader2 className="icon-spin" size={12} strokeWidth={2} />
                          ) : (
                            <Languages size={12} strokeWidth={2} />
                          )}
                          <span>{tr?.open && !tr.loading ? 'Hide' : 'Translate'}</span>
                        </button>
                      </div>
                    </div>

                    <p className="briefing-card-body">{card.body}</p>

                    {tr?.open && (
                      <div className="translation-block">
                        {tr.loading ? (
                          <span className="translation-meta">Translating...</span>
                        ) : tr.error ? (
                          <span className="translation-error">{tr.error}</span>
                        ) : (
                          <>
                            <div className="translation-meta-row">
                              <span className="translation-meta">
                                {tr.targetLang ?? profile.tts_language_code}
                                {tr.cached ? ' · cached' : ''}
                              </span>
                            </div>
                            {tr.translatedTitle && (
                              <p className="translation-title">{tr.translatedTitle}</p>
                            )}
                            {tr.translatedBody && (
                              <p className="translation-body">{tr.translatedBody}</p>
                            )}
                            {tr.warning && <p className="translation-warning">{tr.warning}</p>}
                          </>
                        )}
                      </div>
                    )}

                    {card.meta_note && <p className="briefing-card-note">{card.meta_note}</p>}

                    <footer className="briefing-card-footer">
                      {isSafeHttpUrl(card.source_url) ? (
                        <a
                          href={card.source_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="briefing-source-link"
                        >
                          <span>{card.source}</span>
                          <ExternalLink size={11} strokeWidth={2} />
                        </a>
                      ) : (
                        <span className="briefing-source-text">{card.source}</span>
                      )}

                      {fetchedLabel && (
                        <span className="briefing-fetched-time">{fetchedLabel}</span>
                      )}
                    </footer>
                  </article>
                )
              })}
            </div>
          )}

          <div className="briefing-script-block">
            {hasAudio && !briefing.voice_unavailable && (
              <div className="briefing-audio-strip">
                <button
                  type="button"
                  className="briefing-play-circle"
                  onClick={onToggleAudio}
                  aria-label={isPlaying ? 'Stop briefing audio' : 'Play briefing audio'}
                >
                  {isPlaying ? (
                    <Square size={14} fill="currentColor" strokeWidth={1.6} />
                  ) : (
                    <Play size={16} fill="currentColor" strokeWidth={1.6} />
                  )}
                </button>
                <div
                  className={`static-waveform ${isPlaying ? 'is-active' : ''}`}
                  aria-hidden="true"
                >
                  <span />
                  <span />
                  <span />
                  <span />
                  <span />
                  <span />
                  <span />
                  <span />
                  <span />
                  <span />
                  <span />
                  <span />
                </div>
                <span className="briefing-script-label">
                  {isPlaying
                    ? segmentTotal > 1
                      ? `Playing segment ${segmentIndex + 1} of ${segmentTotal}`
                      : 'Playing spoken briefing'
                    : autoplayBlocked
                      ? 'Tap to play spoken briefing'
                      : 'Spoken summary ready'}
                </span>
              </div>
            )}

            <div className="briefing-script-label">
              {briefing.voice_unavailable ? (
                <>
                  <VolumeX size={13} strokeWidth={1.6} />
                  <span>Written briefing (voice unavailable)</span>
                </>
              ) : (
                <>
                  <Volume2 size={13} strokeWidth={1.6} />
                  <span>Spoken summary</span>
                </>
              )}
            </div>
            <p className="briefing-script-text">{briefing.spoken_text}</p>
            {briefing.tts_warning && (
              <p className="confirmation-warning">{briefing.tts_warning}</p>
            )}
          </div>
        </div>
      ) : (
        <p className="briefing-ready-text">{briefingReadySubtitle(profile)}</p>
      )}
    </motion.section>
  )
}
