import { useState, type FormEvent } from 'react'
import {
  BookOpen,
  Check,
  Copy,
  MessageSquareText,
  Plus,
  Trash2,
  X,
} from 'lucide-react'
import type {
  DuesReminderDraftResponse,
  LedgerEntry,
  LedgerKind,
  LedgerSummary,
} from '../types'
import { formatFetchedTime } from '../utils/time'

interface KhataPanelProps {
  profileName: string
  entries: LedgerEntry[]
  summary: LedgerSummary
  isLoading: boolean
  onAddEntry: (payload: {
    kind: LedgerKind
    amount_inr: number
    party_name?: string | null
    note?: string
  }) => Promise<void>
  onDeleteEntry: (entryId: number) => Promise<void>
  onDraftReminder: (partyName: string) => Promise<DuesReminderDraftResponse | null>
}

const KIND_LABELS: Record<LedgerKind, string> = {
  sale: 'Sale',
  expense: 'Expense',
  udhaar_given: 'Udhaar given',
  udhaar_received: 'Udhaar received',
}

function formatInr(amount: number): string {
  return `₹${amount.toLocaleString('en-IN')}`
}

export function KhataPanel({
  profileName,
  entries,
  summary,
  isLoading,
  onAddEntry,
  onDeleteEntry,
  onDraftReminder,
}: KhataPanelProps) {
  const [showAddForm, setShowAddForm] = useState(false)
  const [kind, setKind] = useState<LedgerKind>('sale')
  const [amountText, setAmountText] = useState('')
  const [partyName, setPartyName] = useState('')
  const [note, setNote] = useState('')
  const [isSaving, setIsSaving] = useState(false)

  const [activeDraft, setActiveDraft] = useState<DuesReminderDraftResponse | null>(null)
  const [draftLoadingParty, setDraftLoadingParty] = useState<string | null>(null)
  const [copiedDraft, setCopiedDraft] = useState(false)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const amount = Number.parseInt(amountText.trim(), 10)
    if (!Number.isFinite(amount) || amount <= 0) return
    setIsSaving(true)
    try {
      await onAddEntry({
        kind,
        amount_inr: amount,
        party_name: partyName.trim() || null,
        note: note.trim(),
      })
      setAmountText('')
      setPartyName('')
      setNote('')
      setShowAddForm(false)
    } finally {
      setIsSaving(false)
    }
  }

  async function handleDraftClick(party: string) {
    setDraftLoadingParty(party)
    setCopiedDraft(false)
    try {
      const draft = await onDraftReminder(party)
      if (draft) {
        setActiveDraft(draft)
      }
    } finally {
      setDraftLoadingParty(null)
    }
  }

  async function handleCopyDraft() {
    if (!activeDraft) return
    try {
      await navigator.clipboard.writeText(activeDraft.draft_text)
      setCopiedDraft(true)
      window.setTimeout(() => setCopiedDraft(false), 2000)
    } catch {
      // Clipboard API may be unavailable in insecure contexts.
    }
  }

  return (
    <section id="khata-section" className="khata-panel" aria-label={`Khata ledger for ${profileName}`}>
      <header className="khata-header">
        <div className="khata-title-group">
          <BookOpen size={16} strokeWidth={2} className="briefing-icon" />
          <h2 className="briefing-heading">Khata</h2>
          <span className="briefing-profile-tag">Speak sales, expenses, or udhaar above</span>
        </div>

        <button
          type="button"
          className="subtle-action-button"
          onClick={() => setShowAddForm((prev) => !prev)}
        >
          {showAddForm ? (
            <>
              <X size={13} strokeWidth={2} />
              <span>Cancel</span>
            </>
          ) : (
            <>
              <Plus size={13} strokeWidth={2} />
              <span>Add entry</span>
            </>
          )}
        </button>
      </header>

      <div className="khata-metrics-grid">
        <div className="khata-metric">
          <span className="khata-metric-label">Today sales</span>
          <span className="khata-metric-value">{formatInr(summary.today_sales_inr)}</span>
        </div>
        <div className="khata-metric">
          <span className="khata-metric-label">Today expenses</span>
          <span className="khata-metric-value">{formatInr(summary.today_expenses_inr)}</span>
        </div>
        <div className="khata-metric">
          <span className="khata-metric-label">Udhaar outstanding</span>
          <span className="khata-metric-value is-accent">
            {formatInr(summary.total_udhaar_outstanding_inr)}
          </span>
        </div>
      </div>

      {showAddForm && (
        <form className="khata-form" onSubmit={handleSubmit}>
          <select
            className="form-control"
            value={kind}
            onChange={(e) => setKind(e.target.value as LedgerKind)}
            aria-label="Entry type"
          >
            <option value="sale">Sale</option>
            <option value="expense">Expense</option>
            <option value="udhaar_given">Udhaar given</option>
            <option value="udhaar_received">Udhaar received</option>
          </select>
          <input
            type="number"
            min={1}
            max={100000000}
            className="form-control"
            placeholder="Amount (INR)"
            value={amountText}
            onChange={(e) => setAmountText(e.target.value)}
            required
          />
          <input
            type="text"
            className="form-control"
            placeholder="Party name (optional)"
            value={partyName}
            onChange={(e) => setPartyName(e.target.value)}
            maxLength={80}
          />
          <input
            type="text"
            className="form-control"
            placeholder="Note (optional)"
            value={note}
            onChange={(e) => setNote(e.target.value)}
            maxLength={200}
          />
          <button
            type="submit"
            className="text-submit-button"
            disabled={isSaving || !amountText.trim()}
          >
            {isSaving ? 'Saving...' : 'Save'}
          </button>
        </form>
      )}

      {summary.udhaar_by_party.length > 0 && (
        <div className="khata-subsection">
          <h3 className="khata-subheading">Udhaar by party</h3>
          <ul className="khata-party-list">
            {summary.udhaar_by_party.map((party) => (
              <li key={party.party_name} className="khata-party-row">
                <span className="khata-party-name">{party.party_name}</span>
                <span className="khata-party-amount">{formatInr(party.outstanding_inr)}</span>
                <button
                  type="button"
                  className="replay-chip"
                  onClick={() => void handleDraftClick(party.party_name)}
                  disabled={draftLoadingParty === party.party_name}
                >
                  <MessageSquareText size={12} strokeWidth={2} />
                  <span>
                    {draftLoadingParty === party.party_name ? 'Drafting...' : 'Draft reminder'}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}

      {activeDraft && (
        <div className="dues-draft-box">
          <div className="dues-draft-header">
            <span className="khata-subheading">
              Dues reminder draft — {activeDraft.party_name} ({formatInr(activeDraft.outstanding_inr)})
            </span>
            <div className="briefing-header-actions">
              <button
                type="button"
                className="replay-chip"
                onClick={() => void handleCopyDraft()}
              >
                {copiedDraft ? (
                  <>
                    <Check size={12} strokeWidth={2.2} />
                    <span>Copied</span>
                  </>
                ) : (
                  <>
                    <Copy size={12} strokeWidth={2} />
                    <span>Copy text</span>
                  </>
                )}
              </button>
              <button
                type="button"
                className="banner-dismiss"
                onClick={() => setActiveDraft(null)}
                aria-label="Close reminder draft"
              >
                <X size={14} strokeWidth={2} />
              </button>
            </div>
          </div>
          <p className="dues-draft-text">{activeDraft.draft_text}</p>
        </div>
      )}

      <div className="khata-subsection">
        <h3 className="khata-subheading">Recent entries</h3>
        {isLoading ? (
          <div className="task-skeleton short" />
        ) : entries.length === 0 ? (
          <p className="khata-empty">
            No khata entries yet for {profileName} — just rambl sales, expenses, or udhaar above.
          </p>
        ) : (
          <ul className="khata-entry-list">
            {entries.slice(0, 12).map((entry) => (
              <li key={entry.id} className="khata-entry-row">
                <div className="khata-entry-main">
                  <span className={`khata-kind-label kind-${entry.kind}`}>
                    {KIND_LABELS[entry.kind]}
                  </span>
                  {entry.party_name && (
                    <span className="khata-entry-party">{entry.party_name}</span>
                  )}
                  {entry.note && <span className="khata-entry-note">{entry.note}</span>}
                </div>
                <div className="khata-entry-right">
                  <span className="khata-entry-amount">{formatInr(entry.amount_inr)}</span>
                  <span className="khata-entry-time">{formatFetchedTime(entry.created_at)}</span>
                  <button
                    type="button"
                    className="task-delete"
                    onClick={() => void onDeleteEntry(entry.id)}
                    aria-label={`Delete ${KIND_LABELS[entry.kind]} entry`}
                  >
                    <Trash2 size={14} strokeWidth={1.8} />
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  )
}
