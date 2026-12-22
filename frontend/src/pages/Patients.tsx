import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, CalendarDays, HeartPulse, Pencil, PhoneCall, Plus, Save, Shield, UserRound, X } from 'lucide-react'
import { z } from 'zod'
import { zodResolver } from '@hookform/resolvers/zod'
import { useForm } from 'react-hook-form'
import { get, patch, post } from '../lib/api'
import { useAuth } from '../lib/auth'
import { ErrorState, Loading, PageTitle, Panel } from '../components/Primitives'
import { DataTable, type DataColumn } from '../components/ui/DataTable'
import { DetailDrawer } from '../components/ui/DetailDrawer'
import { FilterBar } from '../components/ui/FilterBar'
import { FormField } from '../components/ui/FormField'
import { StatusBadge } from '../components/ui/StatusBadge'
import { useToast } from '../components/ui/Toast'

type Patient = {
  id: number
  mrn: string
  first_name: string
  last_name: string
  date_of_birth?: string | null
  sex?: string | null
  phone?: string | null
  email?: string | null
  blood_type?: string | null
  is_active: boolean
}

type PatientProfile = {
  patient: Patient
  emergency_contacts: { id: number; name: string; relationship_label: string; phone: string; email?: string | null; is_primary: boolean }[]
  allergies: { id: number; name: string; category?: string | null; severity: string; reaction?: string | null }[]
  medical_history: { id: number; category: string; description: string; recorded_on: string; is_current: boolean }[]
  insurance_policies: { id: number; insurer_name: string; policy_number: string; group_number?: string | null; coverage_percent?: number | null; valid_to?: string | null; is_primary: boolean }[]
  recent_appointments: { id: number; starts_at: string; status: string; reason?: string | null }[]
}

const optionalDate = z.string().optional().refine((value) => {
  if (!value?.trim()) return true
  const parsed = new Date(`${value}T00:00:00`)
  return Number.isFinite(parsed.getTime()) && parsed <= new Date()
}, 'Date of birth cannot be in the future')

const optionalBlood = z.enum(['', 'A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-']).optional()

const patientSchema = z.object({
  mrn: z.string().trim().min(3, 'Enter at least 3 characters for MRN').max(24),
  first_name: z.string().trim().min(1, 'First name is required').max(80),
  last_name: z.string().trim().min(1, 'Last name is required').max(80),
  date_of_birth: optionalDate,
  sex: z.enum(['female', 'male', 'other']),
  phone: z.string().trim().max(24).optional(),
  email: z.string().trim().email('Enter a valid email address').or(z.literal('')).optional(),
  blood_type: optionalBlood,
})

const editSchema = patientSchema.omit({ mrn: true })
type PatientForm = z.infer<typeof patientSchema>
type PatientEdit = z.infer<typeof editSchema>

function nullable(value?: string) {
  const trimmed = value?.trim()
  return trimmed ? trimmed : null
}

