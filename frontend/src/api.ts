import type {
  BriefingResponse,
  DeleteResponse,
  DemoResetResponse,
  DigestResponse,
  DocumentConfirmResponse,
  DocumentProposalResponse,
  DuesReminderDraftResponse,
  FamilyInviteCreateResponse,
  FamilyInviteJoinResponse,
  FamilyInviteLookupResponse,
  FamilyInviteStatusResponse,
  FamilyMember,
  FamilyMemberListResponse,
  FamilyRole,
  Goal,
  GoalListResponse,
  GoalStatus,
  GroceryItem,
  GroceryListResponse,
  HealthResponse,
  KhataUndoResponse,
  LanguageMix,
  LedgerEntry,
  LedgerKind,
  LedgerListResponse,
  MemberNotificationListResponse,
  Profile,
  ProfileCreateInput,
  ProfileListResponse,
  ProfileSetupConfirmResponse,
  ProfileSetupProposalResponse,
  ProfileUpdateInput,
  RecurrenceType,
  Task,
  TaskListResponse,
  TranslateResponse,
  VoiceTasksResponse,
} from './types'

const RAW_API_BASE = (import.meta.env.VITE_API_BASE as string | undefined)?.trim()
const API_BASE = RAW_API_BASE
  ? RAW_API_BASE.replace(/\/+$/, '')
  : import.meta.env.DEV
    ? 'http://127.0.0.1:8010'
    : ''

export class ApiRequestError extends Error {
  status: number

  constructor(message: string, status: number) {
    super(message)
    this.name = 'ApiRequestError'
    this.status = status
  }
}

async function parseResponse<T>(response: Response): Promise<T> {
  if (response.ok) {
    return (await response.json()) as T
  }

  let message = 'Something went wrong. Please try again.'
  try {
    const body = (await response.json()) as { detail?: unknown }
    if (typeof body.detail === 'string' && body.detail.trim()) {
      message = body.detail
    } else if (Array.isArray(body.detail) && body.detail.length > 0) {
      const first = body.detail[0] as { msg?: unknown }
      if (typeof first?.msg === 'string') {
        message = first.msg
      }
    }
  } catch {
    // Keep generic fallback message if response body is not JSON.
  }

  throw new ApiRequestError(message, response.status)
}

export async function fetchHealth(): Promise<HealthResponse> {
  const response = await fetch(`${API_BASE}/api/health`, {
    method: 'GET',
  })
  return parseResponse<HealthResponse>(response)
}

export async function resetDemoData(): Promise<DemoResetResponse> {
  const response = await fetch(`${API_BASE}/api/admin/demo-reset`, {
    method: 'POST',
  })
  return parseResponse<DemoResetResponse>(response)
}

export async function fetchProfiles(): Promise<Profile[]> {
  const response = await fetch(`${API_BASE}/api/profiles`, {
    method: 'GET',
  })
  const data = await parseResponse<ProfileListResponse>(response)
  return data.profiles
}

