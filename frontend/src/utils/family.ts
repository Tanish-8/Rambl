import type { FamilyRole } from '../types'

export const FAMILY_ROLE_OPTIONS: ReadonlyArray<{ value: FamilyRole; label: string }> = [
  { value: 'dad', label: 'Dad' },
  { value: 'mom', label: 'Mom' },
  { value: 'son', label: 'Son' },
  { value: 'daughter', label: 'Daughter' },
  { value: 'other', label: 'Other' },
]

export const FAMILY_ROLE_LABELS: Record<FamilyRole, string> = {
  dad: 'Dad',
  mom: 'Mom',
  son: 'Son',
  daughter: 'Daughter',
  parent: 'Parent',
  child: 'Child',
  spouse: 'Spouse',
  sibling: 'Sibling',
  other: 'Other',
}

export function getMemberInitials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean)
  if (parts.length === 0) return '?'
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase()
  return `${parts[0][0]}${parts[1][0]}`.toUpperCase()
}
