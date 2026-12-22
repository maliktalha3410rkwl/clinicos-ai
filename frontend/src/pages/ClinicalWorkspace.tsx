import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Activity, AlertTriangle, CheckCircle2, ClipboardCheck, FileText, FlaskConical, Pill, Printer, Stethoscope } from 'lucide-react'
import { get, post } from '../lib/api'
import { useAuth } from '../lib/auth'
import { EmptyState, ErrorState, Loading, PageTitle, Panel } from '../components/Primitives'
import { openPrintDocument, escHtml } from '../components/ui/PrintLayout'
import { StatCard } from '../components/ui/StatCard'
import { StatusBadge } from '../components/ui/StatusBadge'
import { useToast } from '../components/ui/Toast'

type QueueItem = { id: number; patient_id: number; patient_name: string; mrn?: string; starts_at: string; status: string; reason?: string }
type Dashboard = { portal: string; appointments?: QueueItem[] }
type Timeline = {
  encounter: { id: number; patient_id: number; patient_name: string; started_at: string; status: string; chief_complaint?: string; clinical_summary?: string | null; follow_up_instructions?: string | null }
  vitals: Record<string, unknown>[]
  notes: Record<string, unknown>[]
  diagnoses?: { id: number; code: string; description: string; is_primary: boolean; notes?: string | null }[]
  prescriptions: Record<string, unknown>[]
  lab_orders: Record<string, unknown>[]
}
type Medicine = { medication_id: number; name: string; unit_price: number }
type LabTest = { id: number; name: string; code: string; price: number }
type DiagnosisOption = { id: number; code: string; description: string }
type PatientProfileBanner = {
  allergies: { id: number; name: string; severity: string; reaction?: string | null }[]
  medical_history: { id: number; category: string; description: string; is_current: boolean }[]
}

