import type { ReactNode } from 'react'

export type BadgeTone = 'slate' | 'green' | 'amber' | 'rose' | 'blue' | 'teal'

const toneClasses: Record<BadgeTone, string> = {
  slate: 'border-slate-200 bg-slate-100 text-slate-700 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200',
  green: 'border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-900/50 dark:bg-emerald-950/50 dark:text-emerald-300',
  amber: 'border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-900/50 dark:bg-amber-950/50 dark:text-amber-300',
  rose: 'border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-900/50 dark:bg-rose-950/50 dark:text-rose-300',
  blue: 'border-sky-200 bg-sky-50 text-sky-700 dark:border-sky-900/50 dark:bg-sky-950/50 dark:text-sky-300',
  teal: 'border-teal-200 bg-teal-50 text-teal-800 dark:border-teal-900/50 dark:bg-teal-950/50 dark:text-teal-300',
}

export function inferStatusTone(status?: string | null): BadgeTone {
  const s = (status || '').toLowerCase()
  if (['paid', 'posted', 'completed', 'verified', 'dispensed', 'active', 'normal', 'low', 'true', 'ok'].includes(s)) return 'green'
  if (['pending', 'partial', 'partially_paid', 'in_progress', 'collected', 'scheduled', 'confirmed', 'medium', 'borderline', 'open', 'draft'].includes(s)) return 'amber'
  if (['unpaid', 'cancelled', 'no_show', 'critical', 'high', 'failed', 'expired', 'deleted', 'inactive', 'abnormal', 'false'].includes(s)) return 'rose'
  if (['checked_in', 'signed', 'processing', 'sample_collected'].includes(s)) return 'teal'
  return 'slate'
}

export function StatusBadge({
  status,
  tone,
  children,
  className = '',
}: {
  status?: string | null
  tone?: BadgeTone
  children?: ReactNode
  className?: string
}) {
  const resolved = tone ?? inferStatusTone(status)
  const label = children ?? (status ? status.replace(/_/g, ' ') : '—')
  return (
    <span
      className={`status-badge inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[11px] font-semibold capitalize leading-4 whitespace-nowrap ${toneClasses[resolved]} ${className}`}
    >
      {label}
    </span>
  )
}
