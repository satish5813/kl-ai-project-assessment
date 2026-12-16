import { useEffect, useRef, useState } from 'react'
import { api, duration, fmtDate } from './api.js'
import { ErrorNote, Icon, Steps, useNow, usePoll } from './ui.jsx'
import { FullReport } from './Report.jsx'
import { ProjectCard } from './ProjectCard.jsx'
import Workspace from './Workspace.jsx'
import { CodeSummary, useProgress } from './NextSteps.jsx'
import ReviewPoints from './ReviewPoints.jsx'

const ORDER = ['Bring your code', 'Submit', 'Review', 'Interview', 'Result']

function stepIndex(state) {
  const { phase, github, interview } = state
  if (phase === 'approved') return 5
  if (phase === 'reviewed') return interview && interview.status === 'scored' ? 4 : 3
  if (phase === 'processing' || phase === 'locked' || phase === 'failed') return 2
  return github.login || state.workspace_has_code ? 1 : 0
}

function Stepper({ state }) {
  const at = stepIndex(state)
  return (
    <div className="card">
      <div className="journey" role="list" aria-label="Your progress">
        {ORDER.map((label, i) => (
          <div key={label} role="listitem" className={`j ${i < at ? 'done' : i === at ? 'now' : ''}`}>{label}</div>
        ))}
      </div>
    </div>
  )
}

function ConnectGitHub({ state, reload }) {
  const [username, setUsername] = useState('')
  const [error, setError] = useState('')
  const connect = async (event) => {
    event.preventDefault()
    if (!username.trim()) return setError('Paste your repository link.')
    setError('')
    try {
      const done = await api('/student/github/connect', { method: 'POST', body: { username: username.trim() } })
      if (done.repo) sessionStorage.setItem('pa_repo', done.repo)
      reload()
    } catch (e) {
      setError(e.message)
    }
  }
  if (state.github.login) {
    return (
      <div className="row between">
        <p className="muted">GitHub connected as <b>{state.github.login}</b>.</p>
        {!state.submission && !state.github.oauth && (
          <button onClick={async () => {
            try { await api('/student/github/disconnect', { method: 'POST' }); sessionStorage.removeItem('pa_repo'); reload() } catch (e) { setError(e.message) }
          }}>Use a different GitHub account</button>
        )}
        <ErrorNote error={error} />
      </div>
    )
  }
  if (state.github.oauth) {
    return <a className="btn primary" href="/api/github/oauth/start">Connect GitHub</a>
  }
  return (
    <form className="grid" onSubmit={connect}>
      <label>Link to your public GitHub repository
        <input value={username} onChange={(e) => setUsername(e.target.value)} placeholder="https://github.com/your-name/your-project" />
      </label>
      <ErrorNote error={error} />
      <div><button className="primary">Connect GitHub</button></div>
      <p className="hint">The repository must be public. You can also type just your GitHub username and pick the repository from a list.</p>
    </form>
  )
}

