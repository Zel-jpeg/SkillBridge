const object = value => value !== null && typeof value === 'object' && !Array.isArray(value)
const id = value => Number.isSafeInteger(value) && value > 0
const digest = value => typeof value === 'string' && /^[a-f0-9]{64}$/.test(value)
const competencyProgram = row => object(row) && id(row.id) && id(row.institute_id) &&
  ['code', 'name', 'institute_name', 'institute_code'].every(key => typeof row[key] === 'string') && typeof row.is_active === 'boolean'
const frameworkRow = row => object(row) && id(row.id) && id(row.program_id) && id(row.version) &&
  competencyProgram(row.program) && row.program.id === row.program_id && typeof row.name === 'string' &&
  typeof row.description === 'string' && ['is_active', 'locked', 'can_edit', 'can_manage'].every(key => typeof row[key] === 'boolean') &&
  Number.isSafeInteger(row.category_count) && row.category_count >= 0 && digest(row.digest)
const competencyCategory = row => object(row) && id(row.id) && id(row.framework_id) && typeof row.name === 'string' &&
  typeof row.description === 'string' && Array.isArray(row.tags) && row.tags.every(tag => typeof tag === 'string') &&
  typeof row.can_edit === 'boolean' && digest(row.digest)
const assistanceCandidate = row => object(row) && id(row.id) && typeof row.name === 'string' &&
  Number.isFinite(row.similarity) && row.similarity >= 0 && row.similarity <= 1
const categoryResult = data => object(data) && ['matched', 'ambiguous', 'no_match', 'empty_catalog', 'empty_text', 'unavailable'].includes(data.status) &&
  Array.isArray(data.candidates) && data.candidates.length <= 3 && data.candidates.every(assistanceCandidate) &&
  (data.status === 'matched' ? assistanceCandidate(data.suggested_category) && data.suggested_category.id === data.candidates[0]?.id : data.suggested_category === null)
const importResults = rows => Array.isArray(rows) && rows.length > 0 && rows.length <= 50 && rows.every(categoryResult)
const assistanceEnvelope = (data, path) => object(data) && data.method === 'saved-framework-tfidf-v1' &&
  id(data.framework_id) && data.framework_id === Number(path.match(/frameworks\/(\d+)/)?.[1]) && digest(data.framework_digest)
const catalogPage = (data, row) => object(data) && Number.isSafeInteger(data.count) && data.count >= 0 && id(data.page) && id(data.page_size) && data.page_size <= 50 &&
  data.page <= Math.max(1, Math.ceil(data.count / data.page_size)) && Array.isArray(data.results) && data.results.length <= Math.min(data.count, data.page_size) && data.results.every(row)
const pagination = (data, rows) => data.pagination === undefined || (
  object(data.pagination) && Number.isSafeInteger(data.pagination.count) && data.pagination.count >= 0 &&
  id(data.pagination.page) && id(data.pagination.page_size) && data.pagination.page_size <= 50 &&
  data.pagination.page <= Math.max(1, Math.ceil(data.pagination.count / data.pagination.page_size)) &&
  rows.length <= Math.min(data.pagination.count, data.pagination.page_size))
const emailGroups = groups => Array.isArray(groups) && groups.every(group => object(group) &&
  typeof group.id === 'string' && id(group.batch_id) && typeof group.batch_name === 'string' &&
  typeof group.source === 'string' && typeof group.created_at === 'string' && Number.isFinite(Date.parse(group.created_at)) &&
  id(group.total) && ['submitted', 'delivered', 'waiting', 'held', 'failed', 'uncertain', 'cancelled'].every(key =>
    Number.isSafeInteger(group[key]) && group[key] >= 0 && group[key] <= group.total) &&
  ['sending', 'paused', 'quota', 'held', 'submitted', 'delivered', 'attention', 'cancelled'].includes(group.state) &&
  group.delivered <= group.submitted && (group.state !== 'submitted' || group.submitted === group.total && !group.failed && !group.uncertain && !group.cancelled) &&
  (group.state !== 'delivered' || group.delivered === group.total))

