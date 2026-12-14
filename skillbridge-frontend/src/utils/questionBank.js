import { categoryIndex, resolveImport } from './importCategories.js'

export function bankItem(q) {
  const type = q.type ?? q.question_type
  const choices = type === 'identification' ? [] : q.choices.map((c, i) =>
    typeof c === 'string' ? { text: c.trim(), is_correct: q.correct === i }
      : { text: c.text.trim(), is_correct: c.is_correct }).filter(c => c.text)
  return {
    unsupported: q.unsupportedBankChoices,
    question_text: (q.text ?? q.question_text).trim(), question_type: type,
    category_id: q.categoryId ?? q.category?.id, choices,
    correct_answer: type === 'identification' ? q.identAnswer.trim() : '',
  }
}

export function issue(q) {
  if (q.unsupported) return 'More than four choices. Review this question separately.'
  if (!q.question_text) return 'Enter the question.'
  if (!q.category_id) return 'Assign a skill category.'
  if (q.question_type === 'identification') return q.correct_answer ? '' : 'Enter the answer.'
  if (q.choices.length < 2 || q.choices.length > 4) return 'Use two to four choices.'
  if (q.choices.filter(c => c.is_correct).length !== 1) return 'Mark one correct answer.'
  return ''
}

export function matchBankCategory(item, categories, frameworkId) {
  if (item.framework_id === frameworkId && !item.needs_review &&
      categories.some(c => c.id === item.category_id && c.name === item.category)) return { id: item.category_id }
  const suggestion = resolveImport({ sourceCategory: item.category }, categoryIndex(categories, frameworkId))
  return { id: null, suggestion: suggestion.category?.id }
}

export function toStaged(item, category, frameworkId) {
  const choices = item.question_type === 'truefalse'
    ? ['True', 'False'].map(label => item.choices.find(c => c.text.toLowerCase() === label.toLowerCase()))
    : item.question_type === 'identification' ? [] : item.choices
  return {
    bank: { id: item.id, revision: item.revision },
    question: item.question_text, type: item.question_type, choices: choices.map(c => c.text),
    correctIdx: choices.length ? choices.findIndex(c => c.is_correct) : null,
    identAnswer: item.question_type === 'identification' ? item.correct_answer : '',
    categoryId: category.id, category: category.name, categoryScope: frameworkId, categoryOrigin: 'manual',
  }
}

export function duplicateKey(q) {
  const norm = text => text.normalize('NFKC').trim().replace(/\s+/gu, ' ').toLowerCase()
  return JSON.stringify([norm(q.question_text), q.question_type, q.question_type === 'identification'
    ? [] : q.choices.map(c => norm(c.text)).sort()])
}
