import test from 'node:test'
import assert from 'node:assert/strict'
import { validateApiResponse } from './responseContract.js'
import { requestErrorMessage, sanitizeApiError } from './requestErrors.js'

test('dashboard accepts only its admin projection and rejects wrong-view or malformed cached evidence', () => {
  const config = { method: 'get', url: '/api/management/analytics/?view=dashboard' }
  const row = { id: 1, batch_id: 2, batch: 'Synthetic batch', name: 'Synthetic student', school_id: '', course: '', reasons: [],
    required_complete: false, awaiting_review: false, placement_status: 'unplaced', batch_status: 'active',
    competency_locked: true, recommendations_locked: true, institute_id: null, program_id: null,
    detail_url: '/api/instructor/batches/2/students/?student_id=1', combined_category_scores: [], top_recommendations: [] }
  const data = { view: 'dashboard', role: 'admin', generated_at: '2026-11-10T00:00:00Z',
    scope: { batch_ids: [2] }, options: { batches: [] }, skills: [], students: [row],
    summary: { students: 1, required_complete: 0, approved: 0, unplaced: 1, awaiting_review: 0, needs_followup: 0, slots_remaining: 0 },
    dashboard_attention: { retake_scopes: [], batches_without_required: [] } }
  assert.doesNotThrow(() => validateApiResponse({ config, status: 200, data }))
  for (const bad of [{ ...data, role: 'instructor' }, { ...data, view: 'overview' },
    { ...data, students: [{ ...row, combined_category_scores: null }] },
    { ...data, students: [{ ...row, detail_url: '/api/admin/users/' }] },
    { ...data, students: [{ ...row, combined_category_scores: [{ category_id: 1, category: 'Test', percentage: 101 }] }] }]) {
    assert.throws(() => validateApiResponse({ config, status: 200, data: bad }))
  }
})

test('scoped assistance rejects foreign framework, malformed vocabulary and invented match envelopes', () => {
  const shared = { method: 'saved-framework-tfidf-v1', framework_id: 7, framework_digest: 'c'.repeat(64) }
  const category = { id: 8, name: 'Saved knowledge', similarity: 0.6 }
  const matched = { ...shared, status: 'matched', suggested_category: category, candidates: [category] }
  const config = { method: 'post', url: '/api/management/programs/3/frameworks/7/assist/category/' }
  assert.doesNotThrow(() => validateApiResponse({ config, status: 200, data: matched }))
  for (const url of [config.url, '/api/categories/assist/import/']) {
    const validate = results => validateApiResponse({ config: { ...config, url }, status: 200, data: { ...shared, results } })
    assert.doesNotThrow(() => validate([matched, { status: 'no_match', suggested_category: null, candidates: [] }]))
    assert.throws(() => validate([matched, { ...matched, candidates: [] }]))
    assert.throws(() => validate(Array(51).fill(matched)))
  }
  for (const data of [{ ...matched, framework_id: 9 }, { ...matched, candidates: [] }, { ...matched, status: 'ambiguous' },
    { ...matched, suggested_category: { ...category, similarity: 9 } }]) {
    assert.throws(() => validateApiResponse({ config, status: 200, data }))
  }
  const tags = { ...shared, status: 'suggestions', suggested_tags: ['Saved vocabulary'], source_category: category, source: 'saved_exact_name' }
  config.url = config.url.replace('/category/', '/tags/')
  assert.doesNotThrow(() => validateApiResponse({ config, status: 200, data: tags }))
  for (const data of [{ ...tags, suggested_tags: [false] }, { ...tags, suggested_tags: ['x'.repeat(81)] },
    { ...tags, source_category: null }, { ...tags, status: 'no_suggestions' }]) {
    assert.throws(() => validateApiResponse({ config, status: 200, data }))
  }
  assert.throws(() => validateApiResponse({ config, status: 200, data: {} }), error => error.userMessage === 'The server returned invalid data. Please retry.')
})

