import { createContext, useContext } from 'react'
import type { Session, User } from '@supabase/supabase-js'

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

export const AuthContext = createContext<AuthContextType>({
  session: null,
  user: null,
  loading: true,
  signOut: async () => {},
  isConfigured: false,
  setLocalAuth: () => {},
})

export function useAuth() {
  return useContext(AuthContext)
}

export default useAuth
