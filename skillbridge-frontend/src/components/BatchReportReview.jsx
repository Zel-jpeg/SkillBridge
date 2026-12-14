import { useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useApi, invalidateCache, fetchWithDedup } from '../hooks/useApi'
import DialogShell from './DialogShell'
import AvailabilityReview from './AvailabilityReview'
import ConfirmModal from './admin/ConfirmModal'
import { downloadCycleReport } from '../utils/cycleReports'

const button = 'inline-flex min-h-11 items-center justify-center rounded-xl border border-gray-300 px-3 py-2 text-xs font-semibold text-green-800 hover:bg-green-50 disabled:opacity-50 dark:border-gray-700 dark:text-green-300 dark:hover:bg-green-950 focus-visible:outline-2 focus-visible:outline-green-600'

export default function BatchReportReview({ batchId, role, mode = 'launcher', onClose, onSaved }) {
  const [screen, setScreen] = useState(null)
  const [confirming, setConfirming] = useState(false)
  const [reviewed, setReviewed] = useState(false)
  const [note, setNote] = useState('')
  const [version, setVersion] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const pending = useRef(false)
  const current = mode === 'launcher' ? screen : mode
  const url = `/api/instructor/batches/${batchId}/closeout/`
  const { data, loading, error: readError, errorStatus } = useApi(current ? url : null)
  const { request } = useApi()
  const preview = [401, 403, 404].includes(errorStatus) ? null : data?.preview
  const blocked = preview && (preview.unfinished_attempts > 0 || preview.pending_retakes > 0)
  const canArchive = current === 'review' && preview?.batch.status === 'active'
  function close() { if (!pending.current) { setScreen(null); onClose?.() } }
  async function archive() {
    if (pending.current) return
    pending.current = true; setBusy(true); setError('')
    try {
      const result = await request('post', url, { review_token: data.review_token, note }, { silentError: true })
      if (!result.ok) { setError(result.message || 'Review the latest batch records before retrying.'); setConfirming(false); invalidateCache(url); return result }
      setConfirming(false); setVersion(String(result.data.version)); setScreen('reports')
      invalidateCache('/api/instructor/batches/'); invalidateCache('/api/placements/'); invalidateCache(url)
      onSaved?.()
      await fetchWithDedup(url)
    } catch { setError('The report may have been saved. Refresh the batch before retrying.') }
    finally { pending.current = false; setBusy(false) }
  }
  async function download(format) {
    if (pending.current) return
    pending.current = true; setBusy(true); setError('')
    try {
      const { data: saved } = await fetchWithDedup(`${url}?version=${version || preview.snapshot_count}`)
      await downloadCycleReport(saved, format)
    } catch { setError('Could not download this saved version. Try again; its records remain preserved.') }
    finally { pending.current = false; setBusy(false) }
  }
  const content = <div className="min-h-0 space-y-4 overflow-y-auto overscroll-contain p-4 text-sm leading-relaxed sm:px-6 sm:py-5">
    {loading && !preview && <p role="status">Loading batch records…</p>}
    {(error || readError) && <p role="alert" className="text-rose-700 dark:text-rose-300">{error || readError}</p>}
    {preview && (current === 'reports' ? <>
      <div><h3 className="text-sm font-semibold">Saved batch reports</h3><p className="mt-1 text-gray-600 dark:text-gray-300">{preview.batch.name} · Downloads use the facts recorded when each report was saved.</p></div>
      {preview.snapshot_count > 0 ? <div className="flex flex-wrap items-center gap-3"><label>Saved version <select className="ml-2 min-h-11 rounded-xl border border-gray-300 bg-transparent px-3 dark:border-gray-700" value={version || String(preview.snapshot_count)} onChange={e => setVersion(e.target.value)}>{Array.from({ length: preview.snapshot_count }, (_, i) => <option key={i} value={i + 1}>Version {i + 1}</option>)}</select></label>{['pdf', 'xlsx', 'csv'].map(format => <button key={format} className={button} disabled={busy} onClick={() => download(format)}>Download {format.toUpperCase()}</button>)}</div> : <p className="rounded-xl border border-gray-200 p-4 text-gray-600 dark:border-gray-700 dark:text-gray-300">No saved report yet. Use Batch actions → Save report & archive batch when this recommendation cycle is ready to close. Older archives may not have a saved report.</p>}
      <p className="text-gray-500 dark:text-gray-400">Saved reports preserve assessment scores, ranked matches, coordinator decisions and the openings recorded at that time.</p>
      {preview.batch.status === 'archived' && (data.program_id
        ? <AvailabilityReview programId={data.program_id} />
        : <Link className={button} to={role === 'admin' ? '/admin/companies' : '/instructor/companies/manage'}>Review partner availability</Link>)}
    </> : <>
      <p className="text-gray-600 dark:text-gray-300">Review <strong>{preview.batch.name}</strong> before archiving this recommendation batch. Its student records and approved decisions will stay in history.</p>
      <dl className="grid grid-cols-3 divide-x divide-gray-200 rounded-xl bg-gray-50 py-2 dark:divide-gray-700 dark:bg-gray-800">{[['Students', preview.students.length], ['Assessments', preview.assessment_definitions.length], ['Approved decisions', preview.approved_decisions]].map(([label, value]) => <div className="min-w-0 px-2 sm:px-3" key={label}><dt className="wrap-anywhere text-xs text-gray-600 dark:text-gray-300">{label}</dt><dd className="mt-0.5 text-lg font-semibold tabular-nums">{value}</dd></div>)}</dl>
      <div className="space-y-2"><p>{preview.unfinished_attempts} unfinished assessment attempts · {preview.pending_retakes} unresolved retakes</p>{blocked && <p role="alert" className="text-amber-800 dark:text-amber-300">Resolve these assessment items before archiving. Students who have not started or have no approved decision may remain on the final report.</p>}<div className="flex flex-wrap gap-2"><Link className={button} to={`/${role}/assessments`}>Review assessments</Link><Link className={button} to={`/${role}/retake-requests`}>Review retakes</Link><Link className={button} to={`/${role}/placements`}>Review decisions</Link></div></div>
      <div className="rounded-xl bg-gray-50 p-3 dark:bg-gray-800"><p className="font-semibold">What happens next</p><p className="mt-1 text-gray-600 dark:text-gray-300">SkillBridge saves a dated report, makes the batch read-only, and releases its current slots. Previous decisions stay in history, and partners remain available to other batches.</p></div>
      {canArchive ? <><label className="block text-xs font-medium">Archive note (optional)<textarea value={note} onChange={e => setNote(e.target.value)} maxLength={500} rows={2} className="mt-1.5 block w-full rounded-xl border border-gray-300 bg-transparent p-2.5 text-sm dark:border-gray-700" /></label>
        <label className="flex items-start gap-2 text-xs"><input type="checkbox" checked={reviewed} onChange={e => setReviewed(e.target.checked)} className="mt-0.5 accent-green-700" />I have reviewed this batch’s records and allocation changes.</label></> : <p>This batch is archived. Open Saved reports to download its recorded versions.</p>}
    </>)}
  </div>
  const footer = canArchive && <div className="flex flex-wrap items-center justify-end gap-2">
    <button type="button" className={button} onClick={close} disabled={busy}>Cancel</button>
    <button type="button" className="min-h-11 rounded-xl bg-green-700 px-4 py-2 text-xs font-semibold text-white hover:bg-green-800 focus-visible:outline-2 focus-visible:outline-green-600 disabled:opacity-50" disabled={busy || blocked || !reviewed} onClick={() => setConfirming(true)}>Save report &amp; archive batch</button>
  </div>
  return <>
    {mode === 'launcher' && <div className="flex flex-wrap gap-2"><button className={button} onClick={() => { setScreen('review'); setReviewed(false) }}>Review & archive batch</button><button className={button} onClick={() => setScreen('reports')}>Saved reports</button></div>}
    {current && (mode === 'reports' ? <section className="rounded-2xl border border-gray-200 bg-white dark:border-gray-800 dark:bg-gray-900">{content}</section> : <DialogShell title={current === 'reports' ? 'Saved batch reports' : 'Review & archive batch'} description="Save recommendation records and archive the selected batch." onClose={close} closeDisabled={busy} size="batch-review" fixedHeader footer={footer}>{content}</DialogShell>)}
    {confirming && preview && <ConfirmModal tone="confirm" title="Save report and archive?" message={`Save a report for ${preview.batch.name} and make the batch read-only? Its current allocations will release their slots. Student records and coordinator decisions stay preserved.`} confirmLabel="Save report & archive" onCancel={() => { if (!busy) setConfirming(false) }} onConfirm={archive} />}
  </>
}
