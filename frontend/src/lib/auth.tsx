import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { api } from './api'

export type User = {
  id: number
  username: string
  email: string
  full_name: string
  is_active: boolean
  is_superuser: boolean
  roles: string[]
  is_impersonating?: boolean
  impersonated_by?: string | null
  impersonation_session_id?: number | null
}

type TokenResponse = { access_token: string; refresh_token: string }
type AuthValue = {
  user: User | null
  loading: boolean
  login: (username: string, password: string) => Promise<void>
  logout: () => Promise<void>
  beginImpersonation: (token: string, sessionId: number) => Promise<void>
  endImpersonation: () => Promise<void>
}

const AuthContext = createContext<AuthValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let active = true
    const clearSession = () => {
      setUser(null)
      setLoading(false)
    }
    window.addEventListener('clinicos:auth-expired', clearSession)

    const accessToken = sessionStorage.getItem('clinicos_access_token')
    if (!accessToken) {
      setLoading(false)
    } else {
      api<User>('/auth/me')
        .then((profile) => { if (active) setUser(profile) })
        .catch(() => {
          sessionStorage.removeItem('clinicos_access_token')
          sessionStorage.removeItem('clinicos_refresh_token')
          if (active) setUser(null)
        })
        .finally(() => { if (active) setLoading(false) })
    }

    return () => {
      active = false
      window.removeEventListener('clinicos:auth-expired', clearSession)
    }
  }, [])

  async function login(username: string, password: string) {
    const body = new URLSearchParams({ username, password })
    const tokens = await api<TokenResponse>('/auth/token', {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body,
    })
    sessionStorage.setItem('clinicos_access_token', tokens.access_token)
    sessionStorage.setItem('clinicos_refresh_token', tokens.refresh_token)
    try {
      const profile = await api<User>('/auth/me')
      setUser(profile)
    } catch (error) {
      sessionStorage.removeItem('clinicos_access_token')
      sessionStorage.removeItem('clinicos_refresh_token')
      throw error
    }
  }

  async function logout() {
    try {
      const sessionId = sessionStorage.getItem('clinicos_impersonation_session')
      if (sessionId) {
        const ended = await api<{ access_token: string }>(`/admin/impersonation/${sessionId}/end`, { method: 'POST', body: JSON.stringify({}) })
        sessionStorage.setItem('clinicos_access_token', ended.access_token)
        sessionStorage.removeItem('clinicos_impersonation_session')
        sessionStorage.removeItem('clinicos_admin_access_token')
      }
      // A preflight request lets the API client rotate an expired refresh token first.
      // Read the token after that request so logout revokes the latest rotated token.
      if (sessionStorage.getItem('clinicos_refresh_token')) {
        try { await api<User>('/auth/me') } catch { /* An expired session is cleared below. */ }
        const latestRefreshToken = sessionStorage.getItem('clinicos_refresh_token')
        if (latestRefreshToken && sessionStorage.getItem('clinicos_access_token')) {
          await api('/auth/logout', { method: 'POST', body: JSON.stringify({ refresh_token: latestRefreshToken }) })
        }
      }
    } catch {
      // Always clear the local session; the server-side refresh token will expire if revocation failed.
    } finally {
      sessionStorage.removeItem('clinicos_access_token')
      sessionStorage.removeItem('clinicos_refresh_token')
      sessionStorage.removeItem('clinicos_admin_access_token')
      sessionStorage.removeItem('clinicos_impersonation_session')
      setUser(null)
    }
  }

  async function beginImpersonation(token: string, sessionId: number) {
    const current = sessionStorage.getItem('clinicos_access_token')
    if (!current) throw new Error('No administrator session is active')
    sessionStorage.setItem('clinicos_admin_access_token', current)
    sessionStorage.setItem('clinicos_impersonation_session', String(sessionId))
    sessionStorage.setItem('clinicos_access_token', token)
    try {
      const profile = await api<User>('/auth/me')
      setUser(profile)
    } catch (error) {
      sessionStorage.setItem('clinicos_access_token', current)
      sessionStorage.removeItem('clinicos_admin_access_token')
      sessionStorage.removeItem('clinicos_impersonation_session')
      throw error
    }
  }

  async function endImpersonation() {
    const sessionId = sessionStorage.getItem('clinicos_impersonation_session')
    if (!sessionId) throw new Error('No impersonation session is active')
    const result = await api<{ access_token: string }>(`/admin/impersonation/${sessionId}/end`, {
      method: 'POST',
      body: JSON.stringify({}),
    })
    sessionStorage.setItem('clinicos_access_token', result.access_token)
    sessionStorage.removeItem('clinicos_admin_access_token')
    sessionStorage.removeItem('clinicos_impersonation_session')
    const profile = await api<User>('/auth/me')
    setUser(profile)
  }

  const value = useMemo<AuthValue>(() => ({ user, loading, login, logout, beginImpersonation, endImpersonation }), [user, loading])
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const value = useContext(AuthContext)
  if (!value) throw new Error('useAuth must be used within AuthProvider')
  return value
}
