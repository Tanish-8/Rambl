import type {
  BriefingResponse,
  DeleteResponse,
  DigestResponse,
  DocumentConfirmResponse,
  DocumentProposalResponse,
  DuesReminderDraftResponse,
  LedgerEntry,
  LedgerKind,
  LedgerListResponse,
  Profile,
  ProfileCreateInput,
  ProfileListResponse,
  ProfileSetupConfirmResponse,
  ProfileSetupProposalResponse,
  ProfileUpdateInput,
  Task,
  TaskListResponse,
  TranslateResponse,
  VoiceTasksResponse,
} from './types'

const API_BASE = (import.meta.env.VITE_API_BASE as string | undefined) ?? 'http://127.0.0.1:8010'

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

export async function uploadVoiceTasks(
  blob: Blob,
  filename: string,
  mimeType: string,
  profileId: string,
): Promise<VoiceTasksResponse> {
  const formData = new FormData()
  const typedFile = new File([blob], filename, { type: mimeType })
  formData.append('file', typedFile, filename)
  formData.append('profile_id', profileId)

  const response = await fetch(`${API_BASE}/api/voice-tasks`, {
    method: 'POST',
    body: formData,
  })
  return parseResponse<VoiceTasksResponse>(response)
}

export async function submitTextTasks(
  text: string,
  profileId: string,
): Promise<VoiceTasksResponse> {
  const response = await fetch(`${API_BASE}/api/text-tasks`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text, profile_id: profileId }),
  })
  return parseResponse<VoiceTasksResponse>(response)
}

export async function patchTask(
  taskId: number,
  updates: { done?: boolean; reminder_at?: string | null },
): Promise<Task> {
  const response = await fetch(`${API_BASE}/api/tasks/${taskId}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(updates),
  })
  return parseResponse<Task>(response)
}

export async function toggleTaskDone(taskId: number, done: boolean): Promise<Task> {
  return patchTask(taskId, { done })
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

export function base64ToAudioUrl(base64Audio: string, mimeType = 'audio/wav'): string {
  const binary = window.atob(base64Audio)
  const bytes = new Uint8Array(binary.length)
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i)
  }
  const blob = new Blob([bytes], { type: mimeType })
  return URL.createObjectURL(blob)
}
