import test from 'node:test'
import assert from 'node:assert/strict'
import { validateApiResponse } from '../api/responseContract.js'
import { issue, reviewItem, changeLabel, receipt } from './partnerAvailability.js'

const row = { id: 2, partner_id: 1, title: 'Records', partner: 'Office', revision: 'a'.repeat(64), programs: ['A', 'B'],
  approved: 2, suggested: 1, slots: 4, remaining: 2, available: 1, archived: false, partner_archived: false,
  can_edit: true, can_archive: true, confirmed_at: null, needs_review: true }
const update = value => ({ row, action: 'update', value })

test('total edits protect approvals and keep zero distinct from blank', () => {
  for (const value of ['', '-1', '1', '1.1', '2e3', '2147483648']) assert.ok(issue(update(value)))
  assert.equal(issue(update('2')), '')
  assert.equal(issue({ ...update('0'), row: { ...row, approved: 0 } }), '')
  assert.ok(issue({ row, action: 'archive' }))
  assert.ok(issue({ row, action: 'restore' }))
  assert.ok(issue({ row: { ...row, partner_archived: true }, action: 'keep' }))
})

test('rechecking a changed total preserves the typed value and uses the reviewed revision', () => {
  const item = update('4')
  assert.deepEqual(reviewItem(item), { id: 2, revision: row.revision, action: 'keep' })
  const newer = { ...item, row: { ...row, revision: 'b'.repeat(64), slots: 8 } }
  assert.equal(changeLabel(newer), 'Change total from 8 to 4')
  assert.deepEqual(reviewItem(newer), { id: 2, revision: newer.row.revision, action: 'update', slots: 4 })
  assert.match(receipt([reviewItem(item), reviewItem(newer)]), /1 kept, 1 changed/)
})

test('reject invalid counts, incomplete office data and missing review revisions', () => {
  const check = (url, data) => validateApiResponse({ config: { url }, status: 200, data })
  const page = current => check('/api/management/programs/5/availability/', {
    page: 1, count: 1, page_size: 8, program: 'A', results: [current] })
  page(row)
  assert.throws(() => page({ ...row, revision: null }))
  assert.throws(() => page({ ...row, available: -1 }))
  for (const url of ['/api/admin/partners/1/office/', '/api/management/programs/5/partners/1/office/']) {
    check(url, { office_email: null, office_phone: '01234567', revision: row.revision })
    assert.throws(() => check(url, { revision: row.revision }))
  }
})
