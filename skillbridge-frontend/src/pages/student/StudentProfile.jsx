import { useToast } from '../../context/ToastContext'
import { geocodeAddress } from '../../utils/externalServices'
import StudentPinMap from '../../components/student/StudentPinMap'
// src/pages/student/StudentProfile.jsx
//
// Students can update contact details; their enrolled program is read-only.
// Editable: name, student ID, phone number, staying-at preference,
// home address, boarding address, travel preference, location pin (map),
// Notification emails are unavailable; no preference is collected.
//
// Profile photo stays read-only (pulled from the DNSC Google account).
//
// Pins come from the authenticated profile; historical unowned browser pins
// are ignored to preserve account isolation.

import { useState, useEffect, useRef, useCallback } from 'react'
import StudentProfileForm from '../../components/student/StudentProfileForm'
import StudentCycleNotice from '../../components/student/StudentCycleNotice'
import { useApi, invalidateCache, updateCachedData, getCachedData } from '../../hooks/useApi'
import api from '../../api/axios'
import { validPin } from '../../utils/recommendationResults'
import { requestErrorMessage } from '../../api/requestErrors'

function getCachedUser() {
  try { return JSON.parse(localStorage.getItem('sb-user')) } catch { return null }
}

// ================================================================
const TRAVEL_OPTIONS = [
  { value: 'panabo',       label: 'Within Panabo City only' },
  { value: 'davao-norte',  label: 'Anywhere in Davao del Norte' },
  { value: 'davao-region', label: 'Anywhere in Davao Region (incl. Davao City)' },
  { value: 'anywhere',     label: 'Open to anywhere in Mindanao' },
  { value: 'nationwide',    label: 'Open to OJT placements anywhere in the Philippines' },
]

function stayKey(stayingAt, home, boarding) {
  const address = stayingAt === 'boarding' ? boarding : home
  return JSON.stringify([stayingAt ?? 'home', address?.province ?? '', address?.city ?? '', address?.barangay ?? ''])
}

