import { lazy, Suspense } from 'react'
import Home from './pages/Home'
import { Payments, Member } from './pages/Payments'
import { useLocation, BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { Toaster } from 'react-hot-toast'
import { AuthProvider } from './context/AuthContext'
import { useAuth } from './hooks/useAuth'

// Layout
import DashboardLayout from './layouts/DashboardLayout'

// Pages
import AuthPage from './pages/AuthPage'
import OAuthCallback from './pages/OAuthCallback'

const Admin = lazy(() => import('./pages/Admin'))
const Dashboard = lazy(() => import('./pages/Dashboard'))
const NewScreening = lazy(() => import('./pages/NewScreening'))
const ScreeningResult = lazy(() => import('./pages/ScreeningResult'))
const ScreeningHistory = lazy(() => import('./pages/ScreeningHistory'))
const WhatIfSimulator = lazy(() => import('./pages/WhatIfSimulator'))
const LiverHealthChatbot = lazy(() => import('./pages/LiverHealthChatbot'))
const UserProfile = lazy(() => import('./pages/UserProfile'))
const SettingsPage = lazy(() => import('./pages/Settings'))

// Protected Route Guard
function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const here = useLocation()
  const { session, loading } = useAuth()

  if (loading) return null

  if (!session) {
    return <Navigate to={"/auth?next=" + encodeURIComponent(here.pathname)} replace />
  }

  return <>{children}</>
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Toaster position="top-right" toastOptions={{ duration: 4000 }} />
        <Suspense fallback={<p className="p-6 text-sm text-slate-600" role="status">Opening page…</p>}>
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/admin" element={<Admin />} />
          <Route path="/auth" element={<AuthPage />} />
          <Route path="/auth/callback" element={<OAuthCallback />} />

          {/* Protected Dashboard Routes */}
          <Route
            path="/dashboard"
            element={
              <ProtectedRoute>
                <DashboardLayout />
              </ProtectedRoute>
            }
          >
            <Route path="payments" element={<Payments />} />
            <Route index element={<Member><Dashboard /></Member>} />
            <Route path="screening/new" element={<Member><NewScreening /></Member>} />
            <Route path="screening/:id" element={<ScreeningResult />} />
            <Route path="history" element={<ScreeningHistory />} />
            <Route path="uploads" element={<Navigate to="/dashboard/screening/new" replace />} />
            <Route path="whatif" element={<Member><WhatIfSimulator /></Member>} />
            <Route path="chatbot" element={<Member><LiverHealthChatbot /></Member>} />
            <Route path="profile" element={<UserProfile />} />
            <Route path="settings" element={<SettingsPage />} />
          </Route>

          {/* Fallback */}
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
        </Suspense>
      </BrowserRouter>
    </AuthProvider>
  )
}
