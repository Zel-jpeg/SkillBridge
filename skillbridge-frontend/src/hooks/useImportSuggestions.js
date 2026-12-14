import { useEffect, useState } from 'react'
import api from '../api/axios'

// Results are tied to the exact question text and authorized catalog. No answer
// choices, correct answers or original file labels leave the browser for ranking.
export function useImportSuggestions(rows, index, framework) {
  const url = framework?.id && framework.digest
    ? `/api/management/programs/${framework.program_id}/frameworks/${framework.id}/assist/category/`
    : index.scope === 'shared' ? '/api/categories/assist/import/' : null
  const context = JSON.stringify([url, framework?.digest, index.scope === 'shared' ? [...index.byId.values()].map(c => [c.id, c.name]) : null])
  const [cache, setCache] = useState(null)
  const [retry, setRetry] = useState(0)
  const current = cache?.context === context ? cache : null
  const missing = new Set()
  if (url && index.byId.size) {
    for (const row of rows) {
      const text = row.question.trim()
      if (!row.category && row.status !== 'ambiguous' && text.length >= 8 && text.length <= 4000 && !current?.results.has(text)) {
        missing.add(text)
        if (missing.size === 50) break
      }
    }
  }
  const batch = JSON.stringify([...missing])
  useEffect(() => {
    if (!url || batch === '[]') return
    const controller = new AbortController()
    const timer = setTimeout(async () => {
      const texts = JSON.parse(batch)
      try {
        const { data } = await api.post(url, { question_texts: texts }, { signal: controller.signal })
        if (controller.signal.aborted) return
        if (framework?.id && (data.framework_id !== framework.id || data.framework_digest !== framework.digest)) {
          throw new Error('stale')
        }
        if (!Array.isArray(data.results) || data.results.length !== texts.length) throw new Error('invalid')
        setCache(previous => {
          const results = new Map(previous?.context === context ? previous.results : [])
          texts.forEach((text, i) => results.set(text, data.results[i]))
          return { context, results }
        })
      } catch (error) {
        if (!controller.signal.aborted) setCache(previous => ({
          context, results: previous?.context === context ? previous.results : new Map(),
          error: error.message === 'stale' ? 'The skill set changed. Refresh its definitions.' : 'Suggestions could not load. You can assign categories manually.',
        }))
      }
    }, 350)
    return () => { clearTimeout(timer); controller.abort() }
  }, [batch, url, context, framework?.id, framework?.digest, retry])

  function forRow(row) {
    if (row.category || row.status === 'ambiguous') return row
    const result = current?.results.get(row.question.trim())
    if (!result) return row
    const suggestion = result.status === 'matched' && index.byId.get(result.suggested_category?.id)
    if (suggestion) return { ...row, status: 'suggested', suggestion }
    if (result.status === 'ambiguous') {
      const candidates = result.candidates.map(c => index.byId.get(c.id)?.name).filter(Boolean)
      return { ...row, status: 'ambiguous', candidates }
    }
    return { ...row, advice: result.status }
  }

  return {
    rows: rows.map(forRow), loading: missing.size > 0 && !current?.error, error: missing.size > 0 && current?.error,
    retry: () => { setCache(null); setRetry(n => n + 1) },
  }
}
