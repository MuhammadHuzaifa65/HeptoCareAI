import { useEffect, useRef } from 'react'
import { Link, NavLink, useNavigate, Outlet, useLocation } from 'react-router-dom'
import { CreditCard, House, LayoutDashboard, ScanLine, History, ChartSpline, MessagesSquare, User, Settings, LogOut, Menu, X, ChevronRight } from 'lucide-react'
import { useAuth } from '../hooks/useAuth'
import Brand from '../components/Brand'

const links = [
  { label: 'Dashboard', Icon: LayoutDashboard, to: '/dashboard' },
  { label: 'New screening', Icon: ScanLine, to: '/dashboard/screening/new' },
  { label: 'Screening history', Icon: History, to: '/dashboard/history' },
  { label: 'What-if simulator', Icon: ChartSpline, to: '/dashboard/whatif' },
  { label: 'Health assistant', Icon: MessagesSquare, to: '/dashboard/chatbot' },
  { label: 'Payments', Icon: CreditCard, to: '/dashboard/payments' },
  { label: 'My profile', Icon: User, to: '/dashboard/profile' },
  { label: 'Settings', Icon: Settings, to: '/dashboard/settings' },
]

function Sidebar({close}:{close?:()=>void}) {
  const navigate = useNavigate()
  const { signOut } = useAuth()
  return <div className="side">
    <div className="flex justify-between items-center px-3 py-5"><Brand/>{close && <button aria-label="Close navigation" onClick={close}><X size={20}/></button>}</div>
    <nav aria-label="Account navigation">
      {links.map(({label,Icon,to},i)=><div key={to}>
        {(i===0 || i===5) && <p>{i===0?'Workspace':'Account'}</p>}
        <NavLink to={to} end onClick={close}><Icon size={19}/>{label}</NavLink>
      </div>)}
    </nav>
    <div className="mt-auto border-t border-slate-200 py-3">
      <Link to="/"><House size={19}/>Back to home</Link>
      <button onClick={async()=>{await signOut();navigate('/')}}><LogOut size={19}/>Sign out</button>
    </div>
  </div>
}

export default function DashboardLayout() {
  const dialog = useRef<HTMLDialogElement>(null)
  const main = useRef<HTMLElement>(null)
  const { user } = useAuth()
  const { pathname } = useLocation()
  useEffect(()=>{main.current?.scrollTo(0,0)},[pathname])
  const label = links.find(l=>l.to===pathname)?.label || 'Screening result'
  return <div className="workspace flex h-dvh overflow-hidden">
    <aside className="hidden lg:block shrink-0"><Sidebar/></aside>
    <dialog ref={dialog} aria-label="Menu" className="h-dvh max-h-dvh backdrop:bg-slate-950/40" onClick={e=>{if(e.target===dialog.current)dialog.current?.close()}}>
      <Sidebar close={()=>dialog.current?.close()}/>
    </dialog>
    <div className="flex-1 flex flex-col overflow-hidden">
      <header className="h-[70px] bg-white border-b border-slate-200 flex items-center px-5 sm:px-8 gap-3 shrink-0 text-sm">
        <button className="lg:hidden" aria-label="Open menu" onClick={()=>dialog.current?.showModal()}><Menu size={22}/></button>
        <span className="hidden sm:inline text-slate-500">Workspace</span><ChevronRight className="hidden sm:block text-slate-400" size={15}/>
        <strong className="font-semibold">{label}</strong>
        <Link className="ml-auto flex items-center gap-3 min-w-0" to="/dashboard/profile" aria-label="My profile">
          <span className="hidden md:block truncate max-w-60 text-slate-600">{user?.email}</span>
          <span className="rounded-full bg-teal-50 text-teal-800 font-bold size-10 grid place-items-center uppercase">{user?.email?.[0]}</span>
        </Link>
      </header>
      <main ref={main} className="flex-1 overflow-y-auto"><Outlet/></main>
    </div>
  </div>
}