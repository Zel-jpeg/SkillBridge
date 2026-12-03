import { lazy, Suspense, useState } from 'react'
import GroupedFilterPanel from '../GroupedFilterPanel'
import { CalendarIcon, SearchIcon, XIcon } from '../Icons'

const ScheduleDateTimePicker = lazy(() => import('../instructor/ScheduleDateTimePicker'))
const noDates = { from: '', to: '' }
const dateLabel = new Intl.DateTimeFormat('en-PH', { dateStyle: 'medium', timeZone: 'UTC' })

const categories = [
  ['account', 'Accounts'], ['announcement', 'Announcements'], ['assessment', 'Assessments'],
  ['attempt', 'Retakes and attempts'], ['batch', 'Batches'], ['enrollment', 'Enrollment'],
  ['instructor', 'Instructor access'], ['placement', 'Placements'],
]
const actions = [
  ['assessment.submit', 'Completed assessment'], ['account.sign_in', 'Signed in'],
  ['account.sign_out', 'Signed out'], ['account.password_updated', 'Changed password'],
  ['attempt.retake_requested', 'Requested retake'], ['attempt.retake_request_review', 'Reviewed retake'],
  ['enrollment.activated', 'Enrollment confirmed'], ['enrollment.transfer', 'Transferred batch'],
  ['placement.approve', 'Approved placement'], ['placement.reject', 'Declined placement'],
  ['placement.update', 'Updated placement'], ['announcement.publish', 'Published announcement'],
]
const outcomes = [['success', 'Success'], ['pending', 'Pending'], ['denied', 'Denied'], ['failed', 'Failed']]
const ojtCategories = new Set(['assessment', 'attempt', 'enrollment', 'placement'])
const studentCategories = new Set([...ojtCategories, 'account'])

function ActivityDateRange({ filters, onApply }) {
  const [open, setOpen] = useState(false)
  const [dates, setDates] = useState(noDates)
  const invalid = Boolean(dates.from && dates.to && dates.from > dates.to)

  return <GroupedFilterPanel title="Date range" triggerIcon={<CalendarIcon size={17} />} dialogLabel="Activity date range"
    open={open} onOpenChange={next => {
      if (next) setDates({ from: filters.from, to: filters.to })
      setOpen(next)
    }} onClear={() => setDates(noDates)} onApply={() => onApply(dates)}
    applyLabel="Apply dates" errorLabel="Apply dates" error={invalid ? 'Choose an end date on or after the start date.' : undefined}>
    <div className="grid gap-3 py-3 min-[420px]:grid-cols-2">
      <Suspense fallback={<p role="status" className="py-2">Loading calendar…</p>}>
        <ScheduleDateTimePicker label="From" value={dates.from} onChange={from => setDates(current => ({ ...current, from }))} dateOnly />
        <ScheduleDateTimePicker label="To" value={dates.to} onChange={to => setDates(current => ({ ...current, to }))} dateOnly invalid={invalid} />
      </Suspense>
    </div>
  </GroupedFilterPanel>
}

