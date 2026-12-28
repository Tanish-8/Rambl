import { useState } from 'react'
import {
  AlertTriangle,
  Bell,
  Calendar,
  Check,
  Clock,
  Flag,
  Hand,
  Inbox,
  Languages,
  Loader2,
  Repeat,
  Sunrise,
  Trash2,
  X,
} from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { ApiRequestError, translateText } from '../api'
import type { FamilyMember, LanguageMix, ScriptMode, Task, WhenBucket } from '../types'
import {
  formatReminderLabel,
  isoToIstDatetimeLocal,
  istDatetimeLocalToIso,
} from '../utils/time'
import { getMemberInitials } from '../utils/family'

interface TaskTranslationState {
  open: boolean
  loading: boolean
  translatedText: string | null
  targetLang: string | null
  cached: boolean
  warning: string | null
  error: string | null
}

interface TaskBoardProps {
  profileId: string
  languageMix: LanguageMix
  script: ScriptMode
  spaceName: string
  tasks: Task[]
  isFamilySpace?: boolean
  familyMembers?: FamilyMember[]
  currentMemberId?: number | null
  selectedMemberId?: number | null
  highlightedTaskId?: number | null
  isLoading: boolean
  pendingTaskIds: Set<number>
  onToggleDone: (task: Task) => void
  onUpdateReminder: (taskId: number, reminderAt: string | null) => Promise<void>
  onDeleteTask: (taskId: number) => void
  onMarkCantDo?: (task: Task) => Promise<void>
  onClaimTask?: (task: Task) => Promise<void>
}

const COLUMNS: ReadonlyArray<{
  key: WhenBucket
  label: string
  emptyTitle: string
  emptyCue: string
}> = [
  {
    key: 'today',
    label: 'Today',
    emptyTitle: 'Nothing lined up for today',
    emptyCue: 'ivvala · aaj · today',
  },
  {
    key: 'tomorrow',
    label: 'Tomorrow',
    emptyTitle: 'Tomorrow is wide open',
    emptyCue: 'repu · kal · tomorrow',
  },
  {
    key: 'later',
    label: 'Later',
    emptyTitle: 'Nothing parked for later',
    emptyCue: 'any untimed note lands here',
  },
]

function ColumnIcon({ bucket }: { bucket: WhenBucket }) {
  if (bucket === 'today') return <Calendar size={15} strokeWidth={2} />
  if (bucket === 'tomorrow') return <Sunrise size={15} strokeWidth={2} />
  return <Inbox size={15} strokeWidth={2} />
}

function tasksForColumn(tasks: Task[], bucket: WhenBucket): Task[] {
  if (bucket === 'today') {
    const todayAndOverdue = tasks.filter(
      (t) => (!t.done && t.overdue) || t.when === 'today',
    )
    return todayAndOverdue.sort((a, b) => {
      if (a.done !== b.done) return a.done ? 1 : -1
      if (a.overdue !== b.overdue) return a.overdue ? -1 : 1
      if (a.priority !== b.priority) return a.priority === 'high' ? -1 : 1
      return b.id - a.id
    })
  }
  if (bucket === 'tomorrow') {
    return tasks.filter((t) => t.when === 'tomorrow' && !(!t.done && t.overdue))
  }
  // 'later' catches 'later' plus any non-standard bucket defensively so tasks never vanish
  return tasks.filter(
    (t) => t.when !== 'today' && t.when !== 'tomorrow' && !(!t.done && t.overdue),
  )
}

