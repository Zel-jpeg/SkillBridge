import { useRef, useState } from 'react'
import DialogShell from '../../components/DialogShell'
import { recommendationDisplay, isAssessmentLed, recommendationDetails } from '../../utils/recommendationResults'
import { PlacementIdentity } from './PlacementCollections'
import { available } from './boardModel'

export function BoardSort({ order, options, onClose, onApply }) {
  const [choice, setChoice] = useState(order)
  return <DialogShell title="Sort waiting students" description="Choose a sort order." size="placement" onClose={onClose}
    footer={<div className="pl-dialog-actions"><button className="pl-button" onClick={onClose}>Cancel</button>
      <button className="pl-button pl-primary" onClick={() => { onApply(choice); onClose() }}>Apply sort</button></div>}>
    <div className="pl-dialog-body ab-options">
      <div className="ab-pills" role="group" aria-label="Sort order">
        {options.map(label => <button key={label} aria-pressed={choice === label} onClick={() => setChoice(label)}>{label}</button>)}
      </div>
      <p className="pl-muted">Students without scores appear last in either match order.</p>
    </div>
  </DialogShell>
}

const labels = {
  assign: ['Review assignment', 'Confirm assignment'], transfer: ['Review transfer', 'Confirm transfer'],
  edit: ['Edit assignment', 'Save remarks'], remove: ['Return to Waiting?', 'Confirm removal'],
}
export function BoardReview({ review, stale, data, onClose, onTransfer, onRemove, onSaved }) {
  const { row, target, action, syncKey } = review
  const [title, confirm] = labels[action]
  const [remarks, setRemarks] = useState(action === 'remove' ? '' : row.remarks || '')
  const [failure, setFailure] = useState('')
  const [saving, setSaving] = useState(false)
  const pending = useRef(false)
  const best = row.alternatives?.[0]
  const evidence = row.alternatives?.find(item => item.position_id === target?.id)
  const busy = saving || data.mutating || data.syncing || data.refreshing
  const reason = action === 'remove'
  const edit = action === 'edit'
  async function submit() {
    if (pending.current || busy || stale) return
    pending.current = true
    setSaving(true)
    try {
      const result = await data.boardDecision({ action, student_id: row.student.id, batch_id: row.batch.id, remarks: remarks.trim(),
        ...(row.id && { placement_id: row.id, updated_at: row.updated_at }),
        ...(target && { position_id: target.id, sync_key: syncKey }) })
      if (result.ok) onSaved(result.data.placement)
      else {
        setFailure(result.message || 'Could not confirm the change. Review the current placement before retrying.')
        await data.refresh({ silentError: true })
      }
    } finally { pending.current = false; setSaving(false) }
  }
  return <DialogShell title={title} description="Review the student and position before saving." size="placement"
    onClose={() => { if (!pending.current) onClose() }} closeDisabled={saving}
    footer={<div className="pl-dialog-actions"><button className="pl-button" disabled={saving} onClick={onClose}>Cancel</button>
      <button className={reason ? 'pl-button pl-danger-solid' : 'pl-button pl-primary'}
        disabled={busy || stale || (reason && !remarks.trim())} onClick={submit}>{saving ? 'Saving…' : confirm}</button></div>}>
    <div className="pl-dialog-body ab-review">
      <PlacementIdentity student={row.student} batch={row.batch} />
      {row.position && <div><h3>Current position</h3><p>{row.position.title} · {row.company.name}</p></div>}
      {best && <div><h3>Top recommendation</h3><p>{best.position} · {best.company} · {recommendationDisplay(best)}</p></div>}
      {target && <>
        <div className="pl-target"><h3>{target.title}</h3><p>{target.company.name} · {available(target, row)} of {target.slots_available} open</p>
          {evidence && <p>Current recommendation · {recommendationDisplay(evidence)}</p>}</div>
        {!evidence && <p className="pl-notice">Manual decision. No current recommendation is shown for this opening. Check the student’s readiness before confirming.</p>}
        {evidence && isAssessmentLed(evidence) && !recommendationDetails(evidence).all_targets_met && <p className="pl-notice">Review unmet or unassessed requirements before confirming.</p>}
        {row.proposal && row.proposal.position_id !== target.id && <p className="pl-notice">This releases the suggestion at {row.proposal.company} · {row.proposal.position}.</p>}
        <p>{row.position ? 'The original slot stays approved until the transfer succeeds.' : 'Confirming approves this placement and uses one slot.'}</p>
      </>}
      {edit && <div className="ab-actions"><button className="pl-button" disabled={busy || stale} onClick={() => onTransfer(remarks)}>Transfer to another position</button>
        <button className="pl-button pl-danger" disabled={busy || stale} onClick={onRemove}>Return to Waiting</button></div>}
      {reason && <p>Removing this approval releases one slot. The original decision stays in history.</p>}
      <div><label htmlFor="board-remarks">{reason ? 'Reason for removal (required)' : 'Remarks'}</label>
        <textarea id="board-remarks" rows={3} value={remarks} disabled={saving} onChange={event => setRemarks(event.target.value)} /></div>
      {!saving && (stale || failure) && <p role="alert" className="pl-error">{failure || 'This review is out of date. Close and review the latest board.'}</p>}
    </div>
  </DialogShell>
}
