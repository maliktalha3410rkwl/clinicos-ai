export function LoadingSkeleton({ className = 'h-4 w-full' }: { className?: string }) {
  return <div className={`animate-pulse rounded-lg bg-slate-200/75 dark:bg-slate-800 ${className}`} />
}

export function TableSkeleton({ rows = 5, cols = 5 }: { rows?: number; cols?: number }) {
  return (
    <div className="surface overflow-hidden rounded-2xl p-4">
      <div className="space-y-3">
        <div className="grid gap-3" style={{ gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))` }}>
          {Array.from({ length: cols }).map((_, idx) => (
            <LoadingSkeleton key={idx} className="h-3.5 w-3/4" />
          ))}
        </div>
        <div className="border-t border-slate-100 pt-3 dark:border-slate-800 space-y-2.5">
          {Array.from({ length: rows }).map((_, rIdx) => (
            <div key={rIdx} className="grid gap-3" style={{ gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))` }}>
              {Array.from({ length: cols }).map((__, cIdx) => (
                <LoadingSkeleton key={cIdx} className="h-4 w-full" />
              ))}
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
