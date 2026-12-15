import { useEffect, useRef, useState } from 'react'
import { api, fmtDate } from './api.js'
import { ErrorNote } from './ui.jsx'

const time = (iso) => (iso ? new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '')
const STATUS = { checking: 'Checking the latest change…', reviewing: 'The AI review is running…' }

// The rolling review of a team's workspace. Students see it beside the editor; teachers see it with the team's
// activity. canAsk lets a student ask for an AI review now.
export default function LiveReview({ url, canAsk = false, onOpen }) {
  const [state, setState] = useState(null)
  const [error, setError] = useState('')
  const [asking, setAsking] = useState(false)
  const timer = useRef(null)

  const load = async () => {
    try {
      const next = await api(url)
      setState(next)
      setError('')
      clearTimeout(timer.current)
      timer.current = setTimeout(load, next.status === 'idle' ? 30000 : 4000)
    } catch (e) {
      setError(e.message)
    }
  }
  useEffect(() => {
    load()
    return () => clearTimeout(timer.current)
  }, [url]) // eslint-disable-line react-hooks/exhaustive-deps

  const ask = async () => {
    setAsking(true)
    setError('')
    try {
      setState(await api('/student/workspace/live-review/ai', { method: 'POST' }))
      clearTimeout(timer.current)
      timer.current = setTimeout(load, 4000)
    } catch (e) {
      setError(e.message)
    } finally {
      setAsking(false)
    }
  }

  if (!state) return error ? <ErrorNote error={error} /> : <p className="muted">Loading the live review…</p>
  const c = state.checks || {}
  const counts = c.counts || { high: 0, medium: 0, low: 0 }
  const q = c.quality
  const ai = state.ai || {}
  const where = (file, line) => file ? (onOpen ? <button className="linkish" onClick={() => onOpen(file, line)}>{file}{line ? `:${line}` : ''}</button> : <code>{file}{line ? `:${line}` : ''}</code>) : null
  const trend = state.history.slice(-12)
  return (
    <div className="live grid">
      <div className="row between">
        <span className="hint">{STATUS[state.status] || (state.checked_at ? `Checked at ${time(state.checked_at)}, after the latest change` : 'Not checked yet: it runs after the next change.')}</span>
        <button className="small" onClick={load}>Refresh</button>
      </div>
      {c.error && <p className="hint" style={{ color: 'var(--warn)' }}>{c.error}</p>}
      {state.checks && (
        <div className="live-tiles">
          <div><b className={counts.high ? 'bad' : ''}>{counts.high}</b><span>high</span></div>
          <div><b>{counts.medium}</b><span>medium</span></div>
          <div><b>{counts.low}</b><span>low</span></div>
          <div><b>{q ? `${q.met_pct}%` : '–'}</b><span>quality checklist</span></div>
          <div><b>{q && q.completeness.implemented_pct != null ? `${q.completeness.implemented_pct}%` : '–'}</b><span>functions done</span></div>
        </div>
      )}
      {trend.length > 1 && (
        <p className="hint">Findings over the last {trend.length} checks: {trend.map((h) => h.high + h.medium + h.low).join(' → ')}
          {trend[trend.length - 1].quality_pct != null ? `; quality ${trend[0].quality_pct}% → ${trend[trend.length - 1].quality_pct}%` : ''}</p>
      )}

      <h3>AI review</h3>
      {!state.ai_enabled ? <p className="muted">AI review is switched off on this server.</p> : null}
      {ai.error && <p className="hint" style={{ color: 'var(--warn)' }}>{ai.error}</p>}
      {ai.summary ? (
        <div className="grid" style={{ gap: 8 }}>
          <p>{ai.summary}</p>
          <p className="hint">{fmtDate(state.ai_at)}{state.ai_current ? ', up to date' : ', the code has changed since'}{ai.inr != null ? ` · cost ₹${ai.inr}` : ''}</p>
          {(ai.issues || []).length > 0 && (
            <ul className="live-list">
              {ai.issues.map((i, n) => <li key={n}><span className={`pill ${i.severity === 'high' ? 'bad' : i.severity === 'medium' ? 'warn' : ''}`}>{i.severity}</span> {where(i.file, i.line)} {i.problem}<div className="hint">Fix: {i.fix}</div></li>)}
            </ul>
          )}
          {(ai.strengths || []).length > 0 && <p><b>Good:</b> {ai.strengths.join(' · ')}</p>}
          {(ai.next_steps || []).length > 0 && <><b>Next</b><ol className="live-list">{ai.next_steps.map((s, n) => <li key={n}>{s}</li>)}</ol></>}
        </div>
      ) : state.ai_enabled ? <p className="muted">No AI review yet.{state.ai_every_minutes ? ` It runs by itself every ${state.ai_every_minutes} minutes while the team works.` : ''}</p> : null}
      {state.ai_enabled && (
        <div className="row" style={{ gap: 10 }}>
          {canAsk && <button className="small" disabled={asking || state.ai_current || state.status !== 'idle'} onClick={ask}>{asking ? 'Asking…' : 'Ask for an AI review now'}</button>}
          <span className="hint">{state.ai_used_today} of {state.ai_daily} AI reviews used today by the team</span>
        </div>
      )}
      <ErrorNote error={error} />

      <h3>Tool findings</h3>
      {(c.findings || []).length ? (
        <ul className="live-list">
          {c.findings.slice(0, 25).map((f, n) => <li key={n}><span className={`pill ${f.severity === 'high' ? 'bad' : f.severity === 'medium' ? 'warn' : ''}`}>{f.severity}</span> {where(f.file, f.line)} {f.message} <span className="hint">{f.tool} {f.rule}</span></li>)}
        </ul>
      ) : <p className="muted">{state.checks ? 'No findings.' : 'Nothing checked yet.'}</p>}
      {q && q.items.length > 0 && (
        <>
          <h3>Quality checklist: needs work</h3>
          <ul className="live-list">{q.items.map((i) => <li key={i.name}><span className={`pill ${i.status === 'bad' ? 'bad' : 'warn'}`}>{i.status === 'bad' ? 'missed' : 'partly'}</span> {i.name}: {String(i.measured)} <span className="hint">(target {i.target})</span></li>)}</ul>
        </>
      )}

      <h3>Latest runs</h3>
      {state.runs.length ? (
        <ul className="live-list">
          {state.runs.map((r, n) => (
            <li key={n}>
              <span className={`pill ${r.ok ? 'good' : r.ok === false ? 'bad' : ''}`}>{r.ok ? 'passed' : r.ok === false ? 'failed' : 'ran'}</span>{' '}
              <code>{r.command || `${r.mode === 'file' ? r.path : r.mode === 'tests' ? 'tests' : 'app'}`}</code>{' '}
              <span className="hint">{r.kind === 'local_run' ? 'on their own computer' : 'in the portal sandbox'} · {r.by} · {fmtDate(r.at)}</span>
              {r.output && r.ok === false && <pre className="ws-out live-out">{r.output.slice(-800)}</pre>}
            </li>
          ))}
        </ul>
      ) : <p className="muted">No runs yet.</p>}
    </div>
  )
}

