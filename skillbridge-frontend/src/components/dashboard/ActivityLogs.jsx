import { useState } from 'react'
import { Link } from 'react-router-dom'
import { invalidateCache, useApi } from '../../hooks/useApi'
import { manilaTime, relativeTime } from '../../utils/activityTime'
import { BriefcaseIcon, ChevronRightIcon, ClockIcon, ListIcon, RefreshIcon, UserIcon } from '../Icons'
import Pagination from '../Pagination'
import ActivityHistoryFilters from './ActivityHistoryFilters'

const views = {
  student: [['mine', 'My Activity']],
  instructor: [['mine', 'My Activity'], ['my-students', 'My Students']],
  admin: [['mine', 'My Activity'], ['instructors', 'Instructors'], ['students', 'Students']],
}
const emptyFilters = { q: '', from: '', to: '', action: '', module: '', status: '', batch: '' }
const outcomes = {
  pending: 'bg-amber-100 text-amber-900 dark:bg-amber-950 dark:text-amber-200',
  denied: 'bg-red-100 text-red-900 dark:bg-red-950 dark:text-red-200',
  failed: 'bg-red-100 text-red-900 dark:bg-red-950 dark:text-red-200',
}
const eventIcons = {
  account: UserIcon,
  assessment: ListIcon,
  attempt: RefreshIcon,
  enrollment: UserIcon,
  placement: BriefcaseIcon,
}
const focus = 'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-green-600'
const textButton = `rounded text-xs font-semibold text-green-800 underline underline-offset-3 dark:text-green-300 ${focus}`
const secondary = 'text-gray-600 dark:text-gray-400'
const tableCell = 'border-b border-gray-100 px-4 py-3 align-middle group-last:border-b-0 dark:border-gray-800'
const tableHeader = 'px-4 py-3 text-left font-semibold'
const tableSurface = 'min-w-0 rounded-2xl border border-gray-200 bg-white dark:border-gray-800 dark:bg-gray-900'

export default function ActivityLogs({ role, history = false }) {
  const [view, setView] = useState('mine')
  const [page, setPage] = useState(1)
  const [filters, setFilters] = useState(emptyFilters)
  const staff = role !== 'student'
  const params = new URLSearchParams({ view, page: String(page), limit: history ? '20' : '4' })
  for (const [key, value] of Object.entries(filters)) {
    if (value) params.set(key, value)
  }
  const url = `/api/activity/?${params}`
  const { data, error } = useApi(url)
  const { data: batches } = useApi('/api/instructor/batches/', { skip: !history || !staff })
  const batchNames = new Map((batches ?? []).map(batch => [String(batch.id), batch.name]))
  const availableBatches = (batches ?? []).filter(batch => view !== 'my-students' || batch.status === 'active')
  const isFiltered = Object.values(filters).some(Boolean)

  function applyFilters(patch) {
    setFilters(current => ({ ...current, ...patch }))
    setPage(1)
  }

  function switchView(next) {
    if (next === view) return
    setView(next)
    setPage(1)
    setFilters(emptyFilters)
  }

  const scopeControls = staff && <div className={`flex flex-wrap items-center gap-x-5 gap-y-1 border-b border-gray-200 dark:border-gray-800 ${history ? 'sm:gap-x-7' : ''}`} role="group" aria-label="Activity scope">
    {views[role].map(([value, label]) => <button key={value} type="button" aria-pressed={view === value} onClick={() => switchView(value)}
      className={`-mb-px min-h-10 border-b-2 border-transparent px-0.5 text-sm font-medium text-gray-600 hover:text-green-800 aria-pressed:border-green-700 aria-pressed:font-semibold aria-pressed:text-green-800 dark:text-gray-300 dark:hover:text-green-300 dark:aria-pressed:border-green-400 dark:aria-pressed:text-green-300 ${focus}`}>{label}</button>)}
  </div>

  const feedback = <>
    {!data && !error && <p role="status" className={`py-4 text-sm ${secondary}`}>Loading activity…</p>}
    {error && <div role="status" className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-gray-200 bg-white px-4 py-3 text-sm dark:border-gray-800 dark:bg-gray-900">
      <span>Activity could not refresh.</span>
      <button type="button" className={textButton} onClick={() => invalidateCache(url)}>Retry</button>
    </div>}
    {data && !data.results.length && <div className={`rounded-xl border border-dashed border-gray-300 p-6 text-center text-sm dark:border-gray-700 ${secondary}`}>
      <p>{isFiltered ? 'No activity matches these filters.' : 'No activity to show.'}</p>
    </div>}
  </>

  if (!history) return <section aria-labelledby="activity-title" className={`space-y-3 p-4 sm:p-6 ${tableSurface}`}>
    <header className="flex flex-wrap items-center justify-between gap-3">
      <h2 id="activity-title" className="flex items-center gap-2 text-base font-semibold">
        <span aria-hidden="true" className="grid size-8 place-items-center rounded-lg bg-green-50 text-green-800 dark:bg-green-950 dark:text-green-200"><ClockIcon size={17} /></span>
        Activity Logs
      </h2>
      <Link className={`inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-gray-200 px-3 text-xs font-semibold hover:bg-gray-50 dark:border-gray-700 dark:hover:bg-gray-800 ${focus}`} to={`/${role}/activity`}>
        View history<span aria-hidden="true"><ChevronRightIcon /></span>
      </Link>
    </header>
    {scopeControls}
    {feedback}
    {data?.results.length > 0 && <ActivityList rows={data.results} batchNames={batchNames} showPeople={view !== 'mine'} />}
  </section>

  return <section aria-labelledby="activity-title" className="mx-auto min-w-0 max-w-7xl space-y-4 px-4 py-6 sm:space-y-5 sm:px-6 sm:py-8">
    <h1 id="activity-title" className="text-2xl font-bold tracking-tight sm:text-3xl">Activity Logs</h1>
    <ActivityHistoryFilters key={view} role={role} view={view} filters={filters} batches={availableBatches}
      onApply={applyFilters} onClear={() => applyFilters(emptyFilters)} />
    {scopeControls}
    {data && <div className={`flex flex-wrap items-center justify-between gap-2 text-xs ${secondary}`}>
      <p role="status" className="font-semibold text-gray-800 dark:text-gray-100">{data.count} {data.count === 1 ? 'event' : 'events'}</p>
      {data.results.length > 0 && <p>Manila time</p>}
    </div>}
    {feedback}
    {data?.results.length > 0 && <div className={`@container ${tableSurface}`}>
      <ActivityTable rows={data.results} batchNames={batchNames} staff={staff} />
      <div className="px-3 @min-[42rem]:hidden">
        <ActivityList rows={data.results} batchNames={batchNames} showPeople={staff} history />
      </div>
    </div>}
    {data && data.count > data.page_size && <nav aria-label="Activity page navigation">
      <Pagination total={data.count} page={data.page} pageSize={data.page_size} onPage={setPage} compact />
    </nav>}
  </section>
}

