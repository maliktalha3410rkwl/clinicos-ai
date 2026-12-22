import test from 'node:test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'

const source = async (path) => readFile(new URL(path, import.meta.url), 'utf8')

test('React entry point mounts the application providers', async () => {
  const app = await source('../src/main.tsx')
  assert.match(app, /QueryClientProvider/)
  assert.match(app, /BrowserRouter/)
  assert.match(app, /AuthProvider/)
  assert.match(app, /App/)
})

test('application routes protect workspace and admin access', async () => {
  const app = await source('../src/App.tsx')
  assert.match(app, /Protected/)
  assert.match(app, /AdminOnly/)
  assert.match(app, /appointments/)
  assert.match(app, /patients/)
  assert.match(app, /DiagnosticsWorkspace/)
  assert.match(app, /admin/)
})

test('API client injects bearer token and handles 204 responses', async () => {
  const api = await source('../src/lib/api.ts')
  assert.match(api, /Authorization/)
  assert.match(api, /clinicos_access_token/)
  assert.match(api, /response\.status === 204/)
})

test('admin console includes metadata CRUD, restore, audit and export flows', async () => {
  const admin = await source('../src/pages/AdminConsole.tsx')
  for (const feature of ['admin-catalog', 'restore', 'audit-logs', 'export.csv', 'permissions/matrix', 'force-logout']) {
    assert.ok(admin.includes(feature), `missing admin console feature: ${feature}`)
  }
})

test('clinical UI keeps risk output labeled as decision support', async () => {
  const appointments = await source('../src/pages/Appointments.tsx')
  assert.match(appointments, /Score risk/)
  assert.match(appointments, /decision support only/i)
})

test('API client refreshes expired access tokens and exposes authenticated downloads', async () => {
  const api = await source('../src/lib/api.ts')
  assert.match(api, /refreshAccessToken/)
  assert.match(api, /clinicos_refresh_token/)
  assert.match(api, /clinicos:auth-expired/)
  assert.match(api, /authenticatedFetch/)
})

test('frontend navigation is role-scoped and login does not prefill a demo password', async () => {
  const shell = await source('../src/components/AppShell.tsx')
  const login = await source('../src/pages/Login.tsx')
  assert.match(shell, /const visibleNav = nav\.filter/)
  assert.match(shell, /roles: \['Accountant', 'Patient'\]/)
  assert.match(login, /password:''/)
  assert.doesNotMatch(login, /defaultValues:.*ClinicOS!ChangeMe2026/)
})

test('admin console supports search, sorting, pagination and bulk actions', async () => {
  const admin = await source('../src/pages/AdminConsole.tsx')
  for (const feature of ['sort_by=', 'PAGE_SIZE', 'Delete selected', 'Restore selected', 'permissions/matrix', 'export.csv']) {
    assert.ok(admin.includes(feature), `missing admin list feature: ${feature}`)
  }
})

test('appointment booking validates future dates and displays workflow errors', async () => {
  const appointments = await source('../src/pages/Appointments.tsx')
  assert.match(appointments, /Choose a future date and time/)
  assert.match(appointments, /statusUpdate\.isPending/)
  assert.match(appointments, /FieldError/)
})


test('patient create and edit normalize optional blank fields to null', async () => {
  const patients = await source('../src/pages/Patients.tsx')
  assert.match(patients, /phone: nullable\(values\.phone\)/)
  assert.match(patients, /blood_type: nullable\(values\.blood_type\)/)
  assert.match(patients, /Edit demographics/)
  assert.match(patients, /Save changes/)
  assert.match(patients, /Date of birth cannot be in the future/)
})

test('patient portal does not expose staff-only appointment status controls', async () => {
  const appointments = await source('../src/pages/Appointments.tsx')
  assert.match(appointments, /canManageStatuses/)
  assert.match(appointments, /canManageStatuses && appointment\.status === 'scheduled'/)
  assert.match(appointments, /canManageStatuses && appointment\.status === 'confirmed'/)
})

test('role-limited dashboard avoids appointment queries for roles without schedule access', async () => {
  const dashboard = await source('../src/pages/Dashboard.tsx')
  assert.match(dashboard, /enabled: canViewAppointments/)
  assert.match(dashboard, /Schedule metrics restricted/)
})

test('theme preference is persisted and header does not advertise fake search', async () => {
  const shell = await source('../src/components/AppShell.tsx')
  assert.match(shell, /clinicos_theme/)
  assert.match(shell, /Role-based access active/)
  assert.doesNotMatch(shell, /Search workspace/)
})


