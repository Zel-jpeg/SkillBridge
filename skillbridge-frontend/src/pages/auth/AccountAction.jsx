import { useEffect, useRef, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { useGoogleLogin } from '@react-oauth/google'
import api from '../../api/axios'
import AuthCard, { AuthAlert } from '../../components/auth/AuthCard'
import AuthPasswordField from '../../components/auth/AuthPasswordField'
import { CheckCircleIcon, MailIcon } from '../../components/Icons'
import { useToast } from '../../context/ToastContext'

const primary = 'sb-auth-button sb-auth-button--primary'
const titles = {
  'verify': 'Verify your email',
  'admin-email': 'Verify your recovery inbox',
  'change-email': 'Confirm your sign-in change',
  'first-password': 'Choose your permanent password',
  'reset': 'Reset your password',
}
const actionDescriptions = {
  verify: 'Confirm the email registered with SkillBridge. Then sign in with the temporary password from your enrollment email.',
  'admin-email': 'Confirm this inbox to receive SkillBridge password reset instructions.',
  'change-email': 'Confirm the requested change to your SkillBridge sign-in.',
  'first-password': 'Replace your temporary password before you sign in.',
  reset: 'Choose a new password for your SkillBridge account.',
}
const completedTitles = { verify: 'Email verified', 'admin-email': 'Recovery inbox verified', 'change-email': 'Sign-in change confirmed', 'first-password': 'Password saved', reset: 'Password reset complete' }

function PasswordRequirements({ password }) {
  const requirements = [
    ['At least 8 characters', [...password].length >= 8],
    ['One uppercase letter', /[A-Z]/.test(password)],
    ['One lowercase letter', /[a-z]/.test(password)],
    ['One number', /[0-9]/.test(password)],
    // Python's whitespace check also includes the four ASCII information separators.
    // eslint-disable-next-line no-control-regex
    ['One special character', /[^\p{L}\p{N}_\p{White_Space}\u{1c}-\u{1f}]/u.test(password)],
  ]
  const metCount = requirements.filter(([, met]) => met).length

  return <div id="new-password-rule" className="sb-auth-requirements sb-auth-password-rules">
    <p><strong>Password requirements</strong></p>
    <ul role="list">
      {requirements.map(([label, met]) => <li key={label} data-met={met}>
        <span className="sb-auth-rule-icon" aria-hidden="true">{met ? <CheckCircleIcon size={15} /> : <span />}</span>
        <span>{label}<span className="sr-only">{met ? ' (met)' : ' (still needed)'}</span></span>
      </li>)}
    </ul>
    <p role="status" className="sr-only">{metCount} of {requirements.length} password requirements met.</p>
  </div>
}

function failureMessage(error) {
  const response = error.response?.data
  const message = response?.password ?? response?.token ?? response?.email ?? response?.error
  return Array.isArray(message) ? message.join(' ') : message || 'We couldn’t complete this request. Please try again.'
}

export default function AccountAction({ forgot = false }) {
  const location = useLocation()
  const fragments = new URLSearchParams(location.hash.slice(1))
  const mode = location.state?.mode ?? fragments.get('mode')
  const token = location.state?.token ?? fragments.get('token')
  const googleChange = mode === 'change-email' && fragments.get('method') === 'google'
  return <AccountActionForm key={JSON.stringify([forgot, mode, token, googleChange])} forgot={forgot} mode={mode} token={token} googleChange={googleChange} />
}

function AccountActionForm({ forgot, mode, token, googleChange }) {
  const { showToast } = useToast()
  const returnTo = googleChange ? '/login' : '/login/password'
  const passwordMode = mode === 'first-password' || mode === 'reset'
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmation, setConfirmation] = useState('')
  const [busy, setBusy] = useState(false)
  const [feedback, setFeedback] = useState('')
  const [error, setError] = useState('')
  const [linkRejected, setLinkRejected] = useState(false)
  const [passwordError, setPasswordError] = useState('')
  const heading = useRef(null)
  const invalidLink = !forgot && (!token || !Object.hasOwn(titles, mode))
  const blocked = invalidLink || linkRejected
  const ConfirmationIcon = forgot ? MailIcon : CheckCircleIcon
  const title = feedback ? forgot ? 'Check your recovery inbox' : completedTitles[mode]
    : blocked ? 'This link can’t be used' : forgot ? 'Forgot password?' : titles[mode]
  const description = feedback || blocked ? undefined : forgot ? 'Enter the email you use to sign in.'
    : googleChange ? 'Sign in with the DNSC Google account for the new address to confirm the change.' : actionDescriptions[mode]

  useEffect(() => {
    if (feedback || linkRejected) heading.current?.focus()
  }, [feedback, linkRejected])

  async function submit(googleToken) {
    if (busy || blocked) return
    setError('')
    setPasswordError('')
    if (passwordMode && password !== confirmation) {
      setPasswordError('Passwords must match.')
      return
    }
    const requestUrl = window.location.href
    const requestKey = window.history.state?.key
    setBusy(true)
    try {
      const { data } = await api.post(forgot ? '/api/auth/forgot-password/' : '/api/auth/account-action/',
        forgot ? { email } : { mode, token, ...(passwordMode ? { password } : {}), ...(googleToken ? { google_token: googleToken } : {}) })
      if (window.location.href !== requestUrl || window.history.state?.key !== requestKey) return
      setFeedback(mode === 'admin-email' ? 'You can now receive password reset instructions at this recovery inbox.'
        : mode === 'verify' ? 'Sign in with your temporary password to finish setting up your account.' : data.message)
      showToast(forgot ? data.message : `${completedTitles[mode]}.`, forgot ? 'info' : 'success')
      setPassword('')
      setConfirmation('')
      if (window.location.hash || mode === 'first-password') {
        const path = window.location.pathname + window.location.search
        window.history.replaceState({ ...window.history.state, usr: null }, '', path)
      }
    } catch (failure) {
      const response = failure.response?.data
      if (passwordMode && response?.password) setPasswordError(failureMessage(failure))
      else {
        if (!forgot && response?.token) setLinkRejected(true)
        setError(failureMessage(failure))
      }
    } finally {
      setBusy(false)
    }
  }

  const googleLogin = useGoogleLogin({
    flow: 'implicit',
    onSuccess: result => submit(result.access_token),
    onError: () => setError('Google sign-in was cancelled. Please try again.'),
  })

  return <AuthCard title={title} description={description} headingRef={heading} footer={<>
    {blocked && (mode === 'reset' ? <Link to="/forgot-password" className={primary}>Request another reset link</Link>
      : <p className="sb-auth-requirements">Contact your coordinator or system administrator for a new verification link.</p>)}
    <Link className={feedback ? primary : 'sb-auth-button'} to={returnTo}>{feedback ? 'Go to sign-in' : 'Back to sign-in'}</Link>
    {!feedback && !blocked && mode === 'reset' && <Link className="sb-auth-button" to="/forgot-password">Request another reset link</Link>}
    {forgot && !feedback && <div className="sb-auth-help-content">
      <p>For a forgotten Google password, use the DNSC account recovery process.</p>
      <p>If you can’t access your inbox, contact your coordinator or system administrator.</p>
    </div>}
  </>}>
    {feedback ? <>
      <div className="sb-auth-confirmation"><span aria-hidden="true"><ConfirmationIcon size={18} /></span><p>{feedback}</p></div>
      {forgot && <p className="sb-auth-requirements">If you don’t see the email in your inbox, check Spam or Junk. If you deleted it, check Trash.</p>}
    </>
      : blocked ? <AuthAlert>{error || 'This link is incomplete. Open the original email or request a new link.'}</AuthAlert>
        : <form className="sb-auth-form" onSubmit={event => {
          event.preventDefault()
          if (googleChange) googleLogin()
          else submit()
        }}>
          {error && <AuthAlert>{error}</AuthAlert>}
          {forgot && <div className="sb-auth-field">
            <label htmlFor="recovery-email">Sign-in email</label>
            <input id="recovery-email" className="sb-auth-input" autoComplete="email" autoCapitalize="none" spellCheck={false} type="email" required maxLength={254}
              value={email} onChange={event => { setEmail(event.target.value); setError('') }} />
          </div>}
          {passwordMode && <>
            <AuthPasswordField label="New password" autoComplete="new-password" describedBy={passwordError ? 'new-password-rule password-error' : 'new-password-rule'}
              minLength={8} maxLength={128} value={password} disabled={busy} invalid={Boolean(passwordError)} onChange={value => { setPassword(value); setPasswordError('') }}>
              <PasswordRequirements password={password} />
            </AuthPasswordField>
            <AuthPasswordField label="Confirm new password" autoComplete="new-password" describedBy={passwordError ? 'password-error' : undefined}
              minLength={8} maxLength={128} value={confirmation} disabled={busy} invalid={Boolean(passwordError)} onChange={value => { setConfirmation(value); setPasswordError('') }} />
            {passwordError && <AuthAlert><p id="password-error">{passwordError}</p></AuthAlert>}
          </>}
          <button type="submit" className={primary} disabled={busy}>{busy ? passwordMode ? 'Saving password…' : forgot ? 'Requesting instructions…' : 'Verifying…' : forgot ? 'Send reset instructions'
            : passwordMode ? 'Save password' : googleChange ? 'Continue with DNSC Google' : mode === 'verify' ? 'Verify email' : 'Confirm'}</button>
        </form>}
  </AuthCard>
}
