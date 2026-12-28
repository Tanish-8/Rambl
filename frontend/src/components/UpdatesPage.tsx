import { useState } from 'react'
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  Bell,
  BellRing,
  Check,
  CheckCheck,
  Clock,
  Target,
} from 'lucide-react'
import type { Goal, MemberNotification, Profile, Task } from '../types'
import { formatReminderLabel } from '../utils/time'

type UpdatesFilter = 'all' | 'unread' | 'deadlines'

interface UpdatesPageProps {
  profile: Profile
  isFamilySpace: boolean
  hasClaimedMember: boolean
  notifications: MemberNotification[]
  unreadNotifications: MemberNotification[]
  tasks: Task[]
  goals: Goal[]
  onMarkRead: (notificationId: number) => Promise<void>
  onMarkAllRead: () => Promise<void>
  onInspectNotification: (notif: MemberNotification) => Promise<void>
  onInspectTask: (taskId: number) => void
  onInspectGoals: () => void
  onBackHome: () => void
}

function formatShortTime(iso: string): string {
  const ms = Date.parse(iso)
  if (Number.isNaN(ms)) return ''
  try {
    return new Intl.DateTimeFormat('en-IN', {
      day: 'numeric',
      month: 'short',
      hour: 'numeric',
      minute: '2-digit',
    }).format(new Date(ms))
  } catch {
    return ''
  }
}

function getNotificationBadgeLabel(notif: MemberNotification): string {
  if (notif.read_at === null) return 'Unread'
  if (notif.kind === 'completed') return 'Completed'
  if (notif.kind === 'reminder_due') return 'Reminder'
  return 'Assigned'
}

