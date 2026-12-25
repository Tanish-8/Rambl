import type {
  DeleteResponse,
  DigestResponse,
  Task,
  TaskListResponse,
  VoiceTasksResponse,
} from './types'

const API_BASE = (import.meta.env.VITE_API_BASE as string | undefined) ?? 'http://127.0.0.1:8000'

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

export async function fetchTasks(): Promise<Task[]> {
  const response = await fetch(`${API_BASE}/api/tasks`, {
    method: 'GET',
  })
  const data = await parseResponse<TaskListResponse>(response)
  return data.tasks
}

export async function uploadVoiceTasks(
  blob: Blob,
  filename: string,
  mimeType: string,
): Promise<VoiceTasksResponse> {
  const formData = new FormData()
  const typedFile = new File([blob], filename, { type: mimeType })
  formData.append('file', typedFile, filename)

  const response = await fetch(`${API_BASE}/api/voice-tasks`, {
    method: 'POST',
    body: formData,
  })
  return parseResponse<VoiceTasksResponse>(response)
}

export async function submitTextTasks(text: string): Promise<VoiceTasksResponse> {
  const response = await fetch(`${API_BASE}/api/text-tasks`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text }),
  })
  return parseResponse<VoiceTasksResponse>(response)
}

export async function toggleTaskDone(taskId: number, done: boolean): Promise<Task> {
  const response = await fetch(`${API_BASE}/api/tasks/${taskId}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ done }),
  })
  return parseResponse<Task>(response)
}

export async function deleteTask(taskId: number): Promise<DeleteResponse> {
  const response = await fetch(`${API_BASE}/api/tasks/${taskId}`, {
    method: 'DELETE',
  })
  return parseResponse<DeleteResponse>(response)
}

export async function fetchDigest(): Promise<DigestResponse> {
  const response = await fetch(`${API_BASE}/api/digest`, {
    method: 'POST',
  })
  return parseResponse<DigestResponse>(response)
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