export function TaskBoard({
  profileId,
  languageMix,
  script,
  spaceName,
  tasks,
  isFamilySpace = false,
  familyMembers = [],
  currentMemberId = null,
  selectedMemberId = null,
  highlightedTaskId = null,
  isLoading,
  pendingTaskIds,
  onToggleDone,
  onUpdateReminder,
  onDeleteTask,
  onMarkCantDo,
  onClaimTask,
}: TaskBoardProps) {
  const [editingReminderId, setEditingReminderId] = useState<number | null>(null)
  const [draftReminderLocal, setDraftReminderLocal] = useState('')
  const [taskTranslations, setTaskTranslations] = useState<Record<string, TaskTranslationState>>({})

  const memberById = new Map<number, FamilyMember>(familyMembers.map((m) => [m.id, m]))
  const visibleTasks =
    selectedMemberId !== null
      ? tasks.filter((t) => t.assignee_member_id === selectedMemberId)
      : tasks
  const selectedMember = selectedMemberId !== null ? memberById.get(selectedMemberId) : null
  const boardIsCompletelyEmpty = !isLoading && visibleTasks.length === 0

  async function handleToggleTaskTranslate(task: Task, cacheKey: string) {
    const existing = taskTranslations[cacheKey]
    if (existing?.loading) return
    if (existing && existing.translatedText) {
      setTaskTranslations((prev) => ({
        ...prev,
        [cacheKey]: { ...existing, open: !existing.open },
      }))
      return
    }

    setTaskTranslations((prev) => ({
      ...prev,
      [cacheKey]: {
        open: true,
        loading: true,
        translatedText: null,
        targetLang: null,
        cached: false,
        warning: null,
        error: null,
      },
    }))

    try {
      const res = await translateText(task.title, profileId)
      setTaskTranslations((prev) => ({
        ...prev,
        [cacheKey]: {
          open: true,
          loading: false,
          translatedText: res.translated_text,
          targetLang: res.target_language_code,
          cached: res.cached,
          warning: res.warning,
          error: null,
        },
      }))
    } catch (err) {
      const msg =
        err instanceof ApiRequestError ? err.message : 'Could not translate this task right now.'
      setTaskTranslations((prev) => ({
        ...prev,
        [cacheKey]: {
          open: true,
          loading: false,
          translatedText: null,
          targetLang: null,
          cached: false,
          warning: null,
          error: msg,
        },
      }))
    }
  }

  function openReminderEditor(task: Task) {
    setEditingReminderId(task.id)
    setDraftReminderLocal(isoToIstDatetimeLocal(task.reminder_at))
  }

  async function saveReminder(taskId: number) {
    const iso = istDatetimeLocalToIso(draftReminderLocal)
    if (!iso) return
    await onUpdateReminder(taskId, iso)
    setEditingReminderId(null)
  }

  async function clearReminder(taskId: number) {
    await onUpdateReminder(taskId, null)
    setEditingReminderId(null)
  }

  return (
    <section id="board-section" className="board-grid" aria-label="Task board">
      {COLUMNS.map((col) => {
        const columnTasks = tasksForColumn(visibleTasks, col.key)
        const openCount = columnTasks.filter((t) => !t.done).length

        return (
          <div key={col.key} className="board-column">
            <header className="column-header">
              <div className="column-title-group">
                <span className={`column-icon ${col.key === 'today' ? 'is-today' : ''}`}>
                  <ColumnIcon bucket={col.key} />
                </span>
                <h2 className="column-title">{col.label}</h2>
              </div>
              <span className="column-count" aria-label={`${openCount} open tasks`}>
                {openCount}
              </span>
            </header>

            {isLoading ? (
              <div className="skeleton-stack" aria-busy="true" aria-label={`Loading ${col.label} tasks`}>
                <div className="task-skeleton" />
                <div className="task-skeleton short" />
              </div>
            ) : columnTasks.length === 0 ? (
              <div className="column-empty">
                <p className="column-empty-title">
                  {col.key === 'today' && boardIsCompletelyEmpty
                    ? selectedMember
                      ? `No tasks assigned to ${selectedMember.name} yet.`
                      : `No tasks yet for ${spaceName} — just rambl.`
                    : col.emptyTitle}
                </p>
                <p className="column-empty-hint">{col.emptyCue}</p>
              </div>
            ) : (
              <ul className="task-list">
                <AnimatePresence initial={false}>
                  {columnTasks.map((task) => {
                    const isBusy = pendingTaskIds.has(task.id)
                    const isEditingReminder = editingReminderId === task.id
                    const isOverdue = !task.done && task.overdue
                    const isHighlighted = highlightedTaskId === task.id
                    const assignee =
                      task.assignee_member_id !== null
                        ? (memberById.get(task.assignee_member_id) ?? null)
                        : null
                    const assignedBy =
                      task.assigned_by_member_id !== null
                        ? (memberById.get(task.assigned_by_member_id) ?? null)
                        : null
                    const isAssignedToMe =
                      isFamilySpace &&
                      !task.done &&
                      currentMemberId !== null &&
                      task.assignee_member_id === currentMemberId
                    const canClaimUnassigned =
                      isFamilySpace &&
                      !task.done &&
                      currentMemberId !== null &&
                      task.assignee_member_id === null
                    const hasRecurrence = task.recurrence && task.recurrence !== 'none'
                    const trKey = `${profileId}:${languageMix}:${script}:${task.id}:${task.title}`
                    const tr = taskTranslations[trKey]

                    return (
                      <motion.li
                        key={task.id}
                        id={`task-card-${task.id}`}
                        layout
                        initial={{ opacity: 0, y: 8 }}
                        animate={{ opacity: 1, y: 0 }}
                        exit={{ opacity: 0, scale: 0.97 }}
                        transition={{ duration: 0.18, ease: 'easeOut' }}
                        className={`task-card ${task.done ? 'is-done' : ''} ${
                          isHighlighted ? 'is-highlighted' : ''
                        } ${
                          isOverdue ? 'is-overdue' : task.priority === 'high' && !task.done ? 'is-high' : ''
                        }`}
                      >
                        <button
                          type="button"
                          role="checkbox"
                          aria-checked={task.done}
                          aria-label={task.done ? `Mark "${task.title}" not done` : `Mark "${task.title}" done`}
                          className={`task-checkbox ${task.done ? 'checked' : ''}`}
                          onClick={() => onToggleDone(task)}
                          disabled={isBusy}
                        >
                          {task.done && <Check size={12} strokeWidth={2.8} />}
                        </button>

                        <div className="task-content">
                          <p className="task-title">{task.title}</p>

                          {tr?.open && (
                            <div className="translation-block is-compact">
                              {tr.loading ? (
                                <span className="translation-meta">Translating...</span>
                              ) : tr.error ? (
                                <span className="translation-error">{tr.error}</span>
                              ) : (
                                <>
                                  <span className="translation-meta">
                                    {tr.targetLang}
                                    {tr.cached ? ' · cached' : ''}
                                  </span>
                                  {tr.translatedText && (
                                    <p className="translation-body">{tr.translatedText}</p>
                                  )}
                                  {tr.warning && (
                                    <p className="translation-warning">{tr.warning}</p>
                                  )}
                                </>
                              )}
                            </div>
                          )}

                          {(isOverdue ||
                            task.priority === 'high' ||
                            task.reminder_at ||
                            task.due_hint ||
                            assignee ||
                            assignedBy ||
                            hasRecurrence) && (
                            <div className="task-tags">
                              {assignee && (
                                <span className="assignee-chip">
                                  <span className="assignee-avatar" aria-hidden="true">
                                    {getMemberInitials(assignee.name)}
                                  </span>
                                  <span>{assignee.name}</span>
                                </span>
                              )}
                              {assignedBy && (
                                <span className="assigned-by-meta">
                                  Assigned by {assignedBy.name}
                                </span>
                              )}
                              {isOverdue && (
                                <span className="overdue-marker">
                                  <AlertTriangle size={11} strokeWidth={2.2} />
                                  <span>Overdue</span>
                                </span>
                              )}
                              {hasRecurrence && (
                                <span className="recurrence-meta">
                                  <Repeat size={11} strokeWidth={2.1} />
                                  <span>{task.recurrence}</span>
                                </span>
                              )}
                              {task.priority === 'high' && (
                                <span className="priority-marker">
                                  <Flag size={11} strokeWidth={2.2} />
                                  <span>Priority</span>
                                </span>
                              )}
                              {task.reminder_at && (
                                <span className="reminder-meta">
                                  <Bell size={11} strokeWidth={2} />
                                  <span>{formatReminderLabel(task.reminder_at)}</span>
                                </span>
                              )}
                              {task.due_hint && !task.reminder_at && (
                                <span className="due-hint-meta">
                                  <Clock size={11} strokeWidth={2} />
                                  <span>{task.due_hint}</span>
                                </span>
                              )}
                            </div>
                          )}

                          {(isAssignedToMe || canClaimUnassigned) && (
                            <div className="task-family-actions">
                              {isAssignedToMe && (
                                <>
                                  <button
                                    type="button"
                                    className="task-action-pill is-primary"
                                    onClick={() => onToggleDone(task)}
                                    disabled={isBusy}
                                  >
                                    <Check size={11} strokeWidth={2.5} />
                                    <span>Done</span>
                                  </button>
                                  {onMarkCantDo && (
                                    <button
                                      type="button"
                                      className="task-action-pill"
                                      onClick={() => void onMarkCantDo(task)}
                                      disabled={isBusy}
                                    >
                                      <span>Can&apos;t do</span>
                                    </button>
                                  )}
                                </>
                              )}
                              {canClaimUnassigned && onClaimTask && (
                                <button
                                  type="button"
                                  className="task-action-pill"
                                  onClick={() => void onClaimTask(task)}
                                  disabled={isBusy}
                                >
                                  <Hand size={11} strokeWidth={2.1} />
                                  <span>I&apos;ll do it</span>
                                </button>
                              )}
                            </div>
                          )}

                          {isEditingReminder && (
                            <div className="reminder-editor">
                              <input
                                type="datetime-local"
                                className="reminder-input"
                                value={draftReminderLocal}
                                onChange={(e) => setDraftReminderLocal(e.target.value)}
                                aria-label={`Reminder date and time for ${task.title}`}
                              />
                              <div className="reminder-editor-actions">
                                <button
                                  type="button"
                                  className="reminder-action-save"
                                  onClick={() => void saveReminder(task.id)}
                                  disabled={isBusy || !draftReminderLocal}
                                >
                                  Save
                                </button>
                                {task.reminder_at && (
                                  <button
                                    type="button"
                                    className="reminder-action-clear"
                                    onClick={() => void clearReminder(task.id)}
                                    disabled={isBusy}
                                  >
                                    Clear
                                  </button>
                                )}
                                <button
                                  type="button"
                                  className="reminder-action-cancel"
                                  onClick={() => setEditingReminderId(null)}
                                  aria-label="Cancel reminder edit"
                                >
                                  <X size={13} strokeWidth={2} />
                                </button>
                              </div>
                            </div>
                          )}
                        </div>

                        <div className="task-actions">
                          <button
                            type="button"
                            className={`task-icon-btn ${tr?.open ? 'has-reminder' : ''}`}
                            onClick={() => void handleToggleTaskTranslate(task, trKey)}
                            disabled={tr?.loading}
                            aria-label={
                              tr?.open
                                ? `Hide translation for "${task.title}"`
                                : `Translate "${task.title}"`
                            }
                            title={tr?.open ? 'Hide translation' : 'Translate'}
                          >
                            {tr?.loading ? (
                              <Loader2 className="icon-spin" size={13} strokeWidth={2} />
                            ) : (
                              <Languages size={14} strokeWidth={1.8} />
                            )}
                          </button>
                          {!task.done && (
                            <button
                              type="button"
                              className={`task-icon-btn ${task.reminder_at ? 'has-reminder' : ''}`}
                              onClick={() =>
                                isEditingReminder
                                  ? setEditingReminderId(null)
                                  : openReminderEditor(task)
                              }
                              disabled={isBusy}
                              aria-label={
                                task.reminder_at
                                  ? `Edit reminder for "${task.title}"`
                                  : `Set reminder for "${task.title}"`
                              }
                            >
                              <Bell size={14} strokeWidth={1.8} />
                            </button>
                          )}
                          <button
                            type="button"
                            className="task-delete"
                            onClick={() => onDeleteTask(task.id)}
                            disabled={isBusy}
                            aria-label={`Delete task "${task.title}"`}
                          >
                            <Trash2 size={15} strokeWidth={1.8} />
                          </button>
                        </div>
                      </motion.li>
                    )
                  })}
                </AnimatePresence>
              </ul>
            )}
          </div>
        )
      })}
    </section>
  )
}
