import { clearAllCache } from '../hooks/useApi'
import { resetPrefetch } from './prefetch.js'
import { closeSSE } from '../hooks/useSSE'
import { ROLE_METADATA } from '../navigation/navigation'
import api from './axios'

export function resetSessionData() {
  resetPrefetch()
  clearAllCache()
  closeSSE()
  try { sessionStorage.removeItem('sb_instructor_students_cache') } catch { /* Storage may be unavailable. */ }
  window.dispatchEvent(new Event('auth:reset'))
}

export function logoutSession(navigate, role = localStorage.getItem('sb-role')) {
  for (const key of ['sb-token', 'sb-refresh', 'sb-role', 'sb-user', 'sb-session-id']) localStorage.removeItem(key)
  resetSessionData()
  navigate(ROLE_METADATA[role]?.loginPath ?? '/login', { replace: true })
}

export async function signOut(navigate, role) {
  const session = localStorage.getItem('sb-session-id')
  try {
    await api.post('/api/auth/sign-out/', {}, { timeout: 2000, _sbSkipRenewal: true })
  } catch {
    // Local logout must work even if the server is unreachable.
  } finally {
    if (localStorage.getItem('sb-session-id') === session) logoutSession(navigate, role)
  }
}
