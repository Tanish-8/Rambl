import {
  useRef,
  useState,
  type ChangeEvent,
  type DragEvent,
  type FormEvent,
} from 'react'
import {
  AlertCircle,
  AlertTriangle,
  ArrowRight,
  Check,
  Edit3,
  FileUp,
  Loader2,
  Mic,
  PenLine,
  Play,
  ReceiptText,
  Users,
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
  FamilyCaptureProposal,
  FamilyMember,
  KhataCaptureProposal,
  LedgerKind,
  ProfileKind,
  WhenBucket,
} from '../types'
import { FAMILY_ROLE_LABELS } from '../utils/family'
import { VoiceOrb, type VoiceOrbState } from './VoiceOrb'

const MAX_DOC_BYTES = 5 * 1024 * 1024

const WHEN_LABELS: Record<WhenBucket, string> = {
  today: 'Today',
  tomorrow: 'Tomorrow',
  later: 'Later',
}

const MAX_KHATA_AMOUNT = 100_000_000

function formatKhataPlainLabel(
  kind: LedgerKind,
  amountInr: number,
  partyName: string | null,
): string {
  const formattedAmt = `₹${amountInr.toLocaleString('en-IN')}`
  if (kind === 'sale') {
    return partyName ? `Sale: ${partyName} ${formattedAmt}` : `Sale ${formattedAmt}`
  }
  if (kind === 'expense') {
    return partyName ? `Expense: ${partyName} ${formattedAmt}` : `Expense ${formattedAmt}`
  }
  if (kind === 'udhaar_given') {
    return partyName
      ? `Udhaar given: ${partyName} ${formattedAmt}`
      : `Udhaar given ${formattedAmt}`
  }
  return partyName
    ? `Udhaar received: ${partyName} ${formattedAmt}`
    : `Udhaar received ${formattedAmt}`
}

interface KhataConfirmCardProps {
  proposal: KhataCaptureProposal
  isConfirming: boolean
  onConfirm: (
    proposalId: string,
    overrides: Array<{ index: number; amount_inr: number }>,
  ) => Promise<void>
  onCancel: (proposalId: string) => Promise<void>
}