export async function createProfile(payload: ProfileCreateInput): Promise<Profile> {
  const response = await fetch(`${API_BASE}/api/profiles`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  return parseResponse<Profile>(response)
}

export async function updateProfile(
  profileId: string,
  payload: ProfileUpdateInput,
): Promise<Profile> {
  const response = await fetch(`${API_BASE}/api/profiles/${encodeURIComponent(profileId)}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  return parseResponse<Profile>(response)
}

export async function deleteProfile(profileId: string, force = false): Promise<{ deleted: boolean; id: string }> {
  const query = force ? '?force=true' : ''
  const response = await fetch(
    `${API_BASE}/api/profiles/${encodeURIComponent(profileId)}${query}`,
    { method: 'DELETE' },
  )
  return parseResponse<{ deleted: boolean; id: string }>(response)
}

export async function proposeProfileSetupText(
  text: string,
  profileId?: string | null,
): Promise<ProfileSetupProposalResponse> {
  const body: Record<string, string> = { text }
  if (profileId) body.profile_id = profileId
  const response = await fetch(`${API_BASE}/api/profile-setup`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  return parseResponse<ProfileSetupProposalResponse>(response)
}

export async function proposeProfileSetupVoice(
  blob: Blob,
  filename: string,
  mimeType: string,
  profileId?: string | null,
): Promise<ProfileSetupProposalResponse> {
  const formData = new FormData()
  const typedFile = new File([blob], filename, { type: mimeType })
  formData.append('file', typedFile, filename)
  if (profileId) {
    formData.append('profile_id', profileId)
  }
  const response = await fetch(`${API_BASE}/api/profile-setup`, {
    method: 'POST',
    body: formData,
  })
  return parseResponse<ProfileSetupProposalResponse>(response)
}

export async function confirmProfileSetup(
  proposalId: string,
  override?: ProfileCreateInput,
): Promise<ProfileSetupConfirmResponse> {
  const body: Record<string, unknown> = { proposal_id: proposalId }
  if (override) body.override = override
  const response = await fetch(`${API_BASE}/api/profile-setup/confirm`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  return parseResponse<ProfileSetupConfirmResponse>(response)
}

export async function fetchTasks(profileId: string): Promise<Task[]> {
  const params = new URLSearchParams({ profile_id: profileId })
  const response = await fetch(`${API_BASE}/api/tasks?${params.toString()}`, {
    method: 'GET',
  })
  const data = await parseResponse<TaskListResponse>(response)
  return data.tasks
}

export async function fetchGoals(profileId: string): Promise<Goal[]> {
  const params = new URLSearchParams({ profile_id: profileId })
  const response = await fetch(`${API_BASE}/api/goals?${params.toString()}`, {
    method: 'GET',
  })
  const data = await parseResponse<GoalListResponse>(response)
  return data.goals
}

export async function updateGoalStatus(goalId: number, status: GoalStatus): Promise<Goal> {
  const response = await fetch(`${API_BASE}/api/goals/${goalId}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ status }),
  })
  return parseResponse<Goal>(response)
}

export async function deleteGoal(goalId: number): Promise<DeleteResponse> {
  const response = await fetch(`${API_BASE}/api/goals/${goalId}`, {
    method: 'DELETE',
  })
  return parseResponse<DeleteResponse>(response)
}

export async function uploadVoiceTasks(
  blob: Blob,
  filename: string,
  mimeType: string,
  profileId: string,
  actorMemberId?: number | null,
  confirmAssignments = false,
  confirmKhata = false,
): Promise<VoiceTasksResponse> {
  const formData = new FormData()
  const typedFile = new File([blob], filename, { type: mimeType })
  formData.append('file', typedFile, filename)
  formData.append('profile_id', profileId)
  if (actorMemberId != null) {
    formData.append('actor_member_id', String(actorMemberId))
  }
  if (confirmAssignments) {
    formData.append('confirm_assignments', 'true')
  }
  if (confirmKhata) {
    formData.append('confirm_khata', 'true')
  }

  const response = await fetch(`${API_BASE}/api/voice-tasks`, {
    method: 'POST',
    body: formData,
  })
  return parseResponse<VoiceTasksResponse>(response)
}

export async function submitTextTasks(
  text: string,
  profileId: string,
  actorMemberId?: number | null,
  confirmAssignments = false,
  confirmKhata = false,
): Promise<VoiceTasksResponse> {
  const body: Record<string, unknown> = { text, profile_id: profileId }
  if (actorMemberId != null) {
    body.actor_member_id = actorMemberId
  }
  if (confirmAssignments) {
    body.confirm_assignments = true
  }
  if (confirmKhata) {
    body.confirm_khata = true
  }
  const response = await fetch(`${API_BASE}/api/text-tasks`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  return parseResponse<VoiceTasksResponse>(response)
}

export async function confirmKhataCapture(
  proposalId: string,
  overrides: Array<{ index: number; amount_inr: number }> = [],
): Promise<VoiceTasksResponse> {
  const response = await fetch(`${API_BASE}/api/khata/capture/confirm`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ proposal_id: proposalId, overrides }),
  })
  return parseResponse<VoiceTasksResponse>(response)
}

