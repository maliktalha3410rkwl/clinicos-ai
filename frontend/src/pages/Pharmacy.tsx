import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, CheckCircle2, Minus, PackagePlus, Pill, Plus, Printer, ReceiptText, Search, ShoppingCart, Trash2 } from 'lucide-react'
import { get, post } from '../lib/api'
import { Badge, EmptyState, ErrorState, Loading, PageTitle, Panel } from '../components/Primitives'
import { openPrintDocument, escHtml } from '../components/ui/PrintLayout'
import { StatCard } from '../components/ui/StatCard'
import { StatusBadge } from '../components/ui/StatusBadge'
import { useToast } from '../components/ui/Toast'

type Product = {
  inventory_item_id: number
  medication_id: number | null
  sku: string
  name: string
  quantity_on_hand: number
  reorder_level: number
  unit_price: number
  expiry_date: string | null
  is_low_stock: boolean
}
type Patient = { id: number; mrn: string; first_name: string; last_name: string }
type Receipt = {
  invoice_id: number; invoice_number: string; patient_id: number; patient_name: string; prescription_id?: number
  subtotal: number; tax: number; discount: number; total: number; amount_paid: number
  balance_due: number; status: string; payment_status?: string; payment_method: string | null; amount_received?: number; change_due?: number; sale_number?: string; created_at: string
  items: { inventory_item_id?: number; name?: string; description?: string; quantity: number; unit_price: number; line_total: number }[]
}
type SalesReport = { items: { sale_id: number; invoice_id: number; sale_number: string; patient_name: string; cashier: string; total: number; payment_status: string; created_at: string | null }[]; count: number }
type StockReport = { item_count: number; low_stock_count: number; expired_count: number; expiring_soon_count: number; stock_value: number; items: { id: number; expired: boolean; expiring_soon: boolean; days_to_expiry: number | null }[] }
type PharmacyPrescription = { id: number; patient_id: number; patient_name: string; issued_at: string | null; status: string; items: { id: number; medication: string; strength?: string | null; dose: string; frequency: string; quantity: number; instructions?: string | null }[] }

const money = (value: number) => new Intl.NumberFormat('en-PK', { style: 'currency', currency: 'PKR', maximumFractionDigits: 2 }).format(value)

function printReceipt(receipt: Receipt) {
  const rows = receipt.items
    .map((item) => `<tr><td>${escHtml(item.name || item.description)}</td><td>${item.quantity}</td><td>${money(item.unit_price)}</td><td>${money(item.line_total)}</td></tr>`)
    .join('')
  openPrintDocument({
    title: receipt.invoice_number,
    subtitle: 'ClinicOS AI Pharmacy · Payment Receipt',
    footer: 'Keep this receipt for your records. Medication use must follow clinician instructions.',
    bodyHtml: `
      <div class="grid">
        <div class="kv"><span>Patient</span><b>${escHtml(receipt.patient_name)} (ID #${receipt.patient_id})</b></div>
        <div class="kv"><span>Receipt #</span><b>${escHtml(receipt.invoice_number)}</b></div>
        <div class="kv"><span>Status</span><b>${escHtml(receipt.status)}</b></div>
        <div class="kv"><span>Date</span><b>${escHtml(new Date(receipt.created_at).toLocaleString())}</b></div>
      </div>
      <table><thead><tr><th>Medicine</th><th>Qty</th><th>Unit price</th><th>Line total</th></tr></thead><tbody>${rows}</tbody></table>
      <div class="totals">
        <div><span>Subtotal</span><b>${money(receipt.subtotal)}</b></div>
        <div><span>Discount</span><b>− ${money(receipt.discount)}</b></div>
        <div><span>Tax</span><b>${money(receipt.tax)}</b></div>
        <div class="grand"><span>Total</span><b>${money(receipt.total)}</b></div>
        <div><span>Paid</span><b>${money(receipt.amount_paid)}</b></div>
        ${receipt.change_due !== undefined ? `<div><span>Change due</span><b>${money(receipt.change_due)}</b></div>` : ''}
        <div><span>Balance due</span><b>${money(receipt.balance_due)}</b></div>
      </div>
    `,
  })
}