function KhataConfirmCard({
  proposal,
  isConfirming,
  onConfirm,
  onCancel,
}: KhataConfirmCardProps) {
  const [amountInputByIndex, setAmountInputByIndex] = useState<Record<number, string>>(() => {
    const init: Record<number, string> = {}
    proposal.entries.forEach((entry, idx) => {
      init[idx] = String(entry.amount_inr)
    })
    return init
  })
  const [editingIndices, setEditingIndices] = useState<Set<number>>(() => new Set())

  function parseValidAmount(raw: string | undefined): number | null {
    if (!raw || !raw.trim()) return null
    const parsed = Number.parseInt(raw.trim(), 10)
    if (!Number.isFinite(parsed) || parsed <= 0 || parsed > MAX_KHATA_AMOUNT) {
      return null
    }
    return parsed
  }

  function toggleEdit(idx: number) {
    setEditingIndices((prev) => {
      const next = new Set(prev)
      if (next.has(idx)) {
        next.delete(idx)
      } else {
        next.add(idx)
      }
      return next
    })
  }

  const allValid = proposal.entries.every(
    (_entry, idx) => parseValidAmount(amountInputByIndex[idx]) !== null,
  )

  async function handleConfirmClick() {
    if (!allValid || isConfirming) return
    const overrides: Array<{ index: number; amount_inr: number }> = []
    proposal.entries.forEach((entry, idx) => {
      const nextAmt = parseValidAmount(amountInputByIndex[idx])
      if (nextAmt !== null && nextAmt !== entry.amount_inr) {
        overrides.push({ index: idx, amount_inr: nextAmt })
      }
    })
    await onConfirm(proposal.proposal_id, overrides)
  }

  return (
    <motion.div
      className="family-confirm-card"
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.18 }}
      role="region"
      aria-label="Confirm khata ledger entries"
    >
      <div className="doc-proposal-header">
        <div className="doc-proposal-title-row">
          <ReceiptText size={15} strokeWidth={2} className="briefing-icon" />
          <h3 className="doc-proposal-heading">Confirm khata before saving</h3>
        </div>
        <button
          type="button"
          className="banner-dismiss"
          onClick={() => void onCancel(proposal.proposal_id)}
          disabled={isConfirming}
          aria-label="Cancel khata proposal"
        >
          <X size={15} strokeWidth={2} />
        </button>
      </div>

      <p className="proposal-transcript">Heard: &ldquo;{proposal.transcript}&rdquo;</p>

      {proposal.saved_tasks_count > 0 && (
        <p className="khata-mixed-note" role="status">
          {proposal.saved_tasks_count}{' '}
          {proposal.saved_tasks_count === 1 ? 'task already saved' : 'tasks already saved'} to your
          board. Review the khata {proposal.entries.length === 1 ? 'entry' : 'entries'} below before
          saving to your ledger.
        </p>
      )}

      <div className="family-confirm-list">
        {proposal.entries.map((entry, idx) => {
          const rawInput = amountInputByIndex[idx] ?? String(entry.amount_inr)
          const parsedAmt = parseValidAmount(rawInput)
          const displayAmt = parsedAmt ?? entry.amount_inr
          const isEditing = editingIndices.has(idx)
          const isInvalid = parsedAmt === null

          return (
            <div key={`${entry.kind}-${idx}`} className="family-confirm-row">
              <div className="family-confirm-line">
                <span className="family-confirm-main">
                  <strong>{formatKhataPlainLabel(entry.kind, displayAmt, entry.party_name)}</strong>
                  {entry.note ? <span className="khata-confirm-note"> · {entry.note}</span> : null}
                </span>
                <button
                  type="button"
                  className="translate-toggle-btn"
                  onClick={() => toggleEdit(idx)}
                  disabled={isConfirming}
                >
                  <Edit3 size={12} strokeWidth={2} />
                  <span>{isEditing ? 'Done editing' : 'Edit amount'}</span>
                </button>
              </div>

              {isEditing && (
                <div className="family-confirm-picker">
                  <label className="form-label-inline" htmlFor={`khata-amount-${idx}`}>
                    Amount (₹):
                  </label>
                  <input
                    id={`khata-amount-${idx}`}
                    type="number"
                    inputMode="numeric"
                    min={1}
                    max={MAX_KHATA_AMOUNT}
                    step={1}
                    className="form-control compact khata-amount-input"
                    value={rawInput}
                    onChange={(e) => {
                      const val = e.target.value
                      setAmountInputByIndex((prev) => ({
                        ...prev,
                        [idx]: val,
                      }))
                    }}
                    disabled={isConfirming}
                  />
                  {isInvalid && (
                    <span className="khata-amount-error">Enter a whole rupee amount above 0.</span>
                  )}
                </div>
              )}
            </div>
          )
        })}
      </div>

      <div className="doc-proposal-actions">
        <button
          type="button"
          className="briefing-button compact-btn"
          onClick={() => void handleConfirmClick()}
          disabled={isConfirming || !allValid}
        >
          {isConfirming ? (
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
          onClick={() => void onCancel(proposal.proposal_id)}
          disabled={isConfirming}
        >
          Cancel
        </button>
      </div>
    </motion.div>
  )
}

interface FamilyConfirmCardProps {
  proposal: FamilyCaptureProposal
  familyMembers: FamilyMember[]
  isConfirming: boolean
  onConfirm: (
    proposalId: string,
    overrides: Array<{ index: number; assignee_member_id: number | null }>,
  ) => Promise<void>
  onCancel: (proposalId: string) => Promise<void>
}

