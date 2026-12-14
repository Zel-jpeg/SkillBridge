import { useEffect, useRef } from 'react'
import { updateNotice } from '../api/notificationInbox'
import { useToast } from '../context/ToastContext'
import { Link } from 'react-router-dom'
import DialogShell from './DialogShell'
import { BellIcon, ChevronRightIcon } from './Icons'
import { invalidateCache, useApi } from '../hooks/useApi'
import { manilaTime } from '../utils/activityTime'

const action = 'inline-flex min-h-10 items-center justify-center gap-1.5 rounded-lg px-4 py-2 text-sm font-semibold focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-green-600'

export default function NoticeDetailsDialog({ notice, announcement, announcementId, onClose, restoreFocusRef }) {
  const destination = notice?.destination
  const linkedAnnouncement = /^\/(?:admin|instructor|student)\/announcements\?notice=([1-9]\d{0,17})$/.exec(destination ?? '')?.[1]
  const id = announcementId || linkedAnnouncement
  const url = id && !announcement ? `/api/announcements/${id}/` : null
  const { data, error, errorStatus } = useApi(url)
  const item = announcement || (![401, 403, 404].includes(errorStatus) ? data : null)
  const { showToast } = useToast()
  const opened = useRef(null)
  const delivery = item?.notification_id
  useEffect(() => {
    // Bell and History already handle their own opens. A refresh of the same
    // dialog must never undo a subsequent "Mark unread" in another tab.
    if (notice || !delivery || opened.current === delivery) return
    opened.current = delivery
    updateNotice('open', { id: delivery }).catch(() =>
      showToast('Could not mark the announcement as read. Try again in Notifications.', 'error'))
  }, [notice, delivery, showToast])

  const related = !linkedAnnouncement && destination
  const message = item?.message || notice?.message
  const title = item?.title || notice?.title || 'Announcement'

  return <DialogShell title={title} description={id || announcement ? 'Announcement details' : 'Notification details'} size="notice"
    onClose={onClose} restoreFocusRef={restoreFocusRef} fixedHeader
    avatar={<span aria-hidden="true" className="grid size-9 shrink-0 place-items-center rounded-xl bg-green-50 text-green-800 dark:bg-green-950 dark:text-green-200"><BellIcon size={18} /></span>}
    footer={<div className="flex flex-wrap justify-end gap-2">
      <button type="button" onClick={onClose} className={`${action} border border-gray-300 hover:bg-gray-100 dark:border-gray-700 dark:hover:bg-gray-800`}>Close</button>
      {related && <Link to={related} onClick={onClose} className={`${action} bg-green-700 text-white hover:bg-green-800`}>View related page<span aria-hidden="true"><ChevronRightIcon /></span></Link>}
    </div>}>
    <div className="min-h-0 space-y-4 overflow-y-auto px-4 py-4 sm:px-6 sm:py-5">
      {url && !item && !error && <p role="status" className="text-sm">Loading announcement…</p>}
      {error && <p role="status" className="text-sm">{[401, 403, 404].includes(errorStatus) ? 'This announcement is no longer available.' : <>Could not load the announcement. <button type="button" className="font-semibold underline" onClick={() => invalidateCache(url)}>Retry</button></>}</p>}
      {(message || item || notice) && <div className="space-y-3 text-sm">
        {item?.publisher && <p className="font-semibold">Published by {item.publisher}</p>}
        {(item?.published_at || notice?.notified_at) && <p className="text-xs text-gray-600 dark:text-gray-300"><time dateTime={item?.published_at || notice.notified_at}>{manilaTime(item?.published_at || notice.notified_at)}</time></p>}
        {message && <p className="whitespace-pre-wrap wrap-anywhere leading-relaxed text-gray-800 dark:text-gray-100">{message}</p>}
        {item?.withdrawn_at && <p className="text-xs font-medium">Withdrawn {manilaTime(item.withdrawn_at)}</p>}
        {item?.expires_at && !item.withdrawn_at && <p className="text-xs">Expires {manilaTime(item.expires_at)}</p>}
        {notice?.first_opened_at && <p className="text-xs">First opened {manilaTime(notice.first_opened_at)}</p>}
      </div>}
    </div>
  </DialogShell>
}
