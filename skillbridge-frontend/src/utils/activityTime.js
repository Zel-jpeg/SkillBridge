const relative = new Intl.RelativeTimeFormat('en', { numeric: 'always' })
const manila = new Intl.DateTimeFormat('en-PH', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Manila' })
const units = [['day', 86400], ['hour', 3600], ['minute', 60]]

export function relativeTime(value, now = Date.now()) {
  const seconds = Math.round((Date.parse(value) - now) / 1000)
  if (!Number.isFinite(seconds)) return ''
  for (const [unit, size] of units) {
    if (Math.abs(seconds) >= size) return relative.format(Math.trunc(seconds / size), unit)
  }
  return 'Just now'
}

export function manilaTime(value) {
  const ms = Date.parse(value)
  return Number.isFinite(ms) ? `${manila.format(ms)} (Manila)` : ''
}