function FamilyConfirmCard({
  proposal,
  familyMembers,
  isConfirming,
  onConfirm,
  onCancel,
}: FamilyConfirmCardProps) {
  const [assigneeByIndex, setAssigneeByIndex] = useState<Record<number, number | null>>(() => {
    const init: Record<number, number | null> = {}
    proposal.tasks.forEach((t, idx) => {
      init[idx] = t.assignee_member_id
    })
    return init
  })
  const [editingIndices, setEditingIndices] = useState<Set<number>>(() => {
    const set = new Set<number>()
    proposal.tasks.forEach((t, idx) => {
      if (t.needs_assignee_choice) {
        set.add(idx)
      }
    })
    return set
  })

  const memberById = new Map<number, FamilyMember>(familyMembers.map((m) => [m.id, m]))

  function toggleEdit(idx: number) {
    setEditingIndices((prev) => {
      const next = new Set(prev)
      if (next.has(idx)) {
        next.delete(idx)
      } else {
        next.add(idx)
      }
      return next
    })
  }

  async function handleConfirmClick() {
    const overrides = proposal.tasks.map((_t, idx) => ({
      index: idx,
      assignee_member_id: assigneeByIndex[idx] ?? null,
    }))
    await onConfirm(proposal.proposal_id, overrides)
  }

  return (
    <motion.div
      className="family-confirm-card"
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.18 }}
      role="region"
      aria-label="Confirm family task assignment"
    >
      <div className="doc-proposal-header">
        <div className="doc-proposal-title-row">
          <Users size={15} strokeWidth={2} className="briefing-icon" />
          <h3 className="doc-proposal-heading">Confirm before saving</h3>
        </div>
        <button
          type="button"
          className="banner-dismiss"
          onClick={() => void onCancel(proposal.proposal_id)}
          disabled={isConfirming}
          aria-label="Cancel family task proposal"
        >
          <X size={15} strokeWidth={2} />
        </button>
      </div>

      <p className="proposal-transcript">Heard: &ldquo;{proposal.transcript}&rdquo;</p>

      <div className="family-confirm-list">
        {proposal.tasks.map((t, idx) => {
          const chosenId = assigneeByIndex[idx] ?? null
          const chosenMember = chosenId !== null ? (memberById.get(chosenId) ?? null) : null
          const isEditing = editingIndices.has(idx)
          const assigneeDisplay = chosenMember
            ? chosenMember.name
            : t.needs_assignee_choice && t.assignee_name
              ? `Pick member (${t.assignee_name} not found)`
              : 'Unassigned'

          return (
            <div key={`${t.title}-${idx}`} className="family-confirm-row">
              <div className="family-confirm-line">
                <span className="family-confirm-main">
                  Task: <strong>{t.title}</strong> → <strong>{assigneeDisplay}</strong> ·{' '}
                  {WHEN_LABELS[t.when]}
                </span>
                {!t.needs_assignee_choice && (
                  <button
                    type="button"
                    className="translate-toggle-btn"
                    onClick={() => toggleEdit(idx)}
                    disabled={isConfirming}
                  >
                    <Edit3 size={12} strokeWidth={2} />
                    <span>{isEditing ? 'Done editing' : 'Edit assignee'}</span>
                  </button>
                )}
              </div>

              {t.needs_assignee_choice && t.assignee_name && chosenId === null && (
                <p className="family-confirm-unknown">
                  &ldquo;{t.assignee_name}&rdquo; isn&apos;t in your family list — pick who should
                  take this or leave it unassigned.
                </p>
              )}

              {isEditing && (
                <div className="family-confirm-picker">
                  <label className="form-label-inline" htmlFor={`confirm-assignee-${idx}`}>
                    Assign to:
                  </label>
                  <select
                    id={`confirm-assignee-${idx}`}
                    className="form-control compact"
                    value={chosenId === null ? '' : String(chosenId)}
                    onChange={(e) => {
                      const val = e.target.value
                      setAssigneeByIndex((prev) => ({
                        ...prev,
                        [idx]: val ? Number.parseInt(val, 10) : null,
                      }))
                    }}
                    disabled={isConfirming}
                  >
                    <option value="">Leave unassigned (I&apos;ll do it)</option>
                    {familyMembers.map((m) => (
                      <option key={m.id} value={String(m.id)}>
                        {m.name} ({FAMILY_ROLE_LABELS[m.role]})
                      </option>
                    ))}
                  </select>
                </div>
              )}
            </div>
          )
        })}

        {proposal.grocery_items.length > 0 && (
          <p className="family-confirm-groceries">
            Also adds to grocery list:{' '}
            <strong>
              {proposal.grocery_items
                .map((g) => (g.quantity_text ? `${g.name} (${g.quantity_text})` : g.name))
                .join(', ')}
            </strong>
          </p>
        )}
      </div>

      <div className="doc-proposal-actions">
        <button
          type="button"
          className="briefing-button compact-btn"
          onClick={() => void handleConfirmClick()}
          disabled={isConfirming}
        >
          {isConfirming ? (
            <>
              <Loader2 className="icon-spin" size={13} strokeWidth={2} />
              <span>Saving...</span>
            </>
          ) : (
            <>
              <Check size={13} strokeWidth={2.4} />
              <span>Confirm</span>
            </>
          )}
        </button>
        <button
          type="button"
          className="subtle-action-button"
          onClick={() => void onCancel(proposal.proposal_id)}
          disabled={isConfirming}
        >
          Cancel
        </button>
      </div>
    </motion.div>
  )
}