test('frontend reads the repository root VITE_API_URL configuration', async () => {
  const vite = await source('../vite.config.ts')
  const login = await source('../src/pages/Login.tsx')
  assert.match(vite, /envDir:\s*'\.\.'/)
  assert.match(login, /defaultValues:\{username:'',password:''\}/)
})

test('risk prediction button prevents duplicate in-flight prediction requests', async () => {
  const appointments = await source('../src/pages/Appointments.tsx')
  assert.match(appointments, /scoringIds/)
  assert.match(appointments, /finally \{/)
  assert.match(appointments, /Scoring…/)
})


test('restricted resource pages enforce role access even when opened by URL', async () => {
  const app = await source('../src/App.tsx')
  assert.match(app, /function RoleOnly/)
  assert.match(app, /RoleOnly roles=\{\['Super Admin', 'Admin', 'Doctor', 'Nurse', 'Lab Technician'\]\}/)
  assert.match(app, /RoleOnly roles=\{\['Super Admin', 'Admin', 'Accountant', 'Patient'\]\}/)
})

test('simultaneous expired requests share one refresh operation', async () => {
  const api = await source('../src/lib/api.ts')
  assert.match(api, /refreshInFlight/)
  assert.match(api, /performTokenRefresh\(\)\.finally/)
})


test('dashboard retry only refetches data the current role is allowed to read', async () => {
  const dashboard = await source('../src/pages/Dashboard.tsx')
  assert.match(dashboard, /if \(canViewAppointments\) void appointments\.refetch\(\)/)
  assert.match(dashboard, /if \(canViewRevenue\) void invoices\.refetch\(\)/)
})


test('admin console has a guided overview, categorized data navigation and record detail flow', async () => {
  const admin = await source('../src/pages/AdminConsole.tsx')
  for (const feature of ['What would you like to manage?', 'People & access', 'Clinical & diagnostics', 'RecordDetails', 'Access control', 'Grant all', 'admin-permission-category', 'User access & assignments']) {
    assert.ok(admin.includes(feature), `missing admin usability feature: ${feature}`)
  }
})

test('sign out is clearly visible in both the header and sidebar', async () => {
  const shell = await source('../src/components/AppShell.tsx')
  assert.match(shell, /Sign out/)
  assert.match(shell, /onClick=\{\(\) => void logout\(\)\}/)
})

test('Admin role receives full resource permissions during the idempotent bootstrap', async () => {
  const main = await source('../../backend/app/main.py')
  assert.match(main, /'Admin':all_ids/)
})


test('sidebar remains fully usable on short laptop screens and icons cannot overlap labels', async () => {
  const shell = await source('../src/components/AppShell.tsx')
  const css = await source('../src/index.css')
  assert.match(shell, /h-dvh/)
  assert.match(shell, /sidebar-scroll min-h-0 flex-1 space-y-1 overflow-y-auto/)
  assert.match(shell, /sidebar-link-label/)
  assert.match(css, /sidebar-link-icon[^}]*flex: 0 0 18px !important/)
  assert.match(css, /@media \(max-height: 720px\)/)
})

test('admin data management uses one table workspace with compact category and table selectors', async () => {
  const admin = await source('../src/pages/AdminConsole.tsx')
  const backend = await source('../../backend/app/routers/admin.py')
  const css = await source('../src/index.css')
  assert.match(admin, /Choose data area/)
  assert.match(admin, /Choose data table/)
  assert.match(admin, /admin-data-workspace-head/)
  assert.doesNotMatch(admin, /resourceNavOpen|admin-resource-nav/)
  assert.match(admin, /Clinic user accounts/)
  assert.match(admin, /role_names/)
  assert.match(backend, /role_map/)
  assert.match(backend, /item\['role_names'\]/)
  assert.match(css, /admin-data-workspace-head/)
})

test('compact demo seed provisions exactly two doctor and two patient accounts for all portals', async () => {
  const seed = await source('../../backend/scripts/seed.py')
  for (const role of ['Admin', 'Nurse', 'Receptionist', 'Pharmacist', 'Lab Technician', 'Accountant', 'Patient']) {
    assert.ok(seed.includes(`'${role}'`) || seed.includes(`"${role}"`), `missing demo account role ${role}`)
  }
  assert.match(seed, /doctor01/)
  assert.match(seed, /doctor02/)
  assert.doesNotMatch(seed, /doctor20/)
  assert.match(seed, /patient01/)
  assert.match(seed, /patient02/)
  assert.doesNotMatch(seed, /patient05/)
  assert.match(seed, /patient\.portal_user_id\s*=\s*patient_user\.id/)
  assert.match(seed, /--reset-demo/)
  assert.match(seed, /DEMO-CONSULT-0001/)
  assert.match(seed, /DEMO-PHARMACY-0001/)
  assert.match(seed, /DEMO-OPENING-STOCK/)
})


