import { useId, useState } from 'react'

export default function AuthPasswordField({ label, value, onChange, autoComplete, describedBy, minLength, maxLength, invalid, disabled, children }) {
  const id = useId()
  const [visible, setVisible] = useState(false)
  return <div className="sb-auth-field">
    <label htmlFor={id}>{label}</label>
    <div className="sb-auth-password">
      <input id={id} className="sb-auth-input" type={visible ? 'text' : 'password'} value={value} autoComplete={autoComplete}
        spellCheck={false} autoCapitalize="none" minLength={minLength} maxLength={maxLength} required disabled={disabled}
        aria-describedby={describedBy} aria-invalid={invalid || undefined} onChange={event => onChange(event.target.value)} />
      <button type="button" className="sb-auth-password-toggle" aria-label={visible ? `Hide ${label.toLowerCase()}` : `Show ${label.toLowerCase()}`}
        aria-controls={id} onClick={() => setVisible(current => !current)} disabled={disabled}>{visible ? 'Hide' : 'Show'}</button>
    </div>
    {children}
  </div>
}