// Check the envelopes consumed as collections/profiles before they reach React
// or persistent caches. Download payloads intentionally use a different contract.
const bankRef = row => object(row) && id(row.id) && id(row.revision)
const bankSummary = row => bankRef(row) && ['program_id','framework_id','category_id','version'].every(key => id(row[key])) &&
  ['question_text','program','framework','category','creator'].every(key => typeof row[key] === 'string') &&
  ['mine','shared','archived','used','can_restore','needs_review'].every(key => typeof row[key] === 'boolean') &&
  ['mcq','truefalse','identification'].includes(row.question_type)
const bankPreview = row => bankSummary(row) && typeof row.correct_answer === 'string' && Array.isArray(row.choices) &&
  row.choices.every(c => object(c) && typeof c.text === 'string' && typeof c.is_correct === 'boolean') &&
  row.choices.filter(c => c.is_correct).length === 1 && row.choices.some(c => c.is_correct && c.text === row.correct_answer) &&
  (row.question_type !== 'truefalse' || ['true','false'].every(t => row.choices.some(c => c.text.toLowerCase() === t)))

const templateSummary = row => bankRef(row) && typeof row.title === 'string' && id(row.duration_minutes) &&
  id(row.question_count) && typeof row.program === 'string' && typeof row.framework === 'string' &&
  (row.program_id === null || id(row.program_id)) && (row.framework_id === null || id(row.framework_id)) &&
  ['mine','archived','can_restore'].every(k => typeof row[k] === 'boolean') &&
  Number.isSafeInteger(row.shared_revision) && row.shared_revision >= 0

export const availabilityRow = row => object(row) && id(row.id) && id(row.partner_id) && digest(row.revision) &&
  typeof row.partner === 'string' && typeof row.title === 'string' && Array.isArray(row.programs) &&
  row.programs.every(code => typeof code === 'string') &&
  ['slots', 'approved', 'suggested', 'remaining', 'available'].every(key => Number.isSafeInteger(row[key]) && row[key] >= 0) &&
  ['archived', 'partner_archived', 'can_edit', 'can_archive', 'needs_review'].every(key => typeof row[key] === 'boolean') &&
  (row.confirmed_at === null || typeof row.confirmed_at === 'string' && Number.isFinite(Date.parse(row.confirmed_at)))

