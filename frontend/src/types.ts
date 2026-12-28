export type WhenBucket = 'today' | 'tomorrow' | 'later'
export type PriorityLevel = 'high' | 'normal'
export type BriefingKind = 'bullion' | 'ai-news' | 'topics' | 'tasks-only'
export type ProfileKind = 'business' | 'student' | 'family'
export type LanguageMix =
  | 'te-en'
  | 'hi-en'
  | 'hi'
  | 'en'
  | 'ta-en'
  | 'kn-en'
  | 'mr-en'
  | 'bn-en'
  | 'gu-en'
  | 'pa-en'
  | 'ml-en'
  | 'od-en'
export type ScriptMode = 'native' | 'roman'
export type LedgerKind = 'sale' | 'expense' | 'udhaar_given' | 'udhaar_received'
export type GoalStatus = 'active' | 'achieved' | 'dropped'
export type RecurrenceType = 'none' | 'daily' | 'weekly' | 'monthly'
export type FamilyRole =
  | 'dad'
  | 'mom'
  | 'son'
  | 'daughter'
  | 'parent'
  | 'child'
  | 'spouse'
  | 'sibling'
  | 'other'
export type NotificationKind = 'assigned' | 'reminder_due' | 'completed' | 'cant_do' | 'claimed'

export interface FamilyMemberDraft {
  name: string
  role: FamilyRole
  language_mix: LanguageMix | null
}

export interface FamilyMember {
  id: number
  profile_id: string
  name: string
  role: FamilyRole
  language_mix: LanguageMix | null
  created_at: string
  claimed?: boolean
  claimed_at?: string | null
}

export interface ExtractedGroceryDraft {
  name: string
  quantity_text: string | null
}

export interface FamilyProposedTask {
  title: string
  when: WhenBucket
  due_hint: string
  priority: PriorityLevel
  reminder_at: string | null
  recurrence: RecurrenceType
  assignee_member_id: number | null
  assignee_name: string | null
  needs_assignee_choice: boolean
}

export interface FamilyCaptureProposal {
  proposal_id: string
  profile_id: string
  transcript: string
  tasks: FamilyProposedTask[]
  grocery_items: ExtractedGroceryDraft[]
  unmatched_assignees: string[]
}

export interface FamilyMemberListResponse {
  profile_id: string
  members: FamilyMember[]
}

export interface GroceryItem {
  id: number
  profile_id: string
  name: string
  quantity_text: string | null
  added_by_member_id: number | null
  done: boolean
  created_at: string
}

export interface GroceryListResponse {
  profile_id: string
  items: GroceryItem[]
}

export interface FamilyInviteCreateResponse {
  profile_id: string
  token: string
  join_path: string
  expires_at: string
  max_uses: number
  uses_count: number
}

export interface FamilyInviteStatusResponse {
  profile_id: string
  has_active_invite: boolean
  expires_at: string | null
  max_uses: number
  uses_count: number
}

export interface FamilyInviteLookupResponse {
  profile_id: string
  family_name: string
  members: FamilyMember[]
  can_add_member: boolean
}

export interface FamilyInviteJoinResponse {
  profile: Profile
  member: FamilyMember
  members: FamilyMember[]
}

export interface MemberNotification {
  id: number
  profile_id: string
  member_id: number
  task_id: number | null
  kind: NotificationKind
  message: string
  created_at: string
  read_at: string | null
}

export interface MemberNotificationListResponse {
  profile_id: string
  member_id: number
  notifications: MemberNotification[]
}

export interface Profile {
  id: string
  name: string
  kind: ProfileKind
  owner_name: string
  business_name: string
  business_type: string
  language_mix: LanguageMix
  script: ScriptMode
  language_code: string
  tts_language_code: string
  tts_speaker: string | null
  briefing_kind: BriefingKind
  briefing_topics: string[]
  vocabulary: string[]
  watch_items: string[]
  briefing_time: string | null
  proposed_members?: FamilyMemberDraft[]
}

export interface ProfileListResponse {
  profiles: Profile[]
}

export interface ProfileCreateInput {
  id?: string | null
  name: string
  kind: ProfileKind
  owner_name?: string
  business_name?: string
  business_type?: string
  language_mix: LanguageMix
  script: ScriptMode
  tts_speaker?: string | null
  briefing_topics?: string[]
  vocabulary?: string[]
  watch_items?: string[]
  briefing_time?: string | null
}

export type ProfileUpdateInput = Partial<Omit<ProfileCreateInput, 'id'>>

export interface ProfileDraft {
  id: string | null
  name: string
  kind: ProfileKind
  owner_name: string
  business_name: string
  business_type: string
  language_mix: LanguageMix
  script: ScriptMode
  tts_language_code: string
  tts_speaker: string | null
  briefing_topics: string[]
  vocabulary: string[]
  watch_items: string[]
  briefing_time: string | null
  proposed_members?: FamilyMemberDraft[]
}

export interface ProfileFieldDiff {
  field: string
  old_value: string
  new_value: string
}

