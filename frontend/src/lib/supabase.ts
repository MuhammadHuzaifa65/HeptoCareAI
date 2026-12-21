import { createClient } from '@supabase/supabase-js'

const supabaseUrl = (import.meta.env.VITE_SUPABASE_URL || '').trim()
const supabaseAnonKey = (import.meta.env.VITE_SUPABASE_ANON_KEY || '').trim()

// Only enable hosted Supabase client when URL points to an actual Supabase API project host
// (ignores dashboard webpage links or empty placeholders so local backend auth loads instantly).
const isValidSupabaseApiUrl = /^https:\/\/[a-z0-9-]+\.supabase\.co$/i.test(supabaseUrl)

export const isSupabaseConfigured = import.meta.env.VITE_DATABASE_MODE !== 'sqlite'
  && Boolean(isValidSupabaseApiUrl && supabaseAnonKey)

export const supabase = isSupabaseConfigured
  ? createClient(supabaseUrl, supabaseAnonKey)
  : createClient('https://placeholder.supabase.co', 'placeholder-key', {
      auth: { persistSession: false, autoRefreshToken: false, detectSessionInUrl: false },
    })
