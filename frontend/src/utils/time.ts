const IST_TIMEZONE = 'Asia/Kolkata'

function istDateKey(date: Date): string {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: IST_TIMEZONE,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).formatToParts(date)
  const year = parts.find((p) => p.type === 'year')?.value ?? '0000'
  const month = parts.find((p) => p.type === 'month')?.value ?? '01'
  const day = parts.find((p) => p.type === 'day')?.value ?? '01'
  return `${year}-${month}-${day}`
}

export function formatReminderLabel(isoString: string): string {
  const parsed = new Date(isoString)
  if (Number.isNaN(parsed.getTime())) {
    return isoString
  }

  const timeLabel = new Intl.DateTimeFormat('en-IN', {
    timeZone: IST_TIMEZONE,
    hour: 'numeric',
    minute: '2-digit',
    hour12: true,
  })
    .format(parsed)
    .toUpperCase()

  const now = new Date()
  const todayKey = istDateKey(now)
  const tomorrowKey = istDateKey(new Date(now.getTime() + 86_400_000))
  const targetKey = istDateKey(parsed)

  if (targetKey === todayKey) {
    return `${timeLabel} today`
  }
  if (targetKey === tomorrowKey) {
    return `${timeLabel} tomorrow`
  }

  const dateLabel = new Intl.DateTimeFormat('en-IN', {
    timeZone: IST_TIMEZONE,
    day: 'numeric',
    month: 'short',
  }).format(parsed)
  return `${timeLabel}, ${dateLabel}`
}

export function formatFetchedTime(isoString: string | null): string {
  if (!isoString) return ''
  const parsed = new Date(isoString)
  if (Number.isNaN(parsed.getTime())) {
    return ''
  }
  const formatted = new Intl.DateTimeFormat('en-IN', {
    timeZone: IST_TIMEZONE,
    day: 'numeric',
    month: 'short',
    hour: 'numeric',
    minute: '2-digit',
    hour12: true,
  }).format(parsed)
  return `${formatted} IST`
}

export function isoToIstDatetimeLocal(isoString: string | null): string {
  const target = isoString ? new Date(isoString) : new Date(Date.now() + 3_600_000)
  if (Number.isNaN(target.getTime())) {
    return ''
  }
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: IST_TIMEZONE,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).formatToParts(target)

  const year = parts.find((p) => p.type === 'year')?.value ?? '2026'
  const month = parts.find((p) => p.type === 'month')?.value ?? '01'
  const day = parts.find((p) => p.type === 'day')?.value ?? '01'
  let hour = parts.find((p) => p.type === 'hour')?.value ?? '09'
  if (hour === '24') hour = '00'
  const minute = parts.find((p) => p.type === 'minute')?.value ?? '00'
  return `${year}-${month}-${day}T${hour}:${minute}`
}

export function istDatetimeLocalToIso(localValue: string): string | null {
  const trimmed = localValue.trim()
  if (!trimmed) return null
  if (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(trimmed)) {
    return `${trimmed}:00+05:30`
  }
  if (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$/.test(trimmed)) {
    return `${trimmed}+05:30`
  }
  return null
}

export function isSafeHttpUrl(url: string | null | undefined): url is string {
  if (!url) return false
  return url.startsWith('https://') || url.startsWith('http://')
}
