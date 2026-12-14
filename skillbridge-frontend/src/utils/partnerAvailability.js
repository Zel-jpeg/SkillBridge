export function issue({ row, action, value }) {
  if (row.partner_archived) return 'Restore the partner in the catalog first.'
  if (action === 'restore' || action === 'archive') {
    if (!row.can_archive || row.archived !== (action === 'restore')) return 'This action is no longer available.'
    if (action === 'archive' && row.approved) return 'Resolve existing approvals first.'
  } else if (!row.can_edit) return 'You cannot edit this opening.'
  if (action === 'update') {
    if (!/^\d{1,10}$/.test(value) || Number(value) > 2147483647) return 'Enter a whole number from 0 to 2,147,483,647.'
    if (Number(value) < row.approved) return 'Allow at least ' + row.approved + ' slots for current approvals.'
  }
  return ''
}

export function reviewItem({ row, action, value }) {
  if (action === 'update' && Number(value) === row.slots) action = 'keep'
  const item = { id: row.id, revision: row.revision, action }
  if (action === 'update') item.slots = Number(value)
  return item
}

export function changeLabel(draft) {
  const { action, slots } = reviewItem(draft)
  const previous = draft.row.slots
  if (action === 'update') return 'Change total from ' + previous + ' to ' + slots
  if (action === 'keep') return 'Keep total at ' + previous
  return (action === 'archive' ? 'Archive' : 'Restore') + ' opening · ' + previous + ' slots'
}

export function receipt(items) {
  const counts = { keep: 0, update: 0, archive: 0, restore: 0 }
  for (const item of items) counts[item.action]++
  return 'Saved · ' + counts.keep + ' kept, ' + counts.update + ' changed, ' +
    counts.archive + ' archived, ' + counts.restore + ' restored. Other openings were left unchanged.'
}
