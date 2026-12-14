import { useEffect, useState } from 'react'
import { useApi } from '../../hooks/useApi'
import DataSection from '../DataSection'
import Pagination from '../Pagination'
import InstituteSkillPicker from './InstituteSkillPicker'
import { organizationField as field } from '../admin/organizationUi'

export default function FrameworkSelect({ programId, value, onChange, onAutoSelect = onChange, disabled = false,
  help = disabled ? 'This batch keeps the skills already used for its assessments and results.'
    : 'Use current program skills for new work. Changing the selection clears draft category assignments.',
  earlierHelp, compact = false, reuse }) {
  const [page, setPage] = useState(1)
  const base = programId ? `/api/management/programs/${programId}/frameworks/` : null
  const url = base ? `${base}?status=active&page=${page}&page_size=8` : null
  const { data } = useApi(url)
  const { data: firstPage } = useApi(base && page > 1 ? `${base}?status=active&page=1&page_size=8` : null)
  const current = (page === 1 ? data : firstPage)?.results[0]
  const currentId = current?.id
  const { data: versions } = useApi(base && !value && !disabled ? `${base}?status=all&page_size=1` : null)
  const starter = !value && versions?.count === 0
  const empty = !value && current?.category_count === 0
  const canReuse = reuse && !disabled && (starter || empty || (value && value === currentId && reuse.framework?.id === value))
  const listed = data?.results.some(row => row.id === value)
  const { data: saved } = useApi(base && value && data && !listed ? `${base}${value}/` : null)
  const candidate = versions?.count === 1 ? versions.results[0] : null
  const automaticId = !value && !disabled && candidate?.is_active && candidate.category_count > 0 ? candidate.id : null
  const showVersions = (data?.count ?? 0) + Number(Boolean(saved && !saved.is_active)) > 1
  function optionLabel(row, savedOption = false) {
    const current = row.id === currentId
    if (compact) {
      const version = showVersions ? ` · Version ${row.version}` : ''
      return `${row.name}${version} · ${current ? 'Current' : savedOption ? 'Saved' : 'Earlier'}`
    }
    return `${current ? 'Current' : savedOption ? 'Saved' : 'Earlier'} program skills · ${row.name} · v${row.version}`
  }
  useEffect(() => {
    if (automaticId) onAutoSelect(automaticId)
  }, [automaticId, onAutoSelect])
  if (!programId) return null
  return <DataSection url={url} layout="control"><div className="space-y-3 text-xs">
    <div className="flex flex-wrap items-end gap-x-4 gap-y-1">
      <label className="min-w-0 flex-1 basis-60 space-y-2 font-semibold">{compact ? 'Skill set' : 'Program skill set'}
        <select aria-label="Program skill set" className={compact ? `${field} min-h-11 cursor-pointer disabled:cursor-default` : field} value={value || ''} disabled={disabled} onChange={event => onChange(event.target.value ? Number(event.target.value) : null)}>
          <option value="">Choose a skill set</option>
          {data?.results.map(row => <option key={row.id} value={row.id} disabled={row.category_count === 0}>
            {optionLabel(row)}
          </option>)}
          {value && !listed && <option value={value}>{saved?.id === value
            ? optionLabel(saved, true)
            : `Saved program skills #${value}`}</option>}
        </select>
      </label>
      {canReuse && <InstituteSkillPicker programId={programId} framework={empty ? current : reuse.framework}
        categories={reuse.categories} onSaved={result => { setPage(1); reuse.onSaved(result) }} />}
    </div>
    {data && <Pagination total={data.count} page={data.page} pageSize={data.page_size} onPage={setPage} />}
    {data?.count === 0 && !value && <p>{canReuse ? 'Reuse institute skills to create the first skill set, or add skills in Skill taxonomy.' : 'Add and review skills for this program in Skill taxonomy first.'}</p>}
    {reuse && currentId && value !== currentId && !empty && <p>Choose the current skill set to reuse institute skills.</p>}
    {help && <p className="text-gray-600 dark:text-gray-300">{help}</p>}
    {earlierHelp && value && currentId && value !== currentId && <p className="text-amber-800 dark:text-amber-300">{earlierHelp}</p>}
  </div></DataSection>
}
