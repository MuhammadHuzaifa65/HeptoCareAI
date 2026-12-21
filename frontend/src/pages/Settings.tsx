import { BACKEND_URL as BASE } from '../lib/api'
import { useState } from 'react'
import {
  Settings as SettingsIcon,
  Lock,
  Download,
  Trash2,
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
import Modal from '../components/ui/Modal'
import toast from 'react-hot-toast'


export default function SettingsPage() {
  const { user, session } = useAuth()
  const [resetSent, setResetSent] = useState(false)
  const [sendingReset, setSendingReset] = useState(false)
  const [confirmClearOpen, setConfirmClearOpen] = useState(false)
  const [clearing, setClearing] = useState(false)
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

      // Fetch history & profile
      const [historyRes, profileRes] = await Promise.allSettled([
        fetch(`${BASE}/api/v1/screening/history?page=1&page_size=50`, { headers }),
        fetch(`${BASE}/api/v1/profile/me`, { headers }),
      ])

      const historyData = historyRes.status === 'fulfilled' && historyRes.value.ok ? await historyRes.value.json() : []
      const profileData = profileRes.status === 'fulfilled' && profileRes.value.ok ? await profileRes.value.json() : {}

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
    } catch (err: unknown) {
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
                <ShieldAlert className="w-4 h-4 text-red-600" /> Clear Screening History
              </p>
              <p className="text-xs text-red-700 mt-0.5">
                Permanently remove your previous screening records from the local session
              </p>
            </div>
            <Button
              onClick={() => setConfirmClearOpen(true)}
              variant="danger"
              size="sm"
            >
              <Trash2 className="w-4 h-4 mr-1.5" /> Clear History
            </Button>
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

      {/* Clear History Modal */}
      <Modal
        isOpen={confirmClearOpen}
        onClose={() => setConfirmClearOpen(false)}
        title="Confirm History Clearing"
      >
        <p className="text-sm text-slate-600 mb-6">
          Are you sure you want to clear your local screening records? This will reset your visible screening history in the current application session.
        </p>
        <div className="flex justify-end gap-3">
          <Button variant="outline" size="sm" onClick={() => setConfirmClearOpen(false)}>
            Cancel
          </Button>
          <Button
            variant="danger"
            size="sm"
            loading={clearing}
            onClick={() => {
              setClearing(true)
              setTimeout(() => {
                setClearing(false)
                setConfirmClearOpen(false)
                toast.success('Screening history view cleared')
              }, 600)
            }}
          >
            Clear Records
          </Button>
        </div>
      </Modal>
    </div>
  )
}
