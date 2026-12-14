import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import api from '../../api/axios'
import { requestErrorMessage } from '../../api/requestErrors'
import BankFilters from './BankFilters'
import DialogShell from '../DialogShell'
import Pagination from '../Pagination'

const url = '/api/assessment-templates/'
const actions = { preview:'Preview assessment', share:'Share version', private:'Make private',
  archive:'Archive assessment', restore:'Restore assessment' }

function OpenForm({ row, role, editing = false }) {
  return <Link className={'btn' + (editing ? '' : ' primary')} to={'/'+role+'/assessment/create'}
    state={{assessmentTemplate:{id:row.id, revision:row.revision, editing}}}>
    {editing ? 'Edit template' : 'Use assessment'}
  </Link>
}

function TemplateDialog({ row, action, role, close, done }) {
  const [revision, setRevision] = useState(row.revision)
  const [version, setVersion] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const endpoint = url+row.id+'/'
  const preview = action === 'preview'
  useEffect(() => {
    if (!preview) return
    const controller = new AbortController()
    api.post(endpoint,{revision},{signal:controller.signal}).then(({data}) => {
      if (!controller.signal.aborted) setVersion(data)
    }).catch(e => { if (!controller.signal.aborted) setError(requestErrorMessage(e)) })
    return () => controller.abort()
  }, [endpoint,revision,preview])
  async function save() {
    setBusy(true)
    try {
      await api.patch(endpoint,{revision,action})
      done({archive:'Assessment archived.',restore:'Assessment restored.',share:'Version shared with '+row.program+'.',
        private:'Assessment made private.'}[action])
    } catch (e) { setError(requestErrorMessage(e)) }
    finally { setBusy(false) }
  }
  const message = {
    share:'Assigned instructors in '+row.program+' and administrators can see this version and its answer keys. Future changes stay private until shared.',
    private:'Program staff will lose access to this template. Copies already saved in assessments stay available.',
    archive:'This removes the template from new selections. Existing copies, grades and past versions stay intact.',
    restore:'This returns the template to the bank with its previous sharing settings.',
  }
  return <DialogShell size={preview ? 'bank' : 'collection'} title={actions[action]} description={row.title}
    closeDisabled={busy} onClose={() => !busy && close()} footer={<div className="qb bar spread">
      <button type="button" className="btn" onClick={close} disabled={busy}>{preview ? 'Close' : 'Cancel'}</button>
      {preview ? version && revision === version.revision && !version.archived && <OpenForm row={version} role={role}/>
        : <button type="button" disabled={busy} className="btn primary" onClick={save}>{busy ? 'Saving…' : actions[action]}</button>}
    </div>}>
    <div className="qb qb-scroll">
      {error && <p role="alert" className="warning">{error}</p>}
      {!preview && <><h3 className="stem">{row.title} · Version {row.revision}</h3><p className="note">{message[action]}</p></>}
      {preview && !error && (!version || version.revision !== revision) && <p role="status">Loading questions and keys…</p>}
      {preview && version && version.revision === revision && <>
        <h3 className="text-base font-bold wrap-anywhere">{version.title}</h3>
        <p className="meta">{version.program} · Version {revision} · {version.question_count} questions · {version.duration_minutes} minutes</p>
        {version.history.length > 1 && <div className="bar my-3" role="group" aria-label="Version history">
          {version.history.map(v => <button key={v.revision} type="button" className={'btn'+(revision===v.revision?' primary':'')}
            aria-pressed={revision===v.revision} onClick={() => setRevision(v.revision)}>Version {v.revision} · {v.question_count} questions</button>)}
        </div>}
        <div className="mt-4">{version.questions.map((q,i) => <article key={i} className="line">
          <div className="grow"><h4 className="stem">{i+1}. {q.question_text}</h4><p className="meta">{q.category}</p>
            {q.choices.map((c,j) => <p className={c.is_correct ? 'key' : 'meta'} key={j}>
              {c.is_correct ? 'Correct answer · ' : String.fromCharCode(65+j)+' · '}{c.text}</p>)}
          </div></article>)}</div>
      </>}
    </div>
  </DialogShell>
}

export default function AssessmentTemplates({ role }) {
  const [params, setParams] = useState({})
  const [refresh, setRefresh] = useState(0)
  const [result,setResult] = useState(null)
  const [modal,setModal] = useState(null)
  const [message,setMessage] = useState('')
  const key = JSON.stringify([params,refresh])
  const loading = result?.key !== key
  const data = result?.data
  useEffect(() => {
    const controller = new AbortController()
    const timer = setTimeout(() => api.get(url,{params,signal:controller.signal})
      .then(response => { if (!controller.signal.aborted) setResult({key,data:response.data}) })
      .catch(e => { if (!controller.signal.aborted) setResult({key,error:requestErrorMessage(e)}) }), params.search ? 220 : 0)
    return () => { clearTimeout(timer); controller.abort() }
  }, [params,key])
  function reload() { setRefresh(x => x+1) }
  function action(row,name,label = actions[name]) {
    return <button type="button" className="btn" onClick={() => setModal({row,action:name})}>{label}</button>
  }
  return <>
    {message && <p className="key" role="status">{message}</p>}
    <section className="panel" aria-label="Saved assessments">
      <BankFilters {...{data,params,loading,refresh,reload}} templates error={result?.error} apply={next => {setMessage('');setParams({...next,page:1})}}/>
      {loading ? <p className="tools" role="status">Loading assessments…</p>
        : result.error ? <div role="alert" className="line">{result.error}<button className="btn" type="button" onClick={reload}>Retry</button></div>
        : <>
          {!data.items.length && <div className="line"><div>
            <h2 className="stem">No saved assessments here</h2>
            <p className="meta">{data.available ? 'Try clearing the filters.' : 'Publish an assessment to save the questions and answer keys together. Drafts stay in Assessments.'}</p>
          </div></div>}
          {data.items.map(row => <article key={row.id} className="line">
            <div className="grow">
              <h2 className="text-sm font-semibold">{row.title}</h2>
              <p className="meta">{row.question_count} {row.question_count===1?'question':'questions'} · {row.duration_minutes} min · Version {row.revision} · {row.program}{row.framework && ' · '+row.framework+' v'+row.framework_version}</p>
              <p className="meta">{row.mine ? 'You' : row.creator || 'Program staff'} · {row.shared_revision===0 ? 'Private'
                : row.shared_revision===row.revision ? 'Shared with program' : 'Private version · Version '+row.shared_revision+' shared'}</p>
            </div>
            <div className="bar">
              {action(row,'preview',row.mine && row.revision>1?'Preview & history':'Preview')}
              {!row.archived && <>
                {row.mine && <OpenForm row={row} role={role} editing/>}
                {row.mine && row.program_id && row.shared_revision!==row.revision && action(row,'share')}
                {row.mine && !!row.shared_revision && action(row,'private')}
                {(row.mine || role==='admin') && action(row,'archive','Archive')}
                <OpenForm row={row} role={role}/>
              </>}
              {row.archived && (row.can_restore ? action(row,'restore','Restore') : <span className="meta">Archived by administrator</span>)}
            </div>
          </article>)}
        </>}
    </section>
    {data && !loading && <nav aria-label="Assessment bank pages"><Pagination page={data.page} total={data.total}
      onPage={page => setParams({...params,page})}/></nav>}
    {modal && <TemplateDialog {...modal} role={role} close={() => setModal(null)}
      done={text => {setModal(null);setMessage(text);reload()}}/>}
  </>
}
