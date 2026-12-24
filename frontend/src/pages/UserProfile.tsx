import { BACKEND_URL as BASE } from '../lib/api'
import { useState, useEffect } from 'react'
import { User, Mail, Calendar, AtSign, Clock, ShieldCheck, Edit3, Save, X } from 'lucide-react'
import { useAuth } from '../hooks/useAuth'
import { isSupabaseConfigured } from '../lib/supabase'
import Button from '../components/ui/Button'
import Input from '../components/ui/Input'
import Card from '../components/ui/Card'
import LoadingSpinner from '../components/ui/LoadingSpinner'
import toast from 'react-hot-toast'


interface ProfileData {
  id: string
  email: string
  username?: string | null
  full_name?: string | null
  date_of_birth?: string | null
  created_at?: string | null
  updated_at?: string | null
}

export default function UserProfile() {
  const { session } = useAuth()
  const [profile, setProfile] = useState<ProfileData | null>(null)
  const [loading, setLoading] = useState(true)
  const [editing, setEditing] = useState(false)
  const [saving, setSaving] = useState(false)

  // Edit form state
  const [fullName, setFullName] = useState('')
  const [username, setUsername] = useState('')
  const [dob, setDob] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    const fetchProfile = async () => {
      try {
        const headers: HeadersInit = {}
        if (session?.access_token) {
          headers['Authorization'] = `Bearer ${session.access_token}`
        }

        const res = await fetch(`${BASE}/api/v1/profile/me`, { headers, signal: controller.signal })
        if (res.ok) {
          const data = await res.json()
          setProfile(data)
          setFullName(data.full_name || '')
          setUsername(data.username || '')
          setDob(data.date_of_birth ? data.date_of_birth.substring(0, 10) : '')
        } else {
          throw new Error()
        }
      } catch {
        if (!controller.signal.aborted) toast.error('Could not load your profile. Please sign in again.')
      } finally {
        if (!controller.signal.aborted) setLoading(false)
      }
    }

    void fetchProfile()
    return () => controller.abort()
  }, [session])

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault()
    setSaving(true)
    try {
      const headers: HeadersInit = { 'Content-Type': 'application/json' }
      if (session?.access_token) {
        headers['Authorization'] = `Bearer ${session.access_token}`
      }

      const res = await fetch(`${BASE}/api/v1/profile/me`, {
        method: 'PUT',
        headers,
        body: JSON.stringify({
          full_name: fullName.trim() || undefined,
          username: username.trim() || undefined,
          date_of_birth: dob || undefined,
        }),
      })

      if (!res.ok) {
        const err = await res.json().catch(() => ({}))
        throw new Error(err.detail || 'Failed to update profile')
      }

      const updated = await res.json()
      setProfile(updated)
      setEditing(false)
      toast.success('Profile updated successfully')
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : 'Update failed')
    } finally {
      setSaving(false)
    }
  }

  if (loading) {
    return (
      <div className="flex justify-center items-center h-64">
        <LoadingSpinner size="lg" />
      </div>
    )
  }

  const initials = (profile?.full_name || profile?.email || 'HC')
    .split(' ')
    .map(w => w[0])
    .join('')
    .substring(0, 2)
    .toUpperCase()

  return (
    <div className="p-6 max-w-3xl mx-auto space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">My Profile</h1>
          <p className="text-slate-500 text-sm mt-0.5">
            Manage your personal medical profile and account details
          </p>
        </div>
        {!editing && (
          <Button onClick={() => setEditing(true)} variant="outline" size="sm">
            <Edit3 className="w-4 h-4 mr-1.5" />
            Edit Profile
          </Button>
        )}
      </div>

      {/* Main Profile Card */}
      <Card>
        <div className="flex flex-col sm:flex-row items-center sm:items-start gap-6 pb-6 border-b border-slate-100">
          <div className="w-20 h-20 rounded-2xl bg-gradient-to-br from-teal-700 to-teal-900 text-white flex items-center justify-center text-2xl font-bold shadow-md">
            {initials}
          </div>
          <div className="text-center sm:text-left flex-1">
            <h2 className="text-xl font-bold text-slate-900">
              {profile?.full_name || 'No Name Provided'}
            </h2>
            <p className="text-sm text-slate-500 mt-0.5">@{profile?.username || 'user'}</p>
            <div className="flex flex-wrap items-center justify-center sm:justify-start gap-4 mt-3 text-xs text-slate-600">
              <span className="flex items-center gap-1.5 bg-slate-100 px-3 py-1 rounded-full">
                <Mail className="w-3.5 h-3.5 text-teal-700" />
                {profile?.email}
              </span>
              <span className="flex items-center gap-1.5 bg-teal-50 text-teal-800 px-3 py-1 rounded-full">
                <ShieldCheck className="w-3.5 h-3.5 text-teal-700" />
                Verified Patient
              </span>
            </div>
          </div>
        </div>

        {/* View Mode */}
        {!editing ? (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-6">
            <div className="bg-slate-50 rounded-xl p-4 border border-slate-100">
              <span className="text-xs font-medium text-slate-400 uppercase tracking-wider flex items-center gap-1.5">
                <User className="w-3.5 h-3.5 text-teal-600" /> Full Name
              </span>
              <p className="text-base font-semibold text-slate-800 mt-1">
                {profile?.full_name || '—'}
              </p>
            </div>

            <div className="bg-slate-50 rounded-xl p-4 border border-slate-100">
              <span className="text-xs font-medium text-slate-400 uppercase tracking-wider flex items-center gap-1.5">
                <AtSign className="w-3.5 h-3.5 text-teal-600" /> Username
              </span>
              <p className="text-base font-semibold text-slate-800 mt-1">
                {profile?.username || '—'}
              </p>
            </div>

            <div className="bg-slate-50 rounded-xl p-4 border border-slate-100">
              <span className="text-xs font-medium text-slate-400 uppercase tracking-wider flex items-center gap-1.5">
                <Calendar className="w-3.5 h-3.5 text-teal-600" /> Date of Birth
              </span>
              <p className="text-base font-semibold text-slate-800 mt-1">
                {profile?.date_of_birth || 'Not specified'}
              </p>
            </div>

            <div className="bg-slate-50 rounded-xl p-4 border border-slate-100">
              <span className="text-xs font-medium text-slate-400 uppercase tracking-wider flex items-center gap-1.5">
                <Clock className="w-3.5 h-3.5 text-teal-600" /> Member Since
              </span>
              <p className="text-base font-semibold text-slate-800 mt-1">
                {profile?.created_at ? new Date(profile.created_at).toLocaleDateString() : 'Active'}
              </p>
            </div>
          </div>
        ) : (
          /* Edit Mode Form */
          <form onSubmit={handleSave} className="space-y-4 pt-6">
            <Input
              label="Full Name"
              type="text"
              value={fullName}
              onChange={e => setFullName(e.target.value)}
              placeholder="e.g. John Doe"
              required
            />
            <Input
              label="Username"
              type="text"
              value={username}
              onChange={e => setUsername(e.target.value)}
              placeholder="e.g. johndoe"
              helperText="Alphanumeric and underscores only"
              required
            />
            <Input
              label="Date of Birth"
              type="date"
              value={dob}
              onChange={e => setDob(e.target.value)}
              required
            />
            <div className="flex gap-3 justify-end pt-2">
              <Button
                type="button"
                onClick={() => setEditing(false)}
                variant="outline"
                size="sm"
                disabled={saving}
              >
                <X className="w-4 h-4 mr-1" />
                Cancel
              </Button>
              <Button type="submit" variant="primary" size="sm" loading={saving}>
                <Save className="w-4 h-4 mr-1" />
                Save Changes
              </Button>
            </div>
          </form>
        )}
      </Card>

      {/* Security & Data Privacy Card */}
      <Card title="Data Privacy & Clinical Records">
        <div className="space-y-3 text-xs text-slate-600 leading-relaxed">
          <p>
            {isSupabaseConfigured
              ? 'Profiles and screening records use Supabase. Imaging results are stored on this server.'
              : 'Your profile, screenings and scan results are saved in SQLite on this server.'}
          </p>
          <p>
            {isSupabaseConfigured
              ? 'Accepted document uploads use the configured storage bucket.'
              : 'Upload history keeps filenames and validation details. Keep your original files separately.'}
          </p>
          <p>
            Authorized administrators can review your profile, screening records and scan results.
          </p>
        </div>
      </Card>
    </div>
  )
}
