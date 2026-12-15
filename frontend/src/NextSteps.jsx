import { useEffect, useRef, useState } from 'react'
import { api, fmtDate } from './api.js'
import { ErrorNote } from './ui.jsx'

const SERIOUS = (s) => s === 'high' || s === 'medium'
const LOCKED = ['locked', 'processing', 'reviewed', 'approved', 'failed']

// The student's way through the workspace: bring the code in, fix what the review found, run it, lock it.
// compact is the short form on the dashboard; the full form sits in the workspace with buttons for each step.
export default function NextSteps({ compact = false, files, refreshKey, running, onOpen, onRun, onTab, onOpenWorkspace }) {
  const [live, setLive] = useState(null)
  const [state, setState] = useState(null)
  const [count, setCount] = useState(files ?? null)
  const [confirm, setConfirm] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const timer = useRef(null)

  const load = async () => {
    try {
      const [review, me, ws] = await Promise.all([
        api('/student/workspace/live-review'), api('/student/state'),
        files === undefined ? api('/student/workspace') : null,
      ])
      setLive(review)
      setState(me)
      if (ws) setCount(ws.files.length)
      clearTimeout(timer.current)
      timer.current = setTimeout(load, review.status === 'idle' ? 15000 : 4000)
    } catch (e) {
      setError(e.message)
    }
  }
  useEffect(() => {
    load()
    return () => clearTimeout(timer.current)
  }, [refreshKey, running]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (files !== undefined) setCount(files) }, [files])

  if (!live || !state || count === null) return error ? <ErrorNote error={error} /> : <p className="hint">Loading your next steps…</p>

  const checks = live.checks || {}
  const ai = live.ai || {}
  const problems = [
    ...(ai.issues || []).filter((i) => SERIOUS(i.severity)).map((i) => ({ ...i, from: 'AI', text: i.problem })),
    ...(checks.findings || []).filter((f) => SERIOUS(f.severity)).map((f) => ({ ...f, from: f.tool, text: f.message })),
  ]
  const advice = ai.next_steps || []
  const lastOf = (mode) => live.runs.find((r) => r.kind === 'run' && r.mode === mode)
  const tests = lastOf('tests')
  const app = lastOf('app')
  const { phase, window: win, team, submission } = state
  const locked = LOCKED.includes(phase)
  const checking = live.status !== 'idle'
  const failed = [tests, app].filter((r) => r && r.ok === false)

  const done = [
    count > 0,
    count > 0 && !!live.checks && !checking && problems.length === 0,
    !!(tests?.ok || app?.ok) && failed.length === 0,
    locked,
  ]
  const current = done.indexOf(false)
  const finished = done.filter(Boolean).length

  const lock = async () => {
    setBusy(true)
    setError('')
    try {
      await api('/student/workspace/lock', { method: 'POST' })
      setConfirm(false)
      await load()
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const where = (file, line) => (file ? (
    onOpen ? <button className="linkish" onClick={() => onOpen(file, line)}>{file}{line ? `:${line}` : ''}</button>
      : <code>{file}{line ? `:${line}` : ''}</code>
  ) : null)

  const runState = (run, what, good) => (!run ? <span className="pill">{what}: not tried yet</span>
    : <span className={`pill ${run.ok ? 'good' : 'bad'}`} title={run.note || ''}>{what}: {run.ok ? good : 'failed'}</span>)

  const lockText = () => {
    if (locked) return `Locked${submission?.locked_at ? ` on ${fmtDate(submission.locked_at)}` : ''}. The admin starts the review; your marks come after it.`
    if (!win || phase === 'none') return 'No assessment is open yet. Your admin opens one, then you can lock.'
    if (phase === 'not_open') return `Locking opens on ${fmtDate(win.opens_at)}.`
    if (phase === 'missed') return `The time to lock closed on ${fmtDate(win.closes_at)}. Ask your admin to open it again.`
    if (!team?.is_leader) return `Only ${team?.leader || 'your team leader'} can lock the project for the team. Tell them when it is ready. Locking closes on ${fmtDate(win.closes_at)}.`
    return `When the project works, lock it for your whole team. Locking closes on ${fmtDate(win.closes_at)}.`
  }

  const steps = [
    {
      title: 'Bring your code in',
      status: count > 0 ? `${count} file${count === 1 ? '' : 's'} in your workspace.` : 'Load it from GitHub, upload a folder, or start with an empty file.',
    },
    {
      title: 'Fix what the review found',
      status: count === 0 ? 'The review starts once your code is in.'
        : checking ? 'Checking your latest change…'
          : !live.checks ? 'The review runs a few seconds after your next save.'
            : problems.length ? `${problems.length} problem${problems.length === 1 ? '' : 's'} to fix. Open each file, fix it, and save. The list updates by itself.`
              : 'No serious problems found.',
      body: !compact && count > 0 && (
        <>
          {advice.length > 0 && (
            <div className="guide-ai">
              <b>The AI suggests</b>
              <ol>{advice.map((s, n) => <li key={n}>{s}</li>)}</ol>
              {!live.ai_current && <span className="hint">From the AI's last look. It looks again by itself while you work{live.ai_every_minutes ? `, about every ${live.ai_every_minutes} minutes` : ''}.</span>}
            </div>
          )}
          {live.ai_enabled && !ai.summary && <p className="hint">The AI's advice appears here after its first look{live.ai_every_minutes ? `, within ${live.ai_every_minutes} minutes` : ''}.</p>}
          {problems.length > 0 && (
            <ul className="guide-list">
              {[...problems].sort((a, b) => (a.severity === 'high' ? 0 : 1) - (b.severity === 'high' ? 0 : 1)).slice(0, 5).map((p, n) => (
                <li key={n}>
                  <span className={`pill ${p.severity === 'high' ? 'bad' : 'warn'}`}>{p.severity}</span>{' '}
                  {where(p.file, p.line)} {p.text}
                  {p.fix && <div className="guide-fix">How to fix: {p.fix}</div>}
                </li>
              ))}
              {problems.length > 5 && <li className="hint">and {problems.length - 5} more in the <button className="linkish" onClick={() => onTab?.('review')}>Review tab</button></li>}
            </ul>
          )}
        </>
      ),
    },
    {
      title: 'Run it and check it works',
      status: count === 0 ? 'Run the tests and start the app once your code is in.'
        : done[2] ? 'Your project runs.'
          : failed.length ? `${failed.map((r) => (r.mode === 'tests' ? 'The tests' : 'The app')).join(' and ')} failed. Fix it, save, and run again.`
            : 'Run the tests, or start the app. Both run in a safe sandbox with no internet.',
      body: !compact && count > 0 && (
        <>
          <div className="row guide-chips">{runState(tests, 'Tests', 'passed')}{runState(app, 'App', 'started')}</div>
          {failed.map((r) => r.note && <p key={r.mode} className="hint">{r.mode === 'tests' ? 'Tests' : 'App'}: {r.note.replace(/[.\s]*$/, '.')}</p>)}
          {onRun && (
            <div className="row">
              <button className="small" disabled={running} onClick={() => onRun('tests')}>Run tests</button>
              <button className="small" disabled={running} onClick={() => onRun('app')}>Start app</button>
              {(tests || app) && <button className="linkish" onClick={() => onTab?.('run')}>See the output</button>}
            </div>
          )}
        </>
      ),
    },
    {
      title: 'Lock your project',
      status: lockText(),
      body: !compact && !locked && phase === 'select' && team?.is_leader && count > 0 && (
        !confirm ? <div><button className="primary" onClick={() => setConfirm(true)}>Lock the project</button></div> : (
          <div className="notice warn grid">
            <span>Lock the latest version ({count} files) for your whole team? That version is what gets assessed. You can keep working, but later changes are not assessed.
              {problems.length > 0 && ` ${problems.length} problem${problems.length === 1 ? ' is' : 's are'} still open.`}
              {!done[2] && ' The project has not run successfully yet.'}</span>
            <div className="row">
              <button className="primary" disabled={busy} onClick={lock}>{busy ? 'Locking…' : 'Yes, lock it'}</button>
              <button onClick={() => setConfirm(false)}>Not yet</button>
            </div>
          </div>
        )
      ),
    },
  ]

  return (
    <div className={`guide ${compact ? 'compact' : ''}`}>
      <div className="guide-head">
        <h3>{finished === 4 ? 'All steps done' : 'Your next steps'}</h3>
        <span className="hint">{finished} of 4 done</span>
      </div>
      <div className="guide-bar" aria-hidden="true"><span style={{ width: `${finished * 25}%` }} /></div>
      <ol className="guide-steps">
        {steps.map((s, i) => (
          <li key={s.title} className={done[i] ? 'done' : i === current ? 'now' : 'later'}>
            <span className="guide-dot" aria-hidden="true">{done[i] ? '✓' : i + 1}</span>
            <div className="guide-text">
              <b>{s.title}</b>
              <span>{s.status}</span>
              {s.body}
            </div>
          </li>
        ))}
      </ol>
      <ErrorNote error={error} />
      {compact && onOpenWorkspace && current >= 0 && current < 3 && (
        <div><button className="primary" onClick={onOpenWorkspace}>{count ? 'Continue in the workspace' : 'Open workspace'}</button></div>
      )}
    </div>
  )
}
