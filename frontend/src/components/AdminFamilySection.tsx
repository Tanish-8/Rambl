import { useEffect, useRef, useState, type FormEvent } from 'react'
import {
  AlertCircle,
  Check,
  Copy,
  Link2,
  Loader2,
  Plus,
  RefreshCw,
  Share2,
  ShieldOff,
  Trash2,
  UserCheck,
  Users,
} from 'lucide-react'
import {
  ApiRequestError,
  createFamilyInvite,
  createFamilyMember,
  deleteFamilyMember,
  fetchFamilyInviteStatus,
  fetchFamilyMembers,
  resetFamilyMemberClaim,
  revokeFamilyInvites,
} from '../api'
import type {
  FamilyInviteStatusResponse,
  FamilyMember,
  FamilyRole,
  Profile,
} from '../types'
import { FAMILY_ROLE_LABELS, FAMILY_ROLE_OPTIONS, getMemberInitials } from '../utils/family'
import { formatFetchedTime } from '../utils/time'

const SAVED_INVITES_STORAGE = 'rambl.familyInviteLinks'

interface SavedInviteRecord {
  joinPath: string
  expiresAt: string
}

function readSavedInviteMap(): Record<string, SavedInviteRecord> {
  try {
    const raw = window.localStorage.getItem(SAVED_INVITES_STORAGE)
    if (!raw) return {}
    const parsed = JSON.parse(raw) as unknown
    if (parsed && typeof parsed === 'object') {
      return parsed as Record<string, SavedInviteRecord>
    }
  } catch {
    // Ignore storage read issues.
  }
  return {}
}

function saveInviteLinkLocally(profileId: string, joinPath: string, expiresAt: string): void {
  try {
    const current = readSavedInviteMap()
    current[profileId] = { joinPath, expiresAt }
    window.localStorage.setItem(SAVED_INVITES_STORAGE, JSON.stringify(current))
  } catch {
    // Ignore storage write issues.
  }
}

function clearSavedInviteLocally(profileId: string): void {
  try {
    const current = readSavedInviteMap()
    delete current[profileId]
    window.localStorage.setItem(SAVED_INVITES_STORAGE, JSON.stringify(current))
  } catch {
    // Ignore storage issues.
  }
}

interface AdminFamilySectionProps {
  familyProfiles: Profile[]
  activeProfileId: string | null
  currentMemberId: number | null
  onMembersUpdated: (profileId: string, members: FamilyMember[]) => void
  onSelectDeviceMember: (profileId: string, member: FamilyMember) => void
  onError: (msg: string) => void
  onStatus: (msg: string) => void
}

