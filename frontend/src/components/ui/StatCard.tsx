import type { ReactNode } from 'react'

type StatTone = 'teal' | 'navy' | 'emerald' | 'amber' | 'rose' | 'slate'

const iconToneClasses: Record<StatTone, string> = {
  teal: 'border-teal-200/80 bg-teal-50 text-teal-700 dark:border-teal-900/50 dark:bg-teal-950/50 dark:text-teal-300',
  navy: 'border-slate-200 bg-slate-100 text-[#102b38] dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100',
  emerald: 'border-emerald-200/80 bg-emerald-50 text-emerald-700 dark:border-emerald-900/50 dark:bg-emerald-950/50 dark:text-emerald-300',
  amber: 'border-amber-200/80 bg-amber-50 text-amber-700 dark:border-amber-900/50 dark:bg-amber-950/50 dark:text-amber-300',
  rose: 'border-rose-200/80 bg-rose-50 text-rose-700 dark:border-rose-900/50 dark:bg-rose-950/50 dark:text-rose-300',
  slate: 'border-slate-200 bg-slate-50 text-slate-600 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-300',
}

export function StatCard({
  label,
  value,
  detail,
  trend,
  icon,
  tone = 'teal',
  className = '',
}: {
  label: string
  value: ReactNode
  detail?: ReactNode
  trend?: ReactNode
  icon?: ReactNode
  tone?: StatTone
  className?: string
}) {
  return (
    <div className={`surface dashboard-stat rounded-2xl p-4 sm:p-5 ${className}`}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <div className="text-[11px] font-bold uppercase tracking-[0.12em] text-slate-500 dark:text-slate-400">
            {label}
          </div>
          <div className="mt-2 truncate text-2xl font-bold tracking-tight tabular-nums text-[#102b38] dark:text-slate-100">
            {value}
          </div>
        </div>
        {icon && (
          <div className={`grid h-10 w-10 shrink-0 place-items-center rounded-xl border ${iconToneClasses[tone]}`}>
            {icon}
          </div>
        )}
      </div>
      {(detail || trend) && (
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-2.5 text-xs text-slate-500 dark:border-slate-800 dark:text-slate-400">
          <span className="truncate">{detail}</span>
          {trend && <span className="font-semibold text-slate-700 dark:text-slate-200">{trend}</span>}
        </div>
      )}
    </div>
  )
}