// Making and removing VS Code keys, with the set-up steps.
export function ConnectVsCode() {
  const [keys, setKeys] = useState([])
  const [fresh, setFresh] = useState(null)
  const [label, setLabel] = useState('My laptop')
  const [error, setError] = useState('')
  const [copied, setCopied] = useState(false)
  const load = () => api('/student/extension-tokens').then(setKeys).catch((e) => setError(e.message))
  useEffect(() => { load() }, [])
  const make = async (e) => {
    e.preventDefault()
    setError('')
    try {
      setFresh(await api('/student/extension-tokens', { method: 'POST', body: { label } }))
      setCopied(false)
      load()
    } catch (err) {
      setError(err.message)
    }
  }
  const remove = async (id) => {
    setError('')
    try {
      await api(`/student/extension-tokens/${id}`, { method: 'DELETE' })
      load()
    } catch (err) {
      setError(err.message)
    }
  }
  const [opening, setOpening] = useState(false)
  const openInVsCode = async () => {
    setError('')
    setOpening(true)
    try {
      const made = await api('/student/extension-tokens', { method: 'POST', body: { label: 'Opened from the portal' } })
      load()
      const query = new URLSearchParams({ portal: window.location.origin, key: made.token })
      window.location.href = `vscode://kl-university.kl-portal/open?${query}`
    } catch (err) {
      setError(err.message)
    } finally {
      setTimeout(() => setOpening(false), 3000)
    }
  }
  return (
    <div className="ws-connect grid">
      <div>
        <h3>Work in VS Code on your own computer</h3>
        <ol className="live-list">
          <li><b>Once:</b> <a href="/api/extension/kl-portal.vsix" download>download the KL extension</a>. In VS Code open Extensions, click <b>…</b> at the top, choose <b>Install from VSIX…</b> and pick the file.</li>
          <li>Click <b>Open in VS Code</b>. When the browser or VS Code asks, choose <b>Open</b>. Your team's code opens in a folder called <code>KL Projects</code> in your home folder.</li>
          <li>Fix the code and <b>save</b> (Ctrl+S). Each save comes here as a new version under your name, so you do not need to commit or push. Your teammates' changes reach VS Code every minute.</li>
        </ol>
        <div className="row" style={{ gap: 10, marginTop: 10 }}>
          <button className="primary" onClick={openInVsCode} disabled={opening}>{opening ? 'Opening VS Code…' : 'Open in VS Code'}</button>
          <span className="hint">Nothing happens? Install the extension first (step 1), then click again.</span>
        </div>
        <ErrorNote error={error} />
        <p className="hint">Each compile or run in the VS Code terminal is shown in the live review. Marks come from the portal's own run of your locked project.</p>
      </div>
      <details className="grid" style={{ gap: 8 }}>
        <summary>Use a key instead (VS Code on another computer)</summary>
        <p className="hint">Make a key and copy it. In VS Code press Ctrl+Shift+P, run <b>KL: Connect to the portal</b>, enter <code>{window.location.origin}</code> and paste the key.</p>
        <form className="row" onSubmit={make} style={{ gap: 8, alignItems: 'end' }}>
          <label style={{ flex: 1 }}>Name for the key<input value={label} maxLength={80} onChange={(e) => setLabel(e.target.value)} /></label>
          <button className="primary">Make a key</button>
        </form>
        {fresh && (
          <div className="ws-key">
            <code>{fresh.token}</code>
            <button className="small" onClick={() => { navigator.clipboard.writeText(fresh.token); setCopied(true) }}>{copied ? 'Copied' : 'Copy'}</button>
            <span className="hint">Valid until {fmtDate(fresh.expires_at)}. Treat it like a password: anyone with it can change your team's code.</span>
          </div>
        )}
        {keys.length > 0 && (
          <ul className="live-list">
            {keys.map((k) => (
              <li key={k.id} className="row between">
                <span>{k.label} <span className="hint">made {fmtDate(k.created_at)} · {k.expired ? 'expired' : k.last_used_at ? `last used ${fmtDate(k.last_used_at)}` : 'not used yet'}</span></span>
                <button className="small danger" onClick={() => remove(k.id)}>Remove</button>
              </li>
            ))}
          </ul>
        )}
      </details>
    </div>
  )
}
