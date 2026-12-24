import { BACKEND_URL as BASE } from '../lib/api'
import { useState } from 'react'
import {
  Settings as SettingsIcon,
  Lock,
  Download,
  ShieldAlert,
  Info,
  CheckCircle,
  Bell,
  Cpu,
} from 'lucide-react'
import { useAuth } from '../hooks/useAuth'
import { supabase, isSupabaseConfigured } from '../lib/supabase'
import Button from '../components/ui/Button'
import Card from '../components/ui/Card'
import toast from 'react-hot-toast'


export default function SettingsPage() {
  const { user, session } = useAuth()
  const [resetSent, setResetSent] = useState(false)
  const [sendingReset, setSendingReset] = useState(false)
  const [notificationsEnabled, setNotificationsEnabled] = useState(true)

  const handlePasswordReset = async () => {
    if (!user?.email) return
    setSendingReset(true)
    try {
      if (isSupabaseConfigured) {
        const { error } = await supabase.auth.resetPasswordForEmail(user.email, {
          redirectTo: `${window.location.origin}/auth`,
        })
        if (error) throw error
      }
      setResetSent(true)
      toast.success(`Password reset email sent to ${user.email}`)
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : 'Failed to send reset email')
    } finally {
      setSendingReset(false)
    }
  }

  const handleExportData = async () => {
    try {
      toast.loading('Preparing data export...', { id: 'export' })
      const headers: HeadersInit = {}
      if (session?.access_token) {
        headers['Authorization'] = `Bearer ${session.access_token}`
      }

      const profileRes = await fetch(BASE + '/api/v1/profile/me', { headers })
      if (!profileRes.ok) throw new Error()
      const profileData = await profileRes.json()
      const historyData: unknown[] = []
      for (let page = 1; ; page++) {
        const res = await fetch(BASE + '/api/v1/screening/history?page=' + page + '&page_size=50', { headers })
        if (!res.ok) throw new Error()
        const records = await res.json()
        if (!Array.isArray(records)) throw new Error()
        historyData.push(...records)
        if (records.length < 50) break
      }

      const exportPayload = {
        exported_at: new Date().toISOString(),
        user_id: user?.id,
        email: user?.email,
        profile: profileData,
        screenings: historyData,
        disclaimer: 'HepatoCare AI data export is for patient personal record keeping only.',
      }

      const blob = new Blob([JSON.stringify(exportPayload, null, 2)], { type: 'application/json' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `hepatocare_export_${new Date().toISOString().substring(0, 10)}.json`
      document.body.appendChild(a)
      a.click()
      document.body.removeChild(a)
      URL.revokeObjectURL(url)

      toast.success('Data exported successfully', { id: 'export' })
    } catch {
      toast.error('Failed to export data', { id: 'export' })
    }
  }

  return (
    <div className="p-6 max-w-3xl mx-auto space-y-6">
      {/* Header */}
      <div>
        <h1 className="text-2xl font-bold text-slate-900 flex items-center gap-2">
          <SettingsIcon className="w-6 h-6 text-teal-700" />
          Settings
        </h1>
        <p className="text-slate-500 text-sm mt-0.5">
          Manage your account preferences, security, and medical data
        </p>
      </div>

      {/* Security & Authentication */}
      <Card title="Security & Authentication">
        <div className="space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 p-4 bg-slate-50 rounded-xl border border-slate-100">
            <div>
              <p className="font-semibold text-slate-800 text-sm flex items-center gap-1.5">
                <Lock className="w-4 h-4 text-teal-700" /> Password Reset
              </p>
              <p className="text-xs text-slate-500 mt-0.5">
                {isSupabaseConfigured ? `Send a password recovery link to ${user?.email || 'your email'}` : 'Email recovery is unavailable for local SQLite accounts.'}
              </p>
            </div>
            <Button
              onClick={handlePasswordReset}
              variant="outline"
              size="sm"
              loading={sendingReset}
              disabled={!isSupabaseConfigured || resetSent}
            >
              {resetSent ? (
                <span className="flex items-center text-teal-700">
                  <CheckCircle className="w-4 h-4 mr-1 text-teal-600" /> Sent
                </span>
              ) : (
                'Send Reset Link'
              )}
            </Button>
          </div>

          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 p-4 bg-slate-50 rounded-xl border border-slate-100">
            <div>
              <p className="font-semibold text-slate-800 text-sm flex items-center gap-1.5">
                <Bell className="w-4 h-4 text-teal-700" /> Screening Reminders
              </p>
              <p className="text-xs text-slate-500 mt-0.5">
                Periodic reminders for follow-up liver function screenings
              </p>
            </div>
            <label className="relative inline-flex items-center cursor-pointer">
              <input
                type="checkbox"
                checked={notificationsEnabled}
                onChange={() => setNotificationsEnabled(!notificationsEnabled)}
                className="sr-only peer"
              />
              <div className="w-11 h-6 bg-slate-300 peer-focus:outline-none rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-slate-300 after:border after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:bg-teal-600" />
            </label>
          </div>
        </div>
      </Card>

      {/* Medical Data Management */}
      <Card title="Medical Data & Privacy">
        <div className="space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 p-4 bg-slate-50 rounded-xl border border-slate-100">
            <div>
              <p className="font-semibold text-slate-800 text-sm flex items-center gap-1.5">
                <Download className="w-4 h-4 text-teal-700" /> Export Medical Records
              </p>
              <p className="text-xs text-slate-500 mt-0.5">
                Download a complete copy of all your screening inputs and AI predictions (JSON)
              </p>
            </div>
            <Button onClick={handleExportData} variant="outline" size="sm">
              <Download className="w-4 h-4 mr-1.5" /> Export Data
            </Button>
          </div>

          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 p-4 bg-red-50 rounded-xl border border-red-100">
            <div>
              <p className="font-semibold text-red-900 text-sm flex items-center gap-1.5">
                <ShieldAlert className="w-4 h-4 text-red-600" /> Screening history
              </p>
              <p className="text-xs text-red-700 mt-0.5">
                Screening records are stored in your account. Deletion is unavailable here.
              </p>
            </div>
          </div>
        </div>
      </Card>

      {/* System & AI Architecture Info */}
      <Card title="System & AI Architecture">
        <div className="space-y-3 text-xs text-slate-600 leading-relaxed">
          <div className="flex items-center justify-between py-2 border-b border-slate-100">
            <span className="font-medium text-slate-700 flex items-center gap-1.5">
              <Cpu className="w-3.5 h-3.5 text-teal-700" /> Machine Learning Architecture
            </span>
            <span className="font-mono bg-teal-50 text-teal-800 px-2.5 py-0.5 rounded-full font-semibold">
              Hybrid MLP + Random Forest
            </span>
          </div>

          <div className="flex items-center justify-between py-2 border-b border-slate-100">
            <span className="font-medium text-slate-700">Validated Input Features</span>
            <span className="font-semibold text-slate-900">10 Clinical & Lifestyle Features</span>
          </div>

          <div className="flex items-center justify-between py-2 border-b border-slate-100">
            <span className="font-medium text-slate-700">Medical Document Validation</span>
            <span className="font-semibold text-slate-900">5-Layer Deep Verification</span>
          </div>

          <div className="flex items-center justify-between py-2 border-b border-slate-100">
            <span className="font-medium text-slate-700">System Version</span>
            <span className="font-mono text-slate-500">v1.0.0 (MVP Academic Support)</span>
          </div>

          <div className="mt-4 p-3 bg-amber-50 border border-amber-200 rounded-xl flex items-start gap-2 text-amber-900">
            <Info className="w-4 h-4 text-amber-700 flex-shrink-0 mt-0.5" />
            <p className="text-[11px] leading-relaxed">
              <span className="font-bold">Clinical Disclaimer:</span> HepatoCare AI is an academic screening support system. It is not approved as an independent clinical diagnostic device. Model outputs must be evaluated by a certified hepatologist or physician.
            </p>
          </div>
        </div>
      </Card>

    </div>
  )
}
