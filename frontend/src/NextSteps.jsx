import { useEffect, useRef, useState } from 'react'
import { api, fmtDate } from './api.js'
import { ErrorNote } from './ui.jsx'

const LOCKED = ['locked', 'processing', 'reviewed', 'approved', 'failed']
const BROUGHT_IN = /^(Import|Upload|Add|Workspace created)\b/
const LABEL = { high: 'must fix', medium: 'should fix' }
const plural = (n, word) => `${n.toLocaleString('en-IN')} ${word}${n === 1 ? '' : 's'}`

// Everything the student's guide needs, loaded once and shared by the bar, the steps and the code summary.
// files: the workspace's file count when the caller has it; leave it out to load it here.
export function useProgress({ files, refreshKey, running } = {}) {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const timer = useRef(null)
  const load = async () => {
    try {
      const [live, state, history, ws] = await Promise.all([
        api('/student/workspace/live-review'), api('/student/state'), api('/student/workspace/history'),
        files === undefined ? api('/student/workspace') : null,
      ])
      setData({ live, state, history, files: ws ? ws.files.length : undefined })
      setError('')
      clearTimeout(timer.current)
      timer.current = setTimeout(load, live.status === 'idle' ? 15000 : 4000)
    } catch (e) {
      setError(e.message)
    }
  }
  useEffect(() => {
    load()
    return () => clearTimeout(timer.current)
  }, [refreshKey, running]) // eslint-disable-line react-hooks/exhaustive-deps

  const count = files ?? data?.files ?? null
  if (!data || count === null) return { ready: false, error }
  const { live, state, history } = data
  const checks = live.checks || {}
  const ai = live.ai || {}
  const fresh = live.ai_current ? (ai.issues || []) : [] // advice about older code is shown, but not counted
  const counts = checks.counts || { high: 0, medium: 0 }
  const must = counts.high + fresh.filter((i) => i.severity === 'high').length
  const should = counts.medium + fresh.filter((i) => i.severity === 'medium').length
  const problems = [
    ...fresh.filter((i) => i.severity === 'high' || i.severity === 'medium').map((i) => ({ ...i, text: i.problem })),
    ...(checks.findings || []).filter((f) => f.severity === 'high' || f.severity === 'medium').map((f) => ({ ...f, text: f.message })),
  ].sort((a, b) => (a.severity === 'high' ? 0 : 1) - (b.severity === 'high' ? 0 : 1))
  const lastOf = (mode) => live.runs.find((r) => r.kind === 'run' && r.mode === mode)
  const tests = lastOf('tests')
  const app = lastOf('app')
  const failed = [tests, app].filter((r) => r && r.ok === false)
  const checking = live.status === 'checking'
  const { phase } = state
  const locked = LOCKED.includes(phase)
  const runs = !!(tests?.ok || app?.ok) && failed.length === 0
  const done = [count > 0, count > 0 && !!live.checks && !checking && must === 0, runs, locked]
  const rules = [
    { ok: count > 0, text: 'Your code is in the workspace' },
    { ok: !!live.checks && !checking, text: 'Your latest change has been checked' },
    { ok: !!live.checks && must === 0, text: must ? `No "must fix" problems are left (${must} now)` : 'No "must fix" problems are left' },
    { ok: runs, text: failed.length ? 'The project runs without failing (it failed last time)' : 'The project has run without failing' },
  ]
  return {
    ready: true, error, reload: load, live, state, history, count, ai, checks, must, should, problems,
    advice: ai.next_steps || [], tests, app, failed, checking, phase, locked, done, rules,
    canLock: phase === 'select' && !!state.team?.is_leader && rules.every((r) => r.ok),
    current: done.indexOf(false), finished: done.filter(Boolean).length,
  }
}

const STEP_TITLES = ['Bring your code in', 'Fix the errors', 'Run it and check it works', 'Lock your project']

