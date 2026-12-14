import { useSyncExternalStore } from 'react'
import { queryStore } from './queryStore'
import { readBrowserSession } from './sessionRenewal'
import api from './axios'
import { applyDataChange, useApi } from '../hooks/useApi'

export const NOTIFICATION_BELL_URL = '/api/notifications/?limit=8'

export function useInbox(url = NOTIFICATION_BELL_URL) {
  const result = useApi(url)
  // A failed background GET keeps last-good data. Expose its retry state too.
  const failed = useSyncExternalStore(queryStore.observe, () => Boolean(queryStore.error(url)))
  return { ...result, error: result.error || failed }
}

export async function updateNotice(action, { id, through } = {}) {
  const url = id ? `/api/notifications/${id}/read-state/` : '/api/notifications/read-state/'
  const session = readBrowserSession().id
  try {
    const { data } = await api.post(url, { action, ...(through ? { through } : {}) })
    if (session === readBrowserSession().id) return data
  } catch (error) {
    if (session === readBrowserSession().id) throw error
  } finally {
    // Reconcile even if a response was lost after the write committed.
    if (session === readBrowserSession().id) applyDataChange({ topics: ['notifications'] })
  }
}