export async function cancelKhataCapture(proposalId: string): Promise<DeleteResponse> {
  const response = await fetch(`${API_BASE}/api/khata/capture/cancel`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ proposal_id: proposalId }),
  })
  return parseResponse<DeleteResponse>(response)
}

export async function undoKhataEntries(
  profileId: string,
  entryIds: number[],
): Promise<KhataUndoResponse> {
  const response = await fetch(`${API_BASE}/api/khata/undo`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ profile_id: profileId, entry_ids: entryIds }),
  })
  return parseResponse<KhataUndoResponse>(response)
}

export async function confirmFamilyCapture(
  proposalId: string,
  overrides: Array<{ index: number; assignee_member_id: number | null }> = [],
): Promise<VoiceTasksResponse> {
  const response = await fetch(`${API_BASE}/api/family/capture/confirm`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ proposal_id: proposalId, overrides }),
  })
  return parseResponse<VoiceTasksResponse>(response)
}

export async function cancelFamilyCapture(proposalId: string): Promise<DeleteResponse> {
  const response = await fetch(`${API_BASE}/api/family/capture/cancel`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ proposal_id: proposalId }),
  })
  return parseResponse<DeleteResponse>(response)
}

export async function markTaskCantDo(
  taskId: number,
  profileId: string,
  actorMemberId: number,
): Promise<Task> {
  const response = await fetch(`${API_BASE}/api/tasks/${taskId}/cant-do`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ profile_id: profileId, actor_member_id: actorMemberId }),
  })
  return parseResponse<Task>(response)
}

export async function claimUnassignedTask(
  taskId: number,
  profileId: string,
  actorMemberId: number,
): Promise<Task> {
  const response = await fetch(`${API_BASE}/api/tasks/${taskId}/claim`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ profile_id: profileId, actor_member_id: actorMemberId }),
  })
  return parseResponse<Task>(response)
}

export async function patchTask(
  taskId: number,
  updates: {
    done?: boolean
    reminder_at?: string | null
    assignee_member_id?: number | null
    completed_by_member_id?: number | null
    recurrence?: RecurrenceType
  },
): Promise<Task> {
  const response = await fetch(`${API_BASE}/api/tasks/${taskId}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(updates),
  })
  return parseResponse<Task>(response)
}

export async function toggleTaskDone(
  taskId: number,
  done: boolean,
  completedByMemberId?: number | null,
): Promise<Task> {
  return patchTask(taskId, {
    done,
    ...(completedByMemberId != null ? { completed_by_member_id: completedByMemberId } : {}),
  })
}

export async function updateTaskReminder(
  taskId: number,
  reminderAt: string | null,
): Promise<Task> {
  return patchTask(taskId, { reminder_at: reminderAt })
}

export async function deleteTask(taskId: number): Promise<DeleteResponse> {
  const response = await fetch(`${API_BASE}/api/tasks/${taskId}`, {
    method: 'DELETE',
  })
  return parseResponse<DeleteResponse>(response)
}

export async function fetchLedger(profileId: string): Promise<LedgerListResponse> {
  const params = new URLSearchParams({ profile_id: profileId })
  const response = await fetch(`${API_BASE}/api/ledger?${params.toString()}`, {
    method: 'GET',
  })
  return parseResponse<LedgerListResponse>(response)
}

export async function createLedgerEntry(payload: {
  profile_id: string
  kind: LedgerKind
  amount_inr: number
  party_name?: string | null
  note?: string
}): Promise<LedgerEntry> {
  const response = await fetch(`${API_BASE}/api/ledger`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  return parseResponse<LedgerEntry>(response)
}

export async function deleteLedgerEntry(entryId: number): Promise<DeleteResponse> {
  const response = await fetch(`${API_BASE}/api/ledger/${entryId}`, {
    method: 'DELETE',
  })
  return parseResponse<DeleteResponse>(response)
}

export async function draftDuesReminder(
  profileId: string,
  partyName: string,
): Promise<DuesReminderDraftResponse> {
  const response = await fetch(`${API_BASE}/api/ledger/reminder-draft`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ profile_id: profileId, party_name: partyName }),
  })
  return parseResponse<DuesReminderDraftResponse>(response)
}

export async function fetchDigest(profileId: string): Promise<DigestResponse> {
  const response = await fetch(`${API_BASE}/api/digest`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ profile_id: profileId }),
  })
  return parseResponse<DigestResponse>(response)
}

export async function fetchBriefing(profileId: string): Promise<BriefingResponse> {
  const response = await fetch(`${API_BASE}/api/briefing`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ profile_id: profileId }),
  })
  return parseResponse<BriefingResponse>(response)
}

export async function translateText(
  text: string,
  profileId: string,
  sourceLanguageCode = 'auto',
): Promise<TranslateResponse> {
  const response = await fetch(`${API_BASE}/api/translate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      text,
      profile_id: profileId,
      source_language_code: sourceLanguageCode,
    }),
  })
  return parseResponse<TranslateResponse>(response)
}

