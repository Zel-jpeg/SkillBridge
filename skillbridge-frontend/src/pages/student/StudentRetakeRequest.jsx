import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import api from '../../api/axios'
import { useApi, invalidateCache, fetchWithDedup, updateCachedData } from '../../hooks/useApi'
import RetakeEvidence from '../../components/RetakeEvidence'
import RetakeImageUpload from '../../components/RetakeImageUpload'
import { CheckCircleIcon, ChevronRightIcon, ClockIcon, InfoCircleIcon } from '../../components/Icons'
import { useToast } from '../../context/ToastContext'
import { manilaTime } from '../../utils/activityTime'

const field = 'mt-2 w-full rounded-xl border border-gray-300 bg-white p-3 text-sm text-gray-900 focus:border-green-600 focus:outline-2 focus:outline-green-600 disabled:opacity-50 dark:border-gray-700 dark:bg-gray-950 dark:text-white'
const primary = 'inline-flex min-h-11 cursor-pointer items-center justify-center rounded-xl bg-green-700 px-5 py-2.5 text-sm font-semibold text-white hover:bg-green-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-green-600 disabled:cursor-not-allowed disabled:opacity-50'
const statusDetails = {
  pending: { title: 'Awaiting review', text: 'Your instructor will review your request. Check here or in Notifications for their decision.', Icon: ClockIcon, tone: 'bg-amber-50 text-amber-950 dark:bg-amber-950 dark:text-amber-100' },
  approved: { title: 'Retake approved', text: 'Open your assessment list to see when you can start the retake.', Icon: CheckCircleIcon, tone: 'bg-green-50 text-green-950 dark:bg-green-950 dark:text-green-100' },
  declined: { title: 'Retake declined', text: 'Any note from your instructor is shown below.', Icon: InfoCircleIcon, tone: 'bg-gray-100 text-gray-900 dark:bg-gray-800 dark:text-gray-100' },
}
export default function StudentRetakeRequest() {
  const { assessmentId } = useParams()
  const { showToast } = useToast()
  const url = /^\d+$/.test(assessmentId || '') ? `/api/assessments/${assessmentId}/retake-request/` : null
  const { data, loading, error } = useApi(url)
  const [explanation, setExplanation] = useState(''), [noImage, setNoImage] = useState(''), [image, setImage] = useState(null)
  const [saving, setSaving] = useState(false), [submitError, setSubmitError] = useState('')
  const requestId = useRef(null)
  const pending = useRef(false)
  const statusHeading = useRef(null)
  const request = data?.request
  const status = statusDetails[request?.status]

  useEffect(() => {
    if (requestId.current && status) statusHeading.current?.focus()
  }, [status])

  async function submit(event) {
    event.preventDefault()
    if (pending.current || !data?.can_request) return
    pending.current = true
    setSaving(true); setSubmitError('')
    requestId.current ||= crypto.randomUUID()
    const form = new FormData()
    form.append('payload', JSON.stringify({ request_id: requestId.current, attempt_started_at: data.attempt_started_at,
      explanation: explanation.trim(), no_image_reason: noImage.trim() }))
    if (image) form.append('image', image.file)
    try {
      const result = await api.post(url, form)
      updateCachedData(url, { ...data, can_request: false, request: result.data.request })
      invalidateCache('/api/assessments/'); invalidateCache(url)
      setImage(null)
      showToast('Your retake request was sent for review.')
      void fetchWithDedup(url).catch(() => showToast('Your request was sent. Latest details could not refresh.', 'warning'))
    } catch (failure) { setSubmitError(failure.response?.data?.error || 'We couldn’t confirm your request. Your answers are still here. Select Send retake request to try again.') }
    finally { pending.current = false; setSaving(false) }
  }
  return <section className="mx-auto max-w-3xl px-4 py-6 text-gray-900 dark:text-gray-100 sm:px-6 sm:py-8">
    <Link to="/student/assessments" className="mb-4 inline-flex min-h-10 items-center gap-2 rounded-lg px-2 text-sm font-semibold text-green-800 hover:bg-green-50 focus-visible:outline-2 focus-visible:outline-green-600 dark:text-green-300 dark:hover:bg-green-950"><span aria-hidden="true" className="rotate-180"><ChevronRightIcon /></span>Assessments</Link>
    <div className="rounded-2xl border border-gray-200 bg-white p-4 dark:border-gray-800 dark:bg-gray-900 sm:p-6">
      <h1 className="text-2xl font-bold tracking-tight">{request?.status ? 'Retake request' : 'Request a retake'}</h1><p className="mt-1 wrap-anywhere text-sm text-gray-600 dark:text-gray-300">{data?.assessment}</p>
      {loading && <p role="status" className="mt-4">Loading request…</p>}
      {(error || !url) && <div role="alert" className="mt-4"><p>This assessment request is unavailable.</p>{url && <button className="min-h-11 underline" onClick={() => fetchWithDedup(url).catch(() => {})}>Retry</button>}</div>}
      {request?.status && <div className="mt-5 space-y-4 wrap-anywhere text-sm">
        {status && <div className={`flex items-start gap-3 rounded-xl p-3.5 ${status.tone}`}>
          <span aria-hidden="true" className="mt-0.5 shrink-0"><status.Icon size={20} /></span>
          <div><h2 ref={statusHeading} tabIndex={-1} className="font-semibold">{status.title}</h2><p className="mt-1 leading-relaxed">{status.text}</p></div>
        </div>}
        {request.requested_at && <p className="text-xs text-gray-600 dark:text-gray-300">Sent {manilaTime(request.requested_at)}</p>}
        <div className="space-y-3 rounded-xl border border-gray-200 p-4 dark:border-gray-800">
          <div><h2 className="font-semibold">Your explanation</h2><p className="mt-1 whitespace-pre-wrap text-gray-700 dark:text-gray-300">{request.explanation}</p></div>
          {request.review_note && <div><h2 className="font-semibold">Instructor’s response</h2><p className="mt-1 whitespace-pre-wrap text-gray-700 dark:text-gray-300">{request.review_note}</p></div>}
          {request.no_image_reason && <div><h2 className="font-semibold">Why no image is available</h2><p className="mt-1 whitespace-pre-wrap text-gray-700 dark:text-gray-300">{request.no_image_reason}</p></div>}
          {request.has_image && <RetakeEvidence assessmentId={assessmentId} studentId={data.student_id} />}
        </div>
        <Link className={primary} to="/student/assessments">Back to assessments</Link>
      </div>}
      {data && !data.can_request && !data.request?.status && <p className="mt-4 text-sm">{data.retake_allowed ? 'Your retake is already approved. Return to the assessment card to start.' : 'A request is available after a finalized or expired attempt in an active, unarchived assessment.'}</p>}
      {data?.can_request && <form onSubmit={submit} className="mt-6 space-y-5">
        <p className="rounded-xl bg-gray-50 p-3 text-sm leading-relaxed text-gray-700 dark:bg-gray-800 dark:text-gray-200">Tell your instructor what happened and why you need another attempt. Your current score stays in place while they review the request.</p>
        {data.status === 'in_progress' && <p className="rounded-xl bg-amber-50 p-3 text-sm text-amber-950 dark:bg-amber-950 dark:text-amber-100">Your previous attempt expired. Sending this request preserves the last saved draft for your instructor’s review. The attempt stays incomplete.</p>}
        <div><label className="block text-sm font-medium">Explanation (30–500 characters)<textarea required minLength={30} maxLength={500} aria-describedby="retake-explanation-count" rows={5} className={field} value={explanation} disabled={saving} onChange={event => setExplanation(event.target.value)} /></label>
          <p id="retake-explanation-count" className="mt-1 text-right text-xs text-gray-600 dark:text-gray-300">{explanation.length}/500 characters</p>
        </div>
        <RetakeImageUpload image={image} disabled={saving} onChange={selected => { setImage(selected); setSubmitError('') }} />
        {!image && <label className="block text-sm font-medium">Why no image is available (15–500 characters)<textarea required minLength={15} maxLength={500} rows={3} className={field} value={noImage} disabled={saving} onChange={event => setNoImage(event.target.value)} /></label>}
        {submitError && <p role="alert" className="rounded-xl bg-red-50 p-3 text-sm text-red-900 dark:bg-red-950 dark:text-red-100">{submitError}</p>}
        <div className="flex flex-col gap-2 border-t border-gray-200 pt-4 dark:border-gray-800 sm:flex-row sm:justify-end">
          <Link to="/student/assessments" className="inline-flex min-h-11 items-center justify-center rounded-xl border border-gray-200 px-4 text-sm font-semibold hover:bg-gray-50 focus-visible:outline-2 focus-visible:outline-green-600 dark:border-gray-700 dark:hover:bg-gray-800">Cancel</Link>
          <button type="submit" disabled={saving} className={primary}>{saving ? 'Sending request…' : 'Send retake request'}</button>
        </div>
      </form>}
      {data?.history?.length > 0 && <details className="mt-6 text-sm"><summary className="min-h-11 cursor-pointer py-3">Previous retake requests</summary>{data.history.map(item => <div key={item.history_id} className="mt-4 space-y-2 border-t border-gray-200 pt-4 dark:border-gray-700"><p className="font-semibold">{item.status}</p><p className="whitespace-pre-wrap break-words">{item.explanation}</p><p className="break-words">{item.review_note}</p>{item.has_image && <RetakeEvidence assessmentId={assessmentId} studentId={data.student_id} historyId={item.history_id} />}</div>)}</details>}
    </div>
  </section>
}
