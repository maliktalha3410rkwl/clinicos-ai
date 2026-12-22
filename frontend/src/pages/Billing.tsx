import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, FileText, Printer, TrendingUp, Users, Wallet } from 'lucide-react'
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { get, post } from '../lib/api'
import { useAuth } from '../lib/auth'
import { Badge, EmptyState, ErrorState, Loading, PageTitle, Panel } from '../components/Primitives'
import { openPrintDocument, escHtml } from '../components/ui/PrintLayout'
import { StatCard } from '../components/ui/StatCard'
import { StatusBadge } from '../components/ui/StatusBadge'
import { useToast } from '../components/ui/Toast'

type Invoice = { id: number; invoice_number: string; patient_id?: number; total: number; paid?: number; balance_due?: number; status: string; created_at?: string }
type RevenueReport = { from_date: string; to_date: string; total_revenue: number; daily_revenue: { date: string; amount: number }[]; revenue_by_doctor: { doctor_id: number; doctor_name: string; amount: number }[] }
type FinancialSummary = { today_revenue: number; month_revenue: number; pharmacy_sales_month: number; outstanding_balance: number; pending_payment_verifications: number }
type PaymentRow = { id: number; invoice_id: number; invoice_number: string; patient_name: string; amount: number; method: string; reference?: string | null; status: string; paid_at?: string | null }
type Receipt = { clinic_name: string; currency: string; invoice_number: string; patient_name: string; patient_mrn?: string; created_at?: string; subtotal: number; tax: number; discount: number; total: number; paid: number; balance_due: number; status: string; items: { description: string; quantity: number; unit_price: number; line_total: number }[]; payments: { amount: number; method: string; reference?: string; paid_at?: string }[] }

const money = (v: number) => new Intl.NumberFormat('en-PK', { style: 'currency', currency: 'PKR', maximumFractionDigits: 2 }).format(v)

function printInvoice(x: Receipt) {
  const lines = x.items.map((i) => `<tr><td>${escHtml(i.description)}</td><td>${i.quantity}</td><td>${money(i.unit_price)}</td><td>${money(i.line_total)}</td></tr>`).join('')
  openPrintDocument({
    title: x.invoice_number,
    subtitle: `${x.clinic_name} · Itemized Invoice & Payment Statement`,
    bodyHtml: `
      <div class="grid">
        <div class="kv"><span>Patient</span><b>${escHtml(x.patient_name)}</b></div>
        <div class="kv"><span>MRN</span><b>${escHtml(x.patient_mrn || '—')}</b></div>
        <div class="kv"><span>Invoice #</span><b>${escHtml(x.invoice_number)}</b></div>
        <div class="kv"><span>Status</span><b>${escHtml(x.status)}</b></div>
      </div>
      <table><thead><tr><th>Description</th><th>Qty</th><th>Unit price</th><th>Line total</th></tr></thead><tbody>${lines}</tbody></table>
      <div class="totals">
        <div><span>Subtotal</span><b>${money(x.subtotal)}</b></div>
        <div><span>Tax</span><b>${money(x.tax)}</b></div>
        <div><span>Discount</span><b>− ${money(x.discount)}</b></div>
        <div class="grand"><span>Total</span><b>${money(x.total)}</b></div>
        <div><span>Paid</span><b>${money(x.paid)}</b></div>
        <div><span>Balance due</span><b>${money(x.balance_due)}</b></div>
      </div>
    `,
  })
}

