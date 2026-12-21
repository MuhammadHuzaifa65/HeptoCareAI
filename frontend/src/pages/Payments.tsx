import { ReactNode, useEffect, useState } from 'react'
import { Navigate } from 'react-router-dom'
import { isAxiosError } from 'axios'
import toast from 'react-hot-toast'
import { useAuth } from '../hooks/useAuth'
import { api } from '../lib/api'

export type Plan = { amount:string; currency:string; instructions:string; revision:string }
export type Payment = { username:string; id:string; email:string; user_id:string; reference:string; status:string; amount:string; currency:string; created_at:string; reviewed_at:string; expires:string }
type Membership = { user_id:string; email:string; username:string; active:boolean; plan:Plan|null; payments:Payment[]; expires:string|null }
export const date = (s?:string|null) => s ? new Date(s).toLocaleString() : '—'
export function errorText(e:unknown) {
  const detail = isAxiosError(e) && e.response?.data?.detail
  return typeof detail === 'string' ? detail : 'Request failed. Check your details and try again.'
}

function useMembership() {
  const {user} = useAuth()
  const [data,set] = useState<Membership>()
  const [error,fail] = useState('')
  const refresh = () => api.get<Membership>('/membership').then(({data: result}) => {
    if (result.user_id !== user?.id || result.email !== user?.email) {
      set(undefined)
      fail('Your account changed. Please sign in again.')
      return
    }
    set(result)
    fail('')
  }).catch(e=>fail(errorText(e)))
  useEffect(()=>{void refresh()},[user?.id])
  return {data:data?.user_id === user?.id ? data : undefined,refresh,error}
}

export function Member({children}:{children:ReactNode}) {
  const {data,error} = useMembership()
  if (error) return <p role="alert">{error} <a href="/auth" className="underline">Sign in</a></p>
  if (!data) return <p>Checking membership…</p>
  return data.active ? children : <Navigate to="/dashboard/payments" replace/>
}

export function Payments() {
  const {data,refresh,error} = useMembership()
  const [busy,setBusy] = useState(false)
  if (!data) return <p>{error || 'Checking membership…'}</p>
  const {plan,payments,active,expires} = data
  const pending = payments.some(p=>p.status==='pending')
  return <section className="max-w-3xl mx-auto space-y-6 billing p-5 sm:p-8">
    <div className="flex justify-between items-center"><h1 className="text-2xl font-bold">Monthly membership</h1><button onClick={refresh}>Refresh</button></div>
    {error && <p role="alert">{error}</p>}
    <div className="panel">
      <p className="break-words">Paying for <strong>@{data.username}</strong> · {data.email}</p>
      {!plan ? <p>Payment setup is pending. Contact the administrator to activate your membership.</p> : <>
        <h2>{plan.currency} {plan.amount} per month</h2>
        <p>{active ? 'Active until '+date(expires) : 'Approval is required to use screening, the simulator and chat.'}</p>
        {pending ? <p className="bg-amber-50 p-4 rounded-xl">Your receipt is awaiting administrator review. Refresh to check its status.</p> :
        <form className="space-y-4" onSubmit={async e=>{
          e.preventDefault()
          const form = new FormData(e.currentTarget)
          form.set('revision',plan.revision)
          setBusy(true)
          try {
            await api.post('/membership/receipt',form,{headers:{'Content-Type':'multipart/form-data'}})
            toast.success('Receipt submitted for review.')
            await refresh()
          } catch(e){toast.error(errorText(e))} finally {setBusy(false)}
        }}>
          <p>Transfer the exact amount using the instructions below. Each approval adds one calendar month. Renewals are manual.</p>
          <p className="whitespace-pre-wrap break-words bg-teal-50 p-4 rounded-xl">{plan.instructions}</p>
          <label>Transaction reference<input name="reference" required minLength={3} maxLength={80}/></label>
          <label>Payment receipt · PNG or JPEG up to 5 MB<input name="file" type="file" accept="image/png,image/jpeg" required/></label>
          <p className="text-sm">Hide unrelated personal details. Keep the amount, date, recipient and reference visible for the administrator.</p>
          <button disabled={busy}>{busy?'Submitting…':'Submit for review'}</button>
        </form>}
      </>}
    </div>
    <div className="panel"><h2>Payment history</h2>
      {!payments.length && <p>No payments submitted.</p>}
      {payments.map(p=><div key={p.id} className="border-t border-slate-200 pt-3 break-words">
        <strong className="payment-status" data-status={p.status}>{p.status}</strong> · {p.currency} {p.amount} · {p.reference}
        <p className="text-sm">{date(p.created_at)} {p.expires && ' · Access through '+date(p.expires)}</p>
      </div>)}
    </div>
  </section>
}