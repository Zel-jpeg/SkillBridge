import { getCachedData, invalidateCache, updateCachedData } from '../../hooks/useApi'

// Setup and My Profile must both publish the confirmed pin before another
// screen seeds its form from the cached student record.
export function cacheSavedProfile(profile) {
  localStorage.setItem('sb-user', JSON.stringify(profile))
  const url = '/api/students/me/'
  const current = getCachedData(url)
  // The profile response omits dashboard-only batch, attempt and placement data.
  updateCachedData(url, current?.id === profile.id ? { ...current, ...profile } : profile)
  invalidateCache(url)
  invalidateCache('/api/student/results/')
}