interface LastCapture {
  transcript: string
  languageCode: string | null
  confirmationText: string
  hasAudio: boolean
  fallbackUsed: boolean
  ttsWarning: string | null
  intentLabel: string | null
  unmatchedAssignees: string[]
  source: 'voice' | 'text'
}

interface CaptureDockProps {
  profileId: string
  profileKind: ProfileKind
  businessType: string
  familyMembers?: FamilyMember[]
  pendingFamilyProposal?: FamilyCaptureProposal | null
  isConfirmingFamilyProposal?: boolean
  pendingKhataProposal?: KhataCaptureProposal | null
  isConfirmingKhataProposal?: boolean
  isStarting?: boolean
  isRecording: boolean
  isProcessing: boolean
  elapsedMs: number
  lastCapture: LastCapture | null
  isPlayingConfirmation: boolean
  autoplayBlocked: boolean
  onStartRecording: () => void
  onStopRecording: () => void
  onSubmitText: (text: string) => Promise<void>
  onReplayConfirmation: () => void
  onDocumentSaved: (result: DocumentConfirmResponse) => Promise<void>
  onConfirmFamilyProposal?: (
    proposalId: string,
    overrides: Array<{ index: number; assignee_member_id: number | null }>,
  ) => Promise<void>
  onCancelFamilyProposal?: (proposalId: string) => Promise<void>
  onConfirmKhataProposal?: (
    proposalId: string,
    overrides: Array<{ index: number; amount_inr: number }>,
  ) => Promise<void>
  onCancelKhataProposal?: (proposalId: string) => Promise<void>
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
  familyMembers = [],
  pendingFamilyProposal = null,
  isConfirmingFamilyProposal = false,
  pendingKhataProposal = null,
  isConfirmingKhataProposal = false,
  isStarting = false,
  isRecording,
  isProcessing,
  elapsedMs,
  lastCapture,
  isPlayingConfirmation,
  autoplayBlocked,
  onStartRecording,
  onStopRecording,
  onSubmitText,
  onReplayConfirmation,
  onDocumentSaved,
  onConfirmFamilyProposal,
  onCancelFamilyProposal,
  onConfirmKhataProposal,
  onCancelKhataProposal,
}: CaptureDockProps) {
  const [captureMode, setCaptureMode] = useState<'voice' | 'type' | 'bill'>('voice')
  const [isDraggingFile, setIsDraggingFile] = useState(false)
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
  const orbState: VoiceOrbState = isProcessing
    ? 'processing'
    : isRecording
      ? 'listening'
      : isPlayingConfirmation
        ? 'speaking'
        : 'idle'

  const placeholder =
    profileKind === 'business'
      ? businessType === 'jewellery'
        ? 'Speak or type tasks & khata — e.g. ivvala 5000 sales ayyayi, Ramesh ki 2000 udhaar, repu 9 ki karigar call'
        : 'Speak or type tasks & khata — e.g. ivvala 5000 sales ayyayi, Ramesh ki 2000 udhaar, repu stock order'
      : profileKind === 'family'
        ? 'Speak or type tasks, members & groceries — e.g. amma ki daily morning 8 ki medicine reminder, palak & milk add cheyyi'
        : 'Or type a quick rambl — e.g. repu morning 9 ki referee ki mail cheyyali, ivvala evening 6 ki lab commit'

  async function handleTextSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const trimmed = noteText.trim()
    if (!trimmed || isProcessing || isRecording) return
    setNoteText('')
    await onSubmitText(trimmed)
  }

  async function processDocumentFile(picked: File) {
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

  async function handleDocumentFileChange(event: ChangeEvent<HTMLInputElement>) {
    const picked = event.target.files?.[0]
    event.target.value = ''
    if (!picked) return
    await processDocumentFile(picked)
  }

  function handleDropzoneDragOver(event: DragEvent<HTMLButtonElement>) {
    event.preventDefault()
    if (!isScanningDoc && !isRecording && !isProcessing) {
      setIsDraggingFile(true)
    }
  }

  function handleDropzoneDragLeave() {
    setIsDraggingFile(false)
  }

  function handleDropzoneDrop(event: DragEvent<HTMLButtonElement>) {
    event.preventDefault()
    setIsDraggingFile(false)
    if (isScanningDoc || isRecording || isProcessing) return
    const dropped = event.dataTransfer.files?.[0]
    if (dropped) {
      void processDocumentFile(dropped)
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
    <section id="capture-dock" className="capture-dock" aria-label="Voice and text task capture">
      {/* Studio Mode Segmented Control */}
      <div className="capture-studio-head">
        <span className="eyebrow-tag">Capture studio</span>
        <div className="segmented-control" role="tablist" aria-label="Capture input mode">
          <button
            type="button"
            role="tab"
            aria-selected={captureMode === 'voice'}
            className={`segmented-pill ${captureMode === 'voice' ? 'is-active' : ''}`}
            onClick={() => setCaptureMode('voice')}
            disabled={isRecording}
          >
            <Mic size={14} strokeWidth={1.6} />
            <span>Voice</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={captureMode === 'type'}
            className={`segmented-pill ${captureMode === 'type' ? 'is-active' : ''}`}
            onClick={() => setCaptureMode('type')}
            disabled={isRecording}
          >
            <PenLine size={14} strokeWidth={1.6} />
            <span>Type</span>
          </button>
          {canScanDocuments && (
            <button
              type="button"
              role="tab"
              aria-selected={captureMode === 'bill'}
              className={`segmented-pill ${captureMode === 'bill' ? 'is-active' : ''}`}
              onClick={() => setCaptureMode('bill')}
              disabled={isRecording}
            >
              <FileUp size={14} strokeWidth={1.6} />
              <span>Bill / PDF</span>
            </button>
          )}
        </div>
      </div>

      {/* Hidden file input always mounted for sidebar Quick Action + Bill dropzone */}
      {canScanDocuments && (
        <input
          id="bill-upload-input"
          ref={fileInputRef}
          type="file"
          accept=".pdf,image/png,image/jpeg,image/tiff"
          className="sr-only"
          onChange={(e) => void handleDocumentFileChange(e)}
          disabled={isScanningDoc || isRecording || isProcessing}
        />
      )}

      {/* Voice Mode Primary Disc */}
      {(captureMode === 'voice' || isStarting || isRecording || isProcessing) && (
        <div className="capture-primary">
          <VoiceOrb
            state={orbState}
            size="md"
            disabled={isProcessing || isStarting}
            onClick={isRecording ? onStopRecording : onStartRecording}
            showProcessingStages
            stageLabels={['Listening', 'Sorting', 'Saving']}
            ariaLabel={
              isRecording
                ? 'Stop recording and sort tasks'
                : isStarting
                  ? 'Starting microphone'
                  : isProcessing
                    ? 'Sorting your voice note'
                    : 'Start voice recording'
            }
          />

          <div className="record-meta">
            <div className="record-status-line">
              {isRecording && <span className="rec-tag">REC</span>}
              <span className="record-status-text">
                {isRecording
                  ? 'Listening — tap disc to sort'
                  : isStarting
                    ? 'Starting microphone...'
                    : isProcessing
                      ? 'Sorting your rambl...'
                      : isPlayingConfirmation
                        ? 'Speaking your confirmation...'
                        : profileKind === 'business'
                          ? 'Tap the disc to speak tasks or khata entries'
                          : 'Tap the disc to speak in your language mix'}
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
              <button
                type="button"
                className="doc-upload-button"
                onClick={() => setCaptureMode('bill')}
                disabled={isScanningDoc || isRecording || isProcessing}
              >
                {isScanningDoc ? (
                  <>
                    <Loader2 className="icon-spin" size={15} strokeWidth={1.7} />
                    <span>Scanning...</span>
                  </>
                ) : (
                  <>
                    <FileUp size={15} strokeWidth={1.6} />
                    <span>Add from bill/notice</span>
                  </>
                )}
              </button>
              <span className="doc-upload-hint">PDF, PNG, JPEG · up to 5 MB</span>
            </div>
          )}
        </div>
      )}

      {/* Bill / Document Dashed Dropzone */}
      {canScanDocuments && captureMode === 'bill' && !isRecording && (
        <button
          type="button"
          className={`doc-dropzone ${isDraggingFile ? 'is-dragging' : ''}`}
          onClick={() => fileInputRef.current?.click()}
          onDragOver={handleDropzoneDragOver}
          onDragLeave={handleDropzoneDragLeave}
          onDrop={handleDropzoneDrop}
          disabled={isScanningDoc || isProcessing}
        >
          <span className="pastel-chip is-blue">
            {isScanningDoc ? (
              <Loader2 className="icon-spin" size={18} strokeWidth={1.7} />
            ) : (
              <FileUp size={18} strokeWidth={1.6} />
            )}
          </span>
          <p className="doc-dropzone-title">
            {isScanningDoc
              ? 'Extracting vendor, amount, and dates...'
              : 'Drop a bill, receipt, or notice here, or click to browse'}
          </p>
          <p className="doc-dropzone-sub">
            PDF, PNG, JPEG, or TIFF · up to 5 MB · Review card before saving
          </p>
        </button>
      )}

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
          <span className="toast-check-chip" aria-hidden="true">
            <Check size={12} strokeWidth={2.8} />
          </span>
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

      <form
        className={captureMode === 'type' ? 'capture-textarea-wrap' : 'text-fallback-form'}
        onSubmit={handleTextSubmit}
      >
        <label htmlFor="rambl-text-input" className="sr-only">
          Type a note if you cannot use the microphone
        </label>
        {captureMode === 'type' ? (
          <>
            <textarea
              id="rambl-text-input"
              className="studio-textarea"
              value={noteText}
              onChange={(e) => setNoteText(e.target.value)}
              placeholder={placeholder}
              maxLength={2000}
              disabled={isProcessing || isRecording}
            />
            <div className="studio-textarea-footer">
              <span className="studio-meta-hint">
                {noteText.length}/2000 · Type in any of 11 Indian languages or everyday mix
              </span>
              <button
                type="submit"
                className="briefing-button"
                disabled={!noteText.trim() || isProcessing || isRecording}
              >
                <span>Sort rambl</span>
                <ArrowRight size={15} strokeWidth={1.8} />
              </button>
            </div>
          </>
        ) : (
          <>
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
              className="briefing-button compact-btn"
              disabled={!noteText.trim() || isProcessing || isRecording}
            >
              <span>Sort</span>
              <ArrowRight size={14} strokeWidth={1.8} />
            </button>
          </>
        )}
      </form>

      {pendingFamilyProposal && onConfirmFamilyProposal && onCancelFamilyProposal && (
        <FamilyConfirmCard
          key={pendingFamilyProposal.proposal_id}
          proposal={pendingFamilyProposal}
          familyMembers={familyMembers}
          isConfirming={isConfirmingFamilyProposal}
          onConfirm={onConfirmFamilyProposal}
          onCancel={onCancelFamilyProposal}
        />
      )}

      {pendingKhataProposal && onConfirmKhataProposal && onCancelKhataProposal && (
        <KhataConfirmCard
          key={pendingKhataProposal.proposal_id}
          proposal={pendingKhataProposal}
          isConfirming={isConfirmingKhataProposal}
          onConfirm={onConfirmKhataProposal}
          onCancel={onCancelKhataProposal}
        />
      )}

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
            {lastCapture.unmatchedAssignees.length > 0 && (
              <span className="confirmation-warning">
                Not in family members (left unassigned): {lastCapture.unmatchedAssignees.join(', ')}
              </span>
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
