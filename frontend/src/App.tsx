import type { ReactNode } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import { useAuth } from './lib/auth'
import AppShell from './components/AppShell'
import Login from './pages/Login'
import Dashboard from './pages/Dashboard'
import Patients from './pages/Patients'
import Appointments from './pages/Appointments'
import ResourcePage from './pages/ResourcePage'
import AdminConsole from './pages/AdminConsole'
import Pharmacy from './pages/Pharmacy'
import Billing from './pages/Billing'
import ClinicalWorkspace from './pages/ClinicalWorkspace'
import DiagnosticsWorkspace from './pages/DiagnosticsWorkspace'
import PatientPortal from './pages/PatientPortal'
import Settings from './pages/Settings'
import Privacy from './pages/Privacy'
import { Loading } from './components/Primitives'

function Protected() {
  const { user, loading } = useAuth()
  if (loading) return <Loading />
  return user ? <AppShell /> : <Navigate to="/login" replace />
}

function RoleOnly({ roles, children }: { roles: string[]; children: ReactNode }) {
  const { user } = useAuth()
  const allowed = !!user?.is_superuser || !!user?.roles?.some(
    (role) => role === 'Admin' || role === 'Super Admin' || roles.includes(role),
  )
  return allowed ? children : <Navigate to="/" replace />
}

function PatientOnly({ children }: { children: ReactNode }) {
  const { user } = useAuth()
  const allowed = !user?.is_superuser && user?.roles?.includes('Patient') && !user.roles.some((role) => ['Admin', 'Super Admin', 'Doctor', 'Nurse', 'Receptionist'].includes(role))
  return allowed ? children : <Navigate to="/" replace />
}

function AdminOnly({ children }: { children: ReactNode }) {
  const { user } = useAuth()
  const allowed = !!user?.is_superuser || !!user?.roles?.some((role) => role === 'Admin' || role === 'Super Admin')
  return allowed ? children : <Navigate to="/" replace />
}

export default function App() {
  const { user } = useAuth()
  return (
    <Routes>
      <Route path="/login" element={user ? <Navigate to="/" replace /> : <Login />} />
      <Route path="/privacy" element={<Privacy />} />
      <Route element={<Protected />}>
        <Route index element={<Dashboard />} />
        <Route path="my-health" element={<PatientOnly><PatientPortal /></PatientOnly>} />
        <Route path="appointments" element={<RoleOnly roles={['Doctor', 'Nurse', 'Receptionist', 'Patient']}><Appointments /></RoleOnly>} />
        <Route path="patients" element={<RoleOnly roles={['Doctor', 'Nurse', 'Receptionist', 'Pharmacist', 'Lab Technician', 'Accountant', 'Patient']}><Patients /></RoleOnly>} />
        <Route
          path="clinical"
          element={
            <RoleOnly roles={['Super Admin', 'Admin', 'Doctor', 'Nurse']}>
              <ClinicalWorkspace />
            </RoleOnly>
          }
        />
        <Route
          path="diagnostics"
          element={
            <RoleOnly roles={['Super Admin', 'Admin', 'Doctor', 'Nurse', 'Lab Technician']}>
              <DiagnosticsWorkspace />
            </RoleOnly>
          }
        />
        <Route
          path="pharmacy"
          element={
            <RoleOnly roles={['Super Admin', 'Admin', 'Pharmacist']}>
              <Pharmacy />
            </RoleOnly>
          }
        />
        <Route
          path="billing"
          element={
            <RoleOnly roles={['Super Admin', 'Admin', 'Accountant', 'Patient']}>
              <Billing />
            </RoleOnly>
          }
        />
        <Route path="admin" element={<AdminOnly><AdminConsole /></AdminOnly>} />
        <Route path="settings" element={<AdminOnly><Settings /></AdminOnly>} />
      </Route>
      <Route path="*" element={<Navigate to={user ? '/' : '/login'} replace />} />
    </Routes>
  )
}
