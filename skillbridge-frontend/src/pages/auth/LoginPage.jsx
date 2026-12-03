import AuthCard, { AuthAlert } from '../../components/auth/AuthCard'
import { useLoginPreparation } from '../../hooks/useLoginPreparation'
import { useToast } from '../../context/ToastContext'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useGoogleLogin } from '@react-oauth/google'
import api from '../../api/axios'
import { authDestination } from '../../api/authDestination'
import { resetSessionData } from '../../api/logout'
import { useSession } from '../../context/SessionContext'
import { ChevronDown, MailIcon } from '../../components/Icons'

const GOOGLE_BUTTON_TEXT = "Continue with DNSC Google Account"

export default function LoginPage() {
  const { showToast } = useToast()
  const navigate = useNavigate()
  const { establishSession } = useSession()
  const { beginPreparation, completePreparation, isCurrentPreparation } = useLoginPreparation()
  const [preparing, setPreparing] = useState(false)
  const [error,   setError]   = useState('')
  const [loading, setLoading] = useState(false)
  const [showHelp, setShowHelp] = useState(false)

  const googleLogin = useGoogleLogin({
    flow: 'implicit',
    onSuccess: async (tokenResponse) => {
      setError('')
      setLoading(true)
      setPreparing(false)
      const preparation = beginPreparation()

      // Stop work belonging to the previous session before exchanging auth.
      resetSessionData()
      localStorage.removeItem('sb-token')
      localStorage.removeItem('sb-refresh')

      try {
        const res = await api.post(
          '/api/auth/google/',
          { token: tokenResponse.access_token }
        )

        if (preparation.signal.aborted) return
        const user = establishSession(res.data)
        setPreparing(authDestination(user).endsWith('/dashboard'))
        const destination = await completePreparation(user, preparation)
        if (!destination) return
        showToast('Signed in successfully.')

        navigate(destination, { replace: true, state: user.role === 'student' && user.is_approved === false ? { type: 'student_waiting' } : undefined })

      } catch (err) {
        if (preparation.signal.aborted) return
        const code = err.response?.data?.error

        if (code === 'not_dnsc') {
          setError('Only @dnsc.edu.ph Google accounts are allowed. Please switch accounts and try again.')
        } else if (code === 'admin_password_required') {
          navigate('/login/password', { replace: true })
        } else if (code === 'email_unverified') {
          setError('Verify your DNSC Google email before signing in.')
        } else if (code === 'manual_required' || code === 'google_identity_changed') {
          setError(err.response.data.message)
        } else if (code === 'account_disabled') {
          setError('This account is inactive. Contact your system administrator.')
        } else if (code === 'pending') {
          navigate('/instructor/pending', { state: { type: 'instructor_waiting' } })
        } else if (code === 'role_selection_required') {
          navigate('/instructor/pending', { state: { type: 'not_enrolled' } })
        } else if (code === 'student_not_enrolled' || code === 'student_pending') {
          navigate('/instructor/pending', {
            state: { type: 'student_waiting' }
          })
        } else if (err.response?.status === 401) {
          setError('Google token was invalid or expired. Please try signing in again.')
        } else if (err.response?.status >= 500) {
          setError('Sign-in is temporarily unavailable. Please try again.')
        } else if (!err.response) {
          setError('Cannot reach the server. Check your connection and try again.')
        } else {
          setError(`Login failed. (${code ?? err.message})`)
        }
      } finally {
        if (isCurrentPreparation(preparation)) {
          setLoading(false)
          setPreparing(false)
        }
      }
    },
    onError: () => {
      setError('Google sign-in was cancelled or blocked. Make sure pop-ups are allowed.')
    },
  })

  return (
    <AuthCard title="Sign in to SkillBridge" description="Use the sign-in method assigned to your account." footer={<>
      <button type="button" onClick={() => setShowHelp(value => !value)} aria-expanded={showHelp} aria-controls="sign-in-help" className="sb-auth-help">
        Need help signing in?<span aria-hidden="true"><ChevronDown size={16} open={showHelp} /></span>
      </button>
      <div id="sign-in-help" className={showHelp ? 'sb-auth-help-content' : 'hidden'}>
        <p><strong>DNSC Google password.</strong> If you forgot it, contact your college IT support through its existing support channel.</p>
        <p><strong>SkillBridge password.</strong> <Link to="/forgot-password" className="font-semibold text-green-800 underline underline-offset-2">Request reset instructions</Link> for your registered email.</p>
        <p><strong>Pending access or enrollment.</strong> Contact your instructor or OJT coordinator for access review.</p>
      </div>
    </>}>
        {error && <AuthAlert>{error}</AuthAlert>}

        <div className="grid auto-rows-fr gap-3">
          <button
            type="button"
            onClick={() => googleLogin()}
            disabled={loading}
            className="sb-auth-button"
          >
            {loading ? (
              <>
                <svg className="motion-safe:animate-spin" aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none">
                  <circle cx="12" cy="12" r="9" stroke="#aaa" strokeWidth="2" strokeDasharray="42" strokeDashoffset="12"/>
                </svg>
                <span role="status">{preparing ? 'Preparing your dashboard…' : 'Signing in…'}</span>
              </>
            ) : (
              <>
                <svg width="20" height="20" viewBox="0 0 48 48" className="shrink-0" aria-hidden="true">
                  <path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z"/>
                  <path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z"/>
                  <path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z"/>
                  <path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.18 1.48-4.97 2.36-8.16 2.36-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z"/>
                </svg>
                {GOOGLE_BUTTON_TEXT}
              </>
            )}
          </button>

          <Link to="/login/password" className="sb-auth-button">
            <span aria-hidden="true" className="shrink-0 text-green-700"><MailIcon size={20} /></span>
            Sign in with email and password
          </Link>
        </div>

    </AuthCard>
  )
}
