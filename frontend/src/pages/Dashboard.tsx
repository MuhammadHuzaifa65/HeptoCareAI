import { BACKEND_URL as BASE } from '../lib/api'
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ScanLine, ArrowRight, MessagesSquare, History, ChartSpline, CreditCard } from 'lucide-react'
import { useAuth } from '../hooks/useAuth'
import Card from '../components/ui/Card'
import Badge from '../components/ui/Badge'
import liver from '../assets/liver.webp'
import LoadingSpinner from '../components/ui/LoadingSpinner'
import toast from 'react-hot-toast'


interface ScreeningRecord {
  id: string
  created_at: string
  result_label: string
  model_version?: string
}

export default function Dashboard() {
  const navigate = useNavigate()
  const { session } = useAuth()
  const [records, setRecords] = useState<ScreeningRecord[]>()
  const [uploadCount, setUploadCount] = useState<number>()
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    const fetchData = async () => {
      setLoading(true)
      try {
        const headers: HeadersInit = {}
        if (session?.access_token) headers['Authorization'] = `Bearer ${session.access_token}`

        const [histRes, uploadRes] = await Promise.allSettled([
          fetch(`${BASE}/api/v1/screening/history?page=1&page_size=3`, { headers }),
          fetch(`${BASE}/api/v1/uploads/`, { headers }),
        ])

        if (histRes.status === 'fulfilled' && histRes.value.ok) {
          const data = await histRes.value.json()
          setRecords(Array.isArray(data) ? data : data.records || [])
        }
        if (uploadRes.status === 'fulfilled' && uploadRes.value.ok) {
          const data = await uploadRes.value.json()
          setUploadCount(Array.isArray(data) ? data.length : data.total || 0)
        }
      } catch {
        toast.error('Failed to load dashboard data')
      } finally {
        setLoading(false)
      }
    }
    fetchData()
  }, [session])

  const latest = records?.[0]
  const shortcuts = [
    {label:'What-if simulator', path:'whatif', Icon:ChartSpline},
    {label:'Health assistant', path:'chatbot', Icon:MessagesSquare},
    {label:'Membership and payments', path:'payments', Icon:CreditCard},
  ]
  if (loading) return <div className="flex items-center justify-center h-64"><LoadingSpinner size="lg"/></div>
  return <div className="overview mx-auto space-y-6">
    <div className="dashboard-banner">
      <div>
        <p className="eyebrow">Dashboard</p>
        <h1>Welcome back</h1>
        <p className="text-slate-600 mb-6 text-sm">Review your latest results or start a new screening.</p>
        <button className="primary compact" onClick={()=>navigate('/dashboard/screening/new')}><ScanLine size={18}/>New screening</button>
      </div>
      <img src={liver} alt=""/>
    </div>
    <div className="metrics">
      <div><p>Last screening</p><strong>{latest ? new Date(latest.created_at).toLocaleDateString(undefined,{month:'short',day:'numeric',year:'numeric'}) : '—'}</strong></div>
      <div><p>Latest risk estimate</p><strong>{latest?.result_label || '—'}</strong></div>
      <div><p>Uploaded files</p><strong>{uploadCount ?? '—'}</strong></div>
    </div>
    <div className="grid xl:grid-cols-[1.45fr_1fr] gap-5">
      <Card title="Recent screenings" action={<button className="text-teal-700 font-semibold text-sm" onClick={()=>navigate('/dashboard/history')}>View all</button>}>
        {!records ? <p role="alert">Could not load screening history. Please sign in again.</p> : !records.length ?
          <div className="text-center py-6">
            <History size={30} className="mx-auto text-teal-700 mb-3"/>
            <p className="font-semibold text-sm">No screenings yet</p>
            <p className="text-slate-500 text-sm mt-1">Your saved results will appear here.</p>
          </div> : records.map(r=>
            <button key={r.id} className="overview-link" onClick={()=>navigate('/dashboard/screening/'+r.id)}>
              {new Date(r.created_at).toLocaleDateString()}
              <Badge className="ml-auto" color={/high/i.test(r.result_label)?'danger':/medium|moderate/i.test(r.result_label)?'warning':/low/i.test(r.result_label)?'success':'neutral'}>{r.result_label}</Badge>
              <ArrowRight size={17}/>
            </button>)}
      </Card>
      <Card title="Quick access">
        {shortcuts.map(({label,path,Icon})=><button key={path} className="overview-link" onClick={()=>navigate('/dashboard/'+path)}>
          <Icon size={19} className="text-teal-700 shrink-0"/>{label}<ArrowRight size={16} className="ml-auto shrink-0"/>
        </button>)}
      </Card>
    </div>
    <details className="rounded-2xl bg-white border border-slate-200 p-5 text-sm">
      <summary className="font-semibold">Liver health tips</summary>
      <ul className="mt-4 list-disc pl-5 text-slate-600 space-y-2">
        <li>Keep track of questions for your next clinical visit.</li>
        <li>Ask your clinician about physical activity, nutrition and alcohol use.</li>
        <li>Discuss any medications and supplements you take with your clinician.</li>
      </ul>
    </details>
  </div>
}