// One line above the editor: where the team is and the single most useful thing to do now.
export function StepBar({ p, onShow }) {
  if (!p.ready) return null
  const at = p.current
  let text
  if (at === -1) text = 'All four steps are done. Your project is locked for assessment.'
  else if (at === 0) text = 'Bring your project in: load it from GitHub, upload a folder, or start with an empty file.'
  else if (at === 1) text = p.checking ? 'Checking your latest change…' : `Fix ${p.must ? plural(p.must, '"must fix" problem') : 'the problems'} and save. ${p.advice[0] ? `The AI suggests: ${p.advice[0]}` : ''}`
  else if (at === 2) text = p.failed.length ? 'Your last run failed. Fix it, save, and run again.' : 'Run the tests or start the app to check that it works.'
  else text = p.canLock ? 'Everything is ready. Lock your project for the whole team.' : 'Lock your project once the steps above are done.'
  return (
    <div className={`ws-guide ${at === -1 ? 'all' : ''}`}>
      <span className="ws-guide-step">{at === -1 ? 'Done' : `Step ${at + 1} of 4`}</span>
      <div className="ws-guide-text"><b>{at === -1 ? 'Locked' : STEP_TITLES[at]}</b><span>{text}</span></div>
      <div className="ws-guide-dots" aria-hidden="true">{p.done.map((d, i) => <i key={i} className={d ? 'done' : i === at ? 'now' : ''} />)}</div>
      {onShow && <button className="small" onClick={onShow}>See all steps</button>}
    </div>
  )
}

// How much code there is, how it is doing, and who wrote it.
export function CodeSummary({ p }) {
  if (!p.ready) return null
  const c = p.checks
  const members = p.state.team?.members || []
  const people = members.map((m) => {
    const mine = p.history.filter((v) => v.login_id === m.login_id)
    const written = mine.filter((v) => !BROUGHT_IN.test(v.message)).reduce((s, v) => s + v.added, 0)
    const brought = mine.filter((v) => BROUGHT_IN.test(v.message)).reduce((s, v) => s + v.added, 0)
    return { ...m, saves: mine.length, written, brought }
  })
  const tiles = [
    [c.code_lines != null ? c.code_lines.toLocaleString('en-IN') : '–', 'lines of code'],
    [c.code_files ?? '–', 'code files'],
    [c.test_files ?? '–', 'test files'],
    [c.quality ? `${c.quality.met_pct}%` : '–', 'quality checklist'],
  ]
  return (
    <div className="code-sum">
      <div className="code-sum-tiles">{tiles.map(([v, l]) => <div key={l}><b>{v}</b><span>{l}</span></div>)}</div>
      {(c.languages || []).length > 0 && <p className="hint">{c.languages.map((l) => `${l.name} ${l.pct}%`).join(' · ')}</p>}
      <table className="code-sum-people">
        <thead><tr><th>Teammate</th><th>Lines typed</th><th>Lines brought in</th><th>Saves</th></tr></thead>
        <tbody>
          {people.map((m) => (
            <tr key={m.login_id}><td>{m.name}</td><td>{m.written.toLocaleString('en-IN')}</td><td>{m.brought.toLocaleString('en-IN')}</td><td>{m.saves}</td></tr>
          ))}
        </tbody>
      </table>
      <p className="hint">"Lines typed" are written here in the portal or VS Code. "Brought in" is everything loaded from GitHub or uploaded, documents included, so it can be more than the lines of code. Your teacher sees the same numbers.</p>
    </div>
  )
}

