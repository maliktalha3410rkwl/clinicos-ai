import { useEffect, useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Activity, ArchiveRestore, ArrowDown, ArrowUp, Building2, CalendarDays, CheckCheck,
  ChevronDown, ChevronRight, ClipboardList, Database, Download, Eye, FileClock, History,
  KeyRound, LayoutDashboard, LockKeyhole, MoreHorizontal, Plus, RefreshCw, Search, ShieldCheck,
  Trash2, Users, X, Pencil, Save, UserRoundCog,
} from 'lucide-react'
import { get, post, put, api, authenticatedFetch } from '../lib/api'
import { Area, AreaChart, Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { useAuth } from '../lib/auth'
import { Badge, EmptyState, ErrorState, Loading, PageTitle, Panel } from '../components/Primitives'

type Column = { name: string; type: string; nullable: boolean; primary_key: boolean; unique: boolean; foreign_keys: string[]; read_only: boolean }
type Resource = { resource: string; label: string; columns: Column[]; supports_soft_delete: boolean }
type ModelCatalog = { count: number; resources: Resource[] }
type Row = Record<string, unknown> & { id: number; deleted_at?: string | null }
type Matrix = {
  roles: { id: number; name: string }[]
  permissions: { id: number; resource: string; action: string; description: string }[]
  grants: { role_id: number; permission_id: number; enabled: boolean }[]
}
type AuditRow = Row & { action: string; table_name: string; record_id: string; user_id?: number; created_at?: string; before_json?: unknown; after_json?: unknown; ip_address?: string }
type BulkAction = 'soft_delete' | 'restore'
type AdminOverview = { stats: { patients: number; doctors: number; appointments_today: number; revenue_today: number; low_stock_medicines: number; pending_payments: number }; trends: { revenue: { date: string; amount: number }[]; appointments: { date: string; count: number }[] }; recent_activity: { id: number; action: string; resource: string; record_id: string; actor: string; created_at: string | null }[]; as_of: string }
type TabId = 'overview' | 'data' | 'permissions' | 'audit'
type Category = { name: string; description: string; icon: typeof Database; resources: string[] }

const PAGE_SIZE = 25
const ACTIONS = ['read', 'create', 'update', 'delete', 'export'] as const

const categories: Category[] = [
  { name: 'People & access', description: 'Users, roles and account security', icon: Users, resources: ['users', 'roles', 'user_roles', 'refresh_tokens', 'password_reset_tokens', 'login_history', 'permissions', 'role_permissions', 'impersonation_sessions'] },
  { name: 'Clinic & staff', description: 'Branches, departments and team setup', icon: Building2, resources: ['clinics', 'branches', 'departments', 'specializations', 'doctors', 'doctor_specializations', 'nurses', 'rooms_wards', 'staff_profiles', 'doctor_schedules', 'doctor_leaves', 'working_hours', 'holidays', 'system_settings', 'fee_schedules'] },
  { name: 'Patients', description: 'Demographics, insurance and medical history', icon: Users, resources: ['patients', 'patient_addresses', 'emergency_contacts', 'allergies_catalog', 'patient_allergies', 'insurance_policies', 'insurance_providers', 'medical_history', 'vaccinations', 'consent_records'] },
  { name: 'Appointments', description: 'Bookings, reminders and waiting lists', icon: CalendarDays, resources: ['appointment_types', 'appointments', 'appointment_status_history', 'waitlist', 'appointment_reminders'] },
  { name: 'Clinical & diagnostics', description: 'Encounters, observations, labs and imaging', icon: ClipboardList, resources: ['encounters', 'vital_signs', 'triage_assessments', 'discharge_summaries', 'lab_test_catalog', 'lab_orders', 'lab_order_items', 'lab_results', 'imaging_orders', 'diagnoses_icd10', 'clinical_notes', 'procedures', 'referrals', 'admissions', 'encounter_diagnoses'] },
  { name: 'Pharmacy & inventory', description: 'Medication, prescriptions and stock', icon: Activity, resources: ['medications', 'prescriptions', 'prescription_items', 'inventory_items', 'stock_movements', 'suppliers', 'sales', 'sale_items'] },
  { name: 'Billing & insurance', description: 'Invoices, payments and claims', icon: Building2, resources: ['invoices', 'invoice_items', 'payments', 'insurance_claims'] },
  { name: 'AI & risk', description: 'Model versions, predictions and alerts', icon: Activity, resources: ['ml_models', 'ml_model_versions', 'ml_prediction_requests', 'ml_prediction_results', 'feature_snapshots', 'risk_alerts', 'no_show_predictions', 'readmission_predictions'] },
  { name: 'Operations & communication', description: 'Subscriptions, notifications and audit', icon: FileClock, resources: ['subscription_plans', 'clinic_subscriptions', 'notifications', 'notification_templates', 'messages', 'audit_logs'] },
]

const tabs: { id: TabId; label: string; icon: typeof Database }[] = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard },
  { id: 'data', label: 'Data management', icon: Database },
  { id: 'permissions', label: 'Access control', icon: ShieldCheck },
  { id: 'audit', label: 'Audit activity', icon: History },
]

const DISPLAY_EXCLUDED = new Set(['hashed_password', 'token_hash', 'access_token', 'refresh_token'])

const ACTION_META: Record<(typeof ACTIONS)[number], { label: string; hint: string }> = {
  read: { label: 'View', hint: 'Can see and open records in this section' },
  create: { label: 'Add', hint: 'Can create new records' },
  update: { label: 'Edit', hint: 'Can modify existing records' },
  delete: { label: 'Delete', hint: 'High impact: can remove or archive records' },
  export: { label: 'Export', hint: 'Can download data as CSV' },
}

const ROLE_DESCRIPTIONS: Record<string, string> = {
  'Super Admin': 'Platform owner: full access across all clinics and system tools',
  Admin: 'Clinic manager: staff accounts, settings, data and reports',
  Doctor: 'Clinical care: own schedule, patient visits, prescriptions & labs',
  Nurse: 'Triage & care: vitals, clinical notes and ward/department queue',
  Receptionist: 'Front desk: register patients, book visits, check in & collect fees',
  Pharmacist: 'Pharmacy: medicine stock, prescription dispensing & POS checkout',
  'Lab Technician': 'Diagnostics: sample tracking, lab results & verification',
  Accountant: 'Finance: invoices, payments, revenue reports & pharmacy sales',
  Patient: 'Self-service: own visits, prescriptions, lab reports & bills only',
}

const RBAC_TABLE_GUIDE: Record<string, { title: string; summary: string; tip: string }> = {
  roles: {
    title: 'Roles = Job Titles',
    summary: 'Roles define the type of user in the clinic (such as Doctor, Nurse, Receptionist, or Patient).',
    tip: 'To edit what a role can do, use the Access control tab instead of editing raw rows.',
  },
  permissions: {
    title: 'Permissions = Individual Actions',
    summary: 'Each permission represents one action on one area of the app — for example, "View Patients" or "Add Prescriptions".',
    tip: 'You rarely need to edit these IDs directly. Toggle them visually in the Access control tab.',
  },
  role_permissions: {
    title: 'Role Permissions = Which Role Can Do What',
    summary: 'This table connects each Role (job title) to the Permissions (actions) it is allowed to perform.',
    tip: 'Instead of matching numeric IDs here, open Access control to check boxes by role.',
  },
  user_roles: {
    title: 'User Roles = Which Person Has Which Job Title',
    summary: 'This table links a User account (person) to one or more Roles (job titles).',
    tip: 'Open Access control → User access & assignments for a much easier checklist view.',
  },
}

const FRIENDLY_COLUMN_LABELS: Record<string, string> = {
  user_label: 'User account',
  role_name: 'Role (job title)',
  role_names: 'Assigned roles',
  permission_label: 'Permission (what they can do)',
  permission_action: 'Action',
  permission_resource: 'Area',
  friendly_name: 'Permission name',
  action_label: 'Action',
  is_active: 'Status',
  created_at: 'Created',
  updated_at: 'Updated',
}

function columnHeader(name: string) {
  return FRIENDLY_COLUMN_LABELS[name] || name.replaceAll('_', ' ')
}

