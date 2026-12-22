import { useEffect, useState } from 'react'
import { AlertTriangle, ShieldAlert, X } from 'lucide-react'

export function ConfirmDialog({
  open,
  title,
  description,
  confirmLabel = 'Confirm',
  cancelLabel = 'Cancel',
  tone = 'default',
  inputLabel,
  inputPlaceholder,
  inputType = 'text',
  minLength,
  busy = false,
  onConfirm,
  onCancel,
}: {
  open: boolean
  title: string
  description: string
  confirmLabel?: string
  cancelLabel?: string
  tone?: 'default' | 'danger'
  inputLabel?: string
  inputPlaceholder?: string
  inputType?: string
  minLength?: number
  busy?: boolean
  onConfirm: (value: string) => void
  onCancel: () => void
}) {
  const [value, setValue] = useState('')
  const [error, setError] = useState('')

  useEffect(() => {
    if (open) {
      setValue('')
      setError('')
    }
  }, [open])

  useEffect(() => {
    if (!open) return
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !busy) onCancel()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [open, busy, onCancel])

  if (!open) return null

  const submit = () => {
    if (inputLabel && minLength && value.trim().length < minLength) {
      setError(`Please enter at least ${minLength} characters.`)
      return
    }
    onConfirm(value)
  }

  return (
    <div
      className="fixed inset-0 z-50 grid place-items-center bg-slate-950/50 p-4 backdrop-blur-[1px]"
      role="dialog"
      aria-modal="true"
      onClick={() => !busy && onCancel()}
    >
      <div
        className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl dark:border-slate-800 dark:bg-slate-950"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-start gap-3">
            <div
              className={`grid h-10 w-10 shrink-0 place-items-center rounded-xl border ${
                tone === 'danger'
                  ? 'border-rose-200 bg-rose-50 text-rose-600 dark:border-rose-900/50 dark:bg-rose-950/40 dark:text-rose-300'
                  : 'border-amber-200 bg-amber-50 text-amber-700 dark:border-amber-900/50 dark:bg-amber-950/40 dark:text-amber-300'
              }`}
            >
              {tone === 'danger' ? <ShieldAlert size={18} /> : <AlertTriangle size={18} />}
            </div>
            <div>
              <h3 className="text-base font-bold text-[#102b38] dark:text-slate-100">{title}</h3>
              <p className="mt-1 text-xs leading-5 text-slate-600 dark:text-slate-400">{description}</p>
            </div>
          </div>
          <button
            type="button"
            disabled={busy}
            aria-label="Close confirmation"
            onClick={onCancel}
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-slate-800"
          >
            <X size={16} />
          </button>
        </div>

        {inputLabel && (
          <div className="mt-4">
            <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300">
              {inputLabel}
              <input
                autoFocus
                type={inputType}
                className="input mt-1.5"
                placeholder={inputPlaceholder}
                value={value}
                onChange={(event) => {
                  setValue(event.target.value)
                  if (error) setError('')
                }}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' && !busy) {
                    event.preventDefault()
                    submit()
                  }
                }}
              />
            </label>
            {error && <p className="mt-1 text-xs font-medium text-rose-600 dark:text-rose-400">{error}</p>}
          </div>
        )}

        <div className="mt-5 flex justify-end gap-2 border-t border-slate-100 pt-4 dark:border-slate-800">
          <button type="button" disabled={busy} className="btn-secondary" onClick={onCancel}>
            {cancelLabel}
          </button>
          <button
            type="button"
            disabled={busy}
            className={tone === 'danger' ? 'btn-danger' : 'btn-primary'}
            onClick={submit}
          >
            {busy ? 'Processing…' : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  )
}
