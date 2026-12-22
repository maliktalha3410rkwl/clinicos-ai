import { useQuery } from '@tanstack/react-query'
import { Activity, CalendarDays, CreditCard, FileText, FlaskConical, HeartPulse, Pill, Printer, ShieldCheck, Syringe } from 'lucide-react'
import { Link } from 'react-router-dom'
import { get } from '../lib/api'
import { Badge, EmptyState, ErrorState, Loading, PageTitle, Panel } from '../components/Primitives'
import { openPrintDocument, escHtml } from '../components/ui/PrintLayout'
import { StatusBadge } from '../components/ui/StatusBadge'

type PatientRecords = {
  patient: { id: number; mrn: string; name: string; date_of_birth?: string | null; sex?: string | null; blood_type?: string | null }
  allergies: { name: string; severity: string; reaction?: string | null }[]
  medical_history: { category: string; description: string; recorded_on: string; is_current: boolean }[]
  vaccinations: { vaccine: string; dose_number: number; administered_on: string; next_due_on?: string | null }[]
  encounters: { id: number; date: string; status: string; doctor_name: string; chief_complaint?: string | null; summary?: string | null; follow_up_instructions?: string | null; diagnoses: { code: string; description: string; is_primary: boolean }[]; signed_notes: { type: string; content: string; created_at: string }[] }[]
  vitals: { encounter_id: number; recorded_at: string; temperature_c?: number | null; heart_rate_bpm?: number | null; systolic_bp?: number | null; diastolic_bp?: number | null; spo2_pct?: number | null }[]
  prescriptions: { id: number; issued_at: string; status: string; medicines: { medicine: string; strength?: string | null; dose: string; frequency: string; duration_days?: number | null; quantity: number; instructions?: string | null }[] }[]
  verified_lab_results: { test: string; result_value?: string | null; numeric_value?: number | null; unit?: string | null; reference_range?: string | null; flag: string; resulted_at?: string | null }[]
}

function printPersonalSummary(data: PatientRecords) {
  const labRows = data.verified_lab_results
    .map((x) => `<tr><td>${escHtml(x.test)}</td><td>${escHtml(x.result_value ?? x.numeric_value ?? '—')} ${escHtml(x.unit || '')}</td><td>${escHtml(x.reference_range || '—')}</td><td>${escHtml(x.flag)}</td></tr>`)
    .join('')
  const rxRows = data.prescriptions
    .map((p) => p.medicines.map((m) => `<tr><td>${escHtml(m.medicine)} ${escHtml(m.strength || '')}</td><td>${escHtml(m.dose)}</td><td>${escHtml(m.frequency)}</td><td>${escHtml(p.status)}</td></tr>`).join(''))
    .join('')

  openPrintDocument({
    title: `Health Record · ${data.patient.mrn}`,
    subtitle: 'Patient Personal Health Summary',
    bodyHtml: `
      <div class="grid">
        <div class="kv"><span>Patient</span><b>${escHtml(data.patient.name)}</b></div>
        <div class="kv"><span>MRN</span><b>${escHtml(data.patient.mrn)}</b></div>
        <div class="kv"><span>Date of Birth</span><b>${escHtml(data.patient.date_of_birth || '—')}</b></div>
        <div class="kv"><span>Blood Group</span><b>${escHtml(data.patient.blood_type || '—')}</b></div>
      </div>
      <h2>Prescriptions</h2>
      ${rxRows ? `<table><thead><tr><th>Medicine</th><th>Dose</th><th>Frequency</th><th>Status</th></tr></thead><tbody>${rxRows}</tbody></table>` : '<p>No prescriptions recorded.</p>'}
      <h2>Verified Laboratory Results</h2>
      ${labRows ? `<table><thead><tr><th>Test</th><th>Result</th><th>Reference</th><th>Flag</th></tr></thead><tbody>${labRows}</tbody></table>` : '<p>No verified lab results yet.</p>'}
    `,
  })
}

