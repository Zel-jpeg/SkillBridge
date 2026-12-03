import api from './axios'
import { applyDataChange } from '../hooks/useApi'

export const NOTIFICATION_BELL_URL = '/api/notifications/?limit=8'

export async function updateNotice(action, { id, through } = {}) {
  const url = id ? `/api/notifications/${id}/read-state/` : '/api/notifications/read-state/'
  const { data } = await api.post(url, { action, ...(through ? { through } : {}) })
  applyDataChange({ topics: ['notifications'] })
  return data
}