export async function uploadDocumentExtract(
  file: File,
  profileId: string,
): Promise<DocumentProposalResponse> {
  const formData = new FormData()
  formData.append('file', file, file.name)
  formData.append('profile_id', profileId)

  const response = await fetch(`${API_BASE}/api/document-extract`, {
    method: 'POST',
    body: formData,
  })
  return parseResponse<DocumentProposalResponse>(response)
}

export async function confirmDocumentExtract(
  proposalId: string,
  options?: {
    save_ledger?: boolean
    save_tasks?: boolean
    ledger_kind?: LedgerKind
  },
): Promise<DocumentConfirmResponse> {
  const response = await fetch(`${API_BASE}/api/document-extract/confirm`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      proposal_id: proposalId,
      save_ledger: options?.save_ledger ?? true,
      save_tasks: options?.save_tasks ?? true,
      ...(options?.ledger_kind ? { ledger_kind: options.ledger_kind } : {}),
    }),
  })
  return parseResponse<DocumentConfirmResponse>(response)
}

// ---- Family Space APIs ----

export async function fetchFamilyMembers(profileId: string): Promise<FamilyMember[]> {
  const params = new URLSearchParams({ profile_id: profileId })
  const response = await fetch(`${API_BASE}/api/family/members?${params.toString()}`, {
    method: 'GET',
  })
  const data = await parseResponse<FamilyMemberListResponse>(response)
  return data.members
}

export async function createFamilyMember(payload: {
  profile_id: string
  name: string
  role: FamilyRole
  language_mix?: LanguageMix | null
}): Promise<FamilyMember> {
  const response = await fetch(`${API_BASE}/api/family/members`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  return parseResponse<FamilyMember>(response)
}

export async function deleteFamilyMember(
  profileId: string,
  memberId: number,
): Promise<DeleteResponse> {
  const params = new URLSearchParams({ profile_id: profileId })
  const response = await fetch(
    `${API_BASE}/api/family/members/${memberId}?${params.toString()}`,
    { method: 'DELETE' },
  )
  return parseResponse<DeleteResponse>(response)
}

export async function resetFamilyMemberClaim(
  profileId: string,
  memberId: number,
): Promise<FamilyMember> {
  const params = new URLSearchParams({ profile_id: profileId })
  const response = await fetch(
    `${API_BASE}/api/family/members/${memberId}/reset-claim?${params.toString()}`,
    { method: 'POST' },
  )
  return parseResponse<FamilyMember>(response)
}

export async function fetchGroceryItems(profileId: string): Promise<GroceryItem[]> {
  const params = new URLSearchParams({ profile_id: profileId })
  const response = await fetch(`${API_BASE}/api/family/grocery?${params.toString()}`, {
    method: 'GET',
  })
  const data = await parseResponse<GroceryListResponse>(response)
  return data.items
}

export async function createGroceryItem(payload: {
  profile_id: string
  name: string
  quantity_text?: string | null
  added_by_member_id?: number | null
}): Promise<GroceryItem> {
  const response = await fetch(`${API_BASE}/api/family/grocery`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  return parseResponse<GroceryItem>(response)
}

export async function toggleGroceryDone(
  profileId: string,
  itemId: number,
  done: boolean,
): Promise<GroceryItem> {
  const params = new URLSearchParams({ profile_id: profileId })
  const response = await fetch(
    `${API_BASE}/api/family/grocery/${itemId}?${params.toString()}`,
    {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ done }),
    },
  )
  return parseResponse<GroceryItem>(response)
}

