import Brand from '../components/Brand'
import { useEffect, useRef, useState } from 'react'
import axios from 'axios'
import toast from 'react-hot-toast'
import { BACKEND_URL } from '../lib/api'
import { Plan, Payment, date, errorText } from '../lib/billing'

interface Account {
  id:string; email:string; username:string; full_name:string; date_of_birth:string
  blocked:number; paid_until:string; created_at:string; updated_at:string
  scans:number; screenings:number; uploads:number
}
type Overview = { users:Account[]; payments:Payment[]; plan:Plan|null }
type RecordsByType = Record<string,Record<string,unknown>[]>
const admin = axios.create({baseURL:BACKEND_URL+'/api/v1/admin'})

function Records({id}:{id:string}) {
  const [data,set] = useState<RecordsByType>()
  return <div>
    <button onClick={()=>admin.get('/users/'+id).then(r=>set(r.data)).catch(e=>toast.error(errorText(e)))}>View stored records</button>
    {data && Object.entries(data).map(([type,rows])=><div key={type} className="mt-3">
      <h3 className="capitalize font-semibold">{type.replaceAll('_',' ')} ({rows.length})</h3>
      {rows.map(r=><details key={String(r.id)} className="py-2">
        <summary>{date(String(r.created_at))} · {String(r.file_name || r.uploaded_filename || r.result_label || r.id)}</summary>
        <pre className="whitespace-pre-wrap break-all max-h-80 overflow-auto text-xs bg-slate-50 p-4">{JSON.stringify(r,null,2)}</pre>
      </details>)}
    </div>)}
  </div>
}

function Receipt({id}:{id:string}) {
  const [url,set] = useState('')
  useEffect(()=>()=>{
    if (url) URL.revokeObjectURL(url)
  },[url])
  return url ? <img className="max-w-full rounded-lg" src={url} alt="Payment receipt"/> :
    <button onClick={()=>admin.get('/receipts/'+id,{responseType:'blob'}).then(r=>set(URL.createObjectURL(r.data))).catch(e=>toast.error(errorText(e)))}>View receipt</button>
}

