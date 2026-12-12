import { useId, useState } from 'react'
import { useApi } from '../../hooks/useApi'
import DataSection from '../DataSection'
import { SearchIcon, XIcon } from '../Icons'
import Pagination from '../Pagination'

export default function PositionPrograms({ programs, onToggle, searchRef }) {
  const searchId = useId()
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(1)
  const url = `/api/management/programs/?status=active&page=${page}&page_size=8&search=${encodeURIComponent(search)}`
  const { data } = useApi(url)
  const selected = new Set(programs.map(program => program.id))

  return <div className="position-program-picker">
    <div className="position-program-picker-header">
      <label htmlFor={searchId} className="position-editor-label">Find an eligible program</label>
      <p role="status" className="position-program-count">{programs.length} selected<span className="sr-only">.</span></p>
    </div>
    <div className="position-editor-search position-program-search">
      <span aria-hidden="true"><SearchIcon size={16} /></span>
      <input id={searchId} ref={searchRef} type="search" placeholder="Search by program or institute…" value={search}
        onKeyDown={event => { if (event.key === 'Enter') event.preventDefault() }}
        onChange={event => { setSearch(event.target.value); setPage(1) }} />
    </div>
    {programs.length > 0 && <ul className="position-program-chips" aria-label="Selected programs">
      {programs.map(program => <li key={program.id}>
        <button type="button" onClick={() => { onToggle(program); searchRef.current?.focus() }} aria-label={`Remove ${program.institute_code} ${program.name}`}>
          <span>{program.institute_code} · {program.code}</span><span aria-hidden="true"><XIcon size={14} /></span>
        </button>
      </li>)}
    </ul>}
    <DataSection url={url} layout="control" count={2} label="Loading eligible programs">
      {data?.results.length > 0 && <ul className="position-program-options" aria-label="Available programs">
        {data.results.map(program => <li key={program.id}>
          <label className="position-program-option">
            <input type="checkbox" aria-label={`${program.institute_code} · ${program.name}`}
              checked={selected.has(program.id)} onChange={() => onToggle(program)} />
            <span>
              <span className="position-program-name">{program.name}</span>
              <span className="position-program-code">{program.institute_code} · {program.code}</span>
            </span>
          </label>
        </li>)}
      </ul>}
      {data?.count === 0 && <p className="position-editor-empty">{search.trim() ? 'No active programs match this search.' : 'No active programs available.'}</p>}
      {data && <Pagination page={data.page} total={data.count} pageSize={8} onPage={setPage} />}
    </DataSection>
    {programs.length === 0 && <p className="position-editor-help position-program-empty-note">Saving with no selected programs closes this opening to new placements.</p>}
  </div>
}