export default function AdminConsole() {
  const { user, beginImpersonation } = useAuth()
  const queryClient = useQueryClient()
  const [tab, setTab] = useState<TabId>('overview')
  const [resource, setResource] = useState('patients')
  const [selected, setSelected] = useState<Row | null>(null)
  const [detail, setDetail] = useState<Row | null>(null)
  const [draft, setDraft] = useState<Record<string, unknown>>({})
  const [showEditor, setShowEditor] = useState(false)
  const [includeDeleted, setIncludeDeleted] = useState(false)
  const [search, setSearch] = useState('')
  const [notice, setNotice] = useState('')
  const [noticeError, setNoticeError] = useState(false)
  const [skip, setSkip] = useState(0)
  const [sortBy, setSortBy] = useState('id')
  const [direction, setDirection] = useState<'asc' | 'desc'>('desc')
  const [statusFilter, setStatusFilter] = useState('')
  const [accessSearch, setAccessSearch] = useState('')
  const [roleDrafts, setRoleDrafts] = useState<Record<number, number[]>>({})
  const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set())
  const [matrixRole, setMatrixRole] = useState(0)
  const [grants, setGrants] = useState<Set<number>>(new Set())
  const [openActionsId, setOpenActionsId] = useState<number | null>(null)
  const [permissionSearch, setPermissionSearch] = useState('')
  const [expandedPermissionCategories, setExpandedPermissionCategories] = useState<Set<string>>(new Set(['People & access']))
  const [expandedAccessUser, setExpandedAccessUser] = useState<number | null>(null)

  const isAdmin = !!user?.is_superuser || !!user?.roles?.some((role) => ['Admin', 'Super Admin'].includes(role))
  const isSuper = !!user?.is_superuser || !!user?.roles?.includes('Super Admin')

  const catalog = useQuery({ queryKey: ['admin-catalog'], queryFn: () => get<ModelCatalog>('/admin/models') })
  const model = catalog.data?.resources.find((item) => item.resource === resource)
  const visibleColumns = useMemo(
    () => model?.columns.filter((column) => !column.read_only && !['clinic_id', 'created_by_id'].includes(column.name) && !DISPLAY_EXCLUDED.has(column.name)) || [],
    [model],
  )
  const displayColumns = useMemo<Column[]>(() => {
    if (resource === 'users') {
      const selectedColumns = ['username', 'email', 'full_name', 'is_active']
        .map((name) => visibleColumns.find((column) => column.name === name))
        .filter((column): column is Column => !!column)
      const roleColumn: Column = { name: 'role_names', type: 'roles', nullable: true, primary_key: false, unique: false, foreign_keys: [], read_only: true }
      return [...selectedColumns.slice(0, 3), roleColumn, ...selectedColumns.slice(3)]
    }
    if (resource === 'user_roles') {
      return [
        { name: 'user_label', type: 'text', nullable: true, primary_key: false, unique: false, foreign_keys: [], read_only: true },
        { name: 'role_name', type: 'roles', nullable: true, primary_key: false, unique: false, foreign_keys: [], read_only: true },
        { name: 'created_at', type: 'datetime', nullable: true, primary_key: false, unique: false, foreign_keys: [], read_only: true },
      ]
    }
    if (resource === 'role_permissions') {
      return [
        { name: 'role_name', type: 'roles', nullable: true, primary_key: false, unique: false, foreign_keys: [], read_only: true },
        { name: 'permission_label', type: 'text', nullable: true, primary_key: false, unique: false, foreign_keys: [], read_only: true },
        { name: 'permission_action', type: 'text', nullable: true, primary_key: false, unique: false, foreign_keys: [], read_only: true },
      ]
    }
    if (resource === 'permissions') {
      return [
        { name: 'friendly_name', type: 'text', nullable: true, primary_key: false, unique: false, foreign_keys: [], read_only: true },
        { name: 'resource', type: 'text', nullable: true, primary_key: false, unique: false, foreign_keys: [], read_only: true },
        { name: 'action_label', type: 'text', nullable: true, primary_key: false, unique: false, foreign_keys: [], read_only: true },
        { name: 'description', type: 'text', nullable: true, primary_key: false, unique: false, foreign_keys: [], read_only: true },
      ]
    }
    return visibleColumns.slice(0, 5)
  }, [visibleColumns, resource])

  const rows = useQuery({
    queryKey: ['admin-resource', resource, search, includeDeleted, skip, sortBy, direction, statusFilter],
    queryFn: () => get<{ items: Row[]; skip: number; limit: number }>(
      `/admin/${resource}?skip=${skip}&limit=${PAGE_SIZE}&sort_by=${encodeURIComponent(sortBy)}&direction=${direction}${search ? `&search=${encodeURIComponent(search)}` : ''}${includeDeleted ? '&include_deleted=true' : ''}${statusFilter ? `&status=${encodeURIComponent(statusFilter)}` : ''}`,
    ),
    enabled: tab === 'data' && !!catalog.data,
  })
  const overview = useQuery({ queryKey: ['admin-overview'], queryFn: () => get<AdminOverview>('/admin/overview'), enabled: tab === 'overview', refetchInterval: 60_000 })
  const matrix = useQuery({ queryKey: ['permission-matrix'], queryFn: () => get<Matrix>('/admin/permissions/matrix'), enabled: tab === 'permissions' })
  const audits = useQuery({ queryKey: ['audit-logs'], queryFn: () => get<AuditRow[]>('/admin/audit-logs?limit=100'), enabled: tab === 'audit' || tab === 'overview' || tab === 'permissions' })
  const userDirectory = useQuery({
    queryKey: ['admin-user-directory'],
    queryFn: () => get<{ items: Row[]; skip: number; limit: number }>('/admin/users?skip=0&limit=200&sort_by=username&direction=asc'),
    enabled: tab === 'overview' || tab === 'permissions',
  })
  const detailRecord = useQuery({
    queryKey: ['admin-detail', resource, detail?.id],
    queryFn: () => get<Row>(`/admin/${resource}/${detail?.id}`),
    enabled: !!detail && tab === 'data',
  })
  useEffect(() => {
    if (!detail || tab !== 'data') return
    const priorOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    const onKeyDown = (event: KeyboardEvent) => { if (event.key === 'Escape') setDetail(null) }
    window.addEventListener('keydown', onKeyDown)
    return () => { document.body.style.overflow = priorOverflow; window.removeEventListener('keydown', onKeyDown) }
  }, [detail, tab])

  const permissionGroups = useMemo(() => {
    if (!matrix.data) return []
    const grouped = new Map<string, Matrix['permissions']>()
    for (const permission of matrix.data.permissions) {
      if (!permission.resource.toLowerCase().includes(permissionSearch.toLowerCase())) continue
      grouped.set(permission.resource, [...(grouped.get(permission.resource) || []), permission])
    }
    return [...grouped.entries()].sort(([a], [b]) => a.localeCompare(b))
  }, [matrix.data, permissionSearch])
  const permissionCategoryGroups = useMemo(() => {
    const byResource = new Map(permissionGroups)
    const used = new Set<string>()
    const grouped = categories.map((category) => {
      const resources = category.resources.map((resourceName) => {
        const permissions = byResource.get(resourceName) || []
        if (permissions.length) used.add(resourceName)
        return { resource: resourceName, permissions }
      }).filter((item) => item.permissions.length > 0)
      return { ...category, resources }
    }).filter((category) => category.resources.length > 0)
    const other = permissionGroups.filter(([resourceName]) => !used.has(resourceName))
    if (other.length) grouped.push({ name: 'Other resources', description: 'Additional permissions registered in the system', icon: Database, resources: other.map(([resource, permissions]) => ({ resource, permissions })) })
    return grouped
  }, [permissionGroups])

  function showNotice(message: string, isError = false) {
    setNotice(message)
    setNoticeError(isError)
  }
  function refreshRows() {
    void queryClient.invalidateQueries({ queryKey: ['admin-resource', resource] })
  }
  function changeResource(next: string) {
    setResource(next)
    setSelected(null)
    setDetail(null)
    setDraft({})
    setShowEditor(false)
    setSkip(0)
    setSelectedIds(new Set())
    setSortBy('id')
    setStatusFilter('')
    setTab('data')
  }
  function changeSearch(value: string) {
    setSearch(value)
    setSkip(0)
    setSelectedIds(new Set())
  }
  function startNew() {
    setSelected(null)
    setDraft({})
    setShowEditor(true)
  }
  function startEdit(row: Row) {
    setSelected(row)
    const copy = { ...row }
    for (const key of ['id', 'created_at', 'updated_at', 'deleted_at', 'clinic_id', 'created_by_id', 'role_names']) delete copy[key]
    setDraft(copy)
    setDetail(null)
    setShowEditor(true)
  }
  function changeField(key: string, value: unknown) {
    setDraft((current) => ({ ...current, [key]: value }))
  }
  function toggleRow(id: number, checked: boolean) {
    setSelectedIds((current) => {
      const next = new Set(current)
      if (checked) next.add(id)
      else next.delete(id)
      return next
    })
  }
  function togglePage(checked: boolean) {
    setSelectedIds((current) => {
      const next = new Set(current)
      for (const row of rows.data?.items || []) {
        if (checked) next.add(row.id)
        else next.delete(row.id)
      }
      return next
    })
  }
  function loadRoleGrants(roleId: number) {
    setMatrixRole(roleId)
    const ids = matrix.data?.grants.filter((grant) => grant.role_id === roleId && grant.enabled).map((grant) => grant.permission_id) || []
    setGrants(new Set(ids))
    setExpandedPermissionCategories(new Set(permissionCategoryGroups.slice(0, 1).map((group) => group.name)))
  }

  useEffect(() => {
    if (!matrix.data || matrixRole !== 0) return
    const adminRole = matrix.data.roles.find((role) => role.name === 'Admin')
    if (adminRole) loadRoleGrants(adminRole.id)
  }, [matrix.data, matrixRole])
  function setAllPermissions(enabled: boolean) {
    setGrants(new Set(enabled ? (matrix.data?.permissions.map((permission) => permission.id) || []) : []))
  }
  function toggleResourcePermissions(resourceName: string, enabled: boolean) {
    const ids = matrix.data?.permissions.filter((permission) => permission.resource === resourceName).map((permission) => permission.id) || []
    setGrants((current) => {
      const next = new Set(current)
      ids.forEach((id) => enabled ? next.add(id) : next.delete(id))
      return next
    })
  }
  function togglePermissionCategory(categoryName: string, enabled: boolean) {
    const category = permissionCategoryGroups.find((item) => item.name === categoryName)
    const ids = category?.resources.flatMap((item) => item.permissions.map((permission) => permission.id)) || []
    setGrants((current) => {
      const next = new Set(current)
      ids.forEach((id) => enabled ? next.add(id) : next.delete(id))
      return next
    })
  }
  function togglePermissionCategoryOpen(categoryName: string) {
    setExpandedPermissionCategories((current) => {
      const next = new Set(current)
      next.has(categoryName) ? next.delete(categoryName) : next.add(categoryName)
      return next
    })
  }
  function assignedRoleIds(account: Row) {
    const names = Array.isArray(account.role_names) ? account.role_names.map(String) : []
    return matrix.data?.roles.filter((role) => names.includes(role.name)).map((role) => role.id) || []
  }
  function accountRoleDraft(account: Row) {
    return roleDrafts[account.id] ?? assignedRoleIds(account)
  }
  function toggleAccountRole(account: Row, roleId: number, enabled: boolean) {
    const current = accountRoleDraft(account)
    const next = enabled ? [...new Set([...current, roleId])] : current.filter((id) => id !== roleId)
    setRoleDrafts((drafts) => ({ ...drafts, [account.id]: next }))
  }

  function serializeDraft() {
    const payload = { ...draft }
    for (const column of visibleColumns) {
      if (column.type.toLowerCase().includes('json') && typeof payload[column.name] === 'string') {
        const raw = (payload[column.name] as string).trim()
        try { payload[column.name] = raw ? JSON.parse(raw) as unknown : null }
        catch { throw new Error(`${column.name.replaceAll('_', ' ')} must contain valid JSON.`) }
      }
    }
    return payload
  }

  const createMutation = useMutation({
    mutationFn: () => post<Row>(`/admin/${resource}`, serializeDraft()),
    onSuccess: () => { refreshRows(); setShowEditor(false); showNotice('Record created successfully.') },
    onError: (error) => showNotice(error.message, true),
  })
  const updateMutation = useMutation({
    mutationFn: () => {
      if (!selected) throw new Error('Select a record to update.')
      return api<Row>(`/admin/${resource}/${selected.id}`, { method: 'PATCH', body: JSON.stringify(serializeDraft()) })
    },
    onSuccess: () => { refreshRows(); setShowEditor(false); showNotice('Record updated. The change is recorded in the audit trail.') },
    onError: (error) => showNotice(error.message, true),
  })
  const deleteMutation = useMutation({
    mutationFn: (id: number) => api<void>(`/admin/${resource}/${id}`, { method: 'DELETE' }),
    onSuccess: () => { refreshRows(); setDetail(null); showNotice('Record moved to deleted records. You can restore it later.') },
    onError: (error) => showNotice(error.message, true),
  })
  const restoreMutation = useMutation({
    mutationFn: (id: number) => post(`/admin/${resource}/${id}/restore`, {}),
    onSuccess: () => { refreshRows(); setDetail(null); showNotice('Record restored successfully.') },
    onError: (error) => showNotice(error.message, true),
  })
  const bulkMutation = useMutation({
    mutationFn: ({ action, ids }: { action: BulkAction; ids: number[] }) => post<{ updated: number }>(`/admin/${resource}/bulk`, { action, ids }),
    onSuccess: (result) => { setSelectedIds(new Set()); refreshRows(); showNotice(`${result.updated} record(s) updated successfully.`) },
    onError: (error) => showNotice(error.message, true),
  })
  const saveMatrix = useMutation({
    mutationFn: () => put('/admin/permissions/matrix', { role_id: matrixRole, permission_ids: [...grants] }),
    onSuccess: () => { void queryClient.invalidateQueries({ queryKey: ['permission-matrix'] }); void queryClient.invalidateQueries({ queryKey: ['audit-logs'] }); showNotice('Role permissions saved successfully.') },
    onError: (error) => showNotice(error.message, true),
  })
  const saveUserRoles = useMutation({
    mutationFn: ({ id, role_ids }: { id: number; role_ids: number[] }) => put(`/admin/users/${id}/roles`, { role_ids }),
    onSuccess: (_result, variables) => {
      setRoleDrafts((current) => { const next = { ...current }; delete next[variables.id]; return next })
      setExpandedAccessUser(null)
      void queryClient.invalidateQueries({ queryKey: ['admin-user-directory'] })
      void queryClient.invalidateQueries({ queryKey: ['audit-logs'] })
      showNotice('User roles updated and recorded in the audit trail.')
    },
    onError: (error) => showNotice(error.message, true),
  })
  const changeUserStatus = useMutation({
    mutationFn: ({ id, is_active }: { id: number; is_active: boolean }) => api(`/admin/users/${id}/status`, { method: 'PATCH', body: JSON.stringify({ is_active }) }),
    onSuccess: () => { void queryClient.invalidateQueries({ queryKey: ['admin-user-directory'] }); void queryClient.invalidateQueries({ queryKey: ['audit-logs'] }); showNotice('Account status updated; active sessions were revoked when deactivated.') },
    onError: (error) => showNotice(error.message, true),
  })

  async function runBulk(action: BulkAction) {
    const ids = [...selectedIds]
    if (!ids.length) return
    if (action === 'soft_delete' && !window.confirm(`Move ${ids.length} selected record(s) to deleted records?`)) return
    bulkMutation.mutate({ action, ids })
  }
  async function hardDelete(id: number) {
    if (!window.confirm('Permanently delete this record? This cannot be undone and may be blocked by related records.')) return
    try {
      await api(`/admin/${resource}/${id}/permanent?confirm=true`, { method: 'DELETE' })
      refreshRows()
      showNotice('Record permanently deleted.')
    } catch (error) {
      showNotice(error instanceof Error ? error.message : 'Permanent delete failed.', true)
    }
  }
  async function resetPassword(id: number) {
    const password = window.prompt('Enter a temporary password (at least 10 characters). The user must change it after sign-in.')
    if (!password) return
    if (password.length < 10) return showNotice('Password must contain at least 10 characters.', true)
    try {
      await post(`/admin/users/${id}/reset-password`, { new_password: password })
      showNotice('Password reset; active sessions were revoked.')
    } catch (error) {
      showNotice(error instanceof Error ? error.message : 'Password reset failed.', true)
    }
  }
  async function forceLogout(id: number) {
    if (!window.confirm('Revoke all active sessions for this user?')) return
    try {
      const result = await post<{ revoked_sessions: number }>(`/admin/users/${id}/force-logout`, {})
      showNotice(`User signed out. ${result.revoked_sessions} active session(s) revoked.`)
    } catch (error) {
      showNotice(error instanceof Error ? error.message : 'Force logout failed.', true)
    }
  }
  async function impersonate(id: number) {
    const reason = window.prompt('Document the support reason for this impersonation (minimum 8 characters).')
    if (!reason || reason.trim().length < 8) return showNotice('A reason of at least 8 characters is required.', true)
    try {
      const result = await post<{ access_token: string; session_id: number }>(`/admin/users/${id}/impersonate`, { reason: reason.trim() })
      await beginImpersonation(result.access_token, result.session_id)
    } catch (error) {
      showNotice(error instanceof Error ? error.message : 'Unable to start impersonation.', true)
    }
  }
  async function downloadCsv() {
    try {
      const response = await authenticatedFetch(`/admin/${resource}/export.csv`)
      if (!response.ok) throw new Error(`CSV export failed (${response.status}).`)
      const blob = await response.blob()
      const objectUrl = URL.createObjectURL(blob)
      const anchor = document.createElement('a')
      anchor.href = objectUrl
      anchor.download = `${resource}.csv`
      document.body.appendChild(anchor)
      anchor.click()
      anchor.remove()
      window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000)
      showNotice(`${model?.label || resource} CSV export started.`)
    } catch (error) {
      showNotice(error instanceof Error ? error.message : 'CSV export failed.', true)
    }
  }

  const pageRows = rows.data?.items || []
  const allPageSelected = pageRows.length > 0 && pageRows.every((row) => selectedIds.has(row.id))
  const resourceGroups = useMemo(() => {
    const available = catalog.data?.resources || []
    const mapped = new Set(categories.flatMap((category) => category.resources))
    const groups = categories.map((category) => ({
      name: category.name,
      resources: available.filter((item) => category.resources.includes(item.resource)),
    })).filter((group) => group.resources.length > 0)
    const extra = available.filter((item) => !mapped.has(item.resource))
    if (extra.length) groups.push({ name: 'Other resources', resources: extra })
    return groups
  }, [catalog.data])
  const activeResourceGroup = resourceGroups.find((group) => group.resources.some((item) => item.resource === resource)) || resourceGroups[0]

  return (
    <div className="admin-console min-w-0 w-full max-w-full space-y-6">
      <PageTitle
        eyebrow="Administration workspace"
        title="Admin console"
        description="A single place to manage clinic records, staff access, system activity and data controls."
        action={<div className="flex items-center gap-2"><Badge tone="green">Administrator access</Badge><Badge tone="blue">{catalog.data?.count ?? '…'} resources</Badge></div>}
      />

      <div className="admin-tabs" role="tablist" aria-label="Administration sections">
        {tabs.map((item) => <button key={item.id} role="tab" aria-selected={tab === item.id} onClick={() => setTab(item.id)} className={`admin-tab ${tab === item.id ? 'active' : ''}`}><item.icon size={16} />{item.label}</button>)}
      </div>

      {notice && <div role="status" className={`flex items-center justify-between gap-3 rounded-xl border px-4 py-3 text-sm ${noticeError ? 'border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-900/40 dark:bg-rose-950/30 dark:text-rose-200' : 'border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-900/40 dark:bg-emerald-950/30 dark:text-emerald-200'}`}>{notice}<button aria-label="Dismiss message" onClick={() => setNotice('')}><X size={16} /></button></div>}

      {tab === 'overview' && (
        <div className="space-y-6">
          {overview.isLoading ? <Loading /> : overview.error ? <ErrorState message={(overview.error as Error).message} retry={() => void overview.refetch()} /> : <>
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
              <MetricCard icon={Users} label="Patients" value={overview.data?.stats.patients ?? 0} detail="Active clinic records" />
              <MetricCard icon={UserRoundCog} label="Doctors" value={overview.data?.stats.doctors ?? 0} detail="Accepting appointments" />
              <MetricCard icon={CalendarDays} label="Appointments today" value={overview.data?.stats.appointments_today ?? 0} detail="Scheduled for today" />
              <MetricCard icon={Building2} label="Revenue today" value={`PKR ${Number(overview.data?.stats.revenue_today ?? 0).toLocaleString('en-PK')}`} detail="Posted payments only" />
              <MetricCard icon={Activity} label="Low-stock medicines" value={overview.data?.stats.low_stock_medicines ?? 0} detail="At or below reorder level" tone={(overview.data?.stats.low_stock_medicines ?? 0) > 0 ? 'amber' : 'blue'} />
              <MetricCard icon={FileClock} label="Pending payments" value={overview.data?.stats.pending_payments ?? 0} detail="Invoices with an outstanding balance" tone={(overview.data?.stats.pending_payments ?? 0) > 0 ? 'amber' : 'blue'} />
            </div>
            <div className="grid gap-4 xl:grid-cols-2">
              <Panel className="p-5"><div className="mb-3"><h3 className="text-sm font-bold text-[#0d2230] dark:text-slate-100">Revenue trend</h3><p className="text-xs text-slate-500">Last seven days · posted payments</p></div><div className="h-56"><ResponsiveContainer width="100%" height="100%"><AreaChart data={overview.data?.trends.revenue || []}><defs><linearGradient id="adminRevenueFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#0f766e" stopOpacity={0.22}/><stop offset="95%" stopColor="#0f766e" stopOpacity={0.01}/></linearGradient></defs><CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#dce5e9"/><XAxis dataKey="date" tickFormatter={(v) => String(v).slice(5)} tick={{ fontSize: 11, fill: '#64748b' }} axisLine={false} tickLine={false}/><YAxis tick={{ fontSize: 11, fill: '#64748b' }} width={48} axisLine={false} tickLine={false}/><Tooltip contentStyle={{ borderRadius: 10, border: '1px solid #dbe4e8', fontSize: 12 }} formatter={(value) => [`PKR ${Number(value).toLocaleString('en-PK')}`, 'Revenue']}/><Area type="monotone" dataKey="amount" stroke="#0f766e" fill="url(#adminRevenueFill)" strokeWidth={2.25}/></AreaChart></ResponsiveContainer></div></Panel>
              <Panel className="p-5"><div className="mb-3"><h3 className="text-sm font-bold text-[#0d2230] dark:text-slate-100">Appointment volume</h3><p className="text-xs text-slate-500">Last seven days</p></div><div className="h-56"><ResponsiveContainer width="100%" height="100%"><BarChart data={overview.data?.trends.appointments || []}><CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#dce5e9"/><XAxis dataKey="date" tickFormatter={(v) => String(v).slice(5)} tick={{ fontSize: 11, fill: '#64748b' }} axisLine={false} tickLine={false}/><YAxis allowDecimals={false} tick={{ fontSize: 11, fill: '#64748b' }} width={32} axisLine={false} tickLine={false}/><Tooltip contentStyle={{ borderRadius: 10, border: '1px solid #dbe4e8', fontSize: 12 }}/><Bar dataKey="count" name="Appointments" fill="#0d2230" radius={[5,5,0,0]}/></BarChart></ResponsiveContainer></div></Panel>
            </div>
            <Panel className="overflow-hidden"><div className="border-b border-slate-100 p-5 dark:border-slate-800"><h3 className="text-sm font-extrabold">Recent activity</h3><p className="mt-1 text-xs text-slate-500">Latest recorded administrative changes</p></div>{overview.data?.recent_activity.length ? <div className="divide-y divide-slate-100 dark:divide-slate-800">{overview.data.recent_activity.map((event) => <div key={event.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-3"><div className="min-w-0"><div className="text-sm font-semibold">{event.action.replaceAll('_', ' ')} · {event.resource.replaceAll('_', ' ')} #{event.record_id}</div><div className="text-xs text-slate-500">By {event.actor}</div></div><span className="text-xs text-slate-400">{formatDate(event.created_at || undefined)}</span></div>)}</div> : <EmptyState title="No activity recorded yet" body="Admin actions will appear here after they are performed."/>}</Panel>
          </>}

          <Panel className="p-5 md:p-6">
            <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
              <div><div className="text-xs font-bold uppercase tracking-[.16em] text-blue-600">Start here</div><h2 className="mt-1 text-lg font-extrabold">What would you like to manage?</h2><p className="mt-1 text-sm text-slate-500 dark:text-slate-400">Choose a clear area instead of searching through all database tables.</p></div>
              <button className="btn-secondary" onClick={() => setTab('data')}><Search size={15} /> Browse all resources</button>
            </div>
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
              {categories.map((category) => {
                const Icon = category.icon
                const count = (catalog.data?.resources || []).filter((item) => category.resources.includes(item.resource)).length
                return <button key={category.name} onClick={() => { const first = catalog.data?.resources.find((item) => category.resources.includes(item.resource)); if (first) changeResource(first.resource); else setTab('data') }} className="admin-launch-card group text-left">
                  <div className="flex items-start justify-between gap-3"><div className="grid h-10 w-10 place-items-center rounded-xl bg-blue-50 text-blue-600 dark:bg-blue-950/50 dark:text-blue-300"><Icon size={19} /></div><span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-bold text-slate-500 dark:bg-slate-800">{count} tables</span></div>
                  <div className="mt-4 text-sm font-extrabold">{category.name}</div><p className="mt-1 min-h-10 text-xs leading-5 text-slate-500 dark:text-slate-400">{category.description}</p>
                  <div className="mt-3 inline-flex items-center gap-1 text-xs font-bold text-blue-600 group-hover:gap-2 dark:text-blue-300">Open section <ChevronRight size={14} /></div>
                </button>
              })}
            </div>
          </Panel>

          <div className="grid gap-4 lg:grid-cols-[1.2fr_.8fr]">
            <Panel className="p-5">
              <div className="flex items-center gap-3"><div className="grid h-10 w-10 place-items-center rounded-xl bg-violet-50 text-violet-600 dark:bg-violet-950/40 dark:text-violet-300"><LockKeyhole size={18} /></div><div><h3 className="text-sm font-extrabold">Administrator access</h3><p className="text-xs text-slate-500 dark:text-slate-400">Signed in as {user?.full_name || user?.username}</p></div></div>
              <p className="mt-4 text-sm leading-6 text-slate-600 dark:text-slate-300">Use Access control to manage permissions for each role. The Admin role is configured for full resource permissions; platform-only actions such as user impersonation remain restricted to Super Admin.</p>
              <button className="btn-secondary mt-4" onClick={() => setTab('permissions')}><ShieldCheck size={15} /> Review role permissions</button>
            </Panel>
            <Panel className="p-5">
              <div className="flex items-center gap-3"><div className="grid h-10 w-10 place-items-center rounded-xl bg-emerald-50 text-emerald-600 dark:bg-emerald-950/40 dark:text-emerald-300"><History size={18} /></div><div><h3 className="text-sm font-extrabold">Keep changes traceable</h3><p className="text-xs text-slate-500 dark:text-slate-400">Every important admin action is audited</p></div></div>
              <p className="mt-4 text-sm leading-6 text-slate-600 dark:text-slate-300">Record edits, deletions, restores, password resets and impersonation events can be reviewed from the audit activity screen.</p>
              <button className="btn-secondary mt-4" onClick={() => setTab('audit')}><FileClock size={15} /> Review audit trail</button>
            </Panel>
          </div>

          <Panel className="overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 p-5 dark:border-slate-800">
              <div><div className="text-xs font-bold uppercase tracking-[.15em] text-blue-600">People directory</div><h2 className="mt-1 text-base font-extrabold">Clinic user accounts</h2><p className="mt-1 text-xs text-slate-500 dark:text-slate-400">Find doctors, nurses, reception, pharmacy, laboratory, finance and patient portal accounts.</p></div>
              <button className="btn-secondary" onClick={() => changeResource('users')}><Users size={14} /> Open user management</button>
            </div>
            {userDirectory.isLoading ? <Loading /> : userDirectory.error ? <div className="p-5"><ErrorState message={(userDirectory.error as Error).message} retry={() => void userDirectory.refetch()} /></div> : userDirectory.data?.items.length ? <>
              <div className="grid gap-2 border-b border-slate-100 bg-slate-50/70 p-4 dark:border-slate-800 dark:bg-slate-900/40 sm:grid-cols-2 xl:grid-cols-4">
                {['Admin', 'Doctor', 'Nurse', 'Receptionist', 'Pharmacist', 'Lab Technician', 'Accountant', 'Patient'].map((roleName) => {
                  const count = userDirectory.data.items.filter((account) => Array.isArray(account.role_names) && account.role_names.includes(roleName)).length
                  return <div key={roleName} className="flex items-center justify-between rounded-xl border border-slate-200 bg-white px-3 py-2 dark:border-slate-700 dark:bg-slate-900"><span className="text-xs font-semibold text-slate-600 dark:text-slate-300">{roleName}</span><span className="text-sm font-extrabold">{count}</span></div>
                })}
              </div>
              <div className="divide-y divide-slate-100 dark:divide-slate-800">
                {userDirectory.data.items.slice(0, 8).map((account) => <div key={account.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-3"><div className="min-w-0"><div className="truncate text-sm font-bold">{String(account.full_name || account.username)}</div><div className="truncate text-xs text-slate-500">@{String(account.username)} · {String(account.email || '')}</div></div><div className="flex flex-wrap gap-1">{(Array.isArray(account.role_names) ? account.role_names : []).map((roleName) => <Badge key={String(roleName)} tone={String(roleName) === 'Admin' || String(roleName) === 'Super Admin' ? 'blue' : 'slate'}>{String(roleName)}</Badge>)}</div></div>)}
              </div>
            </> : <EmptyState title="No user accounts found" body="Run the demo seed command to add example accounts for each clinic role, or create accounts from user management." />}
          </Panel>
        </div>
      )}

      {tab === 'data' && (
        <div className="admin-data-page min-w-0 space-y-4">
          <section className="admin-data-page-heading">
            <div className="flex min-w-0 items-center gap-3">
              <span className="admin-section-icon"><Database size={19}/></span>
              <div className="min-w-0">
                <div className="admin-eyebrow">RECORDS & OPERATIONS</div>
                <h2 className="mt-1 text-lg font-extrabold tracking-tight">Data management</h2>
                <p className="mt-1 text-xs leading-5 text-slate-500 dark:text-slate-400">Choose a data area and table, then search, review and manage records in the same workspace.</p>
              </div>
            </div>
            <div className="admin-data-heading-stats">
              <div><span>Available tables</span><strong>{catalog.data?.count ?? '—'}</strong></div>
              <div><span>Visible records</span><strong>{pageRows.length}</strong></div>
              <div><span>Selected</span><strong>{selectedIds.size}</strong></div>
            </div>
          </section>

          <Panel className="admin-data-workspace min-w-0 overflow-hidden">
            <div className="admin-data-workspace-head">
              <div className="admin-data-current-resource">
                <span className="admin-section-icon"><Database size={18}/></span>
                <div className="min-w-0">
                  <div className="admin-eyebrow">CURRENT DATASET</div>
                  <h3 className="mt-1 truncate text-base font-extrabold">{model?.label || 'Loading resources'}</h3>
                  <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">{activeResourceGroup?.name || 'Clinic records'} · {model?.columns.length ?? 0} fields</p>
                </div>
              </div>

              <div className="admin-data-resource-switcher">
                <label>
                  <span>Data area</span>
                  <select className="input" value={activeResourceGroup?.name || ''} onChange={(event) => {
                    const nextGroup = resourceGroups.find((group) => group.name === event.target.value)
                    const first = nextGroup?.resources[0]
                    if (first) changeResource(first.resource)
                  }} aria-label="Choose data area">
                    {resourceGroups.map((group) => <option key={group.name} value={group.name}>{group.name}</option>)}
                  </select>
                </label>
                <label>
                  <span>Table</span>
                  <select className="input" value={resource} onChange={(event) => changeResource(event.target.value)} aria-label="Choose data table">
                    {(activeResourceGroup?.resources || []).map((item) => <option key={item.resource} value={item.resource}>{item.label}</option>)}
                  </select>
                </label>
              </div>

              <div className="admin-data-primary-actions">
                <button onClick={() => void downloadCsv()} className="btn-secondary" disabled={!model || rows.isFetching}><Download size={15}/> Export CSV</button>
                <button onClick={startNew} disabled={!isAdmin || !model} className="btn-primary disabled:cursor-not-allowed disabled:opacity-50"><Plus size={15}/> Add record</button>
              </div>
            </div>

            {RBAC_TABLE_GUIDE[resource] && (
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-teal-200/80 bg-teal-50/70 px-5 py-3.5 text-xs dark:border-teal-900/50 dark:bg-teal-950/30">
                <div className="min-w-0 max-w-3xl">
                  <div className="font-bold text-[#102b38] dark:text-teal-200">{RBAC_TABLE_GUIDE[resource].title}</div>
                  <p className="mt-0.5 text-slate-700 dark:text-slate-300">{RBAC_TABLE_GUIDE[resource].summary} <span className="font-medium text-[#0f766e] dark:text-teal-300">{RBAC_TABLE_GUIDE[resource].tip}</span></p>
                </div>
                <button type="button" onClick={() => setTab('permissions')} className="btn-primary shrink-0">
                  <ShieldCheck size={14}/> Open Access control
                </button>
              </div>
            )}

            <div className="admin-data-filterbar">
              <div className="admin-data-search">
                <Search size={16}/>
                <input className="input" placeholder={`Search ${model?.label.toLowerCase() || 'records'}…`} value={search} onChange={(event) => changeSearch(event.target.value)} aria-label="Search records" />
              </div>
              <label className="admin-data-filter-field"><span>Sort field</span>
                <select className="input" value={sortBy} onChange={(event) => { setSortBy(event.target.value); setSkip(0) }} aria-label="Sort records by">
                  <option value="id">ID</option>
                  {model?.columns.filter((column) => !DISPLAY_EXCLUDED.has(column.name) && !column.name.includes('password') && !column.name.includes('token_hash')).map((column) => <option key={column.name} value={column.name}>{column.name.replaceAll('_', ' ')}</option>)}
                </select>
              </label>
              <label className="admin-data-filter-field"><span>Order</span>
                <select className="input" value={direction} onChange={(event) => { setDirection(event.target.value as 'asc' | 'desc'); setSkip(0) }} aria-label="Sort order"><option value="desc">Newest first</option><option value="asc">Oldest first</option></select>
              </label>
              {model?.columns.some((column) => column.name === 'status') && <label className="admin-data-filter-field"><span>Status</span>
                <select className="input" value={statusFilter} onChange={(event) => { setStatusFilter(event.target.value); setSkip(0) }} aria-label="Filter by status"><option value="">All statuses</option>{['scheduled','confirmed','checked_in','completed','cancelled','no_show','paid','partial','unpaid','active','inactive','pending','dispensed'].map((value) => <option key={value} value={value}>{value.replaceAll('_', ' ')}</option>)}</select>
              </label>}
              <label className="admin-data-deleted-toggle"><input type="checkbox" checked={includeDeleted} onChange={(event) => { setIncludeDeleted(event.target.checked); setSkip(0); setSelectedIds(new Set()) }} /> <span>Include deleted</span></label>
            </div>

            {selectedIds.size > 0 && <div className="flex flex-wrap items-center gap-2 border-b border-blue-100 bg-blue-50/70 px-5 py-3 dark:border-blue-900/40 dark:bg-blue-950/20">
              <span className="mr-2 text-xs font-bold text-blue-800 dark:text-blue-200">{selectedIds.size} selected</span>
              <button disabled={bulkMutation.isPending} onClick={() => void runBulk('soft_delete')} className="rounded-lg border border-rose-200 bg-white px-3 py-2 text-xs font-bold text-rose-600 disabled:opacity-50 dark:border-rose-900/50 dark:bg-slate-900"><Trash2 size={13} className="mr-1 inline"/>Delete selected</button>
              <button disabled={bulkMutation.isPending} onClick={() => void runBulk('restore')} className="rounded-lg border border-emerald-200 bg-white px-3 py-2 text-xs font-bold text-emerald-700 disabled:opacity-50 dark:border-emerald-900/50 dark:bg-slate-900"><ArchiveRestore size={13} className="mr-1 inline"/>Restore selected</button>
              <button onClick={() => setSelectedIds(new Set())} className="ml-auto text-xs font-semibold text-slate-500">Clear selection</button>
            </div>}

            {rows.isLoading ? <div className="p-8"><Loading/></div> : rows.error ? <div className="p-5"><ErrorState message={(rows.error as Error).message} retry={() => void rows.refetch()}/></div> : pageRows.length ? (
              <>
                <div className="table-wrap admin-table-wrap">
                  <table className="admin-table">
                    <thead><tr><th className="w-10"><input aria-label="Select all visible records" type="checkbox" checked={allPageSelected} onChange={(event) => togglePage(event.target.checked)}/></th><th>ID</th>{displayColumns.map((column) => <th key={column.name}>{columnHeader(column.name)}</th>)}<th className="text-right">Manage</th></tr></thead>
                    <tbody>{pageRows.map((row) => (
                      <tr key={row.id} tabIndex={0} role="button" aria-label={`Open details for ${model?.label || 'record'} ${row.id}`} onClick={(event) => { const target = event.target as HTMLElement; if (!target.closest('button,input,a,[role=menu]')) setDetail(row) }} onKeyDown={(event) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); setDetail(row) } }} className={`cursor-pointer transition-colors hover:bg-blue-50/70 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-blue-500 dark:hover:bg-blue-950/20 ${row.deleted_at ? 'opacity-60' : ''}`}>
                        <td><input aria-label={`Select record ${row.id}`} type="checkbox" checked={selectedIds.has(row.id)} onChange={(event) => toggleRow(row.id, event.target.checked)}/></td>
                        <td className="font-mono text-xs text-slate-400">#{row.id}</td>
                        {displayColumns.map((column) => <td key={column.name} className="max-w-[260px]">{column.name === 'role_names' ? <div className="flex max-w-[220px] flex-wrap gap-1">{(Array.isArray(row.role_names) ? row.role_names : []).map((roleName) => <Badge key={String(roleName)} tone={String(roleName) === 'Admin' || String(roleName) === 'Super Admin' ? 'blue' : 'slate'}>{String(roleName)}</Badge>)}</div> : column.name === 'role_name' ? <Badge tone={String(row[column.name]) === 'Admin' || String(row[column.name]) === 'Super Admin' ? 'blue' : 'teal'}>{String(row[column.name] || '—')}</Badge> : column.name === 'action_label' || column.name === 'permission_action' ? <Badge tone={String(row[column.name]) === 'Delete' ? 'rose' : String(row[column.name]) === 'View' ? 'slate' : 'blue'}>{String(row[column.name] || '—')}</Badge> : column.name === 'is_active' ? <Badge tone={row[column.name] ? 'green' : 'rose'}>{row[column.name] ? 'Active' : 'Inactive'}</Badge> : column.name === 'created_at' ? <span className="text-xs text-slate-500">{formatDate(row[column.name] ? String(row[column.name]) : undefined)}</span> : <span className="block max-w-[240px] truncate font-medium">{formatCell(row[column.name])}</span>}</td>)}
                        <td><div className="flex items-center justify-end gap-1.5 whitespace-nowrap">
                          <button onClick={() => setDetail(row)} className="admin-icon-action" title="View details" aria-label={`View record ${row.id}`}><Eye size={15}/></button>
                          <button onClick={() => startEdit(row)} className="admin-icon-action primary" title="Edit record" aria-label={`Edit record ${row.id}`}><Pencil size={15}/></button>
                          {row.deleted_at ? <button onClick={() => restoreMutation.mutate(row.id)} className="admin-icon-action success" title="Restore record" aria-label={`Restore record ${row.id}`}><ArchiveRestore size={15}/></button> : <button onClick={() => deleteMutation.mutate(row.id)} className="admin-icon-action danger" title="Move to deleted records" aria-label={`Delete record ${row.id}`}><Trash2 size={15}/></button>}
                          <div className="relative"><button onClick={() => setOpenActionsId(openActionsId === row.id ? null : row.id)} className="admin-icon-action" aria-label={`More actions for record ${row.id}`} title="More actions"><MoreHorizontal size={16}/></button>
                            {openActionsId === row.id && <div className="admin-row-menu" role="menu">{resource === 'users' && <><button role="menuitem" onClick={() => { setOpenActionsId(null); void resetPassword(row.id) }}><KeyRound size={14}/>Reset password</button><button role="menuitem" onClick={() => { setOpenActionsId(null); void forceLogout(row.id) }}><LockKeyhole size={14}/>Force sign out</button>{isSuper && <button role="menuitem" onClick={() => { setOpenActionsId(null); void impersonate(row.id) }}><Users size={14}/>View as user</button>}</>}<button role="menuitem" className="danger-item" onClick={() => { setOpenActionsId(null); void hardDelete(row.id) }}><Trash2 size={14}/>Permanently delete</button></div>}
                          </div>
                        </div></td>
                      </tr>
                    ))}</tbody>
                  </table>
                </div>
                <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 px-5 py-4 dark:border-slate-800"><div className="text-xs text-slate-500">Showing <strong>{skip + 1}–{skip + pageRows.length}</strong> records on this page</div><div className="flex items-center gap-2"><button disabled={skip === 0 || rows.isFetching} onClick={() => { setSkip(Math.max(0, skip - PAGE_SIZE)); setSelectedIds(new Set()) }} className="btn-secondary disabled:opacity-40"><ArrowUp size={14}/> Previous</button><button disabled={pageRows.length < PAGE_SIZE || rows.isFetching} onClick={() => { setSkip(skip + PAGE_SIZE); setSelectedIds(new Set()) }} className="btn-secondary disabled:opacity-40">Next <ArrowDown size={14}/></button></div></div>
              </>
            ) : <div className="p-8"><EmptyState title="No records found" body="Try changing your search or filters, include deleted records, or create a new record."/></div>}
          </Panel>

          <div className="flex items-start gap-2 rounded-xl border border-blue-100 bg-blue-50/70 px-4 py-3 text-xs leading-5 text-blue-800 dark:border-blue-900/40 dark:bg-blue-950/20 dark:text-blue-200"><ShieldCheck size={15} className="mt-0.5 shrink-0"/><span>Changes are validated by the API and recorded in the audit trail. Select a row to inspect its full details; use the record drawer to edit, restore or delete it.</span></div>
        </div>
      )}

      {tab === 'permissions' && (
        <div className="admin-access-page space-y-5">
          <section className="admin-access-hero">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div className="flex min-w-0 items-start gap-3">
                <span className="admin-access-hero-icon"><ShieldCheck size={21}/></span>
                <div className="min-w-0"><div className="admin-eyebrow">SECURITY & GOVERNANCE</div><h2 className="mt-1 text-xl font-extrabold tracking-tight">Access control</h2><p className="mt-1 max-w-2xl text-sm leading-6 text-slate-500 dark:text-slate-400">Manage who can see or edit each part of the clinic — without touching database IDs.</p></div>
              </div>
              <div className="admin-access-hero-meta"><span><strong>{matrix.data?.roles.filter((role) => isSuper || role.name !== 'Super Admin').length ?? '—'}</strong> roles</span><span><strong>{matrix.data?.permissions.length ?? '—'}</strong> permissions</span><span><strong>{userDirectory.data?.items.length ?? '—'}</strong> accounts</span></div>
            </div>
            <div className="mt-4 grid gap-3 border-t border-slate-200/80 pt-4 dark:border-slate-800 sm:grid-cols-3">
              <div className="rounded-xl border border-slate-200/80 bg-white/80 p-3 dark:border-slate-800 dark:bg-slate-900/60">
                <div className="text-[11px] font-bold uppercase tracking-wider text-[#0f766e] dark:text-teal-400">1. Role (Job Title)</div>
                <p className="mt-1 text-xs leading-5 text-slate-600 dark:text-slate-300">Pick a job title below like <strong>Doctor</strong>, <strong>Nurse</strong>, or <strong>Receptionist</strong>.</p>
              </div>
              <div className="rounded-xl border border-slate-200/80 bg-white/80 p-3 dark:border-slate-800 dark:bg-slate-900/60">
                <div className="text-[11px] font-bold uppercase tracking-wider text-[#0f766e] dark:text-teal-400">2. Permissions (Actions)</div>
                <p className="mt-1 text-xs leading-5 text-slate-600 dark:text-slate-300">Choose what that role can do: <strong>View</strong>, <strong>Add</strong>, <strong>Edit</strong>, <strong>Delete</strong>, or <strong>Export</strong>.</p>
              </div>
              <div className="rounded-xl border border-slate-200/80 bg-white/80 p-3 dark:border-slate-800 dark:bg-slate-900/60">
                <div className="text-[11px] font-bold uppercase tracking-wider text-[#0f766e] dark:text-teal-400">3. User Roles (People)</div>
                <p className="mt-1 text-xs leading-5 text-slate-600 dark:text-slate-300">Scroll to <strong>User access &amp; assignments</strong> to give any staff member or patient their role.</p>
              </div>
            </div>
          </section>

          {matrix.isLoading ? <Loading/> : matrix.error ? <Panel className="p-5"><ErrorState message={(matrix.error as Error).message} retry={() => void matrix.refetch()}/></Panel> : <>
            <section className="space-y-3">
              <div className="flex flex-wrap items-end justify-between gap-2"><div><div className="admin-eyebrow">ROLE PROFILES</div><h3 className="mt-1 text-base font-extrabold">Select a role to manage</h3><p className="mt-1 text-xs text-slate-500 dark:text-slate-400">Role cards show assigned accounts and enabled permissions.</p></div><Badge tone="blue">{matrixRole ? matrix.data?.roles.find((role) => role.id === matrixRole)?.name || 'Selected role' : 'Select a role'}</Badge></div>
              <div className="admin-role-grid">
                {matrix.data?.roles.filter((role) => isSuper || role.name !== 'Super Admin').map((role) => {
                  const accountCount = (userDirectory.data?.items || []).filter((account) => Array.isArray(account.role_names) && account.role_names.includes(role.name)).length
                  const activePermissions = matrix.data?.grants.filter((grant) => grant.role_id === role.id && grant.enabled).length || 0
                  const selectedRole = matrixRole === role.id
                  const Icon = role.name === 'Admin' || role.name === 'Super Admin' ? ShieldCheck : role.name === 'Doctor' ? UserRoundCog : role.name === 'Patient' ? Users : Building2
                  return <button key={role.id} onClick={() => loadRoleGrants(role.id)} className={`admin-role-card ${selectedRole ? 'selected' : ''}`} aria-pressed={selectedRole}>
                    <span className="admin-role-icon"><Icon size={17}/></span>
                    <span className="min-w-0 flex-1 text-left">
                      <strong>{role.name}</strong>
                      <small className="block">{accountCount} account{accountCount === 1 ? '' : 's'}</small>
                      {ROLE_DESCRIPTIONS[role.name] && <span className="mt-1 block text-[11px] font-normal leading-4 text-slate-500 dark:text-slate-400">{ROLE_DESCRIPTIONS[role.name]}</span>}
                    </span>
                    <span className="admin-role-permission-count"><strong>{activePermissions}</strong><small>allowed</small></span>
                  </button>
                })}
              </div>
            </section>

            {matrixRole > 0 ? <section className="admin-permission-workspace">
              <div className="admin-permission-workspace-head">
                <div className="min-w-0"><div className="admin-eyebrow">PERMISSION CONFIGURATION</div><h3 className="mt-1 text-lg font-extrabold">{matrix.data?.roles.find((role) => role.id === matrixRole)?.name} permissions</h3><p className="mt-1 text-xs text-slate-500 dark:text-slate-400">{grants.size} of {matrix.data?.permissions.length || 0} registered permissions enabled. Changes are saved to the audit trail.</p><div className="admin-permission-progress"><span style={{ width: `${matrix.data?.permissions.length ? Math.min(100, grants.size / matrix.data.permissions.length * 100) : 0}%` }}/></div></div>
                <div className="flex flex-wrap gap-2"><button className="btn-secondary" onClick={() => setAllPermissions(true)}><CheckCheck size={14}/> Grant all</button><button className="btn-secondary" onClick={() => setAllPermissions(false)}>Clear all</button><button className="btn-primary" disabled={saveMatrix.isPending} onClick={() => saveMatrix.mutate()}><Save size={14}/>{saveMatrix.isPending ? 'Saving…' : 'Save changes'}</button></div>
              </div>
              <div className="admin-permission-tools"><div className="relative w-full max-w-sm"><Search className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" size={15}/><input className="input pl-9" placeholder="Search resource permissions…" value={permissionSearch} onChange={(event) => setPermissionSearch(event.target.value)}/></div><span className="text-xs text-slate-500">{permissionCategoryGroups.reduce((sum, group) => sum + group.resources.length, 0)} resources in {permissionCategoryGroups.length} groups</span></div>

              <div className="admin-permission-groups">
                {permissionCategoryGroups.map((category) => {
                  const Icon = category.icon
                  const categoryPermissions = category.resources.flatMap((item) => item.permissions)
                  const enabledCount = categoryPermissions.filter((permission) => grants.has(permission.id)).length
                  const isOpen = expandedPermissionCategories.has(category.name)
                  const allEnabled = categoryPermissions.length > 0 && enabledCount === categoryPermissions.length
                  return <section key={category.name} className={`admin-permission-category ${isOpen ? 'is-open' : ''}`}>
                    <div className="admin-permission-category-head">
                      <button className="admin-permission-category-trigger" onClick={() => togglePermissionCategoryOpen(category.name)} aria-expanded={isOpen}>
                        <span className="admin-permission-category-icon"><Icon size={17}/></span><span className="min-w-0 flex-1 text-left"><strong>{category.name}</strong><small>{category.description}</small></span><span className="admin-permission-category-count"><strong>{enabledCount}/{categoryPermissions.length}</strong><small>enabled</small></span>{isOpen ? <ChevronDown size={17}/> : <ChevronRight size={17}/>}
                      </button>
                      <div className="admin-permission-category-actions"><button onClick={() => togglePermissionCategory(category.name, true)} disabled={allEnabled} title="Enable all permissions in this group">Enable group</button><button onClick={() => togglePermissionCategory(category.name, false)} disabled={enabledCount === 0} title="Clear all permissions in this group">Clear</button></div>
                    </div>
                    {isOpen && <div className="admin-permission-resource-list">{category.resources.map(({ resource: resourceName, permissions }) => {
                      const resourceEnabled = permissions.filter((permission) => grants.has(permission.id)).length
                      return <div className="admin-permission-resource" key={resourceName}>
                        <div className="admin-permission-resource-name">
                          <strong className="capitalize">{resourceName.replaceAll('_', ' ')}</strong>
                          <small>{resourceEnabled} of {permissions.length} actions allowed</small>
                        </div>
                        <div className="admin-permission-actions">{ACTIONS.map((action) => { const permission = permissions.find((item) => item.action === action); const meta = ACTION_META[action]; return permission ? <label key={action} className={`admin-permission-toggle ${grants.has(permission.id) ? 'enabled' : ''} ${action === 'delete' ? 'high-impact' : ''}`} title={`${meta.hint} (${resourceName.replaceAll('_', ' ')})`}><input type="checkbox" aria-label={`${meta.label} permission for ${resourceName}`} checked={grants.has(permission.id)} onChange={(event) => setGrants((current) => { const next = new Set(current); event.target.checked ? next.add(permission.id) : next.delete(permission.id); return next })}/><span>{meta.label}</span></label> : <span key={action} className="admin-permission-unavailable">—</span>})}</div>
                      </div>
                    })}</div>}
                  </section>
                })}
                {!permissionCategoryGroups.length && <EmptyState title="No matching permissions" body="Try a different resource name or clear your search."/>}
              </div>
              <div className="admin-permission-workspace-foot"><ShieldCheck size={15}/><span>Delete access is high impact. Platform-only capabilities such as Super Admin impersonation remain protected by server-side checks.</span><button className="btn-primary" disabled={saveMatrix.isPending} onClick={() => saveMatrix.mutate()}><Save size={14}/> Save permission changes</button></div>
            </section> : <div className="admin-select-role-empty"><span className="admin-select-role-icon"><ShieldCheck size={23}/></span><strong>Select a role above</strong><p>Its permission groups and access summary will appear here.</p></div>}
          </>}

          <section className="admin-user-access-panel">
            <div className="admin-user-access-head"><div><div className="admin-eyebrow">ACCOUNT DIRECTORY</div><h3 className="mt-1 text-base font-extrabold">User access & assignments</h3><p className="mt-1 text-xs text-slate-500 dark:text-slate-400">Assign clinic roles, review account status and deactivate access when required.</p></div><div className="relative w-full max-w-xs"><Search size={15} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"/><input className="input pl-9" value={accessSearch} onChange={(event) => setAccessSearch(event.target.value)} placeholder="Search name, username or email…"/></div></div>
            {userDirectory.isLoading ? <Loading/> : userDirectory.error ? <div className="p-5"><ErrorState message={(userDirectory.error as Error).message} retry={() => void userDirectory.refetch()}/></div> : <div className="admin-user-access-list">{(userDirectory.data?.items || []).filter((account) => `${account.username} ${account.full_name || ''} ${account.email || ''}`.toLowerCase().includes(accessSearch.toLowerCase())).map((account) => {
              const assigned = accountRoleDraft(account)
              const accountRoles = matrix.data?.roles.filter((role) => isSuper || role.name !== 'Super Admin') || []
              const isSelf = account.id === user?.id
              const expanded = expandedAccessUser === account.id
              return <article key={account.id} className={`admin-user-access-item ${expanded ? 'expanded' : ''}`}>
                <div className="admin-user-access-summary"><span className="admin-user-avatar">{String(account.full_name || account.username).split(/\s+/).slice(0,2).map((part) => part[0]).join('').toUpperCase()}</span><div className="min-w-0 flex-1"><strong>{String(account.full_name || account.username)}</strong><small>@{String(account.username)} · {String(account.email || 'No email recorded')}</small><div className="mt-2 flex flex-wrap gap-1">{(Array.isArray(account.role_names) ? account.role_names : []).map((roleName) => <Badge key={String(roleName)} tone={String(roleName) === 'Admin' || String(roleName) === 'Super Admin' ? 'blue' : 'slate'}>{String(roleName)}</Badge>)}</div></div><Badge tone={account.is_active ? 'green' : 'rose'}>{account.is_active ? 'Active' : 'Inactive'}</Badge><button className="btn-secondary" onClick={() => setExpandedAccessUser(expanded ? null : account.id)}>{expanded ? 'Close' : 'Manage access'}{expanded ? <ChevronDown size={14}/> : <ChevronRight size={14}/>}</button>
                </div>
                {expanded && <div className="admin-user-access-editor"><div><strong>Assigned roles</strong><p>Select the roles this account should have. Saving is recorded in the audit trail.</p></div><div className="admin-user-role-options">{accountRoles.map((role) => <label key={role.id} className={`admin-user-role-chip ${assigned.includes(role.id) ? 'selected' : ''}`}><input type="checkbox" checked={assigned.includes(role.id)} onChange={(event) => toggleAccountRole(account, role.id, event.target.checked)} disabled={!isSuper && role.name === 'Super Admin'}/><span>{role.name}</span></label>)}</div><div className="flex flex-wrap justify-end gap-2"><button className="btn-primary" disabled={saveUserRoles.isPending || !assigned.length} onClick={() => saveUserRoles.mutate({ id: account.id, role_ids: assigned })}><Save size={13}/> Save roles</button><button className="btn-secondary" disabled={isSelf || changeUserStatus.isPending} onClick={() => { if (window.confirm(`${account.is_active ? 'Deactivate' : 'Reactivate'} this account?`)) changeUserStatus.mutate({ id: account.id, is_active: !Boolean(account.is_active) }) }}>{account.is_active ? 'Deactivate account' : 'Reactivate account'}</button></div></div>}
              </article>
            })}{!userDirectory.data?.items.length && <div className="p-5"><EmptyState title="No accounts found" body="Create clinic accounts or run the demo seed."/></div>}{userDirectory.data?.items.length && !(userDirectory.data.items || []).some((account) => `${account.username} ${account.full_name || ''} ${account.email || ''}`.toLowerCase().includes(accessSearch.toLowerCase())) && <div className="p-5"><EmptyState title="No matching users" body="Try a different name or email."/></div>}</div>}
          </section>
        </div>
      )}

      {tab === 'audit' && (
        <Panel className="overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 p-5 dark:border-slate-800"><div><div className="flex items-center gap-2"><div className="grid h-9 w-9 place-items-center rounded-xl bg-emerald-50 text-emerald-600 dark:bg-emerald-950/40 dark:text-emerald-300"><History size={17} /></div><div><h2 className="text-base font-extrabold">Audit activity</h2><p className="mt-1 text-xs text-slate-500 dark:text-slate-400">A traceable history of administrative and data changes.</p></div></div></div><button className="btn-secondary" onClick={() => void audits.refetch()} disabled={audits.isFetching}><RefreshCw size={14} /> Refresh activity</button></div>
          {audits.isLoading ? <Loading /> : audits.error ? <div className="p-5"><ErrorState message={(audits.error as Error).message} retry={() => void audits.refetch()} /></div> : audits.data?.length ? (
            <div className="divide-y divide-slate-100 dark:divide-slate-800">{audits.data.map((audit) => <AuditCard key={audit.id} audit={audit} />)}</div>
          ) : <EmptyState title="No audit events yet" body="When an administrator creates, edits, deletes or restores a record, the event will appear here." />}
        </Panel>
      )}

      {showEditor && (
        <div className="fixed inset-0 z-50 grid place-items-center bg-slate-950/55 p-4" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setShowEditor(false) }}>
          <div className="surface max-h-[92vh] w-full max-w-4xl overflow-y-auto rounded-2xl p-5 md:p-7" role="dialog" aria-modal="true" aria-labelledby="record-editor-title">
            <div className="mb-6 flex items-start justify-between gap-4"><div><div className="text-[10px] font-bold uppercase tracking-[.16em] text-blue-600">{selected ? 'Update record' : 'New record'}</div><h2 id="record-editor-title" className="mt-1 text-xl font-extrabold">{selected ? 'Edit' : 'Add'} {model?.label}</h2><p className="mt-1 max-w-2xl text-xs leading-5 text-slate-500 dark:text-slate-400">Required fields are marked with *. The API validates all submitted values before saving.</p></div><button onClick={() => setShowEditor(false)} aria-label="Close record editor" className="admin-icon-action"><X size={18} /></button></div>
            <div className="grid gap-4 sm:grid-cols-2">{visibleColumns.map((column) => <label key={column.name} className="block min-w-0 text-xs font-bold capitalize text-slate-600 dark:text-slate-300">{column.name.replaceAll('_', ' ')}{!column.nullable && <span className="ml-1 text-rose-500">*</span>}<FieldControl column={column} value={draft[column.name]} onChange={(value) => changeField(column.name, value)} /><div className="mt-1 text-[10px] font-normal text-slate-400">{column.type}{column.foreign_keys.length ? ` · linked to ${column.foreign_keys.map((fk) => fk.split('.').at(-1)).join(', ')}` : ''}</div></label>)}</div>
            <div className="mt-7 flex flex-wrap justify-end gap-2 border-t border-slate-100 pt-5 dark:border-slate-800"><button onClick={() => setShowEditor(false)} className="btn-secondary">Cancel</button><button disabled={createMutation.isPending || updateMutation.isPending} onClick={() => selected ? updateMutation.mutate() : createMutation.mutate()} className="btn-primary"><Save size={14} />{createMutation.isPending || updateMutation.isPending ? 'Saving…' : selected ? 'Save changes' : 'Create record'}</button></div>
            {(createMutation.error || updateMutation.error) && <div role="alert" className="mt-3 rounded-lg bg-rose-50 p-3 text-xs text-rose-700 dark:bg-rose-950/30 dark:text-rose-200">{(createMutation.error || updateMutation.error)?.message}</div>}
          </div>
        </div>
      )}

      {detail && <RecordDetails row={detailRecord.data || detail} model={model} loading={detailRecord.isLoading} error={detailRecord.error as Error | null} onClose={() => setDetail(null)} onEdit={() => startEdit(detailRecord.data || detail)} onDelete={() => deleteMutation.mutate(detail.id)} onRestore={() => restoreMutation.mutate(detail.id)} onHardDelete={() => void hardDelete(detail.id)} />}
    </div>
  )
}

function MetricCard({ icon: Icon, label, value, detail, tone = 'blue' }: { icon: typeof Database; label: string; value: number | string; detail: string; tone?: 'blue' | 'amber' }) {
  return <div className="admin-overview-card"><div className="flex items-center justify-between gap-3"><span className="text-xs font-semibold text-slate-500 dark:text-slate-400">{label}</span><span className={`grid h-9 w-9 place-items-center rounded-xl ${tone === 'amber' ? 'bg-amber-50 text-amber-600 dark:bg-amber-950/30 dark:text-amber-300' : 'bg-blue-50 text-blue-600 dark:bg-blue-950/40 dark:text-blue-300'}`}><Icon size={17}/></span></div><div className="mt-3 text-2xl font-extrabold tracking-tight">{value}</div><div className="mt-1 text-xs text-slate-500 dark:text-slate-400">{detail}</div></div>
}

function OverviewCard({ icon: Icon, label, value, detail, action, onClick }: { icon: typeof Database; label: string; value: string; detail: string; action: string; onClick: () => void }) {
  return <button onClick={onClick} className="admin-overview-card text-left"><div className="flex items-center justify-between gap-3"><span className="text-xs font-semibold text-slate-500 dark:text-slate-400">{label}</span><Icon size={18} className="text-blue-600 dark:text-blue-300" /></div><div className="mt-3 text-2xl font-extrabold tracking-tight">{value}</div><div className="mt-1 text-xs text-slate-500 dark:text-slate-400">{detail}</div><div className="mt-4 text-xs font-bold text-blue-600 dark:text-blue-300">{action} →</div></button>
}

function AuditCard({ audit }: { audit: AuditRow }) {
  const [expanded, setExpanded] = useState(false)
  const tone = audit.action === 'permanent_delete' || audit.action === 'soft_delete' ? 'rose' : audit.action === 'create' ? 'green' : 'blue'
  return <div className="p-5"><button className="flex w-full flex-wrap items-center justify-between gap-3 text-left" onClick={() => setExpanded(!expanded)} aria-expanded={expanded}><div className="flex min-w-0 flex-wrap items-center gap-2"><Badge tone={tone}>{audit.action.replaceAll('_', ' ')}</Badge><span className="text-sm font-bold">{audit.table_name.replaceAll('_', ' ')} <span className="font-mono text-slate-400">#{audit.record_id}</span></span></div><div className="flex items-center gap-3 text-xs text-slate-500"><span>Actor #{audit.user_id ?? 'system'}</span><span className="hidden sm:inline">{formatDate(audit.created_at)}</span>{expanded ? <ChevronDown size={16} /> : <ChevronRight size={16} />}</div></button>
    {expanded && <div className="mt-4 grid gap-3 md:grid-cols-2"><JsonDiff label="Before" value={audit.before_json} tone="rose" /><JsonDiff label="After" value={audit.after_json} tone="green" /><div className="md:col-span-2 text-[10px] text-slate-400">IP address: {audit.ip_address || 'Not recorded'} · {formatDate(audit.created_at)}</div></div>}</div>
}

function JsonDiff({ label, value, tone }: { label: string; value: unknown; tone: 'rose' | 'green' }) {
  return <div className={`overflow-hidden rounded-xl border ${tone === 'rose' ? 'border-rose-100 dark:border-rose-900/30' : 'border-emerald-100 dark:border-emerald-900/30'}`}><div className={`px-3 py-2 text-xs font-bold ${tone === 'rose' ? 'bg-rose-50 text-rose-700 dark:bg-rose-950/30 dark:text-rose-200' : 'bg-emerald-50 text-emerald-700 dark:bg-emerald-950/30 dark:text-emerald-200'}`}>{label}</div><pre className="max-h-56 overflow-auto whitespace-pre-wrap break-all p-3 text-[11px] text-slate-600 dark:text-slate-300">{JSON.stringify(value ?? {}, null, 2)}</pre></div>
}

function RecordDetails({ row, model, loading, error, onClose, onEdit, onDelete, onRestore, onHardDelete }: {
  row: Row; model?: Resource; loading: boolean; error: Error | null; onClose: () => void; onEdit: () => void; onDelete: () => void; onRestore: () => void; onHardDelete: () => void
}) {
  const pairs = Object.entries(row).filter(([key]) => !DISPLAY_EXCLUDED.has(key) && !key.toLowerCase().includes('password') && !key.toLowerCase().includes('token'))
  const groups: { title: string; keys: [string, unknown][] }[] = [
    { title: 'Summary & names', keys: pairs.filter(([key]) => /(user_label|role_name|role_names|permission_label|permission_action|permission_resource|friendly_name|action_label|description)/i.test(key)) },
    { title: 'Identity & profile', keys: pairs.filter(([key]) => !/(user_label|role_name|role_names|permission_label|permission_action|permission_resource|friendly_name|action_label|description)/i.test(key) && /(^id$|name|mrn|username|email|phone|dob|date_of_birth|sex|blood|license|code|sku)/i.test(key)) },
    { title: 'Clinical & scheduling', keys: pairs.filter(([key]) => !/(user_label|role_name|role_names|permission_label|permission_action|permission_resource|friendly_name|action_label|description)/i.test(key) && /patient|doctor|appointment|encounter|diagnos|vital|prescription|lab|starts|ends|date|time|status|weekday|duration|specialization/i.test(key)) },
    { title: 'Financial & inventory', keys: pairs.filter(([key]) => /amount|total|price|cost|tax|discount|payment|invoice|stock|quantity|expiry|balance|fee|currency/i.test(key)) },
    { title: 'Internal references & metadata', keys: pairs.filter(([key]) => !/(user_label|role_name|role_names|permission_label|permission_action|permission_resource|friendly_name|action_label|description)/i.test(key) && !/id|name|mrn|username|email|phone|dob|date_of_birth|sex|blood|license|code|sku|patient|doctor|appointment|encounter|diagnos|vital|prescription|lab|starts|ends|date|time|status|weekday|duration|specialization|amount|total|price|cost|tax|discount|payment|invoice|stock|quantity|expiry|balance|fee|currency/i.test(key) || /_(id)$/i.test(key)) },
  ].filter((group) => group.keys.length)
  const titleText = String(row.friendly_name || row.permission_label || row.user_label || row.full_name || row.name || row.role_name || row.username || `${model?.label || 'Record'} #${row.id}`)
  return <div className="record-backdrop fixed inset-0 z-[70] flex justify-end bg-slate-950/45" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose() }}>
    <section className="record-drawer surface flex h-full w-full max-w-[min(620px,96vw)] flex-col overflow-hidden rounded-l-2xl shadow-2xl" role="dialog" aria-modal="true" aria-labelledby="record-details-title">
      <div className="flex items-start justify-between gap-4 border-b border-slate-100 px-6 py-5 dark:border-slate-800"><div className="min-w-0"><div className="text-[10px] font-bold uppercase tracking-[.16em] text-blue-600">{model?.label || 'Record'} details</div><h2 id="record-details-title" className="mt-1 truncate text-xl font-extrabold">{titleText}</h2><p className="mt-1 text-xs text-slate-500 dark:text-slate-400">Reference #{row.id} · Full saved record information</p></div><button onClick={onClose} className="admin-icon-action" aria-label="Close details"><X size={18}/></button></div>
      <div className="min-h-0 flex-1 overflow-y-auto px-6 py-5">
        {loading && <div className="mb-3"><Loading/></div>}{error && <div className="mb-3 rounded-lg bg-rose-50 p-3 text-xs text-rose-700">{error.message}</div>}
        {groups.map((group) => <section key={group.title} className="mb-5"><h3 className="mb-2 text-[10px] font-extrabold uppercase tracking-[.14em] text-slate-400">{group.title}</h3><div className="divide-y divide-slate-100 rounded-xl border border-slate-200 dark:divide-slate-800 dark:border-slate-800">{group.keys.map(([key, value]) => <div key={key} className="grid gap-1 px-3 py-3 sm:grid-cols-[180px_minmax(0,1fr)]"><div className="text-xs font-semibold capitalize text-slate-500">{columnHeader(key)}</div><div className="min-w-0 break-words text-sm text-slate-800 dark:text-slate-200">{typeof value === 'object' && value !== null ? <pre className="max-h-48 overflow-auto whitespace-pre-wrap text-xs">{JSON.stringify(value, null, 2)}</pre> : formatCell(value)}</div></div>)}</div></section>)}
      </div>
      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 px-6 py-4 dark:border-slate-800"><button className="btn-danger" onClick={() => { if (window.confirm('Permanently delete this record? This cannot be undone.')) onHardDelete() }}>Permanent delete</button><div className="flex flex-wrap gap-2"><button className="btn-secondary" onClick={onClose}>Close</button>{row.deleted_at ? <button className="btn-secondary" onClick={onRestore}><ArchiveRestore size={14}/> Restore</button> : <button className="btn-danger" onClick={() => { if (window.confirm('Move this record to deleted records?')) onDelete() }}><Trash2 size={14}/> Delete</button>}<button className="btn-primary" onClick={onEdit}><Pencil size={14}/> Edit record</button></div></div>
    </section>
  </div>
}

