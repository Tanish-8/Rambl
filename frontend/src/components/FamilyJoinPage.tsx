import { useEffect, useState, type FormEvent } from 'react'
import { AlertCircle, ArrowRight, Loader2, UserPlus, Users } from 'lucide-react'
import { ApiRequestError, joinFamilyInvite, lookupFamilyInvite } from '../api'
import type {
  FamilyInviteJoinResponse,
  FamilyInviteLookupResponse,
  FamilyRole,
} from '../types'
import { FAMILY_ROLE_LABELS, FAMILY_ROLE_OPTIONS, getMemberInitials } from '../utils/family'

interface FamilyJoinPageProps {
  token: string
  onJoined: (result: FamilyInviteJoinResponse) => void
  onCancelToHome: () => void
}

export default function FamilyJoinPage({ token, onJoined, onCancelToHome }: FamilyJoinPageProps) {
  const [status, setStatus] = useState<'loading' | 'ready' | 'error'>('loading')
  const [errorMessage, setErrorMessage] = useState<string | null>(null)
  const [inviteInfo, setInviteInfo] = useState<FamilyInviteLookupResponse | null>(null)

  const [isJoining, setIsJoining] = useState(false)
  const [showAddSelf, setShowAddSelf] = useState(false)
  const [selfName, setSelfName] = useState('')
  const [selfRole, setSelfRole] = useState<FamilyRole>('dad')

  useEffect(() => {
    let cancelled = false

    async function load() {
      try {
        const data = await lookupFamilyInvite(token)
        if (!cancelled) {
          setInviteInfo(data)
          setShowAddSelf(data.members.length === 0)
          setStatus('ready')
        }
      } catch (err) {
        if (!cancelled) {
          const msg =
            err instanceof ApiRequestError
              ? err.message
              : 'This family invite link is invalid, expired, or has been revoked.'
          setErrorMessage(msg)
          setStatus('error')
        }
      }
    }

    void load()
    return () => {
      cancelled = true
    }
  }, [token])

  async function handleJoinExisting(memberId: number) {
    if (isJoining) return
    setErrorMessage(null)
    setIsJoining(true)
    try {
      const result = await joinFamilyInvite(token, { member_id: memberId })
      onJoined(result)
    } catch (err) {
      setErrorMessage(
        err instanceof ApiRequestError ? err.message : 'Could not join this family space.',
      )
    } finally {
      setIsJoining(false)
    }
  }

  async function handleJoinNew(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const trimmed = selfName.trim()
    if (!trimmed || isJoining) return
    setErrorMessage(null)
    setIsJoining(true)
    try {
      const result = await joinFamilyInvite(token, { name: trimmed, role: selfRole })
      onJoined(result)
    } catch (err) {
      setErrorMessage(
        err instanceof ApiRequestError ? err.message : 'Could not join this family space.',
      )
    } finally {
      setIsJoining(false)
    }
  }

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

        <button type="button" className="subtle-action-button" onClick={onCancelToHome}>
          Open Rambl
        </button>
      </header>

      <main className="onboarding-main">
        {status === 'loading' ? (
          <div className="boot-card">
            <Loader2 className="icon-spin" size={20} strokeWidth={2} />
            <p className="boot-caption">Checking family invite link...</p>
          </div>
        ) : status === 'error' || !inviteInfo ? (
          <div className="boot-card" role="alert">
            <div className="brand-row">
              <AlertCircle size={18} strokeWidth={2} className="error-icon" />
              <h2 className="admin-title">Invite link unavailable</h2>
            </div>
            <p className="boot-error-text">
              {errorMessage ?? 'This family invite link is invalid, expired, or has been revoked.'}
            </p>
            <button type="button" className="briefing-button" onClick={onCancelToHome}>
              <span>Go to Rambl</span>
              <ArrowRight size={14} strokeWidth={2} />
            </button>
          </div>
        ) : (
          <section className="onboarding-stage" aria-label="Join family space">
            <div className="onboarding-copy">
              <span className="eyebrow-tag">
                <Users size={12} strokeWidth={2.2} /> Family invite
              </span>
              <h2 className="onboarding-heading">Join {inviteInfo.family_name}</h2>
              <p className="onboarding-subcopy">
                Tap who you are to join. No login needed.
              </p>
            </div>

            {errorMessage && (
              <div className="error-banner" role="alert">
                <AlertCircle size={16} strokeWidth={2} className="error-icon" />
                <p className="error-text">{errorMessage}</p>
              </div>
            )}

            {inviteInfo.members.length > 0 && (
              <div className="join-member-grid">
                {inviteInfo.members.map((member) => {
                  const isClaimed = Boolean(member.claimed)
                  const roleLabel = FAMILY_ROLE_LABELS[member.role]
                  return (
                    <button
                      key={member.id}
                      type="button"
                      className={`join-member-card ${isClaimed ? 'is-claimed' : ''}`}
                      onClick={() => void handleJoinExisting(member.id)}
                      disabled={isJoining || isClaimed}
                      aria-disabled={isClaimed}
                    >
                      <span className="join-member-avatar" aria-hidden="true">
                        {getMemberInitials(member.name)}
                      </span>
                      <div className="join-member-info">
                        <span className="join-member-role-primary">
                          {isClaimed ? `${roleLabel} — already joined` : roleLabel}
                        </span>
                        <span className="join-member-name-sub">{member.name}</span>
                      </div>
                      {!isClaimed && (
                        <ArrowRight size={15} strokeWidth={2} className="join-member-arrow" />
                      )}
                    </button>
                  )
                })}
              </div>
            )}

            {inviteInfo.can_add_member && (
              <div className="admin-card">
                {!showAddSelf ? (
                  <button
                    type="button"
                    className="inline-text-link"
                    onClick={() => setShowAddSelf(true)}
                  >
                    Not listed above? Add yourself to {inviteInfo.family_name}
                  </button>
                ) : (
                  <form className="join-self-form" onSubmit={handleJoinNew}>
                    <div className="admin-card-header">
                      <h3 className="admin-card-title">
                        <UserPlus size={15} strokeWidth={2} /> Add yourself
                      </h3>
                    </div>
                    <div className="admin-form-grid">
                      <label className="form-field">
                        <span>Your name *</span>
                        <input
                          type="text"
                          className="form-control"
                          value={selfName}
                          onChange={(e) => setSelfName(e.target.value)}
                          placeholder="e.g. Dad, Mom, Tanish"
                          maxLength={60}
                          required
                          disabled={isJoining}
                        />
                      </label>
                      <label className="form-field">
                        <span>Role</span>
                        <select
                          className="form-control"
                          value={selfRole}
                          onChange={(e) => setSelfRole(e.target.value as FamilyRole)}
                          disabled={isJoining}
                        >
                          {FAMILY_ROLE_OPTIONS.map((opt) => (
                            <option key={opt.value} value={opt.value}>
                              {opt.label}
                            </option>
                          ))}
                        </select>
                      </label>
                    </div>
                    <div className="admin-form-footer">
                      <button
                        type="submit"
                        className="briefing-button"
                        disabled={!selfName.trim() || isJoining}
                      >
                        {isJoining ? 'Joining...' : `Join ${inviteInfo.family_name}`}
                      </button>
                    </div>
                  </form>
                )}
              </div>
            )}
          </section>
        )}
      </main>
    </div>
  )
}
