import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, FileText, FlaskConical, Printer, TestTube2 } from 'lucide-react'
import { get, patch, post } from '../lib/api'
import { useAuth } from '../lib/auth'
import { Badge, PageTitle, Panel } from '../components/Primitives'
import { DataTable, type DataColumn } from '../components/ui/DataTable'
import { DetailDrawer } from '../components/ui/DetailDrawer'
import { FilterBar } from '../components/ui/FilterBar'
import { openPrintDocument, escHtml } from '../components/ui/PrintLayout'
import { StatCard } from '../components/ui/StatCard'
import { StatusBadge } from '../components/ui/StatusBadge'
import { useToast } from '../components/ui/Toast'

type LabItem = {
  item_id: number; order_id: number; encounter_id: number; patient_id: number
  patient_name: string; mrn: string; test_id: number; test: string; code: string
  priority: string; order_status: string; item_status: string; unit?: string | null
  reference_range?: string | null
  result_id?: number | null; result_value?: string | null; numeric_value?: number | null
  flag?: string | null; comments?: string | null; verified?: boolean; verified_by?: string | null
  resulted_at?: string | null
}

type LabReport = {
  clinic_name: string; order_id: number; item_id: number; encounter_id: number
  patient_name: string; patient_mrn: string; test_name: string; test_code: string
  priority: string; status: string; result_value?: string | null; numeric_value?: number | null
  unit?: string | null; reference_range?: string | null; flag?: string | null
  comments?: string | null; verified: boolean; verified_by?: string | null; resulted_at?: string | null
}

function printLabReport(report: LabReport) {
  openPrintDocument({
    title: `Lab Report #${report.item_id}`,
    subtitle: `${report.clinic_name} · Laboratory Diagnostic Report`,
    bodyHtml: `
      <div class="grid">
        <div class="kv"><span>Patient</span><b>${escHtml(report.patient_name)}</b></div>
        <div class="kv"><span>MRN</span><b>${escHtml(report.patient_mrn)}</b></div>
        <div class="kv"><span>Order / Encounter</span><b>#${report.order_id} / #${report.encounter_id}</b></div>
        <div class="kv"><span>Verification</span><b>${report.verified ? `Verified by ${escHtml(report.verified_by || 'Lab Staff')}` : 'Pending verification'}</b></div>
      </div>
      <table>
        <thead><tr><th>Test</th><th>Result</th><th>Unit</th><th>Reference Range</th><th>Flag</th></tr></thead>
        <tbody>
          <tr>
            <td><b>${escHtml(report.test_name)}</b> (${escHtml(report.test_code)})</td>
            <td><b>${escHtml(report.result_value ?? report.numeric_value ?? '—')}</b></td>
            <td>${escHtml(report.unit || '—')}</td>
            <td>${escHtml(report.reference_range || '—')}</td>
            <td>${escHtml(report.flag || '—')}</td>
          </tr>
        </tbody>
      </table>
      ${report.comments ? `<h2>Laboratory Comments</h2><div class="box">${escHtml(report.comments)}</div>` : ''}
    `,
  })
}

