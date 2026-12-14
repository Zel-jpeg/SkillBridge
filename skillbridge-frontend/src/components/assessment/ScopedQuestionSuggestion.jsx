import { useScopedAssistance } from '../../hooks/useScopedAssistance'
import { organizationButton as button } from '../admin/organizationUi'

export default function ScopedQuestionSuggestion({ framework, text, categoryId, onAccept, auto = true }) {
  const base = `/api/management/programs/${framework.program_id}/frameworks/${framework.id}/`
  const questionText = text.trim()
  const canSuggest = questionText.length > 0 && questionText.length <= 4000
  const automatic = auto && !categoryId && questionText.length >= 8 && canSuggest
  const suggestion = useScopedAssistance(`${base}assist/category/`, { question_text: questionText }, framework.digest, automatic)
  const match = suggestion.data?.suggested_category
  return <div className="mt-3 space-y-2 text-xs">
    <button type="button" className={button} disabled={suggestion.loading || !canSuggest} onClick={suggestion.run}>{suggestion.loading ? 'Checking…' : 'Suggest from this framework'}</button>
    <div aria-live="polite">
      {suggestion.error && <p>{suggestion.error} Choose a category manually.</p>}
      {suggestion.data && (match ? (
        match.id !== categoryId && <>
          <p>Suggested category: {match.name}. Review the definition before accepting.</p>
          <button type="button" className={`${button} mt-2`} onClick={() => onAccept(match)}>Use {match.name}</button>
        </>
      ) : <p>{suggestion.data.status === 'ambiguous' ? 'Several saved categories are similar.' : 'No clear suggestion available.'} Choose a category manually.</p>)}
    </div>
  </div>
}
