import { openPrintDocument, escHtml } from '../ui/PrintLayout'

export function printAppointmentDocument(params: {
  id: number
  patientName: string
  doctorName: string
  startsAt: string
  status: string
  reason?: string | null
}) {
  openPrintDocument({
    title: `Appointment Slip #${params.id}`,
    subtitle: 'Scheduling Confirmation · ClinicOS AI',
    footer: 'Arrive 15 minutes before your scheduled visit. Scheduling confirmation only.',
    bodyHtml: `
      <div class="grid">
        <div class="kv"><span>Appointment ID</span><b>#${params.id}</b></div>
        <div class="kv"><span>Status</span><b>${escHtml(params.status.replaceAll('_', ' '))}</b></div>
        <div class="kv"><span>Patient</span><b>${escHtml(params.patientName)}</b></div>
        <div class="kv"><span>Doctor</span><b>${escHtml(params.doctorName)}</b></div>
        <div class="kv"><span>Scheduled Time</span><b>${escHtml(new Date(params.startsAt).toLocaleString())}</b></div>
        <div class="kv"><span>Visit Reason</span><b>${escHtml(params.reason || 'Consultation')}</b></div>
      </div>
    `,
  })
}

export function printInvoiceDocument(params: {
  clinicName: string
  invoiceNumber: string
  patientName: string
  patientMrn?: string | null
  status: string
  currency?: string
  items: { description: string; quantity: number; unit_price: number; line_total: number }[]
  subtotal: number
  discount: number
  tax: number
  total: number
  paid: number
  balanceDue: number
}) {
  const fmt = (v: number) =>
    new Intl.NumberFormat('en-PK', { style: 'currency', currency: params.currency || 'PKR', maximumFractionDigits: 2 }).format(v)
  const rows = params.items
    .map((item) => `<tr><td>${escHtml(item.description)}</td><td>${item.quantity}</td><td>${fmt(item.unit_price)}</td><td>${fmt(item.line_total)}</td></tr>`)
    .join('')
  openPrintDocument({
    title: params.invoiceNumber,
    subtitle: `${params.clinicName} · Official Invoice & Payment Statement`,
    bodyHtml: `
      <div class="grid">
        <div class="kv"><span>Patient</span><b>${escHtml(params.patientName)}</b></div>
        <div class="kv"><span>MRN</span><b>${escHtml(params.patientMrn || '—')}</b></div>
        <div class="kv"><span>Invoice #</span><b>${escHtml(params.invoiceNumber)}</b></div>
        <div class="kv"><span>Status</span><b>${escHtml(params.status)}</b></div>
      </div>
      <table><thead><tr><th>Description</th><th>Qty</th><th>Unit Price</th><th>Line Total</th></tr></thead><tbody>${rows}</tbody></table>
      <div class="totals">
        <div><span>Subtotal</span><b>${fmt(params.subtotal)}</b></div>
        <div><span>Discount</span><b>− ${fmt(params.discount)}</b></div>
        <div><span>Tax</span><b>${fmt(params.tax)}</b></div>
        <div class="grand"><span>Total</span><b>${fmt(params.total)}</b></div>
        <div><span>Paid</span><b>${fmt(params.paid)}</b></div>
        <div><span>Balance Due</span><b>${fmt(params.balanceDue)}</b></div>
      </div>
    `,
  })
}

export function printLabReportDocument(params: {
  clinicName: string
  orderId: number
  itemId: number
  patientName: string
  patientMrn: string
  testName: string
  testCode: string
  status: string
  resultValue?: string | number | null
  unit?: string | null
  referenceRange?: string | null
  flag?: string | null
  comments?: string | null
  verified: boolean
  verifiedBy?: string | null
  resultedAt?: string | null
}) {
  openPrintDocument({
    title: `Laboratory Report · ${params.testCode}`,
    subtitle: `${params.clinicName} · Order #${params.orderId}`,
    footer: params.verified
      ? `Verified electronically by ${params.verifiedBy || 'Authorized Lab Staff'}.`
      : 'Preliminary unverified result — clinical review required.',
    bodyHtml: `
      <div class="grid">
        <div class="kv"><span>Patient</span><b>${escHtml(params.patientName)}</b></div>
        <div class="kv"><span>MRN</span><b>${escHtml(params.patientMrn)}</b></div>
        <div class="kv"><span>Test</span><b>${escHtml(params.testName)} (${escHtml(params.testCode)})</b></div>
        <div class="kv"><span>Status</span><b>${escHtml(params.status)}</b></div>
        <div class="kv"><span>Resulted At</span><b>${escHtml(params.resultedAt ? new Date(params.resultedAt).toLocaleString() : '—')}</b></div>
        <div class="kv"><span>Verified By</span><b>${escHtml(params.verified ? (params.verifiedBy || 'Lab Staff') : 'Pending verification')}</b></div>
      </div>
      <table>
        <thead><tr><th>Parameter</th><th>Result</th><th>Reference Range</th><th>Flag</th></tr></thead>
        <tbody>
          <tr>
            <td>${escHtml(params.testName)}</td>
            <td><b>${escHtml(params.resultValue ?? '—')}</b> ${escHtml(params.unit || '')}</td>
            <td>${escHtml(params.referenceRange || '—')}</td>
            <td>${escHtml(params.flag || '—')}</td>
          </tr>
        </tbody>
      </table>
      ${params.comments ? `<h2>Laboratory Comments</h2><p>${escHtml(params.comments)}</p>` : ''}
    `,
  })
}