export function validateApiResponse(response) {
  const { data, config = {}, status } = response
  if (status === 204 || ['blob', 'arraybuffer', 'text'].includes(config.responseType)) return response
  const method = (config.method ?? 'get').toLowerCase()
  const path = (config.url ?? '').split('?')[0]
  let valid = object(data) || Array.isArray(data)
  if (/^\/api\/(?:admin|management\/programs\/\d+)\/partners\/\d+\/office\/$/.test(path)) {
    valid = object(data) && digest(data.revision) && ['office_email', 'office_phone'].every(key =>
      data[key] === null || typeof data[key] === 'string')
  } else if (/^\/api\/management\/programs\/\d+\/availability\/$/.test(path)) {
    valid = method === 'post' ? id(data?.saved) : catalogPage(data, availabilityRow) && typeof data.program === 'string'
  } else if (['/api/question-bank/', '/api/assessment-templates/'].includes(path) && method === 'get' && new URLSearchParams(config.url.split('?')[1]).get('count_only') === '1') {
    valid = Number.isSafeInteger(data?.pagination?.count) && data.pagination.count >= 0
  } else if (path === '/api/assessment-templates/') {
    valid = object(data) && Array.isArray(data.items) && id(data.page) && Number.isSafeInteger(data.total) &&
      Number.isSafeInteger(data.available) && object(data.filters?.program) &&
      data.items.every(row => templateSummary(row) && !('questions' in row))
  } else if (/^\/api\/assessment-templates\/\d+\/$/.test(path)) {
    valid = method === 'patch' ? bankRef(data) : templateSummary(data) &&
      Array.isArray(data.history) && data.history.every(v => object(v) && id(v.revision) && id(v.question_count)) &&
      Array.isArray(data.questions) && data.questions.length === data.question_count &&
      data.questions.every(q => object(q) && typeof q.question_text === 'string' &&
        ['mcq','truefalse','identification'].includes(q.question_type) && Array.isArray(q.choices) &&
        q.choices.every(c => object(c) && typeof c.text === 'string' && typeof c.is_correct === 'boolean'))
  } else if (path === '/api/question-bank/' && method === 'get') {
    valid = object(data) && id(data.page) && Number.isSafeInteger(data.total) && data.total >= 0 &&
      typeof data.admin === 'boolean' && object(data.filters) && Object.values(data.filters).every(group =>
        object(group) && Object.values(group).every(v => typeof v === 'string')) &&
      Array.isArray(data.items) && data.items.every(row => bankSummary(row) && !('choices' in row) && !('correct_answer' in row))
  } else if (path === '/api/question-bank/preview/' || path === '/api/question-bank/') {
    valid = object(data) && Array.isArray(data.items) && data.items.length > 0 &&
      data.items.every(path.endsWith('/preview/') ? bankPreview : bankRef)
  } else if (/^\/api\/question-bank\/\d+\/$/.test(path)) {
    valid = bankRef(data)
  } else if (/^\/api\/management\/programs\/\d+\/frameworks\/reuse\/$/.test(path)) {
    valid = object(data) && frameworkRow(data.framework) && data.framework.program_id === Number(path.split('/')[4]) &&
      object(data.category_map) && Object.entries(data.category_map).every(([key, value]) => id(Number(key)) && id(value))
  } else if (/^\/api\/management\/programs\/\d+\/frameworks\/\d+\/authoring\/$/.test(path)) {
    valid = object(data) && frameworkRow(data.framework) && data.framework.id === Number(path.match(/frameworks\/(\d+)/)?.[1]) &&
      data.framework.program_id === Number(path.match(/programs\/(\d+)/)?.[1]) && Array.isArray(data.categories) &&
      data.categories.length === data.framework.category_count && data.categories.every(row => object(row) && id(row.id) &&
        row.framework_id === data.framework.id && typeof row.name === 'string' && typeof row.description === 'string' && Array.isArray(row.tags) && row.tags.every(tag => typeof tag === 'string'))
  } else if (/^\/api\/management\/programs\/\d+\/frameworks\/\d+\/assist\/category\/$/.test(path)) {
    valid = assistanceEnvelope(data, path) && (data.results === undefined ? categoryResult(data) : importResults(data.results))
  } else if (path === '/api/categories/assist/import/') {
    valid = object(data) && data.method === 'saved-framework-tfidf-v1' && importResults(data.results)
  } else if (/^\/api\/management\/programs\/\d+\/frameworks\/\d+\/assist\/tags\/$/.test(path)) {
    valid = assistanceEnvelope(data, path) && ['suggestions', 'no_suggestions', 'ambiguous', 'no_match', 'empty_catalog', 'empty_text', 'unavailable'].includes(data.status) &&
      ['saved_exact_name', 'saved_framework'].includes(data.source) && Array.isArray(data.suggested_tags) && data.suggested_tags.length <= 30 &&
      data.suggested_tags.every(tag => typeof tag === 'string' && tag.trim() && tag.length <= 80) &&
      (data.status === 'suggestions' ? data.suggested_tags.length > 0 && object(data.source_category) && id(data.source_category.id) && typeof data.source_category.name === 'string' : data.suggested_tags.length === 0 && data.source_category === null)
  } else if (/^\/api\/management\/competency-programs\/(?:\d+\/)?$/.test(path)) {
    valid = path === '/api/management/competency-programs/' ? catalogPage(data, competencyProgram) : competencyProgram(data)
  } else if (/^\/api\/management\/programs\/\d+\/frameworks\/(?:\d+\/)?$/.test(path)) {
    valid = method === 'get' && /\/frameworks\/$/.test(path) ? catalogPage(data, frameworkRow) : frameworkRow(data)
  } else if (/^\/api\/management\/programs\/\d+\/frameworks\/\d+\/categories\/(?:\d+\/)?$/.test(path)) {
    valid = method === 'get' && /\/categories\/$/.test(path) ? catalogPage(data, competencyCategory) : competencyCategory(data)
  } else if (/^\/api\/admin\/institutes\/\d+\/programs\/\d+\/instructors\/(?:\d+\/)?$/.test(path)) {
    const row = item => object(item) && id(item.id) && id(item.instructor_id) && id(item.program_id) && id(item.institute_id) && typeof item.name === 'string' && typeof item.email === 'string' && typeof item.is_active === 'boolean' && typeof item.effective === 'boolean'
    valid = method === 'get' ? catalogPage(data, row) : row(data)
  } else if (/^\/api\/admin\/institutes\/\d+\/programs\/\d+\/instructor-options\/$/.test(path)) {
    valid = catalogPage(data, item => object(item) && id(item.id) && typeof item.name === 'string' && typeof item.email === 'string' && typeof item.assigned === 'boolean')
  } else if (/^\/api\/management\/programs\/(?:\d+\/)?$/.test(path)) {
    const row = item => object(item) && id(item.id) && id(item.institute_id) && typeof item.name === 'string' && typeof item.code === 'string' && typeof item.institute_name === 'string'
    valid = path === '/api/management/programs/' ? catalogPage(data, row) : row(data)
  } else if (/^\/api\/admin\/institutes\/(?:\d+\/(?:programs\/(?:\d+\/)?)?)?$/.test(path)) {
    const row = item => object(item) && id(item.id) && typeof item.name === 'string' && typeof item.code === 'string' && typeof item.description === 'string' && typeof item.is_active === 'boolean' &&
      (path.includes('/programs/') ? id(item.institute_id) && Array.isArray(item.aliases) && item.aliases.every(alias => typeof alias === 'string') : Number.isSafeInteger(item.program_count) && item.program_count >= 0)
    if (method === 'get' && (path === '/api/admin/institutes/' || /\/\d+\/programs\/$/.test(path))) {
      valid = catalogPage(data, row)
    } else valid = row(data)
  } else if (method === 'post' && /^\/api\/instructor\/batches\/\d+\/enroll\/(?:preview\/)?$/.test(path)) {
    const preview = path.endsWith('/preview/')
    valid = object(data) && Array.isArray(data.rows) && data.rows.every(row => object(row) &&
      typeof row.name === 'string' && typeof row.email === 'string' && typeof row.status === 'string') &&
      object(data.summary) && ['total', 'ready', 'enrolled', 'notifications_queued'].every(key =>
        Number.isSafeInteger(data.summary[key]) && data.summary[key] >= 0) &&
      data.summary.total === data.rows.length && (preview ? typeof data.review_token === 'string' :
        data.summary.enrolled === data.rows.filter(row => row.status === 'enrolled').length)
  } else if (method === 'get' && /^\/api\/instructor\/batches\/\d+\/email-progress\/$/.test(path)) {
    valid = object(data) && typeof data.storage_ready === 'boolean' && emailGroups(data.groups)
  } else if (/^\/api\/instructor\/batches\/\d+\/emails\/$/.test(path)) {
    const emailStatus = value => ['held', 'queued', 'sending', 'quota', 'retry', 'accepted', 'provider_pending', 'delivered', 'failed', 'uncertain', 'cancelled', 'history_unavailable'].includes(value)
    const emailTime = value => value == null || typeof value === 'string' && Number.isFinite(Date.parse(value))
    const notice = value => object(value) && typeof value.id === 'string' && emailStatus(value.status) && typeof value.label === 'string' && typeof value.reason === 'string' && Number.isSafeInteger(value.attempts) && value.attempts >= 0 &&
      ['created_at', 'updated_at', 'accepted_at', 'delivered_at', 'next_attempt'].every(key => emailTime(value[key])) &&
      (value.attempt_history === undefined || Array.isArray(value.attempt_history) && value.attempt_history.every(item => object(item) && typeof item.label === 'string' && typeof item.reason === 'string' && emailTime(item.created_at)))
    valid = method === 'get'
      ? object(data) && object(data.batch) && id(data.batch.id) && ['active', 'archived'].includes(data.batch.status) && Array.isArray(data.rows) && typeof data.review_token === 'string' && object(data.service) && typeof data.service.worker_recent === 'boolean' && emailTime(data.service.next_allowance_check) && emailTime(data.service.allowance_checked_at) &&
        data.rows.every(row => object(row) && id(row.student_id) && id(row.enrollment_id) && typeof row.name === 'string' && typeof row.email === 'string' && emailStatus(row.status) && typeof row.label === 'string' && typeof row.eligible === 'boolean' && (row.notice === null || notice(row.notice)) && Array.isArray(row.history) && row.history.every(notice)) &&
        data.rows.every(row => row.photo_url == null || typeof row.photo_url === 'string') &&
        (data.groups === undefined || emailGroups(data.groups)) &&
        (data.service.waiting_count === undefined || Number.isSafeInteger(data.service.waiting_count) && data.service.waiting_count >= 0) &&
        (data.service.diagnostics === undefined || object(data.service.diagnostics) && typeof data.service.diagnostics.worker_recent === 'boolean' &&
          emailTime(data.service.diagnostics.next_allowance_check) && emailTime(data.service.diagnostics.allowance_checked_at))
      : object(data) && Number.isSafeInteger(data.changed) && data.changed >= 0 && Number.isSafeInteger(data.skipped) && data.skipped >= 0 && typeof data.request_id === 'string'
  } else if (method === 'post' && /^\/api\/assessments\/\d+\/retake-request\/$/.test(path)) {
    valid = object(data) && object(data.request) && typeof data.request.request_id === 'string' &&
      ['pending', 'approved', 'declined'].includes(data.request.status)
  } else if (method === 'post' && /^\/api\/assessments\/\d+\/retake-requests\/\d+\/review\/$/.test(path)) {
    valid = object(data) && object(data.request) && ['approved', 'declined'].includes(data.request.status) && typeof data.retake_allowed === 'boolean'
  } else if (method === 'get' && /^\/api\/instructor\/batches\/\d+\/unenrolled\/$/.test(path)) {
    valid = object(data) && object(data.batch) && id(data.batch.id) && Array.isArray(data.students) &&
      data.students.every(row => object(row) && id(row.id) && typeof row.name === 'string' && typeof row.is_active === 'boolean')
  } else if (method === 'get' && /^\/api\/instructor\/batches\/\d+\/students\/$/.test(path)) {
    valid = object(data) && object(data.batch) && id(data.batch.id) && Array.isArray(data.students) &&
      data.students.every(row => object(row) && id(row.id) && typeof row.name === 'string') && pagination(data, data.students)
  } else if (method === 'get' && /^\/api\/admin\/users\/\d+\/history\/$/.test(path)) {
    valid = object(data) && id(data.student_id) && data.read_only === true && Array.isArray(data.records) &&
      data.records.every(row => object(row) && Array.isArray(row.assessment_results) && Array.isArray(row.placement_history) && Array.isArray(row.combined_category_scores))
  } else if (path === '/api/students/me/' || path === '/api/students/me/profile/') {
    valid = object(data) && id(data.id) && data.role === 'student' && typeof data.name === 'string'
  } else if (method === 'get' && path === '/api/student/results/combined/') {
    valid = object(data) && typeof data.recommendations_locked === 'boolean' &&
      Array.isArray(data.recommendations) && Array.isArray(data.combined_category_scores) &&
      data.recommendations.every(row => object(row) && id(row.id) && Number.isFinite(row.match_score) &&
        typeof row.company === 'string' && typeof row.position === 'string' && Array.isArray(row.tags))
  } else if (method === 'get' && ['/api/admin/companies/', '/api/instructor/companies/', '/api/student/companies/'].includes(path)) {
    valid = Array.isArray(data) && data.every(row => object(row) && id(row.id) && typeof row.name === 'string' && Array.isArray(row.positions))
  } else if (method === 'get' && path === '/api/management/organization-options/') {
    const named = row => object(row) && id(row.id) && typeof row.name === 'string' && typeof row.code === 'string'
    valid = object(data) && Array.isArray(data.institutes) && data.institutes.every(named) &&
      Array.isArray(data.programs) && data.programs.every(row => named(row) && id(row.institute_id))
  } else if (method === 'get' && path === '/api/admin/batch-instructors/') {
    valid = Array.isArray(data) && data.every(row => object(row) && id(row.id) && typeof row.name === 'string')
  } else if (method === 'get' && path === '/api/admin/management-actions/') {
    valid = object(data) && Number.isSafeInteger(data.count) && data.count >= 0 && Array.isArray(data.results) &&
      data.results.every(row => object(row) && id(row.id) && typeof row.action === 'string' && typeof row.actor_name === 'string')
  } else if (method === 'patch' && /^\/api\/admin\/batches\/\d+\/$/.test(path)) {
    valid = object(data) && id(data.id) && id(data.instructor_id) && typeof data.name === 'string'
  } else if (method === 'get' && ['/api/categories/', '/api/instructor/batches/', '/api/instructor/assessments/'].includes(path)) {
    valid = Array.isArray(data) && data.every(row => object(row) && id(row.id))
  } else if (method === 'get' && path === '/api/admin/users/') {
    valid = object(data) && ['students', 'instructors', 'pending_instructors'].every(field => Array.isArray(data[field])) &&
      pagination(data, ['students', 'instructors', 'pending_instructors', 'archived_students', 'archived_instructors'].flatMap(key => data[key] ?? []))
  } else if (method === 'get' && (path === '/api/admin/skills/' || /^\/api\/management\/institutes\/\d+\/skills\/$/.test(path))) {
    valid = Array.isArray(data) && data.every(row => object(row) && id(row.id) && typeof row.name === 'string' &&
      Array.isArray(row.tags) && row.tags.every(tag => typeof tag === 'string'))
  } else if (method === 'get' && path === '/api/placements/suggestions/') {
    valid = object(data) && Array.isArray(data.companies) && Array.isArray(data.eligible_students) &&
      data.companies.every(company => object(company) && Array.isArray(company.positions) &&
        company.positions.every(position => object(position) && Array.isArray(position.suggested_students)))
  } else if (path === '/api/placements/draft/') {
    valid = object(data) && Number.isSafeInteger(data.revision) && data.revision >= 0 &&
      typeof data.generated === 'boolean' && typeof data.stale === 'boolean' &&
      object(data.proposed_counts) && Array.isArray(data.students) &&
      data.students.every(row => object(row) && object(row.student) && id(row.student.id) &&
        object(row.batch) && typeof row.status === 'string' && Array.isArray(row.alternatives))
  } else if (method === 'get' && path === '/api/placements/') {
    valid = object(data) && Array.isArray(data.placements)
  } else if (method === 'get' && path === '/api/placements/reports/') {
    valid = object(data) && Array.isArray(data.records) && object(data.summary)
  } else if (method === 'get' && path === '/api/management/analytics/') {
    const overview = data?.view === 'overview'
    const dashboard = data?.view === 'dashboard'
    const requestedView = new URLSearchParams(config.url.split('?')[1]).get('view')
    valid = object(data) && object(data.summary) && object(data.scope) && object(data.options) &&
      typeof data.generated_at === 'string' && ['admin', 'instructor'].includes(data.role) &&
      ['students', 'required_complete', 'approved', 'unplaced', 'awaiting_review', 'needs_followup', 'slots_remaining'].every(key => Number.isSafeInteger(data.summary[key]) && data.summary[key] >= 0) &&
      Array.isArray(data.students) && Array.isArray(data.skills) && Array.isArray(data.options.batches) &&
      data.students.every(row => object(row) && id(row.id) && id(row.batch_id) && typeof row.name === 'string' && Array.isArray(row.reasons)) &&
      (overview || dashboard
        ? requestedView === data.view && Array.isArray(data.scope.batch_ids) && data.scope.batch_ids.every(id) &&
          object(data.dashboard_attention) && (data.role !== 'admin' ||
            Array.isArray(data.dashboard_attention.retake_scopes) && Array.isArray(data.dashboard_attention.batches_without_required)) &&
          data.students.every(row => typeof row.required_complete === 'boolean' && typeof row.awaiting_review === 'boolean' &&
            ['approved', 'approved_other_batch', 'unplaced'].includes(row.placement_status)) &&
          (!dashboard || data.role === 'admin' && data.students.every(row =>
            typeof row.school_id === 'string' && typeof row.course === 'string' &&
            typeof row.competency_locked === 'boolean' && typeof row.recommendations_locked === 'boolean' &&
            ['active', 'archived'].includes(row.batch_status) && typeof row.batch === 'string' &&
            (row.institute_id == null || id(row.institute_id)) && (row.program_id == null || id(row.program_id)) &&
            row.detail_url === `/api/instructor/batches/${row.batch_id}/students/?student_id=${row.id}` &&
            Array.isArray(row.combined_category_scores) && row.combined_category_scores.every(score =>
              object(score) && id(score.category_id) && typeof score.category === 'string' && Number.isFinite(score.percentage) && score.percentage >= 0 && score.percentage <= 100) &&
            Array.isArray(row.top_recommendations) && row.top_recommendations.every(rec => object(rec) &&
              typeof rec.company === 'string' && typeof rec.position === 'string' && Number.isFinite(rec.match_score))))
        : requestedView !== 'dashboard' && ['placement_students', 'assessments', 'batches', 'capacity', 'match_bands', 'companies', 'areas', 'geography', 'activity'].every(key => Array.isArray(data[key])) &&
          data.students.every(row => object(row.scores) && object(row.attempt_states)) &&
          ['instructors', 'courses', 'assessments', 'companies', 'positions', 'areas'].every(key => Array.isArray(data.options[key]))) &&
      (data.email_notifications === undefined || (Array.isArray(data.email_notifications) && data.email_notifications.every(row =>
        object(row) && id(row.batch_id) && typeof row.batch_name === 'string' && ['quota', 'attention'].includes(row.kind) && id(row.count) && Array.isArray(row.revision)))) &&
      (data.email_progress === undefined || emailGroups(data.email_progress)) &&
      (data.activity_days === undefined || (Array.isArray(data.activity_days) && data.activity_days.every(row =>
        object(row) && /^\d{4}-\d{2}-\d{2}$/.test(row.date) && Number.isFinite(Date.parse(row.date)) && Number.isSafeInteger(row.submissions) && row.submissions >= 0)))
  } else if (method === 'get' && path === '/api/management/assessment-reports/') {
    valid = object(data) && Array.isArray(data.rows) && typeof data.generated_at === 'string' && Number.isFinite(Date.parse(data.generated_at))
  } else if (method === 'get' && /^\/api\/instructor\/assessments\/\d+\/questions\/$/.test(path)) {
    valid = object(data) && Array.isArray(data.questions) && data.questions.every(question => object(question) && id(question.id) && Array.isArray(question.choices))
  } else if (method === 'post' && path === '/api/instructor/assessments/') {
    valid = object(data) && id(data.id)
  } else if (method === 'post' && /^\/api\/instructor\/assessments\/\d+\/(archive|restore)\/$/.test(path)) {
    valid = object(data) && id(data.id) && typeof data.is_archived === 'boolean' &&
      (data.is_archived ? typeof data.archived_at === 'string' && Number.isFinite(Date.parse(data.archived_at)) : data.archived_at === null)
  } else if (method === 'post' && /^\/api\/instructor\/assessments\/\d+\/duplicate\/$/.test(path)) {
    valid = object(data) && id(data.id) && typeof data.title === 'string' && ['draft', 'published', 'closed'].includes(data.publication_status)
  } else if ((method === 'get' && /^\/api\/assessments\/\d+\/timing\/$/.test(path)) ||
             (method === 'post' && /^\/api\/instructor\/assessments\/\d+\/students\/\d+\/extra-time\/$/.test(path))) {
    valid = object(data) && Number.isFinite(data.remaining_seconds) && data.remaining_seconds >= 0 &&
      typeof data.deadline_at === 'string' && Number.isFinite(Date.parse(data.deadline_at)) &&
      (method !== 'get' || ['in_progress', 'submitted', 'stopped'].includes(data.status))
  } else if (method === 'post' && (path === '/api/admin/companies/' || /^\/api\/admin\/companies\/\d+\/positions\/$/.test(path))) {
    valid = object(data) && id(data.id)
  } else if (method === 'post' && path === '/api/admin/instructors/') {
    valid = object(data) && id(data.id) && typeof data.is_approved === 'boolean'
  } else if (method === 'post' && /^\/api\/instructor\/batches\/(?:\d+\/(?:archive|unarchive)\/)?$/.test(path)) {
    valid = object(data) && id(data.id) && ['active', 'archived'].includes(data.status)
  } else if (['patch', 'delete'].includes(method) && /^\/api\/admin\/users\/\d+\/$/.test(path)) {
    valid = object(data) && id(data.id) && typeof data.is_active === 'boolean'
  }
  if (!valid) {
    const error = new Error('Invalid API response envelope')
    error.code = 'ERR_BAD_RESPONSE'
    error.userMessage = ['get', 'head', 'options'].includes(method) || /^\/api\/management\/programs\/\d+\/frameworks\/\d+\/assist\/(?:category|tags)\/$/.test(path)
      ? 'The server returned invalid data. Please retry.'
      : 'The save could not be confirmed. Refresh the current records before trying again.'
    error.response = { ...response, data: { error: error.userMessage } }
    throw error
  }
  return response
}
