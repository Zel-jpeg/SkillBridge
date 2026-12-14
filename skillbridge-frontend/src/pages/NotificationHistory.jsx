import { useRef, useState } from 'react'
import { updateNotice, useInbox } from '../api/notificationInbox'
import { invalidateCache } from '../hooks/useApi'
import { manilaTime, relativeTime } from '../utils/activityTime'
import { useToast } from '../context/ToastContext'
import Pagination from '../components/Pagination'
import NoticeDetailsDialog from '../components/NoticeDetailsDialog'
import { BellIcon, ChevronRightIcon } from '../components/Icons'

const button = 'min-h-11 rounded-lg border border-gray-200 px-3 py-2 text-sm font-medium focus-visible:outline-2 focus-visible:outline-green-600 disabled:opacity-50 dark:border-gray-700'

export default function NotificationHistory() {
  const [view, setView] = useState('all')
  const [page, setPage] = useState(1)
  const [busy, setBusy] = useState(false)
  const [selectedNotice, setSelectedNotice] = useState(null)
  const heading = useRef(null)
  const opener = useRef(null)
  const { showToast } = useToast()
  const url = `/api/notifications/?view=${view}&page=${page}`
  const { data, error, loading } = useInbox(url)

  async function update(action, options) {
    if (busy) return
    try {
      setBusy(true)
      return await updateNotice(action, options)
    } catch {
      showToast('Notification status could not update. Please try again.', 'error')
    } finally {
      setBusy(false)
    }
  }

  function openNotice(item, event) {
    opener.current = view === 'unread' ? heading.current : event.currentTarget
    setSelectedNotice(item)
    update('open', { id: item.id }).then(updated => {
      if (updated) setSelectedNotice(current => current === item ? { ...item, ...updated } : current)
    })
  }

  return <section className="mx-auto max-w-3xl px-4 py-6 sm:px-6" aria-label="Notification history">
    <h1 ref={heading} tabIndex={-1} className="text-2xl font-bold tracking-tight">Notifications</h1>
    <div className="my-4 flex flex-wrap items-center gap-2" role="group" aria-label="Notification view">
      {['all', 'unread'].map(value => <button key={value} type="button" aria-pressed={value === view}
        className={`${button} capitalize aria-pressed:border-green-600 aria-pressed:bg-green-50 dark:aria-pressed:bg-green-950`}
        onClick={() => { setView(value); setPage(1) }}>{value}</button>)}
      <button type="button" className={`${button} ml-auto`} disabled={busy || !data?.unread || !data.through}
        onClick={() => update('read-all', { through: data.through })}>Mark all as read</button>
    </div>
    {loading && !data && <p role="status">Loading notifications…</p>}
    {error && <p role="alert">Notifications could not refresh. <button type="button" className="underline" onClick={() => invalidateCache(url)}>Retry</button></p>}
    {data && <>
      <p role="status" className="mb-2 text-sm text-gray-600 dark:text-gray-300">{data.unread} unread</p>
      {data.results?.length ? <ul className="space-y-2">
        {data.results.map(item => <li key={item.id} className="flex flex-wrap items-start gap-2 rounded-xl border border-gray-200 bg-white p-2 dark:border-gray-800 dark:bg-gray-900">
          <button type="button" disabled={busy} aria-label={item.title} aria-haspopup="dialog" onClick={event => openNotice(item, event)} className="flex min-w-0 grow basis-48 items-start gap-3 rounded-lg p-2.5 text-left hover:bg-green-50 focus-visible:outline-2 focus-visible:outline-green-600 dark:hover:bg-green-950">
            <span aria-hidden="true" className="grid size-8 shrink-0 place-items-center rounded-lg bg-green-50 text-green-800 dark:bg-green-950 dark:text-green-200"><BellIcon size={16} /></span>
            <span className="min-w-0 grow wrap-anywhere"><span className={`block text-sm ${item.read_at ? 'font-medium' : 'font-bold'}`}>{item.title}</span>
            {item.message && <span className="mt-1 line-clamp-2 text-sm text-gray-700 dark:text-gray-300">{item.message}</span>}
            <span className="mt-2 block text-xs text-gray-600 dark:text-gray-300">
              <time dateTime={item.notified_at} title={manilaTime(item.notified_at)}>{relativeTime(item.notified_at)}</time>
              {item.read_at ? ' · Read' : ' · Unread'}
            </span>
            </span><span aria-hidden="true" className="mt-1 shrink-0 text-gray-500"><ChevronRightIcon /></span>
          </button>
          <button type="button" className={`${button} ml-auto`} disabled={busy}
            onClick={() => update(item.read_at ? 'unread' : 'read', { id: item.id })}>
            {item.read_at ? 'Mark unread' : 'Mark read'}
          </button>
        </li>)}
      </ul> : <p className="text-sm text-gray-600 dark:text-gray-300">{view === 'unread' ? 'No unread notifications.' : 'No notifications yet.'}</p>}
      <div className="mt-3"><Pagination total={data.count} page={data.page} pageSize={data.page_size} onPage={setPage} compact /></div>
    </>}
    {selectedNotice && <NoticeDetailsDialog notice={selectedNotice} restoreFocusRef={opener} onClose={() => setSelectedNotice(null)} />}
  </section>
}