function ActivityTitle({ row }) {
  const Icon = eventIcons[row.module ?? row.action?.split('.')[0]] ?? ClockIcon
  const outcomeClass = outcomes[row.status]
  return <div className="flex items-start gap-2.5">
    <span aria-hidden="true" className="grid size-8 shrink-0 place-items-center rounded-lg bg-green-50 text-green-800 dark:bg-green-950 dark:text-green-200">
      <Icon size={15} />
    </span>
    <div className="min-w-0 space-y-1 pt-1 wrap-anywhere">
      <p className="font-semibold leading-5">{row.description}</p>
      {outcomeClass && <span className={`inline-block rounded-full px-2 py-0.5 text-xs font-medium capitalize ${outcomeClass}`}>{row.status}</span>}
    </div>
  </div>
}

function ActivityPerson({ row }) {
  const student = row.student_name && row.student_name !== row.actor_name ? row.student_name : ''
  return <div className="space-y-0.5 wrap-anywhere">
    <p>{student || row.actor_name || '—'}</p>
    {student && row.actor_name && <p className={secondary}>By {row.actor_name}</p>}
  </div>
}

function ActivityTimestamp({ value, history }) {
  const exact = manilaTime(value)
  return <div className={`space-y-0.5 text-xs tabular-nums ${secondary}`}>
    <time dateTime={value} title={exact} className={history ? 'font-medium text-gray-800 dark:text-gray-200' : undefined}>{history ? exact.replace(' (Manila)', '') : relativeTime(value)}</time>
    {history && <p>{relativeTime(value)}</p>}
  </div>
}

function ActivityTable({ rows, batchNames, staff }) {
  return <table aria-label="Activity history" className="hidden w-full table-fixed border-separate border-spacing-0 text-xs @min-[42rem]:table">
    <thead className="bg-gray-50 text-gray-700 dark:bg-gray-800/65 dark:text-gray-200">
      <tr>
        <th scope="col" className={`rounded-tl-2xl ${tableHeader}`}>Activity</th>
        {staff && <th scope="col" className={`w-1/5 ${tableHeader}`}>Person</th>}
        {staff && <th scope="col" className={`w-1/5 ${tableHeader}`}>Batch</th>}
        <th scope="col" className={`w-[12rem] rounded-tr-2xl ${tableHeader}`}>Date &amp; time</th>
      </tr>
    </thead>
    <tbody>
      {rows.map(row => <tr key={row.id} className="group hover:bg-gray-50/80 dark:hover:bg-gray-800/40">
        <td className={tableCell}><ActivityTitle row={row} /></td>
        {staff && <td className={tableCell}><ActivityPerson row={row} /></td>}
        {staff && <td className={`${tableCell} wrap-anywhere ${secondary}`}>{batchNames.get(String(row.batch_id)) || (row.batch_id ? `Batch #${row.batch_id}` : '—')}</td>}
        <td className={tableCell}><ActivityTimestamp value={row.created_at} history /></td>
      </tr>)}
    </tbody>
  </table>
}

function ActivityList({ rows, batchNames, showPeople, history = false }) {
  return <ul className="divide-y divide-gray-100 dark:divide-gray-800">
    {rows.map(row => <li key={row.id} className={`grid min-w-0 gap-2 py-3.5 text-xs ${history ? 'pl-1' : 'sm:grid-cols-[minmax(0,1fr)_auto] sm:gap-4'}`}>
      <div className="min-w-0 space-y-1">
        <ActivityTitle row={row} />
        {showPeople && <div className={`space-y-0.5 pl-[2.625rem] ${secondary}`}>
          <ActivityPerson row={row} />
          {batchNames.get(String(row.batch_id)) && <p className="wrap-anywhere">{batchNames.get(String(row.batch_id))}</p>}
        </div>}
      </div>
      <div className={history ? 'pl-[2.625rem]' : 'pl-[2.625rem] sm:pt-1.5 sm:pl-0 sm:text-right'}><ActivityTimestamp value={row.created_at} history={history} /></div>
    </li>)}
  </ul>
}
