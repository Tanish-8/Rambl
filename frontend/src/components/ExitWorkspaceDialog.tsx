import { useEffect } from 'react'
import { LogOut, X } from 'lucide-react'

interface ExitWorkspaceDialogProps {
  open: boolean
  spaceName: string
  onCancel: () => void
  onConfirm: () => void
}

export function ExitWorkspaceDialog({
  open,
  spaceName,
  onCancel,
  onConfirm,
}: ExitWorkspaceDialogProps) {
  useEffect(() => {
    if (!open) return
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        onCancel()
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => {
      window.removeEventListener('keydown', onKeyDown)
    }
  }, [open, onCancel])

  if (!open) return null

  return (
    <div
      className="modal-backdrop"
      role="presentation"
      onClick={(event) => {
        if (event.target === event.currentTarget) {
          onCancel()
        }
      }}
    >
      <div
        className="modal-card"
        role="dialog"
        aria-modal="true"
        aria-labelledby="exit-workspace-title"
        aria-describedby="exit-workspace-desc"
      >
        <div className="modal-header">
          <div className="modal-title-group">
            <span className="pastel-chip is-violet">
              <LogOut size={16} strokeWidth={2} />
            </span>
            <h2 id="exit-workspace-title" className="modal-title">
              Leave this workspace?
            </h2>
          </div>
          <button
            type="button"
            className="banner-dismiss"
            onClick={onCancel}
            aria-label="Close dialog"
          >
            <X size={16} strokeWidth={2} />
          </button>
        </div>

        <p id="exit-workspace-desc" className="modal-body">
          Leave this workspace on this device? Your space (<strong>{spaceName}</strong>) and data
          stay saved.
        </p>

        <div className="modal-actions">
          <button type="button" className="subtle-action-button" onClick={onCancel}>
            Stay here
          </button>
          <button type="button" className="briefing-button" onClick={onConfirm}>
            <LogOut size={14} strokeWidth={2.1} />
            <span>Leave workspace</span>
          </button>
        </div>
      </div>
    </div>
  )
}
