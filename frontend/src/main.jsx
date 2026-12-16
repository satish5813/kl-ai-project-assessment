import { StrictMode, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { api } from './api.js'
import { Brand, ErrorNote, Icon, MiniFlow } from './ui.jsx'
import Student from './Student.jsx'
import Admin from './Admin.jsx'
import './styles.css'

function Login({ onDone }) {
  const [loginId, setLoginId] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const submit = async (event) => {
    event.preventDefault()
    if (!loginId.trim() || !password) return setError('Enter your ID and password.')
    setBusy(true)
    setError('')
    try {
      onDone(await api('/auth/login', { method: 'POST', body: { login_id: loginId.trim(), password } }))
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="login">
      <div className="art">
        <Brand />
        <div>
          <h1>Every mark comes with the line of code that earned it.</h1>
          <p>Your team submits its project. Tools and AI reviewers read it, each student answers questions on their own code, and a faculty admin approves the marks.</p>
        </div>
        <MiniFlow steps={[
          { label: 'Submit project', sub: 'Reopened if changes are needed' },
          { label: 'Review', sub: 'Tools and AI agents' },
          { label: 'Interview', sub: 'On your own code' },
          { label: 'Approved report', sub: 'Marks out of 100', kind: 'out' },
        ]} />
      </div>
      <div className="side-form">
      <form className="card" onSubmit={submit}>
        <h2 style={{ fontSize: 26 }}>Sign in</h2>
        <p className="muted">Use your roll number, or your admin ID.</p>
        <label>Roll number or admin ID
          <input value={loginId} onChange={(e) => setLoginId(e.target.value)} autoFocus autoComplete="username" />
        </label>
        <label>Password
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" />
        </label>
        <ErrorNote error={error} />
        <button className="primary" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
      </form>
      </div>
    </div>
  )
}

function App() {
  const [user, setUser] = useState(undefined)
  useEffect(() => {
    api('/auth/me').then(setUser).catch(() => setUser(null))
  }, [])
  if (user === undefined) return null
  if (!user) return <Login onDone={setUser} />
  const signOut = async () => {
    await api('/auth/logout', { method: 'POST' })
    setUser(null)
  }
  if (user.role === 'admin') return <Admin user={user} onSignOut={signOut} />
  return (
    <>
      <header className="topbar">
        <div className="topbar-in">
          <Brand />
          <span className="spacer" />
          <span className="who"><b>{user.name}</b><small>{user.login_id}</small></span>
          <button className="signout" onClick={signOut} aria-label="Sign out"><Icon name="exit" size={17} /><span>Sign out</span></button>
        </div>
      </header>
      <Student />
    </>
  )
}

createRoot(document.getElementById('root')).render(<StrictMode><App /></StrictMode>)
