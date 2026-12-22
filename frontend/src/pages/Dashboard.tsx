import { useMemo } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Activity, CalendarCheck, CircleDollarSign, ShieldAlert, Users } from 'lucide-react'
import { Area, AreaChart, Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { get } from '../lib/api'
import { useAuth } from '../lib/auth'
import { Link } from 'react-router-dom'
import { Badge, EmptyState, ErrorState, Loading, PageTitle, Panel } from '../components/Primitives'
import { AppointmentChart } from '../components/dashboard/AppointmentChart'
import { MetricCard } from '../components/dashboard/MetricCard'

type Patient = { id: number; mrn: string; first_name: string; last_name: string; created_at?: string }
type Appointment = { id: number; patient_id: number; doctor_id: number; starts_at: string; status: string; no_show: boolean }
type Invoice = { id: number; total: number; status: string }
type PortalData = { portal: string; stats?: Record<string, number>; profile?: { name: string; mrn: string } | null; appointments?: { id: number; patient_id?: number; patient_name?: string; doctor_name?: string; starts_at: string; status: string; reason?: string }[]; low_stock?: { id: number; name: string; quantity: number; reorder_level: number }[]; active_prescriptions?: { id: number; patient_id: number; issued_at: string }[]; pending_tests?: { lab_order_id: number; test: string; priority: string; status: string }[]; open_invoices?: { id: number; invoice_number: string; total: number; status: string }[]; weekly_schedule?: { weekday: string; starts_at: string; ends_at: string; slot_minutes: number }[] }

const money = (value: number) => new Intl.NumberFormat('en-PK', { style: 'currency', currency: 'PKR', maximumFractionDigits: 0 }).format(value)

export default function Dashboard() {
  const { user } = useAuth()
  const roles = user?.roles || []
  const canViewRevenue = !!user?.is_superuser || roles.some((role) => ['Super Admin', 'Admin', 'Accountant'].includes(role))
  const canViewAppointments = !!user?.is_superuser || roles.some((role) => ['Super Admin', 'Admin', 'Doctor', 'Nurse', 'Receptionist', 'Patient'].includes(role))
  const firstName = user?.full_name?.trim().split(/\s+/)[0] || 'there'
  const weekday = new Intl.DateTimeFormat('en-PK', { weekday: 'long' }).format(new Date())

  const patients = useQuery({ queryKey: ['patients'], queryFn: () => get<Patient[]>('/patients?limit=200') })
  const appointments = useQuery({ queryKey: ['appointments'], queryFn: () => get<Appointment[]>('/appointments?limit=200'), enabled: canViewAppointments })
  const invoices = useQuery({ queryKey: ['invoices'], queryFn: () => get<Invoice[]>('/billing/invoices?limit=200'), enabled: canViewRevenue })
  const portal = useQuery({ queryKey: ['portal-dashboard'], queryFn: () => get<PortalData>('/portal/dashboard') })

  const appointmentRows = appointments.data || []
  const patientRows = patients.data || []
  const invoiceRows = canViewRevenue ? invoices.data || [] : []
  const noShowRate = appointmentRows.length
    ? Math.round(appointmentRows.filter((item) => item.no_show || item.status === 'no_show').length / appointmentRows.length * 1000) / 10
    : 0
  const invoiceValue = invoiceRows.reduce((total, item) => total + Number(item.total || 0), 0)

  const trend = useMemo(() => {
    const buckets = new Map<string, { period: string; month: string; appointments: number; noShows: number }>()
    for (const appointment of appointmentRows) {
      const date = new Date(appointment.starts_at)
      if (!Number.isFinite(date.getTime())) continue
      const key = `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}`
      const bucket = buckets.get(key) || {
        period: key,
        month: date.toLocaleString('en-PK', { month: 'short', year: '2-digit' }),
        appointments: 0,
        noShows: 0,
      }
      bucket.appointments += 1
      if (appointment.no_show || appointment.status === 'no_show') bucket.noShows += 1
      buckets.set(key, bucket)
    }
    return [...buckets.values()].sort((a, b) => a.period.localeCompare(b.period)).slice(-7)
  }, [appointmentRows])

  const statuses = useMemo(() => ['completed', 'scheduled', 'confirmed', 'checked_in', 'cancelled', 'no_show'].map((status) => ({
    status: status.replaceAll('_', ' '),
    count: appointmentRows.filter((appointment) => appointment.status === status).length,
  })), [appointmentRows])

  const errors = [patients.error, canViewAppointments ? appointments.error : null, canViewRevenue ? invoices.error : null].filter(Boolean)
  const isLoading = patients.isLoading || (canViewAppointments && appointments.isLoading) || (canViewRevenue && invoices.isLoading)

  return (
    <div>
      <PageTitle
        eyebrow={`${weekday} · Clinic overview`}
        title={`Good ${new Date().getHours() < 12 ? 'morning' : new Date().getHours() < 17 ? 'afternoon' : 'evening'}, ${firstName}`}
        description="Here's the operational pulse across the records you are permitted to access."
        action={<div className={`flex items-center gap-2 rounded-full border px-3 py-2 text-[10px] font-bold ${errors.length ? 'border-amber-100 bg-amber-50 text-amber-700 dark:border-amber-900/30 dark:bg-amber-950/30 dark:text-amber-300' : 'border-emerald-100 bg-emerald-50 text-emerald-700 dark:border-emerald-900/30 dark:bg-emerald-950/30 dark:text-emerald-300'}`}><span className={`h-1.5 w-1.5 rounded-full ${errors.length ? 'bg-amber-500' : 'bg-emerald-500'}`} />{errors.length ? 'Some panels need attention' : 'Clinic systems connected'}</div>}
      />

      {portal.data && <RolePortal data={portal.data} />}
      {portal.error && <div className="mb-5"><ErrorState message={(portal.error as Error).message} retry={() => void portal.refetch()} /></div>}

      <div className="mb-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <MetricCard label="Patients in view" value={patients.isLoading ? '—' : patientRows.length.toLocaleString()} detail="Directory · current page" icon={<Users size={18} />} trend="Accessible records" tone="teal" />
        <MetricCard label="Appointments loaded" value={!canViewAppointments ? 'Restricted' : appointments.isLoading ? '—' : appointmentRows.length.toLocaleString()} detail={canViewAppointments ? 'Schedule · current page' : 'Scheduling access required'} icon={<CalendarCheck size={18} />} trend={canViewAppointments ? `${appointmentRows.filter((item) => ['scheduled', 'confirmed'].includes(item.status)).length} upcoming` : 'Protected'} tone="navy" />
        <MetricCard label="Observed no-show rate" value={!canViewAppointments ? 'Restricted' : appointments.isLoading ? '—' : `${noShowRate}%`} detail={canViewAppointments ? 'Based on loaded appointments' : 'Scheduling access required'} icon={<ShieldAlert size={18} />} trend={canViewAppointments ? 'Historical signal' : 'Protected'} tone="amber" />
        <MetricCard label="Invoice value" value={!canViewRevenue ? 'Restricted' : invoices.isLoading ? '—' : money(invoiceValue)} detail={canViewRevenue ? 'Loaded invoice records · not cash collected' : 'Accountant/admin access required'} icon={<CircleDollarSign size={18} />} trend={canViewRevenue ? `${invoiceRows.length} invoices` : 'Protected'} tone="emerald" />
      </div>

      {errors.length > 0 && <div className="mb-5"><ErrorState message="Some dashboard panels could not load. Check API connectivity and your role permissions." retry={() => { void patients.refetch(); if (canViewAppointments) void appointments.refetch(); if (canViewRevenue) void invoices.refetch() }} /></div>}

      <div className="grid gap-5 xl:grid-cols-[1.5fr_1fr]">
        <Panel className="p-5 md:p-6">
          <div className="mb-5 flex items-center justify-between"><div><h2 className="text-sm font-bold text-[#0d2230] dark:text-slate-100">Appointment activity</h2><p className="mt-0.5 text-xs text-slate-500">Monthly trend from loaded appointments</p></div><Badge tone="teal">Operations</Badge></div>
          {!canViewAppointments ? <EmptyState title="Schedule metrics restricted" body="Your role does not include appointment reporting access." /> : appointments.isLoading ? <Loading /> : trend.length === 0 ? <EmptyState title="No schedule activity yet" body="Appointments will appear here as your team books visits." /> : (
            <div className="h-[270px]" style={{ height: 270 }}><ResponsiveContainer width="100%" height="100%"><AreaChart data={trend}><defs><linearGradient id="apptFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#0f766e" stopOpacity={0.22} /><stop offset="100%" stopColor="#0f766e" stopOpacity={0} /></linearGradient></defs><CartesianGrid vertical={false} strokeDasharray="3 5" stroke="#dce5e9" /><XAxis dataKey="month" axisLine={false} tickLine={false} tick={{ fontSize: 11, fill: '#64748b' }} /><YAxis axisLine={false} tickLine={false} tick={{ fontSize: 11, fill: '#64748b' }} /><Tooltip contentStyle={{ borderRadius: 10, border: '1px solid #dbe4e8', fontSize: 12 }} /><Area type="monotone" dataKey="appointments" stroke="#0f766e" strokeWidth={2.25} fill="url(#apptFill)" /><Area type="monotone" dataKey="noShows" stroke="#d97706" strokeWidth={2} fill="transparent" /></AreaChart></ResponsiveContainer></div>
          )}
        </Panel>
        <Panel className="p-5 md:p-6">
          <div className="mb-5"><h2 className="text-sm font-bold text-[#0d2230] dark:text-slate-100">Schedule status</h2><p className="mt-0.5 text-xs text-slate-500">Current appointment mix</p></div>
          {!canViewAppointments ? <EmptyState title="Schedule metrics restricted" body="Your role does not include appointment reporting access." /> : appointments.isLoading ? <Loading /> : <AppointmentChart data={statuses} height={255} />}
        </Panel>
      </div>

      <div className="mt-5 grid gap-5 xl:grid-cols-[1.25fr_.75fr]">
        <Panel>
          <div className="flex items-center justify-between border-b border-slate-100 px-5 py-4 dark:border-slate-800"><div><h2 className="text-sm font-bold text-[#0d2230] dark:text-slate-100">Recent patient records</h2><p className="mt-0.5 text-xs text-slate-500">A preview of records in your accessible directory</p></div><Link to="/patients" className="text-xs font-semibold text-[#0f766e] hover:underline dark:text-teal-300">View patients →</Link></div>
          <div className="table-wrap">{patients.isLoading ? <Loading /> : patients.error ? <ErrorState message={(patients.error as Error).message} retry={() => void patients.refetch()} /> : <><table><thead><tr><th>Patient</th><th>MRN</th><th>Record</th></tr></thead><tbody>{patientRows.slice(0, 5).map((patient) => <tr key={patient.id}><td><div className="font-bold">{patient.first_name} {patient.last_name}</div><div className="text-[10px] text-slate-400">Patient #{patient.id}</div></td><td className="font-mono text-xs">{patient.mrn}</td><td><Badge tone="green">Active</Badge></td></tr>)}</tbody></table>{!patientRows.length && <EmptyState title="No patients yet" body="Add your first patient to get started." />}</>}</div>
        </Panel>
        <Panel className="p-5">
          <div className="mb-4 flex items-center gap-2"><div className="grid h-9 w-9 place-items-center rounded-xl bg-amber-50 text-amber-600 dark:bg-amber-950/40"><Activity size={17} /></div><div><h2 className="text-sm font-extrabold">AI risk intelligence</h2><p className="text-[10px] text-slate-400">Decision-support monitoring</p></div></div>
          <div className="space-y-3"><div className="rounded-xl border border-slate-100 p-3 dark:border-slate-800"><div className="flex items-center justify-between"><span className="text-xs font-bold">No-show prediction</span><Badge tone="blue">Available</Badge></div><p className="mt-1 text-[11px] leading-5 text-slate-400">Score eligible appointments and review elevated risk with the care team.</p></div><div className="rounded-xl border border-slate-100 p-3 dark:border-slate-800"><div className="flex items-center justify-between"><span className="text-xs font-bold">Readmission prediction</span><Badge tone="blue">Available</Badge></div><p className="mt-1 text-[11px] leading-5 text-slate-400">Use admission features and recorded observations to support discharge planning.</p></div></div>
          <p className="mt-4 text-[10px] leading-4 text-slate-400">Predictions use synthetic development data and are not validated for clinical use. Decision support only, not a diagnosis.</p>
        </Panel>
      </div>
      {isLoading && <div className="sr-only" aria-live="polite">Refreshing dashboard data</div>}
    </div>
  )
}

function KPI({ title, value, sub, icon: Icon, trend, tone }: { title: string; value: string; sub: string; icon: typeof Users; trend: string; tone: string }) {
  const backgrounds: Record<string, string> = {
    blue: 'bg-blue-50 text-blue-600 dark:bg-blue-950/40 dark:text-blue-300',
    mint: 'bg-emerald-50 text-emerald-600 dark:bg-emerald-950/40 dark:text-emerald-300',
    amber: 'bg-amber-50 text-amber-600 dark:bg-amber-950/40 dark:text-amber-300',
    violet: 'bg-violet-50 text-violet-600 dark:bg-violet-950/40 dark:text-violet-300',
  }
  return <div className="surface dashboard-stat"><div className="flex items-start justify-between"><div className="text-xs font-semibold text-slate-400">{title}</div><div className={`grid h-9 w-9 place-items-center rounded-xl ${backgrounds[tone] || backgrounds.blue}`}><Icon size={17} /></div></div><div className="mt-4 text-2xl font-extrabold tracking-tight">{value}</div><div className="mt-1 flex items-center justify-between gap-2"><span className="text-[10px] text-slate-400">{sub}</span><span className="text-[10px] font-bold text-slate-500">{trend}</span></div></div>
}


function RolePortal({ data }: { data: PortalData }) {
  const stats = data.stats || {}
  const links: Record<string, { label: string; href: string }> = {
    patient: { label: 'Open my health record', href: '/my-health' },
    doctor: { label: 'Open clinical workspace', href: '/clinical' },
    nurse: { label: 'Open clinical workspace', href: '/clinical' },
    reception: { label: 'Manage appointments', href: '/appointments' },
    admin: { label: 'Open administration', href: '/admin' },
    pharmacy: { label: 'Open pharmacy checkout', href: '/pharmacy' },
    lab: { label: 'Open diagnostics', href: '/diagnostics' },
    accounting: { label: 'Open billing ledger', href: '/billing' },
  }
  const action = links[data.portal] || links.patient
  const metricEntries = Object.entries(stats).slice(0, 4)
  return <section className="role-workspace mb-6">
    <div className="flex flex-wrap items-start justify-between gap-3"><div><div className="role-workspace-kicker">YOUR WORKSPACE</div><h2 className="role-workspace-title">{data.portal === 'patient' ? `Welcome, ${data.profile?.name || 'patient'}` : `${data.portal} workspace`}</h2><p className="role-workspace-description">The information below is scoped to your account and clinic role.</p></div><Link to={action.href} className="btn-primary">{action.label}</Link></div>
    {metricEntries.length > 0 && <div className="role-workspace-metrics mt-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">{metricEntries.map(([key,value]) => <div key={key} className="role-workspace-metric"><p className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">{key.replaceAll('_',' ')}</p><p className="mt-1 text-xl font-extrabold">{typeof value === 'number' && key.includes('amount') ? money(value) : value}</p></div>)}</div>}
    {data.portal === 'patient' && data.profile && <div className="mt-4 text-xs text-slate-500">Medical record number: <b className="font-mono">{data.profile.mrn}</b> · Your medical records are only visible to your authenticated patient account and authorized care staff.</div>}
    {data.portal === 'doctor' && data.appointments && <div className="mt-5 border-t border-blue-100 pt-4 dark:border-blue-900/40"><h3 className="mb-2 text-xs font-extrabold">Today's patient queue</h3><div className="grid gap-2 md:grid-cols-2">{data.appointments.slice(0,4).map(a=><div key={a.id} className="role-queue-item"><span className="min-w-0 truncate font-semibold">{a.patient_name || `Patient #${a.patient_id}`}</span><Badge tone={a.status==='checked_in'?'green':'amber'}>{a.status.replaceAll('_',' ')}</Badge></div>)}</div></div>}
    {data.portal === 'doctor' && data.weekly_schedule && <div className="mt-4 border-t border-blue-100 pt-4 dark:border-blue-900/40"><h3 className="mb-2 text-xs font-extrabold">My availability</h3>{data.weekly_schedule.length ? <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">{data.weekly_schedule.map((slot,i)=><div key={i} className="role-schedule-item"><b>{slot.weekday}</b><p className="mt-1 text-slate-500">{slot.starts_at}–{slot.ends_at} · {slot.slot_minutes} min slots</p></div>)}</div> : <p className="text-xs text-slate-500">No doctor schedule has been configured yet. Ask an administrator to assign your working hours.</p>}</div>}
    {data.portal === 'pharmacy' && data.low_stock && data.low_stock.length>0 && <div className="mt-5 border-t border-blue-100 pt-4 dark:border-blue-900/40"><h3 className="mb-2 text-xs font-extrabold">Reorder attention</h3><div className="flex flex-wrap gap-2">{data.low_stock.slice(0,5).map(x=><Badge key={x.id} tone="amber">{x.name}: {x.quantity} left</Badge>)}</div></div>}
    {data.portal === 'lab' && data.pending_tests && <div className="mt-5 text-xs text-slate-500">Pending lab items: {data.pending_tests.slice(0,5).map(x=>x.test).join(', ') || 'No tests in queue.'}</div>}
  </section>
}
