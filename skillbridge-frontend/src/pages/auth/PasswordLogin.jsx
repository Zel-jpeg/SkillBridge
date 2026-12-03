import AuthCard, { AuthAlert } from '../../components/auth/AuthCard'
import AuthPasswordField from '../../components/auth/AuthPasswordField'
import { useLoginPreparation } from '../../hooks/useLoginPreparation'
import { useToast } from '../../context/ToastContext'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import api from '../../api/axios'
import { authDestination } from '../../api/authDestination'
import { resetSessionData } from '../../api/logout'
import { useSession } from '../../context/SessionContext'
import { requestErrorMessage } from '../../api/requestErrors'

export default function PasswordLogin() {
  const { showToast } = useToast()
  const navigate = useNavigate()
  const { establishSession } = useSession()
  const { beginPreparation, completePreparation, isCurrentPreparation } = useLoginPreparation()
  const [preparing, setPreparing] = useState(false)

  const [email,     setEmail]     = useState('')
  const [password,   setPassword]   = useState('')
  const [loading,    setLoading]    = useState(false)
  const [error,      setError]      = useState('')

  // ── Login handler ─────────────────────────────────────────────
  async function handleLogin(e) {
    e.preventDefault()
    if (loading) return
    setError('')

    setLoading(true)
    setPreparing(false)
    const preparation = beginPreparation()
    // Retire the prior identity before the exchange, as Google sign-in does.
    // A late old-session 401 must not expire the new sign-in attempt.
    resetSessionData()
    localStorage.removeItem('sb-token')
    localStorage.removeItem('sb-refresh')

    try {
      const { data } = await api.post('/api/auth/login/', { email: email.trim(), password })
      if (preparation.signal.aborted) return
      if (data.password_change_token) {
        navigate('/account-action', { replace: true, state: { mode: 'first-password', token: data.password_change_token } })
        return
      }
      const user = establishSession(data)
      setPreparing(authDestination(user).endsWith('/dashboard'))
      const destination = await completePreparation(user, preparation)
      if (!destination) return
      showToast('Signed in successfully.')

      navigate(destination, { replace: true, state: user.role === 'student' && user.is_approved === false ? { type: 'student_waiting' } : undefined })
    } catch (err) {
      if (preparation.signal.aborted) return
      const { status, data } = err.response ?? {}
      if (status === 401) {
        setError('Invalid email or password.')
      } else if (status === 403 && data?.error === 'google_required') {
        setError('Sign in with your DNSC Google account.')
      } else {
        setError(requestErrorMessage(err))
      }
    } finally {
      if (isCurrentPreparation(preparation)) {
        setLoading(false)
        setPreparing(false)
      }
    }
  }

  return <AuthCard title="Sign in with email and password" description="Use the email registered with your SkillBridge account."
    footer={<Link to="/login" className="sb-auth-button">Back to sign-in options</Link>}>
    <form className="sb-auth-form" onSubmit={handleLogin}>
      {error && <AuthAlert>{error}</AuthAlert>}
      <div className="sb-auth-field">
        <label htmlFor="login-email">Sign-in email</label>
        <input id="login-email" type="email" className="sb-auth-input" autoComplete="username" autoCapitalize="none"
          spellCheck={false} required maxLength={254} value={email} onChange={event => { setEmail(event.target.value); setError('') }} />
      </div>
      <AuthPasswordField label="Password" autoComplete="current-password" maxLength={4096} value={password} onChange={value => { setPassword(value); setError('') }} />
      <button type="submit" className="sb-auth-button sb-auth-button--primary" disabled={loading}>
        {loading ? <span role="status">{preparing ? 'Preparing your dashboard…' : 'Signing in…'}</span> : 'Sign in'}
      </button>
      <Link to="/forgot-password" className="sb-auth-button">Forgot password?</Link>
    </form>
  </AuthCard>
}
