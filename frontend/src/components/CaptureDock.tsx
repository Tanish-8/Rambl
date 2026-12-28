import { useRef, useState, type ChangeEvent, type FormEvent } from 'react'
import {
  AlertCircle,
  AlertTriangle,
  ArrowRight,
  Check,
  FileUp,
  Loader2,
  Mic,
  Play,
  ReceiptText,
  Square,
  Volume2,
  Waves,
  X,
} from 'lucide-react'
import { motion } from 'motion/react'
import { ApiRequestError, confirmDocumentExtract, uploadDocumentExtract } from '../api'
import { MAX_RECORDING_SECONDS } from '../hooks/useAudioRecorder'
import type {
  DocumentConfirmResponse,
  DocumentProposalResponse,
  LedgerKind,
  ProfileKind,
} from '../types'

const MAX_DOC_BYTES = 5 * 1024 * 1024

interface LastCapture {
  transcript: string
  languageCode: string | null
  confirmationText: string
  hasAudio: boolean
  fallbackUsed: boolean
  ttsWarning: string | null
  intentLabel: string | null
  source: 'voice' | 'text'
}

interface CaptureDockProps {
  profileId: string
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
  onDocumentSaved: (result: DocumentConfirmResponse) => Promise<void>
}

function formatTimer(ms: number): string {
  const totalSeconds = Math.floor(ms / 1000)
  const mins = Math.floor(totalSeconds / 60)
  const secs = totalSeconds % 60
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`
}

export function CaptureDock({
  profileId,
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
  onDocumentSaved,
}: CaptureDockProps) {
  const [noteText, setNoteText] = useState('')
  const [isScanningDoc, setIsScanningDoc] = useState(false)
  const [isConfirmingDoc, setIsConfirmingDoc] = useState(false)
  const [docProposal, setDocProposal] = useState<DocumentProposalResponse | null>(null)
  const [docError, setDocError] = useState<string | null>(null)
  const [docSavedNote, setDocSavedNote] = useState<string | null>(null)
  const [saveLedgerChecked, setSaveLedgerChecked] = useState(true)
  const [saveTasksChecked, setSaveTasksChecked] = useState(true)
  const [selectedLedgerKind, setSelectedLedgerKind] = useState<LedgerKind>('expense')
  const fileInputRef = useRef<HTMLInputElement | null>(null)

  const canScanDocuments = profileKind === 'business' || profileKind === 'family'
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

  async function handleDocumentFileChange(event: ChangeEvent<HTMLInputElement>) {
    const picked = event.target.files?.[0]
    event.target.value = ''
    if (!picked) return

    setDocError(null)
    setDocSavedNote(null)

    if (picked.size > MAX_DOC_BYTES) {
      setDocError('File is too large. Please upload a PDF or image up to 5 MB.')
      return
    }

    setIsScanningDoc(true)
    setDocProposal(null)
    try {
      const proposal = await uploadDocumentExtract(picked, profileId)
      setDocProposal(proposal)
      setSaveLedgerChecked(Boolean(proposal.proposed_ledger && !proposal.unclear_amount))
      setSaveTasksChecked(proposal.proposed_tasks.length > 0)
      setSelectedLedgerKind(proposal.proposed_ledger?.kind ?? 'expense')
    } catch (err) {
      const msg =
        err instanceof ApiRequestError
          ? err.message
          : 'Could not scan that bill or notice right now. You can still speak or type it.'
      setDocError(msg)
    } finally {
      setIsScanningDoc(false)
    }
  }

  async function handleConfirmDocument() {
    if (!docProposal || isConfirmingDoc) return
    setDocError(null)
    setIsConfirmingDoc(true)
    try {
      const result = await confirmDocumentExtract(docProposal.proposal_id, {
        save_ledger: saveLedgerChecked && Boolean(docProposal.proposed_ledger),
        save_tasks: saveTasksChecked && docProposal.proposed_tasks.length > 0,
        ledger_kind: docProposal.proposed_ledger ? selectedLedgerKind : undefined,
      })
      await onDocumentSaved(result)
      const parts: string[] = []
      if (result.ledger_entries.length > 0) {
        parts.push(
          `${result.ledger_entries.length} khata ${
            result.ledger_entries.length === 1 ? 'entry' : 'entries'
          }`,
        )
      }
      if (result.tasks.length > 0) {
        parts.push(`${result.tasks.length} ${result.tasks.length === 1 ? 'task' : 'tasks'}`)
      }
      setDocProposal(null)
      setDocSavedNote(parts.length > 0 ? `Saved ${parts.join(' and ')} from document.` : 'Nothing selected to save.')
    } catch (err) {
      const msg =
        err instanceof ApiRequestError
          ? err.message
          : 'Could not save the extracted items. Please try again.'
      setDocError(msg)
    } finally {
      setIsConfirmingDoc(false)
    }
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

        {canScanDocuments && (
          <div className="doc-upload-stage">
            <input
              ref={fileInputRef}
              type="file"
              accept=".pdf,image/png,image/jpeg,image/tiff"
              className="sr-only"
              onChange={(e) => void handleDocumentFileChange(e)}
              disabled={isScanningDoc || isRecording || isProcessing}
            />
            <button
              type="button"
              className="doc-upload-button"
              onClick={() => fileInputRef.current?.click()}
              disabled={isScanningDoc || isRecording || isProcessing}
            >
              {isScanningDoc ? (
                <>
                  <Loader2 className="icon-spin" size={15} strokeWidth={2} />
                  <span>Scanning...</span>
                </>
              ) : (
                <>
                  <FileUp size={15} strokeWidth={2} />
                  <span>Add from bill/notice</span>
                </>
              )}
            </button>
            <span className="doc-upload-hint">PDF, PNG, JPEG · up to 5 MB</span>
          </div>
        )}
      </div>

      {docError && (
        <div className="doc-error-box" role="alert">
          <AlertCircle size={15} strokeWidth={2} className="error-icon" />
          <p className="doc-error-text">{docError}</p>
          <button
            type="button"
            className="banner-dismiss"
            onClick={() => setDocError(null)}
            aria-label="Dismiss document error"
          >
            <X size={14} strokeWidth={2} />
          </button>
        </div>
      )}

      {docSavedNote && (
        <div className="doc-saved-note" role="status">
          <Check size={14} strokeWidth={2.4} />
          <span>{docSavedNote}</span>
          <button
            type="button"
            className="banner-dismiss"
            onClick={() => setDocSavedNote(null)}
            aria-label="Dismiss saved notice"
          >
            <X size={14} strokeWidth={2} />
          </button>
        </div>
      )}

      {docProposal && (
        <motion.div
          className="doc-proposal-panel"
          initial={{ opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.18 }}
        >
          <div className="doc-proposal-header">
            <div className="doc-proposal-title-row">
              <ReceiptText size={16} strokeWidth={2} className="briefing-icon" />
              <h3 className="doc-proposal-heading">Review extracted {docProposal.extracted.document_kind}</h3>
              <span className="doc-filename-tag">{docProposal.filename}</span>
            </div>
            <button
              type="button"
              className="banner-dismiss"
              onClick={() => setDocProposal(null)}
              disabled={isConfirmingDoc}
              aria-label="Discard document proposal"
            >
              <X size={15} strokeWidth={2} />
            </button>
          </div>

          <dl className="doc-fields-grid">
            <div className="doc-field-cell">
              <dt>Vendor / Issuer</dt>
              <dd>{docProposal.extracted.vendor ?? 'Not found'}</dd>
            </div>
            <div className="doc-field-cell">
              <dt>Amount</dt>
              <dd className="doc-amount-row">
                <span>
                  {docProposal.extracted.amount_inr !== null
                    ? `Rs ${docProposal.extracted.amount_inr.toLocaleString('en-IN')}`
                    : 'Not found'}
                </span>
                <span className={`certainty-tag is-${docProposal.extracted.amount_status}`}>
                  {docProposal.extracted.amount_status}
                </span>
                {docProposal.extracted.confidence_note && (
                  <span className="doc-confidence-note">
                    {docProposal.extracted.confidence_note}
                  </span>
                )}
              </dd>
            </div>
            <div className="doc-field-cell">
              <dt>Bill date</dt>
              <dd>{docProposal.extracted.document_date ?? '—'}</dd>
            </div>
            <div className="doc-field-cell">
              <dt>Due date</dt>
              <dd>{docProposal.extracted.due_date ?? '—'}</dd>
            </div>
          </dl>

          {docProposal.extracted.summary && (
            <p className="doc-summary-line">{docProposal.extracted.summary}</p>
          )}

          {docProposal.warning && (
            <div className="doc-warning-box" role="status">
              <AlertTriangle size={14} strokeWidth={2.2} />
              <span>{docProposal.warning}</span>
            </div>
          )}

          <div className="doc-proposals-list">
            {docProposal.proposed_ledger && !docProposal.unclear_amount && (
              <div className="doc-proposal-item">
                <label className="doc-check-label">
                  <input
                    type="checkbox"
                    checked={saveLedgerChecked}
                    onChange={(e) => setSaveLedgerChecked(e.target.checked)}
                    disabled={isConfirmingDoc}
                  />
                  <span>
                    Save to Khata:{' '}
                    <strong>
                      Rs {docProposal.proposed_ledger.amount_inr?.toLocaleString('en-IN')}
                    </strong>
                    {docProposal.proposed_ledger.party_name
                      ? ` · ${docProposal.proposed_ledger.party_name}`
                      : ''}
                  </span>
                </label>
                <select
                  className="form-control compact"
                  value={selectedLedgerKind}
                  onChange={(e) => setSelectedLedgerKind(e.target.value as LedgerKind)}
                  disabled={isConfirmingDoc || !saveLedgerChecked}
                  aria-label="Khata entry category"
                >
                  <option value="expense">Expense</option>
                  <option value="sale">Sale</option>
                  <option value="udhaar_given">Udhaar given</option>
                  <option value="udhaar_received">Udhaar received</option>
                </select>
              </div>
            )}

            {docProposal.proposed_tasks.length > 0 && (
              <div className="doc-proposal-item">
                <label className="doc-check-label">
                  <input
                    type="checkbox"
                    checked={saveTasksChecked}
                    onChange={(e) => setSaveTasksChecked(e.target.checked)}
                    disabled={isConfirmingDoc}
                  />
                  <span>
                    Add {docProposal.proposed_tasks.length === 1 ? 'task' : 'tasks'}:{' '}
                    <strong>{docProposal.proposed_tasks.map((t) => t.title).join('; ')}</strong>
                  </span>
                </label>
              </div>
            )}
          </div>

          <div className="doc-proposal-actions">
            <button
              type="button"
              className="briefing-button compact-btn"
              onClick={() => void handleConfirmDocument()}
              disabled={
                isConfirmingDoc ||
                (!saveLedgerChecked && !saveTasksChecked)
              }
            >
              {isConfirmingDoc ? (
                <>
                  <Loader2 className="icon-spin" size={13} strokeWidth={2} />
                  <span>Saving...</span>
                </>
              ) : (
                <>
                  <Check size={13} strokeWidth={2.4} />
                  <span>Confirm &amp; save</span>
                </>
              )}
            </button>
            <button
              type="button"
              className="subtle-action-button"
              onClick={() => setDocProposal(null)}
              disabled={isConfirmingDoc}
            >
              Discard
            </button>
          </div>
        </motion.div>
      )}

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
            {lastCapture.intentLabel && (
              <span className="intent-chip">Sorted as: {lastCapture.intentLabel}</span>
            )}
            {lastCapture.ttsWarning && (
              <span className="confirmation-warning">{lastCapture.ttsWarning}</span>
            )}
          </div>
        </motion.div>
      )}
    </section>
  )
}
