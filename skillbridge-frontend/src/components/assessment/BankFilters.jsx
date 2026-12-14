import CollectionFilterToolbar from '../CollectionFilterToolbar'

const types = { mcq: 'Multiple choice', truefalse: 'True / False', identification: 'Identification' }

export default function BankFilters({ data, params, apply, target, loading, error, reload, refresh, templates = false }) {
  const options = data?.filters || {}
  const group = (key, label, choices, first = 'All') => ({
    key, label, options: [['', first], ...Object.entries(choices || {})],
  })
  const groups = [
    ...(!target ? [group('state','Status',{ archived:'Archived' },'Available')] : []),
    group('sort','Sort by',{ title:templates ? 'Title A–Z' : 'Question A–Z' },'Recently updated'),
    ...(!target && data?.admin ? [group('institute','Institute',options.institute)] : []),
    ...(!target ? [group('program','Program',options.program)] : []),
    group('framework','Skill set',options.framework),
    group('category','Category',options.category),
    group('type','Question type',types),
    group('scope','Visibility',{mine:templates ? 'My assessments' : 'My questions',private:'Private',shared:'Shared'}),
    group('creator','Creator',options.creator),
    group('usage','Usage in my assessments',{used:'Used',unused:'Unused'}),
  ]
  const defaults = { search:'', ...Object.fromEntries(groups.map(g => [g.key,''])),
    ...(target ? { program: String(target.programId) } : {}) }
  const visibleGroups = templates ? groups.filter(g => ['state','scope','sort','program'].includes(g.key)) : groups
  const preview = draft => (templates ? '/api/assessment-templates/' : '/api/question-bank/') + '?' + new URLSearchParams({ ...draft, count_only:1, refresh })
  return <div className="tools">
    <CollectionFilterToolbar label={templates ? 'Assessment filters' : 'Question filters'}
      searchLabel={templates ? 'Search assessments' : 'Search questions'}
      placeholder={templates ? 'Search by assessment title' : 'Search by question text'}
      filters={{...defaults,...params}} defaults={defaults} groups={visibleGroups}
      onApply={apply} onSearch={search => apply({...params,search})}
      previewUrl={preview} getPreviewCount={() => 0}
      count={data?.total ?? 0} total={data?.available ?? data?.total ?? 0} noun={templates ? 'assessments' : 'questions'}
      pending={loading} error={error}>
      <button type="button" className="btn" onClick={reload}>Refresh</button>
    </CollectionFilterToolbar>
  </div>
}
