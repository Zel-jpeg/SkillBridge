import { useEffect, useRef, useState } from 'react'
import api from '../api/axios'
import { availabilityRow } from '../api/responseContract'
import { requestErrorMessage } from '../api/requestErrors'
import { applyDataChange } from '../hooks/useApi'
import { changeLabel, issue, receipt, reviewItem } from '../utils/partnerAvailability'
import DialogShell from './DialogShell'
import Pagination from './Pagination'
import ConfirmModal from './admin/ConfirmModal'
import { organizationButton as button, organizationPrimary as primary, organizationField as field } from './admin/organizationUi'

const filters = { all: 'All', review: 'Needs review', active: 'Active', unavailable: 'Unavailable', archived: 'Archived' }
const card = 'space-y-3 rounded-xl border border-gray-200 p-4 dark:border-gray-700'
const secondary = 'text-gray-600 dark:text-gray-300'
const warning = 'text-amber-800 dark:text-amber-300'
const danger = 'text-rose-700 dark:text-rose-300'

export default function AvailabilityReview({ programId }) {
  const [open, setOpen] = useState(false)
  return <>
    <button type="button" className={button} aria-haspopup="dialog" onClick={() => setOpen(true)}>Review availability</button>
    {open && <ReviewDialog key={programId} programId={programId} close={() => setOpen(false)} />}
  </>
}

function Figures({ row }) {
  const metrics = { 'Previous total': row.slots, Approved: row.approved, Suggested: row.suggested,
    'After approvals': row.remaining, 'Free to suggest': row.available }
  return <>
    <p className={secondary}>{row.programs.join('  /  ') || 'No eligible programs'}</p>
    <dl className="grid grid-cols-3 gap-x-2 gap-y-2 rounded-lg bg-gray-50 px-3 py-2 tabular-nums sm:grid-cols-5 dark:bg-gray-800">
      {Object.entries(metrics).map(([key, count]) => <div key={key}>
        <dt className={secondary}>{key}</dt><dd className="text-base font-semibold">{count}</dd>
      </div>)}
    </dl>
  </>
}

function Opening({ row, draft, stage, remove }) {
  const previous = draft?.row ?? row
  const changed = draft && previous.revision !== row.revision
  const status = row.partner_archived ? 'Partner archived' : row.archived ? 'Archived' :
    row.needs_review ? 'Needs review' : 'Confirmed'
  const problem = draft && issue(draft)
  return <section className={card}>
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h4 className="text-sm font-semibold">{row.title}</h4>
      <span className={row.needs_review ? warning : secondary}>{status}
        {row.confirmed_at && !row.needs_review && !row.archived && !row.partner_archived &&
          ' · ' + new Date(row.confirmed_at).toLocaleDateString()}</span>
    </div>
    <Figures row={row} />
    {row.partner_archived && <p>Restore this partner in the catalog first.</p>}
    {changed && <p className={warning}>This opening changed. Check your selection before confirming.</p>}
    <div className="flex flex-wrap items-center gap-2">
      {row.can_edit && <>
        <label className="flex items-center gap-2 font-medium">Total slots
          <input aria-label={'Total slots for ' + row.title} inputMode="numeric" maxLength={10}
            aria-invalid={!!problem} className={field + ' mt-0! min-h-10 max-w-28 tabular-nums'}
            value={draft?.action === 'update' ? draft.value : row.slots}
            onChange={e => stage(previous, 'update', e.target.value)} />
        </label>
        <button type="button" className={button} aria-pressed={draft?.action === 'keep'} onClick={() => stage(row, 'keep')}>Keep total</button>
      </>}
      {row.can_archive && (row.archived || !row.approved) &&
        <button type="button" className={button} onClick={() => stage(row, row.archived ? 'restore' : 'archive')}>
          {row.archived ? 'Restore opening' : 'Archive opening'}
        </button>}
      {draft && <button type="button" className={button} onClick={remove}>Undo</button>}
    </div>
    {draft && <p role="status" className={problem ? danger : 'font-semibold text-green-800 dark:text-green-300'}>
      {problem || 'Selected · ' + changeLabel(draft)}</p>}
  </section>
}