export async function deleteGroceryItem(
  profileId: string,
  itemId: number,
): Promise<DeleteResponse> {
  const params = new URLSearchParams({ profile_id: profileId })
  const response = await fetch(
    `${API_BASE}/api/family/grocery/${itemId}?${params.toString()}`,
    { method: 'DELETE' },
  )
  return parseResponse<DeleteResponse>(response)
}

export async function clearDoneGroceries(profileId: string): Promise<{ cleared: number }> {
  const params = new URLSearchParams({ profile_id: profileId })
  const response = await fetch(`${API_BASE}/api/family/grocery/done?${params.toString()}`, {
    method: 'DELETE',
  })
  return parseResponse<{ cleared: number }>(response)
}

export async function fetchFamilyInviteStatus(
  profileId: string,
): Promise<FamilyInviteStatusResponse> {
  const params = new URLSearchParams({ profile_id: profileId })
  const response = await fetch(`${API_BASE}/api/family/invites/status?${params.toString()}`, {
    method: 'GET',
  })
  return parseResponse<FamilyInviteStatusResponse>(response)
}

export async function createFamilyInvite(
  profileId: string,
): Promise<FamilyInviteCreateResponse> {
  const response = await fetch(`${API_BASE}/api/family/invites`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ profile_id: profileId }),
  })
  return parseResponse<FamilyInviteCreateResponse>(response)
}

export async function revokeFamilyInvites(
  profileId: string,
): Promise<{ profile_id: string; revoked_count: number }> {
  const response = await fetch(`${API_BASE}/api/family/invites/revoke`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ profile_id: profileId }),
  })
  return parseResponse<{ profile_id: string; revoked_count: number }>(response)
}

export async function lookupFamilyInvite(token: string): Promise<FamilyInviteLookupResponse> {
  const response = await fetch(
    `${API_BASE}/api/family/invites/${encodeURIComponent(token)}`,
    { method: 'GET' },
  )
  return parseResponse<FamilyInviteLookupResponse>(response)
}

export async function joinFamilyInvite(
  token: string,
  payload: { member_id?: number; name?: string; role?: FamilyRole },
): Promise<FamilyInviteJoinResponse> {
  const response = await fetch(
    `${API_BASE}/api/family/invites/${encodeURIComponent(token)}/join`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    },
  )
  return parseResponse<FamilyInviteJoinResponse>(response)
}

export async function pollFamilyNotifications(
  profileId: string,
  memberId: number,
): Promise<MemberNotificationListResponse> {
  const params = new URLSearchParams({
    profile_id: profileId,
    member_id: String(memberId),
  })
  const response = await fetch(`${API_BASE}/api/family/notifications?${params.toString()}`, {
    method: 'GET',
  })
  return parseResponse<MemberNotificationListResponse>(response)
}

export async function markNotificationRead(
  profileId: string,
  memberId: number,
  notificationId: number,
): Promise<DeleteResponse> {
  const response = await fetch(
    `${API_BASE}/api/family/notifications/${notificationId}/read`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ profile_id: profileId, member_id: memberId }),
    },
  )
  return parseResponse<DeleteResponse>(response)
}

export function base64ToAudioUrl(base64Audio: string, mimeType = 'audio/wav'): string {
  const binary = window.atob(base64Audio)
  const bytes = new Uint8Array(binary.length)
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i)
  }
  const blob = new Blob([bytes], { type: mimeType })
  return URL.createObjectURL(blob)
}
