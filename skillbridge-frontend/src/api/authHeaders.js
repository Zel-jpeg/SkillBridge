export function isAuthenticationRequest(url) {
  return /\/api\/auth\/(login|google|refresh|register-role|forgot-password|account-action)\/?(?:\?|$)/.test(url || '')
}
