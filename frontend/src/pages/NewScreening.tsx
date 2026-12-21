import { BACKEND_URL as BASE } from '../lib/api'
import { RiskScale, ScanSummary } from '../components/ScanSummary'
import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import axios from 'axios'
import {
  ChevronRight, ChevronLeft, Loader2, CloudUpload, FileText,
  X
} from 'lucide-react'
import { useAuth } from '../hooks/useAuth'
import toast from 'react-hot-toast'


interface ScanValidationInfo {
  valid: boolean
  scan_format: string
  imaging_modality: string
  num_slices: number
  volume_shape: number[]
  spacing_mm: number[]
  orientation: string
  is_complete_3d: boolean
  has_slice_gaps: boolean
  mri_sequence_hint?: string | null
  warnings: string[]
  errors: string[]
}

export interface MedicalScanAnalysis {
  execution_location?: 'local' | 'hosted_gpu'
  created_at?: string
  analysis_id?: string | null
  analysis_status: 'ANALYSIS_COMPLETED' | 'INCONCLUSIVE' | 'NOT_ANALYZED' | string
  processing_status: string
  uploaded_filename: string
  imaging_modality: string
  scan_format: string
  detected_disease_task: string
  prediction_or_segmentation_result?: string | null
  model_name?: string | null
  model_version?: string | null
  model_source?: string | null
  published_validation: Record<string, unknown>
  confidence?: number | null
  warnings: string[]
  explanation: string
  findings: Record<string, unknown>
  visualization_base64?: string | null
  disclaimer: string
}

interface ImageDescription {
  format: string
  width: number
  height: number
  description: string
  source: 'gemini' | 'local'
}

interface FormDataState {
  age: number
  gender: 'Male' | 'Female'
  bmi: number
  diabetes: boolean
  hypertension: boolean
  genetic_risk: 'Low' | 'Medium' | 'High'
  alcohol_consumption: number
  smoking_status: 'Never' | 'Former' | 'Current'
  physical_activity: number
  liver_function_test: number
}

const INITIAL: FormDataState = {
  age: 35, gender: 'Male', bmi: 22.5,
  diabetes: false, hypertension: false, genetic_risk: 'Low',
  alcohol_consumption: 0, smoking_status: 'Never', physical_activity: 3,
  liver_function_test: 20,
}

const steps = [
  '3D Medical Scan Upload',
  'Basic Information',
  'Medical History',
  'Lifestyle',
  'Liver Function Test & Review',
]

function StepDots({ current, total }: { current: number; total: number }) {
  return (
    <div className="flex items-center gap-2 justify-center mb-6">
      {Array.from({ length: total }).map((_, i) => (
        <div
          key={i}
          className={`h-2 rounded-full transition-all ${
            i === current ? 'w-8 bg-teal-700' : i < current ? 'w-2 bg-teal-400' : 'w-2 bg-slate-200'
          }`}
        />
      ))}
    </div>
  )
}

function ToggleSwitch({ checked, onChange, label }: { checked: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <label className="flex items-center justify-between cursor-pointer">
      <span className="text-sm font-medium text-slate-700">{label}</span>
      <div className="relative" onClick={() => onChange(!checked)}>
        <div className={`w-11 h-6 rounded-full transition-colors ${checked ? 'bg-teal-600' : 'bg-slate-300'}`} />
        <div className={`absolute top-0.5 left-0.5 w-5 h-5 bg-white rounded-full shadow transition-transform ${checked ? 'translate-x-5' : ''}`} />
      </div>
    </label>
  )
}

