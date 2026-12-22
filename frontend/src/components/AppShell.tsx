import { NavLink, Outlet, useLocation } from 'react-router-dom'
import type { LucideIcon } from 'lucide-react'
import {
  Activity, CalendarDays, CreditCard, FlaskConical, LayoutDashboard, LogOut, Moon,
  Pill, Settings2, ShieldCheck, Sun, Users, Stethoscope, Menu, X,
  PanelLeftClose, PanelLeftOpen, HeartPulse, ClipboardList,
} from 'lucide-react'
import { useState } from 'react'
import { useAuth } from '../lib/auth'
import { Breadcrumbs } from './common/Breadcrumbs'

type NavItem = { label: string; to: string; icon: LucideIcon; roles?: string[] }
const nav: NavItem[] = [
  { label: 'Overview', to: '/', icon: LayoutDashboard },
  { label: 'Appointments', to: '/appointments', icon: CalendarDays, roles: ['Doctor', 'Nurse', 'Receptionist', 'Patient'] },
  { label: 'Patients', to: '/patients', icon: Users, roles: ['Doctor', 'Nurse', 'Receptionist'] },
  { label: 'Clinical workspace', to: '/clinical', icon: Stethoscope, roles: ['Doctor', 'Nurse'] },
  { label: 'Diagnostics', to: '/diagnostics', icon: FlaskConical, roles: ['Doctor', 'Nurse', 'Lab Technician'] },
  { label: 'Pharmacy', to: '/pharmacy', icon: Pill, roles: ['Pharmacist'] },
  { label: 'Billing', to: '/billing', icon: CreditCard, roles: ['Accountant', 'Patient'] },
  { label: 'My health record', to: '/my-health', icon: HeartPulse, roles: ['Patient'] },
]

