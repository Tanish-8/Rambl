import { useCallback, useEffect, useRef, useState } from 'react'
import { markNotificationRead, pollFamilyNotifications } from '../api'
import type { MemberNotification } from '../types'

const FAMILY_POLL_MS = 20_000
const SPEAK_ALERTS_STORAGE = 'rambl.family.speakAlerts'

function readSpeakAlertsPref(): boolean {
  try {
    return window.localStorage.getItem(SPEAK_ALERTS_STORAGE) === 'true'
  } catch {
    return false
  }
}

export function useFamilyNotifications(
  profileId: string | null,
  memberId: number | null,
  enabled: boolean,
  onSyncFamily?: () => Promise<void> | void,
) {
  const [notifications, setNotifications] = useState<MemberNotification[]>([])
  const [speakAlerts, setSpeakAlerts] = useState<boolean>(readSpeakAlertsPref)
  const announcedIdsRef = useRef<Set<number>>(new Set())
  const speakAlertsRef = useRef<boolean>(speakAlerts)
  const onSyncFamilyRef = useRef(onSyncFamily)

  useEffect(() => {
    speakAlertsRef.current = speakAlerts
  }, [speakAlerts])

  useEffect(() => {
    onSyncFamilyRef.current = onSyncFamily
  }, [onSyncFamily])

  const toggleSpeakAlerts = useCallback(() => {
    setSpeakAlerts((prev) => {
      const next = !prev
      try {
        window.localStorage.setItem(SPEAK_ALERTS_STORAGE, next ? 'true' : 'false')
      } catch {
        // Ignore storage issues.
      }
      return next
    })
  }, [])

  const announceNew = useCallback((items: MemberNotification[]) => {
    for (const item of items) {
      if (item.read_at !== null || announcedIdsRef.current.has(item.id)) {
        continue
      }
      announcedIdsRef.current.add(item.id)

      if (
        typeof window !== 'undefined' &&
        'Notification' in window &&
        window.Notification.permission === 'granted'
      ) {
        try {
          new window.Notification('Rambl Family', {
            body: item.message,
            tag: `rambl-family-notif-${item.id}`,
          })
        } catch {
          // Degrade silently to in-app toast.
        }
      }

      if (
        speakAlertsRef.current &&
        typeof window !== 'undefined' &&
        'speechSynthesis' in window
      ) {
        try {
          const utterance = new SpeechSynthesisUtterance(item.message)
          window.speechSynthesis.speak(utterance)
        } catch {
          // Ignore browser speech synthesis failures.
        }
      }
    }
  }, [])

  const fetchNow = useCallback(async () => {
    if (!enabled || !profileId || memberId === null) return
    try {
      const res = await pollFamilyNotifications(profileId, memberId)
      setNotifications(res.notifications)
      announceNew(res.notifications)
    } catch {
      // Polling failure should never interrupt the dashboard.
    }
  }, [enabled, profileId, memberId, announceNew])

  useEffect(() => {
    announcedIdsRef.current.clear()
    if (!enabled || !profileId) {
      return
    }
    let cancelled = false
    const activeProfile = profileId
    const activeMember = memberId

    async function poll(isInitial: boolean) {
      // Sync shared family board/groceries/members on every 20s poll tick so newly assigned
      // tasks appear on all open family devices without manual reload.
      if (!isInitial) {
        try {
          await onSyncFamilyRef.current?.()
        } catch {
          // Non-blocking.
        }
      }
      if (activeMember === null || cancelled) {
        return
      }
      try {
        const res = await pollFamilyNotifications(activeProfile, activeMember)
        if (!cancelled) {
          const hadNewUnread = res.notifications.some(
            (n) => n.read_at === null && !announcedIdsRef.current.has(n.id),
          )
          setNotifications(res.notifications)
          announceNew(res.notifications)
          // If initial poll already saw a fresh unread notification, immediately ensure board is fresh
          if (isInitial && hadNewUnread) {
            void onSyncFamilyRef.current?.()
          }
        }
      } catch {
        // Polling failure should never interrupt the dashboard.
      }
    }

    void poll(true)
    const timer = window.setInterval(() => {
      void poll(false)
    }, FAMILY_POLL_MS)
    return () => {
      cancelled = true
      window.clearInterval(timer)
    }
  }, [enabled, profileId, memberId, announceNew])

  const markRead = useCallback(
    async (notificationId: number) => {
      if (!profileId || memberId === null) return
      setNotifications((prev) =>
        prev.map((n) =>
          n.id === notificationId ? { ...n, read_at: new Date().toISOString() } : n,
        ),
      )
      try {
        await markNotificationRead(profileId, memberId, notificationId)
      } catch {
        // Non-blocking.
      }
    },
    [profileId, memberId],
  )

  const activeNotifications =
    enabled && profileId && memberId !== null
      ? notifications.filter((n) => n.profile_id === profileId && n.member_id === memberId)
      : []
  const unreadNotifications = activeNotifications.filter((n) => n.read_at === null)

  return {
    notifications: activeNotifications,
    unreadNotifications,
    speakAlerts,
    toggleSpeakAlerts,
    markRead,
    refreshNow: fetchNow,
  }
}
