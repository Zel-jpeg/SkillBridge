import assert from 'node:assert/strict'
import test from 'node:test'
import { accepts, available, blocked, queueRows, sortQueue, sorts } from './boardModel.js'

const batch = { program_id: 1 }
const shared = { id: 1, eligibility_configured: true, eligible_programs: [{ id: 1, is_active: true }, { id: 2, is_active: true }], remaining_slots: 1, held: 1 }
const open = { ...shared, id: 2, held: 0 }
const row = (id, score, proposal) => ({ student: { id, name: 'Student ' + id }, batch, proposal,
  alternatives: score == null ? [] : [{ position_id: 1, match_score: score }] })

test('shared slots exclude other holds, with an exception for the student’s own reservation', () => {
  const own = row(1, 70, { position_id: 1 })
  assert.equal(available(shared, own), 1)
  assert.equal(available(shared, row(2, 80)), 0)
  assert.equal(blocked(shared, own), '')
  assert.equal(blocked(open, { ...own, profile_review_required: true }), 'Profile confirmation required')
  assert.equal(accepts(shared, { program_id: 2 }), true)
  assert.equal(accepts(shared, { program_id: 3 }), false)
  assert.equal(accepts(shared, { program_id: null }), false)
  assert.equal(accepts({ eligibility_configured: false }, { program_id: null }), true)
})

test('full top match, no open slots, no match and no eligible position remain distinct', () => {
  const [first, second, third] = queueRows([row(1, 88), row(2), { ...row(3), batch: { program_id: 3 } }], [shared, open])
  assert.ok(first.flags['Top match full'] && first.flags['No suggestion'])
  assert.ok(!first.flags['No open slots'])
  assert.ok(second.flags['No match'] && !second.reason)
  assert.ok(third.flags['No eligible position'] && !third.flags['No open slots'])
  assert.equal(queueRows([row(1, 88)], [shared])[0].reason, 'No open slots')
})

test('score order is global, stable, preserves zero and sorts missing scores last', () => {
  const rows = queueRows([row(2, 0), row(3), row(1, 0), row(4, 80)], [shared, open])
  assert.deepEqual(sortQueue(rows, sorts[0]).map(r => r.student.id), [4, 1, 2, 3])
  assert.deepEqual(sortQueue(rows, sorts[1]).map(r => r.student.id), [1, 2, 4, 3])
})
