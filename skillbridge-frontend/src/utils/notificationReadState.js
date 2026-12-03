const PREFIX = 'sb-notifications-read:v1:'
const MAX_READ = 500
const RETENTION = 90 * 86_400_000
const severities = ['success', 'info', 'warning', 'danger']
export const NOTIFICATION_LABELS = { danger: 'Needs attention', warning: 'Reminder', success: 'Success', info: 'Update' }

export function notificationSeverity(entry) {
  return severities.includes(entry.severity) ? entry.severity : entry.urgent ? 'danger' : 'info'
}

export function unreadSeverity(entries) {
  return entries.reduce((tone, entry) => severities.indexOf(notificationSeverity(entry)) > severities.indexOf(tone) ? notificationSeverity(entry) : tone, 'success')
}

// Store only opaque presentation fingerprints, never notification text or records.
export function notificationFingerprint(entry, legacy = false) {
  const text = JSON.stringify(!legacy && entry.revision != null
    ? [entry.id, entry.count ?? null, notificationSeverity(entry), entry.revision]
    : [entry.id, entry.title, entry.description, entry.count ?? null, entry.to,
        notificationSeverity(entry), entry.revision ?? null])
  let a = 2166136261, b = 5381
  for (let i = 0; i < text.length; i++) {
    a = Math.imul(a ^ text.charCodeAt(i), 16777619)
    b = Math.imul(b, 33) ^ text.charCodeAt(i)
  }
  return `${(a >>> 0).toString(16).padStart(8, '0')}${(b >>> 0).toString(16).padStart(8, '0')}`
}

export function notificationOwner(storage) {
  try {
    const user = JSON.parse(storage.getItem('sb-user'))
    if (!['student', 'instructor', 'admin'].includes(user?.role) || !/^\d+$/.test(String(user.id))) return null
    return `${PREFIX}${user.role}:${user.id}`
  } catch { return null }
}

export function parseNotificationReads(raw, now = Date.now()) {
  try {
    const rows = JSON.parse(raw)
    if (!Array.isArray(rows)) return []
    return rows.filter(row => Array.isArray(row) && /^[0-9a-f]{16}$/.test(row[0]) &&
      Number.isFinite(row[1]) && row[1] > now - RETENTION && row[1] <= now)
      .sort((a, b) => b[1] - a[1]).slice(0, MAX_READ).map(([fingerprint, time]) => [fingerprint, time])
  } catch { return [] }
}

export function createNotificationReadStore(getStorage, clock = Date.now) {
  const cache = new Map(), listeners = new Set()
  function storage() { try { return getStorage() } catch { return null } }
  function getSnapshot() {
    const source = storage(), owner = notificationOwner(source)
    if (!cache.has(owner)) {
      let raw
      try { raw = owner && source.getItem(owner) } catch { /* In-memory read state still works. */ }
      cache.set(owner, { owner, reads: parseNotificationReads(raw, clock()) })
    }
    return cache.get(owner)
  }
  function emit() { listeners.forEach(listener => listener()) }
  function updateReads(entries, owner, read) {
    const current = getSnapshot()
    // Late actions from a retired session cannot change the current account.
    if (owner !== current.owner || !entries.length) return
    const source = storage()
    let reads = new Map(current.reads)
    if (owner && source && current.persisted !== false) {
      try { reads = new Map(parseNotificationReads(source.getItem(owner), clock())) } catch { /* Keep memory state. */ }
    }
    for (const entry of entries) {
      const fingerprint = notificationFingerprint(entry)
      if (read) {
        reads.set(fingerprint, clock())
      } else {
        reads.delete(fingerprint)
        reads.delete(notificationFingerprint(entry, true))
      }
    }
    const next = parseNotificationReads(JSON.stringify([...reads]), clock())
    let persisted = false
    try {
      if (owner && source) {
        source.setItem(owner, JSON.stringify(next))
        persisted = true
      }
    } catch { /* Keep the live in-memory state. */ }
    cache.set(owner, { owner, reads: next, persisted })
    emit()
  }
  return {
    getSnapshot,
    subscribe(listener) { listeners.add(listener); return () => listeners.delete(listener) },
    invalidate(key) {
      if (key === null || key === 'sb-user' || key === 'sb-role') cache.clear()
      else if (key.startsWith(PREFIX)) cache.delete(key)
      else return
      emit()
    },
    markRead(entries, owner) { updateReads(entries, owner, true) },
    markUnread(entries, owner) { updateReads(entries, owner, false) },
  }
}
