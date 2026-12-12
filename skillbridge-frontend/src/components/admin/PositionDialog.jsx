import { useEffect, useId, useRef, useState } from 'react'
import api from '../../api/axios'
import DataSection from '../DataSection'
import DialogShell from '../DialogShell'
import { ChevronRightIcon, RefreshIcon, SearchIcon } from '../Icons'
import { useApi } from '../../hooks/useApi'
import FrameworkSelect from '../assessment/FrameworkSelect'
import PositionPrograms from './PositionPrograms'
import ConfirmModal from './ConfirmModal'
import { positionRequirementRows } from '../../utils/companyCollection'
import { mergeSuggestedTags } from '../../utils/competencyAssistance'
import './positionDialog.css'

const LEVELS = [
  { label: 'Not required', value: 0 },
  { label: 'Beginner', value: 25 },
  { label: 'Competent', value: 50 },
  { label: 'Proficient', value: 75 },
  { label: 'Expert', value: 90 },
]

function SectionHeading({ number, id, children }) {
  return <h3 id={id} className="position-editor-heading"><span aria-hidden="true">{number}</span>{children}</h3>
}

function SkillRequirement({ category, value, onChange }) {
  const id = useId()
  const customRef = useRef(null)
  const [customMode, setCustomMode] = useState(() => !LEVELS.some(level => level.value === value))
  return <li className="position-editor-row">
    <label id={`${id}-label`} htmlFor={`${id}-level`}>{category}</label>
    <div className="position-editor-level" data-active={value > 0}>
      <select id={`${id}-level`} aria-label={`Minimum level for ${category}`} value={customMode ? 'custom' : value}
        onChange={event => {
          const custom = event.target.value === 'custom'
          setCustomMode(custom)
          if (custom) requestAnimationFrame(() => customRef.current?.focus())
          else onChange(Number(event.target.value))
        }}>
        {LEVELS.map(level => <option key={level.value} value={level.value}>{level.label}{level.value > 0 ? ` · ${level.value}%` : ''}</option>)}
        <option value="custom">Custom percentage</option>
      </select>
      {customMode && <div className="position-editor-custom">
        <input ref={customRef} type="number" min={0} max={100} step="any" value={value || ''} placeholder="0–100"
          aria-label={`Custom percentage for ${category}`}
          onChange={event => {
            const percent = Number(event.target.value)
            onChange(Number.isFinite(percent) ? Math.min(100, Math.max(0, percent)) : 0)
          }} />
        <span aria-hidden="true">%</span>
      </div>}
    </div>
  </li>
}

export default function PositionDialog(props) {
  const { mode, companyName, onClose } = props
  const [saving, setSaving] = useState(false)
  const [dirty, setDirty] = useState(false)
  const [discard, setDiscard] = useState(false)
  const close = () => { if (!saving) { if (props.confirmDiscard && dirty) setDiscard(true); else onClose() } }
  return <><DialogShell title={mode === 'edit' ? 'Edit Position' : 'Add Position'}
    description="Define the role, set skill levels, and add relevant tags."
    eyebrow={`${companyName} · OJT Partner`}
    headerDetails={<p className="mt-1 text-xs text-gray-500 dark:text-gray-400">Define the role, set skill levels, and add relevant tags.</p>}
    size="position" closeLabel="Close position editor" closeDisabled={saving} onClose={close}>
    <div className="position-editor-content">
      <PositionForm {...props} onClose={close} onSaved={onClose} onDirtyChange={setDirty} saving={saving} setSaving={setSaving} />
    </div>
  </DialogShell>{discard && <ConfirmModal title="Discard position changes?" message="Your unsaved position changes will be discarded."
    confirmLabel="Discard changes" onCancel={() => setDiscard(false)} onConfirm={onClose} />}</>
}

