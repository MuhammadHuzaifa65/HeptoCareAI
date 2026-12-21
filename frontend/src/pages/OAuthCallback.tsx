import { BACKEND_URL as baseUrl } from '../lib/api'
import { useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { supabase } from '../lib/supabase'
import { PageLoader } from '../components/ui/LoadingSpinner'

export default function OAuthCallback() {
  const navigate = useNavigate()

  useEffect(() => {
    const handleCallback = async () => {
      const { data: { session } } = await supabase.auth.getSession()
      if (!session) {
        navigate('/auth')
        return
      }

      // Check if profile is complete (has username)
      try {
        const res = await fetch(`${baseUrl}/api/v1/profile`, {
          headers: { Authorization: `Bearer ${session.access_token}` }
        })
        if (res.ok) {
          const profile = await res.json()
          if (!profile.username) {
            navigate('/auth/complete-profile')
          } else {
            navigate('/dashboard')
          }
        } else {
          navigate('/auth/complete-profile')
        }
      } catch {
        navigate('/dashboard')
      }
    }

    handleCallback()
  }, [navigate])

  return <PageLoader />
}
