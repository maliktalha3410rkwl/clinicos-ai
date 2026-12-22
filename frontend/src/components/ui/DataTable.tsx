import type { ReactNode } from 'react'
import { EmptyState, ErrorState } from '../Primitives'
import { TableSkeleton } from './LoadingSkeleton'

export type DataColumn<T> = {
  key: string
  header: string
  align?: 'left' | 'right'
  className?: string
  render: (row: T) => ReactNode
}

export function DataTable<T>({
  rows,
  columns,
  rowKey,
  loading = false,
  error,
  onRetry,
  onRowClick,
  emptyTitle = 'No matching records',
  emptyBody = 'Adjust your filters or add a new entry to populate this table.',
  footer,
}: {
  rows: T[]
  columns: DataColumn<T>[]
  rowKey: (row: T) => string | number
  loading?: boolean
  error?: string | Error | null
  onRetry?: () => void
  onRowClick?: (row: T) => void
  emptyTitle?: string
  emptyBody?: string
  footer?: ReactNode
}) {
  if (loading) return <TableSkeleton rows={6} cols={Math.min(columns.length, 6)} />
  if (error) return <ErrorState message={error instanceof Error ? error.message : error} retry={onRetry} />
  if (!rows.length) return <EmptyState title={emptyTitle} body={emptyBody} />

  return (
    <div className="surface overflow-hidden rounded-2xl">
      <div className="overflow-x-auto">
        <table className="w-full min-w-[640px] border-collapse text-left text-sm">
          <thead>
            <tr className="border-b border-slate-200 bg-slate-50/80 dark:border-slate-800 dark:bg-slate-900/70">
              {columns.map((col) => (
                <th
                  key={col.key}
                  className={`px-4 py-3 text-[11px] font-bold uppercase tracking-[0.12em] text-slate-500 dark:text-slate-400 ${
                    col.align === 'right' ? 'text-right' : 'text-left'
                  } ${col.className || ''}`}
                >
                  {col.header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-800/80">
            {rows.map((row) => (
              <tr
                key={rowKey(row)}
                onClick={onRowClick ? () => onRowClick(row) : undefined}
                className={`transition-colors ${
                  onRowClick
                    ? 'cursor-pointer hover:bg-teal-50/50 dark:hover:bg-teal-950/20'
                    : 'hover:bg-slate-50/70 dark:hover:bg-slate-900/40'
                }`}
              >
                {columns.map((col) => (
                  <td
                    key={col.key}
                    className={`px-4 py-3.5 align-middle text-[13px] text-slate-700 dark:text-slate-200 ${
                      col.align === 'right' ? 'text-right tabular-nums' : 'text-left'
                    } ${col.className || ''}`}
                  >
                    {col.render(row)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {footer && (
        <div className="border-t border-slate-200 bg-slate-50/60 px-4 py-3 dark:border-slate-800 dark:bg-slate-900/50">
          {footer}
        </div>
      )}
    </div>
  )
}
