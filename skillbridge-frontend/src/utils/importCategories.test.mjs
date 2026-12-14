import test from 'node:test'
import assert from 'node:assert/strict'
import { categoryIndex, chooseCategory, rematchQuestions, resolveImport } from './importCategories.js'
import { parseSpreadsheetQuestions } from './questionImport.js'

const rows = [
  { id: 51, name: 'Client intake and listening' },
  { id: 52, name: 'Case documentation' },
  { id: 53, name: 'Community resources and referral' },
]
const catalog = categoryIndex(rows, 7)

test('all 30 Social Work labels staged before a batch rematch in original order', () => {
  const input = rows.flatMap(category => Array.from({ length: 10 }, () => ({
    sourceCategory: category.name, categoryId: null,
  })))
  assert.deepEqual(rematchQuestions(input, categoryIndex([], null)), input)
  assert.deepEqual(rematchQuestions(input, catalog).map(q => q.categoryId),
    rows.flatMap(c => Array(10).fill(c.id)))
  assert.equal(input[0].categoryId, null)
})

test('new programs match only unique normalized names, never file IDs or arbitrary aliases', () => {
  const index = categoryIndex([{ id: 3, name: 'École — １０', code: 'K-10' }], 3)
  for (const sourceCategory of [' ÉCOLE\u00a0 — 10 ', 'E\u0301cole — １０', 'k-10']) {
    assert.equal(resolveImport({ sourceCategory }, index).category.id, 3)
  }
  for (const sourceCategory of ['3', 'Ecole — 10', 'K10', '', 'Unknown']) {
    assert.equal(resolveImport({ sourceCategory }, index).category, undefined)
  }
  const duplicate = categoryIndex([{ id: 1, name: 'Two words' }, { id: 2, name: 'Two  words' }], 42)
  assert.equal(resolveImport({ sourceCategory: 'Two words' }, duplicate).status, 'ambiguous')
})

test('explicit override and clear survive refresh, never carry IDs across versions', () => {
  const source = { sourceCategory: rows[0].name }
  const manual = chooseCategory(source, 52, 7)
  const accepted = chooseCategory(source, 53, 7, 'accepted')
  const cleared = chooseCategory(source, null, 7)
  const original = [manual, accepted, cleared]
  assert.deepEqual(rematchQuestions(original, catalog).map(row => row.categoryId), [52, 53, null])
  const next = categoryIndex([{ id: 200, name: source.sourceCategory }], 8)
  assert.deepEqual(rematchQuestions(original, next).map(row => row.categoryId), [200, 200, 200])
  assert.equal(resolveImport(manual, categoryIndex([rows[0]], 7)).status, 'invalid')
  assert.equal(resolveImport(manual, categoryIndex([], 'shared')).category, undefined)
})

test('spreadsheet keeps raw labels, optional categories, source offsets and numeric keys', () => {
  const headers = [' Question ', 'TYPE', 'Choice A', 'Choice-B', 'Correct', ' CATEGORY  ']
  const source = '  Case   documentation '
  const data = [['Intake?', 'mcq', 0, 1, 'A', source], [], ['Flag?', 'truefalse', '', '', false, ''],
    ['How many?', 'identification', '', '', 0], ['Incomplete', 'mcq', 1, '', 'B']]
  const { rows: parsed, errs } = parseSpreadsheetQuestions(data, headers)
  assert.deepEqual(parsed.map(row => row.rowNum), [2, 4, 5])
  assert.deepEqual(parsed.map(row => row.sourceCategory), [source, '', ''])
  assert.equal(resolveImport(parsed[0], catalog).category.id, 52)
  assert.equal(parsed[1].correctIdx, 1)
  assert.equal(parsed[2].identAnswer, '0')
  assert.equal(errs[0].rowNum, 6)
  assert.equal(parseSpreadsheetQuestions([['A?', 'truefalse', false]], ['Question', 'Type', 'Correct']).rows.length, 1)
  assert.match(parseSpreadsheetQuestions(data, [...headers, 'category']).errs[0].errors[0], /Duplicate/)
})