export default function PatientPortal() {
  const records = useQuery({ queryKey: ['patient-own-records'], queryFn: () => get<PatientRecords>('/portal/patient-records') })
  if (records.isLoading) return <Loading />
  if (records.error) return <ErrorState message={(records.error as Error).message} retry={() => void records.refetch()} />
  if (!records.data) return <EmptyState title="Patient record unavailable" body="Ask reception to link your patient account to a clinic record." />

  const data = records.data
  return (
    <div className="space-y-5">
      <PageTitle
        eyebrow="Private patient portal"
        title="My health record"
        description="Your own appointments, verified clinical summaries, prescriptions, laboratory reports, and vital signs."
        action={
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn-secondary" onClick={() => printPersonalSummary(data)}>
              <Printer size={14} /> Print summary
            </button>
            <Link className="btn-secondary" to="/appointments"><CalendarDays size={14} /> My appointments</Link>
            <Link className="btn-primary" to="/billing"><CreditCard size={14} /> My bills &amp; payments</Link>
          </div>
        }
      />

      <Panel className="p-5">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <p className="text-[11px] font-bold uppercase tracking-wider text-teal-700 dark:text-teal-400">Patient profile</p>
            <h2 className="mt-0.5 text-lg font-bold text-slate-900 dark:text-white">{data.patient.name}</h2>
            <p className="mt-0.5 font-mono text-xs text-slate-500">MRN {data.patient.mrn}{data.patient.date_of_birth ? ` · DOB ${data.patient.date_of_birth}` : ''}</p>
          </div>
          <div className="flex flex-wrap gap-2">
            {data.patient.sex && <Badge tone="slate">{data.patient.sex}</Badge>}
            {data.patient.blood_type && <Badge tone="rose">Blood group {data.patient.blood_type}</Badge>}
          </div>
        </div>
      </Panel>

      <div className="grid gap-5 xl:grid-cols-2">
        <Panel className="overflow-hidden">
          <Section icon={ShieldCheck} title="Allergies" count={data.allergies.length} />
          {data.allergies.length ? (
            <div className="divide-y divide-slate-100 dark:divide-slate-800">
              {data.allergies.map((x, i) => (
                <div key={i} className="flex items-center justify-between gap-3 px-5 py-3.5">
                  <div>
                    <b className="text-xs font-bold">{x.name}</b>
                    <p className="text-[11px] text-slate-400">{x.reaction || 'Reaction not recorded'}</p>
                  </div>
                  <StatusBadge status={x.severity} />
                </div>
              ))}
            </div>
          ) : <EmptyState title="No allergies recorded" body="Ask your clinician to update this section if needed." />}
        </Panel>

        <Panel className="overflow-hidden">
          <Section icon={HeartPulse} title="Medical history" count={data.medical_history.length} />
          {data.medical_history.length ? (
            <div className="divide-y divide-slate-100 dark:divide-slate-800">
              {data.medical_history.map((x, i) => (
                <div key={i} className="px-5 py-3.5">
                  <div className="flex justify-between gap-2">
                    <b className="text-xs font-bold">{x.category}</b>
                    {x.is_current && <StatusBadge status="active" tone="amber">Current</StatusBadge>}
                  </div>
                  <p className="mt-1 text-xs text-slate-600 dark:text-slate-300">{x.description}</p>
                  <p className="mt-1 text-[11px] text-slate-400">Recorded {x.recorded_on}</p>
                </div>
              ))}
            </div>
          ) : <EmptyState title="No medical history recorded" body="Your health history will appear here when documented." />}
        </Panel>

        <Panel className="overflow-hidden">
          <Section icon={Pill} title="My prescriptions" count={data.prescriptions.length} />
          {data.prescriptions.length ? (
            <div className="divide-y divide-slate-100 dark:divide-slate-800">
              {data.prescriptions.map((p) => (
                <div key={p.id} className="px-5 py-4">
                  <div className="flex items-center justify-between gap-2">
                    <b className="text-xs font-bold">Prescription #{p.id}</b>
                    <StatusBadge status={p.status} />
                  </div>
                  <p className="mt-0.5 text-[11px] text-slate-400">Issued {new Date(p.issued_at).toLocaleDateString()}</p>
                  <div className="mt-2.5 space-y-2">
                    {p.medicines.map((m, i) => (
                      <div key={i} className="rounded-lg border border-slate-200 bg-slate-50/70 p-3 text-xs dark:border-slate-800 dark:bg-slate-900">
                        <b>{m.medicine} {m.strength || ''}</b>
                        <p className="mt-0.5">{m.dose} · {m.frequency}{m.duration_days ? ` · ${m.duration_days} days` : ''}</p>
                        {m.instructions && <p className="mt-1 text-slate-500">{m.instructions}</p>}
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          ) : <EmptyState title="No prescriptions yet" body="Prescriptions issued by your doctor will appear here." />}
        </Panel>

        <Panel className="overflow-hidden">
          <Section icon={FlaskConical} title="Verified lab results" count={data.verified_lab_results.length} />
          {data.verified_lab_results.length ? (
            <div className="divide-y divide-slate-100 dark:divide-slate-800">
              {data.verified_lab_results.map((x, i) => (
                <div key={i} className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5">
                  <div>
                    <b className="text-xs font-bold">{x.test}</b>
                    <p className="mt-0.5 text-xs text-slate-600 dark:text-slate-300 tabular-nums">
                      {x.result_value ?? x.numeric_value ?? '—'} {x.unit || ''} · Reference {x.reference_range || 'not supplied'}
                    </p>
                    <p className="mt-0.5 text-[11px] text-slate-400">{x.resulted_at ? new Date(x.resulted_at).toLocaleString() : ''}</p>
                  </div>
                  <StatusBadge status={x.flag} />
                </div>
              ))}
            </div>
          ) : <EmptyState title="No verified results yet" body="Only verified laboratory results are visible in your portal." />}
        </Panel>

        <Panel className="overflow-hidden">
          <Section icon={Syringe} title="Vaccinations" count={data.vaccinations.length} />
          {data.vaccinations.length ? (
            <div className="divide-y divide-slate-100 dark:divide-slate-800">
              {data.vaccinations.map((x, i) => (
                <div key={i} className="px-5 py-3.5">
                  <b className="text-xs font-bold">{x.vaccine} · Dose {x.dose_number}</b>
                  <p className="mt-0.5 text-xs text-slate-500">Administered {x.administered_on}{x.next_due_on ? ` · Next due ${x.next_due_on}` : ''}</p>
                </div>
              ))}
            </div>
          ) : <EmptyState title="No vaccinations recorded" body="Your vaccination record will appear here when entered by clinic staff." />}
        </Panel>

        <Panel className="overflow-hidden">
          <Section icon={FileText} title="Visit history" count={data.encounters.length} />
          {data.encounters.length ? (
            <div className="divide-y divide-slate-100 dark:divide-slate-800">
              {data.encounters.map((e) => (
                <div key={e.id} className="px-5 py-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <b className="text-xs font-bold">{e.chief_complaint || `Visit #${e.id}`}</b>
                    <StatusBadge status={e.status} />
                  </div>
                  <p className="mt-0.5 text-[11px] text-slate-500">{new Date(e.date).toLocaleString()} · {e.doctor_name}</p>
                  {e.summary && <p className="mt-2 text-xs leading-5">{e.summary}</p>}
                  {e.follow_up_instructions && (
                    <div className="mt-2 rounded-lg border border-teal-200 bg-teal-50/60 p-3 text-xs text-teal-900 dark:border-teal-900/40 dark:bg-teal-950/20 dark:text-teal-100">
                      <b>Follow-up instructions</b>
                      <p className="mt-1 whitespace-pre-wrap">{e.follow_up_instructions}</p>
                    </div>
                  )}
                  {e.diagnoses.length > 0 && (
                    <div className="mt-2 flex flex-wrap gap-1">
                      {e.diagnoses.map((d) => <Badge key={d.code} tone="slate">{d.code} · {d.description}</Badge>)}
                    </div>
                  )}
                  {e.signed_notes.map((n, i) => (
                    <p key={i} className="mt-2 whitespace-pre-wrap rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs dark:border-slate-800 dark:bg-slate-900">{n.content}</p>
                  ))}
                </div>
              ))}
            </div>
          ) : <EmptyState title="No completed visits yet" body="Your visit history will appear here after a consultation." />}
        </Panel>
      </div>

      <Panel className="overflow-hidden">
        <Section icon={Activity} title="Recorded vital signs" count={data.vitals.length} />
        {data.vitals.length ? (
          <div className="table-wrap">
            <table>
              <thead><tr><th>Recorded</th><th>Temperature</th><th>Heart rate</th><th>Blood pressure</th><th>SpO₂</th></tr></thead>
              <tbody>
                {data.vitals.map((v, i) => (
                  <tr key={i}>
                    <td className="tabular-nums">{new Date(v.recorded_at).toLocaleString()}</td>
                    <td className="tabular-nums">{v.temperature_c ?? '—'} °C</td>
                    <td className="tabular-nums">{v.heart_rate_bpm ?? '—'} bpm</td>
                    <td className="tabular-nums">{v.systolic_bp ?? '—'} / {v.diastolic_bp ?? '—'}</td>
                    <td className="tabular-nums">{v.spo2_pct ?? '—'}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <EmptyState title="No vital signs recorded" body="Vital signs recorded during your visits will appear here." />}
      </Panel>

      <p className="text-[11px] leading-5 text-slate-400">
        Your portal shows records linked to your authenticated patient account. For urgent symptoms or medical emergencies, contact your care team directly.
      </p>
    </div>
  )
}

function Section({ icon: Icon, title, count }: { icon: typeof Activity; title: string; count: number }) {
  return (
    <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3.5 dark:border-slate-800">
      <div className="flex items-center gap-2">
        <Icon size={16} className="text-teal-600" />
        <h3 className="text-sm font-bold">{title}</h3>
      </div>
      <Badge tone="slate">{count}</Badge>
    </div>
  )
}
