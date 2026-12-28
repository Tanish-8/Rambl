import { Users } from 'lucide-react'
import type { FamilyMember, Task } from '../types'
import { getMemberInitials } from '../utils/family'

interface FamilyMembersBarProps {
  members: FamilyMember[]
  tasks: Task[]
  selectedMemberId: number | null
  currentMemberId: number | null
  onSelectMember: (memberId: number | null) => void
}

export function FamilyMembersBar({
  members,
  tasks,
  selectedMemberId,
  currentMemberId,
  onSelectMember,
}: FamilyMembersBarProps) {
  const openTasks = tasks.filter((t) => !t.done)

  return (
    <section className="family-members-bar" aria-label="Filter tasks by family member">
      <div className="family-members-label">
        <Users size={14} strokeWidth={2} />
        <span>Family</span>
      </div>

      <div className="family-members-chips" role="group" aria-label="Family members">
        <button
          type="button"
          className={`member-filter-chip ${selectedMemberId === null ? 'is-selected' : ''}`}
          onClick={() => onSelectMember(null)}
          aria-pressed={selectedMemberId === null}
        >
          <span>All</span>
          <span className="member-chip-count">{openTasks.length}</span>
        </button>

        {members.map((member) => {
          const isSelected = selectedMemberId === member.id
          const isMe = currentMemberId === member.id
          const openCount = openTasks.filter((t) => t.assignee_member_id === member.id).length

          return (
            <button
              key={member.id}
              type="button"
              className={`member-filter-chip ${isSelected ? 'is-selected' : ''}`}
              onClick={() => onSelectMember(isSelected ? null : member.id)}
              aria-pressed={isSelected}
            >
              <span className="member-avatar" aria-hidden="true">
                {getMemberInitials(member.name)}
              </span>
              <span>{member.name}</span>
              {isMe && <span className="member-you-tag">you</span>}
              <span className="member-chip-count">{openCount}</span>
            </button>
          )
        })}

        {members.length === 0 && (
          <span className="family-members-empty">
            No family members added yet — add them or share an invite link in Admin.
          </span>
        )}
      </div>
    </section>
  )
}
