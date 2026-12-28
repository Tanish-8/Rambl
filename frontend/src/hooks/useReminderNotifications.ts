import { useCallback, useEffect, useRef, useState } from 'react'
import type { Task } from '../types'
import { formatReminderLabel } from '../utils/time'

export type ReminderPermissionState = NotificationPermission | 'unsupported'

const NOTIFIED_STORAGE_NAME = 'rambl.reminders.notified'
const POLL_INTERVAL_MS = 30_000

function readNotifiedSet(): Set<string> {
  try {
    const raw = window.localStorage.getItem(NOTIFIED_STORAGE_NAME)
    if (!raw) return new Set()
    const parsed = JSON.parse(raw) as unknown
    if (Array.isArray(parsed)) {
      return new Set(parsed.filter((item): item is string => typeof item === 'string'))
    }
  } catch {
    // Ignore storage read issues.
  }
  return new Set()
}

function writeNotifiedSet(keys: Set<string>): void {
  try {
    const trimmed = Array.from(keys).slice(-200)
    window.localStorage.setItem(NOTIFIED_STORAGE_NAME, JSON.stringify(trimmed))
  } catch {
    // Ignore storage quota issues.
  }
}

function getInitialPermission(): ReminderPermissionState {
  if (typeof window === 'undefined' || !('Notification' in window)) {
    return 'unsupported'
  }
  return window.Notification.permission
}

export function useReminderNotifications(tasks: Task[]) {
  const [permission, setPermission] = useState<ReminderPermissionState>(getInitialPermission)
  const tasksRef = useRef<Task[]>(tasks)

  useEffect(() => {
    tasksRef.current = tasks
  }, [tasks])

  const checkDueReminders = useCallback(() => {
    if (typeof window === 'undefined' || !('Notification' in window)) {
      return
    }
    if (window.Notification.permission !== 'granted') {
      return
    }

    const nowMs = Date.now()
    const notified = readNotifiedSet()
    let changed = false

    for (const task of tasksRef.current) {
      if (task.done || !task.reminder_at) continue
      const dueMs = Date.parse(task.reminder_at)
      if (Number.isNaN(dueMs) || dueMs > nowMs) continue

      const key = `${task.id}:${task.reminder_at}`
      if (notified.has(key)) continue

      try {
        new window.Notification(task.title, {
          body: `Reminder was set for ${formatReminderLabel(task.reminder_at)}.`,
          tag: `rambl-task-${task.id}`,
        })
        notified.add(key)
        changed = true
      } catch {
        // Degrade silently to the in-page Overdue marker.
      }
    }

    if (changed) {
      writeNotifiedSet(notified)
    }
  }, [])

  const enableReminders = useCallback(async () => {
    if (typeof window === 'undefined' || !('Notification' in window)) {
      setPermission('unsupported')
      return
    }
    try {
      const next = await window.Notification.requestPermission()
      setPermission(next)
      if (next === 'granted') {
        checkDueReminders()
      }
    } catch {
      setPermission('denied')
    }
  }, [checkDueReminders])

  useEffect(() => {
    if (permission !== 'granted') {
      return
    }
    checkDueReminders()
    const intervalId = window.setInterval(checkDueReminders, POLL_INTERVAL_MS)
    return () => {
      window.clearInterval(intervalId)
    }
  }, [permission, tasks, checkDueReminders])

  return {
    permission,
    enableReminders,
  }
}