function PositionForm({ mode = 'add', initialData = null, categories = [], onClose, onSaved, onDirtyChange,
  onSubmit, saving, setSaving, fixedProgram, defaultProgram, saveBlocked = false, recovery, requirementsReadOnly = false }) {
  const id = useId()
  const savePending = useRef(false)
  const suggestionRequest = useRef(null)
  const listRef = useRef(null)
  const searchRef = useRef(null)
  const programSearchRef = useRef(null)
  const errorRef = useRef(null)
  const [title, setTitle] = useState(initialData?.title || '')
  const [description, setDescription] = useState(initialData?.description || '')
  const [slots, setSlots] = useState(initialData?.slots ?? 1)
  const [tags, setTags] = useState((initialData?.tags || []).join(', '))
  const [scoped, setScoped] = useState(mode === 'add' || Boolean(initialData?.eligibility_configured))
  const [programs, setPrograms] = useState(initialData?.eligible_programs || (fixedProgram || defaultProgram ? [fixedProgram || defaultProgram] : []))
  const firstRequirement = initialData?.category_requirements?.[0]
  const [programId, setProgramId] = useState(firstRequirement?.program_id || fixedProgram?.id || defaultProgram?.id || null)
  const [selectedFrameworkId, setSelectedFrameworkId] = useState(firstRequirement?.framework_id || null)
  const [automaticFrameworkId, setAutomaticFrameworkId] = useState(null)
  const frameworkId = selectedFrameworkId || automaticFrameworkId
  const [reqs, setReqs] = useState(() => scoped
    ? Object.fromEntries((initialData?.category_requirements || []).map(row => [row.category_id, row.percentage]))
    : { ...initialData?.requirements })
  const [suggesting, setSuggesting] = useState(false)
  const [suggestionStatus, setSuggestionStatus] = useState('')
  const [error, setError] = useState('')
  const [search, setSearch] = useState('')
  const [selectedOnly, setSelectedOnly] = useState(false)
  useEffect(() => () => suggestionRequest.current?.abort(), [title, description, reqs, frameworkId, scoped])
  const original = useRef(JSON.stringify({ title, description, slots, tags, scoped, programId, selectedFrameworkId, reqs, programs }))
  useEffect(() => {
    onDirtyChange(JSON.stringify({ title, description, slots, tags, scoped, programId, selectedFrameworkId, reqs, programs }) !== original.current)
  }, [title, description, slots, tags, scoped, programId, selectedFrameworkId, reqs, programs, onDirtyChange])

  const catalogUrl = !requirementsReadOnly && scoped && frameworkId ? `/api/management/programs/${programId}/frameworks/${frameworkId}/authoring/` : null
  const { data: catalog } = useApi(catalogUrl)
  const scopeCategories = catalog?.framework?.id === frameworkId ? catalog?.categories || [] : []
  const skills = scoped ? scopeCategories : [...new Set([...categories, ...Object.keys(reqs)])].map(name => ({ id: name, name }))
  const selectedCount = Object.values(reqs).filter(value => value > 0).length
  const term = search.trim().toLocaleLowerCase()
  const visibleSkills = skills.filter(category => (!selectedOnly || reqs[category.id] > 0) && category.name.toLocaleLowerCase().includes(term))

  function selectFramework(nextProgram, nextFramework) {
    setProgramId(nextProgram)
    setSelectedFrameworkId(nextFramework)
    setAutomaticFrameworkId(null)
    setReqs({})
    setSearch('')
    setSelectedOnly(false)
  }

  function toggleProgram(program) {
    if (programs.some(row => row.id === program.id)) {
      setPrograms(programs.filter(row => row.id !== program.id))
      if (program.id === programId) selectFramework(null, null)
    } else {
      setPrograms([...programs, program])
    }
  }

  function resetScroll() { listRef.current?.scrollTo({ top: 0 }) }
  function reportError(message) {
    setError(message)
    // Errors can appear above the current scroll position on a short screen.
    requestAnimationFrame(() => errorRef.current?.focus())
  }

  async function handleSubmit(event) {
    event.preventDefault()
    if (savePending.current || suggestionRequest.current || saveBlocked) return
    if (!title.trim()) { reportError('Position title is required.'); return }
    if (!String(slots).trim() || !Number.isInteger(Number(slots)) || Number(slots) < 0 || Number(slots) > 2147483647) {
      reportError('Slots must be a whole number from 0 to 2147483647.'); return
    }
    savePending.current = true
    setSaving(true)
    setError('')
    try {
      const result = await onSubmit({
        ...(initialData || {}),
        title: title.trim(),
        description: description.trim(),
        slots: Number(slots),
        ...(scoped ? {
          eligible_program_ids: programs.map(program => program.id),
          category_requirements: Object.entries(reqs).filter(([, value]) => value > 0)
            .map(([category_id, percentage]) => ({ category_id: Number(category_id), percentage })),
        } : { requirements: Object.fromEntries(Object.entries(reqs).filter(([, value]) => value > 0)) }),
        tags: tags.split(',').map(tag => tag.trim()).filter(Boolean),
      })
      if (result?.ok) onSaved()
      else reportError(result?.message || 'Position was not saved. Your changes are kept here.')
    } catch {
      reportError('Save could not be confirmed. Your changes are kept here; check the list before retrying.')
    } finally {
      savePending.current = false
      setSaving(false)
    }
  }

  async function handleSuggestTags() {
    if (suggestionRequest.current || savePending.current) return
    if (!scoped && !title.trim()) { reportError('Enter a position title before suggesting tags.'); return }
    const request = new AbortController()
    suggestionRequest.current = request
    setSuggesting(true)
    setError('')
    setSuggestionStatus('')
    try {
      const requirements = Object.fromEntries(Object.entries(reqs).filter(([, value]) => value > 0))
      const savedTags = scoped ? scopeCategories.filter(row => requirements[row.id]).flatMap(row => row.tags || []) : []
      let suggested = []
      if (!scoped || description.trim()) {
        const res = await api.post('/api/tags/suggest/', { type: 'position', title, description,
          ...(scoped ? { description_only: true } : { requirements }) }, { signal: request.signal })
        suggested = res.data.suggested_tags
      }
      if (request.signal.aborted) return
      const nextTags = mergeSuggestedTags(tags, [...suggested, ...savedTags])
      if (nextTags !== tags && (suggested.length || savedTags.length)) {
        setTags(nextTags)
        setSuggestionStatus('Suggestions added. Review them before saving.')
      } else {
        setSuggestionStatus('No additional tags found. You can enter tags manually.')
      }
    } catch (err) {
      if (!request.signal.aborted) reportError(err.response?.data?.error || 'Could not suggest tags.')
    } finally {
      suggestionRequest.current = null
      setSuggesting(false)
    }
  }

  return <form className="position-editor-form" noValidate onSubmit={handleSubmit} aria-busy={saving}>
    <div className="position-editor-body">
      {error && <p ref={errorRef} tabIndex={-1} role="alert" className="position-editor-error">{error}</p>}
      {recovery}
      <fieldset disabled={saving} className="position-editor-fields">
        <section className="position-editor-section" aria-labelledby={`${id}-details`}>
          <SectionHeading number="1" id={`${id}-details`}>Position details</SectionHeading>
          <div className="position-editor-details">
            <div>
              <label htmlFor={`${id}-title`} className="position-editor-label">Position title <span>*</span></label>
              <input id={`${id}-title`} value={title} required maxLength={255} placeholder="e.g. Guest Services Intern"
                onChange={event => { setTitle(event.target.value); setError('') }} className="position-editor-input" />
            </div>
            <div>
              <label htmlFor={`${id}-slots`} className="position-editor-label">Available slots <span>*</span></label>
              <input id={`${id}-slots`} type="number" min={0} max={2147483647} step={1} value={slots} required
                aria-describedby={`${id}-slots-help`} onChange={event => { setSlots(event.target.value); setError('') }} className="position-editor-input" />
              <p id={`${id}-slots-help`} className="position-editor-help">All eligible programs share these slots. Use 0 to close capacity.</p>
            </div>
          </div>
          <div className="mt-3">
            <label htmlFor={`${id}-description`} className="position-editor-label">Position description</label>
            <textarea id={`${id}-description`} value={description} maxLength={2000} rows={4}
              aria-describedby={`${id}-description-help`} placeholder="Summarize the work an intern would do."
              onChange={event => { setDescription(event.target.value); setError('') }} className="position-editor-input" />
            <p id={`${id}-description-help`} className="position-editor-help">The description helps students understand the role and provides context for matching.</p>
          </div>
        </section>

        <section className="position-editor-section" aria-labelledby={`${id}-programs`}>
          <SectionHeading number="2" id={`${id}-programs`}>Program eligibility</SectionHeading>
          {fixedProgram ? <p className="position-editor-help">{initialData?.shared_institute
            ? `Shared ${initialData.shared_institute.code} opening. Changes apply in its other program views.`
            : programs.length > 1 ? `Shared opening: ${programs.map(row => row.name).join(', ')}` : `${fixedProgram.institute_code} · ${fixedProgram.name}`}</p>
            : scoped ? <PositionPrograms programs={programs} onToggle={toggleProgram} searchRef={programSearchRef} />
              : <div className="position-program-summary">
                <div>
                  <p className="position-program-name">Shared IC opening</p>
                  <p className="position-editor-help">Available to batches without a program assignment. Saving program eligibility replaces the shared skill requirements.</p>
                </div>
                <button type="button" className="position-program-configure" onClick={() => {
                  setScoped(true)
                  selectFramework(null, null)
                  requestAnimationFrame(() => programSearchRef.current?.focus())
                }}>Configure program eligibility<span aria-hidden="true"><ChevronRightIcon size={16} /></span></button>
              </div>}
        </section>

        <section className="position-editor-section" aria-labelledby={`${id}-skills`}>
          <SectionHeading number="3" id={`${id}-skills`}>Skill requirements</SectionHeading>
          {requirementsReadOnly ? <>
            <p className="position-editor-help">These requirements use another program’s skill set. They are preserved when saving. To change them, select that program if assigned, or contact an administrator.</p>
            <ul>{positionRequirementRows(initialData).map(row => <li key={row.category_id || row.name}>{row.name} ≥ {row.percentage}%</li>)}</ul>
          </> : <>
          {scoped && programs.length > 0 && <div className="space-y-2">
            {!fixedProgram && <label className="block position-editor-label">Requirement program
              <select className="position-editor-input" value={programId || ''} onChange={event => selectFramework(Number(event.target.value) || null, null)}>
                <option value="">Manual placement only</option>
                {programs.map(program => <option key={program.id} value={program.id}>{program.institute_code} · {program.name}</option>)}
              </select>
            </label>}
            <FrameworkSelect key={programId} programId={programId} value={frameworkId}
              onChange={value => { if (value !== frameworkId) selectFramework(programId, value) }} onAutoSelect={setAutomaticFrameworkId}
              help="Changing the skill set clears the minimum levels in this draft. Review and set them again before saving."
              earlierHelp="These levels apply to batches using these earlier skills. To recommend this position to batches using current skills, select the current set and review its minimum levels." />
            <p className="position-editor-help">{selectedCount
              ? 'Recommendations use the selected program and skill set. Other eligible batches can use manual placement.'
              : 'With no minimum levels selected, eligible batches can use this opening for manual placement.'}</p>
          </div>}
          <DataSection url={scoped ? catalogUrl : '/api/categories/'} layout="control" label="Loading skill requirements">
          <p className="position-editor-help position-editor-intro">Choose a minimum level. Leave unused skills as Not required.</p>
          <div className="position-editor-toolbar">
            <div className="position-editor-filters" role="group" aria-label="Filter skill requirements">
              <button type="button" aria-pressed={!selectedOnly} onClick={() => { setSelectedOnly(false); resetScroll() }}>All skills ({skills.length})</button>
              <button type="button" aria-pressed={selectedOnly} onClick={() => { setSelectedOnly(true); resetScroll() }}>Selected ({selectedCount})</button>
            </div>
            <div className="position-editor-search">
              <SearchIcon size={16} />
              <input ref={searchRef} type="search" aria-label="Find a skill" placeholder="Find a skill…" value={search}
                onKeyDown={event => { if (event.key === 'Enter') event.preventDefault() }}
                onChange={event => { setSearch(event.target.value); resetScroll() }} />
            </div>
          </div>
          <div className="position-editor-list" ref={listRef} role="region" aria-label="Skill requirements list" tabIndex={0}>
            <div className="position-editor-columns" aria-hidden="true"><span>Skill category</span><span>Minimum level</span></div>
            {visibleSkills.length ? <ul>
              {visibleSkills.map(category => <SkillRequirement key={category.id} category={category.name} value={reqs[category.id] ?? 0}
                onChange={value => {
                  // Clearing a selected row removes it from this view. Keep focus in
                  // the editor instead of letting it fall back to the inert page.
                  if (selectedOnly && value === 0) searchRef.current?.focus({ preventScroll: true })
                  setReqs(previous => ({ ...previous, [category.id]: value }))
                }} />)}
            </ul> : <div className="position-editor-empty">
              <p>{!skills.length ? 'No skill categories available.' : term ? 'No skills match your search.' : 'No skills selected yet.'}</p>
              <p className="position-editor-help">{!skills.length ? 'You can still save position details and tags.' : term ? 'Try another name or clear your search.' : 'Choose a minimum level from All skills to add a requirement.'}</p>
              {(term || selectedOnly) && <button type="button" onClick={() => { setSearch(''); setSelectedOnly(false); resetScroll(); searchRef.current?.focus() }}>Show all skills</button>}
            </div>}
          </div>
          <p className="position-editor-help" role="status">{visibleSkills.length} of {skills.length} skills shown · {selectedCount} selected</p>
          </DataSection>
          </>}
        </section>

        <section className="position-editor-section" aria-labelledby={`${id}-tags-heading`}>
          <div className="position-editor-tags-heading">
            <SectionHeading number="4" id={`${id}-tags-heading`}>Position tags <span className="position-editor-optional">Optional</span></SectionHeading>
            <button type="button" className="position-editor-suggest" disabled={requirementsReadOnly} aria-disabled={suggesting} onClick={handleSuggestTags}>
              <RefreshIcon size={14} />{suggesting ? 'Suggesting…' : 'Suggest / refresh tags'}
            </button>
          </div>
          <label htmlFor={`${id}-tags`} className="sr-only">Position tags</label>
          <textarea id={`${id}-tags`} value={tags} onChange={event => setTags(event.target.value)} rows={2} disabled={suggesting}
            aria-describedby={`${id}-tags-help`} placeholder="Enter relevant skills, activities or tools" className="position-editor-input" />
          <p id={`${id}-tags-help`} className="position-editor-help">Separate tags with commas. Suggestions are added to your draft.</p>
          {suggestionStatus && <p role="status" className="position-editor-help">{suggestionStatus}</p>}
        </section>
      </fieldset>
    </div>
    <footer className="position-editor-footer">
      <p className="position-editor-help">Save when you’re ready.</p>
      <div className="position-editor-actions">
        <button type="button" onClick={onClose} disabled={saving} className="position-editor-cancel">Cancel</button>
        <button type="submit" disabled={saving || suggesting || saveBlocked} className="position-editor-save">
          {saving ? 'Saving…' : mode === 'edit' ? 'Save Changes' : 'Add Position'}
        </button>
      </div>
    </footer>
  </form>
}
