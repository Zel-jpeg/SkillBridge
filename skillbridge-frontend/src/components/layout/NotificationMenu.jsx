import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { invalidateCache, useApi } from '../../hooks/useApi'
import { NOTIFICATION_BELL_URL, updateNotice, useInbox } from '../../api/notificationInbox'
import { manilaTime, relativeTime } from '../../utils/activityTime'
import { ANALYTICS_OVERVIEW_URL } from '../../utils/analytics'
import { ADMIN_DASHBOARD_URL } from '../../utils/adminDashboard'
import { managementNotifications } from '../../utils/notifications'
import { NOTIFICATION_LABELS, notificationSeverity } from '../../utils/notificationReadState'
import { notificationWasRead, useNotificationReads } from '../../hooks/useNotificationReads'
import { BellIcon, BriefcaseIcon, CheckCircleIcon, ChevronRightIcon, ClockIcon, UserIcon, WarnIcon, XIcon } from '../Icons'
import NoticeDetailsDialog from '../NoticeDetailsDialog'
import './notificationMenu.css'
import { useToast } from '../../context/ToastContext'
import { emailProgressText } from '../../utils/emailProgress'
import { dismissedEmailGroups, emailProgressDismissalKey, emailProgressStateKey, rememberDismissedEmailGroup } from '../../utils/emailProgressDismissal'

const icons = { assessment: WarnIcon, placement: BriefcaseIcon, approval: UserIcon, deadline: ClockIcon, retake: CheckCircleIcon, results: CheckCircleIcon, email: ClockIcon, email_complete: CheckCircleIcon }

export default function NotificationMenu({ role, ...props }) {
  const location = useLocation()
  const params = new URLSearchParams(location.search)
  // The default admin dashboard already contains this same school-wide reminder
  // projection. Filtered dashboards still need school-wide header reminders.
  const defaultDashboard = role === 'admin' && location.pathname === '/admin/dashboard'
    && !params.get('institute') && !params.get('program') && (!params.get('batch_status') || params.get('batch_status') === 'active')
  const url = defaultDashboard ? ADMIN_DASHBOARD_URL : ANALYTICS_OVERVIEW_URL
  const { data, loading, error } = useApi(url)
  const { showToast } = useToast()
  const seen = useRef(new Map())
  const announced = useRef(new Set())
  const entries = useMemo(() => managementNotifications(data, role), [data, role])
  useEffect(() => {
    let storage
    try { storage = window.localStorage } catch { /* The in-memory guard still applies. */ }
    const announcementKey = emailProgressDismissalKey(storage, 'announced')
    const announcedBefore = new Set(dismissedEmailGroups(storage, announcementKey))
    const dismissals = new Set(dismissedEmailGroups(storage, emailProgressDismissalKey(storage)))
    const emailEntries = new Map(entries.filter(entry => entry.kind === 'email_complete').map(entry => [entry.id, entry]))
    for (const group of data?.email_progress ?? []) {
      const prior = seen.current.get(group.id)
      const key = emailProgressStateKey(group)
      const entry = emailEntries.get(`email-group:${group.id}`)
      if (prior && prior !== group.state && entry && !announced.current.has(key) && !announcedBefore.has(key)
        && !dismissals.has(key) && !(group.state === 'delivered' && dismissals.has(group.id)) && !notificationWasRead(entry)) {
        announced.current.add(key)
        rememberDismissedEmailGroup(storage, announcementKey, key)
        showToast(`${group.batch_name}: ${emailProgressText(group).detail}`)
      }
      seen.current.set(group.id, group.state)
    }
  }, [data, entries, showToast])
  return <NotificationDropdown {...props} entries={entries} ready={Boolean(data)} loading={loading} error={error} onRetry={() => invalidateCache(url)} />
}

function NotificationReadButton({ read, title, onClick, busy = false }) {
  const label = read ? 'Mark as unread' : 'Mark as read'
  return <button type="button" className="sb-notification-read-action"
    aria-label={`${label} – ${title}`} aria-disabled={busy} onClick={busy ? undefined : onClick}>
    {label}
  </button>
}

