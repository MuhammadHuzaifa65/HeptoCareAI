import { isAxiosError } from 'axios'

export type Plan = { amount:string; currency:string; instructions:string; revision:string }
export type Payment = { username:string; id:string; email:string; user_id:string; reference:string; status:string; amount:string; currency:string; created_at:string; reviewed_at:string; expires:string }
export const date = (s?:string|null) => s ? new Date(s).toLocaleString() : '—'
export function errorText(e:unknown) {
  const detail = isAxiosError(e) && e.response?.data?.detail
  return typeof detail === 'string' ? detail : 'Request failed. Check your details and try again.'
}
