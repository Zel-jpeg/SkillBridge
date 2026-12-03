import { useState } from 'react'
import api from '../../api/axios'
import { invalidateCache, useApi } from '../../hooks/useApi'

const field = 'w-full min-h-10 rounded-lg border border-gray-300 bg-white px-3 text-sm dark:border-gray-700 dark:bg-gray-900'
const primary = 'min-h-10 rounded-lg bg-green-700 px-3 text-sm font-medium text-white disabled:opacity-50'

export default function StudentAccessControls({ batchId, studentId }) {
  const [open, setOpen] = useState(false)
  const [email, setEmail] = useState(null)
  const [method, setMethod] = useState(null)
  const [confirmed, setConfirmed] = useState(false)
  const [busy, setBusy] = useState(false)
  const [feedback, setFeedback] = useState(null)
  const url = `/api/instructor/batches/${batchId}/student-access/${studentId}/`
  const { data, error } = useApi(url, { skip: !open })

  async function send(payload) {
    setBusy(true)
    setFeedback(null)
    try {
      const result = await api.post(url, payload)
      setFeedback({ message: result.data.message })
      setConfirmed(false)
      invalidateCache(url)
    } catch (failure) {
      const detail = failure.response?.data
      const message = detail?.error || detail?.email || detail?.detail || detail?.login_method
      setFeedback({ error: true, message: Array.isArray(message) ? message.join(' ') : message || 'The update could not be queued.' })
    } finally {
      setBusy(false)
    }
  }

  return <details className="mx-5 my-3 rounded-xl border border-gray-200 p-3 dark:border-gray-700" onToggle={event => setOpen(event.currentTarget.open)}>
    <summary className="cursor-pointer text-sm font-semibold">Manage student sign-in</summary>
    {error && <p role="alert" className="mt-2 text-sm">This student’s sign-in settings are unavailable.</p>}
    {open && !data && !error && <p role="status" className="mt-2 text-sm">Loading sign-in settings…</p>}
    {data && <form className="mt-3 space-y-3" onSubmit={event => {
      event.preventDefault()
      if (!busy) send({ email: email ?? data.email, login_method: method ?? data.login_method, identity_confirmed: confirmed })
    }}>
      <label className="block text-sm">{(method ?? data.login_method) === 'google' ? 'DNSC email' : 'Email address'}<input type="email" required maxLength={254} className={field} value={email ?? data.email} onChange={event => setEmail(event.target.value)} /></label>
      <label className="block text-sm">Sign-in method<select className={field} value={method ?? data.login_method} onChange={event => setMethod(event.target.value)}>
        <option value="google">Google login</option><option value="manual">Manual login</option>
      </select></label>
      <label className="flex items-start gap-2 text-sm"><input type="checkbox" checked={confirmed} onChange={event => setConfirmed(event.target.checked)} />I verified this student’s identity using the school process.</label>
      <div className="flex flex-wrap gap-3">
        <button className={primary} type="submit" disabled={!confirmed || busy}>Send confirmation</button>
        {data.can_resend && <button type="button" className="min-h-10 text-sm underline" disabled={busy} onClick={() => send({ action: 'resend' })}>Reissue manual invitation</button>}
      </div>
      {feedback && <p role={feedback.error ? 'alert' : 'status'} className="text-sm">{feedback.message}</p>}
    </form>}
  </details>
}