function FieldControl({ column, value, onChange }: { column: Column; value: unknown; onChange: (value: unknown) => void }) {
  const type = column.type.toLowerCase()
  if (type.includes('boolean')) return <input type="checkbox" className="mt-3 h-4 w-4" checked={Boolean(value)} onChange={(event) => onChange(event.target.checked)} />
  if (type.includes('json')) return <textarea className="input mt-2 min-h-24 font-mono text-xs" value={typeof value === 'string' ? value : JSON.stringify(value ?? null, null, 2)} onChange={(event) => onChange(event.target.value)} />
  const numeric = type.includes('integer') || type.includes('float') || type.includes('numeric')
  const dateTime = type.includes('datetime')
  const date = !dateTime && type.includes('date')
  const inputValue = value === null || value === undefined ? '' : dateTime ? toDateTimeLocal(String(value)) : String(value)
  return <input className="input mt-2" type={numeric ? 'number' : dateTime ? 'datetime-local' : date ? 'date' : 'text'} value={inputValue} onChange={(event) => onChange(numeric ? (event.target.value === '' ? null : Number(event.target.value)) : event.target.value)} />
}

function toDateTimeLocal(value: string) {
  const date = new Date(value)
  if (!Number.isFinite(date.getTime())) return value.slice(0, 16)
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60_000)
  return local.toISOString().slice(0, 16)
}

function formatCell(value: unknown) {
  if (value === null || value === undefined || value === '') return '—'
  if (typeof value === 'boolean') return value ? 'Yes' : 'No'
  if (typeof value === 'object') return JSON.stringify(value).slice(0, 60)
  const text = String(value)
  return text.length > 60 ? `${text.slice(0, 60)}…` : text
}

function formatDate(value?: string) {
  if (!value) return 'Date not recorded'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : new Intl.DateTimeFormat('en-PK', { dateStyle: 'medium', timeStyle: 'short' }).format(date)
}