export default function Billing() {
  const { user } = useAuth()
  const toast = useToast()
  const roles = user?.roles || []
  const isPatient = roles.includes('Patient') && roles.length === 1
  const canCollect = !isPatient && (!!user?.is_superuser || roles.some((role) => ['Super Admin', 'Admin', 'Accountant', 'Receptionist'].includes(role)))
  const canViewReports = !!user?.is_superuser || roles.some((role) => ['Super Admin', 'Admin', 'Accountant'].includes(role))

  const qc = useQueryClient()
  const [selected, setSelected] = useState<Invoice | null>(null)
  const [method, setMethod] = useState('cash')
  const [amount, setAmount] = useState('')
  const [reference, setReference] = useState('')
  const [receipt, setReceipt] = useState<Receipt | null>(null)

  const invoices = useQuery({ queryKey: ['billing-invoices', isPatient], queryFn: () => get<Invoice[]>(isPatient ? '/billing/my-invoices' : '/billing/invoices?limit=200') })
  const revenue = useQuery({ queryKey: ['billing-revenue-report'], queryFn: () => get<RevenueReport>('/billing/revenue-report'), enabled: canViewReports, staleTime: 60_000 })
  const summary = useQuery({ queryKey: ['billing-financial-summary'], queryFn: () => get<FinancialSummary>('/billing/reports/summary'), enabled: canViewReports, staleTime: 60_000 })
  const paymentHistory = useQuery({ queryKey: ['billing-payment-history'], queryFn: () => get<PaymentRow[]>('/billing/payment-history') })

  const pay = useMutation({
    mutationFn: () => {
      if (!selected) throw new Error('Select an invoice first')
      const endpoint = isPatient ? `/billing/my-invoices/${selected.id}/pay` : `/billing/invoices/${selected.id}/payments`
      return post(endpoint, { amount: Number(amount || selected.balance_due || selected.total), method, reference: reference || null })
    },
    onSuccess: async () => {
      toast.push('Payment recorded.', 'success')
      await qc.invalidateQueries({ queryKey: ['billing-invoices'] })
      await qc.invalidateQueries({ queryKey: ['billing-revenue-report'] })
      await qc.invalidateQueries({ queryKey: ['billing-financial-summary'] })
      await qc.invalidateQueries({ queryKey: ['billing-payment-history'] })
      if (selected) {
        const data = await get<Receipt>(`/billing/invoices/${selected.id}/receipt`)
        setReceipt(data)
      }
      setSelected(null); setAmount(''); setReference('')
    },
    onError: (e) => toast.push(e.message, 'error'),
  })

  const confirmPending = useMutation({
    mutationFn: (paymentId: number) => post(`/billing/payments/${paymentId}/confirm`, {}),
    onSuccess: () => {
      toast.push('Pending external payment verified and posted.', 'success')
      void qc.invalidateQueries({ queryKey: ['billing-invoices'] })
      void qc.invalidateQueries({ queryKey: ['billing-revenue-report'] })
      void qc.invalidateQueries({ queryKey: ['billing-financial-summary'] })
      void qc.invalidateQueries({ queryKey: ['billing-payment-history'] })
    },
    onError: (e) => toast.push(e.message, 'error'),
  })

  const openReceipt = async (invoice: Invoice) => {
    try { setReceipt(await get<Receipt>(`/billing/invoices/${invoice.id}/receipt`)) }
    catch (e) { toast.push((e as Error).message, 'error') }
  }

  return (
    <div className="space-y-5">
      <PageTitle
        eyebrow={isPatient ? 'Patient portal' : 'Finance operations'}
        title={isPatient ? 'My bills & payments' : 'Billing, payments & revenue'}
        description={isPatient ? 'Review your consultation and pharmacy invoices, payment history, and printable statements.' : 'Collect partial or full invoice payments, verify pending external records, and track clinic revenue.'}
      />

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard label="Invoices loaded" value={invoices.data?.length ?? '—'} tone="navy" />
        <StatCard label="Outstanding balance" value={money(canViewReports && summary.data ? summary.data.outstanding_balance : (invoices.data || []).reduce((s, x) => s + Number(x.balance_due ?? (x.status === 'paid' ? 0 : x.total)), 0))} tone="amber" />
        {canViewReports ? (
          <>
            <StatCard label="Monthly revenue" value={summary.data ? money(summary.data.month_revenue) : '—'} detail={`Today ${summary.data ? money(summary.data.today_revenue) : '—'}`} tone="emerald" />
            <StatCard label="Pharmacy sales (month)" value={summary.data ? money(summary.data.pharmacy_sales_month) : '—'} tone="teal" />
          </>
        ) : (
          <StatCard label="Paid invoices" value={(invoices.data || []).filter((x) => x.status === 'paid').length} tone="emerald" />
        )}
      </div>

      {canViewReports && (
        <div className="grid min-w-0 gap-4 xl:grid-cols-[1.25fr_.75fr]">
          <Panel className="min-w-0 p-5">
            <div className="mb-3 flex items-center justify-between gap-3">
              <div>
                <h2 className="text-sm font-bold">Daily revenue report</h2>
                <p className="text-xs text-slate-500">Posted payments · {revenue.data?.from_date || 'Last 30 days'} to {revenue.data?.to_date || 'today'}</p>
              </div>
              <TrendingUp size={17} className="text-teal-600" />
            </div>
            {revenue.isLoading ? <Loading /> : revenue.error ? <ErrorState message={(revenue.error as Error).message} retry={() => void revenue.refetch()} /> : (
              <>
                <div className="mb-3 text-xl font-bold tabular-nums">{money(revenue.data?.total_revenue || 0)}</div>
                <div className="h-52">
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={revenue.data?.daily_revenue || []}>
                      <defs>
                        <linearGradient id="billingRevenueFill" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="0%" stopColor="#0d9488" stopOpacity={0.22} />
                          <stop offset="95%" stopColor="#0d9488" stopOpacity={0.01} />
                        </linearGradient>
                      </defs>
                      <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#e2e8f0" />
                      <XAxis dataKey="date" tickFormatter={(v) => String(v).slice(5)} tick={{ fontSize: 10 }} />
                      <YAxis width={48} tick={{ fontSize: 10 }} />
                      <Tooltip formatter={(v) => [money(Number(v)), 'Revenue']} />
                      <Area dataKey="amount" type="monotone" stroke="#0d9488" strokeWidth={2} fill="url(#billingRevenueFill)" />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              </>
            )}
          </Panel>

          <Panel className="overflow-hidden">
            <div className="flex items-center gap-2 border-b border-slate-200 px-5 py-4 dark:border-slate-800">
              <Users size={16} className="text-teal-600" />
              <div>
                <h2 className="text-sm font-bold">Revenue by doctor</h2>
                <p className="text-xs text-slate-500">Posted consultation payments</p>
              </div>
            </div>
            {revenue.isLoading ? <Loading /> : revenue.data?.revenue_by_doctor.length ? (
              <div className="divide-y divide-slate-100 dark:divide-slate-800">
                {revenue.data.revenue_by_doctor.map((doctor) => (
                  <div key={doctor.doctor_id} className="flex items-center justify-between gap-3 px-5 py-3">
                    <span className="min-w-0 truncate text-xs font-semibold">{doctor.doctor_name}</span>
                    <b className="shrink-0 text-xs tabular-nums">{money(doctor.amount)}</b>
                  </div>
                ))}
              </div>
            ) : <EmptyState title="No doctor revenue yet" body="Consultation payments will appear here when posted." />}
          </Panel>
        </div>
      )}

      <Panel className="overflow-hidden">
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3.5 dark:border-slate-800">
          <div className="flex items-center gap-2">
            <Wallet className="text-teal-600" size={17} />
            <div>
              <h2 className="text-sm font-bold">Invoice ledger</h2>
              <p className="text-xs text-slate-500">{isPatient ? 'Only invoices attached to your patient record are shown.' : 'Clinic invoices and outstanding balances.'}</p>
            </div>
          </div>
          <Badge tone="teal">{invoices.data?.length ?? 0} invoices</Badge>
        </div>
        {invoices.isLoading ? <Loading /> : invoices.error ? <div className="p-4"><ErrorState message={(invoices.error as Error).message} retry={() => void invoices.refetch()} /></div> : invoices.data?.length ? (
          <div className="table-wrap">
            <table>
              <thead><tr><th>Invoice</th>{!isPatient && <th>Patient ID</th>}<th>Total</th><th>Balance due</th><th>Status</th><th className="text-right">Actions</th></tr></thead>
              <tbody>
                {invoices.data.map((x) => (
                  <tr key={x.id} className="cursor-pointer transition hover:bg-teal-50/40 dark:hover:bg-teal-950/20" onClick={() => void openReceipt(x)}>
                    <td><b className="font-mono text-xs">{x.invoice_number}</b><div className="text-[11px] text-slate-400">#{x.id}</div></td>
                    {!isPatient && <td className="text-xs">Patient #{x.patient_id}</td>}
                    <td className="text-xs font-semibold tabular-nums">{money(x.total)}</td>
                    <td className="text-xs font-semibold tabular-nums">{money(Number(x.balance_due ?? (x.status === 'paid' ? 0 : x.total)))}</td>
                    <td><StatusBadge status={x.status} /></td>
                    <td className="text-right">
                      <div className="flex flex-wrap justify-end gap-1.5">
                        <button className="btn-secondary h-7 px-2.5 text-[11px]" onClick={(e) => { e.stopPropagation(); void openReceipt(x) }}><FileText size={12} /> View / print</button>
                        {(isPatient || canCollect) && x.status !== 'paid' && (
                          <button className="btn-primary h-7 px-2.5 text-[11px]" onClick={(e) => { e.stopPropagation(); setSelected(x); setAmount(String(x.balance_due ?? x.total)) }}>
                            {isPatient ? 'Pay balance' : 'Collect payment'}
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <EmptyState title="No invoices found" body="Invoices will appear here once a service or pharmacy sale is billed." />}
      </Panel>

      <Panel className="overflow-hidden">
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3.5 dark:border-slate-800">
          <div>
            <h2 className="text-sm font-bold">Payment history</h2>
            <p className="text-xs text-slate-500">Posted cash payments and pending external payment references</p>
          </div>
          <Badge tone="slate">{paymentHistory.data?.length ?? 0} payments</Badge>
        </div>
        {paymentHistory.isLoading ? <Loading /> : paymentHistory.error ? <div className="p-4"><ErrorState message={(paymentHistory.error as Error).message} retry={() => void paymentHistory.refetch()} /></div> : paymentHistory.data?.length ? (
          <div className="table-wrap">
            <table>
              <thead><tr><th>Invoice</th>{!isPatient && <th>Patient</th>}<th>Method</th><th>Reference</th><th>Amount</th><th>Status</th><th>Date</th>{canViewReports && <th className="text-right">Verify</th>}</tr></thead>
              <tbody>
                {paymentHistory.data.slice(0, 25).map((p) => (
                  <tr key={p.id}>
                    <td className="font-mono text-xs">{p.invoice_number}</td>
                    {!isPatient && <td className="text-xs">{p.patient_name}</td>}
                    <td className="text-xs capitalize">{p.method.replaceAll('_', ' ')}</td>
                    <td className="font-mono text-[11px] text-slate-500">{p.reference || '—'}</td>
                    <td className="text-xs font-bold tabular-nums">{money(p.amount)}</td>
                    <td><StatusBadge status={p.status} /></td>
                    <td className="text-[11px] text-slate-500 tabular-nums">{p.paid_at ? new Date(p.paid_at).toLocaleString() : '—'}</td>
                    {canViewReports && (
                      <td className="text-right">
                        {p.status === 'pending' ? (
                          <button className="btn-secondary h-7 px-2 text-[11px]" disabled={confirmPending.isPending} onClick={() => confirmPending.mutate(p.id)}>
                            <CheckCircle2 size={12} /> Confirm
                          </button>
                        ) : <span className="text-xs text-slate-300">—</span>}
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <EmptyState title="No payments recorded" body="Recorded payments will appear here." />}
      </Panel>

      {selected && (
        <div className="fixed inset-0 z-[80] flex items-center justify-center bg-slate-950/50 p-4" onMouseDown={(e) => { if (e.target === e.currentTarget) setSelected(null) }}>
          <section className="surface w-full max-w-md rounded-xl p-6 shadow-elevated">
            <h2 className="text-base font-bold">{isPatient ? 'Pay invoice' : 'Collect invoice payment'}</h2>
            <p className="mt-0.5 text-xs text-slate-500">{selected.invoice_number} · Balance {money(Number(selected.balance_due ?? selected.total))}</p>
            <div className="mt-4 space-y-3.5">
              <label className="block text-xs font-semibold">Payment method
                <select className="input mt-1" value={method} onChange={(e) => setMethod(e.target.value)}>
                  <option value="cash">Cash at clinic</option>
                  <option value="bank_transfer">Bank transfer (pending verification)</option>
                  <option value="mobile_wallet">Mobile wallet (pending verification)</option>
                  <option value="card">Card payment record (pending verification)</option>
                </select>
              </label>
              <label className="block text-xs font-semibold">Amount (PKR)
                <input className="input mt-1 tabular-nums" type="number" min="0.01" step="0.01" value={amount} onChange={(e) => setAmount(e.target.value)} />
              </label>
              <label className="block text-xs font-semibold">Reference (optional)
                <input className="input mt-1" value={reference} onChange={(e) => setReference(e.target.value)} placeholder="Transaction / receipt reference" />
              </label>
              {pay.error && <p role="alert" className="text-xs text-rose-600">{pay.error.message}</p>}
              <p className="text-[11px] leading-4 text-slate-400">
                Cash settles immediately. Card and mobile wallet methods record pending references without storing card numbers or PINs.
              </p>
              <div className="flex justify-end gap-2 pt-2">
                <button className="btn-secondary" onClick={() => setSelected(null)}>Cancel</button>
                <button className="btn-primary" disabled={pay.isPending || !(Number(amount) > 0) || Number(amount) > Number(selected.balance_due ?? selected.total)} onClick={() => pay.mutate()}>
                  {pay.isPending ? 'Recording…' : isPatient ? 'Record payment' : 'Collect payment'}
                </button>
              </div>
            </div>
          </section>
        </div>
      )}

      {receipt && (
        <div className="fixed inset-0 z-[80] flex items-center justify-center bg-slate-950/50 p-4" onMouseDown={(e) => { if (e.target === e.currentTarget) setReceipt(null) }}>
          <section className="surface max-h-[90vh] w-full max-w-xl overflow-y-auto rounded-xl p-6 shadow-elevated">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-[11px] font-bold uppercase tracking-wider text-teal-700 dark:text-teal-400">Invoice details</p>
                <h2 className="mt-0.5 text-lg font-bold">{receipt.invoice_number}</h2>
                <p className="text-xs text-slate-500">{receipt.patient_name}</p>
              </div>
              <button className="btn-secondary" onClick={() => setReceipt(null)}>Close</button>
            </div>
            <div className="my-4 divide-y divide-slate-100 border-y border-slate-200 dark:divide-slate-800 dark:border-slate-800">
              {receipt.items.map((x, i) => <div key={i} className="flex justify-between py-2.5 text-xs"><span>{x.description} × {x.quantity}</span><b className="tabular-nums">{money(x.line_total)}</b></div>)}
            </div>
            <div className="space-y-1.5 text-xs">
              <Row label="Total" value={money(receipt.total)} />
              <Row label="Paid" value={money(receipt.paid)} />
              <Row label="Balance due" value={money(receipt.balance_due)} />
            </div>
            <div className="mt-5 flex justify-end">
              <button className="btn-primary" onClick={() => printInvoice(receipt)}><Printer size={14} /> Print slip</button>
            </div>
          </section>
        </div>
      )}
    </div>
  )
}

function Row({ label, value }: { label: string; value: string }) {
  return <div className="flex justify-between gap-3"><span className="text-slate-500">{label}</span><b className="tabular-nums">{value}</b></div>
}
