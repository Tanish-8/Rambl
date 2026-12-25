export type WhenBucket = 'today' | 'tomorrow' | 'later'
export type PriorityLevel = 'high' | 'normal'

export interface Task {
  id: number
  title: string
  when: WhenBucket
  due_hint: string
  priority: PriorityLevel
  done: boolean
  created_at: string
}

export interface TaskListResponse {
  tasks: Task[]
}

export interface VoiceTasksResponse {
  transcript: string
  language_code: string | null
  tasks: Task[]
  confirmation_text: string
  confirmation_audio_base64: string | null
  audio_mime_type: string
  fallback_used: boolean
  tts_warning: string | null
}

export interface DigestResponse {
  digest_text: string
  audio_base64: string | null
  audio_mime_type: string
  cached: boolean
}

export interface DeleteResponse {
  deleted: boolean
  id: number
}
