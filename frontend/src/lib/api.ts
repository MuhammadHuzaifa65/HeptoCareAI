import axios from 'axios'
import { supabase, isSupabaseConfigured } from './supabase'

// In production builds served by FastAPI (e.g. Railway / Docker), default to the
// same origin unless VITE_BACKEND_URL is explicitly configured for a separate host.
export const BACKEND_URL =
  import.meta.env.VITE_BACKEND_URL ||
  (import.meta.env.PROD ? window.location.origin : 'http://localhost:8000')

export const api = axios.create({
  baseURL: `${BACKEND_URL}/api/v1`,
  headers: {
    'Content-Type': 'application/json',
  },
})

// Request interceptor to attach bearer token (Supabase or Local JWT)
api.interceptors.request.use(async (config) => {
  if (isSupabaseConfigured) {
    const { data } = await supabase.auth.getSession()
    if (data.session?.access_token) {
      config.headers.Authorization = `Bearer ${data.session.access_token}`
      return config
    }
  }

  // Local token fallback
  const localToken = localStorage.getItem('hepatocare_access_token')
  if (localToken) {
    config.headers.Authorization = `Bearer ${localToken}`
  }

  return config
})
