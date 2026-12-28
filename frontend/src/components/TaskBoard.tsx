import { useState } from 'react'
import {
  AlertTriangle,
  Bell,
  Calendar,
  Check,
  Clock,
  Flag,
  Inbox,
  Sunrise,
  Trash2,
  X,
} from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import type { Task, WhenBucket } from '../types'
import {
  formatReminderLabel,
  isoToIstDatetimeLocal,
  istDatetimeLocalToIso,
} from '../utils/time'

interface TaskBoardProps {
  spaceName: string
  tasks: Task[]
  isLoading: boolean
  pendingTaskIds: Set<number>
  onToggleDone: (task: Task) => void
  onUpdateReminder: (taskId: number, reminderAt: string | null) => Promise<void>
  onDeleteTask: (taskId: number) => void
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
  return tasks.filter((t) => t.when === bucket && !(!t.done && t.overdue))
}

export function TaskBoard({
  spaceName,
  tasks,
  isLoading,
  pendingTaskIds,
  onToggleDone,
  onUpdateReminder,
  onDeleteTask,
}: TaskBoardProps) {
  const [editingReminderId, setEditingReminderId] = useState<number | null>(null)
  const [draftReminderLocal, setDraftReminderLocal] = useState('')
  const boardIsCompletelyEmpty = !isLoading && tasks.length === 0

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
    <section className="board-grid" aria-label="Task board">
      {COLUMNS.map((col) => {
        const columnTasks = tasksForColumn(tasks, col.key)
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
                    ? `No tasks yet for ${spaceName} — just rambl.`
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

                    return (
                      <motion.li
                        key={task.id}
                        layout
                        initial={{ opacity: 0, y: 8 }}
                        animate={{ opacity: 1, y: 0 }}
                        exit={{ opacity: 0, scale: 0.97 }}
                        transition={{ duration: 0.18, ease: 'easeOut' }}
                        className={`task-card ${task.done ? 'is-done' : ''} ${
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

                          {(isOverdue || task.priority === 'high' || task.reminder_at || task.due_hint) && (
                            <div className="task-tags">
                              {isOverdue && (
                                <span className="overdue-marker">
                                  <AlertTriangle size={11} strokeWidth={2.2} />
                                  <span>Overdue</span>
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
