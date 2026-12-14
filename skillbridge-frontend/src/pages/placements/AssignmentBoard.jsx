import { useRef, useState } from 'react'
import { recommendationDisplay } from '../../utils/recommendationResults'
import { CollectionPagination, PlacementIdentity } from './PlacementCollections'
import { BoardSort, BoardReview } from './BoardDialogs'
import PartnerLanes, { BoardSearch } from './PartnerLanes'
import { blocked, openingDefaults, queueRows, sortQueue, sorts, statuses, studentDefaults } from './boardModel'
import useBoardDrag from './useBoardDrag'
import './assignmentBoard.css'

const pageSize = 8
const contains = (query, ...fields) => fields.join(' ').toLowerCase().includes(query.trim().toLowerCase())
const options = values => [...new Map(values)].sort((a, b) => a[1].localeCompare(b[1]))
const tally = (values, defaults) => Object.keys(defaults).filter(key => values[key] !== defaults[key]).length
const jump = (node, selector) => requestAnimationFrame(() => {
  const el = node?.querySelector(selector)
  el?.focus({ preventScroll: true })
  el?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
})

export default function AssignmentBoard({ data, companies, students, approved, initialBatch, address, manage }) {
  const root = useRef(null)
  const [sf, setSf] = useState({ ...studentDefaults, batch: initialBatch })
  const [pf, setPf] = useState(openingDefaults)
  const [sq, setSq] = useState('')
  const [pq, setPq] = useState('')
  const [order, setOrder] = useState(sorts[0])
  const [page, setPage] = useState(1)
  const [returned, setReturned] = useState(null)
  const [pick, setPick] = useState(null)
  const [draft, setDraft] = useState({})
  const { drag, start, handlers } = useBoardDrag(root, drop)
  const [dialog, setDialog] = useState('')
  const [review, setReview] = useState(manage ? { row: manage, action: 'edit' } : null)
  const [browsing, setBrowsing] = useState(false)
  const [feedback, setFeedback] = useState('')
  const [laneKey, setLaneKey] = useState(0)
  const held = data.draft?.proposed_counts || {}
  const positions = companies.flatMap(company => company.positions.map(p => ({ ...p, company, held: held[p.id] || 0, assigned: [] })))
  const byId = new Map(positions.map(p => [p.id, p]))
  const batches = options([...students, ...approved].filter(r => r.batch).map(r => [String(r.batch.id), r.batch.name]))
  const programs = options(students.map(r => [String(r.batch.program_id ?? 'legacy'), r.batch.program_code || 'Shared IC']))
  const matchesBatch = r => (!sf.batch || sf.batch === String(r.batch?.id)) && (!sf.program || sf.program === String(r.batch?.program_id ?? 'legacy'))
  for (const row of approved.filter(matchesBatch)) byId.get(row.position.id)?.assigned.push(row)
  const rows = queueRows(students, positions)
  const scoped = rows.filter(r => matchesBatch(r) && contains(sq, r.student.name, r.student.school_id, r.student.course, r.batch.name))
  const waiting = sortQueue(scoped.filter(r => r.flags[sf.status]), order)
  const found = returned ? waiting.findIndex(r => r.student.id === returned) : -1
  const current = found >= 0 ? 1 + Math.floor(found / pageSize) : Math.max(1, Math.min(page, Math.ceil(waiting.length / pageSize)))
  const selection = drag || pick
  const selected = selection && (selection.position
    ? approved.find(r => r.id === selection.id && r.updated_at === selection.updated_at) && selection
    : rows.find(r => r.student.id === selection.student.id && r.batch.id === selection.batch.id))
  const areas = [...new Set(companies.map(c => address(c.address)).filter(Boolean))].sort()
  const lanes = companies.flatMap(c => {
    if (pf.area && pf.area !== address(c.address)) return []
    const jobs = c.positions.map(p => byId.get(p.id)).filter(p =>
      (!pf.availability || (pf.availability === 'Open') === !blocked(p, drag ? pick : selected)) &&
      contains(pq, c.name, address(c.address), p.title, ...p.assigned.map(r => r.student.name)))
    return jobs.length ? [{ ...c, positions: jobs }] : []
  })
  const counts = statuses.map(label => [label, scoped.filter(row => row.flags[label]).length])
  const reviewRow = review?.row
  const stale = !!review && (
    (reviewRow.position ? !approved.some(r => r.id === reviewRow.id && r.updated_at === reviewRow.updated_at)
      : !rows.some(r => r.student.id === reviewRow.student.id && r.batch.id === reviewRow.batch.id && !r.reason)) ||
    !!review.target && (review.syncKey !== data.draft?.sync_key || !!data.draft?.stale || !byId.has(review.target.id) ||
      !!blocked(byId.get(review.target.id), reviewRow)))
  function select(row) {
    setFeedback('')
    setBrowsing(false); setPick(row)
    if (row) jump(root.current, '.ab-strip')
    else jump(root.current, '.ab-queue input')
  }
  function clearPartners() {
    setPf(openingDefaults); setPq(''); setLaneKey(key => key + 1)
  }
  function filterStudents(filters, query) {
    setSf(filters); setSq(query); setReturned(null); setPage(1); setFeedback(''); setPick(null)
    root.current.querySelector('.ab-scroll').scrollTop = 0
  }
  function drop(row, positionId) {
    if (data.mutating) return
    const live = row.position
      ? approved.find(item => item.id === row.id && item.updated_at === row.updated_at)
      : rows.find(item => item.student.id === row.student.id && item.batch.id === row.batch.id)
    if (!live || live.reason) return
    if (positionId == null) {
      if (live.position) show(live, 'remove')
      return
    }
    const target = byId.get(positionId)
    if (target && !blocked(target, live)) show(live, live.position ? 'transfer' : 'assign', target)
  }
  function show(row, action, target) {
    setReview({ row, action, target, syncKey: data.draft?.sync_key })
    setFeedback('')
  }
  function saved(record) {
    setBrowsing(false); setPick(null); setReview(null)
    if (review.action === 'remove') {
      setSf(studentDefaults); setSq('')
      setReturned(record.student.id); setPage(1)
      setFeedback(record.student.name + ' returned to Waiting. Student filters cleared.')
      jump(root.current, '[data-student="' + record.student.id + '"] button')
    } else {
      if (review.target) { clearPartners(); jump(root.current, '[data-position="' + record.position.id + '"] .ab-assigned button') }
      setFeedback(record.student.name + ' · ' + record.position.title + ' at ' + record.company.name)
    }
  }
  function panel(key, values, defaults, groups) {
    return {
      title: key === 's' ? 'Filter students' : 'Filter positions',
      groups, draft, activeCount: tally(values, defaults), open: dialog === key,
      onOpenChange: open => {
        if (open) setDraft(values)
        setDialog(open ? key : '')
      },
      onChange: (field, value) => setDraft(old => ({ ...old, [field]: value })),
      onClear: () => setDraft(defaults),
      onApply: () => {
        if (key === 's') filterStudents(draft, sq)
        else { setPf(draft); root.current.querySelector('.ab-strip').scrollTo(0, 0) }
      },
    }
  }
  const studentPanel = panel('s', sf, studentDefaults, [
    ...(batches.length > 1 || sf.batch ? [{ key: 'batch', label: 'Batch', options: [['', 'All'], ...batches] }] : []),
    ...(programs.length > 1 || sf.program ? [{ key: 'program', label: 'Program', options: [['', 'All'], ...programs] }] : []),
    { key: 'status', label: 'Status', options: statuses.map(label => [label, label]) },
  ])
  const positionPanel = panel('p', pf, openingDefaults, [
    ...(areas.length ? [{ key: 'area', label: 'Area', options: [['', 'All'], ...areas.map(area => [area, area])] }] : []),
    { key: 'availability', label: 'Availability', options: [['', 'All'], ['Open', 'Open'], ['Unavailable', 'Unavailable']] },
  ])
  const statusButtons = counts.filter(([key], i) => i < 5 || key === sf.status)
  return <section ref={root} {...handlers} className="ab-board" data-dragging={!!drag} aria-label="Assignment board" data-picking={browsing || (!!pick && !!selected)}>
    <div className="ab-top">
      <div className="ab-pills" role="group" aria-label="Waiting student filters">{statusButtons.map(([key, n]) =>
        <button key={key} aria-pressed={sf.status === key} onClick={() => filterStudents({ ...sf, status: key }, sq)}>{key} · {n}</button>)}</div>
      <button className="pl-button ab-status" onClick={() => studentPanel.onOpenChange(true)}>{sf.status === 'All' ? 'All waiting' : sf.status} · {waiting.length} ⌄</button>
      <button className="pl-button" onClick={() => setDialog('sort')}>{order} ⌄</button>
    </div>
    <button className="pl-button ab-browse" hidden={!!selected} onClick={() => setBrowsing(!browsing)}>
      {browsing ? '← Waiting students' : 'Partners and assignments →'}
    </button>
    <div className="ab-hint" role="status">
      {selected ? <><strong>{selected.student.name} · {selected.batch.name}</strong>
        {selected.position && <span>From {selected.company.name} · {selected.position.title}</span>}
        {!drag && <div className="ab-actions">
          {selected.best && <button onClick={() => { clearPartners(); jump(root.current, '[data-position="' + selected.best.position_id + '"]') }}>Show recommendation</button>}
          {selected.position && <button onClick={() => show(selected, 'remove')}>Return to Waiting</button>}
          <button onClick={() => select(null)}>{selected.position ? 'Cancel transfer' : 'Clear selection'}</button>
        </div>}</> : feedback || <><span className="ab-desktop-tip">Drag or select a student to review a position. Scroll over partners to browse sideways.</span>
          <span className="ab-mobile-tip">{browsing ? 'Swipe to browse partners. Tap Edit to manage an assignment.' : 'Select a student to review available positions.'}</span></>}
    </div>
    {(sf.batch || sf.program || pf.area || pf.availability) && <div className="ab-pills ab-applied">
      {sf.batch && <button onClick={() => filterStudents({ ...sf, batch: '' }, sq)}>{new Map(batches).get(sf.batch) || 'Batch'} ×</button>}
      {sf.program && <button onClick={() => filterStudents({ ...sf, program: '' }, sq)}>{new Map(programs).get(sf.program) || 'Program'} ×</button>}
      {pf.area && <button onClick={() => setPf({ ...pf, area: '' })}>{pf.area} ×</button>}
      {pf.availability && <button onClick={() => setPf({ ...pf, availability: '' })}>{pf.availability} ×</button>}
    </div>}
    <div className="ab-columns">
      <div className="ab-queue">
        <BoardSearch label="Search students" query={sq} panel={studentPanel} onChange={q => filterStudents(sf, q)} />
        <section className="ab-waiting" data-return={!!drag?.position}>
          <h2>{drag?.position ? 'Drop to return to Waiting' : 'Waiting students'} <b>{waiting.length}</b></h2>
          <div className="ab-scroll">
            {!waiting.length && <div className="pl-empty">{students.length ? 'No matching students.' : 'No students waiting.'}
              {(sq || tally(sf, studentDefaults) > 0) && <button className="pl-button" onClick={() => filterStudents(studentDefaults, '')}>Clear filters</button>}</div>}
            {waiting.slice((current - 1) * pageSize, current * pageSize).map(r => <article className="ab-person" data-student={r.student.id} key={r.student.id}
              data-movable={!r.reason} onPointerDown={e => start(e, r)}>
              <div className="ab-meta"><PlacementIdentity student={r.student} batch={r.batch} />{!r.reason && <span className="ab-grip" aria-hidden="true">⠿</span>}</div>
              {r.best && <div><strong>{r.best.company}</strong><p>{r.best.position}</p></div>}
              {r.proposal && r.proposal.id !== r.best?.id && <p>Suggested · {r.proposal.company} · {r.proposal.position}</p>}
              <div className="ab-base">
                <span className="ab-label">{r.best ? recommendationDisplay(r.best) : 'No match'}</span>
                {r.proposal && <span className="ab-held">Suggested</span>}
                <button aria-label={(r.reason ? 'Why unavailable ' : 'Select ') + r.student.name} aria-pressed={r.student.id === selected?.student.id}
                  onClick={() => r.reason ? setFeedback(r.student.name + ' · ' + r.reason + '. ' + (r.profile_review_required ? 'The student must confirm their batch profile.' : r.flags['No open slots'] ? 'All eligible slots are approved or held.' : 'No active opening accepts this program.')) : select(r.student.id === selected?.student.id ? null : r)}>
                  {r.reason || 'Select →'}</button>
              </div>
            </article>)}
          </div>
          <CollectionPagination page={current} total={waiting.length} pageSize={pageSize} noun="students"
            onPage={value => { setReturned(null); setPage(value); root.current.querySelector('.ab-scroll').scrollTop = 0 }} />
        </section>
      </div>
      <PartnerLanes key={laneKey} companies={lanes} selected={selected} dragging={drag && selected} address={address}
        onDrag={start} edit={row => show(row, 'edit')}
        search={{ query: pq, panel: positionPanel, onChange: q => { setPq(q); root.current.querySelector('.ab-strip').scrollLeft = 0 } }}
        onReset={clearPartners} review={target => show(selected, selected.position ? 'transfer' : 'assign', target)} />
    </div>
    {dialog === 'sort' && <BoardSort order={order} options={sorts}
      onClose={() => setDialog('')} onApply={value => { setReturned(null); setOrder(value); setPage(1); root.current.querySelector('.ab-scroll').scrollTop = 0 }} />}
    {review && <BoardReview key={review.action} review={review} data={data} stale={stale}
      onClose={() => setReview(null)} onSaved={saved} onRemove={() => show(review.row, 'remove')}
      onTransfer={remarks => { setReview(null); clearPartners(); select({ ...review.row, remarks }) }} />}
  </section>
}