export default function Patients() {
  const { user } = useAuth()
  const roles = user?.roles || []
  const canCreate = !!user?.is_superuser || roles.some((role) => ['Admin', 'Super Admin', 'Doctor', 'Nurse', 'Receptionist'].includes(role))
  const canEdit = canCreate && !roles.includes('Patient')
  const queryClient = useQueryClient()
  const toast = useToast()

  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState<'all' | 'active' | 'inactive'>('all')
  const [open, setOpen] = useState(false)
  const [selected, setSelected] = useState<Patient | null>(null)
  const [editing, setEditing] = useState(false)
  const [drawerTab, setDrawerTab] = useState<'overview' | 'contacts' | 'history'>('overview')

  const [contactDraft, setContactDraft] = useState({ name: '', relationship_label: '', phone: '', email: '', is_primary: false })
  const [historyDraft, setHistoryDraft] = useState({ category: 'Chronic condition', description: '', is_current: true })

  const query = useQuery({
    queryKey: ['patients', search],
    queryFn: () => get<Patient[]>(`/patients?limit=200${search ? `&search=${encodeURIComponent(search)}` : ''}`),
  })

  const profile = useQuery({
    queryKey: ['patient-profile', selected?.id],
    queryFn: () => get<PatientProfile>(`/patients/${selected?.id}/profile`),
    enabled: !!selected?.id,
  })

  const form = useForm<PatientForm>({
    resolver: zodResolver(patientSchema),
    defaultValues: { mrn: '', first_name: '', last_name: '', date_of_birth: '', sex: 'female', phone: '', email: '', blood_type: '' },
  })
  const editForm = useForm<PatientEdit>({
    resolver: zodResolver(editSchema),
    defaultValues: { first_name: '', last_name: '', date_of_birth: '', sex: 'female', phone: '', email: '', blood_type: '' },
  })

  const createMutation = useMutation({
    mutationFn: (values: PatientForm) => post<Patient>('/patients', {
      ...values,
      date_of_birth: nullable(values.date_of_birth),
      phone: nullable(values.phone),
      email: nullable(values.email),
      blood_type: nullable(values.blood_type),
    }),
    onSuccess: (created) => {
      void queryClient.invalidateQueries({ queryKey: ['patients'] })
      setOpen(false)
      form.reset()
      setSelected(created)
      setDrawerTab('overview')
      toast.push(`Registered ${created.first_name} ${created.last_name} (${created.mrn}).`, 'success')
    },
    onError: (err) => toast.push(err.message, 'error'),
  })

  const updateMutation = useMutation({
    mutationFn: (values: PatientEdit) => {
      if (!selected) throw new Error('Select a patient before saving changes.')
      return patch<Patient>(`/patients/${selected.id}`, {
        ...values,
        date_of_birth: nullable(values.date_of_birth),
        phone: nullable(values.phone),
        email: nullable(values.email),
        blood_type: nullable(values.blood_type),
      })
    },
    onSuccess: (updated) => {
      void queryClient.invalidateQueries({ queryKey: ['patients'] })
      void queryClient.invalidateQueries({ queryKey: ['patient-profile', updated.id] })
      setSelected(updated)
      setEditing(false)
      toast.push('Patient demographics updated.', 'success')
    },
    onError: (err) => toast.push(err.message, 'error'),
  })

  const addContact = useMutation({
    mutationFn: () => post(`/patients/${selected?.id}/emergency-contacts`, {
      name: contactDraft.name,
      relationship_label: contactDraft.relationship_label,
      phone: contactDraft.phone,
      email: nullable(contactDraft.email),
      is_primary: contactDraft.is_primary,
    }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['patient-profile', selected?.id] })
      setContactDraft({ name: '', relationship_label: '', phone: '', email: '', is_primary: false })
      toast.push('Emergency contact added.', 'success')
    },
    onError: (err) => toast.push(err.message, 'error'),
  })

  const addHistory = useMutation({
    mutationFn: () => post(`/patients/${selected?.id}/medical-history`, historyDraft),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['patient-profile', selected?.id] })
      setHistoryDraft({ category: 'Chronic condition', description: '', is_current: true })
      toast.push('Medical history entry recorded.', 'success')
    },
    onError: (err) => toast.push(err.message, 'error'),
  })

  const filteredRows = useMemo(() => {
    const all = query.data || []
    if (statusFilter === 'active') return all.filter((p) => p.is_active)
    if (statusFilter === 'inactive') return all.filter((p) => !p.is_active)
    return all
  }, [query.data, statusFilter])

  function openEdit(patient: Patient) {
    setSelected(patient)
    const allowedBlood = new Set(['A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-'])
    editForm.reset({
      first_name: patient.first_name,
      last_name: patient.last_name,
      date_of_birth: patient.date_of_birth || '',
      sex: (patient.sex === 'male' || patient.sex === 'other' ? patient.sex : 'female'),
      phone: patient.phone || '',
      email: patient.email || '',
      blood_type: (patient.blood_type && allowedBlood.has(patient.blood_type) ? patient.blood_type : '') as PatientEdit['blood_type'],
    })
    setEditing(true)
    setDrawerTab('overview')
  }

  const columns: DataColumn<Patient>[] = [
    {
      key: 'patient',
      header: 'Patient',
      render: (patient) => (
        <div className="flex items-center gap-3">
          <div className="grid h-9 w-9 shrink-0 place-items-center rounded-xl border border-teal-200 bg-teal-50 text-[#0f766e] dark:border-teal-900/50 dark:bg-teal-950/50 dark:text-teal-300">
            <UserRound size={16} />
          </div>
          <div className="min-w-0">
            <div className="truncate font-bold text-[#102b38] dark:text-slate-100">{patient.first_name} {patient.last_name}</div>
            <div className="text-[11px] text-slate-500 dark:text-slate-400">ID #{patient.id} {patient.date_of_birth ? `· DOB ${patient.date_of_birth}` : ''}</div>
          </div>
        </div>
      ),
    },
    {
      key: 'mrn',
      header: 'MRN',
      render: (patient) => <span className="font-mono text-xs font-semibold text-slate-700 dark:text-slate-300">{patient.mrn}</span>,
    },
    {
      key: 'contact',
      header: 'Contact',
      render: (patient) => (
        <div>
          <div className="text-xs font-medium">{patient.phone || '—'}</div>
          <div className="text-[11px] text-slate-500 dark:text-slate-400">{patient.email || '—'}</div>
        </div>
      ),
    },
    {
      key: 'blood',
      header: 'Blood group',
      render: (patient) => <span className="text-xs font-semibold">{patient.blood_type || '—'}</span>,
    },
    {
      key: 'status',
      header: 'Status',
      render: (patient) => <StatusBadge tone={patient.is_active ? 'green' : 'slate'}>{patient.is_active ? 'Active' : 'Inactive'}</StatusBadge>,
    },
    {
      key: 'record',
      header: 'Record',
      align: 'right',
      render: (patient) => (
        <button
          type="button"
          className="text-xs font-semibold text-[#0f766e] hover:underline dark:text-teal-400"
          onClick={(event) => {
            event.stopPropagation()
            setSelected(patient)
            setEditing(false)
            setDrawerTab('overview')
          }}
        >
          View record
        </button>
      ),
    },
  ]

  return (
    <div className="space-y-5">
      <PageTitle
        eyebrow="Patient directory"
        title="Patients"
        description="Search clinic patients, inspect demographics, contacts, allergies and medical history, or register a walk-in patient."
        action={canCreate ? <button onClick={() => setOpen(true)} className="btn-primary"><Plus size={16} /> Add patient</button> : undefined}
      />

      <FilterBar
        search={search}
        onSearchChange={setSearch}
        searchPlaceholder="Search by patient name or MRN…"
        right={<span className="text-xs font-medium text-slate-500 dark:text-slate-400">{filteredRows.length} patients</span>}
      >
        <select
          aria-label="Filter by patient status"
          className="input h-9 w-auto min-w-[140px] text-xs"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value as 'all' | 'active' | 'inactive')}
        >
          <option value="all">All statuses</option>
          <option value="active">Active only</option>
          <option value="inactive">Inactive only</option>
        </select>
      </FilterBar>

      <DataTable
        rows={filteredRows}
        columns={columns}
        rowKey={(p) => p.id}
        loading={query.isLoading}
        error={query.error ? (query.error as Error).message : null}
        onRetry={() => void query.refetch()}
        onRowClick={(patient) => {
          setSelected(patient)
          setEditing(false)
          setDrawerTab('overview')
        }}
        emptyTitle="No patient records"
        emptyBody="Try a different name or MRN, or register a new patient."
      />

      {open && canCreate && (
        <div className="fixed inset-0 z-50 grid place-items-center bg-slate-950/50 p-4 backdrop-blur-[1px]" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setOpen(false) }}>
          <div className="surface max-h-[90vh] w-full max-w-xl overflow-y-auto rounded-2xl p-6 shadow-2xl" role="dialog" aria-modal="true" aria-labelledby="create-patient-title">
            <div className="mb-5 flex items-center justify-between border-b border-slate-100 pb-4 dark:border-slate-800">
              <div>
                <h2 id="create-patient-title" className="text-lg font-bold text-[#102b38] dark:text-slate-100">Create patient</h2>
                <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">Sensitive phone and email fields are encrypted at rest.</p>
              </div>
              <button type="button" onClick={() => setOpen(false)} aria-label="Close create patient form" className="rounded-lg p-2 text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800"><X size={18} /></button>
            </div>
            <form className="grid gap-4 sm:grid-cols-2" onSubmit={form.handleSubmit((values) => createMutation.mutate(values))}>
              <FormField label="Medical record number" required error={form.formState.errors.mrn?.message}>
                <input className="input" placeholder="e.g. MRN-2026-010" {...form.register('mrn')} />
              </FormField>
              <FormField label="Date of birth" error={form.formState.errors.date_of_birth?.message}>
                <input type="date" max={new Date().toISOString().slice(0, 10)} className="input" {...form.register('date_of_birth')} />
              </FormField>
              <FormField label="First name" required error={form.formState.errors.first_name?.message}>
                <input className="input" {...form.register('first_name')} />
              </FormField>
              <FormField label="Last name" required error={form.formState.errors.last_name?.message}>
                <input className="input" {...form.register('last_name')} />
              </FormField>
              <FormField label="Phone" error={form.formState.errors.phone?.message}>
                <input className="input" placeholder="+92 300 0000000" {...form.register('phone')} />
              </FormField>
              <FormField label="Email" error={form.formState.errors.email?.message}>
                <input className="input" placeholder="patient@example.com" {...form.register('email')} />
              </FormField>
              <FormField label="Sex">
                <select className="input" {...form.register('sex')}>
                  <option value="female">Female</option>
                  <option value="male">Male</option>
                  <option value="other">Other</option>
                </select>
              </FormField>
              <FormField label="Blood type">
                <select className="input" {...form.register('blood_type')}>
                  <option value="">Not recorded</option>
                  {['A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-'].map((value) => <option key={value}>{value}</option>)}
                </select>
              </FormField>
              {createMutation.error && <div role="alert" className="sm:col-span-2 text-xs font-medium text-rose-600">{createMutation.error.message}</div>}
              <div className="mt-2 flex justify-end gap-2 border-t border-slate-100 pt-4 dark:border-slate-800 sm:col-span-2">
                <button type="button" onClick={() => setOpen(false)} className="btn-secondary">Cancel</button>
                <button disabled={createMutation.isPending} className="btn-primary">{createMutation.isPending ? 'Saving…' : 'Save patient'}</button>
              </div>
            </form>
          </div>
        </div>
      )}

      <DetailDrawer
        open={!!selected}
        onClose={() => { setSelected(null); setEditing(false) }}
        eyebrow={selected ? `MRN · ${selected.mrn}` : undefined}
        title={selected ? `${selected.first_name} ${selected.last_name}` : ''}
        subtitle={selected ? `Patient ID #${selected.id} · ${selected.is_active ? 'Active profile' : 'Inactive'}` : undefined}
        maxWidth="max-w-2xl"
        footer={
          selected && !editing && canEdit ? (
            <button type="button" onClick={() => openEdit(selected)} className="btn-primary">
              <Pencil size={14} /> Edit demographics
            </button>
          ) : undefined
        }
      >
        {selected && !editing && (
          <div className="space-y-5">
            <div className="flex flex-wrap gap-1 rounded-xl border border-slate-200 bg-slate-50 p-1 dark:border-slate-800 dark:bg-slate-900">
              {([
                ['overview', 'Demographics & alerts'],
                ['contacts', 'Contacts & insurance'],
                ['history', 'Medical history'],
              ] as const).map(([id, label]) => (
                <button
                  key={id}
                  type="button"
                  onClick={() => setDrawerTab(id)}
                  className={`flex-1 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                    drawerTab === id
                      ? 'bg-white text-[#102b38] shadow-sm dark:bg-slate-800 dark:text-slate-100'
                      : 'text-slate-500 hover:text-slate-800 dark:text-slate-400'
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>

            {drawerTab === 'overview' && (
              <div className="space-y-5">
                <div className="grid gap-3 sm:grid-cols-2">
                  {[
                    ['Date of birth', selected.date_of_birth || 'Not recorded'],
                    ['Sex', selected.sex || 'Not recorded'],
                    ['Phone', selected.phone || 'Not recorded'],
                    ['Email', selected.email || 'Not recorded'],
                    ['Blood type', selected.blood_type || 'Not recorded'],
                    ['Status', selected.is_active ? 'Active' : 'Inactive'],
                  ].map(([label, value]) => (
                    <div key={String(label)} className="rounded-xl border border-slate-200/80 bg-slate-50/70 px-3.5 py-2.5 dark:border-slate-800 dark:bg-slate-900/50">
                      <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400">{label}</div>
                      <div className="mt-1 text-xs font-semibold text-[#102b38] dark:text-slate-100">{value}</div>
                    </div>
                  ))}
                </div>

                <Panel className="p-4">
                  <div className="mb-3 flex items-center gap-2 text-xs font-bold text-[#102b38] dark:text-slate-100">
                    <AlertTriangle size={15} className="text-amber-600" /> Recorded allergies
                  </div>
                  {profile.isLoading ? <Loading /> : profile.data?.allergies.length ? (
                    <div className="space-y-2">
                      {profile.data.allergies.map((a) => (
                        <div key={a.id} className="flex items-center justify-between gap-2 rounded-xl border border-amber-200/70 bg-amber-50/60 px-3 py-2 text-xs dark:border-amber-900/40 dark:bg-amber-950/25">
                          <div>
                            <div className="font-bold">{a.name}</div>
                            {a.reaction && <div className="text-[11px] text-slate-600 dark:text-slate-300">Reaction: {a.reaction}</div>}
                          </div>
                          <StatusBadge tone={a.severity === 'severe' || a.severity === 'high' ? 'rose' : 'amber'}>{a.severity}</StatusBadge>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <p className="text-xs text-slate-500">No allergies documented for this patient.</p>
                  )}
                </Panel>

                <Panel className="p-4">
                  <div className="mb-3 flex items-center gap-2 text-xs font-bold text-[#102b38] dark:text-slate-100">
                    <CalendarDays size={15} className="text-[#0f766e]" /> Recent appointments
                  </div>
                  {profile.isLoading ? <Loading /> : profile.data?.recent_appointments.length ? (
                    <div className="divide-y divide-slate-100 dark:divide-slate-800">
                      {profile.data.recent_appointments.map((appt) => (
                        <div key={appt.id} className="flex items-center justify-between gap-3 py-2 text-xs">
                          <div>
                            <div className="font-semibold">{new Date(appt.starts_at).toLocaleString()}</div>
                            <div className="text-[11px] text-slate-500">{appt.reason || 'Consultation'}</div>
                          </div>
                          <StatusBadge status={appt.status} />
                        </div>
                      ))}
                    </div>
                  ) : (
                    <p className="text-xs text-slate-500">No appointments recorded yet.</p>
                  )}
                </Panel>
              </div>
            )}

            {drawerTab === 'contacts' && (
              <div className="space-y-5">
                {profile.isLoading ? <Loading /> : profile.error ? <ErrorState message={(profile.error as Error).message} retry={() => void profile.refetch()} /> : (
                  <>
                    <Panel className="p-4">
                      <div className="mb-3 flex items-center gap-2 text-xs font-bold text-[#102b38] dark:text-slate-100">
                        <PhoneCall size={15} className="text-[#0f766e]" /> Emergency contacts
                      </div>
                      {profile.data?.emergency_contacts.length ? (
                        <div className="space-y-2">
                          {profile.data.emergency_contacts.map((c) => (
                            <div key={c.id} className="flex items-center justify-between gap-3 rounded-xl border border-slate-200 p-3 text-xs dark:border-slate-800">
                              <div>
                                <div className="font-bold">{c.name} <span className="font-normal text-slate-500">({c.relationship_label})</span></div>
                                <div className="mt-0.5 text-slate-600 dark:text-slate-400">{c.phone} {c.email ? `· ${c.email}` : ''}</div>
                              </div>
                              {c.is_primary && <StatusBadge tone="teal">Primary</StatusBadge>}
                            </div>
                          ))}
                        </div>
                      ) : <p className="text-xs text-slate-500">No emergency contacts recorded.</p>}

                      {canEdit && (
                        <div className="mt-4 border-t border-slate-100 pt-4 dark:border-slate-800">
                          <div className="mb-2 text-[11px] font-bold uppercase tracking-wider text-slate-500">Add emergency contact</div>
                          <div className="grid gap-2.5 sm:grid-cols-2">
                            <input className="input h-9 text-xs" placeholder="Full name" value={contactDraft.name} onChange={(e) => setContactDraft((v) => ({ ...v, name: e.target.value }))} />
                            <input className="input h-9 text-xs" placeholder="Relationship (e.g. Spouse)" value={contactDraft.relationship_label} onChange={(e) => setContactDraft((v) => ({ ...v, relationship_label: e.target.value }))} />
                            <input className="input h-9 text-xs" placeholder="Phone number" value={contactDraft.phone} onChange={(e) => setContactDraft((v) => ({ ...v, phone: e.target.value }))} />
                            <input className="input h-9 text-xs" placeholder="Email (optional)" value={contactDraft.email} onChange={(e) => setContactDraft((v) => ({ ...v, email: e.target.value }))} />
                          </div>
                          <div className="mt-2.5 flex items-center justify-between">
                            <label className="flex items-center gap-2 text-xs text-slate-600 dark:text-slate-300">
                              <input type="checkbox" checked={contactDraft.is_primary} onChange={(e) => setContactDraft((v) => ({ ...v, is_primary: e.target.checked }))} /> Primary contact
                            </label>
                            <button
                              type="button"
                              disabled={addContact.isPending || contactDraft.name.trim().length < 2 || contactDraft.phone.trim().length < 4}
                              onClick={() => addContact.mutate()}
                              className="btn-secondary"
                            >
                              {addContact.isPending ? 'Saving…' : 'Save contact'}
                            </button>
                          </div>
                        </div>
                      )}
                    </Panel>

                    <Panel className="p-4">
                      <div className="mb-3 flex items-center gap-2 text-xs font-bold text-[#102b38] dark:text-slate-100">
                        <Shield size={15} className="text-[#0f766e]" /> Insurance coverage
                      </div>
                      {profile.data?.insurance_policies.length ? (
                        <div className="space-y-2">
                          {profile.data.insurance_policies.map((pol) => (
                            <div key={pol.id} className="flex items-center justify-between gap-3 rounded-xl border border-slate-200 p-3 text-xs dark:border-slate-800">
                              <div>
                                <div className="font-bold">{pol.insurer_name}</div>
                                <div className="mt-0.5 font-mono text-[11px] text-slate-500">Policy #{pol.policy_number} {pol.group_number ? `· Group ${pol.group_number}` : ''}</div>
                              </div>
                              <div className="text-right">
                                {pol.coverage_percent !== null && pol.coverage_percent !== undefined && <StatusBadge tone="blue">{pol.coverage_percent}% covered</StatusBadge>}
                                {pol.valid_to && <div className="mt-1 text-[10px] text-slate-400">Valid through {pol.valid_to}</div>}
                              </div>
                            </div>
                          ))}
                        </div>
                      ) : <p className="text-xs text-slate-500">No insurance policy linked.</p>}
                    </Panel>
                  </>
                )}
              </div>
            )}

            {drawerTab === 'history' && (
              <Panel className="p-4">
                <div className="mb-3 flex items-center gap-2 text-xs font-bold text-[#102b38] dark:text-slate-100">
                  <HeartPulse size={15} className="text-[#0f766e]" /> Longitudinal medical history
                </div>
                {profile.isLoading ? <Loading /> : profile.data?.medical_history.length ? (
                  <div className="space-y-2.5">
                    {profile.data.medical_history.map((h) => (
                      <div key={h.id} className="rounded-xl border border-slate-200 p-3 text-xs dark:border-slate-800">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-bold text-[#102b38] dark:text-slate-100">{h.category}</span>
                          <div className="flex items-center gap-2">
                            <span className="text-[11px] text-slate-400">{h.recorded_on}</span>
                            <StatusBadge tone={h.is_current ? 'teal' : 'slate'}>{h.is_current ? 'Current' : 'Resolved'}</StatusBadge>
                          </div>
                        </div>
                        <p className="mt-1.5 text-slate-600 dark:text-slate-300">{h.description}</p>
                      </div>
                    ))}
                  </div>
                ) : <p className="text-xs text-slate-500">No medical history recorded yet.</p>}

                {canEdit && (
                  <div className="mt-4 border-t border-slate-100 pt-4 dark:border-slate-800">
                    <div className="mb-2 text-[11px] font-bold uppercase tracking-wider text-slate-500">Record new history item</div>
                    <div className="space-y-2.5">
                      <select className="input h-9 text-xs" value={historyDraft.category} onChange={(e) => setHistoryDraft((v) => ({ ...v, category: e.target.value }))}>
                        <option value="Chronic condition">Chronic condition</option>
                        <option value="Past surgery">Past surgery</option>
                        <option value="Family history">Family history</option>
                        <option value="Hospitalization">Hospitalization</option>
                      </select>
                      <textarea className="input min-h-20 text-xs" placeholder="Clinical summary of condition or procedure…" value={historyDraft.description} onChange={(e) => setHistoryDraft((v) => ({ ...v, description: e.target.value }))} />
                      <div className="flex items-center justify-between">
                        <label className="flex items-center gap-2 text-xs text-slate-600 dark:text-slate-300">
                          <input type="checkbox" checked={historyDraft.is_current} onChange={(e) => setHistoryDraft((v) => ({ ...v, is_current: e.target.checked }))} /> Active / ongoing
                        </label>
                        <button
                          type="button"
                          disabled={addHistory.isPending || historyDraft.description.trim().length < 2}
                          onClick={() => addHistory.mutate()}
                          className="btn-primary"
                        >
                          {addHistory.isPending ? 'Recording…' : 'Add history entry'}
                        </button>
                      </div>
                    </div>
                  </div>
                )}
              </Panel>
            )}
          </div>
        )}

        {selected && editing && (
          <form className="space-y-4" onSubmit={editForm.handleSubmit((values) => updateMutation.mutate(values))}>
            <div className="grid gap-4 sm:grid-cols-2">
              <FormField label="First name" required error={editForm.formState.errors.first_name?.message}>
                <input className="input" {...editForm.register('first_name')} />
              </FormField>
              <FormField label="Last name" required error={editForm.formState.errors.last_name?.message}>
                <input className="input" {...editForm.register('last_name')} />
              </FormField>
              <FormField label="Date of birth" error={editForm.formState.errors.date_of_birth?.message}>
                <input type="date" max={new Date().toISOString().slice(0, 10)} className="input" {...editForm.register('date_of_birth')} />
              </FormField>
              <FormField label="Sex">
                <select className="input" {...editForm.register('sex')}>
                  <option value="female">Female</option>
                  <option value="male">Male</option>
                  <option value="other">Other</option>
                </select>
              </FormField>
              <FormField label="Phone" error={editForm.formState.errors.phone?.message}>
                <input className="input" {...editForm.register('phone')} />
              </FormField>
              <FormField label="Email" error={editForm.formState.errors.email?.message}>
                <input className="input" {...editForm.register('email')} />
              </FormField>
              <FormField label="Blood type">
                <select className="input" {...editForm.register('blood_type')}>
                  <option value="">Not recorded</option>
                  {['A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-'].map((value) => <option key={value}>{value}</option>)}
                </select>
              </FormField>
            </div>
            {updateMutation.error && <div role="alert" className="text-xs font-medium text-rose-600">{updateMutation.error.message}</div>}
            <div className="flex justify-end gap-2 border-t border-slate-100 pt-4 dark:border-slate-800">
              <button type="button" className="btn-secondary" onClick={() => setEditing(false)}>Cancel</button>
              <button disabled={updateMutation.isPending} className="btn-primary">
                <Save size={14} /> {updateMutation.isPending ? 'Saving…' : 'Save changes'}
              </button>
            </div>
          </form>
        )}
      </DetailDrawer>
    </div>
  )
}