export default function Pharmacy() {
  const qc = useQueryClient()
  const toast = useToast()
  const [search, setSearch] = useState('')
  const [patientId, setPatientId] = useState('')
  const [cart, setCart] = useState<Record<number, number>>({})
  const [paymentMethod, setPaymentMethod] = useState('cash')
  const [amountPaid, setAmountPaid] = useState('')
  const [tax, setTax] = useState('0')
  const [discount, setDiscount] = useState('0')
  const [receipt, setReceipt] = useState<Receipt | null>(null)
  const [receiving, setReceiving] = useState(false)
  const [receiveId, setReceiveId] = useState('')
  const [receiveQty, setReceiveQty] = useState('')

  const prescriptions = useQuery({ queryKey: ['pharmacy-prescriptions'], queryFn: () => get<PharmacyPrescription[]>('/pharmacy/prescriptions') })
  const catalog = useQuery({ queryKey: ['pharmacy-catalog'], queryFn: () => get<Product[]>('/pharmacy/catalog?include_out_of_stock=true') })
  const patients = useQuery({ queryKey: ['pharmacy-patients'], queryFn: () => get<Patient[]>('/patients?limit=200') })
  const salesReport = useQuery({ queryKey: ['pharmacy-sales-report'], queryFn: () => get<SalesReport>('/pharmacy/sales-report') })
  const stockReport = useQuery({ queryKey: ['pharmacy-stock-report'], queryFn: () => get<StockReport>('/pharmacy/stock-report') })

  const products = useMemo(
    () => (catalog.data || []).filter((p) => p.name.toLowerCase().includes(search.toLowerCase()) || p.sku.toLowerCase().includes(search.toLowerCase())),
    [catalog.data, search],
  )
  const expiryById = useMemo(() => new Map((stockReport.data?.items || []).map((x) => [x.id, x])), [stockReport.data])
  const cartLines = useMemo(
    () => Object.entries(cart).flatMap(([id, quantity]) => {
      const item = catalog.data?.find((p) => p.inventory_item_id === Number(id))
      return item && quantity > 0 ? [{ item, quantity, line: item.unit_price * quantity }] : []
    }),
    [cart, catalog.data],
  )

  const subtotal = cartLines.reduce((sum, line) => sum + line.line, 0)
  const total = Math.max(0, subtotal + Math.max(0, Number(tax) || 0) - Math.max(0, Number(discount) || 0))
  const paid = amountPaid.trim() === '' ? total : Math.max(0, Number(amountPaid) || 0)
  const changeDue = paymentMethod === 'cash' ? Math.max(0, paid - total) : 0

  const checkout = useMutation({
    mutationFn: () => post<Receipt>('/pharmacy/checkout', {
      patient_id: Number(patientId),
      items: cartLines.map(({ item, quantity }) => ({ inventory_item_id: item.inventory_item_id, quantity })),
      payment_method: paymentMethod, amount_paid: paid, tax: Number(tax) || 0, discount: Number(discount) || 0,
    }),
    onSuccess: (result) => {
      setReceipt(result); setCart({}); setAmountPaid(''); setTax('0'); setDiscount('0')
      toast.push(`Sale ${result.invoice_number} completed.`, 'success')
      void qc.invalidateQueries({ queryKey: ['pharmacy-catalog'] })
      void qc.invalidateQueries({ queryKey: ['invoices'] })
      void qc.invalidateQueries({ queryKey: ['pharmacy-sales-report'] })
      void qc.invalidateQueries({ queryKey: ['pharmacy-stock-report'] })
    },
    onError: (e) => toast.push(e.message, 'error'),
  })

  const dispense = useMutation({
    mutationFn: (prescriptionId: number) => post<Receipt>(`/pharmacy/prescriptions/${prescriptionId}/dispense`, { payment_method: paymentMethod }),
    onSuccess: (result) => {
      setReceipt(result)
      toast.push(`Prescription dispensed (${result.invoice_number}).`, 'success')
      void qc.invalidateQueries({ queryKey: ['pharmacy-catalog'] })
      void qc.invalidateQueries({ queryKey: ['pharmacy-prescriptions'] })
      void qc.invalidateQueries({ queryKey: ['invoices'] })
      void qc.invalidateQueries({ queryKey: ['pharmacy-sales-report'] })
      void qc.invalidateQueries({ queryKey: ['pharmacy-stock-report'] })
    },
    onError: (e) => toast.push(e.message, 'error'),
  })

  const receive = useMutation({
    mutationFn: () => post('/pharmacy/stock/receive', { inventory_item_id: Number(receiveId), quantity: Number(receiveQty), notes: 'Stock received through pharmacy inventory screen' }),
    onSuccess: () => {
      setReceiveId(''); setReceiveQty(''); setReceiving(false)
      toast.push('Stock received and recorded in ledger.', 'success')
      void qc.invalidateQueries({ queryKey: ['pharmacy-catalog'] })
      void qc.invalidateQueries({ queryKey: ['pharmacy-stock-report'] })
    },
    onError: (e) => toast.push(e.message, 'error'),
  })

  function changeQuantity(id: number, delta: number) {
    const stock = catalog.data?.find((p) => p.inventory_item_id === id)?.quantity_on_hand || 0
    setCart((current) => {
      const next = Math.max(0, Math.min(stock, (current[id] || 0) + delta))
      const updated = { ...current }
      if (next === 0) delete updated[id]
      else updated[id] = next
      return updated
    })
  }

  return (
    <div className="space-y-5">
      <PageTitle
        eyebrow="Medication services"
        title="Pharmacy & POS checkout"
        description="Dispense clinician prescriptions, manage batch stock and expiry, and complete audited point-of-sale checkouts."
        action={<button className="btn-secondary" onClick={() => setReceiving((v) => !v)}><PackagePlus size={15} /> Receive stock</button>}
      />

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard label="Catalogue items" value={catalog.data?.length ?? '—'} tone="teal" />
        <StatCard label="Low-stock alerts" value={catalog.data?.filter((p) => p.is_low_stock).length ?? '—'} tone="amber" />
        <StatCard label="Active prescriptions" value={prescriptions.data?.length ?? '—'} tone="navy" />
        <StatCard label="Cart lines" value={cartLines.length} detail={money(total)} tone="emerald" />
      </div>

      {receiving && (
        <Panel className="p-5">
          <h2 className="mb-3 text-sm font-bold">Receive supplier stock</h2>
          <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_160px_auto]">
            <select className="input" value={receiveId} onChange={(e) => setReceiveId(e.target.value)}>
              <option value="">Select inventory item</option>
              {catalog.data?.map((p) => <option key={p.inventory_item_id} value={p.inventory_item_id}>{p.name} · {p.sku} · in stock {p.quantity_on_hand}</option>)}
            </select>
            <input className="input tabular-nums" type="number" min="0.01" step="0.01" placeholder="Quantity received" value={receiveQty} onChange={(e) => setReceiveQty(e.target.value)} />
            <button className="btn-primary" disabled={!receiveId || !(Number(receiveQty) > 0) || receive.isPending} onClick={() => receive.mutate()}>{receive.isPending ? 'Saving…' : 'Save stock'}</button>
          </div>
          {receive.error && <p className="mt-2 text-xs text-rose-600">{receive.error.message}</p>}
        </Panel>
      )}

      <Panel className="overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-5 py-3.5 dark:border-slate-800">
          <div className="flex items-center gap-2">
            <Pill size={17} className="text-teal-600" />
            <div>
              <h2 className="text-sm font-bold">Prescriptions awaiting dispensing</h2>
              <p className="text-xs text-slate-500">Dispense against clinic inventory and issue an itemized receipt.</p>
            </div>
          </div>
          <Badge tone="teal">{prescriptions.data?.length ?? 0} active</Badge>
        </div>
        {prescriptions.isLoading ? <Loading /> : prescriptions.error ? <div className="p-4"><ErrorState message={(prescriptions.error as Error).message} retry={() => void prescriptions.refetch()} /></div> : prescriptions.data?.length ? (
          <div className="divide-y divide-slate-100 dark:divide-slate-800">
            {prescriptions.data.map((prescription) => (
              <div key={prescription.id} className="flex flex-wrap items-center justify-between gap-4 px-5 py-4 transition-colors hover:bg-slate-50 dark:hover:bg-slate-900/40">
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <b className="text-sm">{prescription.patient_name}</b>
                    <Badge tone="slate">Rx #{prescription.id}</Badge>
                    <span className="text-[11px] text-slate-400">{prescription.issued_at ? new Date(prescription.issued_at).toLocaleString() : 'Date not recorded'}</span>
                  </div>
                  <div className="mt-2 flex flex-wrap gap-2">
                    {(prescription.items || []).map((item) => (
                      <span key={item.id} className="rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs text-slate-700 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200">
                        <b>{item.medication} {item.strength || ''}</b> · {item.dose} · {item.frequency} · Qty {item.quantity}
                      </span>
                    ))}
                  </div>
                </div>
                <button className="btn-primary" disabled={dispense.isPending || !(prescription.items || []).length} onClick={() => dispense.mutate(prescription.id)}>
                  <CheckCircle2 size={14} />{dispense.isPending ? 'Dispensing…' : 'Dispense & checkout'}
                </button>
              </div>
            ))}
          </div>
        ) : <EmptyState title="No active prescriptions" body="Prescriptions issued by doctors will appear here for pharmacy review." />}
        {dispense.error && <p role="alert" className="border-t border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-700 dark:border-rose-900/50 dark:bg-rose-950/20 dark:text-rose-200">{dispense.error.message}</p>}
      </Panel>

      <div className="grid min-w-0 gap-5 xl:grid-cols-[minmax(0,1.45fr)_minmax(360px,.85fr)]">
        <Panel className="min-w-0 overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-5 py-3.5 dark:border-slate-800">
            <div className="flex items-center gap-2">
              <Pill size={17} className="text-teal-600" />
              <div>
                <h2 className="text-sm font-bold">Medicine catalogue</h2>
                <p className="text-xs text-slate-500">Select medicines to add to POS cart</p>
              </div>
            </div>
            <Badge tone="teal">{products.length} products</Badge>
          </div>
          <div className="relative border-b border-slate-200 p-4 dark:border-slate-800">
            <Search size={15} className="pointer-events-none absolute left-7 top-1/2 -translate-y-1/2 text-slate-400" />
            <input className="input pl-9" placeholder="Search medicine name or SKU…" value={search} onChange={(e) => setSearch(e.target.value)} />
          </div>
          {catalog.isLoading ? <Loading /> : catalog.error ? <div className="p-4"><ErrorState message={(catalog.error as Error).message} retry={() => void catalog.refetch()} /></div> : products.length ? (
            <div className="divide-y divide-slate-100 dark:divide-slate-800">
              {products.map((product) => {
                const exp = expiryById.get(product.inventory_item_id)
                const blocked = product.quantity_on_hand <= 0 || Boolean(exp?.expired)
                return (
                  <div key={product.inventory_item_id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5 transition hover:bg-slate-50 dark:hover:bg-slate-900/40">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="truncate text-sm font-bold text-slate-900 dark:text-white">{product.name}</p>
                        {product.is_low_stock && <StatusBadge status="low_stock">Low stock</StatusBadge>}
                        {exp?.expired && <StatusBadge status="high">Expired</StatusBadge>}
                        {!exp?.expired && exp?.expiring_soon && <StatusBadge status="amber">Expiring soon</StatusBadge>}
                      </div>
                      <p className="mt-0.5 text-xs text-slate-500 tabular-nums">
                        <span className="font-mono">{product.sku}</span> · {product.quantity_on_hand} in stock{product.expiry_date ? ` · Exp ${product.expiry_date}` : ''}
                      </p>
                      <p className="mt-1 text-sm font-bold tabular-nums text-teal-700 dark:text-teal-400">{money(product.unit_price)}</p>
                    </div>
                    <button disabled={blocked} onClick={() => changeQuantity(product.inventory_item_id, 1)} className="btn-secondary">
                      <Plus size={14} /> Add to cart
                    </button>
                  </div>
                )
              })}
            </div>
          ) : <EmptyState title="No medicines found" body="Try another search or add inventory from the Admin Console." />}
        </Panel>

        <Panel className="h-fit overflow-hidden">
          <div className="flex items-center justify-between border-b border-slate-200 bg-slate-50/80 px-5 py-3.5 dark:border-slate-800 dark:bg-slate-900/50">
            <div className="flex items-center gap-2">
              <ShoppingCart size={17} className="text-teal-600" />
              <h2 className="text-sm font-bold">Point of Sale Checkout</h2>
            </div>
            {cartLines.length > 0 && (
              <button type="button" onClick={() => setCart({})} className="inline-flex items-center gap-1 text-xs font-medium text-slate-500 hover:text-rose-600">
                <Trash2 size={12} /> Clear cart
              </button>
            )}
          </div>

          <div className="space-y-4 p-5">
            <label className="block text-xs font-semibold">1. Patient / customer
              <select className="input mt-1.5" value={patientId} onChange={(e) => setPatientId(e.target.value)}>
                <option value="">Select a patient…</option>
                {patients.data?.map((p) => <option key={p.id} value={p.id}>{p.first_name} {p.last_name} · {p.mrn}</option>)}
              </select>
            </label>

            <div>
              <div className="mb-1.5 text-xs font-semibold">2. Cart items</div>
              <div className="space-y-2">
                {cartLines.length ? cartLines.map(({ item, quantity, line }) => (
                  <div key={item.inventory_item_id} className="rounded-lg border border-slate-200 p-3 dark:border-slate-800">
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <p className="text-xs font-bold">{item.name}</p>
                        <p className="text-[11px] text-slate-400 tabular-nums">{money(item.unit_price)} × {quantity}</p>
                      </div>
                      <p className="text-xs font-bold tabular-nums">{money(line)}</p>
                    </div>
                    <div className="mt-2 flex items-center justify-end gap-2">
                      <button aria-label={`Decrease ${item.name}`} className="admin-icon-action" onClick={() => changeQuantity(item.inventory_item_id, -1)}><Minus size={13} /></button>
                      <span className="w-7 text-center text-xs font-bold tabular-nums">{quantity}</span>
                      <button aria-label={`Increase ${item.name}`} className="admin-icon-action" onClick={() => changeQuantity(item.inventory_item_id, 1)} disabled={quantity >= item.quantity_on_hand}><Plus size={13} /></button>
                    </div>
                  </div>
                )) : (
                  <div className="rounded-lg border border-dashed border-slate-200 p-5 text-center text-xs text-slate-400 dark:border-slate-700">
                    Add medicines from the catalogue to begin.
                  </div>
                )}
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <label className="text-xs font-semibold">Discount (PKR)
                <input className="input mt-1 tabular-nums" type="number" min="0" step="0.01" value={discount} onChange={(e) => setDiscount(e.target.value)} />
              </label>
              <label className="text-xs font-semibold">Tax (PKR)
                <input className="input mt-1 tabular-nums" type="number" min="0" step="0.01" value={tax} onChange={(e) => setTax(e.target.value)} />
              </label>
            </div>

            <div className="space-y-1.5 rounded-lg border border-slate-200 bg-slate-50/70 p-3.5 text-xs dark:border-slate-800 dark:bg-slate-900/50">
              <Row label="Subtotal" value={money(subtotal)} />
              <Row label="Discount" value={`− ${money(Number(discount) || 0)}`} />
              <Row label="Tax" value={money(Number(tax) || 0)} />
              <div className="flex justify-between border-t border-slate-200 pt-2 text-sm font-bold text-slate-900 dark:border-slate-700 dark:text-white">
                <span>Total due</span>
                <span className="tabular-nums">{money(total)}</span>
              </div>
            </div>

            <div className="space-y-3 border-t border-slate-200 pt-3 dark:border-slate-800">
              <div className="text-xs font-semibold">3. Payment collection</div>
              <label className="block text-xs font-medium text-slate-600 dark:text-slate-300">Payment method
                <select className="input mt-1" value={paymentMethod} onChange={(e) => setPaymentMethod(e.target.value)}>
                  <option value="cash">Cash (settles immediately)</option>
                  <option value="card">Card (recorded pending terminal)</option>
                  <option value="bank_transfer">Bank transfer (pending verification)</option>
                  <option value="mobile_wallet">Mobile wallet (pending verification)</option>
                  <option value="insurance">Insurance claim</option>
                </select>
              </label>
              <label className="block text-xs font-medium text-slate-600 dark:text-slate-300">Amount tendered
                <input className="input mt-1 tabular-nums" type="number" min="0" step="0.01" placeholder={total.toFixed(2)} value={amountPaid} onChange={(e) => setAmountPaid(e.target.value)} />
                <span className="mt-1 block text-[11px] text-slate-400">Leave blank to tender exact total.</span>
              </label>
              {paymentMethod === 'cash' && (
                <div className="flex justify-between rounded-md bg-emerald-50 px-3 py-2 text-xs font-semibold text-emerald-800 dark:bg-emerald-950/30 dark:text-emerald-200">
                  <span>Change due to patient</span>
                  <span className="tabular-nums">{money(changeDue)}</span>
                </div>
              )}
            </div>

            {checkout.error && (
              <div role="alert" className="flex gap-2 rounded-lg bg-rose-50 p-3 text-xs text-rose-700 dark:bg-rose-950/30 dark:text-rose-200">
                <AlertTriangle size={15} className="shrink-0" />{checkout.error.message}
              </div>
            )}

            <button
              className="btn-primary h-10 w-full"
              disabled={!patientId || !cartLines.length || checkout.isPending || paid <= 0 || (paymentMethod !== 'cash' && paid > total) || Number(discount) > subtotal + Number(tax)}
              onClick={() => checkout.mutate()}
            >
              {checkout.isPending ? 'Processing sale…' : 'Complete sale & generate receipt'} <ReceiptText size={15} />
            </button>
            <p className="text-[11px] leading-4 text-slate-400">
              Cash settles immediately and deducts stock transactionally. External methods are recorded as pending references; card numbers are never stored.
            </p>
          </div>
        </Panel>
      </div>

      <div className="grid min-w-0 gap-4 xl:grid-cols-[.8fr_1.2fr]">
        <Panel className="overflow-hidden">
          <div className="border-b border-slate-200 px-5 py-3.5 dark:border-slate-800">
            <h2 className="text-sm font-bold">Inventory health</h2>
            <p className="text-xs text-slate-500">Valuation, low stock, and expiry summary</p>
          </div>
          {stockReport.isLoading ? <Loading /> : stockReport.error ? <div className="p-4"><ErrorState message={(stockReport.error as Error).message} retry={() => void stockReport.refetch()} /></div> : (
            <div className="grid grid-cols-2 gap-3 p-4">
              <StatCard label="Stock value" value={money(stockReport.data?.stock_value || 0)} tone="teal" />
              <StatCard label="Low stock" value={stockReport.data?.low_stock_count || 0} tone="amber" />
              <StatCard label="Expiring in 30d" value={stockReport.data?.expiring_soon_count || 0} tone="amber" />
              <StatCard label="Expired items" value={stockReport.data?.expired_count || 0} tone="rose" />
            </div>
          )}
        </Panel>

        <Panel className="overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-5 py-3.5 dark:border-slate-800">
            <div>
              <h2 className="text-sm font-bold">Recent pharmacy sales</h2>
              <p className="text-xs text-slate-500">Completed point-of-sale transactions</p>
            </div>
            <Badge tone="slate">{salesReport.data?.count || 0} sales</Badge>
          </div>
          {salesReport.isLoading ? <Loading /> : salesReport.error ? <div className="p-4"><ErrorState message={(salesReport.error as Error).message} retry={() => void salesReport.refetch()} /></div> : salesReport.data?.items.length ? (
            <div className="table-wrap">
              <table>
                <thead><tr><th>Sale #</th><th>Patient</th><th>Cashier</th><th>Total</th><th>Status</th><th>Date</th></tr></thead>
                <tbody>
                  {salesReport.data.items.slice(0, 8).map((sale) => (
                    <tr key={sale.sale_id}>
                      <td className="font-mono text-xs font-semibold">{sale.sale_number}</td>
                      <td className="text-xs">{sale.patient_name}</td>
                      <td className="text-xs text-slate-500">{sale.cashier}</td>
                      <td className="text-xs font-bold tabular-nums">{money(sale.total)}</td>
                      <td><StatusBadge status={sale.payment_status} /></td>
                      <td className="text-[11px] text-slate-500 tabular-nums">{sale.created_at ? new Date(sale.created_at).toLocaleString() : '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : <EmptyState title="No sales recorded" body="Completed pharmacy checkouts will appear here." />}
        </Panel>
      </div>

      {receipt && (
        <div className="fixed inset-0 z-[80] flex items-center justify-center bg-slate-950/50 p-4" onMouseDown={(e) => { if (e.target === e.currentTarget) setReceipt(null) }}>
          <section className="surface max-h-[90vh] w-full max-w-xl overflow-y-auto rounded-xl p-6 shadow-elevated">
            <div className="flex items-start justify-between gap-3">
              <div>
                <div className="flex items-center gap-1.5 text-emerald-700 dark:text-emerald-300">
                  <CheckCircle2 size={16} />
                  <span className="text-[11px] font-bold uppercase tracking-wider">Sale completed</span>
                </div>
                <h2 className="mt-1.5 text-lg font-bold">{receipt.invoice_number}</h2>
                <p className="text-xs text-slate-500">{receipt.patient_name}</p>
              </div>
              <button className="btn-secondary" onClick={() => setReceipt(null)}>Close</button>
            </div>
            <div className="my-4 divide-y divide-slate-100 border-y border-slate-200 dark:divide-slate-800 dark:border-slate-800">
              {receipt.items.map((item, idx) => (
                <div key={item.inventory_item_id || idx} className="flex justify-between gap-3 py-2.5 text-xs">
                  <span>{item.name || item.description} × {item.quantity}</span>
                  <b className="tabular-nums">{money(item.line_total)}</b>
                </div>
              ))}
            </div>
            <div className="space-y-1.5 text-xs">
              <Row label="Subtotal" value={money(receipt.subtotal)} />
              <Row label="Discount" value={`− ${money(receipt.discount)}`} />
              <Row label="Tax" value={money(receipt.tax)} />
              <Row label="Total" value={money(receipt.total)} />
              <Row label="Paid" value={money(receipt.amount_paid)} />
              <Row label="Balance due" value={money(receipt.balance_due)} />
              {receipt.amount_received !== undefined && <Row label="Amount received" value={money(receipt.amount_received)} />}
              {receipt.change_due !== undefined && <Row label="Change due" value={money(receipt.change_due)} />}
              {receipt.payment_status && <Row label="Payment status" value={receipt.payment_status} />}
            </div>
            <div className="mt-6 flex flex-wrap justify-end gap-2">
              <button className="btn-secondary" onClick={() => setReceipt(null)}>New sale</button>
              <button className="btn-primary" onClick={() => printReceipt(receipt)}><Printer size={14} /> Print receipt</button>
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