export default function ClinicalWorkspace() {
  const qc = useQueryClient()
  const { user } = useAuth()
  const toast = useToast()
  const canPrescribe = !!user?.is_superuser || !!user?.roles?.some((role) => ['Doctor', 'Admin', 'Super Admin'].includes(role))
  const canComplete = canPrescribe

  const [encounterId, setEncounterId] = useState<number | null>(null)
  const [vitals, setVitals] = useState({ temperature_c: '', heart_rate_bpm: '', respiratory_rate: '', systolic_bp: '', diastolic_bp: '', spo2_pct: '', weight_kg: '', height_cm: '' })
  const [note, setNote] = useState('')
  const [noteType, setNoteType] = useState('progress')
  const [diagnosisId, setDiagnosisId] = useState('')
  const [diagnosisPrimary, setDiagnosisPrimary] = useState(true)
  const [diagnosisNotes, setDiagnosisNotes] = useState('')
  const [medicationId, setMedicationId] = useState('')
  const [dose, setDose] = useState('')
  const [frequency, setFrequency] = useState('')
  const [duration, setDuration] = useState('')
  const [quantity, setQuantity] = useState('')
  const [instructions, setInstructions] = useState('')
  const [testIds, setTestIds] = useState<number[]>([])
  const [message, setMessage] = useState('')
  const [visitSummary, setVisitSummary] = useState('')
  const [followUp, setFollowUp] = useState('')

  const dashboard = useQuery({ queryKey: ['portal-dashboard'], queryFn: () => get<Dashboard>('/portal/dashboard') })
  const timeline = useQuery({ queryKey: ['encounter-timeline', encounterId], queryFn: () => get<Timeline>(`/encounters/${encounterId}/timeline`), enabled: !!encounterId })
  const selectedPatientId = timeline.data?.encounter.patient_id
  const patientBanner = useQuery({
    queryKey: ['encounter-patient-profile', selectedPatientId],
    queryFn: () => get<PatientProfileBanner>(`/patients/${selectedPatientId}/profile`),
    enabled: !!selectedPatientId,
  })
  const medicines = useQuery({ queryKey: ['clinical-medicines'], queryFn: () => get<Medicine[]>('/pharmacy/catalog') })
  const tests = useQuery({ queryKey: ['clinical-lab-catalog'], queryFn: () => get<LabTest[]>('/diagnostics/lab_test_catalog?limit=100') })
  const diagnosisCatalog = useQuery({ queryKey: ['clinical-diagnoses'], queryFn: () => get<DiagnosisOption[]>('/encounters/diagnoses/catalog') })

  const openEncounter = useMutation({
    mutationFn: (appointmentId: number) => post<{ id: number }>(`/encounters/from-appointment/${appointmentId}`, {}),
    onSuccess: (result) => {
      setEncounterId(result.id)
      setMessage('Clinical encounter opened.')
      toast.push(`Opened encounter #${result.id}.`, 'success')
      void qc.invalidateQueries({ queryKey: ['encounter-timeline'] })
    },
    onError: (e) => { setMessage(e.message); toast.push(e.message, 'error') },
  })
  const saveVitals = useMutation({
    mutationFn: () => post(`/encounters/${encounterId}/vitals`, Object.fromEntries(Object.entries(vitals).filter(([, v]) => v !== '').map(([k, v]) => [k, Number(v)]))),
    onSuccess: () => {
      setVitals({ temperature_c: '', heart_rate_bpm: '', respiratory_rate: '', systolic_bp: '', diastolic_bp: '', spo2_pct: '', weight_kg: '', height_cm: '' })
      setMessage('Vital signs saved.')
      toast.push('Vitals saved.', 'success')
      void timeline.refetch()
    },
    onError: (e) => { setMessage(e.message); toast.push(e.message, 'error') },
  })
  const saveNote = useMutation({
    mutationFn: () => post(`/encounters/${encounterId}/notes`, { note_type: noteType, content: note, sign: false }),
    onSuccess: () => {
      setNote('')
      setMessage('Clinical note saved.')
      toast.push('Clinical note saved.', 'success')
      void timeline.refetch()
    },
    onError: (e) => { setMessage(e.message); toast.push(e.message, 'error') },
  })
  const saveDiagnosis = useMutation({
    mutationFn: () => post(`/encounters/${encounterId}/diagnoses`, { diagnosis_id: Number(diagnosisId), is_primary: diagnosisPrimary, notes: diagnosisNotes || null }),
    onSuccess: () => {
      setDiagnosisId('')
      setDiagnosisNotes('')
      setMessage('ICD-10 diagnosis recorded.')
      toast.push('Diagnosis attached to encounter.', 'success')
      void timeline.refetch()
    },
    onError: (e) => { setMessage(e.message); toast.push(e.message, 'error') },
  })
  const savePrescription = useMutation({
    mutationFn: () => post(`/encounters/${encounterId}/prescriptions`, { items: [{ medication_id: Number(medicationId), dose, route: 'Oral', frequency, duration_days: duration ? Number(duration) : null, quantity: Number(quantity), instructions }] }),
    onSuccess: () => {
      setMedicationId(''); setDose(''); setFrequency(''); setDuration(''); setQuantity(''); setInstructions('')
      setMessage('Prescription saved and sent to the pharmacy queue.')
      toast.push('Prescription sent to pharmacy.', 'success')
      void timeline.refetch()
    },
    onError: (e) => { setMessage(e.message); toast.push(e.message, 'error') },
  })
  const saveLabOrder = useMutation({
    mutationFn: () => post(`/encounters/${encounterId}/lab-orders`, { priority: 'routine', test_ids: testIds }),
    onSuccess: () => {
      setTestIds([])
      setMessage('Laboratory order created.')
      toast.push('Laboratory order sent.', 'success')
      void timeline.refetch()
    },
    onError: (e) => { setMessage(e.message); toast.push(e.message, 'error') },
  })
  const completeVisit = useMutation({
    mutationFn: () => post<{ discharge_summary_id: number }>(`/encounters/${encounterId}/complete`, { summary: visitSummary, follow_up_instructions: followUp || null }),
    onSuccess: () => {
      setMessage('Visit completed. Discharge summary saved to the patient record.')
      toast.push('Encounter completed and discharge summary saved.', 'success')
      void timeline.refetch()
      void qc.invalidateQueries({ queryKey: ['portal-dashboard'] })
    },
    onError: (e) => { setMessage(e.message); toast.push(e.message, 'error') },
  })

  const queue = dashboard.data?.appointments || []
  const selected = timeline.data
  const canOpen = (status: string) => status === 'checked_in'
  const isClosed = selected?.encounter.status === 'completed' || selected?.encounter.status === 'cancelled'
  const checkedInCount = queue.filter((q) => q.status === 'checked_in').length

  return (
    <div className="space-y-5">
      <PageTitle eyebrow="Care delivery" title="Clinical workspace" description="Review checked-in patients, inspect allergies, document vitals, diagnoses, prescriptions and lab orders." />

      {message && (
        <div role="status" className="rounded-xl border border-teal-200 bg-teal-50 p-3 text-xs font-medium text-[#0f766e] dark:border-teal-900/40 dark:bg-teal-950/30 dark:text-teal-200">
          {message}
        </div>
      )}

      {!encounterId ? (
        <div className="space-y-5">
          <div className="grid gap-4 sm:grid-cols-3">
            <StatCard label="Assigned queue" value={queue.length} icon={<Stethoscope size={18} />} tone="teal" detail="Today's visits" />
            <StatCard label="Ready to see" value={checkedInCount} icon={<CheckCircle2 size={18} />} tone="emerald" detail="Checked-in patients" />
            <StatCard label="Workspace status" value="Ready" icon={<ClipboardCheck size={18} />} tone="navy" detail="Select a checked-in visit" />
          </div>

          <Panel className="overflow-hidden">
            <div className="flex items-center justify-between border-b border-slate-100 p-4 dark:border-slate-800">
              <div>
                <h2 className="text-sm font-bold text-[#102b38] dark:text-slate-100">Today's patient queue</h2>
                <p className="text-xs text-slate-500">Only appointments assigned to your clinical role are returned.</p>
              </div>
              <StatusBadge tone="teal">{queue.length} visits</StatusBadge>
            </div>
            {dashboard.isLoading ? <Loading /> : dashboard.error ? (
              <div className="p-4"><ErrorState message={(dashboard.error as Error).message} retry={() => void dashboard.refetch()} /></div>
            ) : queue.length ? (
              <div className="divide-y divide-slate-100 dark:divide-slate-800">
                {queue.map((item) => (
                  <div key={item.id} className="flex flex-wrap items-center justify-between gap-3 p-4 transition hover:bg-teal-50/40 dark:hover:bg-teal-950/20">
                    <div className="min-w-0">
                      <p className="text-sm font-bold text-[#102b38] dark:text-slate-100">{item.patient_name}</p>
                      <p className="mt-1 text-xs text-slate-500">{item.mrn || `Patient #${item.patient_id}`} · {new Date(item.starts_at).toLocaleString()} · {item.reason || 'Consultation'}</p>
                    </div>
                    <div className="flex items-center gap-2.5">
                      <StatusBadge status={item.status} />
                      <button className="btn-primary" disabled={!canOpen(item.status) || openEncounter.isPending} onClick={() => openEncounter.mutate(item.id)}>
                        <Stethoscope size={14} /> Open visit
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <EmptyState title="No patients in today's queue" body="Checked-in appointments assigned to your role will appear here." />
            )}
          </Panel>
        </div>
      ) : (
        <>
          {timeline.isLoading ? <Loading /> : timeline.error ? (
            <ErrorState message={(timeline.error as Error).message} retry={() => void timeline.refetch()} />
          ) : selected && (
            <div className="space-y-5">
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-teal-200 bg-teal-50/70 p-4 dark:border-teal-900/40 dark:bg-teal-950/25">
                <div>
                  <div className="text-[11px] font-bold uppercase tracking-[0.14em] text-[#0f766e] dark:text-teal-400">Active encounter #{selected.encounter.id}</div>
                  <h2 className="mt-1 text-lg font-bold text-[#102b38] dark:text-slate-100">{selected.encounter.patient_name}</h2>
                  <p className="text-xs text-slate-600 dark:text-slate-300">{selected.encounter.chief_complaint || 'Clinical consultation'} · Status: <span className="font-semibold capitalize">{selected.encounter.status.replaceAll('_', ' ')}</span></p>
                </div>
                <button className="btn-secondary" onClick={() => setEncounterId(null)}>Back to queue</button>
              </div>

              {patientBanner.data && (patientBanner.data.allergies.length > 0 || patientBanner.data.medical_history.length > 0) && (
                <div className="grid gap-3 md:grid-cols-2">
                  <div className="rounded-2xl border border-amber-200 bg-amber-50/70 p-3.5 text-xs dark:border-amber-900/40 dark:bg-amber-950/25">
                    <div className="flex items-center gap-1.5 font-bold text-amber-800 dark:text-amber-300">
                      <AlertTriangle size={14} /> Allergies ({patientBanner.data.allergies.length})
                    </div>
                    <div className="mt-1.5 flex flex-wrap gap-1.5">
                      {patientBanner.data.allergies.length ? patientBanner.data.allergies.map((a) => (
                        <StatusBadge key={a.id} tone={a.severity === 'severe' || a.severity === 'high' ? 'rose' : 'amber'}>
                          {a.name} ({a.severity})
                        </StatusBadge>
                      )) : <span className="text-slate-500">None recorded</span>}
                    </div>
                  </div>
                  <div className="rounded-2xl border border-slate-200 bg-slate-50/80 p-3.5 text-xs dark:border-slate-800 dark:bg-slate-900">
                    <div className="font-bold text-[#102b38] dark:text-slate-100">Active medical history</div>
                    <div className="mt-1 text-slate-600 dark:text-slate-300">
                      {patientBanner.data.medical_history.filter((h) => h.is_current).map((h) => `${h.category}: ${h.description}`).join(' · ') || 'No active chronic conditions recorded'}
                    </div>
                  </div>
                </div>
              )}

              <div className="grid gap-5 xl:grid-cols-2">
                <Panel className="p-5">
                  <div className="mb-4 flex items-center gap-2">
                    <Activity className="text-[#0f766e]" size={18} />
                    <div>
                      <h3 className="text-sm font-bold">Record vital signs</h3>
                      <p className="text-xs text-slate-500">Physiological range validation is enforced by the API.</p>
                    </div>
                  </div>
                  <div className="grid grid-cols-2 gap-3">
                    {Object.entries(vitals).map(([key, value]) => (
                      <label key={key} className="text-xs font-semibold capitalize text-slate-600 dark:text-slate-300">
                        {key.replaceAll('_', ' ')}
                        <input className="input mt-1" type="number" step="any" value={value} onChange={(e) => setVitals((v) => ({ ...v, [key]: e.target.value }))} />
                      </label>
                    ))}
                  </div>
                  <button className="btn-primary mt-4" disabled={isClosed || saveVitals.isPending || !Object.values(vitals).some(Boolean)} onClick={() => saveVitals.mutate()}>Save vitals</button>
                  <div className="mt-5 space-y-2">
                    {selected.vitals.map((v, i) => (
                      <div key={i} className="rounded-xl border border-slate-100 bg-slate-50 p-3 text-xs dark:border-slate-800 dark:bg-slate-900">
                        {Object.entries(v).filter(([k, x]) => x !== null && !['id', 'recorded_at'].includes(k)).map(([k, x]) => `${k.replaceAll('_', ' ')}: ${x}`).join(' · ')}
                      </div>
                    ))}
                  </div>
                </Panel>

                <Panel className="p-5">
                  <div className="mb-4 flex items-center gap-2">
                    <FileText className="text-[#0f766e]" size={18} />
                    <div>
                      <h3 className="text-sm font-bold">Clinical notes &amp; diagnoses</h3>
                      <p className="text-xs text-slate-500">Clinical notes are encrypted at rest; attach ICD-10 diagnoses below.</p>
                    </div>
                  </div>
                  <select className="input mb-3" value={noteType} onChange={(e) => setNoteType(e.target.value)}>
                    <option value="progress">Progress note</option>
                    <option value="assessment">Assessment</option>
                    <option value="plan">Care plan</option>
                    <option value="discharge">Discharge</option>
                  </select>
                  <textarea className="input min-h-28" value={note} onChange={(e) => setNote(e.target.value)} placeholder="Document clinical findings, assessment and plan…" />
                  <button className="btn-primary mt-3" disabled={isClosed || saveNote.isPending || note.trim().length < 3} onClick={() => saveNote.mutate()}>Save note</button>

                  {canPrescribe && !isClosed && (
                    <div className="mt-5 border-t border-slate-100 pt-4 dark:border-slate-800">
                      <div className="mb-2 text-xs font-bold text-[#102b38] dark:text-slate-100">Attach ICD-10 diagnosis</div>
                      <div className="grid gap-2 sm:grid-cols-2">
                        <select className="input text-xs" value={diagnosisId} onChange={(e) => setDiagnosisId(e.target.value)}>
                          <option value="">Select diagnosis code</option>
                          {diagnosisCatalog.data?.map((d) => <option key={d.id} value={d.id}>{d.code} · {d.description}</option>)}
                        </select>
                        <input className="input text-xs" placeholder="Clinical notes (optional)" value={diagnosisNotes} onChange={(e) => setDiagnosisNotes(e.target.value)} />
                      </div>
                      <div className="mt-2 flex items-center justify-between">
                        <label className="flex items-center gap-2 text-xs text-slate-600 dark:text-slate-300">
                          <input type="checkbox" checked={diagnosisPrimary} onChange={(e) => setDiagnosisPrimary(e.target.checked)} /> Primary diagnosis
                        </label>
                        <button type="button" disabled={!diagnosisId || saveDiagnosis.isPending} onClick={() => saveDiagnosis.mutate()} className="btn-secondary">Add diagnosis</button>
                      </div>
                    </div>
                  )}

                  {!!selected.diagnoses?.length && (
                    <div className="mt-4 flex flex-wrap gap-1.5">
                      {selected.diagnoses.map((d) => (
                        <StatusBadge key={d.id} tone={d.is_primary ? 'teal' : 'slate'}>
                          {d.code} · {d.description}
                        </StatusBadge>
                      ))}
                    </div>
                  )}

                  <div className="mt-4 space-y-2">
                    {selected.notes.map((n, i) => (
                      <div key={i} className="rounded-xl border border-slate-100 p-3 dark:border-slate-800">
                        <div className="text-[10px] font-bold uppercase text-slate-400">{String(n.note_type)} · {String(n.created_at)}</div>
                        <p className="mt-1.5 whitespace-pre-wrap text-xs">{String(n.content)}</p>
                      </div>
                    ))}
                  </div>
                </Panel>

                {canPrescribe && !isClosed && (
                  <Panel className="p-5">
                    <div className="mb-4 flex items-center gap-2">
                      <Pill className="text-[#0f766e]" size={18} />
                      <div>
                        <h3 className="text-sm font-bold">Write prescription</h3>
                        <p className="text-xs text-slate-500">Submitted directly to the pharmacist dispensing queue.</p>
                      </div>
                    </div>
                    <div className="space-y-3">
                      <select className="input" value={medicationId} onChange={(e) => setMedicationId(e.target.value)}>
                        <option value="">Select medicine</option>
                        {medicines.data?.map((m) => <option key={m.medication_id} value={m.medication_id}>{m.name}</option>)}
                      </select>
                      <div className="grid grid-cols-2 gap-3">
                        <input className="input" value={dose} onChange={(e) => setDose(e.target.value)} placeholder="Dose (e.g. 1 tablet)" />
                        <input className="input" value={frequency} onChange={(e) => setFrequency(e.target.value)} placeholder="Frequency (e.g. BID)" />
                        <input className="input" type="number" min="1" value={duration} onChange={(e) => setDuration(e.target.value)} placeholder="Duration (days)" />
                        <input className="input" type="number" min="0.1" step="0.1" value={quantity} onChange={(e) => setQuantity(e.target.value)} placeholder="Quantity" />
                      </div>
                      <input className="input" value={instructions} onChange={(e) => setInstructions(e.target.value)} placeholder="Patient instructions" />
                      <button className="btn-primary" disabled={!medicationId || !dose.trim() || !frequency.trim() || !(Number(quantity) > 0) || savePrescription.isPending} onClick={() => savePrescription.mutate()}>
                        Create prescription
                      </button>
                    </div>
                    <div className="mt-4 space-y-2">
                      {selected.prescriptions.map((p, i) => (
                        <div key={i} className="flex items-center justify-between rounded-xl bg-slate-50 p-3 text-xs dark:bg-slate-900">
                          <span className="font-semibold">Prescription #{String(p.id)}</span>
                          <StatusBadge status={String(p.status)} />
                        </div>
                      ))}
                    </div>
                  </Panel>
                )}

                <Panel className="p-5">
                  <div className="mb-4 flex items-center gap-2">
                    <FlaskConical className="text-[#0f766e]" size={18} />
                    <div>
                      <h3 className="text-sm font-bold">Laboratory orders</h3>
                      <p className="text-xs text-slate-500">Select requested tests for this encounter.</p>
                    </div>
                  </div>
                  <div className="max-h-52 space-y-2 overflow-y-auto">
                    {tests.data?.map((test) => (
                      <label key={test.id} className="flex items-center justify-between gap-3 rounded-xl border border-slate-100 p-3 text-xs hover:bg-slate-50 dark:border-slate-800 dark:hover:bg-slate-900">
                        <span><b>{test.name}</b><span className="ml-2 font-mono text-slate-400">{test.code}</span></span>
                        <input type="checkbox" checked={testIds.includes(test.id)} onChange={(e) => setTestIds((ids) => e.target.checked ? [...ids, test.id] : ids.filter((id) => id !== test.id))} />
                      </label>
                    ))}
                  </div>
                  <button className="btn-primary mt-3" disabled={isClosed || !testIds.length || saveLabOrder.isPending} onClick={() => saveLabOrder.mutate()}>Order selected tests</button>
                  <div className="mt-4 space-y-2">
                    {selected.lab_orders.map((lab, i) => (
                      <div key={i} className="flex items-center justify-between rounded-xl bg-slate-50 p-3 text-xs dark:bg-slate-900">
                        <span className="font-semibold">Lab order #{String(lab.id)} · {String(lab.priority)}</span>
                        <StatusBadge status={String(lab.status)} />
                      </div>
                    ))}
                  </div>
                </Panel>
              </div>

              {canComplete && !isClosed && (
                <Panel className="p-5">
                  <div className="mb-3 flex items-center gap-2">
                    <CheckCircle2 size={18} className="text-emerald-600" />
                    <div>
                      <h3 className="text-sm font-bold">Complete visit &amp; discharge</h3>
                      <p className="text-xs text-slate-500">Completing closes the encounter and publishes the discharge summary to the patient record.</p>
                    </div>
                  </div>
                  <label className="block text-xs font-semibold">Clinical summary / assessment
                    <textarea className="input mt-1 min-h-24" value={visitSummary} onChange={(e) => setVisitSummary(e.target.value)} placeholder="Summarize findings, assessment and treatment plan…" />
                  </label>
                  <label className="mt-3 block text-xs font-semibold">Follow-up instructions
                    <textarea className="input mt-1 min-h-20" value={followUp} onChange={(e) => setFollowUp(e.target.value)} placeholder="Medicines, review date, warning signs and follow-up plan…" />
                  </label>
                  <button className="btn-primary mt-3" disabled={completeVisit.isPending || visitSummary.trim().length < 3} onClick={() => completeVisit.mutate()}>
                    {completeVisit.isPending ? 'Completing…' : 'Complete visit & save discharge summary'}
                  </button>
                </Panel>
              )}

              {isClosed && (
                <Panel className="flex flex-wrap items-center justify-between gap-3 p-5">
                  <div>
                    <StatusBadge tone="green">Encounter completed</StatusBadge>
                    <p className="mt-2 text-xs text-slate-500">The visit is closed. Its discharge summary is visible in the patient record.</p>
                  </div>
                  <button
                    className="btn-secondary"
                    onClick={() => printVisitSummary(selected.encounter.patient_name, selected.encounter.id, selected.encounter.clinical_summary || '', selected.encounter.follow_up_instructions || '', selected.notes)}
                  >
                    <Printer size={14} /> Print visit summary
                  </button>
                </Panel>
              )}
            </div>
          )}
        </>
      )}
    </div>
  )
}

function printVisitSummary(patientName: string, encounterId: number, summary: string, followUp: string, notes: Record<string, unknown>[]) {
  const notesHtml = notes.map((n) => `<tr><td>${escHtml(n.note_type)}</td><td>${escHtml(n.content)}</td></tr>`).join('')
  openPrintDocument({
    title: `Visit Summary · Encounter #${encounterId}`,
    subtitle: 'ClinicOS AI · Clinical Discharge Summary',
    bodyHtml: `
      <div class="grid">
        <div class="kv"><span>Patient</span><b>${escHtml(patientName)}</b></div>
        <div class="kv"><span>Encounter ID</span><b>#${encounterId}</b></div>
      </div>
      <h2>Clinical summary</h2>
      <p>${escHtml(summary || '—')}</p>
      <h2>Follow-up instructions</h2>
      <p>${escHtml(followUp || '—')}</p>
      ${notesHtml ? `<h2>Clinical notes</h2><table><thead><tr><th>Type</th><th>Content</th></tr></thead><tbody>${notesHtml}</tbody></table>` : ''}
    `,
  })
}