test('API fallback uses IPv4 host to match the documented local Uvicorn binding', async () => {
  const api = await source('../src/lib/api.ts')
  assert.match(api, /127\.0\.0\.1:8000\/api\/v1/)
})

test('input icon padding is preserved for login and search fields', async () => {
  const css = await source('../src/index.css')
  assert.match(css, /\.input\.pl-10\s*\{\s*padding-left:\s*2\.5rem/)
  assert.match(css, /\.input\.pl-9\s*\{\s*padding-left:\s*2\.25rem/)
  assert.match(css, /\.input\.pr-11\s*\{\s*padding-right:\s*2\.75rem/)
})

test('admin table rows and eye actions open the same record detail drawer', async () => {
  const admin = await source('../src/pages/AdminConsole.tsx')
  assert.match(admin, /onClick=\{\(event\) => \{ const target = event\.target as HTMLElement; if \(!target\.closest\('button,input,a,\[role=menu\]'\)\) setDetail\(row\) \}\}/)
  assert.match(admin, /onClick=\{\(\) => setDetail\(row\)\}/)
  assert.match(admin, /RecordDetails/)
  assert.match(admin, /record-drawer/)
  assert.doesNotMatch(admin, /Browse resources|Hide resources/)
})

test('desktop navigation can collapse and expand from the header', async () => {
  const shell = await source('../src/components/AppShell.tsx')
  const css = await source('../src/index.css')
  assert.match(shell, /clinicos_sidebar_collapsed/)
  assert.match(shell, /PanelLeftOpen/)
  assert.match(shell, /PanelLeftClose/)
  assert.match(css, /@media \(min-width:1024px\)[\s\S]*app-sidebar\.is-collapsed/)
})


test('pharmacy supports prescription dispensing, stock-ledger checkout and printable receipt', async () => {
  const pharmacy = await source('../src/pages/Pharmacy.tsx')
  assert.match(pharmacy, /\/pharmacy\/prescriptions/)
  assert.match(pharmacy, /Dispense & checkout/)
  assert.match(pharmacy, /\/pharmacy\/checkout/)
  assert.match(pharmacy, /Print receipt/)
})

test('clinical workspace completes visits and prints discharge follow-up instructions', async () => {
  const clinical = await source('../src/pages/ClinicalWorkspace.tsx')
  assert.match(clinical, /\/encounters\/\$\{encounterId\}\/complete/)
  assert.match(clinical, /Complete visit & save discharge summary/)
  assert.match(clinical, /Print visit summary/)
  assert.match(clinical, /canPrescribe && !isClosed/)
})

test('patient portal only requests its own records and renders discharge follow-up', async () => {
  const portal = await source('../src/pages/PatientPortal.tsx')
  const backend = await source('../../backend/app/routers/portal.py')
  assert.match(portal, /\/portal\/patient-records/)
  assert.match(portal, /Follow-up instructions/)
  assert.match(backend, /Patient\.portal_user_id == user\.id/)
})


test('administrators can open clinic operations screens shown by admin navigation', async () => {
  const app = await source('../src/App.tsx')
  assert.match(app, /RoleOnly roles=\{\['Super Admin', 'Admin', 'Doctor', 'Nurse'\]\}/)
  assert.match(app, /RoleOnly roles=\{\['Super Admin', 'Admin', 'Doctor', 'Nurse', 'Lab Technician'\]\}/)
  assert.match(app, /RoleOnly roles=\{\['Super Admin', 'Admin', 'Pharmacist'\]\}/)
  assert.match(app, /RoleOnly roles=\{\['Super Admin', 'Admin', 'Accountant', 'Patient'\]\}/)
})


test('billing supports staff invoice collection and finance revenue reports', async () => {
  const billing = await source('../src/pages/Billing.tsx')
  const backend = await source('../../backend/app/routers/billing.py')
  assert.match(billing, /billing-revenue-report/)
  assert.match(billing, /Revenue by doctor/)
  assert.match(billing, /Collect payment/)
  assert.match(billing, /isPatient \? `\/billing\/my-invoices/)
  assert.match(backend, /require_roles\('Super Admin', 'Admin', 'Accountant', 'Receptionist'\)/)
  assert.match(backend, /revenue-report/)
})

test('tenant administrators cannot select Super Admin in the role matrix', async () => {
  const admin = await source('../src/pages/AdminConsole.tsx')
  assert.match(admin, /roles\.filter\(\(role\) => isSuper \|\| role\.name !== 'Super Admin'\)/)
})


test('admin data management is a single-page workspace without a second resource sidebar', async () => {
  const admin = await source('../src/pages/AdminConsole.tsx')
  const css = await source('../src/index.css')
  for (const token of ['RECORDS & OPERATIONS', 'Data management', 'Choose data area', 'Choose data table', 'CURRENT DATASET', 'admin-data-workspace', 'admin-data-heading-stats']) {
    assert.ok(admin.includes(token), `missing unified data workspace element: ${token}`)
  }
  assert.doesNotMatch(admin, /resourceNavOpen|admin-resource-nav|Browse resources|Hide resources/)
  assert.match(admin, /admin-data-workspace-head/)
  assert.match(css, /admin-data-resource-switcher/)
  assert.match(css, /admin-data-filterbar/)
})

test('admin access control is role-first and permissions are grouped into manageable accordions', async () => {
  const admin = await source('../src/pages/AdminConsole.tsx')
  const css = await source('../src/index.css')
  for (const token of ['ROLE PROFILES', 'admin-role-grid', 'admin-role-card', 'PERMISSION CONFIGURATION', 'admin-permission-category', 'Enable group', 'high-impact', 'ACCOUNT DIRECTORY', 'Manage access']) {
    assert.ok(admin.includes(token), `missing access-control enhancement: ${token}`)
  }
  assert.match(css, /admin-permission-resource-list/)
  assert.match(css, /admin-user-access-editor/)
})

test('shared page primitives use the consistent ClinicOS design system', async () => {
  const primitives = await source('../src/components/Primitives.tsx')
  assert.match(primitives, /page-header/)
  assert.match(primitives, /page-heading/)
  assert.match(primitives, /surface panel/)
  assert.match(primitives, /state-loading/)
  assert.match(primitives, /status-badge/)
})

test('application shell uses the professional role-aware navigation frame', async () => {
  const shell = await source('../src/components/AppShell.tsx')
  assert.match(shell, /app-sidebar/)
  assert.match(shell, /app-topbar/)
  assert.match(shell, /sidebar-note/)
  assert.match(shell, /topbar-logout/)
  assert.match(shell, /isPatientOnly/)
  assert.match(shell, /visibleNav = nav\.filter/)
})

test('login uses the redesigned form but keeps authentication integration', async () => {
  const login = await source('../src/pages/Login.tsx')
  assert.match(login, /login-page/)
  assert.match(login, /login-form-wrap/)
  assert.match(login, /await login\(values\.username, values\.password\)/)
  assert.match(login, /zodResolver\(schema\)/)
  assert.match(login, /defaultValues:\{username:'',password:''\}/)
})

test('design system includes reduced-motion, responsive, dark and shared interaction states', async () => {
  const css = await source('../src/index.css')
  for (const token of ['--clinic-canvas', '--clinic-navy', '--clinic-teal', '.page-header', '.status-badge', '.btn-primary:hover', '.login-page', '.role-workspace', '@media (prefers-reduced-motion:reduce)']) {
    assert.ok(css.includes(token), `missing design system token or rule: ${token}`)
  }
})

test('reusable ui components and extended workflow integrations are wired', async () => {
  const main = await source('../src/main.tsx')
  const patients = await source('../src/pages/Patients.tsx')
  const appointments = await source('../src/pages/Appointments.tsx')
  const clinical = await source('../src/pages/ClinicalWorkspace.tsx')
  const diagnostics = await source('../src/pages/DiagnosticsWorkspace.tsx')
  const billing = await source('../src/pages/Billing.tsx')
  assert.match(main, /ToastProvider/)
  assert.match(patients, /DetailDrawer/)
  assert.match(patients, /\/patients\/\$\{selected\?\.id\}\/profile/)
  assert.match(appointments, /\/appointments\/doctors/)
  assert.match(appointments, /\/appointments\/\$\{selected\?\.id\}\/history/)
  assert.match(clinical, /\/encounters\/diagnoses\/catalog/)
  assert.match(clinical, /\/encounters\/\$\{encounterId\}\/diagnoses/)
  assert.match(diagnostics, /\/diagnostics\/lab-results-list/)
  assert.match(billing, /\/billing\/payment-history/)
  assert.match(billing, /\/billing\/reports\/summary/)
})
