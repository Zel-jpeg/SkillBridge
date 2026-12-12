import { useToast } from '../../context/ToastContext'
import { geocodeAddress } from '../../utils/externalServices'
import StudentPinMap from '../../components/student/StudentPinMap'
// src/pages/student/StudentSetup.jsx
//
// 4-step onboarding:
//   Step 1: Student details (ID, course, phone)
//   Step 2: Location preference + address dropdowns
//   Step 3: Pin exact location on map (home or boarding house)
//   Step 4: Review & confirm
//
// Pinned lat/lng is saved in the authenticated student's profile
// and used by StudentResults + StudentDashboard for proximity scoring.

import { useState, useEffect, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import AddressDropdowns from '../../components/AddressDropdowns'
import api from '../../api/axios'
import { useApi } from '../../hooks/useApi'
import { cacheSavedProfile } from './studentProfileCache'
import { requestErrorMessage } from '../../api/requestErrors'

// ================================================================

const TRAVEL_OPTIONS = [
  { value: 'panabo',       label: 'Within Panabo City only' },
  { value: 'davao-norte',  label: 'Anywhere in Davao del Norte' },
  { value: 'davao-region', label: 'Anywhere in Davao Region (incl. Davao City)' },
  { value: 'anywhere',     label: 'Open to anywhere in Mindanao' },
  { value: 'nationwide',    label: 'Open to OJT placements anywhere in the Philippines' },
]
export default function StudentSetup() {
  const { showToast } = useToast()
  const navigate    = useNavigate()
  const TOTAL_STEPS = 4
  const [step, setStep] = useState(1)
  const [visitedLocation, setVisitedLocation] = useState(false)

  // Pre-fill from enrollment data if available (instructor already entered these)
  const cachedUser = (() => { try { return JSON.parse(localStorage.getItem('sb-user')) } catch { return null } })()

  const { data: currentUser } = useApi('/api/students/me/')
  const assignedProgram = currentUser?.program || cachedUser?.program
  const enrolledCourse = assignedProgram?.code || currentUser?.course || cachedUser?.course || ''
  const programDescription = [assignedProgram?.name, assignedProgram?.institute_name].filter(Boolean).join(' · ')

  const [formData, setFormData] = useState({
    studentId: cachedUser?.school_id || '', course: cachedUser?.course || '', phone: '', stayingAt: '',
    homeProvince: '', homeCity: '', homeBarangay: '',
    boardingProvince: '', boardingCity: '', boardingBarangay: '',
    travelWilling: '',
    pinLat: null, pinLng: null,
  })

  // Step 3 state
  const [mapCenter, setMapCenter] = useState(null)
  const geocodeRequest = useRef(null)
  useEffect(() => () => geocodeRequest.current?.abort(), [])
  const [geocoding, setGeocoding] = useState(false)
  const [pinnedLoc, setPinnedLoc] = useState(null)   // { lat, lng }
  // Which address to center on in step 3 (only relevant when stayingAt === 'boarding')
  const [pinAddressType, setPinAddressType] = useState('primary') // 'primary' | 'home'

  const [errors, setErrors] = useState({})
  const [submitError,  setSubmitError]  = useState('')   // ← add
  const [submitLoading, setSubmitLoading] = useState(false) // ← add
  const submittingRef = useRef(false)

  function updateForm(field, value) {
    setFormData(prev => ({ ...prev, [field]: value }))
    setErrors(prev => ({ ...prev, [field]: '' }))
  }

  function handleHomeAddressChange(addr) {
    setFormData(prev => ({ ...prev, homeProvince: addr.province, homeCity: addr.city, homeBarangay: addr.barangay }))
    setErrors(prev => ({ ...prev, homeAddress: '' }))
  }

  function handleBoardingAddressChange(addr) {
    setFormData(prev => ({ ...prev, boardingProvince: addr.province, boardingCity: addr.city, boardingBarangay: addr.barangay }))
    setErrors(prev => ({ ...prev, boardingAddress: '' }))
  }

  // Geocode helper — called on step entry AND when toggle changes
  function geocodeForAddressType(type) {
    const useBoarding = formData.stayingAt === 'boarding' && type === 'primary' && formData.boardingCity
    const addr = useBoarding
      ? { barangay: formData.boardingBarangay, city: formData.boardingCity, province: formData.boardingProvince }
      : { barangay: formData.homeBarangay,     city: formData.homeCity,     province: formData.homeProvince }
    geocodeRequest.current?.abort()
    const controller = new AbortController()
    geocodeRequest.current = controller
    setGeocoding(true)
    geocodeAddress(addr, { signal: controller.signal }).then(coords => {
      if (controller.signal.aborted) return
      setMapCenter(coords); setGeocoding(false)
    })
  }

  // Auto-geocode when entering Step 3
  useEffect(() => {
    if (step !== 3) return
    setPinAddressType('primary')
    geocodeForAddressType('primary')
  }, [step]) // eslint-disable-line react-hooks/exhaustive-deps

  // Re-geocode when toggle changes
  useEffect(() => {
    if (step !== 3) return
    geocodeForAddressType(pinAddressType)
  }, [pinAddressType]) // eslint-disable-line react-hooks/exhaustive-deps

  // ── Validation ────────────────────────────────────────────────
  function validateStep1() {
    const e = {}
    const idPat = /^\d{4}-\d{5}$/
    if (!formData.studentId)                   e.studentId = 'Student ID is required'
    else if (!idPat.test(formData.studentId))  e.studentId = 'Format must be YYYY-NNNNN'
    if (!enrolledCourse)                      e.course    = 'Ask your instructor to confirm your enrolled program.'
    const phPat = /^09\d{9}$/
    if (!formData.phone)                       e.phone     = 'Phone number is required'
    else if (!phPat.test(formData.phone))      e.phone     = 'Must be 11 digits starting with 09'
    setErrors(e); return Object.keys(e).length === 0
  }

  function validateStep2() {
    const e = {}
    if (!formData.stayingAt) e.stayingAt = 'Please select where you will be staying'
    if (formData.stayingAt === 'boarding' && (!formData.boardingProvince || !formData.boardingCity || !formData.boardingBarangay))
      e.boardingAddress = 'Please complete your boarding house address'
    if (!formData.homeProvince || !formData.homeCity || !formData.homeBarangay)
      e.homeAddress = 'Please complete your home address'
    if (!formData.travelWilling) e.travelWilling = 'Please select your travel preference'
    setErrors(e); return Object.keys(e).length === 0
  }

  function handleNext() {
    if (step === 1) {
      if (!validateStep1()) return
      setVisitedLocation(true)
    }
    if (step === 2 && !validateStep2()) return
    if (step === 3) {
      if (!pinnedLoc) {
        setErrors({ pin: 'Please place a pin on the map to specify your exact location before continuing.' })
        return
      }
      setFormData(prev => ({ ...prev, pinLat: pinnedLoc.lat, pinLng: pinnedLoc.lng }))
      setErrors({})
    }
    setStep(s => s + 1)
  }

  function handleBack() { setErrors({}); setStep(s => s - 1) }

  async function handleSubmit() {
    if (submittingRef.current) return
    submittingRef.current = true
    setSubmitError('')
    setSubmitLoading(true)
  
  
  
    try {
      const res = await api.patch('/api/students/me/profile/', { ...formData, course: enrolledCourse })
      cacheSavedProfile(res.data)
      showToast('Profile setup completed successfully.')
      navigate('/student/dashboard')
    } catch (err) {
      showToast(requestErrorMessage(err, { mutation: true }), 'error')
      const status = err.response?.status
  
      if (err.userMessage) {
        setSubmitError(requestErrorMessage(err, { mutation: true }))
      } else if (status === 401) {
        setSubmitError('Your session expired. Please go back to login and sign in again.')
      } else if (status === 403) {
        setSubmitError('Access denied. Only students can complete this setup.')
      } else if (status === 500) {
        setSubmitError('Server error. Please try again in a moment.')
      } else if (!err.response) {
        setSubmitError(requestErrorMessage(err, { mutation: true }))
      } else {
        setSubmitError(requestErrorMessage(err, { mutation: true }))
      }
    } finally {
      submittingRef.current = false
      setSubmitLoading(false)
    }
  }

  const stepLabels = ['Details', 'Location', 'Pin', 'Review']

  const pinAddressLabel = (() => {
    if (formData.stayingAt === 'boarding') {
      if (pinAddressType === 'primary') return formData.boardingCity || 'boarding house'
      return formData.homeCity || 'home address'
    }
    return formData.homeCity || 'your address'
  })()

  return (
    <div className="min-h-screen bg-green-50 flex items-start sm:items-center justify-center p-4 sm:p-6">
      <div className="w-full max-w-lg bg-white rounded-2xl border border-gray-100 p-6 sm:p-10 my-4 sm:my-0">

        {/* Header */}
        <div className="flex items-center gap-3 mb-6 sm:mb-8">
          <img src="/SB-logov1.png" alt="SkillBridge" width={40} height={40}
            className="w-10 h-10 rounded-xl object-contain shrink-0" />
          <div>
            <p className="font-bold text-gray-900">Set up your profile</p>
            <p className="text-xs text-gray-500">Step {step} of {TOTAL_STEPS}</p>
          </div>
        </div>

        {/* Step indicator */}
        <div className="flex items-center mb-7">
          {stepLabels.map((label, i) => {
            const s = i + 1
            return (
              <div key={s} className="flex items-center flex-1 last:flex-none">
                <div className="flex flex-col items-center gap-1">
                  <div className={`w-8 h-8 rounded-full flex items-center justify-center text-xs font-semibold shrink-0 transition-all
                    ${step > s ? 'bg-green-600 text-white' : step === s ? 'bg-green-600 text-white ring-4 ring-green-100' : 'bg-gray-100 text-gray-400'}`}>
                    {step > s ? '✓' : s}
                  </div>
                  <span className={`text-xs hidden sm:block ${step === s ? 'text-green-700 font-medium' : 'text-gray-400'}`}>{label}</span>
                </div>
                {i < stepLabels.length - 1 && (
                  <div className={`flex-1 h-0.5 mx-1 sm:mx-2 mb-4 sm:mb-0 transition-colors ${step > s ? 'bg-green-600' : 'bg-gray-100'}`} />
                )}
              </div>
            )
          })}
        </div>

        {/* ══ STEP 1 ══ */}
        {step === 1 && (
          <div>
            <h2 className="text-lg sm:text-xl font-bold text-gray-900 mb-1">Student details</h2>
            <p className="text-sm text-gray-500 mb-5">Basic information for your OJT profile.</p>

            <div className="mb-4">
              <label htmlFor="setup-student-id" className="block text-sm font-medium text-gray-700 mb-1.5">Student ID</label>
              <input id="setup-student-id" type="text" placeholder="e.g. 2023-01031" value={formData.studentId} maxLength={10}
                onChange={e => updateForm('studentId', e.target.value)}
                className={`w-full px-4 py-3 rounded-xl border text-sm outline-none transition-colors ${errors.studentId ? 'border-red-400' : 'border-gray-200 focus:border-green-500'}`} />
              {errors.studentId && <p className="text-xs text-red-500 mt-1.5">{errors.studentId}</p>}
            </div>

            <div className="mb-4">
              <dl>
                <dt className="mb-1 text-sm font-medium text-gray-700">Enrolled program</dt>
                <dd className="text-sm font-semibold text-gray-900">{enrolledCourse || 'Awaiting program assignment'}</dd>
                {programDescription && <dd className="mt-1 text-sm text-gray-600">{programDescription}</dd>}
              </dl>
              <p className="mt-2 text-xs text-gray-500">Program changes require staff review.</p>
              {errors.course && <p className="text-xs text-red-500 mt-1.5">{errors.course}</p>}
            </div>

            <div className="mb-4">
              <label htmlFor="setup-phone" className="block text-sm font-medium text-gray-700 mb-1.5">Phone number</label>
              <input id="setup-phone" type="tel" placeholder="e.g. 09123456789" value={formData.phone} maxLength={11} inputMode="numeric"
                onChange={e => updateForm('phone', e.target.value)}
                className={`w-full px-4 py-3 rounded-xl border text-sm outline-none transition-colors ${errors.phone ? 'border-red-400' : 'border-gray-200 focus:border-green-500'}`} />
              {errors.phone && <p className="text-xs text-red-500 mt-1.5">{errors.phone}</p>}
            </div>
          </div>
        )}

        {/* ══ STEP 2 ══ */}
        {visitedLocation && (
          <div hidden={step !== 2}>
            <h2 className="text-lg sm:text-xl font-bold text-gray-900 mb-1">Your location</h2>
            <p className="text-sm text-gray-500 mb-5">Helps us suggest nearby partners.</p>

            <div className="mb-5">
              <label htmlFor="setup-staying" className="mb-1.5 block text-sm font-medium text-gray-700">During OJT, where will you be staying?</label>
              <select id="setup-staying" value={formData.stayingAt} onChange={event => updateForm('stayingAt', event.target.value)}
                className="w-full rounded-xl border border-gray-200 bg-white px-4 py-3 text-sm text-gray-900 focus-visible:outline-2 focus-visible:outline-green-600"
                aria-invalid={Boolean(errors.stayingAt)} aria-describedby={errors.stayingAt ? 'setup-staying-error' : undefined}>
                <option value="" disabled>Select where you will stay</option>
                <option value="boarding">Boarding house / rented room near school</option>
                <option value="home">My family home (I will commute)</option>
                <option value="open">Open to anywhere, no preference</option>
              </select>
              {errors.stayingAt && <p id="setup-staying-error" className="text-xs text-red-500 mt-1.5">{errors.stayingAt}</p>}
            </div>

            {(formData.stayingAt === 'boarding' || formData.boardingProvince) && (
              <div hidden={formData.stayingAt !== 'boarding'} className="mb-5 p-4 bg-gray-50 rounded-xl border border-gray-100">
                <p className="text-sm font-medium text-gray-700 mb-3">Boarding house address</p>
                <AddressDropdowns prioritizeDavao onChange={handleBoardingAddressChange} error={errors.boardingAddress} />
              </div>
            )}

            <div className="mb-5 p-4 bg-gray-50 rounded-xl border border-gray-100">
              <p className="text-sm font-medium text-gray-700 mb-3">Permanent home address</p>
              <AddressDropdowns prioritizeDavao onChange={handleHomeAddressChange} error={errors.homeAddress} />
            </div>

            <div className="mb-2">
              <label htmlFor="setup-travel" className="mb-1.5 block text-sm font-medium text-gray-700">How far are you willing to travel for OJT?</label>
              <select id="setup-travel" value={formData.travelWilling} onChange={event => updateForm('travelWilling', event.target.value)}
                className="w-full rounded-xl border border-gray-200 bg-white px-4 py-3 text-sm text-gray-900 focus-visible:outline-2 focus-visible:outline-green-600"
                aria-invalid={Boolean(errors.travelWilling)} aria-describedby={errors.travelWilling ? 'setup-travel-error' : undefined}>
                <option value="" disabled>Select a travel range</option>
                {TRAVEL_OPTIONS.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}
              </select>
              {errors.travelWilling && <p id="setup-travel-error" className="text-xs text-red-500 mt-1.5">{errors.travelWilling}</p>}
            </div>
          </div>
        )}

        {/* ══ STEP 3 — Pin Location ══ */}
        {step === 3 && (
          <div>
            <h2 className="text-lg sm:text-xl font-bold text-gray-900 mb-1">Pin your location</h2>
            <p className="text-sm text-gray-500 mb-3">
              Pin the one place where you will stay during OJT. We use this location to show partner distances.
            </p>

            {/* Address toggle — only shown when stayingAt is 'boarding' */}
            {formData.stayingAt === 'boarding' && (
              <div className="flex gap-2 mb-3 p-1 bg-gray-100 rounded-xl">
                <button
                  onClick={() => setPinAddressType('primary')}
                  className={`flex-1 py-2 px-3 rounded-lg text-xs font-medium transition-colors
                    ${pinAddressType === 'primary'
                      ? 'bg-white text-gray-900 shadow-sm'
                      : 'text-gray-500 hover:text-gray-700'}`}
                >
                  View boarding house
                </button>
                <button
                  onClick={() => setPinAddressType('home')}
                  className={`flex-1 py-2 px-3 rounded-lg text-xs font-medium transition-colors
                    ${pinAddressType === 'home'
                      ? 'bg-white text-gray-900 shadow-sm'
                      : 'text-gray-500 hover:text-gray-700'}`}
                >
                  View home address
                </button>
              </div>
            )}

            {/* Geocoding status */}
            <div className="flex items-center gap-2 mb-3 h-5">
              <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="#2563eb" strokeWidth="2.5" strokeLinecap="round"><path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z"/><circle cx="12" cy="10" r="3"/></svg>
              <span className="text-xs text-blue-600 font-medium">
                {geocoding ? `Locating ${pinAddressLabel}…` : mapCenter?.approximate ? 'Address lookup unavailable; showing default Panabo view. Your pin is unchanged.' : `Centered on ${pinAddressLabel}`}
              </span>
              {geocoding && <span className="w-3 h-3 border-2 border-blue-400 border-t-transparent rounded-full animate-spin" />}
            </div>

            {/* Map */}
            <StudentPinMap
              viewKey={pinAddressType}
              center={mapCenter}
              pinned={pinnedLoc}
              onPin={loc => {
                setPinnedLoc(loc)
                setFormData(prev => ({ ...prev, pinLat: loc.lat, pinLng: loc.lng }))
                setErrors(prev => ({ ...prev, pin: '' }))
              }}
            />

            {/* Pin status */}
            <div className="mt-2.5 h-7 flex items-center justify-center">
              {pinnedLoc ? (
                <div className="flex items-center gap-1.5 text-xs text-blue-600 font-medium">
                  <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round"><path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z"/><circle cx="12" cy="10" r="3"/></svg>
                  Pinned · {pinnedLoc.lat.toFixed(5)}, {pinnedLoc.lng.toFixed(5)}
                  <button
                    type="button"
                    aria-label="Remove location pin"
                    onClick={() => { setPinnedLoc(null); setFormData(prev => ({ ...prev, pinLat: null, pinLng: null })) }}
                    className="ml-1 text-gray-400 hover:text-red-500 transition-colors leading-none"
                  >✕</button>
                </div>
              ) : (
                <p className="text-xs text-gray-400">No pin — tap the map above to set your location.</p>
              )}
            </div>
            <p id="setup-pin-guidance" className="mt-2 text-xs leading-5 text-gray-500">
              Check that the pin matches your OJT stay, then select Continue to confirm it.
            </p>
            
            {errors.pin && <p className="text-xs text-red-500 font-medium mt-1 text-center">{errors.pin}</p>}

            {/* Info box */}
            <div className="mt-3 bg-blue-50 border border-blue-100 rounded-xl px-4 py-3 flex gap-2.5">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#2563eb" strokeWidth="2" strokeLinecap="round" className="shrink-0 mt-0.5"><circle cx="12" cy="12" r="10"/><path d="M12 8v4M12 16h.01"/></svg>
              <p className="text-xs text-blue-700 leading-relaxed">
                {formData.stayingAt === 'boarding'
                  ? 'Both addresses are saved, but only one map pin is saved. These buttons only move the map view. Pin your boarding house if you will stay there during OJT. Tapping elsewhere moves the same pin.'
                  : 'This pin is used in your Results page to calculate how far each partner is from you — so you can find nearby internships.'}
              </p>
            </div>
          </div>
        )}

        {/* ══ STEP 4 — Review ══ */}
        {step === 4 && (
          <div>
            <h2 className="text-lg sm:text-xl font-bold text-gray-900 mb-1">Looks good?</h2>
            <p className="text-sm text-gray-500 mb-5">Review your info before finishing.</p>

            <div className="bg-gray-50 rounded-xl border border-gray-100 p-4 sm:p-5 mb-5 divide-y divide-gray-100">
              {[
                { label: 'Student ID',  value: formData.studentId },
                { label: 'Program',     value: enrolledCourse },
                { label: 'Phone',       value: formData.phone },
                { label: 'Staying at',  value: formData.stayingAt === 'boarding' ? 'Boarding house' : formData.stayingAt === 'home' ? 'Family home' : 'Open' },
                ...(formData.boardingProvince ? [{ label: 'Boarding address', value: [formData.boardingBarangay, formData.boardingCity, formData.boardingProvince].filter(Boolean).join(', ') }] : []),
                { label: 'Home address', value: [formData.homeBarangay, formData.homeCity, formData.homeProvince].filter(Boolean).join(', ') },
                { label: 'Travel range', value: TRAVEL_OPTIONS.find(o => o.value === formData.travelWilling)?.label || '—' },
              ].map(row => (
                <div key={row.label} className="flex justify-between gap-4 py-2.5">
                  <span className="text-sm text-gray-500 shrink-0">{row.label}</span>
                  <span className="text-sm font-medium text-gray-900 text-right wrap-break-words max-w-[60%]">{row.value}</span>
                </div>
              ))}
              <div className="flex justify-between gap-4 py-2.5">
                <span className="text-sm text-gray-500 shrink-0">Location pin</span>
                {pinnedLoc ? (
                  <span className="text-sm font-medium text-blue-600 flex items-center gap-1">
                    <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round"><path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z"/><circle cx="12" cy="10" r="3"/></svg>
                    Set ✓
                  </span>
                ) : (
                  <span className="text-sm text-gray-400">Not set — you can add it from your profile later</span>
                )}
              </div>
            </div>
            <p className="text-xs text-gray-400 mb-5">You can update your profile anytime from the dashboard.</p>
          </div>
        )}

        {/* Nav buttons */}
        <div className="flex flex-col gap-3 mt-2">

        {/* Error banner — only shown on step 4 after failed submit */}
        {step === 4 && submitError && (
          <div className="flex items-start gap-2.5 bg-red-50 border border-red-200 rounded-xl px-4 py-3">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" className="mt-0.5 shrink-0 text-red-500">
              <circle cx="12" cy="12" r="9" stroke="currentColor" strokeWidth="2"/>
              <path d="M12 8v4M12 16h.01" stroke="currentColor" strokeWidth="2" strokeLinecap="round"/>
            </svg>
            <p className="text-xs text-red-600 leading-relaxed">{submitError}</p>
          </div>
        )}

        <div className="flex gap-3">
          {step > 1 && (
            <button onClick={handleBack}
              className="flex-1 py-3.5 rounded-xl border border-gray-200 text-gray-700 text-sm font-medium hover:bg-gray-50 transition-colors">
              Back
            </button>
          )}
          <button
            onClick={step === 4 ? handleSubmit : handleNext}
            disabled={submitLoading || (step === 3 && !pinnedLoc)}
            aria-describedby={step === 3 ? 'setup-pin-guidance' : undefined}
            className="min-w-0 flex-1 px-3 py-3.5 rounded-xl bg-green-600 text-white text-sm font-semibold hover:bg-green-700 active:bg-green-800 disabled:opacity-60 disabled:cursor-not-allowed transition-colors flex items-center justify-center gap-2"
          >
            {submitLoading ? (
              <>
                <svg className="animate-spin" width="16" height="16" viewBox="0 0 24 24" fill="none">
                  <circle cx="12" cy="12" r="9" stroke="white" strokeWidth="2" strokeDasharray="42" strokeDashoffset="12"/>
                </svg>
                Saving…
              </>
            ) : (
              step === 4 ? 'Finish & go to dashboard →'
              : step === 3 ? (pinnedLoc ? 'Continue →' : 'Place a pin to continue')
              : 'Next'
            )}
          </button>
        </div>
        </div>

      </div>
    </div>
  )
}
