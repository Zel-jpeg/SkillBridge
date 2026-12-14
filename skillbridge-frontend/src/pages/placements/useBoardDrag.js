import { useEffect, useRef, useState } from 'react'

// The preview is a snapshot so pointer movement never rerenders the roster.
function lift(press) {
  const layer = document.createElement('div')
  layer.className = 'ab-board ab-float'
  layer.inert = true
  layer.setAttribute('aria-hidden', 'true')
  layer.style.width = press.box.width + 'px'
  const copy = press.source.cloneNode(true)
  copy.removeAttribute('data-student')
  copy.removeAttribute('data-movable')
  const action = copy.querySelector('button')
  if (action) action.remove()
  layer.append(copy)
  document.body.append(layer)
  press.source.setAttribute('data-lifted', '')
  return layer
}

function targetAt(press) {
  const hit = document.elementFromPoint(press.x, press.y)?.closest('.ab-opening, .ab-waiting')
  return hit && press.board.contains(hit) ? hit : null
}

function track(press) {
  const { x, y, layer, box, startX, startY, strip } = press
  layer.style.transform = 'translate3d(' + (x - startX + box.left) + 'px,' + (y - startY + box.top) + 'px,0)'
  const bounds = strip.getBoundingClientRect()
  if (x > bounds.left && x < bounds.right && y > bounds.top && y < bounds.bottom) {
    const edge = (point, low, high) => point < low + 32 ? -10 : point > high - 32 ? 10 : 0
    strip.scrollBy(edge(x, bounds.left, bounds.right), edge(y, bounds.top, bounds.bottom))
  }
  const hit = targetAt(press)
  if (hit !== press.hot) {
    press.hot?.removeAttribute('data-over')
    hit?.setAttribute('data-over', '')
    press.hot = hit
  }
  press.frame = requestAnimationFrame(() => track(press))
}

function release(ref) {
  const press = ref.current
  if (!press) return
  ref.current = null
  cancelAnimationFrame(press.frame)
  press.hot?.removeAttribute('data-over')
  press.source.removeAttribute('data-lifted')
  press.layer?.remove()
  if (press.board.hasPointerCapture(press.id)) press.board.releasePointerCapture(press.id)
}

export default function useBoardDrag(root, onDrop) {
  const active = useRef(null)
  const [drag, setDrag] = useState(null)

  useEffect(() => {
    function cancel() {
      if (!active.current) return
      release(active)
      setDrag(null)
    }
    function key(event) {
      if (event.key === 'Escape') cancel()
    }
    window.addEventListener('keydown', key)
    window.addEventListener('blur', cancel)
    window.addEventListener('resize', cancel)
    return () => {
      release(active)
      window.removeEventListener('keydown', key)
      window.removeEventListener('blur', cancel)
      window.removeEventListener('resize', cancel)
    }
  }, [])

  function start(event, row) {
    const board = root.current
    if (event.pointerType !== 'mouse' || event.button || active.current || event.target.closest('button') ||
        !row.batch || row.reason || board.clientWidth <= 710) return
    const source = event.currentTarget
    board.setPointerCapture(event.pointerId)
    active.current = { id: event.pointerId, startX: event.clientX, startY: event.clientY, board, source, row,
      strip: board.querySelector('.ab-strip'), box: source.getBoundingClientRect() }
  }
  function move(event) {
    const press = active.current
    if (press?.id !== event.pointerId) return
    press.x = event.clientX
    press.y = event.clientY
    if (press.layer || Math.hypot(press.x - press.startX, press.y - press.startY) < 6) return
    press.layer = lift(press)
    setDrag(press.row)
    track(press)
  }
  function finish(event) {
    const press = active.current
    if (press?.id !== event.pointerId) return
    press.x = event.clientX
    press.y = event.clientY
    const hit = press.layer && event.type === 'pointerup' && targetAt(press)
    release(active)
    setDrag(null)
    if (hit) onDrop(press.row, hit.dataset.position ? Number(hit.dataset.position) : null)
  }
  return { drag, start, handlers: { onPointerMove: move, onPointerUp: finish, onPointerCancel: finish, onLostPointerCapture: finish } }
}
