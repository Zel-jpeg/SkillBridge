import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import api from '../api/axios'
import { requestErrorMessage } from '../api/requestErrors'
import { applyDataChange, invalidateCache, useApi } from '../hooks/useApi'
import { manilaTime } from '../utils/activityTime'
import Pagination from '../components/Pagination'
import NoticeDetailsDialog from '../components/NoticeDetailsDialog'
import { ChevronRightIcon } from '../components/Icons'

const roleNames = { student: 'Students', instructor: 'Instructors', admin: 'Administrators' }
const field = 'min-h-10 w-full rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm focus-visible:outline-2 focus-visible:outline-green-600 dark:border-gray-700 dark:bg-gray-900'
const secondary = 'rounded-lg border border-gray-300 px-3 py-2 text-sm font-medium focus-visible:outline-2 focus-visible:outline-green-600 dark:border-gray-700 disabled:opacity-50'
const primary = 'rounded-lg bg-green-700 px-3 py-2 text-sm font-semibold text-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-green-700 disabled:opacity-50'
const emptyDraft = { title: '', message: '', important: false, audience: 'batch', audience_role: 'student', program_id: '', batch_ids: [], expiry: '' }

function readExpiry(value) {
  if (!value) return ''
  const manila = new Date(Date.parse(value) + 8 * 60 * 60 * 1000)
  return manila.toISOString().slice(0, 16)
}

function AnnouncementCard({ item, onOpen, editing }) {
  return <article className="flex flex-wrap items-start gap-2 rounded-xl border border-gray-200 bg-white p-2 dark:border-gray-800 dark:bg-gray-900">
    <button type="button" aria-label={item.title} aria-haspopup="dialog" onClick={() => onOpen(item)} className="flex min-w-0 grow basis-64 items-start gap-3 rounded-lg p-3 text-left hover:bg-green-50 focus-visible:outline-2 focus-visible:outline-green-600 dark:hover:bg-green-950">
      <span className="min-w-0 grow space-y-1 wrap-anywhere">
        {item.important && <span className="block text-xs font-semibold text-green-800 dark:text-green-300">Important</span>}
        <span className="block text-base font-semibold">{item.title}</span>
        <span className="block text-xs text-gray-600 dark:text-gray-300">{item.publisher} · {manilaTime(item.published_at)}</span>
        <span className="line-clamp-2 whitespace-pre-wrap text-sm text-gray-700 dark:text-gray-300">{item.message}</span>
        {item.withdrawn_at && <span className="block text-xs text-gray-600 dark:text-gray-300">Withdrawn</span>}
      </span><span aria-hidden="true" className="mt-1.5 shrink-0 text-gray-500"><ChevronRightIcon /></span>
    </button>
    {editing && !item.withdrawn_at && <button className={`${secondary} m-2`} type="button" onClick={() => editing(item)}>Edit or withdraw</button>}
  </article>
}

