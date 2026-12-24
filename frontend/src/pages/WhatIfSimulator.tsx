import { Link } from 'react-router-dom'
import { BACKEND_URL as BASE } from '../lib/api'
import { useEffect, useState } from 'react'
import { ArrowUp, ArrowDown, Minus, FlaskConical, AlertCircle } from 'lucide-react'
import { useAuth } from '../hooks/useAuth'
import Button from '../components/ui/Button'
import Badge from '../components/ui/Badge'
import LoadingSpinner from '../components/ui/LoadingSpinner'
import toast from 'react-hot-toast'


interface ScreeningRecord {
  id: string
  created_at: string
  result_label?: string
  result?: { result_label?: string }
  inputs?: Record<string, unknown>
  input_data?: Record<string, unknown>
}

interface WhatIfResult {
  result_label: string
  confidence?: number
}

const FIELD_CONFIG = [
  { key: 'age', label: 'Age', type: 'number', min: 18, max: 125, unit: 'years' },
  { key: 'bmi', label: 'BMI', type: 'number', min: 10, max: 250, step: 0.1, unit: 'kg/m²' },
  { key: 'alcohol_consumption', label: 'Alcohol Consumption', type: 'number', min: 0, max: 250, unit: 'u/wk' },
  { key: 'physical_activity', label: 'Physical Activity', type: 'number', min: 0, max: 168, unit: 'h/wk' },
  { key: 'liver_function_test', label: 'ALT (U/L)', type: 'number', min: 1, max: 10000, unit: 'U/L' },
  { key: 'diabetes', label: 'Diabetes', type: 'toggle' },
  { key: 'hypertension', label: 'Hypertension', type: 'toggle' },
  { key: 'genetic_risk', label: 'Genetic Risk', type: 'select', options: ['Low', 'Medium', 'High'] },
  { key: 'smoking', label: 'Smoking Status', type: 'select', options: ['Never', 'Former', 'Current'] },
  { key: 'gender', label: 'Gender', type: 'select', options: ['Male', 'Female'] },
]

function displayValue(val: unknown) {
  if (val === undefined || val === null) return '—'
  if (typeof val === 'boolean') return val ? 'Yes' : 'No'
  return String(val)
}

function ChangeIndicator({ original, modified }: { original: unknown; modified: unknown }) {
  if (original === modified) return <Minus className="w-3 h-3 text-slate-400" />
  const origNum = Number(original), modNum = Number(modified)
  if (!isNaN(origNum) && !isNaN(modNum)) {
    return modNum > origNum
      ? <ArrowUp className="w-3 h-3 text-red-500" />
      : <ArrowDown className="w-3 h-3 text-green-500" />
  }
  return <Minus className="w-3 h-3 text-amber-400" />
}

