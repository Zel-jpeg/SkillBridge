import { useEffect, useRef, useState } from 'react'
import { loadLeaflet } from '../../utils/externalServices'
import { LocateIcon } from '../Icons'
import MapStatus from '../MapStatus'

const DEFAULT_CENTER = { lat: 7.3072, lng: 125.6839, zoom: 14 }
const MAX_SUGGESTION_ACCURACY_METERS = 150
const LOCATION_OPTIONS = { enableHighAccuracy: true, maximumAge: 0, timeout: 10000 }

function makeStudentIcon(leaflet) {
  return leaflet.divIcon({
    className: '',
    iconSize: [28, 36],
    iconAnchor: [14, 36],
    html: `<svg xmlns="http://www.w3.org/2000/svg" width="28" height="36" viewBox="0 0 28 36">
      <path fill="#2563eb" stroke="white" stroke-width="2"
        d="M14 1C7.4 1 2 6.4 2 13c0 9.5 12 23 12 23S26 22.5 26 13C26 6.4 20.6 1 14 1z"/>
      <circle fill="white" cx="14" cy="13" r="5"/>
      <circle fill="#2563eb" cx="14" cy="13" r="2.5"/>
    </svg>`,
  })
}

export default function StudentPinMap({ center, pinned, onPin, viewKey }) {
  const container = useRef(null)
  const mapRef = useRef(null)
  const syncMarker = useRef(null)
  const request = useRef(null)
  const [location, setLocation] = useState(null)
  const [mapStatus, setMapStatus] = useState('loading')
  const [mapAttempt, setMapAttempt] = useState(0)
  const visibleLocation = location?.viewKey === viewKey ? location : null
  const currentCenter = visibleLocation?.center ?? center ?? pinned ?? DEFAULT_CENTER
  const latest = useRef({ pinned, currentCenter, onPin, viewKey })

  useEffect(() => {
    latest.current = { pinned, currentCenter, onPin, viewKey }
  }, [pinned, currentCenter, onPin, viewKey])

  useEffect(() => () => { request.current = null }, [])

  useEffect(() => {
    let active = true
    let resize
    loadLeaflet().then(leaflet => {
      if (!active || !container.current) return
      const { currentCenter, pinned } = latest.current
      const map = leaflet.map(container.current)
        .setView([currentCenter.lat, currentCenter.lng], currentCenter.zoom ?? 15)
      mapRef.current = map
      let marker

      function placeManually(position) {
        // The browser cannot cancel getCurrentPosition, so ignore its late callback.
        request.current = null
        setLocation(previous => previous?.loading ? null : previous)
        latest.current.onPin({ lat: position.lat, lng: position.lng })
      }

      syncMarker.current = position => {
        if (!position) {
          marker?.remove()
          marker = null
        } else if (marker) {
          marker.setLatLng([position.lat, position.lng])
        } else {
          marker = leaflet.marker([position.lat, position.lng], {
            icon: makeStudentIcon(leaflet), draggable: true, title: 'OJT location pin',
          }).addTo(map)
          marker.on('dragstart', () => {
            request.current = null
            setLocation(previous => previous?.loading ? null : previous)
          })
          marker.on('dragend', event => placeManually(event.target.getLatLng()))
        }
      }

      syncMarker.current(pinned)
      map.on('click', event => placeManually(event.latlng))
      map.zoomControl.setPosition('bottomright')
      leaflet.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        attribution: '© <a href="https://openstreetmap.org">OpenStreetMap</a>',
        maxZoom: 19,
      }).addTo(map).on('tileerror', () => { if (active) setMapStatus('tiles') })
      resize = window.setTimeout(() => map.invalidateSize(), 100)
      setMapStatus('ready')
    }).catch(() => {
      if (!active) return
      mapRef.current?.remove()
      mapRef.current = null
      syncMarker.current = null
      setMapStatus('error')
    })
    return () => {
      active = false
      window.clearTimeout(resize)
      mapRef.current?.remove()
      mapRef.current = null
      syncMarker.current = null
    }
  }, [mapAttempt])

  const { lat, lng, zoom } = currentCenter
  useEffect(() => {
    // A marker edit should not pan the map. Set the view only for an explicit center.
    if (center || visibleLocation?.center) {
      mapRef.current?.setView([lat, lng], zoom ?? 15, { animate: false })
    }
  }, [center, visibleLocation?.center, lat, lng, zoom])
  useEffect(() => { syncMarker.current?.(pinned) }, [pinned])

  function locate() {
    if (!navigator.geolocation) {
      setLocation({ viewKey, message: 'Location is unavailable in this browser. Place the pin on the map.' })
      return
    }
    const currentRequest = {}
    const originalPin = latest.current.pinned
    request.current = currentRequest
    setLocation({ viewKey, loading: true, message: 'Finding your location…' })
    function finish(result) {
      if (request.current !== currentRequest || latest.current.viewKey !== viewKey) return false
      request.current = null
      const pinChanged = latest.current.pinned !== originalPin
      setLocation(pinChanged ? null : { viewKey, ...result })
      return !pinChanged
    }
    navigator.geolocation.getCurrentPosition(({ coords }) => {
      const { latitude, longitude, accuracy } = coords
      if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) {
        finish({ message: 'Your location was unavailable. Place the pin on the map.' })
        return
      }
      const accurate = Number.isFinite(accuracy) && accuracy <= MAX_SUGGESTION_ACCURACY_METERS
      const position = { lat: latitude, lng: longitude }
      const centered = finish({
        center: { ...position, zoom: accurate ? 17 : 14 },
        message: accurate
          ? 'Check the suggested pin and move it if needed.'
          : 'Your device gave an approximate location. Place or adjust the pin on the map.',
      })
      if (centered && accurate) latest.current.onPin(position)
    }, error => {
      const reason = { 1: 'Location permission was denied.', 2: 'Your location was unavailable.',
        3: 'Finding your location took too long.' }[error.code] ?? 'Your location was unavailable.'
      finish({ message: `${reason} Place the pin on the map.` })
    }, LOCATION_OPTIONS)
  }

  const locating = Boolean(visibleLocation?.loading)
  const locateLabel = locating ? 'Finding your location…' : 'Use my current location'

  return <>
    <div className="@container relative isolate h-[300px] overflow-hidden rounded-xl border border-gray-200 dark:border-gray-700">
      {/* Keep the control outside Leaflet's event target so a tap never drops a pin. */}
      <button type="button" onClick={locate} disabled={locating} aria-busy={locating} title={locateLabel}
        className={`absolute z-10 inline-flex h-11 min-w-11 cursor-pointer items-center justify-center gap-2 rounded-full
          border border-gray-200 bg-white text-sm font-semibold text-green-900 shadow-md @sm:px-4
          motion-safe:transition-colors enabled:hover:bg-green-50 enabled:active:bg-green-100
          focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-green-700 disabled:cursor-wait
          ${mapStatus === 'ready' ? 'top-3 right-3' : 'bottom-7 left-3'}`}>
        {locating
          ? <span aria-hidden="true" className="size-5 rounded-full border-2 border-green-200 border-t-green-700 motion-safe:animate-spin" />
          : <span className="text-green-700"><LocateIcon /></span>}
        <span className="sr-only @sm:not-sr-only">{locateLabel}</span>
      </button>
      <div ref={container} className="absolute inset-0 isolate" />
      <MapStatus status={mapStatus} onRetry={() => {
        setMapStatus('loading')
        setMapAttempt(value => value + 1)
      }} />
      {!pinned && mapStatus === 'ready' && (
        <div className="pointer-events-none absolute bottom-7 left-3 z-10 rounded-full bg-black/70 px-3 py-1.5 text-xs font-medium text-white">
          Tap the map to place a pin
        </div>
      )}
    </div>
    <p role="status" className="mt-2 text-xs leading-5 empty:hidden">{visibleLocation?.message}</p>
  </>
}
