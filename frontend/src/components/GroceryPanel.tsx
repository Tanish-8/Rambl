import { useState, type FormEvent } from 'react'
import { Check, Eraser, Plus, ShoppingBasket, Trash2 } from 'lucide-react'
import type { GroceryItem } from '../types'

interface GroceryPanelProps {
  spaceName: string
  items: GroceryItem[]
  isLoading: boolean
  onAddItem: (name: string, quantityText: string | null) => Promise<void>
  onToggleDone: (item: GroceryItem) => Promise<void>
  onDeleteItem: (itemId: number) => Promise<void>
  onClearDone: () => Promise<void>
}

export function GroceryPanel({
  spaceName,
  items,
  isLoading,
  onAddItem,
  onToggleDone,
  onDeleteItem,
  onClearDone,
}: GroceryPanelProps) {
  const [name, setName] = useState('')
  const [quantity, setQuantity] = useState('')
  const [isSaving, setIsSaving] = useState(false)

  const pendingCount = items.filter((i) => !i.done).length
  const doneCount = items.filter((i) => i.done).length

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const trimmed = name.trim()
    if (!trimmed || isSaving) return
    setIsSaving(true)
    try {
      await onAddItem(trimmed, quantity.trim() || null)
      setName('')
      setQuantity('')
    } finally {
      setIsSaving(false)
    }
  }

  return (
    <section id="grocery-section" className="khata-panel grocery-panel" aria-label={`Shared grocery list for ${spaceName}`}>
      <header className="khata-header">
        <div className="khata-title-group">
          <ShoppingBasket size={16} strokeWidth={2} className="briefing-icon" />
          <h2 className="briefing-heading">Shared grocery list</h2>
          <span className="briefing-profile-tag">
            {pendingCount} pending
          </span>
        </div>

        {doneCount > 0 && (
          <button
            type="button"
            className="subtle-action-button"
            onClick={() => void onClearDone()}
          >
            <Eraser size={13} strokeWidth={2} />
            <span>Clear done ({doneCount})</span>
          </button>
        )}
      </header>

      <form className="grocery-add-form" onSubmit={handleSubmit}>
        <input
          type="text"
          className="form-control"
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="Add grocery item — e.g. Palak, Tomatoes, Milk"
          maxLength={120}
          disabled={isSaving}
        />
        <input
          type="text"
          className="form-control"
          value={quantity}
          onChange={(e) => setQuantity(e.target.value)}
          placeholder="Qty (optional, e.g. 1kg)"
          maxLength={80}
          disabled={isSaving}
        />
        <button
          type="submit"
          className="text-submit-button"
          disabled={!name.trim() || isSaving}
        >
          <Plus size={14} strokeWidth={2} />
          <span>Add</span>
        </button>
      </form>

      {isLoading ? (
        <p className="khata-empty">Loading grocery list...</p>
      ) : items.length === 0 ? (
        <p className="khata-empty">
          No grocery items yet for {spaceName} — say &ldquo;palak, tomatoes 1kg, milk add
          cheyyi&rdquo; or add above.
        </p>
      ) : (
        <ul className="grocery-list">
          {items.map((item) => (
            <li key={item.id} className={`grocery-row ${item.done ? 'is-done' : ''}`}>
              <button
                type="button"
                role="checkbox"
                aria-checked={item.done}
                aria-label={item.done ? `Uncheck ${item.name}` : `Check off ${item.name}`}
                className={`task-checkbox ${item.done ? 'checked' : ''}`}
                onClick={() => void onToggleDone(item)}
              >
                {item.done && <Check size={12} strokeWidth={2.8} />}
              </button>

              <div className="grocery-item-main">
                <span className="grocery-item-name">{item.name}</span>
                {item.quantity_text && (
                  <span className="grocery-item-qty">{item.quantity_text}</span>
                )}
              </div>

              <button
                type="button"
                className="task-delete"
                onClick={() => void onDeleteItem(item.id)}
                aria-label={`Remove ${item.name}`}
              >
                <Trash2 size={14} strokeWidth={1.8} />
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