export default function UpdatesPage({
  profile,
  isFamilySpace,
  hasClaimedMember,
  notifications,
  unreadNotifications,
  tasks,
  goals,
  onMarkRead,
  onMarkAllRead,
  onInspectNotification,
  onInspectTask,
  onInspectGoals,
  onBackHome,
}: UpdatesPageProps) {
  const [filter, setFilter] = useState<UpdatesFilter>('all')
  const [isMarkingAll, setIsMarkingAll] = useState(false)

  const overdueTasks = tasks
    .filter((t) => !t.done && t.overdue)
    .sort((a, b) => b.id - a.id)

  const upcomingReminders = tasks
    .filter((t) => !t.done && !t.overdue && Boolean(t.reminder_at))
    .sort((a, b) => {
      const aMs = a.reminder_at ? Date.parse(a.reminder_at) : Number.MAX_SAFE_INTEGER
      const bMs = b.reminder_at ? Date.parse(b.reminder_at) : Number.MAX_SAFE_INTEGER
      return aMs - bMs
    })

  const activeGoals = goals.filter((g) => g.status === 'active')
  const nearestGoal = [...activeGoals].sort((a, b) => {
    const aDays = a.days_left ?? Number.MAX_SAFE_INTEGER
    const bDays = b.days_left ?? Number.MAX_SAFE_INTEGER
    return aDays - bDays
  })[0] ?? null

  const deadlinesCount =
    overdueTasks.length + upcomingReminders.length + (nearestGoal ? 1 : 0)

  const visibleNotifications =
    filter === 'deadlines'
      ? []
      : filter === 'unread'
        ? unreadNotifications
        : notifications

  const showDeadlines = filter === 'all' || filter === 'deadlines'
  const totalVisible =
    visibleNotifications.length + (showDeadlines ? deadlinesCount : 0)

  async function handleMarkAll() {
    if (unreadNotifications.length === 0 || isMarkingAll) return
    setIsMarkingAll(true)
    try {
      await onMarkAllRead()
    } finally {
      setIsMarkingAll(false)
    }
  }

  return (
    <section className="workspace-page" aria-label="Workspace updates">
      <header className="workspace-page-header">
        <div className="workspace-page-title-block">
          <button type="button" className="subtle-action-button" onClick={onBackHome}>
            <ArrowLeft size={14} strokeWidth={2} />
            <span>Back to Home</span>
          </button>
          <h1 className="workspace-page-title">Updates</h1>
          <p className="workspace-page-sub">
            {isFamilySpace
              ? hasClaimedMember
                ? `Family notifications, overdue items, reminders, and nearest goal for ${profile.name}.`
                : `Overdue items, reminders, and nearest goal for ${profile.name}. Pick your identity in Admin to receive personal family alerts.`
              : `Overdue tasks, timed reminders, and nearest goal for ${profile.name}.`}
          </p>
        </div>

        {unreadNotifications.length > 0 && (
          <button
            type="button"
            className="subtle-action-button"
            onClick={() => void handleMarkAll()}
            disabled={isMarkingAll}
          >
            <CheckCheck size={14} strokeWidth={2} />
            <span>
              {isMarkingAll
                ? 'Marking read...'
                : `Mark all read (${unreadNotifications.length})`}
            </span>
          </button>
        )}
      </header>

      {/* Filter Pills */}
      <div className="updates-filter-row" role="tablist" aria-label="Filter updates">
        <button
          type="button"
          role="tab"
          aria-selected={filter === 'all'}
          className={`filter-pill ${filter === 'all' ? 'is-active' : ''}`}
          onClick={() => setFilter('all')}
        >
          <span>All</span>
          <span className="filter-pill-count">{notifications.length + deadlinesCount}</span>
        </button>

        <button
          type="button"
          role="tab"
          aria-selected={filter === 'unread'}
          className={`filter-pill ${filter === 'unread' ? 'is-active' : ''}`}
          onClick={() => setFilter('unread')}
        >
          <span>Unread</span>
          <span className="filter-pill-count">{unreadNotifications.length}</span>
        </button>

        <button
          type="button"
          role="tab"
          aria-selected={filter === 'deadlines'}
          className={`filter-pill ${filter === 'deadlines' ? 'is-active' : ''}`}
          onClick={() => setFilter('deadlines')}
        >
          <span>Deadlines</span>
          <span className="filter-pill-count">{deadlinesCount}</span>
        </button>
      </div>

      {/* Feed List or Empty State */}
      {totalVisible === 0 ? (
        <div className="updates-empty-card">
          <span className="pastel-chip is-mint">
            <Bell size={16} strokeWidth={2} />
          </span>
          <h2 className="settings-card-title">All caught up</h2>
          <p className="settings-honest-note">
            {filter === 'unread'
              ? isFamilySpace
                ? 'No unread family notifications right now.'
                : 'Family notification alerts only appear inside shared Family spaces.'
              : filter === 'deadlines'
                ? 'No overdue tasks, timed reminders, or active goals lined up right now.'
                : `Nothing urgent waiting in ${profile.name}.`}
          </p>
        </div>
      ) : (
        <div className="updates-list">
          {/* Family Notifications */}
          {visibleNotifications.map((notif) => {
            const isUnread = notif.read_at === null
            return (
              <article
                key={`notif-${notif.id}`}
                className={`update-item-card ${isUnread ? 'is-unread' : ''}`}
              >
                <span className={`pastel-chip ${isUnread ? 'is-violet' : 'is-lilac'}`}>
                  <BellRing size={15} strokeWidth={2} />
                </span>

                <div className="update-item-body">
                  <div className="update-item-top">
                    <span
                      className={`update-status-pill ${isUnread ? 'is-accent' : 'is-muted'}`}
                    >
                      {getNotificationBadgeLabel(notif)}
                    </span>
                    <span className="update-time-meta">{formatShortTime(notif.created_at)}</span>
                  </div>
                  <p className="update-item-message">{notif.message}</p>
                </div>

                <div className="update-item-actions">
                  {isUnread && (
                    <button
                      type="button"
                      className="subtle-action-button compact-btn"
                      onClick={() => void onMarkRead(notif.id)}
                    >
                      <Check size={13} strokeWidth={2.3} />
                      <span>Mark read</span>
                    </button>
                  )}
                  {notif.task_id !== null && (
                    <button
                      type="button"
                      className="replay-chip"
                      onClick={() => void onInspectNotification(notif)}
                    >
                      <span>Inspect</span>
                      <ArrowRight size={12} strokeWidth={2.2} />
                    </button>
                  )}
                </div>
              </article>
            )
          })}

          {/* Overdue Tasks */}
          {showDeadlines &&
            overdueTasks.map((task) => (
              <article key={`overdue-${task.id}`} className="update-item-card is-overdue">
                <span className="pastel-chip is-violet">
                  <AlertTriangle size={15} strokeWidth={2} />
                </span>

                <div className="update-item-body">
                  <div className="update-item-top">
                    <span className="update-status-pill is-danger">Overdue</span>
                    {task.reminder_at && (
                      <span className="update-time-meta">
                        {formatReminderLabel(task.reminder_at)}
                      </span>
                    )}
                  </div>
                  <p className="update-item-message">{task.title}</p>
                </div>

                <div className="update-item-actions">
                  <button
                    type="button"
                    className="replay-chip"
                    onClick={() => onInspectTask(task.id)}
                  >
                    <span>Inspect</span>
                    <ArrowRight size={12} strokeWidth={2.2} />
                  </button>
                </div>
              </article>
            ))}

          {/* Upcoming Timed Reminders */}
          {showDeadlines &&
            upcomingReminders.map((task) => (
              <article key={`reminder-${task.id}`} className="update-item-card">
                <span className="pastel-chip is-lilac">
                  <Clock size={15} strokeWidth={2} />
                </span>

                <div className="update-item-body">
                  <div className="update-item-top">
                    <span className="update-status-pill is-accent">Reminder</span>
                    {task.reminder_at && (
                      <span className="update-time-meta">
                        {formatReminderLabel(task.reminder_at)}
                      </span>
                    )}
                  </div>
                  <p className="update-item-message">{task.title}</p>
                </div>

                <div className="update-item-actions">
                  <button
                    type="button"
                    className="replay-chip"
                    onClick={() => onInspectTask(task.id)}
                  >
                    <span>Inspect</span>
                    <ArrowRight size={12} strokeWidth={2.2} />
                  </button>
                </div>
              </article>
            ))}

          {/* Nearest Active Goal */}
          {showDeadlines && nearestGoal && (
            <article className="update-item-card">
              <span className="pastel-chip is-mint">
                <Target size={15} strokeWidth={2} />
              </span>

              <div className="update-item-body">
                <div className="update-item-top">
                  <span className="update-status-pill is-mint">Nearest goal</span>
                  {nearestGoal.days_left !== null && (
                    <span className="update-time-meta">
                      {nearestGoal.days_left < 0
                        ? `${Math.abs(nearestGoal.days_left)}d past target`
                        : nearestGoal.days_left === 0
                          ? 'Target today'
                          : `${nearestGoal.days_left}d left`}
                    </span>
                  )}
                </div>
                <p className="update-item-message">
                  {nearestGoal.title}
                  {nearestGoal.target_hint ? ` · ${nearestGoal.target_hint}` : ''}
                </p>
              </div>

              <div className="update-item-actions">
                <button type="button" className="replay-chip" onClick={onInspectGoals}>
                  <span>Inspect</span>
                  <ArrowRight size={12} strokeWidth={2.2} />
                </button>
              </div>
            </article>
          )}
        </div>
      )}
    </section>
  )
}
