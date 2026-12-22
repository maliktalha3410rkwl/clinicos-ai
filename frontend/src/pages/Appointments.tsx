import type { ReactNode } from 'react'
import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Activity, CalendarPlus, CheckCircle2, Clock3, History, Printer, ShieldCheck, Trash2, Wallet, X } from 'lucide-react'
import { z } from 'zod'
import { zodResolver } from '@hookform/resolvers/zod'
import { useForm, useWatch } from 'react-hook-form'
import { get, post, patch, api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { ErrorState, Loading, PageTitle, Panel } from '../components/Primitives'
import { ConfirmDialog } from '../components/ui/ConfirmDialog'
import { DataTable, type DataColumn } from '../components/ui/DataTable'
import { DetailDrawer } from '../components/ui/DetailDrawer'
import { FilterBar } from '../components/ui/FilterBar'
import { openPrintDocument, escHtml } from '../components/ui/PrintLayout'
import { StatCard } from '../components/ui/StatCard'
import { StatusBadge } from '../components/ui/StatusBadge'
import { useToast } from '../components/ui/Toast'

type Appointment = {
  id: number
  patient_id: number
  doctor_id: number
  starts_at: string
  ends_at: string
  status: string
  reason?: string | null
  no_show: boolean
}
type PatientOption = { id: number; first_name: string; last_name: string; mrn: string }
type DoctorOption = { id: number; user_id: number; full_name?: string; department_name?: string; license_number: string; consultation_fee?: number }
type TypeOption = { id: number; name: string; duration_minutes: number }
type RiskResult = { risk_tier: 'low' | 'medium' | 'high'; risk_probability: number }
type Availability = { doctors: { doctor_id: number; doctor_name: string; slots: { starts_at: string; ends_at: string; available: boolean }[] }[]; closed: boolean; reason?: string; duration_minutes: number }
type DoctorAvailabilityRow = { id: number; weekday: number; starts_at: string; ends_at: string; slot_minutes: number; valid_from?: string | null; valid_to?: string | null }
type DoctorEarnings = { total_earnings: number; today_earnings: number; posted_payment_count: number }
type StatusHistoryRow = { id: number; from_status?: string | null; to_status: string; note?: string | null; changed_at?: string | null; changed_by?: string }

const schema = z.object({
  patient_id: z.coerce.number().int().positive('Select a patient'),
  doctor_id: z.coerce.number().int().positive('Select a doctor'),
  appointment_type_id: z.coerce.number().int().positive('Select an appointment type'),
  appointment_date: z.string().min(1, 'Select an appointment date'),
  starts_at: z.string().min(1, 'Choose an available time slot').refine(
    (value) => Number.isFinite(new Date(value).getTime()) && new Date(value).getTime() > Date.now(),
    'Choose a future date and time',
  ),
  reason: z.string().max(500, 'Reason must be 500 characters or fewer').optional(),
})
type FormInput = z.input<typeof schema>
type FormValues = z.output<typeof schema>

function printAppointmentSlip(appointment: Appointment, patientName: string, doctorName: string) {
  openPrintDocument({
    title: `Appointment Slip #${appointment.id}`,
    subtitle: 'Scheduling Confirmation · ClinicOS AI',
    footer: 'Keep this slip and arrive 15 minutes before your scheduled visit. Scheduling slip only.',
    bodyHtml: `
      <div class="grid">
        <div class="kv"><span>Appointment ID</span><b>#${appointment.id}</b></div>
        <div class="kv"><span>Status</span><b>${escHtml(appointment.status.replaceAll('_', ' '))}</b></div>
        <div class="kv"><span>Patient</span><b>${escHtml(patientName)}</b></div>
        <div class="kv"><span>Doctor</span><b>${escHtml(doctorName)}</b></div>
        <div class="kv"><span>Start time</span><b>${escHtml(new Date(appointment.starts_at).toLocaleString())}</b></div>
        <div class="kv"><span>Reason</span><b>${escHtml(appointment.reason || 'Consultation')}</b></div>
      </div>
    `,
  })
}

export default function Appointments() {
  const { user } = useAuth()
  const toast = useToast()
  const roles = user?.roles || []
  const canScoreRisk = !!user?.is_superuser || roles.some((role) => ['Super Admin', 'Admin', 'Doctor', 'Nurse', 'Receptionist'].includes(role))
  const canBook = !!user?.is_superuser || roles.some((role) => ['Super Admin', 'Admin', 'Doctor', 'Nurse', 'Receptionist', 'Patient'].includes(role))
  const canManageStatuses = !!user?.is_superuser || roles.some((role) => ['Super Admin', 'Admin', 'Doctor', 'Nurse', 'Receptionist'].includes(role))
  const queryClient = useQueryClient()

  const [open, setOpen] = useState(false)
  const [selected, setSelected] = useState<Appointment | null>(null)
  const [cancelTarget, setCancelTarget] = useState<Appointment | null>(null)
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState('')
  const [scores, setScores] = useState<Record<number, RiskResult>>({})
  const [scoringIds, setScoringIds] = useState<Set<number>>(new Set())
  const [message, setMessage] = useState('')
  const [messageTone, setMessageTone] = useState<'success' | 'error'>('success')
  const [availabilityDraft, setAvailabilityDraft] = useState({ weekday: '0', starts_at: '09:00', ends_at: '17:00', slot_minutes: '30' })

  const appointments = useQuery({
    queryKey: ['appointments'],
    queryFn: () => get<Appointment[]>('/appointments?limit=200'),
  })
  const patients = useQuery({
    queryKey: ['patients', 'booking'],
    queryFn: () => get<PatientOption[]>('/patients?limit=200'),
  })
  const doctors = useQuery({
    queryKey: ['scheduling-doctors'],
    queryFn: () => get<DoctorOption[]>('/appointments/doctors'),
  })
  const appointmentTypes = useQuery({
    queryKey: ['appointment-types'],
    queryFn: () => get<TypeOption[]>('/facility/appointment_types?limit=100'),
  })
  const history = useQuery({
    queryKey: ['appointment-history', selected?.id],
    queryFn: () => get<StatusHistoryRow[]>(`/appointments/${selected?.id}/history`),
    enabled: !!selected?.id,
  })

  const isDoctorPortal = roles.includes('Doctor') && !roles.some((role) => ['Admin', 'Super Admin'].includes(role))
  const myAvailability = useQuery({
    queryKey: ['my-doctor-availability'],
    queryFn: () => get<DoctorAvailabilityRow[]>('/appointments/my-availability'),
    enabled: isDoctorPortal,
  })
  const myEarnings = useQuery({
    queryKey: ['my-doctor-earnings'],
    queryFn: () => get<DoctorEarnings>('/billing/my-earnings'),
    enabled: isDoctorPortal,
  })

  const saveAvailability = useMutation({
    mutationFn: () => post<DoctorAvailabilityRow>('/appointments/my-availability', {
      weekday: Number(availabilityDraft.weekday), starts_at: availabilityDraft.starts_at,
      ends_at: availabilityDraft.ends_at, slot_minutes: Number(availabilityDraft.slot_minutes),
    }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['my-doctor-availability'] })
      setMessageTone('success')
      setMessage('Availability saved. Patients can now book open slots.')
      toast.push('Availability saved.', 'success')
    },
    onError: (error) => { setMessageTone('error'); setMessage(error.message); toast.push(error.message, 'error') },
  })
  const removeAvailability = useMutation({
    mutationFn: (id: number) => api<void>(`/appointments/my-availability/${id}`, { method: 'DELETE' }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['my-doctor-availability'] })
      setMessageTone('success')
      setMessage('Availability window removed.')
    },
    onError: (error) => { setMessageTone('error'); setMessage(error.message) },
  })

  const form = useForm<FormInput, unknown, FormValues>({
    resolver: zodResolver(schema),
    defaultValues: { patient_id: 0, doctor_id: 0, appointment_type_id: 0, appointment_date: '', starts_at: '', reason: '' },
  })
  const selectedDoctor = useWatch({ control: form.control, name: 'doctor_id' })
  const selectedAppointmentType = useWatch({ control: form.control, name: 'appointment_type_id' })
  const selectedDate = useWatch({ control: form.control, name: 'appointment_date' })
  const selectedStart = useWatch({ control: form.control, name: 'starts_at' })
  const availability = useQuery({
    queryKey: ['appointment-availability', selectedDate, selectedDoctor, selectedAppointmentType],
    queryFn: () => get<Availability>(`/appointments/availability?date=${selectedDate}&doctor_id=${selectedDoctor}&appointment_type_id=${selectedAppointmentType}`),
    enabled: open && !!selectedDate && Number(selectedDoctor) > 0 && Number(selectedAppointmentType) > 0,
  })
  const selectedDoctorAvailability = availability.data?.doctors.find((item) => item.doctor_id === Number(selectedDoctor))
  const availableSlots = selectedDoctorAvailability?.slots.filter((slot) => slot.available) || []

  const create = useMutation({
    mutationFn: async (values: FormValues) => {
      const selectedType = appointmentTypes.data?.find((item) => item.id === values.appointment_type_id)
      if (!selectedType) throw new Error('Select a valid appointment type.')
      const start = new Date(values.starts_at)
      const end = new Date(start.getTime() + selectedType.duration_minutes * 60_000)
      return post<Appointment>('/appointments', {
        patient_id: values.patient_id,
        doctor_id: values.doctor_id,
        appointment_type_id: values.appointment_type_id,
        starts_at: start.toISOString(),
        ends_at: end.toISOString(),
        reason: values.reason || null,
      })
    },
    onSuccess: (created) => {
      void queryClient.invalidateQueries({ queryKey: ['appointments'] })
      setOpen(false)
      form.reset()
      setMessageTone('success')
      setMessage('Appointment created successfully.')
      toast.push(`Booked visit #${created.id}.`, 'success')
    },
    onError: (error) => {
      setMessageTone('error')
      setMessage(error.message)
      toast.push(error.message, 'error')
    },
  })

  const statusUpdate = useMutation({
    mutationFn: ({ id, status, note }: { id: number; status: string; note?: string }) =>
      patch<Appointment>(`/appointments/${id}/status`, note ? { status, note } : { status }),
    onSuccess: (updated) => {
      void queryClient.invalidateQueries({ queryKey: ['appointments'] })
      void queryClient.invalidateQueries({ queryKey: ['appointment-history', updated.id] })
      if (selected?.id === updated.id) setSelected(updated)
      setCancelTarget(null)
      setMessageTone('success')
      setMessage('Appointment status updated.')
      toast.push(`Visit #${updated.id} moved to ${updated.status.replaceAll('_', ' ')}.`, 'success')
    },
    onError: (error) => {
      setMessageTone('error')
      setMessage(error.message)
      toast.push(error.message, 'error')
    },
  })

  async function scoreRisk(appointmentId: number) {
    if (scoringIds.has(appointmentId)) return
    setScoringIds((current) => new Set(current).add(appointmentId))
    setMessage('')
    try {
      const result = await post<RiskResult>(`/ml/predictions/no-show/${appointmentId}`, {})
      setScores((current) => ({ ...current, [appointmentId]: result }))
      setMessageTone('success')
      setMessage('Risk prediction saved. Review the score with the care team.')
    } catch (error) {
      setMessageTone('error')
      setMessage(error instanceof Error ? error.message : 'Unable to calculate risk.')
    } finally {
      setScoringIds((current) => { const next = new Set(current); next.delete(appointmentId); return next })
    }
  }

  const rows = appointments.data || []
  const patientMap = useMemo(() => new Map((patients.data || []).map((p) => [p.id, p])), [patients.data])
  const doctorMap = useMemo(() => new Map((doctors.data || []).map((d) => [d.id, d])), [doctors.data])

  const filteredRows = useMemo(() => {
    const q = search.trim().toLowerCase()
    return rows.filter((a) => {
      if (statusFilter && a.status !== statusFilter) return false
      if (!q) return true
      const p = patientMap.get(a.patient_id)
      const d = doctorMap.get(a.doctor_id)
      const hay = `${a.id} ${p ? `${p.first_name} ${p.last_name} ${p.mrn}` : ''} ${d?.full_name || d?.license_number || ''} ${a.reason || ''}`.toLowerCase()
      return hay.includes(q)
    })
  }, [rows, statusFilter, search, patientMap, doctorMap])

  const summary = useMemo(() => ({
    upcoming: rows.filter((item) => ['scheduled', 'confirmed'].includes(item.status)).length,
    checkedIn: rows.filter((item) => item.status === 'checked_in').length,
    completed: rows.filter((item) => item.status === 'completed').length,
    noShows: rows.filter((item) => item.no_show || item.status === 'no_show').length,
  }), [rows])

  const optionsLoading = patients.isLoading || doctors.isLoading || appointmentTypes.isLoading
  const optionsError = patients.error || doctors.error || appointmentTypes.error

  const columns: DataColumn<Appointment>[] = [
    {
      key: 'patient',
      header: 'Patient',
      render: (appointment) => {
        const patient = patientMap.get(appointment.patient_id)
        return (
          <div>
            <div className="font-bold text-[#102b38] dark:text-slate-100">
              {patient ? `${patient.first_name} ${patient.last_name}` : `Patient #${appointment.patient_id}`}
            </div>
            <div className="text-[11px] text-slate-500">Visit #{appointment.id} {patient ? `· ${patient.mrn}` : ''}</div>
          </div>
        )
      },
    },
    {
      key: 'doctor',
      header: 'Clinician',
      render: (appointment) => {
        const doctor = doctorMap.get(appointment.doctor_id)
        return (
          <div>
            <div className="text-xs font-semibold">{doctor?.full_name || `Doctor #${appointment.doctor_id}`}</div>
            <div className="text-[11px] text-slate-500">{doctor?.department_name || doctor?.license_number || ''}</div>
          </div>
        )
      },
    },
    {
      key: 'time',
      header: 'Date & time',
      render: (appointment) => (
        <div>
          <div className="text-xs font-semibold">{new Date(appointment.starts_at).toLocaleDateString()}</div>
          <div className="text-[11px] text-slate-500">{new Date(appointment.starts_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}</div>
        </div>
      ),
    },
    {
      key: 'status',
      header: 'Status',
      render: (appointment) => <StatusBadge status={appointment.status} />,
    },
    {
      key: 'risk',
      header: 'AI risk',
      render: (appointment) => {
        const risk = scores[appointment.id]
        const canScoreThis = canScoreRisk && ['scheduled', 'confirmed'].includes(appointment.status)
        if (risk) {
          return (
            <div>
              <StatusBadge tone={risk.risk_tier === 'high' ? 'rose' : risk.risk_tier === 'medium' ? 'amber' : 'green'}>
                {risk.risk_tier} risk
              </StatusBadge>
              <div className="mt-1 text-[10px] text-slate-400">{(risk.risk_probability * 100).toFixed(0)}% probability</div>
            </div>
          )
        }
        if (!canScoreThis) return <span className="text-xs text-slate-400">—</span>
        return (
          <button
            type="button"
            disabled={scoringIds.has(appointment.id)}
            onClick={(e) => { e.stopPropagation(); void scoreRisk(appointment.id) }}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-[11px] font-semibold text-[#0f766e] hover:bg-teal-50 disabled:opacity-50 dark:border-slate-700 dark:text-teal-300 dark:hover:bg-teal-950/30"
          >
            <Activity size={12} />{scoringIds.has(appointment.id) ? 'Scoring…' : 'Score risk'}
          </button>
        )
      },
    },
    {
      key: 'workflow',
      header: 'Workflow',
      align: 'right',
      render: (appointment) => {
        const patient = patientMap.get(appointment.patient_id)
        const doctor = doctorMap.get(appointment.doctor_id)
        const pName = patient ? `${patient.first_name} ${patient.last_name}` : `Patient #${appointment.patient_id}`
        const dName = doctor?.full_name || `Doctor #${appointment.doctor_id}`
        return (
          <div className="flex flex-wrap justify-end gap-1.5" onClick={(e) => e.stopPropagation()}>
            {canManageStatuses && appointment.status === 'scheduled' && (
              <button
                type="button"
                disabled={statusUpdate.isPending}
                onClick={() => statusUpdate.mutate({ id: appointment.id, status: 'confirmed' })}
                className="rounded-lg border border-sky-200 bg-sky-50 px-2 py-1 text-[11px] font-semibold text-sky-700 hover:bg-sky-100 disabled:opacity-50"
              >
                Confirm
              </button>
            )}
            {canManageStatuses && appointment.status === 'confirmed' && (
              <button
                type="button"
                disabled={statusUpdate.isPending}
                onClick={() => statusUpdate.mutate({ id: appointment.id, status: 'checked_in' })}
                className="rounded-lg border border-emerald-200 bg-emerald-50 px-2 py-1 text-[11px] font-semibold text-emerald-700 hover:bg-emerald-100 disabled:opacity-50"
              >
                Check in
              </button>
            )}
            {canManageStatuses && appointment.status === 'checked_in' && (
              <button
                type="button"
                disabled={statusUpdate.isPending}
                onClick={() => statusUpdate.mutate({ id: appointment.id, status: 'completed' })}
                className="rounded-lg border border-slate-200 bg-slate-100 px-2 py-1 text-[11px] font-semibold text-slate-700 hover:bg-slate-200 disabled:opacity-50"
              >
                Complete
              </button>
            )}
            {canManageStatuses && ['scheduled', 'confirmed'].includes(appointment.status) && (
              <button
                type="button"
                disabled={statusUpdate.isPending}
                onClick={() => setCancelTarget(appointment)}
                className="rounded-lg border border-rose-200 bg-rose-50 px-2 py-1 text-[11px] font-semibold text-rose-700 hover:bg-rose-100 disabled:opacity-50"
              >
                Cancel
              </button>
            )}
            <button
              type="button"
              onClick={() => printAppointmentSlip(appointment, pName, dName)}
              className="rounded-lg border border-slate-200 px-2 py-1 text-[11px] font-semibold text-slate-600 hover:bg-slate-50 dark:border-slate-700 dark:text-slate-300 dark:hover:bg-slate-800"
              title="Print appointment slip"
            >
              <Printer size={12} className="inline mr-1" />Slip
            </button>
          </div>
        )
      },
    },
  ]

  return (
    <div className="space-y-5">
      <PageTitle
        eyebrow="Scheduling"
        title="Appointments"
        description="Manage the clinic schedule, track check-ins, inspect transition history and review no-show risk."
        action={canBook ? <button onClick={() => setOpen(true)} className="btn-primary"><CalendarPlus size={16} /> Book appointment</button> : undefined}
      />

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard label="Upcoming" value={appointments.isLoading ? '—' : summary.upcoming} icon={<CalendarPlus size={18} />} tone="teal" detail="Scheduled & confirmed" />
        <StatCard label="Checked in" value={appointments.isLoading ? '—' : summary.checkedIn} icon={<Clock3 size={18} />} tone="navy" detail="Waiting for consultation" />
        <StatCard label="Completed" value={appointments.isLoading ? '—' : summary.completed} icon={<CheckCircle2 size={18} />} tone="emerald" detail="Visits finished" />
        <StatCard label="No-shows" value={appointments.isLoading ? '—' : summary.noShows} icon={<Activity size={18} />} tone="rose" detail="Observed missed visits" />
      </div>

      {isDoctorPortal && (
        <div className="grid gap-4 xl:grid-cols-[minmax(0,1.35fr)_minmax(260px,.65fr)]">
          <Panel className="overflow-hidden">
            <div className="flex items-center gap-2 border-b border-slate-100 p-4 dark:border-slate-800">
              <Clock3 size={17} className="text-[#0f766e]" />
              <div>
                <h2 className="text-sm font-bold">My weekly availability</h2>
                <p className="text-xs text-slate-500">Publish weekly time windows for patient and front-desk booking.</p>
              </div>
            </div>
            <div className="grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-5 lg:items-end">
              <label className="text-xs font-semibold">Weekday
                <select className="input mt-1" value={availabilityDraft.weekday} onChange={(event) => setAvailabilityDraft((v) => ({ ...v, weekday: event.target.value }))}>
                  {['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'].map((day, index) => <option key={day} value={index}>{day}</option>)}
                </select>
              </label>
              <label className="text-xs font-semibold">Starts<input type="time" className="input mt-1" value={availabilityDraft.starts_at} onChange={(event) => setAvailabilityDraft((v) => ({ ...v, starts_at: event.target.value }))} /></label>
              <label className="text-xs font-semibold">Ends<input type="time" className="input mt-1" value={availabilityDraft.ends_at} onChange={(event) => setAvailabilityDraft((v) => ({ ...v, ends_at: event.target.value }))} /></label>
              <label className="text-xs font-semibold">Slot length
                <select className="input mt-1" value={availabilityDraft.slot_minutes} onChange={(event) => setAvailabilityDraft((v) => ({ ...v, slot_minutes: event.target.value }))}>
                  <option value="10">10 min</option><option value="15">15 min</option><option value="20">20 min</option><option value="30">30 min</option><option value="45">45 min</option><option value="60">60 min</option>
                </select>
              </label>
              <button className="btn-primary" disabled={saveAvailability.isPending || availabilityDraft.ends_at <= availabilityDraft.starts_at} onClick={() => saveAvailability.mutate()}>
                {saveAvailability.isPending ? 'Saving…' : 'Add hours'}
              </button>
            </div>
            {myAvailability.isLoading ? <Loading /> : myAvailability.error ? <div className="p-4"><ErrorState message={(myAvailability.error as Error).message} retry={() => void myAvailability.refetch()} /></div> : (
              <div className="grid gap-2 p-4 pt-0 sm:grid-cols-2 lg:grid-cols-3">
                {(myAvailability.data || []).map((slot) => (
                  <div key={slot.id} className="flex items-center justify-between gap-2 rounded-xl border border-slate-200 p-3 dark:border-slate-700">
                    <div>
                      <div className="text-xs font-bold">{['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'][slot.weekday]}</div>
                      <div className="mt-0.5 text-[11px] text-slate-500">{slot.starts_at.slice(0, 5)}–{slot.ends_at.slice(0, 5)} · {slot.slot_minutes} min</div>
                    </div>
                    <button className="admin-icon-action danger" aria-label="Remove availability" title="Remove availability" onClick={() => removeAvailability.mutate(slot.id)}>
                      <Trash2 size={14} />
                    </button>
                  </div>
                ))}
                {!myAvailability.data?.length && <p className="text-xs text-slate-400">No personal availability windows added yet.</p>}
              </div>
            )}
          </Panel>

          <Panel className="p-4">
            <div className="flex items-center gap-2"><Wallet size={17} className="text-emerald-600" /><h2 className="text-sm font-bold">My consultation earnings</h2></div>
            {myEarnings.isLoading ? <Loading /> : myEarnings.error ? <ErrorState message={(myEarnings.error as Error).message} retry={() => void myEarnings.refetch()} /> : (
              <>
                <div className="mt-4 text-2xl font-bold tabular-nums text-[#102b38] dark:text-slate-100">
                  PKR {Number(myEarnings.data?.total_earnings || 0).toLocaleString('en-PK')}
                </div>
                <p className="mt-1 text-xs text-slate-500">Total posted consultation revenue</p>
                <div className="mt-4 grid grid-cols-2 gap-2.5">
                  <div className="rounded-xl border border-slate-200/80 bg-slate-50/80 p-3 dark:border-slate-800 dark:bg-slate-900">
                    <div className="text-[10px] font-bold uppercase text-slate-400">Today</div>
                    <div className="mt-1 text-sm font-bold">PKR {Number(myEarnings.data?.today_earnings || 0).toLocaleString('en-PK')}</div>
                  </div>
                  <div className="rounded-xl border border-slate-200/80 bg-slate-50/80 p-3 dark:border-slate-800 dark:bg-slate-900">
                    <div className="text-[10px] font-bold uppercase text-slate-400">Payments</div>
                    <div className="mt-1 text-sm font-bold">{myEarnings.data?.posted_payment_count || 0}</div>
                  </div>
                </div>
              </>
            )}
          </Panel>
        </div>
      )}

      {message && (
        <div role="status" className={`rounded-xl border p-3 text-xs font-medium ${messageTone === 'error' ? 'border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-900/40 dark:bg-rose-950/25 dark:text-rose-200' : 'border-teal-200 bg-teal-50 text-[#0f766e] dark:border-teal-900/40 dark:bg-teal-950/25 dark:text-teal-200'}`}>
          {message}
        </div>
      )}

      <FilterBar
        search={search}
        onSearchChange={setSearch}
        searchPlaceholder="Search patient, doctor or visit ID…"
        right={<span className="text-xs font-medium text-slate-500">{filteredRows.length} visits</span>}
      >
        <select aria-label="Filter appointments by status" className="input h-9 w-auto min-w-[150px] text-xs" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
          <option value="">All statuses</option>
          <option value="scheduled">Scheduled</option>
          <option value="confirmed">Confirmed</option>
          <option value="checked_in">Checked in</option>
          <option value="completed">Completed</option>
          <option value="cancelled">Cancelled</option>
          <option value="no_show">No-show</option>
        </select>
      </FilterBar>

      <DataTable
        rows={filteredRows}
        columns={columns}
        rowKey={(a) => a.id}
        loading={appointments.isLoading}
        error={appointments.error ? (appointments.error as Error).message : null}
        onRetry={() => void appointments.refetch()}
        onRowClick={(a) => setSelected(a)}
        emptyTitle="Schedule is clear"
        emptyBody="Book an appointment to start managing visits."
      />

      <div className="flex items-start gap-2 rounded-xl border border-amber-200/80 bg-amber-50 p-3 text-xs leading-5 text-amber-800 dark:border-amber-900/30 dark:bg-amber-950/20 dark:text-amber-200">
        <ShieldCheck size={16} className="mt-0.5 shrink-0" /> AI risk scores are decision support only, use synthetic demo data and must not automatically determine care or scheduling. High-risk results require staff review.
      </div>

      {open && canBook && (
        <div className="fixed inset-0 z-50 grid place-items-center bg-slate-950/50 p-4 backdrop-blur-[1px]" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setOpen(false) }}>
          <div className="surface max-h-[92vh] w-full max-w-lg overflow-y-auto rounded-2xl p-6 shadow-2xl" role="dialog" aria-modal="true" aria-labelledby="booking-title">
            <div className="mb-5 flex items-center justify-between border-b border-slate-100 pb-4 dark:border-slate-800">
              <div>
                <h2 id="booking-title" className="text-lg font-bold text-[#102b38] dark:text-slate-100">Book a visit</h2>
                <p className="mt-0.5 text-xs text-slate-500">Doctor availability and double-booking checks are enforced by the API.</p>
              </div>
              <button type="button" onClick={() => setOpen(false)} aria-label="Close booking dialog" className="rounded-lg p-2 text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800"><X size={18} /></button>
            </div>
            {optionsLoading ? <Loading /> : optionsError ? <ErrorState message={(optionsError as Error).message} retry={() => { void patients.refetch(); void doctors.refetch(); void appointmentTypes.refetch() }} /> : (
              <form className="space-y-4" onSubmit={form.handleSubmit((values) => create.mutate(values))}>
                <Field label="Patient"><select className="input" {...form.register('patient_id')}><option value="0">Select patient</option>{patients.data?.map((item) => <option key={item.id} value={item.id}>{item.first_name} {item.last_name} · {item.mrn}</option>)}</select>{form.formState.errors.patient_id?.message && <FieldError>{form.formState.errors.patient_id.message}</FieldError>}</Field>
                <Field label="Doctor"><select className="input" {...form.register('doctor_id', { onChange: () => form.setValue('starts_at', '') })}><option value="0">Select doctor</option>{doctors.data?.map((item) => <option key={item.id} value={item.id}>{item.full_name || `Doctor #${item.id}`} {item.department_name ? `(${item.department_name})` : ''}</option>)}</select>{form.formState.errors.doctor_id?.message && <FieldError>{form.formState.errors.doctor_id.message}</FieldError>}</Field>
                <Field label="Appointment type"><select className="input" {...form.register('appointment_type_id', { onChange: () => form.setValue('starts_at', '') })}><option value="0">Select type</option>{appointmentTypes.data?.map((item) => <option key={item.id} value={item.id}>{item.name} · {item.duration_minutes} min</option>)}</select>{form.formState.errors.appointment_type_id?.message && <FieldError>{form.formState.errors.appointment_type_id.message}</FieldError>}</Field>
                <Field label="Appointment date"><input type="date" min={new Date().toISOString().slice(0, 10)} className="input" {...form.register('appointment_date', { onChange: () => form.setValue('starts_at', '') })} />{form.formState.errors.appointment_date?.message && <FieldError>{form.formState.errors.appointment_date.message}</FieldError>}</Field>
                <div className="space-y-2">
                  <div className="text-xs font-semibold text-slate-700 dark:text-slate-300">Available appointment times</div>
                  {availability.isLoading ? <div className="text-xs text-slate-400">Checking doctor schedule…</div> : availability.error ? <div role="alert" className="text-xs text-rose-600">{(availability.error as Error).message}</div> : availability.data?.closed ? <div className="rounded-lg bg-amber-50 p-3 text-xs text-amber-700">Clinic closed: {availability.data.reason}</div> : availableSlots.length ? (
                    <div className="grid grid-cols-3 gap-2">
                      {availableSlots.map((slot) => (
                        <button
                          key={slot.starts_at}
                          type="button"
                          onClick={() => form.setValue('starts_at', slot.starts_at, { shouldValidate: true })}
                          className={`rounded-lg border px-2 py-2 text-xs font-bold transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-teal-500 ${selectedStart === slot.starts_at ? 'border-[#0f766e] bg-teal-50 text-[#0f766e] dark:bg-teal-950/40 dark:text-teal-200' : 'border-slate-200 hover:border-teal-400 hover:bg-teal-50/40 dark:border-slate-700'}`}
                        >
                          {new Date(slot.starts_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
                        </button>
                      ))}
                    </div>
                  ) : <div className="text-xs text-slate-400">Choose a doctor, appointment type and date to see available slots.</div>}
                  {form.formState.errors.starts_at?.message && <FieldError>{form.formState.errors.starts_at.message}</FieldError>}
                </div>
                <Field label="Reason"><input className="input" placeholder="Reason for visit" {...form.register('reason')} />{form.formState.errors.reason?.message && <FieldError>{form.formState.errors.reason.message}</FieldError>}</Field>
                {create.error && <div role="alert" className="text-xs font-medium text-rose-600">{create.error.message}</div>}
                {!patients.data?.length && <div role="alert" className="text-xs text-amber-700">No patient profile is available for this account. Ask reception to link a patient record before booking.</div>}
                <div className="flex justify-end gap-2 border-t border-slate-100 pt-4 dark:border-slate-800">
                  <button type="button" onClick={() => setOpen(false)} className="btn-secondary">Cancel</button>
                  <button disabled={create.isPending || !patients.data?.length || !doctors.data?.length || !appointmentTypes.data?.length} className="btn-primary">{create.isPending ? 'Booking…' : 'Confirm booking'}</button>
                </div>
              </form>
            )}
          </div>
        </div>
      )}

      <DetailDrawer
        open={!!selected}
        onClose={() => setSelected(null)}
        eyebrow={selected ? `Visit #${selected.id}` : undefined}
        title={selected ? (patientMap.get(selected.patient_id) ? `${patientMap.get(selected.patient_id)!.first_name} ${patientMap.get(selected.patient_id)!.last_name}` : `Patient #${selected.patient_id}`) : ''}
        subtitle={selected ? `${new Date(selected.starts_at).toLocaleString()} · ${doctorMap.get(selected.doctor_id)?.full_name || `Doctor #${selected.doctor_id}`}` : undefined}
        footer={selected ? (
          <>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => {
                const p = patientMap.get(selected.patient_id)
                const d = doctorMap.get(selected.doctor_id)
                printAppointmentSlip(selected, p ? `${p.first_name} ${p.last_name}` : `Patient #${selected.patient_id}`, d?.full_name || `Doctor #${selected.doctor_id}`)
              }}
            >
              <Printer size={14} /> Print slip
            </button>
            {canManageStatuses && ['scheduled', 'confirmed'].includes(selected.status) && (
              <button type="button" className="btn-danger" onClick={() => setCancelTarget(selected)}>Cancel visit</button>
            )}
          </>
        ) : undefined}
      >
        {selected && (
          <div className="space-y-5">
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="rounded-xl border border-slate-200/80 bg-slate-50/70 p-3 dark:border-slate-800 dark:bg-slate-900">
                <div className="text-[10px] font-bold uppercase text-slate-400">Status</div>
                <div className="mt-1"><StatusBadge status={selected.status} /></div>
              </div>
              <div className="rounded-xl border border-slate-200/80 bg-slate-50/70 p-3 dark:border-slate-800 dark:bg-slate-900">
                <div className="text-[10px] font-bold uppercase text-slate-400">Clinician</div>
                <div className="mt-1 text-xs font-semibold">{doctorMap.get(selected.doctor_id)?.full_name || `Doctor #${selected.doctor_id}`}</div>
              </div>
              <div className="rounded-xl border border-slate-200/80 bg-slate-50/70 p-3 dark:border-slate-800 dark:bg-slate-900 sm:col-span-2">
                <div className="text-[10px] font-bold uppercase text-slate-400">Visit reason</div>
                <div className="mt-1 text-xs font-medium">{selected.reason || 'Consultation'}</div>
              </div>
            </div>

            <Panel className="p-4">
              <div className="mb-3 flex items-center gap-2 text-xs font-bold text-[#102b38] dark:text-slate-100">
                <History size={15} className="text-[#0f766e]" /> Status transition log
              </div>
              {history.isLoading ? <Loading /> : history.data?.length ? (
                <div className="space-y-2.5">
                  {history.data.map((entry) => (
                    <div key={entry.id} className="flex items-start justify-between gap-3 border-b border-slate-100 pb-2.5 text-xs last:border-0 last:pb-0 dark:border-slate-800">
                      <div>
                        <div className="font-semibold">
                          {entry.from_status ? `${entry.from_status.replaceAll('_', ' ')} → ` : ''}
                          <span className="capitalize text-[#0f766e] dark:text-teal-300">{entry.to_status.replaceAll('_', ' ')}</span>
                        </div>
                        <div className="text-[11px] text-slate-500">{entry.changed_by || 'System'} {entry.note ? `· ${entry.note}` : ''}</div>
                      </div>
                      <span className="text-[11px] text-slate-400">{entry.changed_at ? new Date(entry.changed_at).toLocaleString() : ''}</span>
                    </div>
                  ))}
                </div>
              ) : <p className="text-xs text-slate-500">No status history recorded.</p>}
            </Panel>
          </div>
        )}
      </DetailDrawer>

      <ConfirmDialog
        open={!!cancelTarget}
        tone="danger"
        title={`Cancel appointment #${cancelTarget?.id}?`}
        description="Cancelling frees this time slot on the doctor's calendar and logs a status transition."
        confirmLabel="Cancel appointment"
        inputLabel="Cancellation note (optional)"
        inputPlaceholder="e.g. Patient requested reschedule"
        busy={statusUpdate.isPending}
        onCancel={() => setCancelTarget(null)}
        onConfirm={(note) => cancelTarget && statusUpdate.mutate({ id: cancelTarget.id, status: 'cancelled', note: note.trim() || undefined })}
      />
    </div>
  )
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300">{label}<div className="mt-1.5">{children}</div></label>
}
function FieldError({ children }: { children: ReactNode }) {
  return <span className="mt-1 block text-[11px] font-medium text-rose-600">{children}</span>
}