test('competency pages reject malformed definition flags, tags and program identities before caching', () => {
  const program = { id: 3, institute_id: 1, code: 'ANY', name: 'Any Degree', institute_name: 'Any Institute', institute_code: 'ANY', is_active: true }
  const framework = { id: 7, program_id: 3, version: 1, program, name: 'Knowledge', description: 'Defined scope', is_active: true, locked: false, can_edit: true, can_manage: true, category_count: 1, digest: 'a'.repeat(64) }
  const category = { id: 8, framework_id: 7, name: 'Shared', description: 'Defined knowledge', tags: ['Manual'], can_edit: true, digest: 'b'.repeat(64) }
  const authoring = { framework, categories: [category] }
  const reuse = data => validateApiResponse({ config: { method: 'post', url: '/api/management/programs/3/frameworks/reuse/' }, status: 201, data })
  assert.doesNotThrow(() => reuse({ framework, category_map: { 8: 21 } }))
  assert.throws(() => reuse({ framework, category_map: { 8: null } }))
  assert.throws(() => reuse({ framework: { ...framework, program: { ...program, id: 4 }, program_id: 4 }, category_map: {} }))
  assert.throws(() => reuse({ framework, category_map: [] }))
  const authoringConfig = { method: 'get', url: '/api/management/programs/3/frameworks/7/authoring/' }
  assert.doesNotThrow(() => validateApiResponse({ config: authoringConfig, status: 200, data: authoring }))
  assert.throws(() => validateApiResponse({ config: authoringConfig, status: 200, data: { ...authoring, categories: [{ ...category, framework_id: 9 }] } }))
  for (const [url, row, bad] of [
    ['/api/management/competency-programs/', program, { ...program, is_active: 'true' }],
    ['/api/management/programs/3/frameworks/', framework, { ...framework, program_id: 9 }],
    ['/api/management/programs/3/frameworks/7/categories/', category, { ...category, tags: {} }],
  ]) {
    const config = { method: 'get', url }
    const page = results => ({ count: 1, page: 1, page_size: 8, results })
    assert.doesNotThrow(() => validateApiResponse({ config, status: 200, data: page([row]) }))
    assert.throws(() => validateApiResponse({ config, status: 200, data: page([bad]) }))
    assert.throws(() => validateApiResponse({ config, status: 200, data: [] }))
    if (!url.includes('/competency-programs/')) assert.doesNotThrow(() => validateApiResponse({ config: { method: 'post', url }, status: 201, data: row }))
  }
})

test('assignment lists and grants require explicit current access flags and valid parent IDs', () => {
  const row = { id: 1, instructor_id: 2, program_id: 3, institute_id: 4, name: 'Synthetic', email: 'synthetic@example.invalid', is_active: true, effective: true }
  const config = { method: 'post', url: '/api/admin/institutes/4/programs/3/instructors/' }
  assert.doesNotThrow(() => validateApiResponse({ data: row, config, status: 201 }))
  for (const data of [{ ...row, effective: 'true' }, { ...row, instructor_id: null }, {}]) assert.throws(() => validateApiResponse({ data, config, status: 201 }))
  const list = { count: 1, page: 1, page_size: 8, results: [row] }
  assert.doesNotThrow(() => validateApiResponse({ data: list, config: { ...config, method: 'get' }, status: 200 }))
  assert.throws(() => validateApiResponse({ data: { ...list, page: 3 }, config: { ...config, method: 'get' }, status: 200 }))
})

test('organization catalog rejects malformed success envelopes before they reach the cache', () => {
  const config = { method: 'get', url: '/api/admin/institutes/' }
  const row = { id: 1, code: 'EX', name: 'Example', description: '', is_active: true, program_count: 0 }
  const data = { count: 1, page: 1, page_size: 8, results: [row] }
  assert.doesNotThrow(() => validateApiResponse({ data, config, status: 200 }))
  for (const bad of [{ ...data, count: -1 }, { ...data, page: 2 }, { ...data, results: [{}] }, { ...data, results: [{ ...row, is_active: 'true' }] }]) {
    assert.throws(() => validateApiResponse({ data: bad, config, status: 200 }))
  }
  const program = { ...row, institute_id: 1, aliases: ['Example degree'] }
  const programConfig = { method: 'post', url: '/api/admin/institutes/1/programs/' }
  assert.doesNotThrow(() => validateApiResponse({ data: program, config: programConfig, status: 201 }))
  assert.throws(() => validateApiResponse({ data: { ...program, aliases: [1] }, config: programConfig, status: 201 }))
})

test('enrollment responses must confirm saved rows and accurate counts before showing success', () => {
  const config = { method: 'post', url: '/api/instructor/batches/2/enroll/' }
  for (const data of [{}, { rows: [], summary: { total: 0, ready: 0, enrolled: 1, notifications_queued: 1 } }]) {
    assert.throws(() => validateApiResponse({ data, config, status: 200 }))
  }
  const data = { rows: [{ name: 'Synthetic Student', email: 'synthetic@example.invalid', status: 'enrolled' }],
    summary: { total: 1, ready: 0, enrolled: 1, notifications_queued: 1 } }
  assert.doesNotThrow(() => validateApiResponse({ data, config, status: 200 }))
  assert.throws(() => validateApiResponse({ data, config: { ...config, url: `${config.url}preview/` }, status: 200 }))
})