function Preview({ draft, conflict, remove, accept }) {
  const { row, action, value } = draft
  const fresh = conflict?.current
  const problem = issue(draft)
  return <section className={card}>
    <h3 className="text-sm font-semibold">{row.partner} · {row.title}</h3>
    <p className="font-semibold">{problem || changeLabel(draft)}</p>
    <Figures row={row} />
    {action === 'archive' && <p className={warning}>This hides the opening for all affected programs and releases {row.suggested} suggestions.</p>}
    {action === 'update' && Number(value) < row.approved + row.suggested &&
      <p className={warning}>Some existing suggestions will exceed capacity. Recheck them before approving placements.</p>}
    {conflict && <div className="space-y-2 rounded-lg bg-amber-50 p-3 dark:bg-amber-950">
      <p className={warning}>{conflict.error}</p>
      {fresh && <>
        <h4 className="font-semibold">Latest figures · {fresh.partner} · {fresh.title}</h4>
        <Figures row={fresh} />
        {issue({ ...draft, row: fresh }) ? <p>{issue({ ...draft, row: fresh })} Remove this selection to start again.</p>
          : <button type="button" className={button} onClick={() => accept(fresh)}>Use latest figures and recheck</button>}
      </>}
    </div>}
    <button type="button" className={button} onClick={remove}>Remove from review</button>
  </section>
}