export default function WhatIfSimulator() {
  const { session } = useAuth()
  const [screenings, setScreenings] = useState<ScreeningRecord[]>([])
  const [loadingScreenings, setLoadingScreenings] = useState(true)
  const [loadFailed, setLoadFailed] = useState(false)
  const [selectedId, setSelectedId] = useState('')
  const baseline = screenings.find(s => s.id === selectedId) ?? screenings[0]
  const [changes, setChanges] = useState<Record<string, unknown>>({})
  const modified = { ...baseline?.inputs, ...changes }
  const [scenarioResult, setScenarioResult] = useState<WhatIfResult | null>(null)
  const [running, setRunning] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    const load = async () => {
      try {
        const headers: HeadersInit = {}
        if (session?.access_token) headers.Authorization = 'Bearer ' + session.access_token
        const res = await fetch(BASE + '/api/v1/screening/history?page_size=20', { headers, signal: controller.signal })
        if (!res.ok) throw new Error()
        const records: ScreeningRecord[] = await res.json()
        setScreenings(records.map(record => {
          const inputs = record.inputs ?? record.input_data ?? {}
          return {
            ...record,
            inputs: { ...inputs, smoking: inputs.smoking ?? inputs.smoking_status },
            result_label: record.result_label || record.result?.result_label,
          }
        }))
        setLoadFailed(false)
      } catch {
        if (!controller.signal.aborted) setLoadFailed(true)
      } finally {
        if (!controller.signal.aborted) setLoadingScreenings(false)
      }
    }
    void load()
    return () => controller.abort()
  }, [session])

  const handleReset = () => {
    setChanges({})
    setScenarioResult(null)
  }

  const handleRunScenario = async () => {
    if (!baseline) return
    setRunning(true)
    try {
      const headers: HeadersInit = { 'Content-Type': 'application/json' }
      if (session?.access_token) headers['Authorization'] = `Bearer ${session.access_token}`

      const payload = Object.fromEntries(FIELD_CONFIG.map(({ key }) => [key, modified[key]]))
      const res = await fetch(BASE + '/api/v1/whatif/', {
        method: 'POST',
        headers,
        body: JSON.stringify({ baseline_record_id: baseline.id, modified_inputs: payload }),
      })
      if (!res.ok) {
        const err = await res.json().catch(() => ({}))
        throw new Error(typeof err.detail === 'string' ? err.detail : 'Check the scenario values and try again.')
      }
      const data = await res.json()
      setScenarioResult(data.scenario)
      toast.success('What-If scenario updated!')
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : 'Scenario failed')
    } finally {
      setRunning(false)
    }
  }

  const up = (key: string, val: unknown) => {
    if (running) return
    setChanges(m => ({ ...m, [key]: val }))
    setScenarioResult(null)
  }

  if (loadFailed) return <p role="alert">Could not load screening history. Please reload to try again.</p>

  if (loadingScreenings) return <div className="flex justify-center items-center h-64"><LoadingSpinner size="lg" /></div>

  return (
    <div className="p-6 max-w-5xl mx-auto">
      <div className="flex items-center gap-3 mb-6">
        <FlaskConical className="w-7 h-7 text-teal-700" />
        <div>
          <h1 className="text-2xl font-bold text-slate-900">What-If Simulator</h1>
          <p className="text-sm text-slate-500">Explore how changing values might affect the model's output</p>
        </div>
      </div>

      {screenings.length === 0 ? (
        <div className="text-center py-16 bg-white rounded-2xl border border-slate-200">
          <AlertCircle className="w-12 h-12 text-slate-300 mx-auto mb-3" />
          <p className="text-slate-600 font-medium">Complete a screening first to use the simulator</p>
          <p className="text-sm text-slate-400 mt-1">The simulator uses your past screening as a baseline.</p>
          <Link to="/dashboard/screening/new" className="primary compact mt-5">Start screening</Link>
        </div>
      ) : (
        <>
          {/* Baseline selector */}
          <div className="mb-6">
            <label className="block text-sm font-medium text-slate-700 mb-1">Select baseline screening</label>
            <select disabled={running} value={baseline.id} onChange={e => { setSelectedId(e.target.value); handleReset() }}
              className="rounded-xl border border-slate-300 px-3 py-2.5 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-teal-500 w-full max-w-sm">
              {screenings.map(s => (
                <option key={s.id} value={s.id}>
                  {new Date(s.created_at).toLocaleDateString()} — {s.result_label}
                </option>
              ))}
            </select>
          </div>

          {/* Two panel layout */}
          {baseline && (
            <div className="grid lg:grid-cols-2 gap-6">
              {/* Original values (read-only) */}
              <div className="bg-white rounded-2xl border border-slate-200 p-6">
                <h3 className="font-semibold text-slate-900 mb-4">Original Values</h3>
                <div className="space-y-3">
                  {FIELD_CONFIG.map(f => {
                    const val = baseline.inputs?.[f.key]
                    return (
                      <div key={f.key} className="flex justify-between items-center py-1.5 border-b border-slate-100">
                        <span className="text-sm text-slate-500">{f.label}</span>
                        <span className="text-sm font-medium text-slate-800">{displayValue(val)} {(f as {unit?: string}).unit || ''}</span>
                      </div>
                    )
                  })}
                </div>
                {baseline.result_label && (
                  <div className="mt-4 pt-4 border-t border-slate-200">
                    <p className="text-xs text-slate-500 mb-1">Original Result</p>
                    <Badge color={baseline.result_label === 'High Risk' ? 'danger' : baseline.result_label === 'Medium Risk' ? 'warning' : 'success'}>
                      {baseline.result_label}
                    </Badge>
                  </div>
                )}
              </div>

              {/* Modified values (editable) */}
              <div className="bg-white rounded-2xl border border-slate-200 p-6">
                <h3 className="font-semibold text-slate-900 mb-4">Modified Scenario</h3>
                <div className="space-y-3">
                  {FIELD_CONFIG.map(f => {
                    const origVal = baseline.inputs?.[f.key]
                    const modVal = modified[f.key]
                    const changed = origVal !== modVal

                    return (
                      <div key={f.key} className={`py-1.5 border-b border-slate-100 ${changed ? 'bg-amber-50 -mx-2 px-2 rounded' : ''}`}>
                        <div className="flex justify-between items-center mb-1">
                          <span className="text-sm text-slate-600 flex items-center gap-1">
                            {f.label}
                            <ChangeIndicator original={origVal} modified={modVal} />
                          </span>
                          {f.type === 'number' && (
                            <input type="number" min={(f as {min?: number}).min} max={(f as {max?: number}).max} step={(f as {step?: number}).step || 1}
                              value={Number(modVal)} onChange={e => up(f.key, Number(e.target.value))}
                              className="w-24 rounded-lg border border-slate-300 px-2 py-1 text-sm text-right focus:outline-none focus:ring-1 focus:ring-teal-500" />
                          )}
                          {f.type === 'select' && (
                            <select value={String(modVal)} onChange={e => up(f.key, e.target.value)}
                              className="rounded-lg border border-slate-300 px-2 py-1 text-sm focus:outline-none focus:ring-1 focus:ring-teal-500">
                              {(f as {options?: string[]}).options?.map(o => <option key={o} value={o}>{o}</option>)}
                            </select>
                          )}
                          {f.type === 'toggle' && (
                            <div className="relative cursor-pointer" onClick={() => up(f.key, !modVal)}>
                              <div className={`w-10 h-5 rounded-full transition-colors ${modVal ? 'bg-teal-600' : 'bg-slate-300'}`} />
                              <div className={`absolute top-0.5 left-0.5 w-4 h-4 bg-white rounded-full shadow transition-transform ${modVal ? 'translate-x-5' : ''}`} />
                            </div>
                          )}
                        </div>
                        {f.type === 'slider' && (
                          <input type="range" min={(f as {min?: number}).min} max={(f as {max?: number}).max}
                            value={Number(modVal)} onChange={e => up(f.key, Number(e.target.value))}
                            className="w-full accent-teal-600" />
                        )}
                      </div>
                    )
                  })}
                </div>
                {scenarioResult && (
                  <div className="mt-4 pt-4 border-t border-slate-200">
                    <p className="text-xs text-slate-500 mb-1">Scenario Result</p>
                    <Badge color={scenarioResult.result_label === 'High Risk' ? 'danger' : scenarioResult.result_label === 'Medium Risk' ? 'warning' : 'success'}>
                      {scenarioResult.result_label}
                    </Badge>
                    {scenarioResult.confidence && (
                      <span className="text-xs text-slate-400 ml-2">({(scenarioResult.confidence * 100).toFixed(1)}%)</span>
                    )}
                  </div>
                )}
              </div>
            </div>
          )}

          {/* Action buttons */}
          <div className="flex gap-3 mt-6">
            <Button onClick={handleRunScenario} loading={running} variant="primary">
              <FlaskConical className="w-4 h-4" /> Run Scenario
            </Button>
            <Button disabled={running} onClick={handleReset} variant="outline">Reset</Button>
          </div>

          <p className="text-xs text-slate-400 mt-4 italic">
            This is a model sensitivity exploration, not a causal estimate or medical recommendation.
          </p>
        </>
      )}
    </div>
  )
}
