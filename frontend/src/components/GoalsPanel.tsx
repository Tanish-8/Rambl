import { Calendar, Check, RotateCcw, Target, Trash2, X } from 'lucide-react'
import { motion } from 'motion/react'
import type { Goal, GoalStatus } from '../types'

interface GoalsPanelProps {
  goals: Goal[]
  isLoading: boolean
  pendingGoalIds: Set<number>
  onUpdateStatus: (goalId: number, status: GoalStatus) => Promise<void>
  onDeleteGoal: (goalId: number) => Promise<void>
}

function formatDaysLeft(daysLeft: number | null): string | null {
  if (daysLeft === null) return null
  if (daysLeft === 0) return 'Target today'
  if (daysLeft === 1) return '1 day left'
  if (daysLeft > 1) return `${daysLeft} days left`
  const past = Math.abs(daysLeft)
  return past === 1 ? '1 day past target' : `${past} days past target`
}

export function GoalsPanel({
  goals,
  isLoading,
  pendingGoalIds,
  onUpdateStatus,
  onDeleteGoal,
}: GoalsPanelProps) {
  const activeCount = goals.filter((g) => g.status === 'active').length

  return (
    <section id="goals-section" className="goals-panel" aria-label="Long-term goals">
      <div className="goals-header">
        <div className="goals-title-row">
          <Target size={16} strokeWidth={2} className="briefing-icon" />
          <h2 className="goals-heading">Goals</h2>
          {activeCount > 0 && (
            <span className="goals-count">{activeCount} active</span>
          )}
        </div>
        <span className="goals-caption">Long-term targets, separate from daily tasks</span>
      </div>

      {isLoading ? (
        <div className="goals-skeleton-grid" aria-busy="true">
          <div className="task-skeleton" />
          <div className="task-skeleton" />
        </div>
      ) : goals.length === 0 ? (
        <p className="goals-empty">
          Rambl a long-term goal — &lsquo;by end of the year I want to…&rsquo;
        </p>
      ) : (
        <div className="goals-grid">
          {goals.map((goal) => {
            const isBusy = pendingGoalIds.has(goal.id)
            const daysText = goal.status === 'active' ? formatDaysLeft(goal.days_left) : null
            const targetDisplay = goal.target_hint || goal.target_date

            return (
              <motion.article
                key={goal.id}
                className={`goal-card is-${goal.status}`}
                initial={{ opacity: 0, y: 4 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.16 }}
              >
                <div className="goal-card-top">
                  <h3 className="goal-title">{goal.title}</h3>
                  {goal.status !== 'active' && (
                    <span className={`goal-status-label is-${goal.status}`}>
                      {goal.status === 'achieved' ? 'Achieved' : 'Dropped'}
                    </span>
                  )}
                </div>

                {(targetDisplay || daysText) && (
                  <div className="goal-meta-row">
                    {targetDisplay && (
                      <span className="goal-target-hint">
                        <Calendar size={12} strokeWidth={2} />
                        <span>{targetDisplay}</span>
                      </span>
                    )}
                    {daysText && (
                      <span
                        className={`goal-days-left ${
                          goal.days_left !== null && goal.days_left < 0 ? 'is-past' : ''
                        }`}
                      >
                        {daysText}
                      </span>
                    )}
                  </div>
                )}

                {goal.note && <p className="goal-note">{goal.note}</p>}

                <div className="goal-actions">
                  {goal.status === 'active' ? (
                    <>
                      <button
                        type="button"
                        className="task-action-pill is-primary"
                        onClick={() => void onUpdateStatus(goal.id, 'achieved')}
                        disabled={isBusy}
                      >
                        <Check size={12} strokeWidth={2.4} />
                        <span>Achieved</span>
                      </button>
                      <button
                        type="button"
                        className="task-action-pill"
                        onClick={() => void onUpdateStatus(goal.id, 'dropped')}
                        disabled={isBusy}
                      >
                        <X size={12} strokeWidth={2.2} />
                        <span>Drop</span>
                      </button>
                    </>
                  ) : (
                    <button
                      type="button"
                      className="task-action-pill"
                      onClick={() => void onUpdateStatus(goal.id, 'active')}
                      disabled={isBusy}
                    >
                      <RotateCcw size={12} strokeWidth={2} />
                      <span>Reopen</span>
                    </button>
                  )}

                  <button
                    type="button"
                    className="goal-delete-btn"
                    onClick={() => void onDeleteGoal(goal.id)}
                    disabled={isBusy}
                    aria-label={`Delete goal ${goal.title}`}
                  >
                    <Trash2 size={13} strokeWidth={1.9} />
                    <span>Delete</span>
                  </button>
                </div>
              </motion.article>
            )
          })}
        </div>
      )}
    </section>
  )
}