// The four steps in full, with what to fix, the AI's advice, the run results and the lock.
export default function NextSteps({ p, onOpen, onRun, onTab, running }) {
  const [confirm, setConfirm] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  if (!p.ready) return p.error ? <ErrorNote error={p.error} /> : <p className="hint">Loading your next steps…</p>
  const { count, live, state, done, current, problems, advice, tests, app, failed } = p
  const { window: win, team, submission, phase } = state

  const lock = async () => {
    setBusy(true)
    setError('')
    try {
      await api('/student/workspace/lock', { method: 'POST' })
      setConfirm(false)
      await p.reload()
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
    : <span className={`pill ${run.ok ? 'good' : 'bad'}`}>{what}: {run.ok ? good : 'failed'}</span>)

  const lockText = () => {
    if (p.locked) return `Locked${submission?.locked_at ? ` on ${fmtDate(submission.locked_at)}` : ''}. The admin starts the review; your marks come after it.`
    if (!win || phase === 'none') return 'No assessment is open yet. Your admin opens one, then you can lock.'
    if (phase === 'not_open') return `Locking opens on ${fmtDate(win.opens_at)}.`
    if (phase === 'missed') return `The time to lock closed on ${fmtDate(win.closes_at)}. Ask your admin to open it again.`
    if (!team?.is_leader) return `Only ${team?.leader || 'your team leader'} can lock, and only once the errors are fixed and the project runs. Locking closes on ${fmtDate(win.closes_at)}.`
    return `Lock opens once the errors are fixed and saved, and the project runs. Locking closes on ${fmtDate(win.closes_at)}.`
  }

  const steps = [
    {
      status: count > 0 ? `${plural(count, 'file')} in your workspace.` : 'Load it from GitHub, upload a folder, or start with an empty file.',
    },
    {
      status: count === 0 ? 'The check starts once your code is in.'
        : p.checking ? 'Checking your latest change…'
          : !live.checks ? 'The check runs a few seconds after your next save.'
            : p.must ? `${plural(p.must, '"must fix" problem')} and ${plural(p.should, '"should fix" problem')}. Fix the "must fix" ones first, then save: every save is checked again.`
              : p.should ? `No "must fix" problems. ${plural(p.should, '"should fix" problem')} would make the project better.` : 'No problems found.',
      body: count > 0 && (
        <>
          {advice.length > 0 && (
            <div className="guide-ai">
              <b>The AI suggests</b>
              <ol>{advice.map((s, n) => <li key={n}>{s}</li>)}</ol>
              {!live.ai_current && <span className="hint">From the AI's last look. It looks again by itself while you work{live.ai_every_minutes ? `, about every ${live.ai_every_minutes} minutes` : ''}.</span>}
            </div>
          )}
          {live.ai_enabled && !p.ai.summary && <p className="hint">The AI's advice appears here after its first look{live.ai_every_minutes ? `, within ${live.ai_every_minutes} minutes` : ''}.</p>}
          {problems.length > 0 && (
            <ul className="guide-list">
              {problems.slice(0, 5).map((x, n) => (
                <li key={n}>
                  <span className={`pill ${x.severity === 'high' ? 'bad' : 'warn'}`}>{LABEL[x.severity]}</span>{' '}
                  {where(x.file, x.line)} {x.text}
                  {x.fix && <div className="guide-fix">How to fix: {x.fix}</div>}
                </li>
              ))}
              {p.must + p.should > 5 && <li className="hint">See every problem in the <button className="linkish" onClick={() => onTab?.('review')}>Review tab</button>.</li>}
            </ul>
          )}
        </>
      ),
    },
    {
      status: count === 0 ? 'Run the tests and start the app once your code is in.'
        : done[2] ? 'Your project runs.'
          : failed.length ? `${failed.map((r) => (r.mode === 'tests' ? 'The tests' : 'The app')).join(' and ')} failed. Fix it, save, and run again.`
            : 'Run the tests, or start the app. Both run in a safe sandbox with no internet.',
      body: count > 0 && (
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
      status: lockText(),
      body: !p.locked && phase === 'select' && count > 0 && (
        <>
          <ul className="guide-rules">
            {p.rules.map((r) => <li key={r.text} className={r.ok ? 'ok' : ''}><span aria-hidden="true">{r.ok ? '✓' : '○'}</span>{r.text}</li>)}
          </ul>
          {team?.is_leader && (!confirm ? (
            <div>
              <button className="primary" disabled={!p.canLock} onClick={() => setConfirm(true)}>Lock the project</button>
              {!p.canLock && <span className="hint" style={{ marginLeft: 10 }}>Opens when every line above has a tick.</span>}
            </div>
          ) : (
            <div className="notice warn grid">
              <span>Lock the latest version ({plural(count, 'file')}) for your whole team? That version is what gets assessed. You can keep working, but later changes are not assessed.</span>
              <div className="row">
                <button className="primary" disabled={busy} onClick={lock}>{busy ? 'Locking…' : 'Yes, lock it'}</button>
                <button onClick={() => setConfirm(false)}>Not yet</button>
              </div>
            </div>
          ))}
        </>
      ),
    },
  ]

  return (
    <div className="guide">
      <div className="guide-head">
        <h3>{current === -1 ? 'All steps done' : 'Your next steps'}</h3>
        <span className="hint">{p.finished} of 4 done</span>
      </div>
      <div className="guide-bar" aria-hidden="true"><span style={{ width: `${p.finished * 25}%` }} /></div>
      <ol className="guide-steps">
        {steps.map((s, i) => (
          <li key={STEP_TITLES[i]} className={done[i] ? 'done' : i === current ? 'now' : 'later'}>
            <span className="guide-dot" aria-hidden="true">{done[i] ? '✓' : i + 1}</span>
            <div className="guide-text">
              <b>{STEP_TITLES[i]}</b>
              <span>{s.status}</span>
              {s.body}
            </div>
          </li>
        ))}
      </ol>
      <ErrorNote error={error} />
      {count > 0 && (
        <>
          <h3>Your code</h3>
          <CodeSummary p={p} />
        </>
      )}
    </div>
  )
}
