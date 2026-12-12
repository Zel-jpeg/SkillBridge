import { assessmentSummary, categoryPercentage } from '../../utils/assessmentSummary'
import { developmentAdvice } from '../../utils/developmentAdvice'
import DevelopmentFocusItem from './DevelopmentFocusItem'
import { ReportIcon, StarIcon } from '../Icons'

export default function AssessmentInsights({ scores, profile }) {
  const result = assessmentSummary(scores, { scope: 'individual', audience: 'student', developmentFocusBelow: 90 })
  const highest = result.leaders[0]?.percentage
  const tied = result.leaders.length > 1
  const strong = highest >= 80
  const focus = developmentAdvice(result.suggestions, { profile })
    .sort((left, right) => left.percentage - right.percentage)
  const highestLabel = highest === 100 ? tied ? 'Perfect category scores' : 'Perfect category score'
    : strong ? tied ? 'Strongest areas · tied' : 'Strongest area'
      : highest > 0 ? tied ? 'Highest-scoring areas · tied' : 'Highest-scoring area' : result.highestLabel

  return <section className="sa-card sa-insights" aria-label="Individual assessment interpretation">
    <header className="sa-insights-heading"><span className="sa-insights-symbol" aria-hidden="true"><ReportIcon size={21} /></span><div><h2>Assessment insights</h2><p className="sa-muted">Individual assessment</p></div></header>
    <div className={`sa-strength ${strong ? '' : 'is-neutral'}`}>
      {strong && <span className="sa-strength-symbol" aria-hidden="true"><StarIcon size={24} /></span>}
      <div className="sa-strength-copy"><p>{highestLabel}</p>
        {result.highestNames && <div className="sa-strength-names" role={result.leaders.length > 3 ? 'region' : undefined} aria-label={result.leaders.length > 3 ? 'Highest-scoring categories' : undefined} tabIndex={result.leaders.length > 3 ? 0 : undefined}>{result.highestNames}</div>}
      </div>
      {highest != null && <div className="sa-strength-score"><strong>{categoryPercentage(highest)}</strong><span>Category score{tied ? ' · each' : ''}</span></div>}
    </div>
    {highest === 100 && <p className="sa-insights-intro">{tied
      ? 'Great work! You scored 100% in each of the categories above.'
      : `Great work! You scored 100% in ${result.highestNames} on this assessment.`}</p>}
    {strong && highest < 100 && <p className="sa-insights-intro">{focus.length ? 'Well done on your highest scores.' : 'Well done! Every assessed category scored at least 90%.'}</p>}
    {focus.length > 0 && <>
      <div className="sa-focus-heading"><h3>Suggested development focus</h3><p className="sa-muted">{focus.length} focus area{focus.length === 1 ? '' : 's'} · lowest scores first</p></div>
      <ul className="sa-focus-list">{focus.map((item, index) => <DevelopmentFocusItem key={`${item.category}-${index}`} item={item} />)}</ul>
      <footer className="sa-guidance-footer"><p>Review your practice plan with your instructor or OJT coordinator.</p></footer>
    </>}
  </section>
}
