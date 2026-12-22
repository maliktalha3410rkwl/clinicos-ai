import type { ReactNode } from 'react'
import { AlertCircle, LoaderCircle, RefreshCw } from 'lucide-react'

export function PageTitle({
  eyebrow,
  title,
  description,
  action,
}: {
  eyebrow?: string
  title: string
  description?: string
  action?: ReactNode
}) {
  return (
    <header className="page-header">
      <div className="min-w-0">
        {eyebrow && <div className="page-eyebrow">{eyebrow}</div>}
        <h1 className="page-heading">{title}</h1>
        {description && <p className="page-description">{description}</p>}
      </div>
      {action && <div className="page-header-actions">{action}</div>}
    </header>
  )
}

export function Panel({ children, className = '' }: { children: ReactNode; className?: string }) {
  return <section className={`surface panel ${className}`}>{children}</section>
}

export function Loading({ label = 'Loading clinic data…' }: { label?: string }) {
  return (
    <div className="state-loading" role="status" aria-live="polite">
      <LoaderCircle className="animate-spin" size={18} />
      <span>{label}</span>
    </div>
  )
}

export function ErrorState({ message, retry }: { message: string; retry?: () => void }) {
  return (
    <div className="state-error" role="alert">
      <div className="flex min-w-0 items-start gap-2">
        <AlertCircle size={17} className="mt-0.5 shrink-0" />
        <span>{message}</span>
      </div>
      {retry && <button className="btn-secondary" onClick={retry}><RefreshCw size={14} /> Retry</button>}
    </div>
  )
}

export function EmptyState({ title, body }: { title: string; body: string }) {
  return (
    <div className="state-empty">
      <div className="state-empty-icon"><AlertCircle size={19} /></div>
      <div className="state-empty-title">{title}</div>
      <p className="state-empty-description">{body}</p>
    </div>
  )
}

export function Badge({
  children,
  tone = 'slate',
}: {
  children: ReactNode
  tone?: 'slate' | 'green' | 'amber' | 'rose' | 'blue' | 'teal'
}) {
  return <span className={`status-badge status-${tone}`}>{children}</span>
}
