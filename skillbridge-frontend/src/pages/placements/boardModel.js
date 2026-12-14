import { recommendationValue } from '../../utils/recommendationResults.js'

export const statuses = ['All', 'No suggestion', 'No match', 'Top match full', 'No open slots', 'Suggested', 'No eligible position', 'Profile required']
export const sorts = ['Highest match', 'Lowest match', 'Name A–Z']
export const studentDefaults = { batch: '', program: '', status: 'All' }
export const openingDefaults = { area: '', availability: '' }

export function accepts(position, batch) {
  if (!batch) return false
  if (batch.program_id == null) return !position.eligibility_configured
  return position.eligibility_configured && position.eligible_programs.some(program =>
    program.id === batch.program_id && program.is_active)
}

export function available(position, row) {
  const ownHold = row?.proposal?.position_id === position.id ? 1 : 0
  return Math.max(0, position.remaining_slots - position.held + ownHold)
}

export function blocked(position, row) {
  if (row?.position?.id === position.id) return 'Current position'
  if (row?.profile_review_required) return 'Profile confirmation required'
  if (row && !accepts(position, row.batch)) return 'Outside this program'
  if (!position.remaining_slots) return 'Full'
  return available(position, row) ? '' : 'All remaining slots held'
}

// Keep ranking and eligibility separate. A manual opening need not have a score.
export function queueRows(students, positions) {
  const byId = new Map(positions.map(p => [p.id, p]))
  const byProgram = new Map()
  return students.map(row => {
    const { batch, alternatives, proposal, profile_review_required: profile } = row
    const key = batch.program_id
    if (!byProgram.has(key)) {
      const eligible = positions.filter(p => accepts(p, batch))
      byProgram.set(key, { count: eligible.length, anyOpen: eligible.some(p => available(p)) })
    }
    const { count, anyOpen } = byProgram.get(key)
    const best = alternatives[0]
    const top = byId.get(best?.position_id)
    const held = byId.get(proposal?.position_id)
    const full = count > 0 && !anyOpen && !(held && accepts(held, batch) && available(held, row))
    const flags = {
      All: true, Suggested: !!proposal, 'No suggestion': !proposal, 'No match': !best && !profile,
      'Top match full': !!top && !available(top, row), 'No open slots': full,
      'No eligible position': !count, 'Profile required': !!profile,
    }
    const reason = profile ? 'Profile confirmation required' : !count ? 'No eligible position' : full ? 'No open slots' : ''
    return { ...row, flags, reason, best, score: best ? recommendationValue(best) : null }
  })
}

export function sortQueue(rows, order) {
  return [...rows].sort((a, b) => {
    const tie = a.student.id - b.student.id
    if (order === sorts[2]) return a.student.name.localeCompare(b.student.name) || tie
    if ((a.score == null) !== (b.score == null)) return a.score == null ? 1 : -1
    return (order === sorts[0] ? b.score - a.score : a.score - b.score) || tie
  })
}