export function NotificationDropdown({ entries, ready, loading, error, onRetry, open, onToggle, onClose,
  subtitle = 'Active batches · Current reminders',
  emptyDescription = 'No current reminders in your active batch scope.',
  footerText = 'Student counts can overlap. Read reminders stay here until the underlying issue is resolved.' }) {
  const root = useRef(null)
  const trigger = useRef(null)
  const id = useId()
  const { isRead, unread, markRead, markUnread } = useNotificationReads(entries)
  const { data: inbox, error: inboxError, loading: inboxLoading } = useInbox()
  const { showToast } = useToast()
  const [savingReadState, setSavingReadState] = useState(false)
  const [selectedNotice, setSelectedNotice] = useState(null)
  const role = localStorage.getItem('sb-role')
  const stored = inbox?.results ?? []
  const unreadTotal = inbox?.unread
  const summary = unreadTotal == null ? 'count unavailable' : `${unreadTotal} unread`
  const reminderSummary = `${unread.length} unread reminder${unread.length === 1 ? '' : 's'}`
  async function saveReadState(action, options) {
    if (savingReadState) return
    setSavingReadState(true)
    try { return await updateNotice(action, options) }
    catch { showToast('Notification status could not update. Please try again.', 'error') }
    finally { setSavingReadState(false) }
  }
  useEffect(() => {
    if (!open) return
    function outside(event) { if (!root.current?.contains(event.target)) onClose() }
    function key(event) {
      if (event.key === 'Escape') { event.preventDefault(); onClose(); trigger.current?.focus() }
    }
    document.addEventListener('pointerdown', outside)
    document.addEventListener('keydown', key)
    return () => {
      document.removeEventListener('pointerdown', outside)
      document.removeEventListener('keydown', key)
    }
  }, [open, onClose])

  function closeAndFocus() { onClose(); trigger.current?.focus() }
  function openStored(item) {
    setSelectedNotice(item)
    onClose()
    saveReadState('open', { id: item.id }).then(updated => {
      if (updated) setSelectedNotice(current => current === item ? { ...item, ...updated } : current)
    })
  }
  return <div className="sb-notifications" ref={root} onBlur={event => { if (!event.currentTarget.contains(event.relatedTarget)) onClose() }}>
    <button type="button" ref={trigger} className="sb-notification-trigger" onClick={onToggle}
      aria-label={`Open notifications, ${summary}${entries.length ? `, ${reminderSummary} in this browser` : ''}`} aria-expanded={open} aria-controls={id}>
      <span aria-hidden="true"><BellIcon size={21} /></span>
      {unreadTotal > 0 && <span className="sb-notification-badge sb-notification-badge--danger" aria-hidden="true">{unreadTotal > 99 ? '99+' : unreadTotal}</span>}
    </button>
    {open && <section id={id} className="sb-notification-panel" aria-labelledby={`${id}-title`}>
      <header><div><h2 id={`${id}-title`}>Notifications</h2><p>{subtitle}</p></div><button type="button" aria-label="Close notifications" onClick={closeAndFocus}><XIcon size={18} /></button></header>
      <div className="min-h-0 overflow-y-auto overscroll-contain">
      {inboxLoading && !inbox && <p role="status" className="sb-notification-state">Loading notifications…</p>}
      {inboxError && <div role="alert" className="sb-notification-state">Saved notifications could not refresh. {inbox && 'Showing the last available count.'}
        <button type="button" className="sb-notification-retry" onClick={() => invalidateCache(NOTIFICATION_BELL_URL)}>Retry notifications</button>
      </div>}
      {inbox && <div className="sb-notification-toolbar"><span role="status">Saved · {summary}</span>
        <button type="button" onClick={() => {
          if (unreadTotal && inbox.through) saveReadState('read-all', { through: inbox.through })
        }} aria-disabled={!unreadTotal || savingReadState}>Mark all as read</button></div>}
      {stored.length > 0 && <ul className="sb-notification-list">{stored.map(item => {
        const read = Boolean(item.read_at)
        const Icon = icons[item.kind] ?? BellIcon
        const className = `sb-notification-card ${read ? 'is-read' : 'is-unread'}`
        const contents = <span className="sb-notification-content">
          <span className="sb-notification-title">{item.title}</span>
          {item.message && <span className="sb-notification-description">{item.message}</span>}
          <span className="sb-notification-meta">
            <time dateTime={item.notified_at} title={manilaTime(item.notified_at)}>{relativeTime(item.notified_at)}</time>
            {read ? ' · Read' : ' · Unread'}
          </span>
        </span>
        return <li key={item.id} className="sb-notification-row">
          <button type="button" aria-haspopup="dialog" disabled={savingReadState} className={className} onClick={() => openStored(item)}>
            <span className="sb-notification-icon sb-notification-icon--info" aria-hidden="true"><Icon size={18} /></span>
            {contents}<span aria-hidden="true"><ChevronRightIcon size={16} /></span>
          </button>
          <NotificationReadButton read={read} title={item.title} busy={savingReadState}
            onClick={() => saveReadState(read ? 'unread' : 'read', { id: item.id })} />
        </li>
      })}</ul>}
      {entries.length > 0 && <div className="sb-notification-toolbar border-t border-gray-200 dark:border-gray-700">
        <span role="status" className="tabular-nums">{reminderSummary}</span>
        <button type="button" aria-disabled={!unread.length} onClick={() => unread.length && markRead(entries)}>Mark reminders read</button>
      </div>}
      {error && <div className="sb-notification-state" role="status"><p>Reminders could not refresh. {ready ? 'Showing the last available reminders.' : 'Try again shortly.'}</p><button type="button" className="sb-notification-retry" onClick={onRetry}>Retry reminders</button></div>}
      {!ready ? <p className="sb-notification-state" role="status">{loading ? 'Loading reminders…' : error ? 'Reminders are unavailable.' : 'Reminders are not available yet.'}</p>
        : entries.length ? <ul className="sb-notification-list">{entries.map(entry => {
          const Icon = icons[entry.kind]
          const severity = notificationSeverity(entry)
          const read = isRead(entry)
          return <li key={entry.id} className="sb-notification-row"><button type="button" aria-haspopup="dialog" onClick={() => {
            markRead([entry])
            setSelectedNotice({ title: entry.title, message: entry.description, destination: entry.to })
            onClose()
          }} className={`sb-notification-card sb-notification-card--${severity} ${read ? 'is-read' : 'is-unread'}`}>
            <span className={`sb-notification-icon sb-notification-icon--${severity}`} aria-hidden="true"><Icon size={18} /></span>
            <span className="sb-notification-content"><span className="sb-notification-title">{entry.title}{entry.count != null && <span>{entry.count}</span>}</span><span className="sb-notification-description">{entry.description}</span><span className="sb-notification-meta">{NOTIFICATION_LABELS[severity]} · {read ? 'Read' : 'Unread'}</span></span>
            <span aria-hidden="true"><ChevronRightIcon size={16} /></span>
          </button>
            <NotificationReadButton read={read} title={entry.title}
              onClick={() => read ? markUnread([entry]) : markRead([entry])} />
          </li>
        })}</ul> : inbox && !inboxError && !stored.length && <div className="sb-notification-state"><span aria-hidden="true"><BellIcon size={27} /></span><strong>{error ? 'No reminders in the last available data' : "You're all caught up"}</strong><p>{error ? 'Retry to check the current reminders.' : emptyDescription}</p></div>}
      </div>
      <footer>
        <div className="flex flex-wrap gap-x-4 gap-y-2">
          <Link className="font-semibold text-green-700 underline dark:text-green-300" to={`/${role}/notifications`} onClick={onClose}>View notification history</Link>
          <Link className="font-semibold text-green-700 underline dark:text-green-300" to={`/${role}/announcements`} onClick={onClose}>View all announcements</Link>
        </div>
        {ready && entries.length > 0 && <p className="mt-1">Reminder reads stay in this browser. {footerText}</p>}
      </footer>
    </section>}
    {selectedNotice && <NoticeDetailsDialog notice={selectedNotice} onClose={() => setSelectedNotice(null)} restoreFocusRef={trigger} />}
  </div>
}