export default function StudentProfile() {
  const { showToast } = useToast()

  // ── Real API call ───────────────────────────────────────────────
  const { data: apiStudent, loading: apiLoading } = useApi('/api/students/me/')
  const formSeeded = useRef(false)
  const [savedStay, setSavedStay] = useState(null)

  // Derive read-only display values from real API data
  const displayName   = apiStudent?.name      ?? ''
  const displayId     = apiStudent?.school_id ?? ''
  const displayCourse = apiStudent?.program?.code ?? apiStudent?.course ?? ''
  const photoUrl      = apiStudent?.photo_url ?? ''

  // Editable state — seeded from API once loaded
  const [editName,           setEditName]           = useState('')
  const [editStudentId,      setEditStudentId]      = useState('')
  const [phone,              setPhone]              = useState('')
  const [travelWilling,      setTravelWilling]      = useState('panabo')

  // Address state — editable; seeded from API address JSONField when available
  const [stayingAt,    setStayingAt]    = useState('home')
  const [homeAddr,     setHomeAddr]     = useState({ province: '', city: '', barangay: '' })
  const [boardingAddr, setBoardingAddr] = useState({ province: '', city: '', barangay: '' })

  // Seed editable fields once API data arrives
  useEffect(() => {
    if (!apiStudent || formSeeded.current) return
    formSeeded.current = true
    setEditName(apiStudent.name ?? '')
    setEditStudentId(apiStudent.school_id ?? '')
    setPhone(apiStudent.phone ?? '')
    setPinnedLoc(validPin(apiStudent.address?.pinLat, apiStudent.address?.pinLng))
    setTravelWilling(apiStudent.address?.travelWilling ?? 'panabo')
    setStayingAt(apiStudent.address?.stayingAt ?? 'home')
    setSavedStay(stayKey(apiStudent.address?.stayingAt, apiStudent.address?.home, apiStudent.address?.boarding))
    setHomeAddr({
      province: apiStudent.address?.home?.province ?? '',
      city:     apiStudent.address?.home?.city     ?? '',
      barangay: apiStudent.address?.home?.barangay ?? '',
    })
    setBoardingAddr({
      province: apiStudent.address?.boarding?.province ?? '',
      city:     apiStudent.address?.boarding?.city     ?? '',
      barangay: apiStudent.address?.boarding?.barangay ?? '',
    })
  }, [apiStudent])

  // Pin map state
  const [pinnedLoc, setPinnedLoc] = useState(() => validPin(getCachedUser()?.address?.pinLat, getCachedUser()?.address?.pinLng))
  const [mapCenter,   setMapCenter]   = useState(null)
  const geocodeRequest = useRef(null)
  useEffect(() => () => geocodeRequest.current?.abort(), [])
  const [geocoding,   setGeocoding]   = useState(false)
  const [pinAddrType, setPinAddrType] = useState('primary')

  const [errors,   setErrors]   = useState({})
  const [saved,    setSaved]    = useState(false)
  const [saving,   setSaving]   = useState(false)
  const [saveError, setSaveError] = useState('')
  const savingRef = useRef(false)

  const hasBoardingAddr = stayingAt === 'boarding' && boardingAddr.city
  const draftStay = stayKey(stayingAt, homeAddr, boardingAddr)
  const needsPinConfirmation = savedStay !== null && draftStay !== savedStay

  // Address label for the geocode status bar
  const pinAddrLabel = (() => {
    if (hasBoardingAddr) {
      return pinAddrType === 'primary'
        ? (boardingAddr.city || 'boarding house')
        : (homeAddr.city    || 'home address')
    }
    return homeAddr.city || 'your address'
  })()

  // Geocode the selected address so the map centers correctly
  const geocodeForType = useCallback((type) => {
    const useBoarding = hasBoardingAddr && type === 'primary'
    const addr = useBoarding
      ? { barangay: boardingAddr.barangay, city: boardingAddr.city,   province: boardingAddr.province }
      : { barangay: homeAddr.barangay,     city: homeAddr.city,        province: homeAddr.province    }
    geocodeRequest.current?.abort()
    const controller = new AbortController()
    geocodeRequest.current = controller
    setGeocoding(true)
    geocodeAddress(addr, { signal: controller.signal }).then(coords => {
      if (controller.signal.aborted) return
      setMapCenter(coords); setGeocoding(false)
    })
  }, [hasBoardingAddr, homeAddr.province, homeAddr.city, homeAddr.barangay,
    boardingAddr.province, boardingAddr.city, boardingAddr.barangay])

  // Recenter only the view when the selected address changes; preserve the pin.
  useEffect(() => {
    geocodeForType(pinAddrType)
  }, [pinAddrType, geocodeForType])

  // ── Save ─────────────────────────────────────────────────────
  async function handleSave() {
    if (savingRef.current) return
    const e = {}
    if (!editName.trim())       e.editName      = 'Full name is required'
    if (!editStudentId.trim())  e.editStudentId = 'Student ID is required'
    if (!displayCourse.trim())  e.editCourse    = 'Ask your instructor to confirm your enrolled program.'
    const phonePattern = /^09\d{9}$/
    if (!phone)                         e.phone = 'Phone number is required'
    else if (!phonePattern.test(phone)) e.phone = 'Must be 11 digits starting with 09'
    if (!travelWilling)  e.travelWilling = 'Please select your travel preference'
    if (!stayingAt)      e.stayingAt     = 'Please select where you will be staying'
    if (!homeAddr.province || !homeAddr.city || !homeAddr.barangay)
      e.homeAddress = 'Please complete your home address'
    if (stayingAt === 'boarding' && (!boardingAddr.province || !boardingAddr.city || !boardingAddr.barangay))
      e.boardingAddress = 'Please complete your boarding house address'
    if (needsPinConfirmation && !pinnedLoc) e.pin = 'Place an OJT pin before saving this address change.'
    setErrors(e)
    if (Object.keys(e).length > 0) return

    savingRef.current = true
    setSaving(true)
    setSaved(false)
    setSaveError('')

    try {
      const res = await api.patch('/api/students/me/profile/', {
        name:             editName.trim(),
        studentId:        editStudentId.trim(),
        course:           displayCourse.trim(),
        phone,
        stayingAt,
        travelWilling,
        homeProvince:     homeAddr.province,
        homeCity:         homeAddr.city,
        homeBarangay:     homeAddr.barangay,
        boardingProvince: boardingAddr.province,
        boardingCity:     boardingAddr.city,
        boardingBarangay: boardingAddr.barangay,
        pinLat: pinnedLoc?.lat ?? null,
        pinLng: pinnedLoc?.lng ?? null,
      })

      // Update caches so the rest of the app sees fresh data instantly
      localStorage.setItem('sb-user', JSON.stringify(res.data))
      // Profile PATCH returns identity fields, while the dashboard GET also
      // carries batch/attempt/placement state used by the confirmation step.
      const current = getCachedData('/api/students/me/')
      updateCachedData('/api/students/me/', current?.id === res.data.id ? { ...current, ...res.data } : res.data)
      invalidateCache('/api/students/me/')
      invalidateCache('/api/student/results/')

      setSavedStay(draftStay)
      setSaved(true)
      showToast('Profile saved successfully.')
    } catch (err) {
      const msg = requestErrorMessage(err, { mutation: true })
      const field = { name: 'editName', studentId: 'editStudentId', course: 'editCourse',
        phone: 'phone', stayingAt: 'stayingAt', travelWilling: 'travelWilling' }[err.response?.data?.field]
      if (field) setErrors(previous => ({ ...previous, [field]: msg }))
      setSaveError(msg)
      showToast(msg, 'error')
    } finally {
      savingRef.current = false
      setSaving(false)
    }
  }

  // Formatted address strings (from live state)
  const homeAddressStr = [homeAddr.barangay, homeAddr.city, homeAddr.province]
    .filter(Boolean).join(', ') || '—'

  const boardingAddressStr = [boardingAddr.barangay, boardingAddr.city, boardingAddr.province]
    .filter(Boolean).join(', ') || '—'



  const fields = [
    { key: 'editName', label: 'Full name', value: editName, placeholder: 'e.g. Juan Dela Cruz', set: setEditName },
    { key: 'editStudentId', label: 'Student ID', value: editStudentId, placeholder: 'e.g. 2023-00123', set: setEditStudentId },
    { key: 'editCourse', label: 'Program', value: displayCourse, readOnly: true,
      hint: apiStudent?.program ? `${apiStudent.program.institute_name} · ${apiStudent.program.name}. Program changes require staff review.` : 'Assigned through enrollment. Ask authorized staff to review a program change.' },
    { key: 'phone', label: 'Phone number', value: phone, placeholder: 'e.g. 09123456789', type: 'tel', inputMode: 'numeric', maxLength: 11, set: setPhone },
  ].map(field => ({ ...field, onChange: value => {
    if (field.readOnly) return
    field.set(value); setErrors(previous => ({ ...previous, [field.key]: '' })); setSaved(false)
  } }))

  return <><div className="mx-auto max-w-6xl px-4 sm:px-6"><StudentCycleNotice review historyMode="none" /></div><StudentProfileForm
    student={{ name: displayName, schoolId: displayId, course: displayCourse, photoUrl, loading: apiLoading }}
    fields={fields} errors={errors} travelOptions={TRAVEL_OPTIONS} travelWilling={travelWilling}
    onTravelChange={value => { setTravelWilling(value); setErrors(previous => ({ ...previous, travelWilling: '' })); setSaved(false) }}
    stayingAt={stayingAt} onStayingChange={value => { setStayingAt(value); setErrors(previous => ({ ...previous, stayingAt: '' })); setSaved(false) }}
    homeAddress={homeAddressStr} boardingAddress={boardingAddressStr}
    onHomeChange={address => { setHomeAddr(address); setErrors(previous => ({ ...previous, homeAddress: '' })); setSaved(false) }}
    onBoardingChange={address => { setBoardingAddr(address); setErrors(previous => ({ ...previous, boardingAddress: '' })); setSaved(false) }}
    hasBoardingAddress={Boolean(hasBoardingAddr)} mapView={pinAddrType} onMapViewChange={setPinAddrType}
    mapLabel={pinAddrLabel} mapCenter={mapCenter} geocoding={geocoding} pinned={pinnedLoc}
    onRemovePin={() => { setPinnedLoc(null); setSaved(false) }}
    needsPinConfirmation={needsPinConfirmation}
    map={<StudentPinMap center={mapCenter} viewKey={JSON.stringify([pinAddrType, homeAddr, boardingAddr])}
      pinned={pinnedLoc} onPin={loc => {
        setPinnedLoc(loc)
        setErrors(previous => ({ ...previous, pin: '' }))
        setSaved(false)
      }} />}
    saving={saving} saved={saved} saveError={saveError} onSave={handleSave} stickySave={!apiStudent?.has_previous_batches}
  /><div className="mx-auto max-w-[1160px] px-4 pb-8 sm:px-6"><StudentCycleNotice showNotices={false} /></div></>
}
