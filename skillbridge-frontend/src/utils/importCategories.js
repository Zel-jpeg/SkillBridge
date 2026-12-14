// A file supplies a label, never a trusted database ID. Build one index per catalog.
function key(value) {
  return String(value ?? '').normalize('NFKC').trim().replace(/\s+/gu, ' ').toLowerCase()
}

export function categoryIndex(categories, scope) {
  const byId = new Map()
  const byLabel = new Map()
  for (const category of categories) {
    byId.set(category.id, category)
    for (const value of [category.name, category.code]) {
      const label = key(value)
      if (!label) continue
      if (!byLabel.has(label)) byLabel.set(label, category)
      else if (byLabel.get(label)?.id !== category.id) byLabel.set(label, null)
    }
  }
  return { byId, byLabel, scope }
}

export function resolveImport(row, index) {
  const label = key(row.sourceCategory)
  if (row.categoryOrigin && row.categoryOrigin !== 'file' && row.categoryScope === index.scope) {
    const category = index.byId.get(row.categoryId)
    return { category, status: category ? row.categoryOrigin : row.categoryOrigin === 'cleared' ? 'cleared' : 'invalid' }
  }
  if (!label) return { status: 'missing' }
  if (!index.scope) return { status: 'pending' }
  const category = index.byLabel.get(label)
  if (category === null) return { status: 'ambiguous' }
  return category ? { category, status: 'file' } : { status: 'invalid' }
}

export function chooseCategory(row, categoryId, scope, origin = 'manual') {
  return { ...row, categoryId, categoryScope: scope, categoryOrigin: categoryId == null ? 'cleared' : origin }
}

export function rematchQuestions(rows, index) {
  return rows.map(row => {
    if (row.sourceCategory == null) return row
    const { category } = resolveImport(row, index)
    const categoryId = category?.id ?? null
    return row.categoryId === categoryId ? row : { ...row, categoryId }
  })
}

export const importStatus = {
  file: 'File match', manual: 'Assigned', accepted: 'Accepted', cleared: 'Cleared',
  missing: 'Missing label', invalid: 'No matching category', pending: 'Choose a skill set',
  ambiguous: 'Multiple matches', suggested: 'Suggested', no_match: 'No clear suggestion',
  unavailable: 'Suggestions unavailable', empty_catalog: 'No categories',
}
