import { useRef, useState } from 'react'
import api from '../../api/axios'
import { requestErrorMessage } from '../../api/requestErrors'
import { useToast } from '../../context/ToastContext'
import { invalidateCache, useApi } from '../../hooks/useApi'
import { instituteSkillsUrl } from '../../utils/organizationScope'
import DataSection from '../DataSection'
import DialogShell from '../DialogShell'
import { BookOpenIcon, SearchIcon } from '../Icons'
import Pagination from '../Pagination'
import '../programSelect.css'
import './instituteSkillPicker.css'

const pageSize = 6
const normalize = value => value.trim().replace(/\s+/g, ' ').toLowerCase()
const count = n => n === 1 ? '1 skill' : n + ' skills'

export default function InstituteSkillPicker({ programId, framework, categories, onSaved }) {
  const trigger = useRef(null)
  const { data: program } = useApi('/api/management/competency-programs/' + programId + '/')
  const [review, setReview] = useState(null)
  const { showToast } = useToast()
  if (!program?.is_active || framework?.can_update_skills === false) return null
  return <>
    <button type="button" ref={trigger} aria-haspopup="dialog"
      className="inline-flex min-h-11 cursor-pointer items-center gap-2 rounded-lg px-2 font-semibold text-green-800 hover:bg-green-50 focus-visible:outline-2 focus-visible:outline-green-700 dark:text-green-300 dark:hover:bg-green-950"
      onClick={() => setReview({ program, framework, categories })}>
      <BookOpenIcon />Reuse institute skills
    </button>
    {review && <Picker {...review} trigger={trigger} close={() => setReview(null)}
      done={(result, total) => {
        setReview(null)
        onSaved(result)
        showToast('Copied ' + count(total) + ' to ' + program.code + '. Review the categories before saving.')
      }} />}
  </>
}