export interface ProfileSetupProposalResponse {
  proposal_id: string
  mode: 'create' | 'update'
  target_profile_id: string | null
  transcript: string
  proposed: ProfileDraft
  diff: ProfileFieldDiff[]
  confirmation_text: string
  confirmation_audio_base64: string | null
  audio_mime_type: string
  tts_warning: string | null
}

export interface ProfileSetupConfirmResponse {
  mode: 'create' | 'update'
  profile: Profile
}

export interface Task {
  id: number
  title: string
  when: WhenBucket
  due_hint: string
  priority: PriorityLevel
  done: boolean
  created_at: string
  profile_id: string
  reminder_at: string | null
  overdue: boolean
  assignee_member_id: number | null
  assigned_by_member_id: number | null
  completed_by_member_id: number | null
  recurrence: RecurrenceType
  next_occurrence_id?: number | null
}

export interface TaskListResponse {
  tasks: Task[]
}

export interface LedgerEntry {
  id: number
  profile_id: string
  kind: LedgerKind
  amount_inr: number
  party_name: string | null
  note: string
  created_at: string
}

export interface PartyBalance {
  party_name: string
  outstanding_inr: number
}

export interface LedgerSummary {
  today_sales_inr: number
  yesterday_sales_inr: number
  today_expenses_inr: number
  total_udhaar_outstanding_inr: number
  udhaar_by_party: PartyBalance[]
}

export interface LedgerListResponse {
  profile_id: string
  entries: LedgerEntry[]
  summary: LedgerSummary
}

export interface DuesReminderDraftResponse {
  party_name: string
  outstanding_inr: number
  draft_text: string
}

export interface KhataProposedEntry {
  kind: LedgerKind
  amount_inr: number
  party_name: string | null
  note: string
}

export interface KhataCaptureProposal {
  proposal_id: string
  profile_id: string
  transcript: string
  entries: KhataProposedEntry[]
  saved_tasks_count: number
}

export interface KhataUndoResponse {
  profile_id: string
  deleted_ids: number[]
  deleted_count: number
}

export interface HealthResponse {
  status: 'ok'
  tts_model_kind: 'beta' | 'flash'
  demo_mode: boolean
}

export interface DemoResetResponse {
  reset: boolean
  profiles: Profile[]
  summary: string
}

export interface Goal {
  id: number
  profile_id: string
  title: string
  target_hint: string
  target_date: string | null
  days_left: number | null
  status: GoalStatus
  note: string
  created_at: string
}

export interface GoalListResponse {
  profile_id: string
  goals: Goal[]
}

export interface VoiceTasksResponse {
  transcript: string
  language_code: string | null
  tasks: Task[]
  goals?: Goal[]
  ledger_entries: LedgerEntry[]
  grocery_items?: GroceryItem[]
  unmatched_assignees?: string[]
  pending_proposal?: FamilyCaptureProposal | null
  pending_khata_proposal?: KhataCaptureProposal | null
  confirmation_text: string
  confirmation_audio_base64: string | null
  audio_mime_type: string
  fallback_used: boolean
  tts_warning: string | null
  detected_intent: string | null
  intent_label: string | null
  intent_probability: number | null
}

export interface TranslateResponse {
  original_text: string
  translated_text: string
  source_language_code: string
  target_language_code: string
  model_used: string
  cached: boolean
  fallback_used: boolean
  script_guard_passed: boolean
  warning: string | null
}

export type DocumentKind = 'bill' | 'receipt' | 'invoice' | 'notice' | 'other'
export type FieldCertainty = 'clear' | 'unclear' | 'missing'

export interface DocumentExtractedFields {
  vendor: string | null
  document_kind: DocumentKind
  amount_inr: number | null
  amount_status: FieldCertainty
  document_date: string | null
  due_date: string | null
  summary: string
  confidence_note: string | null
}

export interface ExtractedLedgerDraft {
  kind: LedgerKind
  amount_inr: number | null
  party_name: string | null
  note: string
}

export interface ExtractedTaskDraft {
  title: string
  when: WhenBucket
  due_hint: string
  priority: PriorityLevel
  reminder_at: string | null
}

export interface DocumentProposalResponse {
  proposal_id: string
  profile_id: string
  filename: string
  extracted: DocumentExtractedFields
  proposed_ledger: ExtractedLedgerDraft | null
  proposed_tasks: ExtractedTaskDraft[]
  unclear_amount: boolean
  warning: string | null
}

export interface DocumentConfirmResponse {
  profile_id: string
  tasks: Task[]
  ledger_entries: LedgerEntry[]
}

export interface DigestResponse {
  digest_text: string
  audio_base64: string | null
  audio_mime_type: string
  cached: boolean
  profile_id: string
}

export interface BriefingCard {
  title: string
  body: string
  source: string
  source_url: string | null
  fetched_at: string | null
  stale: boolean
  meta_note: string | null
}

export interface BriefingResponse {
  profile_id: string
  cards: BriefingCard[]
  spoken_text: string
  audio_base64: string | null
  audio_segments: string[]
  audio_mime_type: string
  cached: boolean
  voice_unavailable: boolean
  tts_warning: string | null
}

export interface DeleteResponse {
  deleted: boolean
  id: number
}