export function AdminFamilySection({
  familyProfiles,
  activeProfileId,
  currentMemberId,
  onMembersUpdated,
  onSelectDeviceMember,
  onError,
  onStatus,
}: AdminFamilySectionProps) {
  const defaultId =
    familyProfiles.find((p) => p.id === activeProfileId)?.id ?? familyProfiles[0]?.id ?? ''
  const [selectedFamilyId, setSelectedFamilyId] = useState<string>(defaultId)
  const [members, setMembers] = useState<FamilyMember[]>([])
  const [inviteStatus, setInviteStatus] = useState<FamilyInviteStatusResponse | null>(null)
  const [activeJoinPath, setActiveJoinPath] = useState<string | null>(null)
  const [inviteToast, setInviteToast] = useState<string | null>(null)
  const [sectionError, setSectionError] = useState<string | null>(null)
  const [copiedInvite, setCopiedInvite] = useState(false)
  const [confirmRegenerate, setConfirmRegenerate] = useState(false)

  const [newName, setNewName] = useState('')
  const [newRole, setNewRole] = useState<FamilyRole>('dad')
  const [isAddingMember, setIsAddingMember] = useState(false)
  const [isInviteBusy, setIsInviteBusy] = useState(false)
  const [confirmIdentityId, setConfirmIdentityId] = useState<number | null>(null)

  const onMembersUpdatedRef = useRef(onMembersUpdated)
  const onErrorRef = useRef(onError)
  const onStatusRef = useRef(onStatus)

  useEffect(() => {
    onMembersUpdatedRef.current = onMembersUpdated
    onErrorRef.current = onError
    onStatusRef.current = onStatus
  }, [onMembersUpdated, onError, onStatus])

  const activeTargetId = familyProfiles.some((p) => p.id === selectedFamilyId)
    ? selectedFamilyId
    : (familyProfiles[0]?.id ?? '')

  // Depend ONLY on activeTargetId so status/toast updates in AdminPanel never wipe state
  useEffect(() => {
    if (!activeTargetId) return
    let cancelled = false

    async function load() {
      try {
        const [loadedMembers, status] = await Promise.all([
          fetchFamilyMembers(activeTargetId),
          fetchFamilyInviteStatus(activeTargetId),
        ])
        if (cancelled) return

        setMembers(loadedMembers)
        setInviteStatus(status)
        setSectionError(null)
        setConfirmRegenerate(false)

        // Restore persisted owner link while still active on the server
        const saved = readSavedInviteMap()[activeTargetId]
        if (status.has_active_invite && saved && saved.expiresAt === status.expires_at) {
          setActiveJoinPath(saved.joinPath)
        } else {
          if (!status.has_active_invite && saved) {
            clearSavedInviteLocally(activeTargetId)
          }
          setActiveJoinPath(null)
        }

        onMembersUpdatedRef.current(activeTargetId, loadedMembers)
      } catch (err) {
        if (!cancelled) {
          const msg =
            err instanceof ApiRequestError
              ? err.message
              : 'Could not load family members or invite link.'
          setSectionError(msg)
          onErrorRef.current(msg)
        }
      }
    }

    void load()
    return () => {
      cancelled = true
    }
  }, [activeTargetId])

  if (familyProfiles.length === 0 || !activeTargetId) {
    return null
  }

  const targetProfile = familyProfiles.find((p) => p.id === activeTargetId)
  const fullInviteUrl = activeJoinPath ? `${window.location.origin}${activeJoinPath}` : null
  const currentDeviceMember =
    activeTargetId === activeProfileId && currentMemberId !== null
      ? (members.find((m) => m.id === currentMemberId) ?? null)
      : null

  async function handleAddMember(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const trimmed = newName.trim()
    if (!trimmed || isAddingMember) return
    setSectionError(null)
    setIsAddingMember(true)
    try {
      const created = await createFamilyMember({
        profile_id: activeTargetId,
        name: trimmed,
        role: newRole,
      })
      const next = [...members, created]
      setMembers(next)
      onMembersUpdatedRef.current(activeTargetId, next)
      setNewName('')
      onStatusRef.current(`Added ${created.name} (${FAMILY_ROLE_LABELS[created.role]}).`)
    } catch (err) {
      const msg = err instanceof ApiRequestError ? err.message : 'Could not add family member.'
      setSectionError(msg)
      onErrorRef.current(msg)
    } finally {
      setIsAddingMember(false)
    }
  }

  async function handleDeleteMember(member: FamilyMember) {
    if (isAddingMember) return
    setSectionError(null)
    setIsAddingMember(true)
    try {
      await deleteFamilyMember(activeTargetId, member.id)
      const next = members.filter((m) => m.id !== member.id)
      setMembers(next)
      onMembersUpdatedRef.current(activeTargetId, next)
      onStatusRef.current(`Removed ${member.name}. Their tasks stay on the board as unassigned.`)
    } catch (err) {
      const msg = err instanceof ApiRequestError ? err.message : 'Could not remove family member.'
      setSectionError(msg)
      onErrorRef.current(msg)
    } finally {
      setIsAddingMember(false)
    }
  }

  async function handleResetClaim(member: FamilyMember) {
    if (isAddingMember) return
    setSectionError(null)
    setIsAddingMember(true)
    try {
      const updated = await resetFamilyMemberClaim(activeTargetId, member.id)
      const next = members.map((m) => (m.id === updated.id ? updated : m))
      setMembers(next)
      onMembersUpdatedRef.current(activeTargetId, next)
      onStatusRef.current(`Reset join claim for ${member.name}. They can join via the link again.`)
    } catch (err) {
      const msg = err instanceof ApiRequestError ? err.message : 'Could not reset member claim.'
      setSectionError(msg)
      onErrorRef.current(msg)
    } finally {
      setIsAddingMember(false)
    }
  }

  async function handleCreateOrRegenerateInvite() {
    if (isInviteBusy) return
    setSectionError(null)
    setInviteToast(null)
    setCopiedInvite(false)
    setConfirmRegenerate(false)
    setIsInviteBusy(true)
    try {
      const created = await createFamilyInvite(activeTargetId)
      const resolvedPath = created.join_path || (created.token ? `/join/${created.token}` : '')
      if (!resolvedPath) {
        throw new Error('Server did not return a valid invite link.')
      }
      saveInviteLinkLocally(activeTargetId, resolvedPath, created.expires_at)
      setActiveJoinPath(resolvedPath)
      setInviteStatus({
        profile_id: activeTargetId,
        has_active_invite: true,
        expires_at: created.expires_at,
        max_uses: created.max_uses,
        uses_count: created.uses_count,
      })
      const readyMsg = 'Invite link ready — share it with your family'
      setInviteToast(readyMsg)
      onStatusRef.current(readyMsg)
    } catch (err) {
      const msg =
        err instanceof ApiRequestError
          ? err.message
          : err instanceof Error
            ? err.message
            : 'Could not create invite link.'
      setSectionError(msg)
      onErrorRef.current(msg)
    } finally {
      setIsInviteBusy(false)
    }
  }

  async function handleRevokeInvite() {
    if (isInviteBusy) return
    setSectionError(null)
    setInviteToast(null)
    setConfirmRegenerate(false)
    setIsInviteBusy(true)
    try {
      await revokeFamilyInvites(activeTargetId)
      clearSavedInviteLocally(activeTargetId)
      setActiveJoinPath(null)
      setInviteStatus({
        profile_id: activeTargetId,
        has_active_invite: false,
        expires_at: null,
        max_uses: 12,
        uses_count: 0,
      })
      onStatusRef.current('Invite link revoked. Old links will no longer work.')
    } catch (err) {
      const msg = err instanceof ApiRequestError ? err.message : 'Could not revoke invite link.'
      setSectionError(msg)
      onErrorRef.current(msg)
    } finally {
      setIsInviteBusy(false)
    }
  }

  async function handleCopyInvite() {
    if (!fullInviteUrl) return
    try {
      await navigator.clipboard.writeText(fullInviteUrl)
      setCopiedInvite(true)
      window.setTimeout(() => setCopiedInvite(false), 2500)
    } catch {
      setSectionError('Could not copy automatically — select the link in the box and copy it.')
    }
  }

  async function handleShareInvite() {
    if (!fullInviteUrl) return
    if (typeof navigator !== 'undefined' && typeof navigator.share === 'function') {
      try {
        await navigator.share({
          title: `Join ${targetProfile?.name ?? 'our family'} on Rambl`,
          text: 'Open this link, tap who you are, and join our family space:',
          url: fullInviteUrl,
        })
        return
      } catch {
        // Cancelled or unsupported; fall back to copy.
      }
    }
    await handleCopyInvite()
  }

  return (
    <div className="admin-card">
      <div className="admin-card-header">
        <h3 className="admin-card-title">
          <Users size={15} strokeWidth={2} /> Family setup{targetProfile ? ` — ${targetProfile.name}` : ''}
        </h3>
        {familyProfiles.length > 1 && (
          <select
            className="form-control compact"
            value={activeTargetId}
            onChange={(e) => {
              setSelectedFamilyId(e.target.value)
              setInviteToast(null)
              setSectionError(null)
            }}
            aria-label="Select family space to manage"
          >
            {familyProfiles.map((fp) => (
              <option key={fp.id} value={fp.id}>
                {fp.name}
              </option>
            ))}
          </select>
        )}
      </div>

      {sectionError && (
        <div className="doc-error-box" role="alert">
          <AlertCircle size={15} strokeWidth={2} className="error-icon" />
          <p className="doc-error-text">{sectionError}</p>
        </div>
      )}

      {/* Step 1: Add your family */}
      <div className="family-step-block">
        <div className="family-step-header">
          <span className="family-step-num">1</span>
          <h4 className="family-step-title">Add your family</h4>
        </div>

        <form className="family-member-form" onSubmit={handleAddMember}>
          <input
            type="text"
            className="form-control"
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            placeholder="Name — e.g. Ramesh, Padma, Tanish"
            maxLength={60}
            disabled={isAddingMember || members.length >= 12}
          />
          <select
            className="form-control"
            value={newRole}
            onChange={(e) => setNewRole(e.target.value as FamilyRole)}
            disabled={isAddingMember || members.length >= 12}
            aria-label="Family role"
          >
            {FAMILY_ROLE_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
          <button
            type="submit"
            className="text-submit-button"
            disabled={!newName.trim() || isAddingMember || members.length >= 12}
          >
            <Plus size={14} strokeWidth={2} />
            <span>Add ({members.length}/12)</span>
          </button>
        </form>

        {members.length === 0 ? (
          <p className="khata-empty">
            No family members added yet. Add Dad, Mom, Son, or Daughter above.
          </p>
        ) : (
          <ul className="spaces-list">
            {members.map((m) => (
              <li key={m.id} className="space-row">
                <div className="space-row-top">
                  <span className="member-avatar" aria-hidden="true">
                    {getMemberInitials(m.name)}
                  </span>
                  <span className="space-name">{m.name}</span>
                  <span className="space-meta-mono">{FAMILY_ROLE_LABELS[m.role]}</span>
                  {m.claimed && <span className="active-space-marker">Joined</span>}
                </div>
                <div className="space-row-actions">
                  {m.claimed && (
                    <button
                      type="button"
                      className="subtle-action-button"
                      onClick={() => void handleResetClaim(m)}
                      disabled={isAddingMember}
                      title="Allow this member to join again on a new device"
                    >
                      <RefreshCw size={12} strokeWidth={2} />
                      <span>Reset claim</span>
                    </button>
                  )}
                  <button
                    type="button"
                    className="task-delete"
                    onClick={() => void handleDeleteMember(m)}
                    disabled={isAddingMember}
                    aria-label={`Remove ${m.name} (tasks stay unassigned)`}
                    title="Remove member (tasks stay unassigned)"
                  >
                    <Trash2 size={14} strokeWidth={1.8} />
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>

      {/* Step 2: Share the link */}
      <div className="family-step-block">
        <div className="family-step-header">
          <span className="family-step-num">2</span>
          <h4 className="family-step-title">Share the link</h4>
        </div>

        <p className="family-step-desc">
          Send this link to Dad/Mom. They open it, tap who they are, and join. No login.
        </p>

        {inviteToast && (
          <div className="invite-success-toast" role="status">
            <Check size={14} strokeWidth={2.4} />
            <span>{inviteToast}</span>
          </div>
        )}

        <div className="invite-link-box">
          <div className="invite-link-top">
            <div className="invite-link-meta">
              <span className="invite-link-title">
                <Link2 size={14} strokeWidth={2} /> Family invite link
              </span>
              <span className="space-meta-mono">
                {inviteStatus?.has_active_invite
                  ? `Active · ${inviteStatus.uses_count}/${inviteStatus.max_uses} joined · expires ${formatFetchedTime(inviteStatus.expires_at)}`
                  : 'No active invite link yet'}
              </span>
            </div>

            <div className="space-row-actions">
              {!inviteStatus?.has_active_invite ? (
                <button
                  type="button"
                  className="briefing-button compact-btn"
                  onClick={() => void handleCreateOrRegenerateInvite()}
                  disabled={isInviteBusy}
                >
                  {isInviteBusy ? (
                    <>
                      <Loader2 className="icon-spin" size={13} strokeWidth={2} />
                      <span>Creating...</span>
                    </>
                  ) : (
                    <>
                      <Link2 size={13} strokeWidth={2} />
                      <span>Create invite link</span>
                    </>
                  )}
                </button>
              ) : (
                <>
                  <button
                    type="button"
                    className="subtle-action-button"
                    onClick={() => setConfirmRegenerate((prev) => !prev)}
                    disabled={isInviteBusy}
                  >
                    <RefreshCw size={13} strokeWidth={2} />
                    <span>Regenerate</span>
                  </button>
                  <button
                    type="button"
                    className="reminder-action-clear"
                    onClick={() => void handleRevokeInvite()}
                    disabled={isInviteBusy}
                  >
                    <ShieldOff size={12} strokeWidth={2} /> Revoke
                  </button>
                </>
              )}
            </div>
          </div>

          {confirmRegenerate && (
            <div className="switch-confirm-box" role="region" aria-label="Confirm regenerate link">
              <p className="switch-confirm-text">
                Replace the current invite link? Anyone with the old link won&apos;t be able to
                join.
              </p>
              <div className="switch-confirm-actions">
                <button
                  type="button"
                  className="briefing-button compact-btn"
                  onClick={() => void handleCreateOrRegenerateInvite()}
                  disabled={isInviteBusy}
                >
                  {isInviteBusy ? 'Replacing...' : 'Yes, replace link'}
                </button>
                <button
                  type="button"
                  className="subtle-action-button"
                  onClick={() => setConfirmRegenerate(false)}
                  disabled={isInviteBusy}
                >
                  Cancel
                </button>
              </div>
            </div>
          )}

          {fullInviteUrl ? (
            <div className="invite-url-row">
              <input
                type="text"
                readOnly
                className="invite-url-input"
                value={fullInviteUrl}
                aria-label="Family invite link"
                onFocus={(e) => e.currentTarget.select()}
                onClick={(e) => e.currentTarget.select()}
              />
              <div className="space-row-actions">
                <button
                  type="button"
                  className="briefing-button compact-btn"
                  onClick={() => void handleCopyInvite()}
                >
                  {copiedInvite ? (
                    <Check size={13} strokeWidth={2.4} />
                  ) : (
                    <Copy size={13} strokeWidth={2} />
                  )}
                  <span>{copiedInvite ? 'Copied' : 'Copy'}</span>
                </button>
                <button
                  type="button"
                  className="subtle-action-button"
                  onClick={() => void handleShareInvite()}
                >
                  <Share2 size={13} strokeWidth={2} />
                  <span>Share</span>
                </button>
              </div>
            </div>
          ) : inviteStatus?.has_active_invite ? (
            <p className="invite-hint-note">
              An invite link was created on another browser. Click <strong>Regenerate</strong> to
              create a fresh link you can copy here.
            </p>
          ) : null}
        </div>
      </div>

      {/* Step 3: Who is this device? */}
      <div className="family-step-block">
        <div className="family-step-header">
          <span className="family-step-num">3</span>
          <h4 className="family-step-title">Who is this device?</h4>
        </div>

        <p className="family-step-desc">
          {currentDeviceMember ? (
            <>
              Currently set as{' '}
              <strong>
                {currentDeviceMember.name} · {FAMILY_ROLE_LABELS[currentDeviceMember.role]}
              </strong>
              . Reminders assigned to them appear on this browser.
            </>
          ) : (
            'Pick who uses this device so reminders assigned to them appear here.'
          )}
        </p>

        {members.length === 0 ? (
          <p className="khata-empty">Add at least one family member in Step 1 first.</p>
        ) : (
          <div className="device-identity-list">
            {members.map((m) => {
              const isCurrent =
                activeTargetId === activeProfileId && currentMemberId === m.id
              const isConfirming = confirmIdentityId === m.id

              return (
                <div
                  key={m.id}
                  className={`space-row ${isCurrent ? 'is-active-space' : ''}`}
                >
                  <div className="space-row-main">
                    <div className="space-row-top">
                      <span className="member-avatar" aria-hidden="true">
                        {getMemberInitials(m.name)}
                      </span>
                      <span className="space-name">{m.name}</span>
                      <span className="space-meta-mono">{FAMILY_ROLE_LABELS[m.role]}</span>
                      {isCurrent && <span className="active-space-marker">This device</span>}
                    </div>

                    {isConfirming && (
                      <div className="switch-confirm-box">
                        <p className="switch-confirm-text">
                          Switch this device to {m.name} ({FAMILY_ROLE_LABELS[m.role]})? Their
                          reminders will arrive here.
                        </p>
                        <div className="switch-confirm-actions">
                          <button
                            type="button"
                            className="briefing-button compact-btn"
                            onClick={() => {
                              setConfirmIdentityId(null)
                              onSelectDeviceMember(activeTargetId, m)
                            }}
                          >
                            Confirm
                          </button>
                          <button
                            type="button"
                            className="subtle-action-button"
                            onClick={() => setConfirmIdentityId(null)}
                          >
                            Cancel
                          </button>
                        </div>
                      </div>
                    )}
                  </div>

                  {!isCurrent && (
                    <button
                      type="button"
                      className="subtle-action-button"
                      onClick={() => setConfirmIdentityId(isConfirming ? null : m.id)}
                    >
                      <UserCheck size={13} strokeWidth={2} />
                      <span>I am {m.name}</span>
                    </button>
                  )}
                </div>
              )
            })}
          </div>
        )}
      </div>
    </div>
  )
}
