import { useState } from 'react'
import api from '../../api/axios'
import { useApi } from '../../hooks/useApi'

const url = '/api/auth/admin-recovery/verify/'

export default function AdminRecoveryCard() {
  const { data } = useApi(url)
  const [pending, setPending] = useState(false)
  const [feedback, setFeedback] = useState('')
  if (!data?.available || data.verified) return null

  async function send() {
    setPending(true)
    try {
      const response = await api.post(url, {})
      setFeedback(response.data.message)
    } catch {
      setFeedback('Could not queue verification. Try again later.')
    } finally {
      setPending(false)
    }
  }

  return <section className="rounded-xl border border-gray-200 p-4 dark:border-gray-800" aria-label="Administrator password recovery">
    <h2 className="font-semibold">Set up administrator password recovery</h2>
    <p className="mt-1 text-sm">Verify the configured recovery inbox to enable password reset.</p>
    <button type="button" disabled={pending} onClick={send} className="mt-3 min-h-10 rounded-lg bg-green-700 px-3 text-sm font-medium text-white disabled:opacity-50">
      {pending ? 'Queueing…' : 'Send verification email'}
    </button>
    {feedback && <p role="status" className="mt-2 text-sm">{feedback}</p>}
  </section>
}