function AnnouncementEditor({ role, editing, onClose }) {
  const [draft, setDraft] = useState(() => editing ? { ...emptyDraft, ...editing, expiry: readExpiry(editing.expires_at) }
    : { ...emptyDraft, audience: role === 'admin' ? 'everyone' : 'batch' })
  const [preview, setPreview] = useState(null)
  const [withdrawing, setWithdrawing] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const { data: options } = useApi('/api/announcements/?view=options', { skip: Boolean(editing) })

  function set(key, value) {
    setDraft(current => ({ ...current, [key]: value }))
    setPreview(null)
  }

  async function submit(stage) {
    if (busy) return
    setBusy(true)
    setError('')
    const values = { ...draft, expires_at: draft.expiry ? `${draft.expiry}:00+08:00` : null,
      program_id: Number(draft.program_id), preview: stage === 'preview', confirm: stage === 'publish' }
    try {
      if (editing) {
        await api.patch(`/api/announcements/${editing.id}/`, stage === 'withdraw' ? { withdraw: true } : values)
      } else {
        const { data } = await api.post('/api/announcements/', values)
        if (stage === 'preview') {
          setPreview(data)
          return
        }
      }
      applyDataChange({ topics: ['announcements', 'notifications', 'activity'] })
      onClose()
    } catch (failure) {
      setError(requestErrorMessage(failure, { mutation: true }))
    } finally {
      setBusy(false)
    }
  }

  return <form className="space-y-3 rounded-xl border border-gray-200 bg-white p-4 dark:border-gray-800 dark:bg-gray-900" onSubmit={event => {
    event.preventDefault()
    submit(editing ? 'edit' : 'preview')
  }}>
    <h2 className="font-semibold">{editing ? 'Edit announcement' : 'New announcement'}</h2>
    <fieldset disabled={busy} className="min-w-0 space-y-3">
      <label className="block text-sm">Title<input className={field} required maxLength={120} value={draft.title} onChange={event => set('title', event.target.value)} /></label>
      <label className="block text-sm">Message<textarea className={field} required maxLength={4000} rows={5} value={draft.message} onChange={event => set('message', event.target.value)} /></label>
      {!editing && role === 'admin' && <label className="block text-sm">Audience<select className={field} value={draft.audience} onChange={event => set('audience', event.target.value)}>
        {['Everyone', 'Role', 'Program', 'Batch'].map(item => <option key={item} value={item.toLowerCase()}>{item}</option>)}
      </select></label>}
      {!editing && draft.audience === 'role' && <label className="block text-sm">Recipient role<select className={field} value={draft.audience_role} onChange={event => set('audience_role', event.target.value)}>
        {Object.entries(roleNames).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </select></label>}
      {!editing && draft.audience === 'program' && <label className="block text-sm">Program<select className={field} required value={draft.program_id} onChange={event => set('program_id', event.target.value)}>
        <option value="">Choose a program</option>
        {options?.programs?.map(item => <option key={item.id} value={item.id}>{item.code} · {item.name}</option>)}
      </select></label>}
      {!editing && draft.audience === 'batch' && <fieldset className="space-y-2 text-sm">
        <legend>Active batches</legend>
        {options?.batches?.length ? options.batches.map(item => <label key={item.id} className="flex items-center gap-2">
          <input type="checkbox" checked={draft.batch_ids.includes(item.id)} onChange={event => set('batch_ids',
            event.target.checked ? [...draft.batch_ids, item.id] : draft.batch_ids.filter(id => id !== item.id))} />{item.name}
        </label>) : <p>{options ? 'There are no active batches in your scope.' : 'Loading available batches…'}</p>}
      </fieldset>}
      <label className="block text-sm">Expiry (optional, Manila time)<input className={field} type="datetime-local" value={draft.expiry} onChange={event => set('expiry', event.target.value)} /></label>
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={draft.important} onChange={event => set('important', event.target.checked)} />Show as important on dashboards</label>
    </fieldset>
    {preview && <p role="status" className="rounded-lg bg-green-50 p-3 text-sm text-green-900 dark:bg-green-950 dark:text-green-100">
      {preview.audience} · {preview.recipient_count} {preview.recipient_count === 1 ? 'recipient' : 'recipients'} at publication
    </p>}
    {error && <p role="alert" className="text-sm text-red-700 dark:text-red-300">{error}</p>}
    {withdrawing && <p role="status" className="text-sm">Withdraw this announcement from active views?</p>}
    <div className="flex flex-wrap gap-2">
      {!withdrawing && <button className={primary} type="submit" disabled={busy}>{editing ? 'Save changes' : 'Preview audience'}</button>}
      {preview && <button className={primary} type="button" onClick={() => submit('publish')} disabled={busy}>Publish announcement</button>}
      {editing && <button className={secondary} type="button" disabled={busy}
        onClick={() => withdrawing ? submit('withdraw') : setWithdrawing(true)}>{withdrawing ? 'Confirm withdrawal' : 'Withdraw'}</button>}
      <button className={secondary} type="button" disabled={busy} onClick={onClose}>Cancel</button>
    </div>
  </form>
}

export default function Announcements({ role }) {
  const [search, setSearch] = useSearchParams()
  const [manage, setManage] = useState(false)
  const [page, setPage] = useState(1)
  const [editor, setEditor] = useState(null)
  const [opened, setOpened] = useState(null)
  const staff = ['admin', 'instructor'].includes(role)
  const selected = search.get('notice')
  const selectedId = !manage && /^[1-9]\d{0,17}$/.test(selected ?? '') ? selected : null
  const url = `/api/announcements/?view=${manage ? 'manage' : 'all'}&page=${page}`
  const { data, error, loading } = useApi(url)
  const rows = data?.results ?? []

  function closeDetails() {
    setOpened(null)
    if (selectedId) setSearch(params => { const updated = new URLSearchParams(params); updated.delete('notice'); return updated }, { replace: true })
  }

  return <section aria-labelledby="announcements-title" className="mx-auto max-w-3xl space-y-4 px-4 py-6 sm:px-6">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h1 id="announcements-title" className="text-2xl font-bold tracking-tight">Announcements</h1>
      {staff && <button type="button" className={primary} onClick={() => setEditor('new')}>New announcement</button>}
    </div>
    {staff && <button type="button" aria-pressed={manage} className={secondary} onClick={() => { setManage(value => !value); setPage(1) }}>
      {manage ? 'Show my announcements feed' : 'Manage published announcements'}
    </button>}
    {editor && <AnnouncementEditor key={editor.id ?? editor} role={role} editing={editor === 'new' ? null : editor} onClose={() => setEditor(null)} />}
    {loading && !data && <p role="status">Loading announcements…</p>}
    {error && <p role="alert">Announcements could not refresh. <button type="button" className="underline" onClick={() => invalidateCache(url)}>Retry</button></p>}
    {rows.map(row => <AnnouncementCard key={row.id} item={row} onOpen={setOpened} editing={manage ? setEditor : null} />)}
    {data && rows.length === 0 && <p className="text-sm text-gray-600 dark:text-gray-300">There are no announcements to show.</p>}
    {data && <Pagination total={data.count} page={data.page} pageSize={data.page_size} onPage={setPage} compact />}
    {(opened || selectedId) && <NoticeDetailsDialog key={opened?.id ?? selectedId} announcement={opened && rows.find(row => row.id === opened.id)} announcementId={opened?.id ?? selectedId} onClose={closeDetails} />}
  </section>
}

// Co-located with the announcement view so all role dashboards use the same expiry and links.
export function ImportantAnnouncement() {
  const { data } = useApi('/api/announcements/?view=important')
  const item = data?.results?.[0]
  const [expiredId, setExpiredId] = useState(null)
  const [openedId, setOpenedId] = useState(null)
  useEffect(() => {
    if (!item?.expires_at) return
    let timer
    function checkExpiry() {
      const remaining = Date.parse(item.expires_at) - Date.now()
      if (remaining <= 0) setExpiredId(item.id)
      else timer = window.setTimeout(checkExpiry, Math.min(remaining, 2_147_483_647))
    }
    timer = window.setTimeout(checkExpiry, 0)
    return () => window.clearTimeout(timer)
  }, [item])
  if (!item || item.id === expiredId) return null
  return <aside className="rounded-xl border border-green-200 bg-green-50 text-green-950 dark:border-green-800 dark:bg-green-950 dark:text-green-50" aria-label="Important announcement">
    <button type="button" aria-haspopup="dialog" aria-label={item.title} onClick={() => setOpenedId(item.id)} className="flex w-full items-start justify-between gap-3 rounded-xl p-4 text-left hover:bg-green-100 focus-visible:outline-2 focus-visible:outline-green-600 dark:hover:bg-green-900">
      <span className="min-w-0 wrap-anywhere"><span className="block font-semibold">{item.title}</span><span className="mt-1 line-clamp-2 text-sm">{item.message}</span></span>
      <span aria-hidden="true" className="mt-1 shrink-0"><ChevronRightIcon /></span>
    </button>
    {openedId === item.id && <NoticeDetailsDialog announcement={item} onClose={() => setOpenedId(null)} />}
  </aside>
}