function Picker({ program, framework, categories, trigger, close, done }) {
  const url = instituteSkillsUrl(program.institute_id)
  const base = '/api/management/programs/' + program.id + '/frameworks/'
  const { data, error: loadError } = useApi(url)
  const [selected, setSelected] = useState([])
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(1)
  const [confirming, setConfirming] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const list = useRef(null)
  const existing = new Set(categories.map(row => normalize(row.name)))
  const matches = (data || []).filter(row =>
    normalize([row.name, row.description, ...row.tags].join(' ')).includes(normalize(search)))
  const visiblePage = Math.max(1, Math.min(page, Math.ceil(matches.length / pageSize)))
  const start = (visiblePage - 1) * pageSize
  const rows = confirming ? selected : matches.slice(start, start + pageSize)
  const destination = framework ? framework.name + ' · v' + framework.version : program.code + ' Starter Skills'

  function changePage(next) {
    setPage(next)
    list.current?.scrollTo({ top: 0 })
  }
  function filter(value) {
    setSearch(value)
    changePage(1)
  }
  function refresh() {
    invalidateCache(base)
    if (framework) invalidateCache(base + framework.id + '/authoring/')
  }
  async function save() {
    if (busy || !selected.length) return
    setBusy(true)
    setError('')
    try {
      const response = await api.post(base + 'reuse/', {
        institute_id: program.institute_id, framework_id: framework?.id ?? null,
        expected_digest: framework?.digest ?? null, skills: selected,
      })
      refresh()
      done(response.data, selected.length)
    } catch (failure) {
      setError(requestErrorMessage(failure, { mutation: true }))
      if (failure.response?.status === 409) {
        invalidateCache(url)
        refresh()
      }
    } finally { setBusy(false) }
  }

  return <DialogShell size="skill" title={confirming ? 'Review program copies' : 'Reuse institute skills'}
    avatar={<span className="mt-0.5 text-green-700 dark:text-green-400"><BookOpenIcon size={24} /></span>}
    closeLabel={confirming ? 'Close skill review' : 'Close institute skill picker'}
    description={confirming ? program.code + ' · ' + destination : 'Choose shared ' + program.institute_code + ' skills to copy into ' + program.code + '.'}
    onClose={() => !busy && close()} closeDisabled={busy} restoreFocusRef={trigger}
    footer={<div className="space-y-2 text-xs">
      {error && <p role="alert" className="text-red-700 dark:text-red-300">{error}</p>}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <button type="button" disabled={busy} className="min-h-11 cursor-pointer rounded-lg px-3 font-semibold hover:bg-gray-100 dark:hover:bg-gray-800"
          onClick={() => { if (confirming) { setConfirming(false); setError('') } else close() }}>
          {confirming ? 'Back' : 'Cancel'}
        </button>
        <button type="button" disabled={busy || !selected.length || !!loadError}
          className="min-h-11 cursor-pointer rounded-xl bg-green-700 px-4 font-semibold text-white hover:bg-green-800 disabled:cursor-not-allowed disabled:opacity-50"
          onClick={confirming ? save : () => { setConfirming(true); list.current?.scrollTo({ top: 0 }) }}>
          {busy ? 'Copying…' : confirming ? 'Copy to program' : selected.length ? 'Review ' + count(selected.length) : 'Review selection'}
        </button>
      </div>
    </div>}>
    <div className="sb-skill-picker sb-program-select">
      {confirming ? <p className="leading-5" role="status">
        {!framework ? 'This creates the first program skill set. ' : framework.locked
          ? 'This creates a new version for future assessments. Existing batches keep their original skills. '
          : 'This adds skills to the current program skill set. '}
        Copies are shared with staff in this program. The institute originals stay unchanged.
      </p> : <div className="sb-program-search">
        <SearchIcon size={16} />
        <input type="search" aria-label="Search institute skills" placeholder="Search skills or keywords"
          value={search} onChange={event => filter(event.target.value)} />
      </div>}
      <DataSection url={url} layout="control" className="sb-skill-results" label="Loading institute skills">
        {!confirming && <div className="sb-program-count" role="status">
          <span>{count(matches.length)}</span><span className="sb-program-count-selected">{selected.length} selected</span>
        </div>}
        {rows.length ? <div ref={list} className="sb-skill-list" role="group" aria-label="Institute skills" tabIndex={confirming ? 0 : undefined}>
          {rows.map(row => {
            const checked = selected.some(item => item.id === row.id)
            const reason = existing.has(normalize(row.name)) ? 'Already in this skill set' :
              !row.description?.trim() ? 'Needs a description in Skill taxonomy' : ''
            const Row = confirming ? 'div' : 'label'
            return <Row key={row.id} className="sb-skill-choice" data-selected={checked}>
              {!confirming && <input type="checkbox" aria-label={row.name} disabled={!!reason} checked={checked}
                aria-describedby={reason ? 'skill-reason-' + row.id : undefined}
                onChange={() => setSelected(checked ? selected.filter(item => item.id !== row.id) : [...selected, row])} />}
              <span className="min-w-0 wrap-anywhere">
                <span className="block text-sm font-semibold text-gray-950 dark:text-white">{row.name}</span>
                {row.description && <span className="mt-1 block leading-5 text-gray-700 dark:text-gray-300">{row.description}</span>}
                {!!row.tags.length && <span className="sb-skill-tags" role="list" aria-label="Keywords">
                  {row.tags.map((tag, index) => <span role="listitem" key={index}>{tag}</span>)}
                </span>}
                {reason && <span id={'skill-reason-' + row.id} className="mt-2 block font-semibold">{reason}</span>}
              </span>
            </Row>
          })}
        </div> : <div className="sb-program-empty">
          <p>{search ? 'No skills match your search.' : 'This institute has no shared skills yet.'}</p>
          {search && <button type="button" onClick={() => filter('')}>Clear search</button>}
        </div>}
        {!confirming && matches.length > pageSize && <nav aria-label="Institute skill pages">
          <Pagination compact page={visiblePage} total={matches.length} pageSize={pageSize} onPage={changePage} />
        </nav>}
      </DataSection>
    </div>
  </DialogShell>
}
