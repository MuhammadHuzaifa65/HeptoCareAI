import { BACKEND_URL as BASE } from '../lib/api'
import { RiskScale, ScanSummary } from '../components/ScanSummary'
import { useEffect, useState } from 'react'
import { useLocation, useParams, useNavigate } from 'react-router-dom'
import {
  ShieldCheck, AlertTriangle, FlaskConical, Stethoscope,
  AlertCircle, FileText, ShieldAlert, ExternalLink
} from 'lucide-react'
import { useAuth } from '../hooks/useAuth'
import Badge from '../components/ui/Badge'
import Button from '../components/ui/Button'
import LoadingSpinner from '../components/ui/LoadingSpinner'
import type { MedicalScanAnalysis } from './NewScreening'


interface ScreeningResultData {
  model_available?: boolean
  id?: string
  result_label: string
  confidence?: number
  model_version?: string
  created_at?: string
  inputs?: Record<string, unknown>
  uploaded_file_name?: string
  file_prediction?: string
  file_confidence?: number | null
  file_findings?: string
  imaging_analysis?: MedicalScanAnalysis | null
  result?: {
    model_available?: boolean
    uploaded_file_name?: string
    file_prediction?: string
    file_confidence?: number | null
    file_findings?: string
    imaging_analysis?: MedicalScanAnalysis | null
  }
}

const FIELD_LABELS: Record<string, string> = {
  age: 'Age', gender: 'Gender', bmi: 'BMI',
  diabetes: 'Diabetes', hypertension: 'Hypertension', genetic_risk: 'Genetic Risk',
  alcohol_consumption: 'Alcohol Consumption', smoking_status: 'Smoking Status',
  physical_activity: 'Physical Activity', liver_function_test: 'ALT (U/L)',
}

const FIELD_UNITS: Record<string, string> = {
  age: 'years', bmi: 'kg/m²', alcohol_consumption: 'units/week',
  physical_activity: 'hrs/week', liver_function_test: 'U/L',
}