export default function ActivityHistoryFilters({ role, view, filters, batches, onApply, onClear }) {
  const [query, setQuery] = useState(filters.q)
  const [open, setOpen] = useState(false)
  const [draft, setDraft] = useState({})
  const student = role === 'student'
  const showBatch = view !== 'mine'
  const allowed = view === 'my-students' ? ojtCategories : student ? studentCategories : null
  const groups = [{
    key: 'module', label: 'Activity category',
    options: [['', 'All categories'], ...categories.filter(([key]) => !allowed || allowed.has(key))],
  }]
  if (!student) groups.push(
    { key: 'action', label: 'Specific action', options: [['', 'All actions'], ...actions.filter(([key]) => !allowed || allowed.has(key.split('.')[0]))] },
    { key: 'status', label: 'Outcome', options: [['', 'All outcomes'], ...outcomes] },
  )

  const activeGroups = groups.filter(({ key }) => filters[key])
  const chips = activeGroups.map(({ key, label, options }) => ({
    key, label, value: options.find(([value]) => value === filters[key])?.[1] ?? filters[key],
    remove: () => onApply({ [key]: '' }),
  }))
  if (filters.batch) chips.unshift({ key: 'batch', label: 'Batch', value: batches.find(batch => String(batch.id) === filters.batch)?.name ?? `#${filters.batch}`, remove: () => onApply({ batch: '' }) })
  if (filters.from || filters.to) {
    const dates = [filters.from, filters.to].map(value => value ? dateLabel.format(new Date(`${value}T00:00:00Z`)) : '')
    const value = dates.every(Boolean) ? dates.join(' – ') : dates[0] ? `From ${dates[0]}` : `Through ${dates[1]}`
    chips.unshift({ key: 'dates', label: 'Date range', value, remove: () => onApply(noDates) })
  }
  if (filters.q) chips.unshift({ key: 'q', label: 'Search', value: filters.q, remove: () => { setQuery(''); onApply({ q: '' }) } })

  return <section aria-label="Activity filters" className="space-y-3">
    <div className="flex flex-wrap items-center gap-2 sm:gap-3">
      <form role="search" aria-label="Search activity" className="flex h-11 min-w-0 flex-[1_1_17rem] items-center gap-2 rounded-xl border border-gray-300 bg-white px-2.5 focus-within:ring-2 focus-within:ring-green-600 dark:border-gray-700 dark:bg-gray-950" onSubmit={event => {
        event.preventDefault()
        onApply({ q: query.trim() })
      }}>
        <input type="search" aria-label="Search" placeholder={view === 'mine' ? 'Search activities' : 'Search by name or activity'} value={query} maxLength={120}
          onChange={event => setQuery(event.target.value)} className="min-h-10 min-w-0 grow bg-transparent text-xs text-gray-900 outline-none placeholder:text-gray-600 dark:text-gray-100 dark:placeholder:text-gray-400" />
        <button type="submit" aria-label="Search activity" className="grid size-8 shrink-0 place-items-center rounded-lg text-gray-600 hover:bg-gray-100 focus-visible:outline-2 focus-visible:outline-green-600 dark:text-gray-300 dark:hover:bg-gray-800"><SearchIcon size={16} /></button>
      </form>
      <div className="flex min-w-0 flex-wrap items-center gap-2 sm:gap-3 [&_.sb-roster-filter-trigger]:h-11">
        <ActivityDateRange filters={filters} onApply={onApply} />
        {showBatch && <select aria-label="Batch" className="h-11 w-36 sm:w-40" value={filters.batch} onChange={event => onApply({ batch: event.target.value })} disabled={!batches.length}>
          <option value="">All batches</option>
          {batches.map(batch => <option key={batch.id} value={String(batch.id)}>{batch.name}</option>)}
        </select>}
        <GroupedFilterPanel groups={groups} draft={draft} onChange={(key, value) => setDraft(current => ({ ...current, [key]: value }))}
          open={open} onOpenChange={next => {
            if (next) setDraft(Object.fromEntries(groups.map(({ key }) => [key, filters[key]])))
            setOpen(next)
          }} onApply={() => onApply(draft)} onClear={() => setDraft(Object.fromEntries(groups.map(({ key }) => [key, ''])))}
          title={student ? 'Activity category' : 'More filters'} applyLabel="Apply filters"
          activeCount={activeGroups.length} dialogLabel={student ? 'Filter by activity category' : 'More activity filters'} />
      </div>
    </div>
    {chips.length > 0 && <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Applied activity filters">
      {chips.map(({ key, label, value, remove }) => <button key={key} type="button" onClick={remove} aria-label={`Remove ${label} filter`}
        className="sb-collection-active-filter inline-flex items-center gap-2 bg-green-50 px-2.5 py-1 text-xs font-medium text-green-800 hover:bg-green-100 dark:bg-green-950 dark:text-green-200 dark:hover:bg-green-900">
        {label}: {value}<span aria-hidden="true" className="shrink-0"><XIcon size={12} /></span>
      </button>)}
      <button type="button" className="sb-roster-reset" onClick={() => { setQuery(''); onClear() }}>Clear all</button>
    </div>}
  </section>
}
