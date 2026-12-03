import AuthBackground from './AuthBackground'
import { CrossCircleIcon } from '../Icons'

export default function AuthCard({ title, description, headingRef, children, footer }) {
  return <AuthBackground>
    <section className="sb-auth-card sb-login-card" aria-labelledby="auth-title">
      <header className="sb-auth-heading">
        <div className="sb-auth-brand">
          <img src="/SB-logov1.png" alt="" width="44" height="44" />
          <div><p>SkillBridge</p><span>Davao del Norte State College</span></div>
        </div>
        <h1 id="auth-title" ref={headingRef} tabIndex={headingRef ? -1 : undefined}>{title}</h1>
        {description && <p className="sb-auth-description">{description}</p>}
      </header>
      {children}
      {footer && <footer className="sb-auth-actions">{footer}</footer>}
    </section>
    <p className="sb-login-footer">DNSC · OJT Assessment &amp; Placement</p>
  </AuthBackground>
}

export function AuthAlert({ children }) {
  return <div role="alert" className="sb-auth-alert">
    <span aria-hidden="true"><CrossCircleIcon size={18} /></span>
    <div>{children}</div>
  </div>
}