export default function DiagnosticsWorkspace() {
  const qc = useQueryClient()
  const toast = useToast()
  const { user } = useAuth()
  const canEnterResults = !!user?.is_superuser || !!user?.roles?.some((r) => ['Lab Technician', 'Admin', 'Super Admin'].includes(r))

  const [view, setView] = useState<'queue' | 'completed'>('queue')
  const [search, setSearch] = useState('')
  const [selected, setSelected] = useState<LabItem | null>(null)
  const [resultValue, setResultValue] = useState('')
  const [numericValue, setNumericValue] = useState('')
  const [unit, setUnit] = useState('')
  const [referenceRange, setReferenceRange] = useState('')
  const [flag, setFlag] = useState('unknown')
  const [comments, setComments] = useState('')
  const [verify, setVerify] = useState(true)

  const queue = useQuery({ queryKey: ['diagnostics-lab-queue'], queryFn: () => get<LabItem[]>('/diagnostics/lab-queue') })
  const allResults = useQuery({ queryKey: ['diagnostics-lab-results-list'], queryFn: () => get<LabItem[]>('/diagnostics/lab-results-list') })

  const activeRows = useMemo(() => {
    const base = view === 'queue'
      ? (queue.data || [])
      : (allResults.data || []).filter((x) => x.item_status === 'completed' || x.item_status === 'resulted')
    return base.filter((item) => `${item.patient_name} ${item.mrn} ${item.test} ${item.code}`.toLowerCase().includes(search.toLowerCase()))
  }, [view, queue.data, allResults.data, search])

  const updateSpecimen = useMutation({
    mutationFn: ({ itemId, status }: { itemId: number; status: string }) =>
      patch(`/diagnostics/lab-order-items/${itemId}/status`, { status }),
    onSuccess: (_data, vars) => {
      toast.push(`Specimen marked ${vars.status.replaceAll('_', ' ')}.`, 'success')
      if (selected && selected.item_id === vars.itemId) {
        setSelected({ ...selected, item_status: vars.status })
      }
      void qc.invalidateQueries({ queryKey: ['diagnostics-lab-queue'] })
      void qc.invalidateQueries({ queryKey: ['diagnostics-lab-results-list'] })
    },
    onError: (e) => toast.push(e.message, 'error'),
  })

  const saveResult = useMutation({
    mutationFn: () => {
      if (!selected) throw new Error('Select a laboratory work item.')
      return post(`/diagnostics/lab-order-items/${selected.item_id}/result`, {
        result_value: resultValue || null,
        numeric_value: numericValue.trim() === '' ? null : Number(numericValue),
        unit: unit || null,
        reference_range: referenceRange || null,
        flag,
        comments: comments || null,
        verify,
      })
    },
    onSuccess: () => {
      setSelected(null); setResultValue(''); setNumericValue(''); setUnit(''); setReferenceRange(''); setFlag('unknown'); setComments('')
      toast.push('Laboratory result saved.', 'success')
      void qc.invalidateQueries({ queryKey: ['diagnostics-lab-queue'] })
      void qc.invalidateQueries({ queryKey: ['diagnostics-lab-results-list'] })
      void qc.invalidateQueries({ queryKey: ['portal-dashboard'] })
    },
    onError: (e) => toast.push(e.message, 'error'),
  })

  const verifyExisting = useMutation({
    mutationFn: (resultId: number) => post(`/diagnostics/lab-results/${resultId}/verify`, {}),
    onSuccess: () => {
      setSelected(null)
      toast.push('Result verified and published to patient record.', 'success')
      void qc.invalidateQueries({ queryKey: ['diagnostics-lab-queue'] })
      void qc.invalidateQueries({ queryKey: ['diagnostics-lab-results-list'] })
    },
    onError: (e) => toast.push(e.message, 'error'),
  })

  async function handlePrintReport(itemId: number) {
    try {
      const report = await get<LabReport>(`/diagnostics/lab-order-items/${itemId}/report`)
      printLabReport(report)
    } catch (e) {
      toast.push(e instanceof Error ? e.message : 'Unable to load report.', 'error')
    }
  }

  function openItem(item: LabItem) {
    setSelected(item)
    setResultValue(item.result_value || '')
    setNumericValue(item.numeric_value != null ? String(item.numeric_value) : '')
    setUnit(item.unit || '')
    setReferenceRange(item.reference_range || '')
    setFlag(item.flag || 'unknown')
    setComments(item.comments || '')
  }

  const columns: DataColumn<LabItem>[] = [
    {
      key: 'patient',
      header: 'Patient',
      render: (item) => (
        <div>
          <div className="font-semibold text-slate-900 dark:text-white">{item.patient_name}</div>
          <div className="text-[11px] text-slate-400 font-mono">{item.mrn} · Encounter #{item.encounter_id}</div>
        </div>
      ),
    },
    {
      key: 'test',
      header: 'Test',
      render: (item) => (
        <div>
          <div className="font-semibold">{item.test}</div>
          <div className="font-mono text-[11px] text-slate-400">{item.code}</div>
        </div>
      ),
    },
    {
      key: 'priority',
      header: 'Priority',
      render: (item) => <StatusBadge status={item.priority} />,
    },
    {
      key: 'status',
      header: 'Status',
      render: (item) => <StatusBadge status={item.item_status} />,
    },
    {
      key: 'range',
      header: 'Result / Ref range',
      render: (item) => (
        <span className="text-xs text-slate-600 dark:text-slate-300">
          {item.result_value ?? (item.numeric_value != null ? `${item.numeric_value} ${item.unit || ''}` : item.reference_range || '—')}
        </span>
      ),
    },
    {
      key: 'action',
      header: 'Action',
      align: 'right',
      render: (item) => (
        <div className="flex justify-end gap-1.5" onClick={(e) => e.stopPropagation()}>
          {(item.item_status === 'completed' || item.item_status === 'resulted') && (
            <button type="button" className="btn-secondary h-7 px-2 text-[11px]" onClick={() => void handlePrintReport(item.item_id)}>
              <Printer size={12} /> Report
            </button>
          )}
          <button type="button" className="btn-secondary h-7 px-2 text-[11px]" onClick={() => openItem(item)}>
            <FileText size={12} /> Details
          </button>
        </div>
      ),
    },
  ]

  return (
    <div className="space-y-5">
      <PageTitle
        eyebrow="Diagnostics operations"
        title="Laboratory workbench"
        description="Track specimen collection, enter analytical results, verify diagnostic observations, and print patient lab reports."
      />

      <div className="grid gap-3 sm:grid-cols-3">
        <StatCard label="Open work items" value={queue.data?.length ?? '—'} tone="teal" />
        <StatCard label="Urgent / STAT" value={queue.data?.filter((x) => ['urgent', 'stat'].includes(x.priority)).length ?? '—'} tone="rose" />
        <StatCard label="Completed reports" value={(allResults.data || []).filter((x) => x.item_status === 'completed').length} tone="emerald" />
      </div>

      <div className="admin-tabs" role="tablist">
        <button role="tab" aria-selected={view === 'queue'} className={`admin-tab ${view === 'queue' ? 'active' : ''}`} onClick={() => setView('queue')}>
          <FlaskConical size={14} /> Pending queue ({queue.data?.length ?? 0})
        </button>
        <button role="tab" aria-selected={view === 'completed'} className={`admin-tab ${view === 'completed' ? 'active' : ''}`} onClick={() => setView('completed')}>
          <CheckCircle2 size={14} /> Resulted &amp; verified
        </button>
      </div>

      <Panel className="overflow-hidden">
        <FilterBar
          search={search}
          onSearchChange={setSearch}
          searchPlaceholder="Search patient, MRN, test name or code…"
          right={<Badge tone="teal">{activeRows.length} items</Badge>}
        />
        <DataTable
          rows={activeRows}
          columns={columns}
          rowKey={(item) => item.item_id}
          loading={view === 'queue' ? queue.isLoading : allResults.isLoading}
          error={(view === 'queue' ? queue.error : allResults.error) as Error | null}
          onRetry={() => void (view === 'queue' ? queue.refetch() : allResults.refetch())}
          onRowClick={openItem}
          emptyTitle={view === 'queue' ? 'No pending laboratory work' : 'No completed tests yet'}
          emptyBody={view === 'queue' ? 'New orders from clinical encounters will appear here.' : 'Verified lab reports will appear here.'}
        />
      </Panel>

      <DetailDrawer
        open={!!selected}
        onClose={() => setSelected(null)}
        eyebrow="Laboratory work item"
        title={selected?.test || ''}
        subtitle={selected ? `${selected.patient_name} · ${selected.mrn}` : ''}
        footer={
          selected ? (
            <>
              {(selected.item_status === 'completed' || selected.item_status === 'resulted') && (
                <button className="btn-secondary" onClick={() => void handlePrintReport(selected.item_id)}>
                  <Printer size={14} /> Print report
                </button>
              )}
              <button className="btn-secondary ml-auto" onClick={() => setSelected(null)}>Close</button>
            </>
          ) : undefined
        }
      >
        {selected && (
          <div className="space-y-5">
            <div className="grid grid-cols-2 gap-3">
              <Info label="Patient" value={selected.patient_name} />
              <Info label="MRN" value={selected.mrn} />
              <Info label="Order / Encounter" value={`#${selected.order_id} / #${selected.encounter_id}`} />
              <Info label="Priority / Status" value={`${selected.priority} · ${selected.item_status}`} />
            </div>

            {canEnterResults && selected.item_status !== 'completed' && (
              <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-3.5 dark:border-slate-800 dark:bg-slate-900/40">
                <div className="mb-2 flex items-center gap-1.5 text-xs font-bold">
                  <TestTube2 size={14} className="text-teal-600" /> Specimen tracking
                </div>
                <div className="flex flex-wrap gap-2">
                  {(['pending', 'collected', 'in_progress'] as const).map((st) => (
                    <button
                      key={st}
                      type="button"
                      disabled={updateSpecimen.isPending || selected.item_status === st}
                      onClick={() => updateSpecimen.mutate({ itemId: selected.item_id, status: st })}
                      className={`rounded-md border px-2.5 py-1.5 text-xs font-semibold capitalize ${selected.item_status === st ? 'border-teal-600 bg-teal-50 text-teal-800' : 'border-slate-200 bg-white dark:border-slate-700 dark:bg-slate-900'}`}
                    >
                      Mark {st.replaceAll('_', ' ')}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {!canEnterResults ? (
              <div className="rounded-lg bg-slate-50 p-4 text-xs text-slate-600 dark:bg-slate-900 dark:text-slate-300">
                Your role can review test requests and print verified reports. Result entry is restricted to authorized laboratory staff.
              </div>
            ) : (
              <div className="space-y-3 border-t border-slate-200 pt-4 dark:border-slate-800">
                <h3 className="text-sm font-bold">Result entry &amp; verification</h3>
                <label className="block text-xs font-semibold">Text result
                  <input className="input mt-1" value={resultValue} onChange={(e) => setResultValue(e.target.value)} placeholder="e.g. Negative, Within reference interval…" />
                </label>
                <div className="grid grid-cols-2 gap-3">
                  <label className="block text-xs font-semibold">Numeric result
                    <input className="input mt-1 tabular-nums" type="number" step="any" value={numericValue} onChange={(e) => setNumericValue(e.target.value)} placeholder="Optional" />
                  </label>
                  <label className="block text-xs font-semibold">Unit
                    <input className="input mt-1" value={unit} onChange={(e) => setUnit(e.target.value)} />
                  </label>
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <label className="block text-xs font-semibold">Reference range
                    <input className="input mt-1" value={referenceRange} onChange={(e) => setReferenceRange(e.target.value)} />
                  </label>
                  <label className="block text-xs font-semibold">Result flag
                    <select className="input mt-1" value={flag} onChange={(e) => setFlag(e.target.value)}>
                      <option value="unknown">Not classified</option>
                      <option value="normal">Normal</option>
                      <option value="low">Low</option>
                      <option value="high">High</option>
                      <option value="abnormal">Abnormal</option>
                      <option value="critical">Critical</option>
                    </select>
                  </label>
                </div>
                <label className="block text-xs font-semibold">Comments
                  <textarea className="input mt-1 min-h-20" value={comments} onChange={(e) => setComments(e.target.value)} placeholder="Laboratory observations…" />
                </label>
                <label className="flex items-center gap-2 text-xs font-medium">
                  <input type="checkbox" className="accent-teal-600" checked={verify} onChange={(e) => setVerify(e.target.checked)} />
                  Verify result now (makes report visible to patient)
                </label>
                {saveResult.error && <p role="alert" className="text-xs text-rose-600">{saveResult.error.message}</p>}
                <button className="btn-primary w-full" disabled={saveResult.isPending || (!resultValue.trim() && numericValue.trim() === '') || selected.item_status === 'completed'} onClick={() => saveResult.mutate()}>
                  {saveResult.isPending ? 'Saving…' : verify ? 'Save & verify result' : 'Save result for verification'} <CheckCircle2 size={15} />
                </button>
                {selected.item_status === 'resulted' && selected.result_id && !selected.verified && (
                  <button className="btn-secondary w-full" disabled={verifyExisting.isPending} onClick={() => verifyExisting.mutate(selected.result_id!)}>
                    Verify pending result
                  </button>
                )}
              </div>
            )}
          </div>
        )}
      </DetailDrawer>
    </div>
  )
}

function Info({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-3 dark:border-slate-800 dark:bg-slate-900/50">
      <p className="text-[10px] font-bold uppercase tracking-wider text-slate-400">{label}</p>
      <p className="mt-1 text-xs font-bold text-slate-900 dark:text-white">{value}</p>
    </div>
  )
}