export default function AppShell() {
  const { user, logout, endImpersonation } = useAuth()
  const [impersonationError, setImpersonationError] = useState('')
  const [dark, setDark] = useState(() => {
    const saved = localStorage.getItem('clinicos_theme')
    const enabled = saved ? saved === 'dark' : window.matchMedia('(prefers-color-scheme: dark)').matches
    document.documentElement.classList.toggle('dark', enabled)
    return enabled
  })
  const [mobile, setMobile] = useState(false)
  const [sidebarCollapsed, setSidebarCollapsed] = useState(() => localStorage.getItem('clinicos_sidebar_collapsed') === 'true')
  const location = useLocation()
  const roles = new Set(user?.roles || [])
  const isAdmin = !!user?.is_superuser || roles.has('Admin') || roles.has('Super Admin')
  const isPatientOnly = roles.has('Patient') && roles.size === 1
  const visibleNav = nav.filter((item) => !item.roles || isAdmin || item.roles.some((role) => roles.has(role)))
  const adminItems = [
    { label: 'Admin console', to: '/admin', icon: ShieldCheck },
    { label: 'Clinic settings', to: '/settings', icon: Settings2 },
  ]
  const activeItem = [...visibleNav, ...(isAdmin ? adminItems : [])].find((item) => item.to === location.pathname)
  const visibleTitle = activeItem?.label || (location.pathname === '/my-health' ? 'My health record' : 'Workspace')
  const activeTitle = isPatientOnly && visibleTitle === 'Patients' ? 'My profile' : isPatientOnly && visibleTitle === 'Appointments' ? 'My appointments' : isPatientOnly && visibleTitle === 'Billing' ? 'My bills & payments' : visibleTitle

  function toggleSidebar() {
    setSidebarCollapsed((current) => {
      const next = !current
      localStorage.setItem('clinicos_sidebar_collapsed', String(next))
      return next
    })
  }

  function toggleTheme() {
    const next = !dark
    document.documentElement.classList.toggle('dark', next)
    localStorage.setItem('clinicos_theme', next ? 'dark' : 'light')
    setDark(next)
  }

  const displayName = user?.full_name || user?.username || 'Clinic user'
  const initials = displayName.split(/\s+/).map((part) => part[0]).slice(0, 2).join('').toUpperCase() || 'U'
  const roleLabel = user?.roles?.join(' · ') || (user?.is_superuser ? 'Super Admin' : 'Clinic user')

  return (
    <div className="app-root min-h-screen min-w-0">
      {mobile && <button aria-label="Close navigation" onClick={() => setMobile(false)} className="mobile-nav-backdrop fixed inset-0 z-30 lg:hidden" />}

      <aside className={`app-sidebar fixed inset-y-0 left-0 z-40 flex h-dvh min-h-0 flex-col overflow-hidden px-3 py-4 lg:translate-x-0 ${sidebarCollapsed ? 'is-collapsed lg:w-[76px]' : 'lg:w-[252px]'} w-[270px] ${mobile ? 'translate-x-0' : '-translate-x-full'}`}>
        <div className="sidebar-brand mb-6 flex shrink-0 items-center justify-between px-2 py-1">
          <div className="flex min-w-0 items-center gap-3">
            <div className="brand-mark"><Activity size={19} strokeWidth={2.1} /></div>
            <div className="sidebar-brand-copy min-w-0">
              <div className="whitespace-nowrap text-[15px] font-bold tracking-tight">ClinicOS <span>AI</span></div>
              <div className="mt-0.5 text-[9px] font-semibold uppercase tracking-[.16em]">Care operations</div>
            </div>
          </div>
          <button className="sidebar-mobile-close shrink-0 lg:hidden" onClick={() => setMobile(false)} aria-label="Close navigation"><X size={18} /></button>
        </div>

        <div className="flex min-h-0 flex-1 flex-col">
          <div className="sidebar-section-label mb-2 shrink-0 px-3">Workspace</div>
          <nav aria-label="Main navigation" className="sidebar-scroll min-h-0 flex-1 space-y-1 overflow-y-auto overflow-x-hidden overscroll-contain pb-3 pr-1">
            {visibleNav.map((item) => {
              const label = isPatientOnly && item.to === '/appointments' ? 'My appointments' : isPatientOnly && item.to === '/patients' ? 'My profile' : item.label
              return (
                <NavLink key={item.to} to={item.to} title={label} end={item.to === '/'} onClick={() => setMobile(false)} className={({ isActive }) => `sidebar-link ${isActive ? 'active' : ''}`}>
                  <item.icon className="sidebar-link-icon" aria-hidden="true" />
                  <span className="sidebar-link-label">{label}</span>
                </NavLink>
              )
            })}
            {isAdmin && <>
              <div className="sidebar-section-label mb-2 mt-7 px-3">Administration</div>
              {adminItems.map((item) => <NavLink key={item.to} to={item.to} title={item.label} onClick={() => setMobile(false)} className={({ isActive }) => `sidebar-link ${isActive ? 'active' : ''}`}>
                <item.icon className="sidebar-link-icon" aria-hidden="true" /><span className="sidebar-link-label">{item.label}</span>
              </NavLink>)}
            </>}
          </nav>

          <div className="sidebar-note mt-3 shrink-0">
            <div className="flex items-center gap-2"><ClipboardList size={14} /><span>Clinical decision support</span></div>
            <p>Risk indicators support follow-up. They are not diagnoses.</p>
          </div>

          <div className="sidebar-account mt-3 shrink-0">
            <div className="flex min-w-0 items-center gap-3">
              <div className="sidebar-avatar">{initials}</div>
              <div className="sidebar-account-copy min-w-0 flex-1"><div className="truncate text-xs font-bold">{displayName}</div><div className="mt-0.5 truncate text-[10px]">{roleLabel}</div></div>
            </div>
            <button onClick={() => void logout()} title="Sign out" className="sidebar-signout mt-3 flex w-full items-center justify-center gap-2 px-3 py-2.5 text-xs font-bold"><LogOut size={15} className="shrink-0" /><span className="sidebar-signout-label">Sign out</span></button>
          </div>
        </div>
      </aside>

      <div className={`app-main min-h-screen w-full min-w-0 overflow-x-clip transition-[padding] duration-200 ${sidebarCollapsed ? 'lg:pl-[76px]' : 'lg:pl-[252px]'}`}>
        <header className="app-topbar sticky top-0 z-20 flex h-[68px] items-center justify-between px-5 md:px-7">
          <div className="flex min-w-0 items-center gap-3">
            <button onClick={() => { if (window.matchMedia('(min-width: 1024px)').matches) toggleSidebar(); else setMobile(true) }} className="nav-toggle" aria-label="Toggle navigation" title="Collapse or expand navigation">
              <span className="hidden lg:block">{sidebarCollapsed ? <PanelLeftOpen size={18} /> : <PanelLeftClose size={18} />}</span>
              <span className="lg:hidden"><Menu size={18} /></span>
            </button>
            <div className="min-w-0">
              <div className="topbar-crumb">
                <Breadcrumbs
                  items={[
                    { label: 'ClinicOS', to: '/' },
                    ...(location.pathname !== '/' ? [{ label: isAdmin && ['/admin', '/settings'].includes(location.pathname) ? 'Administration' : 'Workspace' }] : []),
                    { label: activeTitle },
                  ]}
                />
              </div>
              <div className="topbar-title">{activeTitle}</div>
            </div>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            <div className="system-status hidden items-center gap-2 sm:flex" title="Role-based access is enforced by the API"><span className="system-status-dot" /> Role-based access active</div>
            <button onClick={toggleTheme} aria-label="Toggle theme" title="Toggle light or dark theme" className="nav-icon-button">{dark ? <Sun size={16} /> : <Moon size={16} />}</button>
            <div className="topbar-user hidden text-right sm:block"><div className="max-w-[150px] truncate text-xs font-bold">{displayName}</div><div className="mt-0.5 text-[10px]">{user?.roles?.[0] || 'Clinic user'}</div></div>
            <button onClick={() => void logout()} className="topbar-logout" title="Sign out"><LogOut size={14} /><span className="hidden sm:inline">Sign out</span></button>
          </div>
        </header>

        {user?.is_impersonating && <div className="impersonation-banner flex flex-wrap items-center justify-between gap-3 px-5 py-3 text-xs"><div><strong>Impersonation active.</strong> You are viewing as {user.full_name}; started by {user.impersonated_by || 'a platform administrator'}. All actions are audited.</div><button onClick={() => endImpersonation().catch((error) => setImpersonationError((error as Error).message))} className="rounded-md px-3 py-2 font-bold">End impersonation</button></div>}
        {impersonationError && <div role="alert" className="border-b border-rose-200 bg-rose-50 px-5 py-2 text-xs text-rose-700">{impersonationError}</div>}
        <main className="app-content mx-auto w-full min-w-0 max-w-[1600px] overflow-x-clip px-5 py-6 md:px-7 md:py-8"><Outlet /></main>
        <footer className="app-footer px-8 pb-6 text-center text-[10px]">ClinicOS AI <span>·</span> Decision support only, not a diagnosis <span>·</span> <a href="/privacy">Privacy notice</a></footer>
      </div>
    </div>
  )
}
