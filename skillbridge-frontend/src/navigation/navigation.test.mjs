import test from 'node:test'
import assert from 'node:assert/strict'
import { ROLE_NAVIGATION, ROLE_NAVIGATION_SECTIONS, ROLE_METADATA, SIDEBAR_STORAGE_KEY, activeNavigationPath, parseSidebarPreference, readSidebarPreference, persistSidebarPreference, readCachedUser, profileIdentity } from './navigation.js'

const expected = {
  student: ['dashboard', 'assessments', 'results'],
  instructor: ['dashboard', 'students', 'competencies', 'assessments', 'question-bank', 'retake-requests', 'companies', 'placements', 'reports'],
  admin: ['dashboard', 'institutes', 'batches', 'users', 'competencies', 'assessments', 'question-bank', 'retake-requests', 'companies', 'placements', 'reports'],
}

test('staff navigation only groups related destinations and leaves direct links for dashboards and reports', () => {
  for (const role of ['admin', 'instructor']) {
    const sections = ROLE_NAVIGATION_SECTIONS[role]
    assert.deepEqual(sections.find(section => section.id === 'ojt').items.map(item => item.path),
      [`/${role}/companies`, `/${role}/placements`])
    assert.deepEqual(sections.find(section => section.id === 'learning').items.map(item => item.path),
      [`/${role}/competencies`, `/${role}/assessments`, `/${role}/question-bank`, `/${role}/retake-requests`])
    assert.ok(sections.filter(section => ['dashboard', 'reports'].includes(section.id)).every(section => !section.label))
  }
})

test('identity labels follow structured student programs and live instructor assignments', () => {
  assert.equal(profileIdentity('student', { course: 'Old label', program: { code: 'ANY' }, school_id: '2099-00001' }).detail, 'ANY / 2099-00001')
  assert.equal(profileIdentity('instructor', { course: 'Old notes', assigned_programs: [{ code: 'ANY', is_active: true }, { code: 'OTHER', is_active: true }, { code: 'RETIRED', is_active: false }] }).detail, 'ANY / OTHER')
  assert.equal(profileIdentity('instructor', { course: 'Old notes', assigned_programs: [] }).detail, ROLE_METADATA.instructor.detail)
})

for (const [role, destinations] of Object.entries(expected)) {
  test(`${role} has exactly its required links and icons, with no cross-role links`, () => {
    const links = ROLE_NAVIGATION[role]
    assert.deepEqual(links.map(item => item.path), destinations.map(path => `/${role}/${path}`))
    assert.equal(new Set(links.map(item => item.path)).size, links.length)
    if (role !== 'student') assert.notEqual(links.find(item => item.path.endsWith('/retake-requests')).icon, links.find(item => item.path.endsWith('/assessments')).icon)
    for (const item of links) {
      assert.ok(item.label && item.icon)
      assert.equal(activeNavigationPath(role, item.path), item.path)
      for (const other of Object.keys(expected).filter(key => key !== role)) assert.equal(activeNavigationPath(other, item.path), null)
    }
  })
}

test('assessment results activate Assessments, while final matches and profile remain separate', () => {
  assert.equal(activeNavigationPath('student', '/student/assessments/42/results'), '/student/assessments')
  assert.equal(activeNavigationPath('student', '/student/results'), '/student/results')
  for (const path of ['/student/profile', '/student/setup', '/student/assessment', '/student/assessments-other', '/login']) assert.equal(activeNavigationPath('student', path), null)
  assert.equal(activeNavigationPath('instructor', '/instructor/assessment/create'), '/instructor/assessments')
  assert.equal(activeNavigationPath('admin', '/admin/assessment/create'), '/admin/assessments')
  assert.equal(activeNavigationPath('instructor', '/instructor/companies/manage'), '/instructor/companies')
  assert.equal(activeNavigationPath('admin', '/admin/skills'), '/admin/competencies')
  assert.equal(activeNavigationPath('unknown', '/student/dashboard'), null)
})

test('sidebar preference only accepts a stored true string', () => {
  assert.equal(parseSidebarPreference('true'), true)
  for (const value of [null, undefined, '', 'false', '1', 'TRUE', '{}', 'null', true]) assert.equal(parseSidebarPreference(value), false)
})

test('collapse and expand persist under the shared key and survive reload', () => {
  const values = new Map()
  const storage = { getItem: key => values.get(key) ?? null, setItem: (key, value) => values.set(key, value) }
  assert.equal(readSidebarPreference(storage), false)
  persistSidebarPreference(storage, true)
  assert.equal(values.get(SIDEBAR_STORAGE_KEY), 'true')
  assert.equal(readSidebarPreference(storage), true)
  persistSidebarPreference(storage, false)
  assert.equal(readSidebarPreference(storage), false)
  values.set(SIDEBAR_STORAGE_KEY, 'corrupt')
  assert.equal(readSidebarPreference(storage), false)
})

test('unavailable storage safely defaults to expanded and never prevents navigation', () => {
  const storage = { getItem() { throw new Error('blocked') }, setItem() { throw new Error('blocked') } }
  assert.equal(readSidebarPreference(storage), false)
  assert.doesNotThrow(() => persistSidebarPreference(storage, true))
  assert.deepEqual(readCachedUser(storage), {})
})

test('role metadata keeps login destinations, profile access, labels and avatar tones', () => {
  assert.equal(ROLE_METADATA.admin.loginPath, '/login/password')
  assert.equal(ROLE_METADATA.instructor.loginPath, '/login')
  assert.equal(ROLE_METADATA.student.loginPath, '/login')
  assert.equal(ROLE_METADATA.student.profilePath, '/student/profile')
  assert.equal(ROLE_METADATA.admin.profilePath, null)
  assert.equal(ROLE_METADATA.instructor.profilePath, null)
  assert.deepEqual(Object.values(ROLE_METADATA).map(item => item.label), ['Student', 'Instructor', 'Administrator'])
  for (const item of Object.values(ROLE_METADATA)) assert.ok(item.avatarClass.includes('dark:'))
})

test('identity preserves student fields, initials, photo and staff-specific details', () => {
  const user = { name: '  Alex   Student ', school_id: 'QA-001', course: 'BSIT', photo_url: '/qa-photo.png' }
  assert.deepEqual(profileIdentity('student', user), { name: 'Alex   Student', initials: 'AS', detail: 'BSIT / QA-001', photoUrl: '/qa-photo.png' })
  assert.equal(profileIdentity('instructor', { name: 'Alex Instructor', course: 'BSIT' }).detail, 'BSIT')
  assert.equal(profileIdentity('admin', { course: 'BSIT' }).detail, 'Administrator')
  assert.equal(profileIdentity('student', { name: {}, course: [], school_id: {}, photo_url: 8 }).name, 'Student')
})

test('cached login fallback rejects malformed values and arrays', () => {
  for (const value of ['invalid', 'null', '[]', '"name"', '1']) assert.deepEqual(readCachedUser({ getItem: () => value }), {})
  assert.deepEqual(readCachedUser({ getItem: () => '{"name":"QA Student"}' }), { name: 'QA Student' })
})