function SelectProject({ reload }) {
  const [repos, setRepos] = useState(null)
  const [filter, setFilter] = useState('')
  const [repo, setRepo] = useState(null)
  const [branches, setBranches] = useState([])
  const [branch, setBranch] = useState('')
  const [confirm, setConfirm] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const [link, setLink] = useState('')

  const choose = async (item) => {
    setRepo(item)
    setConfirm(false)
    setError('')
    setBranches([])
    try {
      const list = await api(`/student/branches?repo=${encodeURIComponent(item.full_name)}`)
      setBranches(list)
      setBranch(list.find((b) => b.name === item.default_branch)?.name || list[0]?.name || '')
    } catch (e) {
      setError(e.message)
    }
  }
  const useLink = (value) => {
    const match = value.trim().replace(/\.git$/, '').match(/(?:github\.com\/)?([A-Za-z0-9-]+\/[A-Za-z0-9._-]+)\/?$/)
    if (!match) return setError('Paste a link like https://github.com/your-name/your-project')
    const item = { full_name: match[1], description: 'The repository you pasted' }
    setRepos((list) => [item, ...(list || []).filter((r) => r.full_name.toLowerCase() !== item.full_name.toLowerCase())])
    return choose(item)
  }
  useEffect(() => {
    const pasted = sessionStorage.getItem('pa_repo')
    api('/student/repos').then((list) => setRepos((now) => [...(now || []), ...list.filter((r) => !(now || []).some((n) => n.full_name === r.full_name))]))
      .catch((e) => { setRepos((now) => now || []); if (!pasted) setError(`${e.message} You can paste your repository link below instead.`) })
    if (pasted) useLink(pasted)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  const lock = async () => {
    setBusy(true)
    setError('')
    try {
      await api('/student/lock', { method: 'POST', body: { repo: repo.full_name, branch } })
      reload()
    } catch (e) {
      setError(e.message)
      setBusy(false)
    }
  }
  const shown = (repos || []).filter((r) => r.full_name.toLowerCase().includes(filter.toLowerCase()))
  return (
    <div className="grid">
      <form className="row" onSubmit={(e) => { e.preventDefault(); useLink(link) }}>
        <input style={{ flex: 1, width: 'auto' }} placeholder="Paste your repository link: https://github.com/your-name/your-project" value={link} onChange={(e) => setLink(e.target.value)} />
        <button>Use this link</button>
      </form>
      {(repos || []).length > 3 && <input placeholder="Search your repositories" value={filter} onChange={(e) => setFilter(e.target.value)} />}
      {repos === null && !error && <p className="muted">Loading your repositories…</p>}
      {repos && repos.length === 0 && !error && <p className="muted">No public repositories were listed. Paste your repository link above.</p>}
      <div className="repo-list">
        {shown.map((r) => (
          <button type="button" key={r.full_name} className={`repo ${repo?.full_name === r.full_name ? 'on' : ''}`} onClick={() => choose(r)}>
            <span><b>{r.full_name}</b><br /><span className="hint">{r.description || 'No description'}</span></span>
            <span className="hint">{r.language || ''}</span>
          </button>
        ))}
      </div>
      {repo && branches.length > 0 && (
        <div className="field-row">
          <label>Branch to assess ({branches.length} in this repository)
            <select value={branch} onChange={(e) => { setBranch(e.target.value); setConfirm(false) }}>
              {branches.map((b) => <option key={b.name} value={b.name}>{b.name}</option>)}
            </select>
          </label>
        </div>
      )}
      <ErrorNote error={error} />
      {repo && branch && !confirm && <div><button className="primary" onClick={() => setConfirm(true)}>Submit this project</button></div>}
      {confirm && (
        <div className="notice warn grid">
          <span>Submit <b>{repo.full_name}</b> on branch <b>{branch}</b> for your whole team? The latest commit on that
            branch is what gets reviewed. If changes are needed, your admin can open it again.</span>
          <div className="row">
            <button className="primary" disabled={busy} onClick={lock}>{busy ? 'Submitting…' : 'Yes, submit it'}</button>
            <button onClick={() => setConfirm(false)}>Cancel</button>
          </div>
        </div>
      )}
    </div>
  )
}

function Interview({ onDone }) {
  const [paper, setPaper] = useState(null)
  const [answers, setAnswers] = useState({})
  const [error, setError] = useState('')
  const [confirm, setConfirm] = useState(false)
  const [busy, setBusy] = useState(false)
  const offset = useRef(0)
  const latest = useRef(answers)
  latest.current = answers
  const now = useNow(500)

  const finish = useRef(onDone)
  finish.current = onDone
  useEffect(() => {
    // Load the paper once. Reloading it would replace answers typed since the last autosave.
    api('/student/interview').then((data) => {
      if (data.status === 'scored') return finish.current()
      offset.current = new Date(data.server_time) - Date.now()
      setPaper(data)
      setAnswers(data.answers || {})
    }).catch((e) => setError(e.message))
  }, [])

  useEffect(() => {
    if (!paper) return undefined
    const id = setInterval(() => {
      api('/student/interview/save', { method: 'POST', body: { answers: latest.current } }).catch(() => {})
    }, 15000)
    return () => clearInterval(id)
  }, [paper])

  const submit = async () => {
    if (busy) return
    setBusy(true)
    try {
      await api('/student/interview/submit', { method: 'POST', body: { answers: latest.current } })
      onDone()
    } catch (e) {
      if (e.status === 409) return onDone()
      setError(e.message)
      setBusy(false)
    }
  }

  const left = paper ? new Date(paper.deadline_at) - (now + offset.current) : 1
  useEffect(() => {
    if (paper && left <= 0) submit()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [left <= 0, paper])

  if (!paper) return <div className="card"><ErrorNote error={error} />{!error && <p className="muted">Loading the interview…</p>}</div>
  const set = (id, value) => setAnswers((a) => ({ ...a, [id]: value }))
  const done = paper.questions.filter((q) => answers[q.id] !== undefined && answers[q.id] !== '').length
  return (
    <div className="grid">
      <div className={`timer ${left < 120000 ? 'low' : ''}`}>
        <span>{done} of {paper.questions.length} answered · answers save automatically</span>
        <b>{duration(left)}</b>
      </div>
      {paper.questions.map((q, i) => (
        <div className="q" key={q.id}>
          <div className="qn">Question {i + 1} · {q.type === 'mcq' ? 'choose one' : 'written answer'}</div>
          <div className="qt">{q.text}</div>
          {q.type === 'mcq' ? q.options.map((option, index) => (
            <label key={index} className={`opt ${answers[q.id] === index ? 'on' : ''}`}>
              <input type="radio" name={q.id} checked={answers[q.id] === index} onChange={() => set(q.id, index)} />
              <span className="mono">{option}</span>
            </label>
          )) : (
            <textarea value={answers[q.id] || ''} onChange={(e) => set(q.id, e.target.value)}
              placeholder="Answer in your own words. Name the files and functions you mean." />
          )}
        </div>
      ))}
      <ErrorNote error={error} />
      {!confirm ? <div><button className="primary" onClick={() => setConfirm(true)}>Submit interview</button></div> : (
        <div className="notice warn grid">
          <span>Submit now? You have answered {done} of {paper.questions.length}. You can't change answers afterwards.</span>
          <div className="row">
            <button className="primary" disabled={busy} onClick={submit}>{busy ? 'Submitting…' : 'Yes, submit'}</button>
            <button onClick={() => setConfirm(false)}>Keep working</button>
          </div>
        </div>
      )}
    </div>
  )
}

function Result() {
  const [data, setData] = useState(null)
  useEffect(() => {
    api('/student/report').then(setData).catch(() => {})
  }, [])
  if (!data) return <div className="card"><p className="muted">Loading your report…</p></div>
  return (
    <div className="grid">
      {data.interview && data.interview.verdict && <div className="notice">Your interview: {data.interview.total} out of 100. {data.interview.verdict}.</div>}
      <FullReport report={data.report} rubric={data.rubric} total={data.total} grade={data.grade} shotBase="/api/student/shots" />
    </div>
  )
}

const PAGES = ['workspace', 'assessment']
const pageFromHash = () => (PAGES.includes(window.location.hash.slice(1)) ? window.location.hash.slice(1) : '')

// Where the team is now, in one sentence, with the one button that moves it on.
function StatusCard({ state, go }) {
  const { phase, window: win, team, interview } = state
  const at = stepIndex(state)
  let title
  let text
  let action = null
  if (at === 0) {
    title = 'Bring your project into the workspace'
    text = 'Load it from GitHub, upload a folder, or start writing. Every save is kept as a version under your name.'
    action = ['Open the workspace', 'workspace']
  } else if (at === 1) {
    if (phase === 'missed') {
      title = 'The time to submit has closed'
      text = `Submitting closed on ${fmtDate(win.closes_at)} and your team did not submit a project. Ask your admin to open it again.`
    } else {
      title = state.reopened ? 'Make the changes, then submit again' : 'Check it, run it, then submit it'
      text = state.reopened ? `Your admin asked for changes: ${state.reopened.note}`
        : phase === 'select'
          ? `The workspace shows what to fix and what the AI suggests. ${team.is_leader ? 'You submit' : `${team.leader || 'Your team leader'} submits`} it for review when ready. Submitting closes on ${fmtDate(win.closes_at)}.`
          : phase === 'not_open' ? `Get it ready now. Submitting opens on ${fmtDate(win.opens_at)}.` : 'Get it ready now. Your admin opens the assessment.'
      action = ['Open the workspace', 'workspace']
    }
  } else if (at === 2) {
    title = phase === 'failed' ? 'The review could not finish' : phase === 'processing' ? 'Your project is being reviewed' : 'Your project is submitted'
    text = phase === 'failed' ? 'Your admin has been shown the reason and can run it again.'
      : phase === 'processing' ? 'The tools and the AI are checking it now. You can follow each step.' : 'The review starts when your admin starts it.'
    action = ['See the review', 'assessment']
  } else if (at === 3) {
    title = interview && interview.can_start ? 'Answer the interview on your code' : 'Interview on your own code'
    text = interview && interview.can_start ? `${interview.questions} questions, ${interview.minutes} minutes. The timer can't be paused once you start.`
      : 'Your questions are ready. The interview opens when your admin opens it.'
    action = interview && interview.can_start ? ['Go to the interview', 'assessment'] : null
  } else if (at === 4) {
    title = 'Interview done'
    text = 'Your marks and report are released after your admin approves them.'
  } else {
    title = 'Your result is ready'
    text = 'See your marks, what was checked, and what to improve.'
    action = ['See your result', 'assessment']
  }
  return (
    <div className="card status-card">
      <div className="journey" role="list" aria-label="Your progress">
        {ORDER.map((label, i) => (
          <div key={label} role="listitem" className={`j ${i < at ? 'done' : i === at ? 'now' : ''}`}>{label}</div>
        ))}
      </div>
      <div className={`status-now ${at < ORDER.length ? "" : "done"}`}>
        <span className="status-tag">{at < ORDER.length ? `Now: step ${at + 1} of ${ORDER.length}` : 'Finished'}</span>
        <h2>{title}</h2>
        <p className="muted">{text}</p>
        {action && <div><button className="primary" onClick={() => go(action[1])}>{action[0]}</button></div>}
      </div>
    </div>
  )
}

function CodeCard() {
  const p = useProgress()
  if (!p.ready || !p.count) return null
  return <div className="card"><h2>Your code</h2><CodeSummary p={p} /></div>
}

export default function Student() {
  const [state, setState] = useState(null)
  const [progress, setProgress] = useState(null)
  const [inInterview, setInInterview] = useState(false)
  const [page, setPage] = useState(pageFromHash)
  const [error, setError] = useState('')
  const now = useNow(1000)
  const phaseRef = useRef('')
  const load = async () => {
    const next = await api('/student/state')
    setState(next)
    phaseRef.current = next.phase
    if (['processing', 'reviewed', 'approved', 'failed'].includes(next.phase)) {
      setProgress(await api('/student/progress'))
    }
    if (next.interview && next.interview.status === 'in_progress') setInInterview(true)
  }
  // Quick while something is changing (a review running, an interview about to open); slow otherwise.
  usePoll(load, () => (phaseRef.current === 'processing' ? 4000 : 20000), [])
  // The browser's Back and Forward buttons, or #workspace / #assessment in the address bar, change the page.
  useEffect(() => {
    const follow = () => setPage(pageFromHash())
    window.addEventListener('hashchange', follow)
    return () => window.removeEventListener('hashchange', follow)
  }, [])
  if (!state) return null
  const { phase, window: win, submission, interview, team } = state

  const startInterview = async () => {
    setError('')
    try {
      await api('/student/interview/start', { method: 'POST' })
      setInInterview(true)
    } catch (e) {
      setError(e.message)
    }
  }
  if (inInterview && interview && interview.status !== 'scored') {
    return <main className="page narrow"><Interview onDone={() => { setInInterview(false); load() }} /></main>
  }
  // Each page adds a history step, so Back returns to the page before instead of leaving the portal.
  const go = (to) => {
    if (to) window.location.hash = to
    else window.history.pushState(null, '', window.location.pathname)
    setPage(to)
    window.scrollTo(0, 0)
  }
  if (page === 'workspace' && team) return <Workspace team={team} onClose={() => { go(''); load() }} />

  if (page === 'assessment') {
    return (
      <main className="page narrow">
        <div className="page-head">
          <div>
            <button className="link" onClick={() => go('')}>← Home</button>
            <h1>Assessment</h1>
            <p>{[win && win.title, team && team.name].filter(Boolean).join(' · ') || 'Project assessment'}</p>
          </div>
          {win && phase === 'select' && <span className="pill lead">Submitting closes {fmtDate(win.closes_at)}</span>}
        </div>
        <Stepper state={state} />

        {phase === 'none' && <div className="card"><h2>Nothing is scheduled yet</h2><p className="muted">Your admin has not opened an assessment. Get your project ready in the workspace.</p></div>}
        {phase === 'not_open' && (
          <div className="card">
            <h2>Submitting opens in {duration(new Date(win.opens_at) - now)}</h2>
            <p className="muted">Opens {fmtDate(win.opens_at)} and closes {fmtDate(win.closes_at)}. Only the admin can change these times.</p>
          </div>
        )}
        {phase === 'missed' && <div className="card"><h2>The time to submit has closed</h2><p className="muted">It closed on {fmtDate(win.closes_at)} and your team did not submit a project. Contact your admin.</p></div>}

        {phase === 'select' && team && (
          <div className="card ws-card">
            <div>
              <h2>Submit the project you built in the workspace</h2>
              <p className="muted">{team.is_leader ? 'You submit it' : `${team.leader || 'Your team leader'} submits it`} from the workspace's Steps. After the review, your admin can open it again if changes are needed.</p>
            </div>
            <button className="primary" onClick={() => go('workspace')}>Open the workspace</button>
          </div>
        )}
        {['none', 'not_open', 'select'].includes(phase) && (
          <details className="card more">
            <summary><b>Or submit a GitHub repository instead</b> <span className="hint">for teams that work on GitHub, not in the workspace</span></summary>
            <div className="grid" style={{ marginTop: 14 }}>
              <ConnectGitHub state={state} reload={load} />
              {phase === 'select' && state.github.login && team && team.is_leader && <SelectProject reload={load} />}
              {phase === 'select' && team && !team.is_leader && <p className="muted">Only {team.leader || 'the team leader'} can lock the project for {team.name}.</p>}
            </div>
          </details>
        )}

        {submission && submission.card && (
          <section className="mycard" aria-label="Your team's project">
            <ProjectCard r={submission.card} pending={phase === 'reviewed' ? 'awaiting approval' : 'not scored yet'}
              note={`Locked by ${submission.locked_by} on ${fmtDate(submission.locked_at)}. Later changes are not assessed.`} />
          </section>
        )}
        {phase === 'locked' && <div className="notice">Your project is locked. The review starts when the admin starts it.</div>}
        {phase === 'failed' && <div className="notice warn">The review could not finish for this project. Your admin has been shown the reason and can run it again.</div>}

        {progress && phase !== 'approved' && (
          <div className="card"><Steps stages={progress.stages} showLog={false} title="Review progress" subtitle={submission ? submission.repo : ''} /></div>
        )}

        {phase === 'reviewed' && interview && (
          <div className="card">
            <h2>Interview on your own code</h2>
            {interview.status === 'scored' ? (
              <p className="muted">Your interview is submitted. Marks and the report are released after the admin approves them.</p>
            ) : interview.can_start ? (
              <div className="grid">
                <p className="muted">{interview.questions} questions (multiple choice and written) about the code you wrote. You get {interview.minutes} minutes, and the timer can't be paused once you start.</p>
                <ErrorNote error={error} />
                <div><button className="primary" onClick={startInterview}>Start the interview</button></div>
              </div>
            ) : (
              <p className="muted">Your questions are ready. The interview opens when the admin opens it.</p>
            )}
          </div>
        )}
        {phase === 'approved' && <Result />}
        {phase === 'approved' && (
          <div className="card grid">
            <div className="row between">
              <div>
                <h2>Your review points</h2>
                <p className="hint">What the review asks you to change. Keep working in the workspace: each fix you save is checked again and its point ticks itself.</p>
              </div>
              <button className="primary" onClick={() => go('workspace')}>Open the workspace</button>
            </div>
            <ReviewPoints url="/student/review-points" canMark />
          </div>
        )}
        {progress && phase === 'approved' && (
          <div className="card"><Steps stages={progress.stages} showLog={false} title="How your project was reviewed" subtitle="Press Replay to watch it again" /></div>
        )}
        {team && <CodeCard />}
      </main>
    )
  }

  return (
    <main className="page narrow">
      <div className="hero">
        <div>
          <h1>{team && team.project_title ? team.project_title : win ? win.title : 'Project assessment'}</h1>
          <p className="sub">{team ? `${win ? `${win.title}. ` : ''}${team.name}${team.branch || team.section ? `, ${[team.batch, team.branch, team.section && `section ${team.section}`].filter(Boolean).join(' ')}` : ''}` : 'You are not in a team yet. Ask your admin to add you.'}</p>
          {team && (
            <div className="chips">
              <span className={`chip ${team.is_leader ? 'lead' : ''}`}>{team.is_leader ? 'You are the team leader' : `Team leader: ${team.leader || 'not set'}`}</span>
              {team.members.map((m) => <span className="chip" key={m.login_id}>{m.name}</span>)}
            </div>
          )}
        </div>
        {win && phase === 'not_open' && <div className="clock"><b>{duration(new Date(win.opens_at) - now)}</b><span>until locking opens</span></div>}
        {win && phase === 'select' && <div className="clock"><b>{duration(new Date(win.closes_at) - now)}</b><span>left to lock your project</span></div>}
      </div>
      {team && <StatusCard state={state} go={go} />}
      {team && (
        <div className="home-doors">
          <button className="door" onClick={() => go('workspace')}>
            <span className="door-icon"><Icon name="code" size={24} /></span>
            <span className="door-kicker">1 · Build</span>
            <b>Workspace</b>
            <span>Write your code, see what to fix and what the AI suggests, run it, and submit it.</span>
            <span className="door-go">Open the workspace →</span>
          </button>
          <button className="door" onClick={() => go('assessment')}>
            <span className="door-icon"><Icon name="shield" size={24} /></span>
            <span className="door-kicker">2 · Assessment</span>
            <b>Review, interview and result</b>
            <span>Follow the review after submitting, answer the interview on your code, and see your marks.</span>
            <span className="door-go">Go to the assessment →</span>
          </button>
        </div>
      )}
    </main>
  )
}