test('email history rejects malformed recipients and unconfirmed email commands', () => {
  const config = { method: 'get', url: '/api/instructor/batches/4/emails/' }
  const data = { batch: { id: 4, status: 'active' }, rows: [], review_token: 'reviewed', service: { worker_recent: false } }
  assert.doesNotThrow(() => validateApiResponse({ data, config, status: 200 }))
  assert.throws(() => validateApiResponse({ data: { ...data, service: { ...data.service, waiting_count: -1 } }, config, status: 200 }))
  assert.throws(() => validateApiResponse({ data: { ...data, service: { ...data.service, diagnostics: { worker_recent: 'yes' } } }, config, status: 200 }))
  for (const row of [{ student_id: 3, history: [] }, { student_id: 3, enrollment_id: 2, name: 'Synthetic', email: 'student@example.invalid', eligible: true, status: 'delivered', label: 'Delivered', notice: null, history: [{}] }]) {
    assert.throws(() => validateApiResponse({ data: { ...data, rows: [row] }, config, status: 200 }))
  }
  assert.throws(() => validateApiResponse({ data: { changed: true }, config: { ...config, method: 'post' }, status: 200 }))
  const recipient = { student_id: 3, enrollment_id: 2, name: 'Synthetic', email: 'student@example.invalid', eligible: true, status: 'history_unavailable', label: 'History unavailable', notice: null, history: [] }
  for (const photo_url of [undefined, null, '', 'https://images.example.invalid/synthetic.webp']) {
    assert.doesNotThrow(() => validateApiResponse({ data: { ...data, rows: [{ ...recipient, photo_url }] }, config, status: 200 }))
  }
  assert.throws(() => validateApiResponse({ data: { ...data, rows: [{ ...recipient, photo_url: {} }] }, config, status: 200 }))
  assert.doesNotThrow(() => validateApiResponse({ data: { changed: 1, skipped: 0, request_id: 'confirmed' }, config: { ...config, method: 'post' }, status: 200 }))
})

test('retake request and review mutations must confirm their saved state', () => {
  const requestConfig = { method: 'post', url: '/api/assessments/2/retake-request/' }
  const reviewConfig = { method: 'post', url: '/api/assessments/2/retake-requests/3/review/' }
  for (const config of [requestConfig, reviewConfig]) {
    assert.throws(() => validateApiResponse({ data: {}, config, status: 200 }))
  }
  assert.doesNotThrow(() => validateApiResponse({ data: { request: { request_id: 'confirmed', status: 'pending' } }, config: requestConfig, status: 201 }))
  assert.doesNotThrow(() => validateApiResponse({ data: { request: { status: 'approved' }, retake_allowed: true }, config: reviewConfig, status: 200 }))
})

test('student recovery endpoints reject malformed reads before caching', () => {
  const configs = [{ url: '/api/instructor/batches/4/unenrolled/', method: 'get' }, { url: '/api/admin/users/3/history/', method: 'get' }]
  for (const config of configs) assert.throws(() => validateApiResponse({ data: { students: 'bad', records: {} }, status: 200, config }))
  assert.doesNotThrow(() => validateApiResponse({ data: { batch: { id: 4 }, students: [] }, status: 200, config: configs[0] }))
  assert.doesNotThrow(() => validateApiResponse({ data: { student_id: 3, read_only: true, records: [] }, status: 200, config: configs[1] }))
})

test('archive and restore require a confirmed lifecycle state before publishing success', () => {
  for (const action of ['archive', 'restore']) {
    const config = { url: `/api/instructor/assessments/3/${action}/`, method: 'post' }
    const data = { id: 3, is_archived: action === 'archive', archived_at: action === 'archive' ? '2026-10-25T03:00:00Z' : null }
    assert.equal(validateApiResponse({ data, config, status: 200 }).data, data)
    for (const invalid of [{ id: 3 }, { ...data, is_archived: 'true' }, { id: 3, is_archived: true, archived_at: 'invalid' }]) {
      assert.throws(() => validateApiResponse({ data: invalid, config, status: 200 }), { code: 'ERR_BAD_RESPONSE' })
    }
  }
})

