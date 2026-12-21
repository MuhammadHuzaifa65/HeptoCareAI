import { BACKEND_URL as BASE } from '../lib/api'
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Clock, ArrowRight, Stethoscope, ChevronLeft, ChevronRight } from 'lucide-react'
import { useAuth } from '../hooks/useAuth'
import Badge from '../components/ui/Badge'
import LoadingSpinner from '../components/ui/LoadingSpinner'
import Button from '../components/ui/Button'

const PAGE_SIZE = 10

interface ScreeningRecord {
  id: string
  created_at: string
  result_label: string
  model_version?: string
}

function SkeletonCard() {
  return (
    <div className="bg-white rounded-2xl border border-slate-200 p-4 animate-pulse">
      <div className="flex items-center justify-between">
        <div className="space-y-2">
          <div className="h-4 bg-slate-200 rounded w-32" />
          <div className="h-3 bg-slate-100 rounded w-20" />
        </div>
        <div className="h-6 bg-slate-200 rounded-full w-20" />
      </div>
    </div>
  )
}

export default function ScreeningHistory() {
  const navigate = useNavigate()
  const { session } = useAuth()
  const [records, setRecords] = useState<ScreeningRecord[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [page, setPage] = useState(1)
  const [hasNext, setHasNext] = useState(false)

  useEffect(() => {
    const fetchHistory = async () => {
      setLoading(true)
      setError('')
      try {
        const headers: HeadersInit = {}
        if (session?.access_token) headers['Authorization'] = `Bearer ${session.access_token}`
        const res = await fetch(`${BASE}/api/v1/screening/history?page=${page}&page_size=${PAGE_SIZE}`, { headers })
        if (!res.ok) throw new Error('Failed to load history')
        const data = await res.json()
        setRecords(Array.isArray(data) ? data : data.records || [])
        if (Array.isArray(data) && data.length === PAGE_SIZE) {
          const next = await fetch(BASE+'/api/v1/screening/history?page='+(page * PAGE_SIZE + 1)+'&page_size=1', {headers})
          setHasNext(next.ok && (await next.json()).length > 0)
        } else {
          setHasNext(!Array.isArray(data) && page * PAGE_SIZE < data.total)
        }
      } catch (err: unknown) {
        setError(err instanceof Error ? err.message : 'Failed to load history')
      } finally {
        setLoading(false)
      }
    }
    fetchHistory()
  }, [session, page])



  return (
    <div className="p-6 max-w-3xl mx-auto">
      <div className="flex flex-wrap items-center justify-between gap-3 mb-6">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Screening History</h1>
          <p className="text-slate-500 text-sm mt-1">Review your saved screenings.</p>
        </div>
        <Button onClick={() => navigate('/dashboard/screening/new')} variant="primary" size="sm">
          <Stethoscope className="w-4 h-4" /> New Screening
        </Button>
      </div>

      {error && (
        <div className="bg-red-50 border border-red-200 rounded-xl p-4 text-sm text-red-700 mb-4">{error}</div>
      )}

      {loading ? (
        <div className="space-y-3">
          {Array.from({ length: 5 }).map((_, i) => <SkeletonCard key={i} />)}
        </div>
      ) : records.length === 0 ? (
        <div className="text-center py-16 bg-white rounded-2xl border border-slate-200">
          <Clock className="w-12 h-12 text-slate-300 mx-auto mb-3" />
          <h3 className="text-slate-700 font-semibold mb-1">No screening records yet</h3>
          <p className="text-slate-500 text-sm mb-4">Start your first screening to see your history here.</p>
          <Button onClick={() => navigate('/dashboard/screening/new')} variant="primary">Start First Screening</Button>
        </div>
      ) : (
        <>
          <div className="space-y-3">
            {records.map(r => (
              <div key={r.id} className="bg-white rounded-2xl border border-slate-200 p-4 flex flex-wrap gap-3 items-center justify-between hover:shadow-sm transition-shadow">
                <div className="flex items-center gap-4">
                  <div className="p-2 bg-teal-50 rounded-xl">
                    <Stethoscope className="w-5 h-5 text-teal-600" />
                  </div>
                  <div>
                    <p className="font-medium text-slate-800">{new Date(r.created_at).toLocaleDateString('en-US', { year: 'numeric', month: 'long', day: 'numeric' })}</p>
                    <p className="text-xs text-slate-500">{new Date(r.created_at).toLocaleTimeString()} {r.model_version ? `• ${r.model_version}` : ''}</p>
                  </div>
                </div>
                <div className="flex items-center gap-3">
                  <Badge color={r.result_label === 'High Risk' ? 'danger' : r.result_label === 'Medium Risk' ? 'warning' : 'success'}>
                    {r.result_label}
                  </Badge>
                  <button onClick={() => navigate(`/dashboard/screening/${r.id}`)}
                    className="flex items-center gap-1 text-sm text-teal-700 hover:text-teal-900 font-medium">
                    View <ArrowRight className="w-4 h-4" />
                  </button>
                </div>
              </div>
            ))}
          </div>

          {/* Pagination */}
          {(page > 1 || hasNext) && (
            <div className="flex items-center justify-center gap-3 mt-6">
              <button onClick={() => setPage(p => Math.max(1, p - 1))} aria-label="Previous page" disabled={page === 1 || loading}
                className="p-2 rounded-xl border border-slate-200 disabled:opacity-40 hover:bg-slate-50 transition-colors">
                <ChevronLeft className="w-4 h-4 text-slate-600" />
              </button>
              <span className="text-sm text-slate-600">Page {page}</span>
              <button onClick={() => setPage(p => p + 1)} aria-label="Next page" disabled={!hasNext || loading}
                className="p-2 rounded-xl border border-slate-200 disabled:opacity-40 hover:bg-slate-50 transition-colors">
                <ChevronRight className="w-4 h-4 text-slate-600" />
              </button>
            </div>
          )}
        </>
      )}
    </div>
  )
}
