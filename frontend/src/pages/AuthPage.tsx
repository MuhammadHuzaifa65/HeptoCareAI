import Brand from '../components/Brand'
import liver from '../assets/liver.webp'
import { BACKEND_URL as BASE } from '../lib/api'
import { useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Eye, EyeOff, Mail, Lock, User, Calendar, CheckCircle } from 'lucide-react'
import { supabase, isSupabaseConfigured } from '../lib/supabase'
import { useAuthContext } from '../context/AuthContext'
import Button from '../components/ui/Button'
import Input from '../components/ui/Input'
import toast from 'react-hot-toast'


type Tab = 'signin' | 'signup'

interface SignUpForm {
  fullName: string
  username: string
  email: string
  dob: string
  password: string
  confirmPassword: string
  terms: boolean
}

interface SignInForm {
  email: string
  password: string
}

function validateSignUp(form: SignUpForm) {
  const errors: Partial<Record<keyof SignUpForm, string>> = {}
  if (!form.fullName.trim()) errors.fullName = 'Full name is required'
  if (!/^[a-zA-Z0-9_]{3,30}$/.test(form.username)) errors.username = 'Username must be 3-30 characters (letters, numbers, underscores)'
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(form.email)) errors.email = 'Valid email is required'
  if (!form.dob) errors.dob = 'Date of birth is required'
  if (Array.from(form.password).length < 8) {
    errors.password = 'Password must be at least 8 characters'
  } else if (!/[A-Z]/.test(form.password)) {
    errors.password = 'Password must contain at least one uppercase letter (A-Z)'
  } else if (!/[0-9]/.test(form.password)) {
    errors.password = 'Password must contain at least one number (0-9)'
  } else if (!/[!-/:-@[-`{-~]/.test(form.password)) {
    errors.password = 'Include a special character such as !, @ or #'
  }
  if (form.password !== form.confirmPassword) errors.confirmPassword = 'Passwords do not match'
  if (!form.terms) errors.terms = 'Please accept the Terms of Service and Privacy Policy to continue.'
  return errors
}

function SignupPolicy({title, children}: {title: string; children: React.ReactNode}) {
  const dialog = useRef<HTMLDialogElement>(null)
  return <>
    <button type="button" aria-haspopup="dialog" className="font-semibold text-teal-700 underline underline-offset-2"
      onClick={() => dialog.current?.showModal()}>{title}</button>
    <dialog ref={dialog} aria-label={title} className="m-auto w-[90%] max-w-md rounded-2xl p-6 text-slate-700 backdrop:bg-slate-950/40">
      <h2 className="mb-4 text-xl font-bold">{title}</h2>
      <div className="space-y-3 leading-relaxed">{children}</div>
      <button type="button" className="primary compact mt-5" onClick={() => dialog.current?.close()}>Close</button>
    </dialog>
  </>
}

export default function AuthPage() {
  const navigate = useNavigate()
  const next = new URLSearchParams(location.search).get("next")
  const destination = next && /^\/dashboard[\w/-]*$/.test(next) ? next : "/dashboard"
  const { setLocalAuth } = useAuthContext()
  const [tab, setTab] = useState<Tab>(location.search.includes('signup') ? 'signup' : 'signin')
  const [loading, setLoading] = useState(false)
  const [signUpSuccess, setSignUpSuccess] = useState(false)

  const [showPass, setShowPass] = useState(false)
  const [showConfirmPass, setShowConfirmPass] = useState(false)

  const [signInForm, setSignInForm] = useState<SignInForm>({ email: '', password: '' })
  const [signInErrors, setSignInErrors] = useState<Partial<SignInForm>>({})

  const [signUpForm, setSignUpForm] = useState<SignUpForm>({
    fullName: '', username: '', email: '', dob: '', password: '', confirmPassword: '', terms: false
  })
  const [signUpErrors, setSignUpErrors] = useState<Partial<Record<keyof SignUpForm, string>>>({})

  const handleSignIn = async (e: React.FormEvent) => {
    e.preventDefault()
    const errors: Partial<SignInForm> = {}
    if (!signInForm.email) errors.email = 'Email is required'
    if (!signInForm.password) errors.password = 'Password is required'
    setSignInErrors(errors)
    if (Object.keys(errors).length > 0) return

    setLoading(true)
    try {
      if (isSupabaseConfigured) {
        const { error } = await supabase.auth.signInWithPassword({ email: signInForm.email, password: signInForm.password })
        if (error) throw error
        navigate(destination)
      } else {
        // Local backend login
        const res = await fetch(`${BASE}/api/v1/auth/login`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ email: signInForm.email, password: signInForm.password }),
        })
        if (!res.ok) {
          const err = await res.json().catch(() => ({}))
          throw new Error(err.detail || 'Sign in failed')
        }
        const data = await res.json()
        setLocalAuth(data.access_token, {
          id: data.user_id,
          email: data.email,
          user_metadata: { full_name: 'Patient User' },
        })
        toast.success('Signed in successfully!')
        navigate(destination)
      }
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : 'Sign in failed')
    } finally {
      setLoading(false)
    }
  }

  const handleSignUp = async (e: React.FormEvent) => {
    e.preventDefault()
    const errors = validateSignUp(signUpForm)
    setSignUpErrors(errors)
    if (Object.keys(errors).length > 0) return

    setLoading(true)
    try {
      if (isSupabaseConfigured) {
        const { error } = await supabase.auth.signUp({
          email: signUpForm.email,
          password: signUpForm.password,
          options: {
            data: { full_name: signUpForm.fullName, username: signUpForm.username, dob: signUpForm.dob }
          }
        })
        if (error) throw error
        setSignUpSuccess(true)
      } else {
        // Local backend registration
        const res = await fetch(`${BASE}/api/v1/auth/register`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            full_name: signUpForm.fullName,
            username: signUpForm.username,
            email: signUpForm.email,
            password: signUpForm.password,
            confirm_password: signUpForm.confirmPassword,
            date_of_birth: signUpForm.dob,
          }),
        })
        if (!res.ok) {
          const err = await res.json().catch(() => ({}))
          throw new Error(Array.isArray(err.detail) ? err.detail[0].msg : err.detail || 'Registration failed')
        }
        toast.success('Account created! Logging you in...')
        // Auto-login
        const loginRes = await fetch(`${BASE}/api/v1/auth/login`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ email: signUpForm.email, password: signUpForm.password }),
        })
        if (loginRes.ok) {
          const data = await loginRes.json()
          setLocalAuth(data.access_token, {
            id: data.user_id,
            email: data.email,
            user_metadata: { full_name: signUpForm.fullName, username: signUpForm.username, dob: signUpForm.dob },
          })
          navigate('/dashboard', { replace: true })
        } else {
          setTab('signin')
        }
      }
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : 'Sign up failed')
    } finally {
      setLoading(false)
    }
  }

  const handleGoogleSignIn = async () => {
    await supabase.auth.signInWithOAuth({
      provider: 'google',
      options: { redirectTo: `${window.location.origin}/auth/callback` }
    })
  }

  const handleForgotPassword = async () => {
    if (!signInForm.email) { toast.error('Enter your email first'); return }
    try {
      if (isSupabaseConfigured) {
        const { error } = await supabase.auth.resetPasswordForEmail(signInForm.email, { redirectTo: `${window.location.origin}/auth/reset` })
        if (error) throw error
      } else {
        await fetch(`${BASE}/api/v1/auth/reset-password`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ email: signInForm.email }),
        })
      }
      toast.success('Password reset email sent!')
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : 'Failed to send reset email')
    }
  }

  return (
    <div className="auth-page">
      <aside>
        <Brand/>
        <div>
          <p className="eyebrow">Your workspace</p>
          <h2>Your liver health,<br/>in one place.</h2>
          <img src={liver} alt=""/>
        </div>
        <p className="text-sm text-slate-600">For research use only. Review results with a clinician.</p>
      </aside>
      <div className="auth-content">
        <div className="w-full max-w-md">
          <div className="mb-8 lg:hidden"><Brand/></div>
          <a href="/" className="text-sm text-teal-700 font-semibold">← Back to home</a>
          <h1 className="text-3xl font-extrabold mt-5 mb-2">{tab === 'signin' ? 'Welcome back' : 'Create your account'}</h1>
          <p className="text-sm text-slate-600 mb-6">{tab === 'signin' ? 'Sign in to access your screenings and saved results.' : 'Enter your details to get started with HepatoCare AI.'}</p>
          {/* Tab switcher */}
          <div className="flex bg-slate-100 rounded-xl p-1 mb-6">
            {(['signin', 'signup'] as Tab[]).map(t => (
              <button key={t} onClick={() => setTab(t)}
                className={`flex-1 py-2 text-sm font-medium rounded-lg transition-all ${tab === t ? 'bg-white shadow-sm text-teal-700' : 'text-slate-500'}`}>
                {t === 'signin' ? 'Sign In' : 'Sign Up'}
              </button>
            ))}
          </div>

          {tab === 'signin' ? (
            <form onSubmit={handleSignIn} className="space-y-4">
              <Input label="Email" type="email" placeholder="you@example.com"
                leftIcon={<Mail className="w-4 h-4" />}
                value={signInForm.email} onChange={e => setSignInForm(f => ({ ...f, email: e.target.value }))}
                error={signInErrors.email} />
              <Input label="Password" type={showPass ? 'text' : 'password'} placeholder="••••••••"
                leftIcon={<Lock className="w-4 h-4" />}
                rightIcon={<button type="button" aria-label={showPass ? "Hide password" : "Show password"} onClick={() => setShowPass(s => !s)}>{showPass ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}</button>}
                value={signInForm.password} onChange={e => setSignInForm(f => ({ ...f, password: e.target.value }))}
                error={signInErrors.password} />
              <div className="flex items-center justify-between">
                {isSupabaseConfigured && <button type="button" onClick={handleForgotPassword} className="text-sm text-teal-700 hover:underline">Forgot password?</button>}
              </div>
              <Button type="submit" fullWidth loading={loading}>Sign In</Button>

              {isSupabaseConfigured && <><div className="relative flex items-center gap-3 my-2">
                <div className="flex-1 h-px bg-slate-200" />
                <span className="text-xs text-slate-400">or</span>
                <div className="flex-1 h-px bg-slate-200" />
              </div>

              <button type="button" onClick={handleGoogleSignIn}
                className="w-full flex items-center justify-center gap-2 py-2.5 border border-slate-300 rounded-xl text-sm text-slate-700 hover:bg-slate-50 transition-colors">
                <svg className="w-5 h-5" viewBox="0 0 24 24">
                  <path d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z" fill="#4285F4"/>
                  <path d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z" fill="#34A853"/>
                  <path d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z" fill="#FBBC05"/>
                  <path d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z" fill="#EA4335"/>
                </svg>
                Continue with Google
              </button></>}
            </form>
          ) : (
            signUpSuccess ? (
              <div className="text-center py-6">
                <CheckCircle className="w-12 h-12 text-green-500 mx-auto mb-3" />
                <h3 className="text-lg font-semibold text-slate-900 mb-2">Account Created!</h3>
                <p className="text-sm text-slate-600">Please check your email to verify your account.</p>
                <button onClick={() => setTab('signin')} className="mt-4 text-sm text-teal-700 hover:underline">Go to Sign In</button>
              </div>
            ) : (
              <form onSubmit={handleSignUp} className="space-y-4">
                <Input label="Full Name" type="text" placeholder="John Doe"
                  leftIcon={<User className="w-4 h-4" />}
                  value={signUpForm.fullName} onChange={e => setSignUpForm(f => ({ ...f, fullName: e.target.value }))}
                  error={signUpErrors.fullName} />
                <Input label="Username" type="text" placeholder="johndoe123" helperText="Choose a unique username. Capitalization does not make it different."
                  leftIcon={<User className="w-4 h-4" />}
                  value={signUpForm.username} onChange={e => setSignUpForm(f => ({ ...f, username: e.target.value }))}
                  error={signUpErrors.username} />
                <Input label="Email" type="email" placeholder="you@example.com"
                  leftIcon={<Mail className="w-4 h-4" />}
                  value={signUpForm.email} onChange={e => setSignUpForm(f => ({ ...f, email: e.target.value }))}
                  error={signUpErrors.email} />
                <Input label="Date of Birth" type="date"
                  leftIcon={<Calendar className="w-4 h-4" />}
                  value={signUpForm.dob} onChange={e => setSignUpForm(f => ({ ...f, dob: e.target.value }))}
                  error={signUpErrors.dob} />
                <Input label="Password" type={showPass ? 'text' : 'password'} placeholder="Create a password" helperText="Use 8 or more characters with an uppercase letter, a number and a special character such as !, @ or #."
                  leftIcon={<Lock className="w-4 h-4" />}
                  rightIcon={<button type="button" aria-label={showPass ? "Hide password" : "Show password"} onClick={() => setShowPass(s => !s)}>{showPass ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}</button>}
                  value={signUpForm.password} onChange={e => setSignUpForm(f => ({ ...f, password: e.target.value }))}
                  error={signUpErrors.password} />
                <Input label="Confirm Password" type={showConfirmPass ? 'text' : 'password'} placeholder="Repeat password"
                  leftIcon={<Lock className="w-4 h-4" />}
                  rightIcon={<button type="button" aria-label="Toggle password confirmation" onClick={() => setShowConfirmPass(s => !s)}>{showConfirmPass ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}</button>}
                  value={signUpForm.confirmPassword} onChange={e => setSignUpForm(f => ({ ...f, confirmPassword: e.target.value }))}
                  error={signUpErrors.confirmPassword} />
                <div className="flex items-start gap-2 text-sm text-slate-600">
                  <input id="signup-consent" type="checkbox" aria-label="I accept the Terms of Service and Privacy Policy"
                    checked={signUpForm.terms} onChange={e => setSignUpForm(f => ({ ...f, terms: e.target.checked }))}
                    className="rounded mt-0.5 size-4 shrink-0 accent-teal-700" />
                  <div>
                    <label htmlFor="signup-consent">I accept the </label>
                    <SignupPolicy title="Terms of Service">
                      <p>HepatoCare AI is a research tool. Review results with a qualified clinician before making health decisions.</p>
                      <p>Use your own account, keep your password private and upload only records you have permission to share.</p>
                      <p>Paid services require an approved payment. Each approval adds one calendar month of access. Renewals are manual.</p>
                    </SignupPolicy>{' and '}
                    <SignupPolicy title="Privacy Policy">
                      <p>We store your account details, profile, screening responses, scan results and payment records to provide services and manage your membership.</p>
                      <p>Authorized administrators can view your profile, screening results and payment receipts. Hide unrelated personal details on receipts.</p>
                      <p>Optional external processing can send an image or scan to a hosted service when you consent. Only share de-identified files for those features.</p>
                    </SignupPolicy>.
                  </div>
                </div>
                {signUpErrors.terms && <p className="text-xs text-red-600">{signUpErrors.terms}</p>}
                <Button type="submit" fullWidth loading={loading}>Create Account</Button>

                {isSupabaseConfigured && <><div className="relative flex items-center gap-3 my-2">
                  <div className="flex-1 h-px bg-slate-200" />
                  <span className="text-xs text-slate-400">or</span>
                  <div className="flex-1 h-px bg-slate-200" />
                </div>

                <button type="button" onClick={handleGoogleSignIn}
                  className="w-full flex items-center justify-center gap-2 py-2.5 border border-slate-300 rounded-xl text-sm text-slate-700 hover:bg-slate-50 transition-colors">
                  <svg className="w-5 h-5" viewBox="0 0 24 24">
                    <path d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z" fill="#4285F4"/>
                    <path d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z" fill="#34A853"/>
                    <path d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z" fill="#FBBC05"/>
                    <path d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z" fill="#EA4335"/>
                  </svg>
                  Continue with Google
                </button></>}
              </form>
            )
          )}
        </div>
      </div>
    </div>
  )
}
