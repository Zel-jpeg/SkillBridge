import test from 'node:test'
import assert from 'node:assert/strict'
import { bankItem, duplicateKey, issue, matchBankCategory, toStaged } from './questionBank.js'
import { questionImportPayload } from './questionImport.js'
import { writeAuthoringDraft } from './authoringDraft.js'

const category = { id: 43, name: 'Records' }
const item = { id: 7, revision: 2, question_text: 'Keep records?', question_type: 'truefalse',
  category: 'Records', category_id: 43, framework_id: 5,
  choices: [{text:'False',is_correct:true},{text:'True',is_correct:false}] }

test('same-version bank identity is retained and cross-version matches need acceptance', () => {
  assert.equal(matchBankCategory(item,[category],5).id,43)
  assert.deepEqual(matchBankCategory(item,[{...category,id:55}],6),{id:null,suggestion:55})
  assert.equal(matchBankCategory({...item,needs_review:true},[category],5).id,null)
  assert.equal(matchBankCategory(item,[{...category,name:'Renamed'}],5).id,null)
})

test('both editors retain the reference and reordered true/false key', () => {
  const row = toStaged(item,category,5)
  assert.equal(row.correctIdx,1)
  const [saved] = questionImportPayload([row])
  assert.deepEqual(saved.bank,{id:7,revision:2})
  assert.equal(saved.choices[1].is_correct,true)
  assert.deepEqual(bankItem({type:row.type,text:row.question,choices:row.choices,correct:row.correctIdx,categoryId:43}).choices,saved.choices)
})

test('identification preserves case and numeric zero, with no spare choices', () => {
  for (const correct_answer of ['0','MiXeD']) {
    const row=toStaged({...item,question_type:'identification',correct_answer},category,5)
    const [saved]=questionImportPayload([row])
    assert.equal(saved.correct_answer,correct_answer)
    assert.deepEqual(saved.choices,[])
  }
})

test('duplicate check ignores option order and key, incomplete keys cannot save', () => {
  const other = {...item,question_text:'  KEEP  records? ', choices:[...item.choices].reverse().map(c=>({...c,is_correct:false}))}
  assert.equal(duplicateKey(other),duplicateKey(item))
  assert.equal(issue(item),'')
  assert.ok(issue(other))
})

test('device recovery excludes unsaved bank keys without losing other questions', () => {
  let body
  const storage={getItem:()=>JSON.stringify({role:'instructor',id:1}),setItem:(key,value)=>{body=value}}
  writeAuthoringDraft('sb_assessment_draft:instructor:1',{questions:[{text:'manual'}, {bank:{id:1},identAnswer:'private-key'}]},storage)
  assert.deepEqual(JSON.parse(body).questions,[{text:'manual'}])
})
