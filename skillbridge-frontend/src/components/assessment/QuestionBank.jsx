import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import AssessmentTemplates from './AssessmentTemplates'
import api from '../../api/axios'
import { requestErrorMessage } from '../../api/requestErrors'
import DialogShell from '../DialogShell'
import { BookmarkIcon, BookOpenIcon } from '../Icons'
import BankFilters from './BankFilters'
import Pagination from '../Pagination'
import { bankItem, duplicateKey, issue, matchBankCategory, toStaged } from '../../utils/questionBank'
import './questionBank.css'

const url = '/api/question-bank/'
const types = { mcq: 'Multiple choice', truefalse: 'True / False', identification: 'Identification' }
const ref = ({ id, revision }) => ({ id, revision })
const count = n => n === 1 ? '1 question' : n + ' questions'
const toggle = (list, value) => list.includes(value) ? list.filter(x => x !== value) : [...list, value]

function Answers({ item }) {
  return <div className="mt-2 space-y-1">
    {item.choices.map((c, i) => <p key={i} className={c.is_correct ? 'key' : 'meta'}>
      {c.is_correct ? 'Correct answer · ' : String.fromCharCode(i + 65) + ' · '}{c.text}
    </p>)}
  </div>
}

function SaveDialog({ questions, programId, assessmentId, close }) {
  const items = questions.map(bankItem)
  const ready = items.flatMap((item, i) => issue(item) ? [] : [i])
  const [picked, pick] = useState([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [duplicate, setDuplicate] = useState(false)
  const [nonce, setNonce] = useState(() => crypto.randomUUID())
  function select(next) {
    pick(next)
    setError('')
    setDuplicate(false)
    setNonce(crypto.randomUUID())
  }
  async function save() {
    setBusy(true)
    try {
      await api.post(url, { program_id: Number(programId), assessment_id: assessmentId, request_id: nonce,
        items: picked.map(i => items[i]), allow_duplicates: duplicate })
      close('Saved ' + count(picked.length) + ' privately. You can share them in Question Bank.')
    } catch (e) {
      setError(requestErrorMessage(e))
      setDuplicate(Boolean(e.response?.data?.duplicate))
    } finally { setBusy(false) }
  }
  return <DialogShell size="bank" title="Save to bank" description="Choose questions to save privately."
    onClose={() => !busy && close()} closeDisabled={busy}
    footer={<div className="qb">
      {error && <p role="alert" className="warning mb-2">{error}</p>}
      <div className="bar spread"><span>{picked.length} selected</span>
        <button type="button" className="btn primary" onClick={save} disabled={busy || !picked.length}>
          {busy ? 'Saving…' : duplicate ? 'Save duplicates anyway' : 'Save privately'}
        </button></div>
    </div>}>
    <div className="qb qb-scroll">
      <div className="bar spread mb-4"><p>Only you can access these questions until you share them.</p>
        <button type="button" className="btn" disabled={busy || !ready.length}
          onClick={() => select(picked.length === ready.length ? [] : ready)}>{picked.length && picked.length === ready.length ? 'Clear selection' : 'Select all ready'}</button></div>
      {items.map((item, i) => <label className="line" key={i}>
        <input type="checkbox" disabled={busy || !!issue(item)} checked={picked.includes(i)} onChange={() => select(toggle(picked, i))} />
        <span className="grow"><span className="stem">{i+1}. {item.question_text || 'Empty question'}</span>
          <span className={'block ' + (issue(item) ? 'warning' : 'meta')}>{issue(item) || types[item.question_type]}</span></span>
      </label>)}
    </div>
  </DialogShell>
}

export function BankActions({ questions, programId, framework, categories, onAdd, assessmentId, disabled, locked, heading, modes }) {
  const [mode, setMode] = useState('')
  const [message, setMessage] = useState('')
  const hasCopies = questions.some(q => q.bank)
  const available = Boolean(framework?.id && programId)
  function close(text = '') {
    setMode('')
    setMessage(text)
  }
  const save = available && <button type="button" aria-haspopup="dialog"
    className="inline-flex min-h-11 cursor-pointer items-center gap-2 rounded-lg px-2 text-xs font-semibold text-gray-700 hover:bg-gray-100 focus-visible:outline-2 focus-visible:outline-green-700 disabled:opacity-50 dark:text-gray-200 dark:hover:bg-gray-800"
    disabled={disabled || !questions.length} onClick={() => setMode('save')}><BookmarkIcon />Save to bank</button>
  const add = available && !locked && <button type="button" aria-haspopup="dialog"
    className="inline-flex min-h-11 cursor-pointer items-center justify-center gap-2 rounded-xl border border-green-600 bg-green-50 px-4 text-xs font-semibold text-green-800 hover:bg-green-100 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-green-700 disabled:opacity-50 dark:border-green-600 dark:bg-green-950 dark:text-green-200 dark:hover:bg-green-900"
    disabled={disabled} onClick={() => setMode('pick')}><BookOpenIcon />Add from bank</button>
  return <>
    {heading ? <>
      <div className="flex flex-wrap items-center justify-between gap-x-3 border-b border-gray-100 px-4 py-3 sm:px-6 dark:border-gray-800">{heading}{save}</div>
      <div className="flex flex-col gap-3 px-4 pt-4 sm:flex-row sm:flex-wrap sm:items-center sm:justify-between sm:px-6">{modes}{add}</div>
    </> : available && <div className="flex flex-wrap items-center gap-2">{add}{save}</div>}
    {!available && <p className="px-4 pt-3 text-xs text-gray-600 sm:px-6 dark:text-gray-300">Question Bank requires a program and a saved skill set.</p>}
    {available && <div className={heading ? 'qb px-4 sm:px-6' : 'qb'}>
      {message && <p role="status" className="key mt-2">{message}</p>}
      {hasCopies && !assessmentId && <p className="meta">Save the assessment to keep bank copies. Device autosave skips these questions and their keys.</p>}
      {mode === 'save' && <SaveDialog {...{ questions, programId, assessmentId, close }} />}
      {mode === 'pick' && <Library key={framework.id} target={{ programId, framework, questions, categories }}
        onClose={() => close()} onAdd={rows => { onAdd(rows); close('Added ' + count(rows.length) + ' for review. Save the assessment to keep them.') }} />}
    </div>}
  </>
}

function Review({ items, target, back, add }) {
  const { categories, framework, questions } = target
  const matches = items.map(row => matchBankCategory(row, categories, framework.id))
  const [mapped, setMapped] = useState(() => matches.map(match => match.id))
  const seen = new Set(questions.map(q => duplicateKey(bankItem(q))))
  const duplicates = items.map(row => {
    const key = duplicateKey(row)
    const has = seen.has(key)
    seen.add(key)
    return has
  })
  const [confirmed, confirm] = useState(false)
  const selected = mapped.map(id => categories.find(c => c.id === id))
  return <DialogShell size="bank" title="Review bank copies" description="Check categories and keys before adding." onClose={back}
    footer={<div className="qb bar spread">
      <button className="btn" type="button" onClick={back}>Back to selection</button>
      {duplicates.some(Boolean) && <label className="pick"><input type="checkbox" checked={confirmed} onChange={e => confirm(e.target.checked)}/>Include possible duplicates</label>}
      <button className="btn primary" type="button" disabled={selected.some(c => !c) || (duplicates.some(Boolean) && !confirmed)}
        onClick={() => add(items.map((row,i) => toStaged(row, selected[i], framework.id)))}>Add {count(items.length)}</button>
    </div>}>
    <div className="qb qb-scroll">
      <p className="mb-4">Copies are independent. Save the assessment to keep them.</p>
      {items.map((row,i) => <article className="line" key={row.id}>
        <div className="grow">
          <h3 className="stem">{i+1}. {row.question_text}</h3>
          <p className="meta">{row.category} · {row.framework} v{row.version}</p>
          {duplicates[i] && <p className="warning">Possible duplicate in this assessment or selection</p>}
          <Answers item={row}/>
        </div>
        <label className="field grow">{matches[i].id ? 'Destination category' : 'Review category for this skill set'}
          <select className="control" value={mapped[i] || ''} onChange={e => setMapped(mapped.map((id,j) => i === j ? Number(e.target.value) : id))}>
            <option value="">Choose a category</option>
            {categories.map(c => <option key={c.id} value={c.id}>{c.name}{matches[i].suggestion === c.id ? ' (suggested)' : ''}</option>)}
          </select>
        </label>
      </article>)}
    </div>
  </DialogShell>
}

function Manage({ row, action, onClose, done }) {
  const [item, setItem] = useState(null)
  const [categories, setCategories] = useState([])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [duplicate, confirm] = useState(false)
  const headings = { preview:'Answer preview', edit:'Edit question', share:'Share with program', private:'Make private',
    archive:'Archive question', restore:'Restore question' }
  const details = {
    share:'All currently assigned instructors in ' + row.program + ' and administrators will be able to preview the answer key and reuse this question.',
    private:'Only you will see this bank entry. Copies already added to assessments will remain in place.',
    archive:'This stops new copies. Existing assessments and scores stay unchanged.',
    restore:'The question will return to ' + (row.shared ? 'the shared bank for ' + row.program : 'your private bank') + '.',
    edit:'Changes apply to future copies. Existing assessments keep their own answers.',
  }
  useEffect(() => {
    if (!['preview','edit'].includes(action)) return
    const controller = new AbortController()
    const config = {signal:controller.signal}
    async function load() {
      try {
        const result = await api.post(url+'preview/', {items:[ref(row)],archive:row.archived}, config)
        const next = result.data.items[0]
        if (action === 'edit') {
          const catalog = await api.get('/api/management/programs/'+row.program_id+'/frameworks/'+row.framework_id+'/authoring/',config)
          setCategories(catalog.data.categories)
          if (next.question_type === 'mcq') while (next.choices.length < 4) next.choices.push({text:'',is_correct:false})
        }
        setItem(next)
      } catch (e) { if (!controller.signal.aborted) setError(requestErrorMessage(e)) }
    }
    load()
    return () => controller.abort()
  }, [action,row])
  function update(values) {
    setItem({ ...item, ...values })
    confirm(false)
    setError('')
  }
  async function commit() {
    setBusy(true)
    try {
      const changes = action === 'edit' ? { item: { ...item, choices:item.choices.filter(c => c.text.trim()) } } : {}
      await api.patch(url+row.id+'/', {action,revision:row.revision,...changes,allow_duplicates:duplicate})
      done({edit:'Question updated.',share:'Shared with '+row.program+'.',private:'Question made private.',
        archive:'Question archived.',restore:'Question restored.'}[action])
    } catch (e) {
      setError(requestErrorMessage(e))
      confirm(Boolean(e.response?.data?.duplicate))
    } finally { setBusy(false) }
  }
  return <DialogShell title={headings[action]} description={row.program+' · '+row.category} size="collection"
    closeDisabled={busy} onClose={() => !busy && onClose()} footer={<div className="qb">
      {error && <p role="alert" className="warning mb-2">{error}</p>}
      <div className="bar spread"><button type="button" className="btn" disabled={busy} onClick={onClose}>{action==='preview'?'Close':'Cancel'}</button>
        {action !== 'preview' && <button type="button" className="btn primary" onClick={commit} disabled={busy || (action==='edit' && !item)}>
          {busy ? 'Saving…' : duplicate ? 'Save duplicates anyway' : action==='edit' ? 'Save changes' : headings[action]}
        </button>}</div></div>}>
    <div className="qb qb-scroll">
      {action !== 'edit' && <p className="stem">{row.question_text}</p>}
      <p className="meta">{row.category} · {row.framework} v{row.version} · Revision {row.revision}</p>
      {details[action] && <p className="note">{details[action]}</p>}
      {!item && !error && ['edit','preview'].includes(action) && <p role="status">Loading question…</p>}
      {item && action==='preview' && <Answers item={item}/>}
      {item && action==='edit' && <fieldset aria-label="Edit bank entry" disabled={busy} className="space-y-3">
        <label className="field">Question<textarea aria-label="Question" className="control" rows="3" value={item.question_text} onChange={e => update({question_text:e.target.value})}/></label>
        <label className="field">Category<select className="control" value={item.category_id} onChange={e => update({category_id:Number(e.target.value)})}>
          {categories.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
        {item.question_type==='identification' ? <label className="field">Correct answer<input className="control" value={item.correct_answer} onChange={e => update({correct_answer:e.target.value})}/></label>
          : <><p>Choose the correct answer.</p>{item.choices.map((c,i) => <div key={i} className="bar">
            <input type="radio" name="correct" aria-label={'Mark choice '+(i+1)+' correct'} checked={c.is_correct}
              onChange={() => update({choices:item.choices.map((x,j) => ({...x,is_correct:j===i}))})}/>
            <input className="control grow" aria-label={'Choice '+(i+1)} value={c.text} readOnly={item.question_type==='truefalse'}
              onChange={e => update({choices:item.choices.map((x,j) => i===j?{...x,text:e.target.value}:x)})}/>
          </div>)}</>}
      </fieldset>}
    </div>
  </DialogShell>
}

function Library({ target, onClose, onAdd }) {
  const defaults = target ? {program:target.programId, framework:String(target.framework.id)} : {}
  const [params, setParams] = useState(defaults)
  const [refresh, setRefresh] = useState(0)
  const [result, setResult] = useState(null)
  const [message, setMessage] = useState('')
  const [selected, setSelected] = useState([])
  const [modal, setModal] = useState(null)
  const [review, setReview] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const key = JSON.stringify([params,refresh])
  const data = result?.data
  const loading = result?.key !== key
  useEffect(() => {
    const controller = new AbortController()
    const timer = setTimeout(() => api.get(url,{params, signal:controller.signal})
      .then(response => { if (!controller.signal.aborted) setResult({key,data:response.data}) })
      .catch(e => { if (!controller.signal.aborted) setResult({key,error:requestErrorMessage(e)}) }), params.search ? 240 : 0)
    return () => { clearTimeout(timer); controller.abort() }
  }, [key,params])

  function change(name,value) {
    setParams({ ...params, page:1, [name]:value })
    setMessage('')
  }
  function reload() { setRefresh(v => v+1) }
  function select(row) {
    setError('')
    setSelected(selected.some(r => r.id === row.id) ? selected.filter(r => r.id !== row.id) : [...selected,ref(row)])
  }
  async function preview() {
    setBusy(true)
    setError('')
    try {
      const response = await api.post(url+'preview/', {items:selected})
      setReview(response.data.items)
    } catch (e) {
      const stale = e.response?.data?.stale_ids?.map(Number)
      if (stale?.length) {
        setSelected(list => list.filter(r => !stale.includes(r.id)))
        reload()
      }
      setError(requestErrorMessage(e) + (stale?.length ? ' Removed '+stale.length+' unavailable selections.' : ''))
    } finally { setBusy(false) }
  }

  function action(row, name, label) {
    return <button type="button" className="btn" disabled={busy} onClick={() => setModal({row,action:name})}>{label}</button>
  }
  const content = <div className="qb">
    {message && <p role="status" className="note key">{message}</p>}
    <section className="panel" aria-label="Bank questions">
      <BankFilters {...{data,params,target,loading,reload,refresh}} error={result?.error} apply={next => { setParams({...next,page:1}); setMessage('') }}/>
      {loading ? <p className="tools" role="status">Loading questions…</p>
        : result.error ? <div className="line" role="alert">{result.error}<button type="button" className="btn" onClick={reload}>Retry</button></div>
        : <>
          {!data.items.length && <div className="line"><div><h3 className="stem">No questions here yet</h3>
            <p className="meta">Check the filters or use Save to bank in the assessment editor.</p></div></div>}
          {data.items.map(row => <article className="line" key={row.id}>
            <div className="grow">
              <label className="pick">
                {target && <input type="checkbox" disabled={busy} checked={selected.some(r => r.id === row.id)} onChange={() => select(row)}/>}
                <span><span className="stem">{row.question_text}</span>
                  <span className="block meta">{row.category} · {types[row.question_type]} · {row.program} · {row.framework} v{row.version}</span>
                  <span className="block meta">{row.shared?'Program shared':'Private'} · {row.mine?'You':row.creator || 'Program staff'}{row.used?' · Used in your assessments':''}</span>
                  {row.needs_review && <span className="block warning">Review the category before reuse</span>}
                </span>
              </label>
            </div>
            <div className="bar">
              {action(row,'preview','Preview')}
              {!target && !row.archived && row.mine && <>{action(row,'edit','Edit')}
                {row.shared ? action(row,'private','Make private') : action(row,'share','Share with program')}</>}
              {!target && (data.admin || row.mine) && (row.archived
                ? row.can_restore ? action(row,'restore','Restore') : <span className="meta">Archived by administrator</span>
                : action(row,'archive','Archive'))}
            </div>
          </article>)}
        </>}
    </section>
    {data && !loading && <nav aria-label="Question bank pages" className="mt-3"><Pagination total={data.total} page={data.page} onPage={n => change('page',n)}/></nav>}
    {modal && <Manage {...modal} onClose={() => setModal(null)} done={text => {setModal(null); setMessage(text); reload()}}/>}
  </div>
  if (!target) return content
  return <DialogShell size="bank" title="Add from bank" description="Select questions across pages and review their answers." onClose={onClose}
    footer={<div className="qb">
      {error && <p role="alert" className="warning mb-2">{error}</p>}
      <div className="bar spread">
        <span role="status">{selected.length} selected</span>
        <button type="button" className="btn" disabled={busy || !selected.length} onClick={() => setSelected([])}>Clear selection</button>
        <button type="button" className="btn primary" disabled={busy || !selected.length} onClick={preview}>{busy?'Checking…':'Review selection'}</button>
      </div></div>}>
    <div className="qb-scroll">{content}</div>
    {review && <Review items={review} target={target} back={() => setReview(null)} add={onAdd}/>}
  </DialogShell>
}

export default function QuestionBank({ role }) {
  const [query, setQuery] = useSearchParams()
  const individual = query.get('tab') === 'questions'
  return <section aria-label="Question library" className="qb mx-auto w-full max-w-6xl space-y-5 p-4 sm:p-6">
    <header className="bar spread">
      <div className="grow"><h1 className="text-xl font-bold">Question Bank</h1>
        <p className="meta">{individual ? 'Save selected questions from the assessment editor. Share them when ready.' : 'Published assessments are saved privately. Review a copy before assigning it to another batch.'}</p></div>
      <Link className="btn primary" to={'/'+role+'/assessment/create'}>Create assessment</Link>
    </header>
    <nav className="bar border-b border-gray-200 dark:border-gray-700" aria-label="Bank sections">
      {['Assessments','Individual questions'].map((label,index) => <button key={label}
        type="button" aria-pressed={individual === Boolean(index)} className="min-h-11 border-b-2 border-transparent px-3 font-semibold aria-pressed:border-green-600 aria-pressed:text-green-800 dark:aria-pressed:text-green-300"
        onClick={() => setQuery(index ? {tab:'questions'} : {})}>{label}</button>)}
    </nav>
    {individual ? <Library/> : <AssessmentTemplates role={role}/>}
  </section>
}
