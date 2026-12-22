import type { ReactNode } from 'react'
import { Search, X } from 'lucide-react'

export function FilterBar({
  search,
  onSearchChange,
  searchPlaceholder = 'Search records…',
  children,
  right,
}: {
  search: string
  onSearchChange: (value: string) => void
  searchPlaceholder?: string
  children?: ReactNode
  right?: ReactNode
}) {
  return (
    <div className="surface flex flex-wrap items-center justify-between gap-3 rounded-2xl p-3.5">
      <div className="flex flex-1 flex-wrap items-center gap-2.5 min-w-[240px]">
        <div className="relative min-w-[220px] flex-1 sm:max-w-xs">
          <Search size={15} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
          <input
            type="search"
            value={search}
            onChange={(event) => onSearchChange(event.target.value)}
            placeholder={searchPlaceholder}
            aria-label={searchPlaceholder}
            className="input h-9 pl-9 pr-8 text-xs"
          />
          {search && (
            <button
              type="button"
              onClick={() => onSearchChange('')}
              aria-label="Clear search"
              className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded p-0.5 text-slate-400 hover:text-slate-700 dark:hover:text-slate-200"
            >
              <X size={13} />
            </button>
          )}
        </div>
        {children}
      </div>
      {right && <div className="flex flex-wrap items-center gap-2">{right}</div>}
    </div>
  )
}