export default function NewScreening() {
  const navigate = useNavigate()
  const { session } = useAuth()
  const [step, setStep] = useState(0)
  const [form, setForm] = useState<FormDataState>(INITIAL)
  const [submitting, setSubmitting] = useState(false)
  const [preview, setPreview] = useState<{ form: FormDataState; label: string; model: boolean } | null>(null)
  const [eta, setEta] = useState<number | null>(null)
  const [scanError, setScanError] = useState('')

  // Imaging workflow state
  const [hostedCtEnabled, setHostedCtEnabled] = useState(false)
  const [imageDescriptionEnabled, setImageDescriptionEnabled] = useState(false)
  const [imageResult, setImageResult] = useState<ImageDescription | null>(null)
  const [uploadProgress, setUploadProgress] = useState<number>(0)
  const [inferenceProgress, setInferenceProgress] = useState<number>(0)
  const [phase, setPhase] = useState<'idle' | 'uploading' | 'inferring'>('idle')
  const [scanQueued, setScanQueued] = useState(false)
  const [validationInfo, setValidationInfo] = useState<ScanValidationInfo | null>(null)
  const [scanAnalysis, setScanAnalysis] = useState<MedicalScanAnalysis | null>(null)
  const [unidentifiedVolume, setUnidentifiedVolume] = useState<File | null>(null)
  const [pdfNote, setPdfNote] = useState<{ fileName: string; summary: string; extractedAlt?: number | null } | null>(null)
  const [skipScan, setSkipScan] = useState(false)
  const mountedRef = useRef(true)

  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
    }
  }, [])

  const up = (field: keyof FormDataState, value: unknown) => setForm(f => ({ ...f, [field]: value }))

  // Load model registry availability
  useEffect(() => {
    const fetchUploadCapabilities = async () => {
      try {
        const headers: Record<string, string> = {}
        if (session?.access_token) headers['Authorization'] = `Bearer ${session.access_token}`
        const res = await fetch(`${BASE}/api/v1/uploads/models`, { headers })
        if (res.ok) {
          const data = await res.json()
          setHostedCtEnabled(data.hosted_ct_enabled === true)
          setImageDescriptionEnabled(data.image_description_enabled === true)
        }
      } catch {
        // Non-blocking
      }
    }
    fetchUploadCapabilities()
  }, [session])

  const uploadFiles = async (files: File[], modality?: 'CT' | 'MRI') => {
    if (!files.length || phase !== 'idle') return

    const firstLower = files[0].name.toLowerCase()
    const nifti = files.length === 1 && /\.nii(\.gz)?$/.test(firstLower)
    const ordinaryImage = /\.(png|jpe?g|webp)$/.test(firstLower)
    if (files.length > 1 && files.some(file => !/\.(dcm|dicom)$/i.test(file.name))) {
      setScanError('Choose one file or a complete DICOM series')
      return
    }
    if (nifti && files[0].size > 300 * 1024 * 1024) {
      toast.error('Choose a NIfTI file of 300 MB or less.')
      return
    }
    const useHostedCt = hostedCtEnabled && nifti && modality !== 'MRI' && window.confirm(
      'Send this de-identified research CT to the configured cloud service for processing? Choose Cancel to process it locally.',
    )
    setUnidentifiedVolume(null)
    setImageResult(null)
    setScanAnalysis(null)
    setValidationInfo(null)
    setPdfNote(null)
    setSkipScan(false)
    setScanError('')
    setEta(null)
    setScanQueued(false)
    setUploadProgress(0)

    const authHeaders: Record<string, string> = {}
    if (session?.access_token) authHeaders['Authorization'] = `Bearer ${session.access_token}`

    if (ordinaryImage) {
      const allowGemini = imageDescriptionEnabled && window.confirm(
        'Send this non-sensitive image to Google for a description? Choose Cancel for local file details. Use only images free of patient, personal, or confidential information.',
      )
      setPhase('uploading')
      try {
        const fd = new FormData()
        fd.append('file', files[0])
        fd.append('allow_gemini', String(allowGemini))
        const { data } = await axios.post<ImageDescription>(`${BASE}/api/v1/uploads/describe-image`, fd, {
          headers: authHeaders,
          onUploadProgress: evt => {
            if (evt.total) setUploadProgress(Math.round((evt.loaded / evt.total) * 100))
          },
        })
        setImageResult(data)
      } catch (err: unknown) {
        const detail = axios.isAxiosError(err) ? err.response?.data?.detail : null
        setScanError(typeof detail === 'string' ? detail : 'Could not read the image')
      } finally {
        if (mountedRef.current) setPhase('idle')
      }
      return
    }

    // PDF lab report flow (biomarker extraction only, never synthetic image diagnosis)
    if (files.length === 1 && firstLower.endsWith('.pdf')) {
      setPhase('uploading')
      try {
        const fd = new FormData()
        fd.append('file', files[0])
        const res = await axios.post(`${BASE}/api/v1/uploads/medical-file`, fd, {
          headers: authHeaders,
          onUploadProgress: evt => {
            if (evt.total) setUploadProgress(Math.round((evt.loaded / evt.total) * 100))
          },
        })
        const data = res.data
        if (!data.uploaded) {
          toast.error(data.validation_message || 'PDF validation failed')
          return
        }
        setPdfNote({
          fileName: data.file_name,
          summary: data.findings_summary || data.validation_message,
          extractedAlt: data.extracted_alt,
        })
        if (data.extracted_alt) {
          up('liver_function_test', data.extracted_alt)
          toast.success(`PDF validated — extracted ALT: ${data.extracted_alt} U/L`)
        } else {
          toast.success('PDF laboratory/radiology document validated.')
        }
      } catch (err: unknown) {
        const msg = axios.isAxiosError(err) ? err.response?.data?.detail : null
        toast.error(msg || 'Failed to upload PDF document')
      } finally {
        setPhase('idle')
      }
      return
    }

    // 3D DICOM series / NIfTI / 2D image non-blocking async pipeline (single upload + live job progress)
    setInferenceProgress(0)
    setPhase('uploading')
    try {
      const fd = new FormData()
      files.forEach(f => fd.append('files', f))
      fd.append('requested_task', 'auto')
      if (useHostedCt) fd.append('allow_hosted_ct', 'true')
      if (modality) fd.append('modality', modality)

      const startRes = await axios.post<{
        job_id: string
        status: string
        reused?: boolean
        remaining_seconds?: number | null
        progress_pct: number
        validation_info?: ScanValidationInfo | null
        result?: MedicalScanAnalysis | null
        error?: string | null
      }>(`${BASE}/api/v1/uploads/analyze-async`, fd, {
        headers: authHeaders,
        onUploadProgress: evt => {
          if (evt.total) setUploadProgress(Math.round((evt.loaded / evt.total) * 100))
        },
      })

      let job = startRes.data
      setPhase('inferring')
      setScanQueued(job.status === 'queued')
      setInferenceProgress(job.progress_pct || 10)
      if (job.validation_info) setValidationInfo(job.validation_info)

      while (mountedRef.current && (job.status === 'queued' || job.status === 'running')) {
        await new Promise(resolve => setTimeout(resolve, job.progress_pct >= 90 ? 1200 : 3000))
        if (!mountedRef.current) return
        const pollRes = await axios.get<typeof job>(`${BASE}/api/v1/uploads/jobs/${job.job_id}`, {
          headers: authHeaders,
        })
        job = pollRes.data
        setScanQueued(job.status === 'queued')
        setInferenceProgress(job.progress_pct)
        setEta(job.remaining_seconds ?? null)
        if (job.validation_info) setValidationInfo(job.validation_info)
      }

      if (!mountedRef.current) return
      if (job.status === 'failed' || !job.result) {
        throw new Error(job.error || 'Scan analysis failed')
      }

      const analysis = job.result
      setScanAnalysis(analysis)
      if (nifti && !modality && analysis.imaging_modality === 'UNKNOWN'
          && job.validation_info?.is_complete_3d && !job.validation_info.errors.length) {
        setUnidentifiedVolume(files[0])
      }

      if (analysis.analysis_status === 'ANALYSIS_COMPLETED') {
        toast.success(job.reused ? 'Loaded your saved result for this exact scan.' : '3D scan analysis completed.')
      } else if (analysis.analysis_status === 'INCONCLUSIVE') {
        toast('Scan processed with Inconclusive status — review scan warnings.', { icon: '⚠️' })
      } else {
        toast.error('Analysis not available for this scan.')
      }
    } catch (err: unknown) {
      const msg = axios.isAxiosError(err) ? err.response?.data?.detail : (err instanceof Error ? err.message : null)
      const message = typeof msg === 'string' ? msg : 'Scan upload or processing failed'
      setScanError(message)
      toast.error(message)
    } finally {
      if (mountedRef.current) setPhase('idle')
    }
  }

  const validateStep = (): boolean => {
    if (step === 0) {
      if (phase === 'inferring') return true
      if (!scanAnalysis && !pdfNote && !skipScan) {
        toast.error('Upload a 3D CT/MRI scan (DICOM series or NIfTI), a PDF report, or select Clinical-Only Screening.')
        return false
      }
    }
    if (step === 1) {
      if (form.age < 18 || form.age > 125) { toast.error('Age must be between 18 and 125'); return false }
      if (form.bmi < 10 || form.bmi > 250) { toast.error('BMI must be between 10 and 250'); return false }
    }
    if (step === 3) {
      if (form.alcohol_consumption < 0 || form.alcohol_consumption > 250) { toast.error('Alcohol must be between 0 and 250 units/week'); return false }
      if (form.physical_activity < 0 || form.physical_activity > 168) { toast.error('Physical activity must be between 0 and 168 hours/week'); return false }
    }
    if (step === 4) {
      if (form.liver_function_test < 1 || form.liver_function_test > 10000) { toast.error('ALT value must be between 1 and 10,000 U/L'); return false }
    }
    return true
  }

  const handleNext = () => {
    if (validateStep()) setStep(s => Math.min(s + 1, steps.length - 1))
  }

  const handleSubmit = async () => {
    if (!validateStep() || phase === 'uploading' || submitting) return
    if (scanError && !skipScan) {
      setStep(0)
      return
    }
    const previewOnly = phase === 'inferring'
    setSubmitting(true)
    try {
      const headers: HeadersInit = { 'Content-Type': 'application/json' }
      if (session?.access_token) headers['Authorization'] = `Bearer ${session.access_token}`

      // Keep clinical risk prediction strictly separate from medical image analysis
      const payload = {
        ...form,
        smoking: form.smoking_status,
        uploaded_file_name: pdfNote?.fileName ?? null,
        file_prediction: pdfNote ? 'PDF_VALIDATED' : null,
        file_findings: pdfNote?.summary ?? null,
        imaging_analysis_id: scanAnalysis?.analysis_id ?? null,

      }

      const res = await fetch(`${BASE}/api/v1/screening/${previewOnly ? 'preview' : 'predict'}`, {
        method: 'POST',
        headers,
        body: JSON.stringify(payload),
      })

      if (!res.ok) {
        const err = await res.json().catch(() => ({}))
        throw new Error(err.detail || 'Prediction failed')
      }

      const result = await res.json()
      if (previewOnly) {
        setPreview({ form, label: result.result_label, model: result.model_available })
        return
      }
      const recordId = result.record_id || result.id || 'latest'
      navigate(`/dashboard/screening/${recordId}`, { state: { result, inputs: form } })
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : 'Submission failed')
    } finally {
      setSubmitting(false)
    }
  }

  const labelClass = 'block text-sm font-medium text-slate-700 mb-1'
  const inputClass = 'w-full rounded-xl border border-slate-300 px-3 py-2.5 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-teal-500'

  return (
    <div className="p-4 sm:p-6 max-w-3xl mx-auto">
      <div className="mb-6">
        <h1 className="text-2xl font-bold text-slate-900">{step === 0 ? 'Upload a scan' : 'Clinical screening'}</h1>
        {step === 0 && <p className="mt-2 text-sm text-slate-600">Add a file for review or go straight to the clinical questionnaire.</p>}
        {step > 0 && <p className="text-slate-500 text-sm mt-1">Step {step} of {steps.length - 1} · {steps[step]}</p>}
      </div>

      {step > 0 && <StepDots current={step - 1} total={steps.length - 1} />}
      {step > 0 && phase === 'inferring' && (
        <div role="status" className="mb-4 rounded-xl border border-teal-200 bg-teal-50 p-4 text-sm text-teal-950">
          <strong>Scan in progress · {inferenceProgress}%</strong>
          {eta != null && eta > 0 && <span> · About {eta < 60 ? eta + ' seconds' : Math.ceil(eta / 60) + ' min'} left</span>}
          <p className="mt-1">Keep this page open while the scan runs.</p>
          <p className="mt-1 text-xs">{step === 4
            ? 'Preview clinical risk now. Save the combined report once the scan finishes.'
            : 'Continue the questionnaire while the scan runs. Keep this page open.'}</p>
        </div>
      )}
      {scanError && !skipScan && (
        <div role="alert" className="mb-4 rounded-xl bg-amber-50 p-4 text-sm text-amber-900">
          {scanError}. {step === 0 ? 'Choose the file again to retry.' : 'Return to the upload to retry.'}
          {step > 0 && <button type="button" onClick={() => setStep(0)} className="underline ml-2">Review upload</button>}
        </div>
      )}
      {step > 0 && scanAnalysis && <div className="mb-4"><ScanSummary scan={scanAnalysis} /></div>}

      <div className="bg-white rounded-2xl shadow-sm border border-slate-200 p-5 sm:p-6 space-y-6">
        {/* Step 0: Complete Medical Scan / Document Upload */}
        {step === 0 && (
          <div className="space-y-5">
            {phase === 'idle' ? (
              <div>
                <input
                  id="screening-upload"
                  type="file"
                  multiple
                  accept=".dcm,.dicom,.nii,.nii.gz,.pdf,.png,.jpg,.jpeg,.webp"
                  aria-label="Choose files"
                  className="peer sr-only"
                  onChange={event => {
                    const files = Array.from(event.currentTarget.files ?? [])
                    event.currentTarget.value = ''
                    void uploadFiles(files)
                  }}
                />
                <label htmlFor="screening-upload"
                  className="scan-drop flex cursor-pointer flex-col items-center rounded-xl border-2 border-dashed border-teal-300 p-8 text-center hover:bg-teal-50 peer-focus-visible:outline peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-teal-700">
                  <CloudUpload aria-hidden="true" className="mb-3 h-9 w-9 text-teal-700" />
                  <span className="font-semibold text-slate-900">{scanAnalysis || pdfNote || imageResult ? 'Choose another file' : 'Choose files'}</span>
                  <span className="mt-1 text-sm text-slate-600">3D CT or MRI scan, PNG, JPEG, WebP, or PDF lab report</span>
                  <span className="mt-1 text-xs text-slate-500">NIfTI (.nii or .nii.gz) up to 300 MB, or a complete DICOM series up to 200 MB.</span>
                </label>
              </div>
            ) : (
              <div role="status" className="space-y-2 rounded-xl border border-teal-200 bg-teal-50 p-5 text-sm text-teal-950">
                <div className="flex items-center gap-2 font-semibold">
                  <Loader2 aria-hidden="true" className="h-4 w-4 animate-spin" />
                  {phase === 'uploading'
                    ? uploadProgress >= 100 ? 'Processing file' : `Uploading file · ${uploadProgress}%`
                    : scanQueued ? 'Waiting for the current scan to finish' : `Analyzing scan · ${inferenceProgress}%`}
                </div>
                <progress aria-label="Processing progress" className="h-2 w-full accent-teal-700" max={100}
                  value={scanQueued || (phase === 'uploading' && uploadProgress >= 100)
                    ? undefined : phase === 'uploading' ? uploadProgress : inferenceProgress} />
                <p>{phase === 'inferring' && eta != null && eta > 0
                  ? `About ${eta < 60 ? eta + ' seconds' : Math.ceil(eta / 60) + ' min'} left. Keep this page open.`
                  : 'Keep this page open. Your result will appear here.'}</p>
              </div>
            )}

            {imageResult && (
              <div role="status" className="space-y-2 rounded-xl border border-sky-200 bg-sky-50 p-4">
                <h2 className="font-semibold text-slate-900">{imageResult.source === 'gemini' ? 'Image description' : 'Image details'}</h2>
                <p className="whitespace-pre-wrap text-sm text-slate-700">{imageResult.description}</p>
                <p className="text-xs text-slate-600">{imageResult.format} · {imageResult.width} × {imageResult.height} pixels</p>
              </div>
            )}

            {scanAnalysis && (
              <div className="space-y-3">
                <p className="truncate text-sm font-semibold text-slate-900">{scanAnalysis.uploaded_filename}</p>
                <ScanSummary scan={scanAnalysis} />
                {scanAnalysis.analysis_status !== 'ANALYSIS_COMPLETED' && (
                  <p className="text-sm leading-relaxed text-slate-700">{scanAnalysis.explanation}</p>
                )}
                {unidentifiedVolume && (
                  <div className="flex flex-wrap items-center gap-2 text-sm">
                    <span>Which type of scan did you upload?</span>
                    {(['CT', 'MRI'] as const).map(type => (
                      <button key={type} type="button" className="rounded-lg border px-3 py-1.5 text-teal-800"
                        onClick={() => void uploadFiles([unidentifiedVolume], type)}>{type}</button>
                    ))}
                  </div>
                )}
                {(scanAnalysis.analysis_status === 'ANALYSIS_COMPLETED' || scanAnalysis.warnings.length > 0 || scanAnalysis.model_name || validationInfo?.errors.length) && (
                  <details className="text-sm text-slate-600">
                    <summary className="cursor-pointer font-medium text-teal-800">Scan details</summary>
                    {scanAnalysis.analysis_status === 'ANALYSIS_COMPLETED' && <p className="mt-2">{scanAnalysis.explanation}</p>}
                    {scanAnalysis.model_name && <p className="mt-2">{scanAnalysis.model_name} ({scanAnalysis.model_version})</p>}
                    {scanAnalysis.prediction_or_segmentation_result && <p>{scanAnalysis.prediction_or_segmentation_result}</p>}
                    {scanAnalysis.execution_location === 'hosted_gpu' && <p>Processed on the hosted GPU.</p>}
                    {[...new Set([...(validationInfo?.errors ?? []), ...scanAnalysis.warnings])].map(warning => (
                      <p key={warning} className="mt-1">{warning}</p>
                    ))}
                  </details>
                )}
              </div>
            )}

            {/* PDF Validation Preview */}
            {pdfNote && (
              <div className="rounded-xl border border-teal-200 bg-teal-50/50 p-4 flex items-start justify-between gap-3">
                <div className="flex items-start gap-2.5">
                  <FileText className="w-5 h-5 text-teal-700 mt-0.5" />
                  <div>
                    <p className="text-sm font-semibold text-slate-900">{pdfNote.fileName}</p>
                    <p className="text-xs text-slate-600 mt-0.5">{pdfNote.summary}</p>
                  </div>
                </div>
                <button type="button" onClick={() => setPdfNote(null)} className="text-slate-400 hover:text-red-600">
                  <X className="w-4 h-4" />
                </button>
              </div>
            )}

          </div>
        )}

        {/* Step 1: Basic Information */}
        {step === 1 && (
          <>
            <div>
              <label className={labelClass}>Age: <span className="font-bold text-teal-700">{form.age} years</span></label>
              <input type="range" min={18} max={125} value={form.age} onChange={e => up('age', Number(e.target.value))} className="w-full accent-teal-600" />
              <input type="number" min={18} max={125} value={form.age} onChange={e => up('age', Number(e.target.value))} className={`${inputClass} mt-2`} />
            </div>
            <div>
              <label className={labelClass}>Gender</label>
              <div className="flex gap-4">
                {(['Male', 'Female'] as const).map(g => (
                  <label key={g} className="flex items-center gap-2 cursor-pointer">
                    <input type="radio" name="gender" checked={form.gender === g} onChange={() => up('gender', g)} className="accent-teal-600" />
                    <span className="text-sm text-slate-700">{g}</span>
                  </label>
                ))}
              </div>
            </div>
            <div>
              <label className={labelClass}>BMI (Body Mass Index) — <span className="font-bold text-teal-700">{form.bmi} kg/m²</span></label>
              <input type="number" min={10} max={250} step={0.1} value={form.bmi} onChange={e => up('bmi', Number(e.target.value))} className={inputClass} />
              <p className="text-xs text-slate-500 mt-1">Normal reference range: 18.5–24.9 kg/m². Supports full physiological spectrum up to 250 kg/m².</p>
            </div>
          </>
        )}

        {/* Step 2: Medical History */}
        {step === 2 && (
          <>
            <ToggleSwitch checked={form.diabetes} onChange={v => up('diabetes', v)} label="Diabetes" />
            <ToggleSwitch checked={form.hypertension} onChange={v => up('hypertension', v)} label="Hypertension" />
            <div>
              <label className={labelClass}>Genetic Risk</label>
              <select value={form.genetic_risk} onChange={e => up('genetic_risk', e.target.value)} className={inputClass}>
                <option value="Low">Low</option>
                <option value="Medium">Medium</option>
                <option value="High">High</option>
              </select>
              <p className="text-xs text-slate-500 mt-1">Family history of liver disease or liver cancer</p>
            </div>
          </>
        )}

        {/* Step 3: Lifestyle */}
        {step === 3 && (
          <>
            <div>
              <label className={labelClass}>Alcohol Consumption: <span className="font-bold text-teal-700">{form.alcohol_consumption} units/week</span></label>
              <input type="range" min={0} max={100} value={Math.min(form.alcohol_consumption, 100)} onChange={e => up('alcohol_consumption', Number(e.target.value))} className="w-full accent-teal-600" />
              <input type="number" min={0} max={250} step={0.5} value={form.alcohol_consumption} onChange={e => up('alcohol_consumption', Number(e.target.value))} className={`${inputClass} mt-2`} placeholder="Or enter exact units/week (0-250)" />
              <p className="text-xs text-slate-500 mt-1">1 unit ≈ 10ml pure alcohol. Supports full intake range up to 250 units/week.</p>
            </div>
            <div>
              <label className={labelClass}>Smoking Status</label>
              <div className="flex gap-4 flex-wrap">
                {(['Never', 'Former', 'Current'] as const).map(s => (
                  <label key={s} className="flex items-center gap-2 cursor-pointer">
                    <input type="radio" name="smoking" checked={form.smoking_status === s} onChange={() => up('smoking_status', s)} className="accent-teal-600" />
                    <span className="text-sm text-slate-700">{s}</span>
                  </label>
                ))}
              </div>
            </div>
            <div>
              <label className={labelClass}>Physical Activity: <span className="font-bold text-teal-700">{form.physical_activity} hrs/week</span></label>
              <input type="range" min={0} max={40} value={Math.min(form.physical_activity, 40)} onChange={e => up('physical_activity', Number(e.target.value))} className="w-full accent-teal-600" />
              <input type="number" min={0} max={168} step={0.5} value={form.physical_activity} onChange={e => up('physical_activity', Number(e.target.value))} className={`${inputClass} mt-2`} placeholder="Or enter exact hours/week (0-168)" />
              <p className="text-xs text-slate-500 mt-1">Moderate or strenuous exercise/labor per week (max 168 hours in a week).</p>
            </div>
          </>
        )}

        {/* Step 4: Liver Function Test & Review */}
        {step === 4 && (
          <>
            <div>
              <label className={labelClass}>Liver Function Test (ALT) — U/L</label>
              <input type="number" min={1} max={10000} step={0.1} value={form.liver_function_test} onChange={e => up('liver_function_test', Number(e.target.value))} className={inputClass} />
              <p className="text-xs text-slate-500 mt-1">Alanine Aminotransferase from blood lab report. Normal reference range: 7–56 U/L.</p>
            </div>

            <div className="bg-slate-50 rounded-xl p-4 border border-slate-200">
              <p className="text-sm font-semibold text-slate-700 mb-3">Review Your Answers</p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-sm">
                {[
                  ['Medical Scan', phase === 'inferring' ? 'Processing' : scanAnalysis ? `${scanAnalysis.uploaded_filename} (${scanAnalysis.analysis_status})` : pdfNote ? `${pdfNote.fileName} (PDF)` : 'Clinical-only screening'],
                  ['Age', form.age], ['Gender', form.gender], ['BMI', form.bmi],
                  ['Diabetes', form.diabetes ? 'Yes' : 'No'], ['Hypertension', form.hypertension ? 'Yes' : 'No'],
                  ['Genetic Risk', form.genetic_risk], ['Alcohol', `${form.alcohol_consumption} u/wk`],
                  ['Smoking', form.smoking_status], ['Activity', `${form.physical_activity} h/wk`],
                  ['ALT', `${form.liver_function_test} U/L`],
                ].map(([k, v]) => (
                  <div key={String(k)} className="flex justify-between gap-2">
                    <span className="text-slate-500">{k}:</span>
                    <span className="font-medium text-slate-800 text-right truncate">{String(v)}</span>
                  </div>
                ))}
              </div>
            </div>
          </>
        )}
      </div>

      {step === 4 && preview?.form === form && (
        <div role="status" className="mt-4 p-5 border rounded-xl bg-slate-50 border-slate-200">
          <p className="text-xs font-semibold uppercase text-slate-600">Clinical preview · Unsaved</p>
          <h2 className="text-2xl font-bold text-slate-900">{preview.label}</h2>
          <RiskScale label={preview.label} />
          <p className="text-sm text-slate-600">{preview.model ? 'Clinical model' : 'Rule-based estimate'} using the ten answers above. Imaging is assessed separately. This research result cannot diagnose disease.</p>
        </div>
      )}

      {/* Nav buttons */}
      <div className="mt-6 flex justify-between">
        {step === 0 ? (
          phase !== 'uploading' && !imageResult && (
            <button type="button" className="secondary text-sm"
              onClick={() => {
                if (phase === 'idle' && !scanAnalysis && !pdfNote) {
                  setSkipScan(true)
                  setScanError('')
                }
                setStep(1)
              }}>
              {phase === 'inferring' ? 'Add clinical information while the scan runs' : 'Open clinical questionnaire'}
            </button>
          )
        ) : <>
        <button
          onClick={() => setStep(s => Math.max(s - 1, 0))}
          className="flex items-center gap-2 px-4 py-2 rounded-xl border border-slate-300 text-sm text-slate-600 hover:bg-slate-50 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
        >
          <ChevronLeft className="w-4 h-4" /> Previous
        </button>

        {step < steps.length - 1 ? (
          <button
            onClick={handleNext}
            disabled={phase === 'uploading'}
            className="flex items-center gap-2 px-6 py-2 rounded-xl bg-teal-700 text-white text-sm font-medium hover:bg-teal-800 transition-colors"
          >
            Next <ChevronRight className="w-4 h-4" />
          </button>
        ) : (
          <button
            onClick={handleSubmit}
            disabled={submitting || (phase === 'inferring' && preview?.form === form)}
            className="flex items-center gap-2 px-6 py-2 rounded-xl bg-teal-700 text-white text-sm font-medium hover:bg-teal-800 disabled:opacity-50 transition-colors"
          >
            {submitting ? <><Loader2 className="w-4 h-4 animate-spin" /> Submitting...</>
              : phase === 'inferring' ? (preview?.form === form ? 'Waiting for scan' : 'Preview clinical risk')
              : scanError && !skipScan ? 'Review upload' : 'Submit for Screening'}
          </button>
        )}
        </>}
      </div>
    </div>
  )
}
