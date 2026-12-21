import type { MedicalScanAnalysis } from '../pages/NewScreening'

export function ScanSummary({ scan }: { scan: MedicalScanAnalysis }) {
  const findings = scan.findings || {}
  const count = findings.suspected_lesion_regions_count
  const score = findings.lesion_score
  const threshold = findings.decision_threshold
  const v8 = typeof score === 'number' && typeof threshold === 'number'
  const complete = scan.analysis_status === 'ANALYSIS_COMPLETED'
  const flagged = complete && (v8 ? score >= threshold : Number(count) > 0)
  let title = 'Scan not analyzed'
  if (scan.analysis_status === 'INCONCLUSIVE') title = 'Inconclusive scan'
  if (complete) {
    if (v8) title = flagged ? 'V8 flagged a possible lesion' : 'V8 score below the lesion threshold'
    else if (typeof count === 'number') title = flagged ? 'Possible liver lesion detected' : 'No focal lesion identified above threshold'
    else title = 'Liver anatomy mapped'
  }
  return (
    <div role="status" className={`rounded-xl border p-4 ${flagged || !complete
      ? 'bg-amber-50 border-amber-300 text-amber-950'
      : 'bg-sky-50 border-sky-200 text-sky-950'}`}>
      <p className="text-xs uppercase tracking-wider font-semibold">Imaging finding</p>
      <h3 className="text-xl font-bold mt-1">{title}</h3>
      {complete && typeof count === 'number' && (
        <p className="text-sm mt-1">{count} suspected region(s) · Estimated liver volume {String(findings.estimated_liver_volume_ml)} mL</p>
      )}
      {complete && v8 && <p className="text-sm mt-1">Experimental score {score.toFixed(4)} · Threshold {threshold}</p>}
      <p className="text-xs mt-2">The scan alone cannot assign a Low, Medium or High clinical risk level. Review the scan with a qualified clinician.</p>
    </div>
  )
}

export function RiskScale({ label }: { label: string }) {
  const labels = ['Low Risk', 'Medium Risk', 'High Risk']
  const colors = ['bg-emerald-700', 'bg-amber-700', 'bg-red-700']
  if (!labels.includes(label)) return null
  return (
    <div className="grid grid-cols-3 gap-1 text-center my-3" aria-label="Clinical risk scale">
      {labels.map((level, i) => (
        <span key={level} aria-current={level === label ? 'true' : undefined}
          className={`rounded-lg py-2 text-xs sm:text-sm font-semibold ${level === label ? colors[i] + ' text-white' : 'bg-white text-slate-500'}`}>
          {level === label && '✓ '}{level}
        </span>
      ))}
    </div>
  )
}