export default function Admin() {
  const [asOf,setAsOf] = useState(() => Date.now())
  const expires = useRef(0)
  const [data,set] = useState<Overview>()
  const [filter,search] = useState('')
  const [busy,wait] = useState(false)
  function clear() {
    delete admin.defaults.headers.common.Authorization
    set(undefined)
    search('')
  }
  useEffect(()=>{
    const interceptor = admin.interceptors.response.use(r=>r,e=>{
      if (e.response?.status===401) clear()
      return Promise.reject(e)
    })
    return ()=>{ admin.interceptors.response.eject(interceptor); delete admin.defaults.headers.common.Authorization }
  },[])
  useEffect(()=>{
    if (!data) return
    const remaining = Number(expires.current) - Date.now()
    const timer = window.setTimeout(clear, Math.max(0,remaining))
    return ()=>window.clearTimeout(timer)
  },[data])
  async function run(action?:()=>Promise<unknown>){
    wait(true)
    try{
      if(action) await action()
      set((await admin.get('/overview')).data)
      setAsOf(Date.now())
    }catch(e){toast.error(errorText(e))}finally{wait(false)}
  }
  const header = <Brand/>
  if (!data) return <main className="billing admin-login">
    <form className="panel" onSubmit={e=>{
      e.preventDefault()
      const body = Object.fromEntries(new FormData(e.currentTarget))
      e.currentTarget.reset()
      void run(async()=>{
        const r = await admin.post('/login',body)
        expires.current = Date.now()+1800000
        admin.defaults.headers.common.Authorization='Bearer '+r.data.token
      })
    }}>{header}
      <h1 className="text-2xl font-extrabold">Administrator sign in</h1>
      <p className="text-sm text-slate-600">Manage memberships, review payments and access user records.</p>
      <label>Username<input autoComplete="username" required name="username"/></label>
      <label>Password<input type="password" autoComplete="current-password" required name="password"/></label>
      <button disabled={busy}>Sign in</button>
    </form>
  </main>
  const {users,payments,plan} = data
  const totals = {Users:users.length, 'Active memberships':users.filter(u=>!u.blocked && Date.parse(u.paid_until)>asOf).length,
    'Completed scans':users.reduce((n,u)=>n+u.scans,0), Screenings:users.reduce((n,u)=>n+u.screenings,0),
    'Awaiting review':payments.filter(p=>p.status==='pending').length}
  const matches = (value:string)=>value.toLowerCase().includes(filter.toLowerCase())
  function toggle(user:Account) {
    if(confirm((user.blocked?'Unblock ':'Block ')+user.email+'?')) void run(()=>admin.put('/users/'+user.id,{blocked:!user.blocked}))
  }
  return <main className="billing admin-view max-w-6xl mx-auto p-5 space-y-6">
    <header className="flex flex-wrap gap-3 items-center">{header}<h1 className="flex-1 text-2xl font-bold">Administration</h1>
      <button onClick={()=>run()}>Refresh</button><button onClick={async()=>{try{await admin.post('/logout')}finally{clear()}}}>Sign out</button>
    </header>
    <section className="admin-stats grid grid-cols-2 lg:grid-cols-5 gap-3">{Object.entries(totals).map(([label,count])=>
      <div className="panel" key={label}><span className="text-sm text-slate-600">{label}</span><p className="font-bold text-3xl text-teal-800">{count}</p></div>)}</section>
    <details className="panel" open={!plan}>
      <summary>Monthly plan · {plan ? plan.currency+' '+plan.amount : 'Publish to accept payments'}</summary>
      <form className="space-y-4" onSubmit={e=>{
        e.preventDefault()
        const body=Object.fromEntries(new FormData(e.currentTarget))
        if(confirm('Publish these transfer details and require monthly access for all services?')) void run(()=>admin.put('/plan',body))
      }}>
        <label>Monthly amount<input type="number" name="amount" required min="0.01" step="0.01" defaultValue={plan?.amount}/></label>
        <label>Currency code<input name="currency" required pattern="[A-Z]{3}" placeholder="PKR" defaultValue={plan?.currency}/></label>
        <label>Transfer instructions visible to members<textarea name="instructions" required minLength={4} maxLength={1000} placeholder="Payment method, recipient name and account number" defaultValue={plan?.instructions}/></label>
        <button disabled={busy}>Publish monthly plan</button>
      </form>
    </details>
    <input placeholder="Search by email, username or transaction reference" aria-label="Search" value={filter} onChange={e=>search(e.target.value)}/>
    <div className="grid md:grid-cols-2 gap-6 items-start">
      <section className="panel"><h2>Payment review</h2>
        <p className="text-sm">Check each transfer against the receiving account before approval. Screenshots can be altered.</p>
        {!payments.length && <p>No receipts yet.</p>}
        {!!payments.length && !payments.some(p=>matches(p.username+' '+p.email+' '+p.reference+' '+p.status)) && <p>No matching payments.</p>}
        {payments.filter(p=>matches(p.username+' '+p.email+' '+p.reference+' '+p.status)).map(p=>{
          const user=users.find(u=>u.id===p.user_id)
          return <details key={p.id} className="border-t border-slate-200 pt-4 space-y-3 break-words">
            <summary>@{p.username} · {p.email} · {p.currency} {p.amount} <span className="payment-status" data-status={p.status}>{p.status}</span></summary>
            <p className="text-sm text-slate-600">Reference <strong>{p.reference}</strong> · {date(p.created_at)}</p>
            {p.reviewed_at && <p className="text-sm text-slate-600">Reviewed {date(p.reviewed_at)}</p>}
            <Receipt id={p.id}/>
            <div className="flex gap-2 flex-wrap">
              {p.status==='pending' && ['approve','reject'].map(action=><button className={action==='reject'?'decline':''} key={action} disabled={busy || (action==='approve' && !!user?.blocked)}
                onClick={()=>{if(confirm(action==='approve'?'Verified the transfer and ready to grant one month?':'Reject this receipt?')) void run(()=>admin.post('/payments/'+p.id+'/'+action))}}>
                {action==='approve'?'Approve':'Reject'}</button>)}
              {user && <button className="danger" onClick={()=>toggle(user)}>{user.blocked?'Unblock':'Block'} user</button>}
            </div>
          </details>
        })}
      </section>
      <section className="panel"><h2>User accounts</h2>
        {!users.some(u=>matches(u.email+' '+u.username+' '+u.full_name)) && <p>{users.length?'No matching accounts.':'No registered users yet.'}</p>}
        {users.filter(u=>matches(u.email+' '+u.username+' '+u.full_name)).map(u=>
          <details key={u.id} className="border-t border-slate-200 pt-4 space-y-3 break-words text-sm">
            <summary>{u.email} · {u.scans} scans {u.blocked?'· Blocked':''}</summary>
            <p>{u.full_name} · @{u.username} · Born {u.date_of_birth}</p>
            <p>Joined {date(u.created_at)} · Updated {date(u.updated_at)}</p>
            <p>Paid through {date(u.paid_until)}</p>
            <p>{u.screenings} screenings · {u.uploads} file records · {payments.filter(p=>p.user_id===u.id).length} receipts</p>
            <Records id={u.id}/>
            <button className="danger" onClick={()=>toggle(u)}>{u.blocked?'Unblock':'Block'} user</button>
          </details>)}
      </section>
    </div>
  </main>
}