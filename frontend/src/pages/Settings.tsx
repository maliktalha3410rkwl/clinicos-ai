import { useEffect, useState, type ReactNode } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { BellRing, BrainCircuit, Building2, Clock3, Save } from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import { get, post } from '../lib/api'
import { ErrorState, Loading, PageTitle, Panel } from '../components/Primitives'
import { useToast } from '../components/ui/Toast'

type Setting = { id: number; key: string; value: unknown; updated_at: string }
type SettingValue = { key: string; value: unknown }

const defaults: Record<string, string> = {
  clinic_name: 'ClinicOS Demo Clinic',
  ml_threshold_medium: '0.35',
  ml_threshold_high: '0.70',
  default_slot_minutes: '30',
  reminder_hours_before: '24',
}

export default function Settings() {
  const queryClient = useQueryClient()
  const toast = useToast()
  const [values, setValues] = useState<Record<string, string>>(defaults)
  const [notice, setNotice] = useState('')
  const [noticeError, setNoticeError] = useState(false)

  const query = useQuery({ queryKey: ['clinic-settings'], queryFn: () => get<Setting[]>('/admin/settings') })
  useEffect(() => {
    if (!query.data) return
    const next: Record<string, string> = { ...defaults }
    for (const setting of query.data) {
      next[setting.key] = typeof setting.value === 'string' ? setting.value : String(setting.value ?? '')
    }
    setValues(next)
  }, [query.data])

  const mutation = useMutation({
    mutationFn: (items: SettingValue[]) => Promise.all(items.map((item) => post('/admin/settings', item))),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['clinic-settings'] })
      setNoticeError(false)
      setNotice('Settings saved successfully.')
      toast.push('Settings updated.', 'success')
    },
    onError: (error) => {
      setNoticeError(true)
      setNotice(error.message)
      toast.push(error.message, 'error')
    },
  })

  function save(keys: string[]) {
    const items: SettingValue[] = []
    for (const key of keys) {
      const raw = values[key]?.trim() ?? ''
      if (key.startsWith('ml_threshold_')) {
        const number = Number(raw)
        if (!Number.isFinite(number) || number <= 0 || number >= 1) {
          setNoticeError(true)
          setNotice('ML risk thresholds must be greater than 0 and less than 1.')
          return
        }
        items.push({ key, value: number })
      } else if (key === 'default_slot_minutes') {
        const number = Number(raw)
        if (!Number.isInteger(number) || number < 5 || number > 480) {
          setNoticeError(true)
          setNotice('Slot length must be a whole number between 5 and 480 minutes.')
          return
        }
        items.push({ key, value: number })
      } else if (key === 'reminder_hours_before') {
        const number = Number(raw)
        if (!Number.isInteger(number) || number < 1 || number > 720) {
          setNoticeError(true)
          setNotice('Reminder lead time must be between 1 and 720 hours.')
          return
        }
        items.push({ key, value: number })
      } else {
        if (!raw || raw.length > 100) {
          setNoticeError(true)
          setNotice('Clinic display name is required and must be 100 characters or fewer.')
          return
        }
        items.push({ key, value: raw })
      }
    }
    setNotice('')
    mutation.mutate(items)
  }

  return (
    <div className="space-y-5">
      <PageTitle eyebrow="Clinic configuration" title="Settings" description="Manage clinic-level workspace preferences, scheduling defaults and decision-support thresholds." />
      {query.isLoading ? <Loading /> : query.error ? <ErrorState message={(query.error as Error).message} retry={() => void query.refetch()} /> : (
        <div className="grid gap-5 xl:grid-cols-2">
          <SettingCard icon={Building2} title="Clinic profile" description="Clinic branding and identity settings.">
            <SettingInput label="Clinic display name" value={values.clinic_name || ''} onChange={(value) => setValues((state) => ({ ...state, clinic_name: value }))} />
            <button disabled={mutation.isPending} className="btn-primary mt-4" onClick={() => save(['clinic_name'])}><Save size={14} /> Save profile</button>
          </SettingCard>

          <SettingCard icon={BrainCircuit} title="AI model thresholds" description="Risk tier cutoffs for decision-support predictions. Models use synthetic data until clinically validated.">
            <SettingInput label="Medium risk threshold (0–1)" value={values.ml_threshold_medium || '0.35'} onChange={(value) => setValues((state) => ({ ...state, ml_threshold_medium: value }))} />
            <SettingInput label="High risk threshold (0–1)" value={values.ml_threshold_high || '0.70'} onChange={(value) => setValues((state) => ({ ...state, ml_threshold_high: value }))} />
            <button disabled={mutation.isPending} className="btn-primary mt-4" onClick={() => save(['ml_threshold_medium', 'ml_threshold_high'])}><Save size={14} /> Save thresholds</button>
          </SettingCard>

          <SettingCard icon={Clock3} title="Scheduling defaults" description="Default slot settings and reminder lead time. Doctor schedules and leaves remain authoritative.">
            <SettingInput label="Default slot length (5–480 minutes)" value={values.default_slot_minutes || '30'} onChange={(value) => setValues((state) => ({ ...state, default_slot_minutes: value }))} />
            <SettingInput label="Reminder lead time (1–720 hours)" value={values.reminder_hours_before || '24'} onChange={(value) => setValues((state) => ({ ...state, reminder_hours_before: value }))} />
            <button disabled={mutation.isPending} className="btn-primary mt-4" onClick={() => save(['default_slot_minutes', 'reminder_hours_before'])}><Save size={14} /> Save scheduling</button>
          </SettingCard>

          <SettingCard icon={BellRing} title="Notification operations" description="Notification templates and provider adapters are maintained by your system administrator.">
            <div className="rounded-xl border border-slate-200/80 bg-slate-50 p-3.5 text-xs leading-5 text-slate-600 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-300">
              Configure SMS and email provider credentials as deployment environment secrets. Never store provider API keys in clinic database settings.
            </div>
          </SettingCard>
        </div>
      )}
      {notice && (
        <div role="status" className={`rounded-xl border p-3 text-xs font-medium ${noticeError ? 'border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-900/30 dark:bg-rose-950/20 dark:text-rose-200' : 'border-teal-200 bg-teal-50 text-[#0f766e] dark:border-teal-900/30 dark:bg-teal-950/20 dark:text-teal-200'}`}>
          {notice}
        </div>
      )}
    </div>
  )
}

function SettingCard({ icon: Icon, title, description, children }: { icon: LucideIcon; title: string; description: string; children: ReactNode }) {
  return (
    <Panel className="p-5">
      <div className="mb-4 flex items-center gap-3">
        <div className="grid h-10 w-10 shrink-0 place-items-center rounded-xl border border-teal-200 bg-teal-50 text-[#0f766e] dark:border-teal-900/50 dark:bg-teal-950/40 dark:text-teal-300">
          <Icon size={18} />
        </div>
        <div>
          <h2 className="text-sm font-bold text-[#102b38] dark:text-slate-100">{title}</h2>
          <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">{description}</p>
        </div>
      </div>
      {children}
    </Panel>
  )
}

function SettingInput({ label, value, onChange }: { label: string; value: string; onChange: (value: string) => void }) {
  return <label className="mt-3 block text-xs font-semibold text-slate-700 dark:text-slate-300">{label}<input className="input mt-1.5" value={value} onChange={(event) => onChange(event.target.value)} /></label>
}