function ReviewDialog({ programId, close }) {
  const url = '/api/management/programs/' + programId + '/availability/'
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState('all')
  const [page, setPage] = useState(1)
  const [attempt, setAttempt] = useState(0)
  const [result, setResult] = useState(null)
  const [drafts, setDrafts] = useState({})
  const [conflicts, setConflicts] = useState({})
  const [preview, setPreview] = useState(false)
  const [discard, setDiscard] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const panel = useRef(null)
  const key = JSON.stringify([url, search, status, page, attempt])
  const { data, failure } = result?.key === key ? result : {}
  const selected = Object.values(drafts)
  const hasIssues = selected.some(item => issue(item) || conflicts[item.row.id])

  useEffect(() => {
    const controller = new AbortController()
    const timer = setTimeout(async () => {
      try {
        const response = await api.get(url, { params: { search, status, page }, signal: controller.signal })
        if (!controller.signal.aborted) setResult({ key, data: response.data })
      } catch (e) {
        if (!controller.signal.aborted) setResult({ key, failure: requestErrorMessage(e) })
      }
    }, search ? 220 : 0)
    return () => { clearTimeout(timer); controller.abort() }
  }, [url, search, status, page, key])

  function top() {
    if (panel.current) {
      panel.current.scrollTop = 0
      panel.current.focus()
    }
  }

  function stage(row, action, value) {
    setNotice('')
    setError('')
    setDrafts({ ...drafts, [row.id]: { row, action, value } })
    if (conflicts[row.id]) setConflicts({ ...conflicts, [row.id]: null })
  }

  function remove(id) {
    const next = { ...drafts }
    delete next[id]
    setDrafts(next)
    setConflicts({ ...conflicts, [id]: null })
    if (!Object.keys(next).length) {
      setPreview(false)
      setError('')
    }
  }

  async function confirm() {
    if (busy || hasIssues || !selected.length || selected.length > 100) return
    setBusy(true)
    setError('')
    try {
      const items = selected.map(reviewItem)
      const response = await api.post(url, { items })
      if (response.data.saved !== items.length) throw new Error()
      setDrafts({})
      setConflicts({})
      setPreview(false)
      setNotice(receipt(items))
      setAttempt(attempt + 1)
      applyDataChange({ topics: ['catalog'] })
    } catch (e) {
      const rows = e.response?.data?.conflicts
      if (Array.isArray(rows)) {
        const flagged = {}
        for (const row of rows) {
          if (row && drafts[row.id] && typeof row.error === 'string') {
            flagged[row.id] = { error: row.error, current: availabilityRow(row.current) && row.id === row.current.id ? row.current : null }
          }
        }
        setConflicts(flagged)
        setAttempt(attempt + 1)
      }
      setError(requestErrorMessage(e, { mutation: true }))
    } finally {
      setBusy(false)
      top()
    }
  }

  function dismiss() {
    if (busy) return
    if (selected.length) setDiscard(true)
    else close()
  }

  return <DialogShell size="catalog" title={preview ? 'Confirm availability' : 'Review availability'}
    eyebrow={result?.data?.program} description="Review shared position totals for all active batches."
    onClose={dismiss} closeDisabled={busy} closeLabel="Close availability review"
    footer={<div className="flex flex-wrap items-center justify-end gap-2 text-xs">
      <button type="button" className={button} disabled={busy} onClick={() => {
        if (preview) { setPreview(false); top() } else dismiss()
      }}>{preview ? 'Back to openings' : 'Close'}</button>
      {preview ? <button type="button" className={primary} disabled={busy || hasIssues} onClick={confirm}>
        {busy ? 'Saving…' : 'Confirm changes (' + selected.length + ')'}</button>
        : <button type="button" className={primary} disabled={!selected.length || selected.length > 100}
          onClick={() => { setPreview(true); top() }}>Review selected ({selected.length})</button>}
    </div>}>
    <div ref={panel} tabIndex={-1} className="min-h-0 space-y-4 overflow-y-auto overscroll-contain p-4 text-xs leading-5 wrap-anywhere text-gray-900 outline-none sm:p-6 dark:text-gray-100">
      {error && <p role="alert" className={danger}>{error}</p>}
      {notice && <p role="status" className="font-medium text-green-800 dark:text-green-300">{notice}</p>}
      {selected.length > 100 && <p role="alert" className={danger}>Review up to 100 openings at a time. Undo extra selections.</p>}
      {preview ? <fieldset disabled={busy} className="min-w-0 space-y-3">
        <p>These changes apply across the programs shown and all active batches. Other openings and saved reports stay unchanged.</p>
        {selected.map(draft => <Preview key={draft.row.id} draft={draft} conflict={conflicts[draft.row.id]}
          remove={() => remove(draft.row.id)} accept={row => stage(row, draft.action, draft.value)} />)}
      </fieldset> : <>
        <p className={secondary}>Totals are shared across active batches. Check new openings and review totals after a change or batch closeout.</p>
        <input className={field + ' min-h-11'} type="search" aria-label="Search partner or position" placeholder="Search partner or position"
          maxLength={255} value={search} onChange={e => { setPage(1); setNotice(''); setSearch(e.target.value) }} />
        <div role="group" aria-label="Opening status" className="flex flex-wrap gap-1.5">
          {Object.entries(filters).map(([id, label]) => <button type="button" key={id} aria-pressed={status === id}
            className={(status === id ? primary : button) + ' rounded-full!'} onClick={() => { setPage(1); setNotice(''); setStatus(id) }}>{label}</button>)}
        </div>
        {failure ? <div role="alert">{failure} <button className={button} onClick={() => setAttempt(attempt + 1)}>Retry</button></div>
          : !data ? <p role="status">Loading openings…</p> : <>
            <p role="status" className={secondary}>{data.count ? data.count + (data.count === 1 ? ' opening' : ' openings') : 'No openings match this search and status.'}</p>
            {data.results.map((row, i) => <div key={row.id} className="space-y-2">
              {data.results[i - 1]?.partner_id !== row.partner_id && <h3 className="text-base font-semibold">{row.partner}</h3>}
              <Opening row={row} draft={drafts[row.id]} stage={stage} remove={() => remove(row.id)} />
            </div>)}
            <Pagination total={data.count} page={data.page} pageSize={data.page_size} compact onPage={n => { setPage(n); top() }} />
          </>}
      </>}
    </div>
    {discard && <ConfirmModal title="Discard selections?" message="Your unconfirmed availability changes will be lost."
      confirmLabel="Discard selections" onCancel={() => setDiscard(false)} onConfirm={close} />}
  </DialogShell>
}
