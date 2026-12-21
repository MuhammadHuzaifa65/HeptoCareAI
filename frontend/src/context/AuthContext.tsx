import { BACKEND_URL } from '../lib/api'
import { createContext, useContext, useEffect, useState, ReactNode } from 'react'
import { Session, User } from '@supabase/supabase-js'
import { supabase, isSupabaseConfigured } from '../lib/supabase'

export interface LocalUser {
  id: string
  email: string
  created_at?: string
  user_metadata?: {
    full_name?: string
    username?: string
    dob?: string
  }
}

interface AuthContextType {
  session: Session | { access_token: string } | null
  user: User | LocalUser | null
  loading: boolean
  signOut: () => Promise<void>
  isConfigured: boolean
  setLocalAuth: (token: string, user: LocalUser) => void
}

const AuthContext = createContext<AuthContextType>({
  session: null,
  user: null,
  loading: true,
  signOut: async () => {},
  isConfigured: false,
  setLocalAuth: () => {},
})

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | { access_token: string } | null>(null)
  const [user, setUser] = useState<User | LocalUser | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    // Keep the in-memory user and the shared API token in sync across tabs.
    if (isSupabaseConfigured) return
    const changed = (event: StorageEvent) => {
      if (!event.key || event.key === 'hepatocare_access_token') window.location.reload()
    }
    window.addEventListener('storage', changed)
    return () => window.removeEventListener('storage', changed)
  }, [])

  useEffect(() => {
    // Mode 1: Supabase
    if (isSupabaseConfigured) {
      supabase.auth.getSession().then(({ data: { session } }) => {
        setSession(session)
        setUser(session?.user ?? null)
        setLoading(false)
      })

      const { data: { subscription } } = supabase.auth.onAuthStateChange((_event, session) => {
        setSession(session)
        setUser(session?.user ?? null)
      })

      return () => subscription.unsubscribe()
    }

    // Mode 2: Local standalone mode
    const storedToken = localStorage.getItem('hepatocare_access_token')
    if (!storedToken) {
      setLoading(false)
      return
    }
    let cancelled = false
    fetch(BACKEND_URL + '/api/v1/auth/me', { headers: {Authorization: 'Bearer ' + storedToken} })
      .then(async response => {
        if (!response.ok) throw new Error()
        const profile = await response.json()
        if (!cancelled) {
          setUser({id:profile.id, email:profile.email, user_metadata:profile})
          setSession({access_token:storedToken})
        }
      }).catch(() => {
        if (!cancelled) {
          localStorage.removeItem('hepatocare_access_token')
          localStorage.removeItem('hepatocare_user')
        }
      }).finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [])

  const setLocalAuth = (token: string, userData: LocalUser) => {
    localStorage.setItem('hepatocare_access_token', token)
    localStorage.setItem('hepatocare_user', JSON.stringify(userData))
    setSession({ access_token: token })
    setUser(userData)
  }

  const signOut = async () => {
    if (isSupabaseConfigured) {
      await supabase.auth.signOut()
    }
    localStorage.removeItem('hepatocare_access_token')
    localStorage.removeItem('hepatocare_user')
    setSession(null)
    setUser(null)
  }

  return (
    <AuthContext.Provider
      value={{
        session,
        user,
        loading,
        signOut,
        isConfigured: isSupabaseConfigured,
        setLocalAuth,
      }}
    >
      {children}
    </AuthContext.Provider>
  )
}

export function useAuthContext() {
  return useContext(AuthContext)
}