test('shared draft envelopes are validated before rendering or confirming a save', () => {
  const data = { revision: 0, generated: false, stale: false, proposed_counts: {}, students: [] }
  for (const method of ['get', 'post']) {
    const config = { url: '/api/placements/draft/', method }
    assert.equal(validateApiResponse({ data, config, status: 200 }).data, data)
    assert.throws(() => validateApiResponse({ data: { ...data, students: {} }, config, status: 200 }), { code: 'ERR_BAD_RESPONSE' })
  }
})

test('admin ownership choices, action history and batch mutation envelopes reject malformed data', () => {
  const cases = [
    ['/api/admin/batch-instructors/', 'get', {}, [{ id: 2, name: 'Synthetic Instructor' }]],
    ['/api/admin/management-actions/?batch_id=3', 'get', { count: 2, results: {} }, { count: 1, results: [{ id: 1, action: 'batch.create', actor_name: 'Synthetic Admin' }] }],
    ['/api/admin/batches/3/', 'patch', { id: 3, name: 'Batch', instructor_id: null }, { id: 3, name: 'Batch', instructor_id: 2 }],
  ]
  for (const [url, method, invalid, valid] of cases) {
    assert.throws(() => validateApiResponse({ data: invalid, status: 200, config: { url, method } }), { code: 'ERR_BAD_RESPONSE' })
    const response = { data: valid, status: 200, config: { url, method } }
    assert.equal(validateApiResponse(response), response)
  }
})

test('invalid collection/profile/results responses are rejected before publication; downloads remain usable', () => {
  for (const [url, data] of [['/api/categories/', {}], ['/api/students/me/', []],
    ['/api/student/results/combined/', { recommendations_locked: false, recommendations: {}, combined_category_scores: [] }],
    ['/api/admin/companies/', [{ id: 1, name: 'Company', positions: null }]], ['/api/unmapped/', '<html>bad proxy</html>']]) {
    assert.throws(() => validateApiResponse({ data, status: 200, config: { url } }), { code: 'ERR_BAD_RESPONSE' })
  }
  const download = { data: 'csv bytes', status: 200, config: { responseType: 'blob' } }
  assert.equal(validateApiResponse(download), download)
  const valid = { data: { recommendations_locked: true, recommendations: [], combined_category_scores: [] },
    status: 200, config: { url: '/api/student/results/combined/' } }
  assert.equal(validateApiResponse(valid), valid)
  const users = { data: { students: [], instructors: [], pending_instructors: [] },
    status: 200, config: { url: '/api/admin/users/' } }
  assert.equal(validateApiResponse(users), users)
})

test('unconfirmed mutation response has a distinct safe message, not a success or blind replay', () => {
  try { validateApiResponse({ data: {}, status: 201, config: { method: 'post', url: '/api/instructor/assessments/' } }) }
  catch (error) { assert.match(requestErrorMessage(error, { mutation: true }), /Refresh the current records/) }
  assert.match(requestErrorMessage({ code: 'ECONNABORTED' }, { mutation: true }), /could not be confirmed/)
})

test('collection pagination rejects invalid bounds before caching', () => {
  for (const url of ['/api/admin/users/?page=1', '/api/instructor/batches/4/students/?page=1']) {
    const data = { students: [{ id: 2, name: 'Synthetic' }], instructors: [], pending_instructors: [], batch: { id: 4 },
      pagination: { count: 1, page: 1, page_size: 10 } }
    const response = { data, status: 200, config: { url } }
    assert.equal(validateApiResponse(response), response)
    for (const invalid of [{ count: -1 }, { page: 2 }, { page_size: 51 }, { count: '1' }]) {
      assert.throws(() => validateApiResponse({ ...response, data: { ...data, pagination: { ...data.pagination, ...invalid } } }), { code: 'ERR_BAD_RESPONSE' })
    }
  }
})

test('error payload objects/HTML and internal 500 details do not become UI content', () => {
  for (const data of [{ error: { secret: 'synthetic-private' } }, { detail: ['synthetic-private'] }, { error: '<html>synthetic-private</html>' }]) {
    assert.equal(requestErrorMessage({ response: { status: 400, data } }), 'Invalid request. Please check your input.')
  }
  assert.equal(requestErrorMessage({ response: { status: 500, data: { error: 'synthetic-private SQL detail' } } }), 'Server error. Please try again in a moment.')
  for (const status of [401, 403, 404, 409, 413, 429, 503]) assert.equal(typeof requestErrorMessage({ response: { status } }), 'string')
  const sanitized = sanitizeApiError({ config: { method: 'post' }, response: { status: 400, data: { error: { private: 'synthetic' } } } })
  assert.equal(sanitized.response.data.error, 'Invalid request. Please check your input.')
})
