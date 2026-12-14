import { useEffect, useState } from 'react'
import api from '../api/axios'
import { requestErrorMessage } from '../api/requestErrors'
import { useToast } from '../context/ToastContext'
import DialogShell from './DialogShell'
import { MailIcon } from './Icons'
import { organizationButton as button, organizationPrimary as primary, organizationField as field } from './admin/organizationUi'

export default function PartnerOffice({ company, programId }) {
  const [open, setOpen] = useState(false)
  const base = programId ? '/api/management/programs/' + programId : '/api/admin'
  return <>
    <button type="button" className="mt-2 inline-flex min-h-10 cursor-pointer items-center gap-2 rounded-lg text-xs font-semibold text-green-800 hover:underline focus-visible:outline-2 focus-visible:outline-green-700 dark:text-green-300"
      aria-label={'Office contact for ' + company.name} aria-haspopup="dialog" onClick={() => setOpen(true)}>
      <MailIcon size={16}/>Office contact
    </button>
    {open && <OfficeDialog company={company} url={base + '/partners/' + company.id + '/office/'} close={() => setOpen(false)} />}
  </>
}

function OfficeDialog({ company, url, close }) {
  const [values, setValues] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const [conflict, setConflict] = useState(false)
  const { showToast } = useToast()
  // Keep the contact out of the persisted query store and discard it on close.
  useEffect(() => {
    const controller = new AbortController()
    api.get(url, { signal: controller.signal }).then(({ data }) => {
      if (!controller.signal.aborted) setValues(data)
    }).catch(e => { if (!controller.signal.aborted) setError(requestErrorMessage(e)) })
    return () => controller.abort()
  }, [url, attempt])

  function reload() {
    setConflict(false)
    setValues(null)
    setError('')
    setAttempt(attempt + 1)
  }
  async function save(event) {
    event.preventDefault()
    if (!values || busy || conflict || company.archived_at) return
    setBusy(true)
    setError('')
    try {
      await api.patch(url, values)
      showToast('Office contact saved.')
      close()
    } catch (e) {
      const status = e.response?.status
      if ([401,403,404].includes(status)) setValues(null)
      setConflict(status === 409)
      setError(requestErrorMessage(e, { mutation: true }))
    } finally { setBusy(false) }
  }
  return <DialogShell title="Office contact" size="skill" description={company.name}
    onClose={() => !busy && close()} closeDisabled={busy}
    footer={<div className="flex flex-wrap justify-end gap-2">
      <button type="button" className={button} disabled={busy} onClick={close}>{company.archived_at ? 'Close' : 'Cancel'}</button>
      {conflict ? <button type="button" className={button} onClick={reload}>Discard edits and reload</button>
        : !company.archived_at && <button type="submit" form="partner-office" className={primary} disabled={!values || busy}>{busy ? 'Saving…' : 'Save contact'}</button>}
    </div>}>
    <form id="partner-office" onSubmit={save} autoComplete="off" className="min-h-0 space-y-4 overflow-y-auto p-5 text-xs leading-5">
      <p>Only authorized staff can view this contact. Use the office email and phone. Leave either field blank to clear it.</p>
      {company.archived_at && <p>Restore this partner to edit the contact.</p>}
      {error && <p role="alert" className="text-red-700 dark:text-red-300">{error}</p>}
      {!values && (error ? <button type="button" className={button} onClick={reload}>Retry</button> : <p role="status">Loading contact…</p>)}
      {values && <fieldset disabled={busy} className="space-y-4">
        {['office_email','office_phone'].map(key => <label key={key} className="block font-semibold">
          {key === 'office_email' ? 'Office email' : 'Office phone'}
          <input className={field + ' min-h-11 font-normal'} type={key === 'office_email' ? 'email' : 'tel'}
            maxLength={key === 'office_email' ? 254 : 32} value={values[key] ?? ''} readOnly={!!company.archived_at}
            onChange={e => setValues({ ...values, [key]: e.target.value })} />
        </label>)}
      </fieldset>}
    </form>
  </DialogShell>
}
