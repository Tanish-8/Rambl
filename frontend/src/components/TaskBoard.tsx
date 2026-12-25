import { Calendar, Check, Clock, Flag, Inbox, Sunrise, Trash2 } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import type { Task, WhenBucket } from '../types'

interface TaskBoardProps {
  tasks: Task[]
  isLoading: boolean
  pendingTaskIds: Set<number>
  onToggleDone: (task: Task) => void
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

export function TaskBoard({
  tasks,
  isLoading,
  pendingTaskIds,
  onToggleDone,
  onDeleteTask,
}: TaskBoardProps) {
  return (
    <section className="board-grid" aria-label="Task board">
      {COLUMNS.map((col) => {
        const columnTasks = tasks.filter((t) => t.when === col.key)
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
                <p className="column-empty-title">{col.emptyTitle}</p>
                <p className="column-empty-hint">{col.emptyCue}</p>
              </div>
            ) : (
              <ul className="task-list">
                <AnimatePresence initial={false}>
                  {columnTasks.map((task) => {
                    const isBusy = pendingTaskIds.has(task.id)
                    return (
                      <motion.li
                        key={task.id}
                        layout
                        initial={{ opacity: 0, y: 8 }}
                        animate={{ opacity: 1, y: 0 }}
                        exit={{ opacity: 0, scale: 0.97 }}
                        transition={{ duration: 0.18, ease: 'easeOut' }}
                        className={`task-card ${task.done ? 'is-done' : ''} ${
                          task.priority === 'high' && !task.done ? 'is-high' : ''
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

                          {(task.priority === 'high' || task.due_hint) && (
                            <div className="task-tags">
                              {task.priority === 'high' && (
                                <span className="priority-marker">
                                  <Flag size={11} strokeWidth={2.2} />
                                  <span>Priority</span>
                                </span>
                              )}
                              {task.due_hint && (
                                <span className="due-hint-meta">
                                  <Clock size={11} strokeWidth={2} />
                                  <span>{task.due_hint}</span>
                                </span>
                              )}
                            </div>
                          )}
                        </div>

                        <button
                          type="button"
                          className="task-delete"
                          onClick={() => onDeleteTask(task.id)}
                          disabled={isBusy}
                          aria-label={`Delete task "${task.title}"`}
                        >
                          <Trash2 size={15} strokeWidth={1.8} />
                        </button>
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
