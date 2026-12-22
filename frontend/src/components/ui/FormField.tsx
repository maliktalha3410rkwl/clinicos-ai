import type { ReactNode } from 'react'

export function FormField({
  label,
  required = false,
  description,
  error,
  children,
  className = '',
}: {
  label: string
  required?: boolean
  description?: string
  error?: string
  children: ReactNode
  className?: string
}) {
  return (
    <label className={`block text-xs font-semibold text-slate-700 dark:text-slate-300 ${className}`}>
      <span className="inline-flex items-center gap-1">
        <span>{label}</span>
        {required && <span className="text-rose-600" aria-hidden="true">*</span>}
      </span>
      {description && (
        <span className="mt-0.5 block text-[11px] font-normal text-slate-500 dark:text-slate-400">
          {description}
        </span>
      )}
      <div className="mt-1.5">{children}</div>
      {error && (
        <span role="alert" className="mt-1 block text-[11px] font-medium text-rose-600 dark:text-rose-400">
          {error}
        </span>
      )}
    </label>
  )
}
