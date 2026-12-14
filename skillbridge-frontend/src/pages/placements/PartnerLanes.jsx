import { useEffect, useRef, useState } from 'react'
import CompanyImage from '../../components/CompanyImage'
import GroupedFilterPanel from '../../components/GroupedFilterPanel'
import { SearchIcon, PinIcon } from '../../components/Icons'
import { PlacementIdentity } from './PlacementCollections'
import { available, blocked } from './boardModel'

export function BoardSearch({ label, query, onChange, panel }) {
  return <div className="ab-tools">
    <label className="ab-search"><SearchIcon size={15} /><input type="search" aria-label={label} placeholder={label} value={query} onChange={event => onChange(event.target.value)} /></label>
    <GroupedFilterPanel {...panel} dialogLabel={panel.title} clearInHeader applyLabel="Apply filters" />
  </div>
}

export default function PartnerLanes({ companies, selected, dragging, onDrag, review, edit, address, search, onReset }) {
  const strip = useRef(null)
  const pan = useRef(null)
  const [range, setRange] = useState([0, 0])
  const [closed, setClosed] = useState([])
  const total = companies.length
  useEffect(() => {
    const el = strip.current
    function update() {
      const first = el.firstElementChild
      const step = first?.offsetWidth + 12
      const start = total ? Math.round(el.scrollLeft / step) + 1 : 0
      const end = el.scrollLeft + el.clientWidth >= el.scrollWidth - 2 ? total : Math.min(total, start + Math.max(1, Math.round(el.clientWidth / step)) - 1)
      setRange(old => old[0] === start && old[1] === end ? old : [start, end])
    }
    function wheel(event) {
      if (event.ctrlKey || event.altKey || event.shiftKey || Math.abs(event.deltaX) >= Math.abs(event.deltaY)) return
      const before = el.scrollLeft
      el.scrollLeft += event.deltaY * (event.deltaMode === 1 ? 20 : event.deltaMode === 2 ? el.clientWidth : 1)
      if (before !== el.scrollLeft) event.preventDefault()
    }
    const resize = new ResizeObserver(update)
    resize.observe(el)
    el.addEventListener('scroll', update)
    el.addEventListener('wheel', wheel, { passive: false })
    update()
    return () => {
      resize.disconnect()
      el.removeEventListener('scroll', update)
      el.removeEventListener('wheel', wheel)
    }
  }, [total])
  function slide(direction) {
    const el = strip.current
    el.scrollBy({ left: direction * (el.firstElementChild.offsetWidth + 12) })
  }
  function panStart(e) {
    if (e.pointerType !== 'mouse' || e.button || e.target === strip.current || e.target.closest('button,.ab-assigned,input')) return
    const el = strip.current
    pan.current = { x: e.clientX + el.scrollLeft, y: e.clientY + el.scrollTop }
    el.setPointerCapture(e.pointerId)
  }
  function panMove(e) {
    if (pan.current && e.currentTarget.hasPointerCapture(e.pointerId)) {
      e.currentTarget.scrollTo(pan.current.x - e.clientX, pan.current.y - e.clientY)
    }
  }
  return <div className="ab-partners">
    <div className="ab-rail-tools">
      <BoardSearch {...search} label="Partner or position" />
      <span aria-live="polite">{total ? range[0] + '–' + range[1] + ' of ' + total : '0 partners'}</span>
      <button className="pl-button" disabled={range[0] <= 1} aria-label="Previous partners" onClick={() => slide(-1)}>‹</button>
      <button className="pl-button" disabled={range[1] >= total} aria-label="Next partners" onClick={() => slide(1)}>›</button>
    </div>
    <div ref={strip} className="ab-strip" role="region" aria-label="Partner positions" tabIndex={0}
      onPointerDown={panStart} onPointerMove={panMove} onLostPointerCapture={() => { pan.current = null }}
      onKeyDown={e => {
        if (e.target !== e.currentTarget || !total) return
        if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') slide(e.key === 'ArrowLeft' ? -1 : 1)
        else if (e.key === 'Home' || e.key === 'End') e.currentTarget.scrollLeft = e.key === 'Home' ? 0 : e.currentTarget.scrollWidth
        else return
        e.preventDefault()
      }}>
      {!total && <div className="pl-empty">No matching partners. <button className="pl-button" onClick={onReset}>Clear filters</button></div>}
      {companies.map(company => {
        const collapsed = closed.includes(company.id)
        const open = company.positions.reduce((n, p) => n + (blocked(p, selected) ? 0 : available(p, selected)), 0)
        return <section key={company.id} className="ab-lane">
          <button className="ab-company" aria-expanded={!collapsed} onClick={() => setClosed(collapsed ? closed.filter(id => id !== company.id) : [...closed, company.id])}>
            <CompanyImage name={company.name} imageUrl={company.image_url} />
            <span><strong>{company.name}</strong><small><PinIcon size={13} />{address(company.address) || 'Location unavailable'} · {open} open</small></span>
            <b>{company.positions.length}</b><span aria-hidden="true">{collapsed ? '›' : '⌄'}</span>
          </button>
          {!collapsed && company.positions.map(p => {
            const lock = blocked(p, selected)
            const recommended = selected?.best?.position_id === p.id
            return <article key={p.id} tabIndex={-1} data-position={p.id} className="ab-opening" data-eligible={!!dragging && !lock}>
              <div className="ab-meta"><span className={lock ? 'ab-muted' : 'ab-label'}>{available(p, selected)} of {p.slots_available} open</span>
                <span>{p.eligible_programs?.filter(item => item.is_active).map(item => item.code).join(' / ') || (p.eligibility_configured ? 'No active programs' : 'Shared IC')}</span></div>
              <h3>{p.title}</h3>
              <div className="ab-track" aria-hidden="true"><div style={{ width: p.approved_count / (p.slots_available || 1) * 100 + '%' }} /><div style={{ width: p.held / (p.slots_available || 1) * 100 + '%' }} /></div>
              <p>{p.approved_count} approved · {p.held} held{selected?.proposal?.position_id === p.id ? ' (includes your selection)' : ''}</p>
              {recommended && <strong className="ab-recommended">★ Top recommendation</strong>}
              {p.assigned.map(row => <div className="ab-assigned" key={row.id} data-movable={!!row.batch}
                onPointerDown={e => onDrag(e, row)}>
                <PlacementIdentity student={row.student} batch={row.batch} />
                {row.batch ? <button className="pl-button" aria-label={'Edit ' + row.student.name} onClick={() => edit(row)}>Edit</button> : <span>Legacy approval</span>}
              </div>)}
              <button className="ab-target" disabled={!!lock || !selected} onClick={() => review(p)}>
                {lock || (dragging ? 'Drop to review' : selected ? selected.position ? 'Review transfer' : 'Review assignment' : '+ Drop student here')}
              </button>
            </article>
          })}
        </section>
      })}
    </div>
  </div>
}
