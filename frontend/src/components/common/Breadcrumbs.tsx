import { Link } from 'react-router-dom'
import { ChevronRight } from 'lucide-react'

export type BreadcrumbItem = {
  label: string
  to?: string
}

export function Breadcrumbs({ items }: { items: BreadcrumbItem[] }) {
  return (
    <nav aria-label="Breadcrumb" className="flex items-center gap-1.5 text-[11px] font-medium text-slate-500 dark:text-slate-400">
      {items.map((item, idx) => {
        const last = idx === items.length - 1
        return (
          <span key={`${item.label}-${idx}`} className="inline-flex items-center gap-1.5 min-w-0">
            {idx > 0 && <ChevronRight size={12} className="shrink-0 text-slate-400" />}
            {item.to && !last ? (
              <Link to={item.to} className="truncate hover:text-[#0f766e] dark:hover:text-teal-300 transition-colors">
                {item.label}
              </Link>
            ) : (
              <span className={`truncate ${last ? 'font-semibold text-[#102b38] dark:text-slate-200' : ''}`}>
                {item.label}
              </span>
            )}
          </span>
        )
      })}
    </nav>
  )
}
