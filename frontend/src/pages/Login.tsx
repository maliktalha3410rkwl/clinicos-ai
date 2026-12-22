import { useState } from 'react'
import { Activity, ArrowRight, Eye, EyeOff, LockKeyhole, Mail, ShieldCheck, ClipboardList, CalendarDays } from 'lucide-react'
import { z } from 'zod'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { useAuth } from '../lib/auth'

const schema = z.object({
  username: z.string().min(3, 'Enter your username or email'),
  password: z.string().min(1, 'Password is required'),
})
type Values = z.infer<typeof schema>

export default function Login() {
  const { login } = useAuth()
  const [error, setError] = useState('')
  const [help, setHelp] = useState('')
  const [show, setShow] = useState(false)
  const [remember, setRemember] = useState(true)
  const [busy, setBusy] = useState(false)
  const { register, handleSubmit, formState: { errors } } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues:{username:'',password:''},
  })

  async function submit(values: Values) {
    setBusy(true)
    setError('')
    try {
      await login(values.username, values.password)
      localStorage.setItem('clinicos_remember_me', remember ? '1' : '0')
    }
    catch (e) { setError(e instanceof Error ? e.message : 'Sign in failed') }
    finally { setBusy(false) }
  }

  return (
    <main className="login-page">
      <section className="login-aside">
        <div className="login-brand">
          <div className="login-brand-mark"><Activity size={20} /></div>
          <div><strong>ClinicOS <span>AI</span></strong><small>Care operations</small></div>
        </div>

        <div className="login-aside-content">
          <div className="login-kicker"><span /> CLINIC OPERATIONS PLATFORM</div>
          <h1>Care teams, working in sync.</h1>
          <p>One secure workspace for appointments, clinical records, diagnostics, pharmacy and billing.</p>

          <div className="login-capabilities">
            <div><CalendarDays size={17} /><span><b>Coordinated scheduling</b><small>Appointments and doctor availability</small></span></div>
            <div><ClipboardList size={17} /><span><b>Connected care records</b><small>Clinical notes, prescriptions and results</small></span></div>
            <div><ShieldCheck size={17} /><span><b>Role-based access</b><small>Access scoped to your clinic responsibilities</small></span></div>
          </div>
        </div>

        <div className="login-aside-footer">CLINICOS AI <span>·</span> SECURE HEALTHCARE WORKSPACE</div>
      </section>

      <section className="login-main">
        <div className="login-form-wrap">
          <div className="login-mobile-brand"><div className="login-brand-mark"><Activity size={18} /></div><strong>ClinicOS <span>AI</span></strong></div>
          <div className="login-form-heading">
            <div className="login-eyebrow">WELCOME BACK</div>
            <h2>Sign in to your workspace</h2>
            <p>Use the account provided by your clinic administrator.</p>
          </div>

          <form onSubmit={handleSubmit(submit)} className="login-form">
            <div className="login-field">
              <label htmlFor="username">Username or email</label>
              <div className="login-input-wrap"><Mail size={16} /><input id="username" {...register('username')} className="input pl-10" placeholder="name@clinic.com" autoComplete="username" /></div>
              {errors.username && <p className="field-error">{errors.username.message}</p>}
            </div>

            <div className="login-field">
              <div className="flex items-center justify-between gap-3"><label htmlFor="password">Password</label><button type="button" onClick={() => setHelp('For a password reset, contact your clinic administrator. An authorized administrator can reset your account from Admin Console → Users → Reset password.')} className="login-help-link">Forgot password?</button></div>
              <div className="login-input-wrap"><LockKeyhole size={16} /><input id="password" {...register('password')} className="input pl-10 pr-11" type={show ? 'text' : 'password'} autoComplete="current-password" /><button type="button" onClick={() => setShow(!show)} className="login-password-toggle" aria-label={show ? 'Hide password' : 'Show password'}>{show ? <EyeOff size={16} /> : <Eye size={16} />}</button></div>
              {errors.password && <p className="field-error">{errors.password.message}</p>}
            </div>

            <div className="flex items-center justify-between gap-2 text-xs text-slate-600 dark:text-slate-300">
              <label className="inline-flex cursor-pointer items-center gap-2 font-medium">
                <input
                  type="checkbox"
                  checked={remember}
                  onChange={(e) => setRemember(e.target.checked)}
                  className="h-4 w-4 rounded border-slate-300 accent-[#0f766e]"
                />
                Remember this device
              </label>
              <span className="text-[11px] text-slate-400">Encrypted JWT session</span>
            </div>

            {error && <div role="alert" className="login-alert login-alert-error">{error}</div>}
            {help && <div role="status" className="login-alert login-alert-info">{help}</div>}

            <button disabled={busy} className="login-submit">{busy ? 'Signing in…' : 'Sign in'} <ArrowRight size={16} /></button>
          </form>

          <div className="login-first-signin"><div><ShieldCheck size={15} /><b>First sign-in?</b></div><p>Use the bootstrap email and password configured in the repository root <code>.env</code> file. Other account credentials are supplied by your clinic administrator.</p><small>Never share your password or commit your .env file.</small></div>
          <div className="login-legal">Protected access <span>·</span> Audit-ready workflows <span>·</span> Clinical decision support</div>
        </div>
      </section>
    </main>
  )
}
