import type { ReactNode } from 'react'
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'

export function RevenueChart({
  data,
  height = 240,
  valuePrefix = 'PKR ',
}: {
  data: { date: string; amount: number }[]
  height?: number
  valuePrefix?: string
}) {
  return (
    <div style={{ height }}>
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart data={data}>
          <defs>
            <linearGradient id="clinicTealArea" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#0f766e" stopOpacity={0.22} />
              <stop offset="95%" stopColor="#0f766e" stopOpacity={0.01} />
            </linearGradient>
          </defs>
          <CartesianGrid strokeDasharray="3 4" vertical={false} stroke="#dce5e9" />
          <XAxis dataKey="date" tickFormatter={(v) => String(v).slice(5)} axisLine={false} tickLine={false} tick={{ fontSize: 11, fill: '#64748b' }} />
          <YAxis axisLine={false} tickLine={false} tick={{ fontSize: 11, fill: '#64748b' }} width={52} />
          <Tooltip
            contentStyle={{ borderRadius: 10, border: '1px solid #dbe4e8', fontSize: 12, boxShadow: '0 8px 24px rgba(13,34,48,0.08)' }}
            formatter={(value) => [`${valuePrefix}${Number(value).toLocaleString('en-PK')}`, 'Revenue']}
          />
          <Area type="monotone" dataKey="amount" stroke="#0f766e" strokeWidth={2.25} fill="url(#clinicTealArea)" />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  )
}

export function MetricCard({
  label,
  value,
  detail,
  trend,
  icon,
  tone = 'teal',
}: {
  label: string
  value: ReactNode
  detail?: ReactNode
  trend?: ReactNode
  icon?: ReactNode
  tone?: 'teal' | 'navy' | 'emerald' | 'amber' | 'rose' | 'slate'
}) {
  const iconColors: Record<string, string> = {
    teal: 'border-teal-200 bg-teal-50 text-[#0f766e] dark:border-teal-900/50 dark:bg-teal-950/40 dark:text-teal-300',
    navy: 'border-slate-200 bg-slate-100 text-[#0d2230] dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100',
    emerald: 'border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-900/50 dark:bg-emerald-950/40 dark:text-emerald-300',
    amber: 'border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-900/50 dark:bg-amber-950/40 dark:text-amber-300',
    rose: 'border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-900/50 dark:bg-rose-950/40 dark:text-rose-300',
    slate: 'border-slate-200 bg-slate-50 text-slate-600 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-300',
  }
  return (
    <div className="surface dashboard-stat rounded-2xl p-4 sm:p-5">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="text-[11px] font-semibold uppercase tracking-[0.11em] text-slate-500 dark:text-slate-400">{label}</div>
          <div className="mt-2 truncate text-2xl font-bold tracking-tight tabular-nums text-[#0d2230] dark:text-slate-100">{value}</div>
        </div>
        {icon && <div className={`grid h-10 w-10 shrink-0 place-items-center rounded-xl border ${iconColors[tone]}`}>{icon}</div>}
      </div>
      {(detail || trend) && (
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-2.5 text-xs text-slate-500 dark:border-slate-800 dark:text-slate-400">
          <span className="truncate">{detail}</span>
          {trend && <span className="font-semibold text-[#0d2230] dark:text-slate-200">{trend}</span>}
        </div>
      )}
    </div>
  )
}