export default function ScreeningResult() {
  const { id } = useParams()
  const location = useLocation()
  const navigate = useNavigate()
  const { session } = useAuth()
  const [result, setResult] = useState<ScreeningResultData | null>(location.state?.result || null)
  const [inputs, setInputs] = useState<Record<string, unknown>>(location.state?.inputs || {})
  const [loading, setLoading] = useState(!result)

  useEffect(() => {
    if (!result && id) {
      const fetchResult = async () => {
        try {
          const headers: HeadersInit = {}
          if (session?.access_token) headers['Authorization'] = `Bearer ${session.access_token}`
          const res = await fetch(`${BASE}/api/v1/screening/${id}`, { headers })
          if (res.ok) {
            const data = await res.json()
            setResult(data)
            setInputs(data.inputs || {})
          }
        } finally {
          setLoading(false)
        }
      }
      fetchResult()
    }
  }, [id, result, session])

  if (loading) {
    return <div className="flex justify-center items-center h-64"><LoadingSpinner size="lg" /></div>
  }

  if (!result) {
    return (
      <div className="p-6 text-center">
        <AlertCircle className="w-12 h-12 text-slate-400 mx-auto mb-3" />
        <p className="text-slate-600">Result not found.</p>
        <Button onClick={() => navigate('/dashboard/screening/new')} variant="primary" className="mt-4">New Screening</Button>
      </div>
    )
  }

  const isHigh = result.result_label === 'High Risk'
  const isMedium = result.result_label === 'Medium Risk'
  const isLow = result.result_label === 'Low Risk'
  const fallback = (result.model_available ?? result.result?.model_available) === false

  const heroConfig = isHigh
    ? { bg: 'bg-red-50 border-red-200', textColor: 'text-red-700', icon: <AlertTriangle className="w-10 h-10 text-red-600" />, badge: <Badge color="danger">High Risk</Badge> }
    : isMedium
      ? { bg: 'bg-amber-50 border-amber-200', textColor: 'text-amber-700', icon: <AlertTriangle className="w-10 h-10 text-amber-600" />, badge: <Badge color="warning">Medium Risk</Badge> }
      : isLow
        ? { bg: 'bg-green-50 border-green-200', textColor: 'text-green-700', icon: <ShieldCheck className="w-10 h-10 text-green-600" />, badge: <Badge color="success">Low Risk</Badge> }
        : { bg: 'bg-slate-50 border-slate-200', textColor: 'text-slate-600', icon: <AlertCircle className="w-10 h-10 text-slate-400" />, badge: <Badge color="neutral">Model Unavailable</Badge> }

  const displayInputs = Object.keys(FIELD_LABELS).map(key => ({
    key,
    label: FIELD_LABELS[key],
    value: inputs[key] !== undefined ? inputs[key] : (key === 'smoking_status' ? inputs['smoking'] : undefined),
    unit: FIELD_UNITS[key] || '',
  })).filter(f => f.value !== undefined)

  const imaging: MedicalScanAnalysis | null | undefined =
    result.imaging_analysis || result.result?.imaging_analysis
  const legacyFileName = result.uploaded_file_name || result.result?.uploaded_file_name
  const legacyFindings = result.file_findings || result.result?.file_findings

  return (
    <div className="p-4 sm:p-6 max-w-3xl mx-auto space-y-6">
      <h1 className="text-2xl font-bold text-slate-900">Screening Result</h1>

      {/* Hero card: Clinical Tabular Risk Engine (kept strictly separate from imaging) */}
      <div className={`rounded-2xl border p-6 sm:p-8 text-center ${heroConfig.bg}`}>
        <p className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-2">
          {fallback ? 'Clinical risk · Rule-based estimate' : 'Clinical risk · MLP and Random Forest'}
        </p>
        <div className="flex justify-center mb-3">{heroConfig.icon}</div>
        <h2 className={`text-3xl font-bold mb-2 ${heroConfig.textColor}`}>{result.result_label || 'Model Unavailable'}</h2>
        <RiskScale label={result.result_label} />
        <p className="text-sm text-slate-700">Based on your 10 clinical and lifestyle inputs, including ALT, BMI and medical history. Imaging findings are assessed separately.</p>
        {fallback && <p className="mt-2 text-sm font-semibold">The trained clinical model was unavailable.</p>}
      </div>
      {imaging && <ScanSummary scan={imaging} />}

      {/* Meta */}
      <div className="flex items-center gap-4 text-sm text-slate-500 flex-wrap">
        {result.model_version && <Badge color="info">Clinical Model: v{result.model_version}</Badge>}
        {result.created_at && <span>{new Date(result.created_at).toLocaleString()}</span>}
      </div>

      {/* Medical Imaging Analysis Card (separate from clinical score) */}
      {(imaging || legacyFileName) && (
        <div className="bg-white rounded-2xl border border-slate-200 p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="font-semibold text-slate-900 flex items-center gap-2">
              <FileText className="w-5 h-5 text-teal-600" />
              Medical Imaging Analysis
            </h3>
            {imaging ? (
              <Badge
                color={
                  imaging.analysis_status === 'ANALYSIS_COMPLETED'
                    ? 'info'
                    : imaging.analysis_status === 'INCONCLUSIVE'
                      ? 'warning'
                      : 'neutral'
                }
              >
                {imaging.analysis_status === 'ANALYSIS_COMPLETED'
                  ? 'Analysis Completed'
                  : imaging.analysis_status === 'INCONCLUSIVE'
                    ? 'Inconclusive'
                    : 'Not Analyzed'}
              </Badge>
            ) : (
              <Badge color="neutral">Document / Legacy Upload</Badge>
            )}
          </div>

          {imaging ? (
            <>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs bg-slate-50 p-3 rounded-xl">
                <div>
                  <p className="text-slate-400">File</p>
                  <p className="font-semibold text-slate-800 truncate">{imaging.uploaded_filename}</p>
                </div>
                <div>
                  <p className="text-slate-400">Modality</p>
                  <p className="font-semibold text-slate-800">{imaging.imaging_modality}</p>
                </div>
                <div>
                  <p className="text-slate-400">Format</p>
                  <p className="font-semibold text-slate-800">{imaging.scan_format}</p>
                </div>
                <div>
                  <p className="text-slate-400">Task</p>
                  <p className="font-semibold text-slate-800">{imaging.detected_disease_task}</p>
                </div>
              </div>

              {imaging.analysis_status === 'NOT_ANALYZED' ? (
                <div className="bg-slate-100 border border-slate-200 rounded-xl p-4 flex items-start gap-3">
                  <ShieldAlert className="w-5 h-5 text-slate-600 flex-shrink-0 mt-0.5" />
                  <div>
                    <p className="font-semibold text-slate-900 text-sm">Analysis not available for this scan.</p>
                    <p className="text-xs text-slate-600 mt-1 leading-relaxed">{imaging.explanation}</p>
                  </div>
                </div>
              ) : (
                <div className="space-y-3">
                  <p className="text-sm font-semibold text-slate-900">
                    {imaging.prediction_or_segmentation_result}
                  </p>
                  <p className="text-xs text-slate-600 leading-relaxed">{imaging.explanation}</p>
                </div>
              )}

              {/* Segmentation Visualization */}
              {imaging.analysis_status === 'ANALYSIS_COMPLETED' && imaging.visualization_base64 && (
                <div className="border border-slate-200 rounded-xl p-3 bg-slate-950 text-center space-y-2">
                  <img
                    src={imaging.visualization_base64}
                    alt="Axial liver segmentation overlay"
                    className="mx-auto max-h-72 rounded-lg object-contain"
                  />
                  <div className="flex items-center justify-center gap-4 text-[11px] text-slate-300">
                    <span className="flex items-center gap-1.5">
                      <span className="w-2.5 h-2.5 rounded-sm bg-teal-400 inline-block" /> Segmented Liver Region
                    </span>
                    {Number(imaging.findings?.suspected_lesion_voxels || 0) > 0 && (
                      <span className="flex items-center gap-1.5">
                        <span className="w-2.5 h-2.5 rounded-sm bg-red-500 inline-block" /> Suspected Lesion Region
                      </span>
                    )}
                  </div>
                </div>
              )}

              {/* Findings Grid */}
              {imaging.analysis_status === 'ANALYSIS_COMPLETED' && imaging.findings && Object.keys(imaging.findings).length > 0 && (
                <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 text-xs">
                  {Object.entries(imaging.findings).map(([k, v]) => (
                    <div key={k} className="bg-slate-50 rounded-lg p-2.5">
                      <p className="text-slate-400 capitalize">{k.replace(/_/g, ' ')}</p>
                      <p className="font-semibold text-slate-800">
                        {Array.isArray(v) ? v.join(' × ') : String(v)}
                      </p>
                    </div>
                  ))}
                </div>
              )}

              {/* Confidence only when genuinely supported */}
              {imaging.confidence !== null && imaging.confidence !== undefined && (
                <p className="text-xs text-slate-600">
                  Model score: <strong>{(imaging.confidence * 100).toFixed(1)}%</strong> (model output score, not diagnostic accuracy)
                </p>
              )}

              {/* Model Metadata & Published Validation */}
              {imaging.model_name && (
                <div className="border-t border-slate-100 pt-3 text-xs text-slate-500 space-y-1">
                  <p>
                    <strong className="text-slate-700">Model:</strong> {imaging.model_name}{' '}
                    {imaging.model_version ? `(${imaging.model_version})` : ''}
                  </p>
                  {imaging.execution_location === 'hosted_gpu' && <p>Processed on the hosted GPU</p>}
                  {imaging.model_source && imaging.model_source !== 'N/A' && (
                    <p className="flex items-center gap-1">
                      <strong className="text-slate-700">Source:</strong>
                      {imaging.model_source.startsWith('https://') ? <a href={imaging.model_source} target="_blank" rel="noreferrer" className="text-teal-700 hover:underline inline-flex items-center gap-1">
                        {imaging.model_source} <ExternalLink className="w-3 h-3" />
                      </a> : imaging.model_source}
                    </p>
                  )}
                  {imaging.published_validation && Object.keys(imaging.published_validation).length > 0 && (
                    <p>
                      <strong className="text-slate-700">Published Benchmark Metrics:</strong>{' '}
                      {Object.entries(imaging.published_validation).map(([k, v]) => `${k}: ${String(v)}`).join(' • ')}
                    </p>
                  )}
                </div>
              )}

              {/* Medical Warnings */}
              {imaging.warnings && imaging.warnings.length > 0 && (
                <div className="bg-amber-50 border border-amber-200 rounded-xl p-3 space-y-1">
                  {imaging.warnings.map((w, idx) => (
                    <p key={idx} className="text-xs text-amber-900">• {w}</p>
                  ))}
                </div>
              )}
            </>
          ) : (
            <div>
              <p className="text-sm font-medium text-slate-800">File: {legacyFileName}</p>
              {legacyFindings && <p className="text-xs text-slate-600 mt-1">{legacyFindings}</p>}
            </div>
          )}
        </div>
      )}

      {/* Input summary */}
      {displayInputs.length > 0 && (
        <div className="bg-white rounded-2xl border border-slate-200 p-6">
          <h3 className="font-semibold text-slate-900 mb-4">Clinical Input Summary</h3>
          <div className="grid grid-cols-2 gap-3">
            {displayInputs.map(({ key, label, value, unit }) => (
              <div key={key} className="bg-slate-50 rounded-xl p-3">
                <p className="text-xs text-slate-500">{label}</p>
                <p className="font-semibold text-slate-800">{String(typeof value === 'boolean' ? (value ? 'Yes' : 'No') : value)} {unit}</p>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Required Medical Disclaimer */}
      <div className="bg-amber-50 border border-amber-200 rounded-2xl p-5 flex gap-3">
        <AlertCircle className="w-5 h-5 text-amber-600 flex-shrink-0 mt-0.5" />
        <div>
          <p className="font-semibold text-amber-900 text-sm mb-1">Academic Prototype &amp; Medical Disclaimer</p>
          <p className="text-xs text-amber-800 leading-relaxed">
            This application is an academic screening-support prototype. Results are not a medical diagnosis and must be reviewed by a qualified healthcare professional. Never disregard professional medical advice or delay seeking it because of information provided by this application.
          </p>
        </div>
      </div>

      {/* CTAs */}
      <div className="flex flex-wrap gap-3">
        <Button onClick={() => navigate('/dashboard/whatif')} variant="primary">
          <FlaskConical className="w-4 h-4" /> Explore What-If Scenario
        </Button>
        <Button onClick={() => navigate('/dashboard/screening/new')} variant="outline">
          <Stethoscope className="w-4 h-4" /> New Screening
        </Button>
      </div>
    </div>
  )
}
