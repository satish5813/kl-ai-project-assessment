import LiveReview from './LiveReview.jsx'
import { useEffect, useRef, useState } from 'react'
import { api, fmtDate, fromLocalInput, toLocalInput } from './api.js'
import { Brand, CountUp, Donut, ErrorNote, Grade, HBars, Histogram, StatusPill, Steps, usePoll } from './ui.jsx'
import { FullReport } from './Report.jsx'
import { ProjectCard } from './ProjectCard.jsx'
import ReviewPoints from './ReviewPoints.jsx'

const rupees = (v) => `₹${Number(v || 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
const pct = (v) => (v === null || v === undefined ? '—' : `${v}%`)
const scoreTone = (v) => (v >= 80 ? 'good' : v >= 50 ? '' : v >= 35 ? 'warn' : 'bad')

function WindowForm({ initial, onSaved, onCancel }) {
  const [form, setForm] = useState({
    title: initial?.title || '',
    opens_at: toLocalInput(initial?.opens_at),
    closes_at: toLocalInput(initial?.closes_at),
    interview_minutes: initial?.interview_minutes || 30,
    auto_process: initial?.auto_process || false,
  })
  const [error, setError] = useState('')
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.type === 'checkbox' ? e.target.checked : e.target.value })
  const save = async (event) => {
    event.preventDefault()
    if (!form.title.trim() || !form.opens_at || !form.closes_at) return setError('Enter a title, an opening time and a closing time.')
    setError('')
    const body = { ...form, opens_at: fromLocalInput(form.opens_at), closes_at: fromLocalInput(form.closes_at), interview_minutes: Number(form.interview_minutes) }
    try {
      const saved = initial
        ? await api(`/admin/windows/${initial.id}`, { method: 'PATCH', body })
        : await api('/admin/windows', { method: 'POST', body })
      onSaved(saved)
    } catch (e) {
      setError(e.message)
    }
  }
  return (
    <form className="grid" onSubmit={save}>
      <label>Title<input value={form.title} onChange={set('title')} placeholder="Final milestone, 2023 batch" /></label>
      <div className="field-row">
        <label>Team leaders can select from<input type="datetime-local" value={form.opens_at} onChange={set('opens_at')} /></label>
        <label>Selection closes at<input type="datetime-local" value={form.closes_at} onChange={set('closes_at')} /></label>
        <label>Interview time (minutes)<input type="number" min="5" max="180" value={form.interview_minutes} onChange={set('interview_minutes')} /></label>
      </div>
      <label className="row" style={{ display: 'flex' }}>
        <input type="checkbox" style={{ width: 'auto' }} checked={form.auto_process} onChange={set('auto_process')} />
        Start processing automatically when the window closes
      </label>
      <ErrorNote error={error} />
      <div className="row">
        <button className="primary">{initial ? 'Save changes' : 'Create assessment'}</button>
        {onCancel && <button type="button" onClick={onCancel}>Cancel</button>}
      </div>
    </form>
  )
}

function Submission({ id, onBack }) {
  const [data, setData] = useState(null)
  const [marks, setMarks] = useState(null)
  const [reason, setReason] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [deleting, setDeleting] = useState(false)
  const [why, setWhy] = useState('')
  const [reopening, setReopening] = useState(false)
  const [change, setChange] = useState('')
  const load = async () => {
    const next = await api(`/admin/submissions/${id}`)
    setData(next)
    setMarks((current) => current || Object.fromEntries(next.rubric.map((r) => [r.key, r.final ?? r.suggested])))
  }
  usePoll(load, 2500, [id])
  const [built, setBuilt] = useState(null)
  const teamId = data?.team_id
  useEffect(() => {
    if (teamId) api(`/admin/teams/${teamId}/workspace`).then(setBuilt).catch(() => {})
  }, [teamId])
  if (!data) return <main className="page"><p className="muted">Loading…</p></main>

  const rubricReady = data.rubric.length > 0 && marks && data.rubric.every((r) => r.key in marks)
  const total = rubricReady ? Math.round(data.rubric.reduce((sum, r) => sum + Number(marks[r.key] || 0), 0) * 10) / 10 : null
  const changed = rubricReady && data.rubric.some((r) => Number(marks[r.key]) !== r.suggested)
  const act = async (path, body, message) => {
    setError('')
    setNotice('')
    try {
      await api(path, { method: 'POST', body })
      if (path.endsWith('reprocess')) setMarks(null)
      setNotice(message)
      await load()
    } catch (e) {
      setError(e.message)
    }
  }
  const approve = () => {
    if (changed && !reason.trim()) return setError('Give a reason for changing the suggested marks.')
    const payload = Object.fromEntries(data.rubric.map((r) => [r.key, Number(marks[r.key])]))
    return act(`/admin/submissions/${id}/approve`, { marks: payload, reason }, 'Marks approved and released to the team.')
  }
  const remove = async () => {
    if (!why.trim()) return setError('Give the reason for deleting this project.')
    setError('')
    try {
      await api(`/admin/submissions/${id}/delete`, { method: 'POST', body: { reason: why } })
      onBack()
    } catch (e) {
      setError(e.message)
    }
  }

  const live = <div className="card"><Steps stages={data.stages} title="Live processing" subtitle={`${data.team}, ${data.repo}`} /></div>
  const approveTab = (
    <div className="card">
      <div className="card-head"><h2>Approve the marks</h2><p>Final total <b>{total ?? '—'}</b> out of 100</p></div>
      {!rubricReady ? <p className="muted">The rubric is filled in when the review finishes.</p> : (
        <>
          <div className="table-wrap">
            <table>
              <thead><tr><th>Criterion</th><th className="num">Suggested</th><th className="num">Final</th><th>Basis</th><th>Why</th></tr></thead>
              <tbody>
                {data.rubric.map((r) => (
                  <tr key={r.key}>
                    <td style={{ fontWeight: 600, minWidth: 180 }}>{r.title}</td>
                    <td className="num" style={{ whiteSpace: 'nowrap' }}>{r.suggested} / {r.max}</td>
                    <td className="num">
                      <input type="number" min="0" max={r.max} step="0.5" style={{ width: 84 }} aria-label={`Final marks for ${r.title}`}
                        value={marks[r.key]} onChange={(e) => setMarks({ ...marks, [r.key]: e.target.value })} />
                    </td>
                    <td><span className={`pill ${r.source === 'tools' ? 'tool' : 'ai'}`}>{r.source === 'tools' ? 'Tools' : 'Tools and AI'}</span></td>
                    <td>{r.rationale}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {['reviewed', 'approved'].includes(data.status) ? (
            <div className="grid" style={{ marginTop: 14 }}>
              {changed && <label>Reason for changing the suggested marks<input value={reason} onChange={(e) => setReason(e.target.value)} /></label>}
              <div className="row">
                <button className="primary" onClick={approve}>{data.status === 'approved' ? 'Approve again with these marks' : 'Approve and release marks'}</button>
                {data.approved_at && <span className="hint">Approved by {data.approved_by} on {fmtDate(data.approved_at)}{data.override_reason ? `. Reason: ${data.override_reason}` : ''}</span>}
              </div>
            </div>
          ) : <p className="hint" style={{ marginTop: 10 }}>Marks can be approved when the review has finished.</p>}
        </>
      )}
    </div>
  )
  const interviewTab = (
    <div className="card">
      <div className="card-head"><h2>Did each student do the work?</h2><p>10 multiple-choice and 5 written questions on the team's own code.</p></div>
      {data.interviews.length === 0 && <p className="muted">Questions are prepared at the end of the review.</p>}
      {data.interviews.map((i) => (
        <details key={i.login_id} style={{ padding: '10px 0', borderBottom: '1px solid var(--line)' }}>
          <summary>
            {i.student} ({i.login_id}){' '}
            {i.status === 'scored'
              ? <><b>{i.total} / 100</b> <span className={`pill ${i.total >= 70 ? 'good' : i.total >= 40 ? 'warn' : 'bad'}`}>{i.verdict}</span></>
              : <span className="pill">{i.status === 'in_progress' ? 'In progress' : 'Not started'}</span>}
          </summary>
          {i.status === 'scored' && <p className="hint">Multiple choice {i.mcq}, written {i.written} (marked by {i.grading.written_marked_by === 'gemini' ? 'Gemini' : 'key-point match'})</p>}
          {i.questions.map((q, k) => {
            const given = i.answers ? i.answers[q.id] : undefined
            const g = i.grading?.detail?.[q.id]
            return (
              <div className="q" key={q.id} style={{ marginTop: 8 }}>
                <div className="qn">Question {k + 1}, {q.type === 'mcq' ? 'multiple choice' : 'written'}{q.basis ? `, from ${q.basis}` : ''}</div>
                <div className="qt">{q.text}</div>
                {q.type === 'mcq' ? q.options.map((option, index) => (
                  <div key={index} className={`opt ${index === q.answer ? 'right' : given === index ? 'wrong' : ''}`}>
                    <span className="mono">{option}</span>
                    {index === q.answer && <span className="hint">correct</span>}
                    {given === index && <span className="hint">student's answer</span>}
                  </div>
                )) : (
                  <>
                    <p style={{ whiteSpace: 'pre-wrap' }}>{given || <span className="muted">No answer</span>}</p>
                    <p className="hint">Expected: {q.reference}</p>
                    {g && <p className="hint"><b>{g.marks} / {g.max}</b> {g.comment}</p>}
                  </>
                )}
              </div>
            )
          })}
        </details>
      ))}
    </div>
  )
  const finished = ['reviewed', 'approved'].includes(data.status)
  const rubric = data.rubric.map((r) => ({ ...r, marks: r.final ?? r.suggested }))

  return (
    <main className="page">
      <div className="row between">
        <button className="link" onClick={onBack}>← All projects</button>
        <div className="row">
          <StatusPill status={data.status} />
          {['reviewed', 'failed'].includes(data.status) && <button onClick={() => act(`/admin/submissions/${id}/reprocess`, undefined, 'Queued to run again.')}>Run review again</button>}
          {data.status === 'locked' && <button className="primary" onClick={() => act(`/admin/submissions/${id}/start`, undefined, 'Review started. Follow it on the Live processing tab.')}>Start review</button>}
          {['reviewed', 'approved'].includes(data.status) && <button onClick={() => act(`/admin/submissions/${id}/run-project`, undefined, 'The project is being started. Open the Running app tab and reload in a few minutes.')}>Run project and take screenshots</button>}
          {data.status === 'locked' && <button onClick={() => act(`/admin/submissions/${id}/unlock`, undefined, 'Unlocked.').then(onBack)}>Unlock project</button>}
          {['locked', 'reviewed', 'approved', 'failed'].includes(data.status) && <button onClick={() => setReopening(!reopening)}>Reopen for changes</button>}
          <button className="danger" onClick={() => setDeleting(!deleting)}>Delete project</button>
        </div>
      </div>
      {reopening && (
        <div className="card grid">
          <h2>Reopen for changes?</h2>
          <p className="muted">{data.team} can then change their code and submit again. The new version is reviewed afresh; this review, its marks and interviews are cleared when they submit. The version submitted now stays saved.</p>
          <label>What should the team change? (the team sees this)<textarea rows={3} value={change} onChange={(e) => setChange(e.target.value)} placeholder="Add tests for the login page and fix the 2 security warnings." /></label>
          <div className="row">
            <button className="primary" onClick={() => act(`/admin/submissions/${id}/reopen`, { note: change }, 'Reopened. The team sees your note and can submit again.').then(() => setReopening(false))}>Reopen for changes</button>
            <button onClick={() => setReopening(false)}>Cancel</button>
          </div>
        </div>
      )}
      {deleting && (
        <div className="card grid" style={{ borderColor: '#e7c1bd' }}>
          <h2>Delete this project?</h2>
          <p className="muted">This removes {data.team}'s locked project, its review, marks, report and interviews. It cannot be undone. While the assessment is open, the team leader can then select a project again.</p>
          <label>Reason (kept in the audit record)<input value={why} onChange={(e) => setWhy(e.target.value)} placeholder="Team asked to change the repository" /></label>
          <div className="row"><button className="danger solid" onClick={remove}>Delete project</button><button onClick={() => setDeleting(false)}>Keep it</button></div>
        </div>
      )}
      {data.error && (data.status === 'reopened'
        ? <div className="notice warn"><b>Open for changes.</b> Your note to the team: {data.error}</div>
        : <div className="error">{data.error}</div>)}
      <ErrorNote error={error} />
      {notice && <div className="notice">{notice}</div>}

      <ProjectCard pending={data.status === 'reviewed' ? 'awaiting approval' : 'not scored'}
        r={{ ...data, members: data.members.map((m) => ({ roll: m.login_id, name: m.name, is_leader: m.is_leader, match: false })).sort((a, b) => b.is_leader - a.is_leader) }}
        note={`${data.status === 'approved' ? 'Approved score' : 'Suggested score, not yet approved'}. AI cost of this review ${rupees(data.cost.inr)}, ${(data.cost.tokens_in + data.cost.tokens_out).toLocaleString('en-IN')} tokens${data.members.length > 0 ? `, ${rupees(data.cost.inr / data.members.length)} per student` : ''}.`} />
      {data.report && !data.report.ai_mode && (
        <p className="notice warn">No Gemini key was set for this run, so the score comes from tool measurements only. Add a key in Settings and run the review again to switch the AI agents on.</p>
      )}

      <FullReport key={finished ? 'done' : 'live'} report={finished ? data.report : null} rubric={rubric}
        total={data.final_total ?? data.suggested_total} grade={data.final_grade ?? data.suggested_grade} showTeams
        start={finished ? 'summary' : 'live'} shotBase={`/api/admin/submissions/${id}/shots`}
        before={[{ key: 'live', label: 'Live processing', node: live }]}
        after={[{ key: 'approve', label: 'Approve marks', node: approveTab }, { key: 'interviews', label: 'Interviews', node: interviewTab, count: data.interviews.length || null },
          ...(finished ? [{ key: 'points', label: 'Review points', node: (
            <div className="card grid">
              <div><h2>Review points</h2><p className="hint">What the review asked {data.team} to change, and how far they have got. Points the tools can see tick themselves when the team saves a fix in the workspace; the team ticks the rest. Students see these after you approve.</p></div>
              <ReviewPoints url={`/admin/submissions/${id}/review-points`} />
            </div>
          ) }] : []),
          ...(built && built.used ? [{ key: 'built', label: 'How it was built', node: <BuildActivity data={built} /> }] : [])]} />
    </main>
  )
}

const minutes = (n) => (n >= 60 ? `${Math.floor(n / 60)} h ${n % 60} min` : `${n} min`)
const EVENT_TEXT = { save: 'saved', create: 'created', delete: 'deleted', rename: 'renamed', upload: 'uploaded', run: 'ran', lock: 'locked the workspace', local_run: 'ran on their own computer:', import: 'imported', ai: 'asked the AI helper about', reset_db: 'reset the database' }

function BuildActivity({ data }) {
  const num = (n) => Number(n || 0).toLocaleString('en-IN')
  return (
    <div className="card grid">
      <div className="card-head">
        <h2>How the project was built in the portal editor</h2>
        <p>{data.versions} saved versions, {data.files} files now</p>
      </div>
      <p className="muted">Counted by the editor as each student worked. Typed and pasted are characters. A large share of pasted text is not proof of copying; ask the student about it in the interview.</p>
      <div className="table-wrap">
        <table>
          <thead><tr><th>Student</th><th className="num">Active time</th><th className="num">Days</th><th className="num">Saves</th><th className="num">Typed</th><th className="num">Pasted</th><th className="num">Largest paste</th><th className="num">Runs (worked)</th><th className="num">Runs on own computer (worked)</th><th className="num">Lines added</th><th>Worth asking about</th></tr></thead>
          <tbody>
            {data.people.map((p) => (
              <tr key={p.login_id}>
                <td style={{ fontWeight: 600 }}>{p.name}{p.is_leader ? ' (leader)' : ''}<div className="hint">{p.login_id}{p.last ? `, last active ${fmtDate(p.last)}` : ''}</div></td>
                <td className="num">{p.active ? minutes(p.active_minutes) : '—'}</td>
                <td className="num">{p.days}</td>
                <td className="num">{p.saves}</td>
                <td className="num">{num(p.typed)}</td>
                <td className="num">{num(p.pasted)}{p.paste_pct ? <div className="hint">{p.paste_pct}%</div> : null}</td>
                <td className="num">{num(p.largest_paste)}</td>
                <td className="num">{p.runs} ({p.runs_ok})</td>
                <td className="num">{p.local_runs ? `${p.local_runs} (${p.local_runs_ok})` : '—'}</td>
                <td className="num">{num(p.lines_added)}</td>
                <td>{!p.active ? <span className="pill warn">Did not use the editor</span> : p.flags.length ? p.flags.map((f) => <span key={f} className="pill warn" style={{ marginRight: 4 }}>{f}</span>) : <span className="hint">Nothing unusual</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {data.locked.length > 0 && <p className="hint">Locked version {data.locked.map((l) => l.version.slice(0, 7)).join(', ')} on {fmtDate(data.locked[0].at)}. Work saved after that is not assessed.</p>}
      <h3>Live review</h3>
      <LiveReview url={`/admin/teams/${data.team_id}/live-review`} />
      <h3>Recent activity</h3>
      <div className="grid" style={{ gap: 4 }}>
        {data.recent.slice(0, 30).map((e, i) => (
          <div key={i} className="hint">
            {fmtDate(e.at)}: <b style={{ color: 'var(--ink)' }}>{e.who}</b> {EVENT_TEXT[e.kind] || e.kind} {e.kind === 'local_run' ? <code>{e.detail.command}</code> : e.kind === 'run' ? `${e.detail.mode === 'file' ? e.path : e.detail.mode === 'tests' ? 'the tests' : 'the app'}${e.detail.ok ? '' : ' (problem)'}` : e.path}
            {e.detail && e.detail.pasted >= 500 ? `, pasted ${num(e.detail.pasted)} characters` : ''}
          </div>
        ))}
      </div>
    </div>
  )
}

const ROSTER_HEAD = 'roll_no,name,team,section,branch,batch,project_title,leader,password'

function TeamCard({ t, onOpen, onPatch, onActivity }) {
  const [edit, setEdit] = useState(null)
  const linked = t.members.filter((m) => m.github_login).length
  const tone = !t.members.length ? 'none' : linked === t.members.length ? 'A' : linked ? 'C' : 'D'
  const save = async (e) => {
    e.preventDefault()
    if (await onPatch(t, edit)) setEdit(null)
  }
  return (
    <article className={`pcard tcard g-${tone}`}>
      <div className="prail">
        <div className="pscore">{t.members.length}</div>
        <div className="pof">{t.members.length === 1 ? 'student' : 'students'}</div>
        <div className="tgit" title="Students who have connected GitHub">
          <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 .2a8 8 0 0 0-2.530 15.590c.4.070.550-.170.550-.380v-1.340c-2.230.480-2.700-1.070-2.700-1.070-.360-.930-.890-1.170-.890-1.170-.730-.500.050-.490.050-.490.800.060 1.230.830 1.230.830.710 1.220 1.870.870 2.330.660.070-.520.280-.870.500-1.070-1.780-.200-3.640-.890-3.640-3.950 0-.870.310-1.590.820-2.150-.080-.200-.360-1.020.080-2.120 0 0 .670-.210 2.200.820a7.600 7.600 0 0 1 4 0c1.530-1.030 2.200-.820 2.200-.820.440 1.100.160 1.920.080 2.120.510.560.820 1.280.820 2.150 0 3.070-1.870 3.750-3.650 3.950.290.250.540.730.540 1.480v2.190c0 .210.150.460.550.380A8 8 0 0 0 8 .2" /></svg>
          {linked} of {t.members.length}
        </div>
      </div>
      <div className="pbody">
        <div className="ptop">
          <span className="pteam">{t.name}</span>
          {t.project ? <StatusPill status={t.project.status} /> : <span className="pill">No project locked</span>}
        </div>
        <h3 className="ptitle">{t.project_title || <span className="tnone">No project title yet</span>}</h3>
        <div className="ptags">
          {t.branch && <span>{t.branch}</span>}
          {t.section && <span>Section {t.section}</span>}
          {t.batch && <span>Batch {t.batch}</span>}
          {!t.branch && !t.section && !t.batch && <span className="soft">Batch, branch and section not set</span>}
          {t.project?.score != null && <span className="tscore">Score {t.project.score}{t.project.grade ? `, grade ${t.project.grade}` : ''}</span>}
        </div>
        <ul className="tmembers">
          {t.members.map((m) => (
            <li key={m.id} className={m.match ? 'hit' : ''}>
              <span className={`tface ${m.is_leader ? 'lead' : ''}`}>{m.name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join('').toUpperCase()}</span>
              <span className="twho"><b>{m.name}</b><span>{m.login_id}{m.github_login ? `, GitHub ${m.github_login}` : ', GitHub not connected'}</span></span>
              {m.is_leader ? <span className="pill lead">Team leader</span> : <button className="small" onClick={() => onPatch(t, { leader_id: m.id })}>Make leader</button>}
            </li>
          ))}
          {t.members.length === 0 && <li className="tnone">No students in this team.</li>}
        </ul>
        {edit && (
          <form className="tedit" onSubmit={save}>
            <label>Project title<input value={edit.project_title} onChange={(e) => setEdit({ ...edit, project_title: e.target.value })} /></label>
            <div className="tedit3">
              <label>Batch<input value={edit.batch} onChange={(e) => setEdit({ ...edit, batch: e.target.value })} placeholder="2023" /></label>
              <label>Branch<input value={edit.branch} onChange={(e) => setEdit({ ...edit, branch: e.target.value })} placeholder="CSE" /></label>
              <label>Section<input value={edit.section} onChange={(e) => setEdit({ ...edit, section: e.target.value })} placeholder="A" /></label>
            </div>
            <div className="row"><button className="primary small">Save team</button><button type="button" className="small" onClick={() => setEdit(null)}>Cancel</button></div>
          </form>
        )}
        <div className="pfoot">
          <div className="plead">{t.project ? <code>{t.project.repo}</code> : 'The leader has not locked a project'}</div>
          {t.project && <button className="small" onClick={() => onOpen(t.project.id)}>Open project</button>}
          <button className="small" onClick={() => onActivity(t)}>Editor activity</button>
          {!edit && <button className="small" onClick={() => setEdit({ project_title: t.project_title || '', batch: t.batch || '', branch: t.branch || '', section: t.section || '' })}>Edit team</button>}
        </div>
      </div>
    </article>
  )
}

function Teams({ onOpen }) {
  const [text, setText] = useState('')
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [adding, setAdding] = useState(false)
  const [f, setF] = useState({ q: '', branch: '', batch: '', section: '', page: 1, size: 24 })
  const [q, setQ] = useState('')
  const [data, setData] = useState(null)
  const top = useRef(null)
  const [activity, setActivity] = useState(null)
  const showActivity = async (team) => {
    setActivity({ team, data: null })
    try {
      setActivity({ team, data: await api(`/admin/teams/${team.id}/workspace`) })
    } catch (e) {
      setError(e.message)
      setActivity(null)
    }
  }
  useEffect(() => { const id = setTimeout(() => setF((x) => (x.q === q.trim() ? x : { ...x, q: q.trim(), page: 1 })), 300); return () => clearTimeout(id) }, [q])
  const key = JSON.stringify(f)
  const load = async () => {
    try {
      setData(await api(`/admin/teams?${new URLSearchParams(f)}`))
    } catch (e) {
      setError(e.message)
    }
  }
  useEffect(() => { load() }, [key])
  const submit = async () => {
    if (!text.trim()) return setError('Paste the student list first.')
    setError('')
    try {
      setResult(await api('/admin/roster', { method: 'POST', body: { csv_text: text } }))
      setText('')
      load()
    } catch (e) {
      setError(e.message)
    }
  }
  const patch = async (team, body) => {
    setError('')
    try {
      await api(`/admin/teams/${team.id}`, { method: 'PATCH', body })
      await load()
      return true
    } catch (e) {
      setError(e.message)
      return false
    }
  }
  const set = (change) => setF({ ...f, page: 1, ...change })
  const goto = (page) => { setF({ ...f, page }); top.current?.scrollIntoView({ block: 'start' }) }
  const filtered = f.q || f.branch || f.batch || f.section
  const clear = () => { setQ(''); setF({ ...f, q: '', branch: '', batch: '', section: '', page: 1 }) }
  const from = data ? (data.page - 1) * data.size + 1 : 0
  const n = (v) => v.toLocaleString('en-IN')

  return (
    <>
      <div className="page-head" ref={top}>
        <div><h1>Batches and teams</h1><p>{data ? `${n(data.students)} students in ${n(data.teams)} teams, ${n(data.connected)} have connected GitHub. ` : ''}Each team has one leader, who selects and locks the project.</p></div>
        <button className="primary" onClick={() => setAdding(!adding)}>{adding ? 'Close' : 'Add students'}</button>
      </div>
      {adding && (
        <div className="card grid">
          <h2>Add or update students</h2>
          <p className="muted">Paste one line per student under this heading line. Only roll number, name and team are required. Write <code>yes</code> under leader for the team leader; if nobody is marked, the first student of a team becomes leader. Leave the password empty to have one made.</p>
          <textarea className="mono" rows="7" value={text} onChange={(e) => setText(e.target.value)}
            placeholder={`${ROSTER_HEAD}\n2300030001,Asha R,Team 01,A,CSE,2023,Crop disease detector,yes,\n2300030002,Vikram S,Team 01,A,CSE,2023,Crop disease detector,,`} />
          <div className="row"><button className="primary" onClick={submit}>Add students</button><button onClick={() => setText(`${ROSTER_HEAD}\n`)}>Insert the heading line</button></div>
          {result && (
            <div className="notice">
              {result.created} added, {result.updated} updated.
              {result.generated_passwords.length > 0 && (
                <div className="mono" style={{ marginTop: 6 }}>
                  Passwords made for new students (shown once, copy them now):
                  {result.generated_passwords.map((p) => <div key={p.roll_no}>{p.roll_no}  {p.password}</div>)}
                </div>
              )}
            </div>
          )}
        </div>
      )}
      <div className="pbar">
        <div className="psearch">
          <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="6.5" /><path d="M16 16l4.500 4.500" /></svg>
          <input type="search" placeholder="Search by student number, student name, batch, team or project" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search teams" />
          {q && <button className="pclear" onClick={() => setQ('')} aria-label="Clear search">×</button>}
        </div>
        <select value={f.batch} onChange={(e) => set({ batch: e.target.value })} aria-label="Batch"><option value="">All batches</option>{(data?.batches || []).map((b) => <option key={b} value={b}>Batch {b}</option>)}</select>
        <select value={f.section} onChange={(e) => set({ section: e.target.value })} aria-label="Section"><option value="">All sections</option>{(data?.sections || []).map((b) => <option key={b} value={b}>Section {b}</option>)}</select>
      </div>
      <div className="btabs" role="tablist" aria-label="Branch">
        <button role="tab" aria-selected={!f.branch} className={!f.branch ? 'on' : ''} onClick={() => set({ branch: '' })}>All branches <b>{data ? n(data.all_branches) : ''}</b></button>
        {(data?.branches || []).filter((b) => b.name).map((b) => (
          <button key={b.name} role="tab" aria-selected={f.branch === b.name} className={f.branch === b.name ? 'on' : ''} onClick={() => set({ branch: b.name })}>{b.name} <b>{n(b.count)}</b></button>
        ))}
      </div>
      <ErrorNote error={error} />
      {!data ? <div className="pgrid">{[0, 1, 2, 3, 4, 5].map((k) => <div key={k} className="pcard skeleton" />)}</div>
        : data.total === 0 ? (
          <div className="card empty">
            {filtered ? <><b>No team matches</b>Try a different student number, name or batch.<div style={{ marginTop: 12 }}><button onClick={clear}>Clear search and filters</button></div></>
              : <><b>No students yet</b>Use Add students to paste your class list.</>}
          </div>
        ) : (
          <>
            {activity && (
              <div className="grid" style={{ gap: 8 }}>
                <div className="row between"><b>{activity.team.name}</b><button className="small" onClick={() => setActivity(null)}>Close</button></div>
                {!activity.data ? <p className="muted">Loading…</p> : activity.data.used ? <BuildActivity data={activity.data} />
                  : <div className="card"><p className="muted">{activity.team.name} has not used the portal editor yet.</p></div>}
              </div>
            )}
            <div className="pgrid">{data.rows.map((t) => <TeamCard key={t.id} t={t} onOpen={onOpen} onPatch={patch} onActivity={showActivity} />)}</div>
            <div className="pfooter">
              <span className="hint">Showing {n(from)} to {n(from + data.rows.length - 1)} of {n(data.total)}{filtered ? ' matching' : ''} teams</span>
              <Pager page={data.page} pages={data.pages} onPage={goto} />
              <label className="psize">Cards per page
                <select value={f.size} onChange={(e) => set({ size: Number(e.target.value) })}>{[12, 24, 48, 96].map((v) => <option key={v} value={v}>{v}</option>)}</select>
              </label>
            </div>
          </>
        )}
    </>
  )
}

const TOOL_STATE = { installed: ['Installed', 'good'], needs_key: ['Needs Gemini key', 'warn'], planned: ['Not installed yet', ''], missing: ['Missing', 'bad'] }

function Tools() {
  const [rows, setRows] = useState(null)
  useEffect(() => { api('/admin/tools').then(setRows) }, [])
  if (!rows) return null
  return (
    <>
      <div className="page-head"><div><h1>Checking tools</h1><p>What each tool does, and whether it is really installed on this server.</p></div></div>
      <div className="card flat">
        <div className="table-wrap">
          <table>
            <thead><tr><th>Used for</th><th>Tool</th><th>What it checks</th><th>Version</th><th>Status</th></tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.name}>
                  <td>{r.purpose}</td><td style={{ fontWeight: 600 }}>{r.name}</td><td>{r.does}</td>
                  <td className="mono">{r.version || '—'}</td>
                  <td><span className={`pill ${TOOL_STATE[r.state][1]}`}>{TOOL_STATE[r.state][0]}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
      <RunServers />
    </>
  )
}

function RunServers() {
  const [data, setData] = useState(null)
  const [key, setKey] = useState('')
  const [error, setError] = useState('')
  useEffect(() => {
    let live = true
    const load = () => api('/admin/run-servers').then((d) => live && setData(d)).catch((e) => live && setError(e.message))
    load()
    const timer = setInterval(load, 5000)
    return () => { live = false; clearInterval(timer) }
  }, [])
  if (!data) return <ErrorNote error={error} />
  const online = data.servers.filter((s) => s.online)
  const slots = online.reduce((n, s) => n + s.slots, 0)
  const showKey = async () => {
    try { setKey((await api('/admin/run-servers/key', { method: 'POST' })).key) } catch (e) { setError(e.message) }
  }
  const hour = data.last_hour
  return (
    <div className="card grid" style={{ marginTop: 18 }}>
      <div className="row between">
        <h2>Sandbox servers</h2>
        <span className={`pill ${online.length ? 'good' : 'warn'}`}>{online.length} online, {slots} runs at once</span>
      </div>
      <p className="muted">
        Students' runs and the live checks after each save wait in one queue, and every server below takes the next job it can do. Runs go first.
        Now: {data.running} running, {data.queued} waiting.
        {hour.runs ? ` Last hour: ${hour.runs} runs, ${hour.worked} worked, a typical wait of ${hour.median_wait_s} s (longest ${hour.slowest_wait_s} s).` : ' No runs in the last hour.'}
        {hour.checks ? ` Live checks after saves: ${hour.checks} in the last hour, ${hour.check_seconds} s each on average.` : ''}
      </p>
      <div className="table-wrap">
        <table>
          <thead><tr><th>Server</th><th>Status</th><th>Sandboxes</th><th>Busy</th><th>CPUs</th><th>Runs done</th><th>Last heard</th></tr></thead>
          <tbody>
            {data.servers.length === 0 && <tr><td colSpan={7} className="muted">No server has taken a run yet.</td></tr>}
            {data.servers.map((s) => (
              <tr key={s.name}>
                <td style={{ fontWeight: 600 }}>{s.name}{s.name === data.here.name ? ' (this portal server)' : ''}</td>
                <td><span className={`pill ${s.online ? 'good' : 'bad'}`}>{s.online ? 'Online' : 'Not answering'}</span></td>
                <td>{s.sandboxes.join(', ') || 'none'}</td>
                <td>{s.busy} of {s.slots}</td><td>{s.cpus || '—'}</td><td>{s.done}</td><td>{fmtDate(s.last_seen)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <details>
        <summary>Add another sandbox server</summary>
        <ol className="muted" style={{ lineHeight: 1.7 }}>
          <li>On the new machine, install Docker and copy this portal's backend folder. Build the sandbox images there as on this server.</li>
          <li>Start it with the portal's address and the worker key. It only needs to reach the portal over HTTPS.</li>
        </ol>
        <pre className="mono" style={{ whiteSpace: 'pre-wrap' }}>python -m app.run_worker --portal {window.location.origin} --key {key ? key : '<worker key>'} --name lab-server-2</pre>
        {!key && <button onClick={showKey}>Show the worker key</button>}
        {key && <p className="muted">Keep this key secret: anyone with it can take students' runs. Set WORKER_KEY on the portal to change it.</p>}
        {data.here.runs_here ? null : <p className="muted">This portal server does not run sandboxes itself (RUN_SANDBOX_HERE=0).</p>}
      </details>
      <ErrorNote error={error} />
    </div>
  )
}

function GeminiKey() {
  const [status, setStatus] = useState(null)
  const [key, setKey] = useState('')
  const [note, setNote] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => { api('/admin/ai').then(setStatus) }, [])
  if (!status) return null
  const run = async (fn) => {
    setBusy(true); setError(''); setNote('')
    try { await fn() } catch (e) { setError(e.message) } finally { setBusy(false) }
  }
  const save = () => {
    if (!key.trim()) return setError('Paste the key first.')
    return run(async () => { setStatus(await api('/admin/ai', { method: 'PUT', body: { api_key: key } })); setKey(''); setNote('Key saved. New reviews will use the AI agents.') })
  }
  const remove = () => run(async () => { setStatus(await api('/admin/ai', { method: 'PUT', body: { api_key: '' } })); setNote('Key removed.') })
  const test = () => run(async () => { const r = await api('/admin/ai/test', { method: 'POST' }); r.ok ? setNote(r.message) : setError(r.message) })
  return (
    <div className="card grid">
      <div className="row between">
        <h2>Gemini API key</h2>
        <span className={`pill ${status.enabled ? 'good' : 'warn'}`}>{status.enabled ? `Key set (${status.key_hint})` : 'No key set'}</span>
      </div>
      <p className="muted">Model: {status.model}. With a key, the four review agents, the second AI-content estimate and AI-written interview questions are switched on. The key is stored on this server only and is never shown again.</p>
      <label>{status.enabled ? 'Replace the key' : 'Paste your Gemini API key'}
        <input type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} placeholder="Starts with AIza…" />
      </label>
      <ErrorNote error={error} />
      {note && <div className="notice">{note}</div>}
      <div className="row">
        <button className="primary" disabled={busy} onClick={save}>Save key</button>
        {status.enabled && <button disabled={busy} onClick={test}>{busy ? 'Testing…' : 'Test the key'}</button>}
        {status.enabled && <button className="danger" disabled={busy} onClick={remove}>Remove key</button>}
      </div>
    </div>
  )
}

function Settings() {
  const [s, setS] = useState(null)
  const [error, setError] = useState('')
  const [saved, setSaved] = useState(false)
  useEffect(() => { api('/admin/settings').then(setS) }, [])
  if (!s) return null
  const band = (group, key) => (e) => { setSaved(false); setS({ ...s, [group]: { ...s[group], [key]: Number(e.target.value) } }) }
  const save = async () => {
    setError('')
    try {
      setS(await api('/admin/settings', { method: 'PUT', body: s }))
      setSaved(true)
    } catch (e) {
      setError(e.message)
    }
  }
  return (
    <div className="card grid">
      <h2>Grades and limits</h2>
      <p className="muted">Lowest project score, out of 100, for each grade. Anything below C is a D.</p>
      <div className="field-row">
        {['A', 'B', 'C'].map((g) => <label key={g}>Grade {g} from<input type="number" min="1" max="100" value={s.grade_bands[g]} onChange={band('grade_bands', g)} /></label>)}
      </div>
      <p className="muted">Interview score, out of 100, that decides the ownership verdict.</p>
      <div className="field-row">
        <label>"Likely own work" from<input type="number" value={s.interview_bands.own_work} onChange={band('interview_bands', 'own_work')} /></label>
        <label>"Needs faculty viva" from<input type="number" value={s.interview_bands.needs_viva} onChange={band('interview_bands', 'needs_viva')} /></label>
      </div>
      <label className="row" style={{ display: 'flex' }}>
        <input type="checkbox" style={{ width: 'auto' }} checked={s.ai_content_affects_marks}
          onChange={(e) => { setSaved(false); setS({ ...s, ai_content_affects_marks: e.target.checked }) }} />
        Let a high AI-generated estimate (60% or more) lower the originality marks
      </label>
      <p className="hint">The AI-generated figure is an estimate and can be wrong, so this is off unless you turn it on.</p>
      <p className="muted">Gemini prices used to show the cost of each project.</p>
      <div className="field-row">
        <label>Input, US$ per million tokens<input type="number" step="0.01" min="0" value={s.ai_prices.input_usd_per_million} onChange={band('ai_prices', 'input_usd_per_million')} /></label>
        <label>Output, US$ per million tokens<input type="number" step="0.01" min="0" value={s.ai_prices.output_usd_per_million} onChange={band('ai_prices', 'output_usd_per_million')} /></label>
        <label>Rupees per US$<input type="number" step="0.1" min="1" value={s.ai_prices.usd_to_inr} onChange={band('ai_prices', 'usd_to_inr')} /></label>
      </div>
      <p className="muted">Live review of team workspaces (portal editor and VS Code). The tool checks run after every change and cost nothing. The AI review costs roughly ₹0.1–0.6 each, depending on how much changed.</p>
      <div className="field-row">
        <label>AI review every (minutes, 0 = only when a student asks)<input type="number" min="0" max="1440" value={s.live_review.ai_every_minutes} onChange={band('live_review', 'ai_every_minutes')} /></label>
        <label>AI reviews per team per day<input type="number" min="0" max="500" value={s.live_review.ai_daily_per_team} onChange={band('live_review', 'ai_daily_per_team')} /></label>
      </div>
      <ErrorNote error={error} />
      <div className="row"><button className="primary" onClick={save}>Save settings</button>{saved && <span className="hint">Saved</span>}</div>
    </div>
  )
}

function Dashboard({ win, overview, stats, reload, onOpen, pickWindow }) {
  const [by, setBy] = useState('by_section')
  const [editing, setEditing] = useState(false)
  const [creating, setCreating] = useState(false)
  const [error, setError] = useState('')
  const now = new Date(overview.server_time)
  const state = !win ? '' : now < new Date(win.opens_at) ? 'Not open yet' : now <= new Date(win.closes_at) ? 'Open for selection' : 'Selection closed'
  const post = async (path, body) => {
    setError('')
    try {
      await api(path, { method: 'POST', body })
      await reload()
    } catch (e) {
      setError(e.message)
    }
  }
  const header = (
    <div className="page-head">
      <div>
        <h1>{win ? win.title : 'No assessment yet'}</h1>
        {win && <p>{state}. Selection from {fmtDate(win.opens_at)} to {fmtDate(win.closes_at)}. Interview {win.interview_minutes} minutes, {win.interviews_open ? 'open to students' : 'closed'}.</p>}
      </div>
      <div className="row">
        {overview.windows.length > 1 && (
          <select style={{ width: 'auto' }} value={win ? win.id : ''} onChange={(e) => pickWindow(Number(e.target.value))} aria-label="Assessment">
            {overview.windows.map((w) => <option key={w.id} value={w.id}>{w.title}</option>)}
          </select>
        )}
        <button onClick={() => { setCreating(!creating); setEditing(false) }}>{creating ? 'Cancel' : 'New assessment'}</button>
      </div>
    </div>
  )
  if (creating || !win) {
    return (
      <>
        {header}
        <div className="card grid">
          <h2>New assessment</h2>
          <p className="muted">Team leaders can select and lock their project only between the two times you set here.</p>
          <WindowForm onSaved={(w) => { setCreating(false); pickWindow(w.id); reload() }} onCancel={win ? () => setCreating(false) : undefined} />
        </div>
      </>
    )
  }
  const locked = Object.values(win.counts).reduce((a, b) => a + b, 0)
  const groups = stats ? stats[by] : []
  const steps = [['Teams', overview.teams], ['Projects locked', locked], ['Reviewed', stats ? stats.reviewed : 0], ['Marks approved', win.counts.approved]]
  return (
    <>
      {header}
      <div className="funnel">
        {steps.map(([label, value], i) => (
          <div key={label} className={`f ${value > 0 ? 'on' : ''} ${i === 3 ? 'last' : ''}`}>
            <div className="value"><CountUp value={value} /></div><div className="label">{label}</div>
          </div>
        ))}
      </div>
      <div className="card">
        <div className="row between">
          <div className="row">
            <button className="primary" disabled={!win.counts.locked} onClick={() => post(`/admin/windows/${win.id}/start-processing`)}>
              Start processing {win.counts.locked ? `(${win.counts.locked} waiting)` : ''}
            </button>
            <button onClick={() => post(`/admin/windows/${win.id}/interviews`, { open: !win.interviews_open })}>{win.interviews_open ? 'Close interviews' : 'Open interviews'}</button>
            <button onClick={() => setEditing(!editing)}>{editing ? 'Cancel' : 'Change times'}</button>
            <button disabled={!stats || stats.reviewed < 2} title="Compares every reviewed project with every other one"
              onClick={() => post(`/admin/windows/${win.id}/recheck-plagiarism`)}>Recheck plagiarism</button>
          </div>
          <span className="hint">
            {win.counts.processing + win.counts.queued > 0 ? `${win.counts.processing + win.counts.queued} being reviewed now. ` : ''}
            AI cost so far {stats?.cost_total ? rupees(stats.cost_total.inr) : '—'}{win.auto_process ? '. Processing starts automatically at close.' : ''}
          </span>
        </div>
        <ErrorNote error={error} />
        {editing && <div style={{ marginTop: 14 }}><WindowForm initial={win} onSaved={() => { setEditing(false); reload() }} onCancel={() => setEditing(false)} /></div>}
      </div>

      {stats && stats.reviewed === 0 && (
        <div className="card empty"><b>No reviewed projects yet</b>Graphs appear here as soon as the first project finishes its review. {locked === 0 ? 'No team leader has locked a project so far.' : 'Press Start processing to begin.'}</div>
      )}
      {stats && stats.reviewed > 0 && (
        <>
          <div className="grid split">
            <div className="card">
              <div className="card-head">
                <h2>Average score</h2>
                <div className="seg">{[['by_section', 'By section'], ['by_branch', 'By branch'], ['by_batch', 'By batch']].map(([key, label]) => <button key={key} className={by === key ? 'on' : ''} onClick={() => setBy(key)}>{label}</button>)}</div>
              </div>
              <HBars key={by} tone={scoreTone} rows={groups.map((g) => ({ label: g.label, value: g.avg_score, grades: g.grades, hint: `${g.reviewed} of ${g.teams} teams reviewed` }))} />
              <p className="hint" style={{ marginTop: 12 }}>The thin strip under each bar is the split of grades: <span className="pill good">A</span> <span className="pill ai">B</span> <span className="pill warn">C</span> <span className="pill bad">D</span></p>
            </div>
            <div className="card">
              <div className="card-head"><h2>Grades</h2><p>Class average <b>{stats.avg_score}</b></p></div>
              <Donut parts={[['A', '#2a9a68'], ['B', '#2f86a8'], ['C', '#e0a21b'], ['D', '#cf4a40']].map(([g, color]) => ({ label: `Grade ${g}`, value: stats.grades[g], color }))} />
            </div>
          </div>
          <div className="grid cols-2">
            <div className="card"><div className="card-head"><h2>Spread of scores</h2><p>Number of projects in each range of marks.</p></div><Histogram bins={stats.histogram} /></div>
            <div className="card">
              <div className="card-head"><h2>Where the class is strong and weak</h2><p>Average share of marks earned on each criterion.</p></div>
              <HBars suffix="%" tone={scoreTone} rows={stats.criteria.map((c) => ({ label: c.title, value: c.pct }))} />
            </div>
          </div>
          <div className="card flat">
            <div className="table-wrap">
              <table>
                <thead><tr><th>{by === 'by_section' ? 'Section' : by === 'by_branch' ? 'Branch' : 'Batch'}</th><th className="num">Teams</th><th className="num">Locked</th><th className="num">Reviewed</th><th className="num">Average score</th><th className="num">Average plagiarism</th><th className="num">Average AI content</th><th className="num">Average interview</th><th>Grades A / B / C / D</th></tr></thead>
                <tbody>
                  {groups.map((g) => (
                    <tr key={g.label}><td style={{ fontWeight: 600 }}>{g.label}</td><td className="num">{g.teams}</td><td className="num">{g.locked}</td><td className="num">{g.reviewed}</td>
                      <td className="num"><b>{g.avg_score ?? '—'}</b></td><td className="num">{pct(g.avg_plagiarism)}</td><td className="num">{pct(g.avg_ai)}</td><td className="num">{g.avg_interview ?? '—'}</td>
                      <td>{g.grades.A} / {g.grades.B} / {g.grades.C} / {g.grades.D}</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
          <div className="grid cols-3">
            <div className="card">
              <h2>Needs a closer look</h2>
              <div className="tiles" style={{ gridTemplateColumns: '1fr' }}>
                <div className={`tile ${stats.flags.plagiarism_25_plus ? 'bad' : 'good'}`}><div className="label">Projects with 25% or more plagiarism</div><div className="value">{stats.flags.plagiarism_25_plus}</div></div>
                <div className={`tile ${stats.flags.ai_60_plus ? 'warn' : 'good'}`}><div className="label">Projects estimated 60% or more AI-generated</div><div className="value">{stats.flags.ai_60_plus}</div></div>
                <div className={`tile ${stats.flags.failed ? 'bad' : 'good'}`}><div className="label">Reviews that failed</div><div className="value">{stats.flags.failed}</div></div>
              </div>
            </div>
            <div className="card">
              <h2>Highest scores</h2>
              {stats.top.map((p) => (
                <button key={p.id} className="repo" style={{ marginBottom: 6 }} onClick={() => onOpen(p.id)}>
                  <span><b>{p.team}</b><br /><span className="hint">{p.title || 'No project title'}</span></span><span className="row"><b>{p.score}</b><Grade small value={p.grade} /></span>
                </button>
              ))}
            </div>
            <div className="card">
              <h2>Interview verdicts</h2>
              {Object.keys(stats.verdicts).length === 0 ? <p className="muted">No interview has been submitted yet.</p> : (
                <HBars max={Math.max(...Object.values(stats.verdicts), 1)} rows={Object.entries(stats.verdicts).map(([label, value]) => ({ label, value }))} />
              )}
              {stats.bottom.length > 0 && <><h3 style={{ margin: '16px 0 8px' }}>Lowest scores</h3>
                {stats.bottom.map((p) => <button key={p.id} className="repo" style={{ marginBottom: 6 }} onClick={() => onOpen(p.id)}><span><b>{p.team}</b></span><span className="row"><b>{p.score}</b><Grade small value={p.grade} /></span></button>)}</>}
            </div>
          </div>
        </>
      )}
    </>
  )
}

const STATUSES = [['locked', 'Locked'], ['queued', 'In queue'], ['processing', 'Processing'], ['reviewed', 'Ready for approval'], ['approved', 'Approved'], ['failed', 'Failed']]
const SORTS = [['recent', 'Newest first'], ['team', 'Team name'], ['score_high', 'Highest score'], ['score_low', 'Lowest score'], ['plagiarism', 'Most plagiarism'], ['ai', 'Most AI content']]
function Pager({ page, pages, onPage }) {
  const list = []
  for (let n = 1; n <= pages; n++) if (n === 1 || n === pages || Math.abs(n - page) <= 1) list.push(n)
  return (
    <nav className="pager" aria-label="Pages">
      <button disabled={page <= 1} onClick={() => onPage(page - 1)}>Previous</button>
      {list.map((n, k) => (
        <span key={n} style={{ display: 'contents' }}>
          {k > 0 && n - list[k - 1] > 1 && <span className="gap">…</span>}
          <button className={n === page ? 'on' : ''} aria-current={n === page ? 'page' : undefined} onClick={() => onPage(n)}>{n}</button>
        </span>
      ))}
      <button disabled={page >= pages} onClick={() => onPage(page + 1)}>Next</button>
    </nav>
  )
}

function Projects({ win, onOpen }) {
  const [f, setF] = useState({ q: '', branch: '', batch: '', section: '', status: '', sort: 'recent', page: 1, size: 24 })
  const [q, setQ] = useState('')
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const top = useRef(null)
  useEffect(() => { const id = setTimeout(() => setF((x) => (x.q === q.trim() ? x : { ...x, q: q.trim(), page: 1 })), 300); return () => clearTimeout(id) }, [q])
  const key = JSON.stringify(f)
  const load = async () => {
    if (!win) return
    const params = new URLSearchParams({ window_id: win.id, ...f })
    try {
      const next = await api(`/admin/projects?${params}`)
      setData(next)
      setError('')
    } catch (e) {
      setError(e.message)
    }
  }
  usePoll(load, 6000, [win?.id, key])
  if (!win) return <div className="card empty"><b>No assessment yet</b>Create one on the Dashboard first.</div>
  const set = (patch) => setF({ ...f, page: 1, ...patch })
  const goto = (page) => { setF({ ...f, page }); top.current?.scrollIntoView({ block: 'start' }) }
  const filtered = f.q || f.branch || f.batch || f.section || f.status
  const clear = () => { setQ(''); setF({ ...f, q: '', branch: '', batch: '', section: '', status: '', page: 1 }) }
  const from = data ? (data.page - 1) * data.size + 1 : 0
  return (
    <>
      <div className="page-head" ref={top}><div><h1>Projects</h1><p>{win.title}. {data ? `${data.locked.toLocaleString('en-IN')} locked projects.` : 'Loading.'}</p></div></div>
      <div className="pbar">
        <div className="psearch">
          <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="6.5" /><path d="M16 16l4.500 4.500" /></svg>
          <input type="search" placeholder="Search by student number, student name, batch, team, project or repository" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search projects" />
          {q && <button className="pclear" onClick={() => setQ('')} aria-label="Clear search">×</button>}
        </div>
        <select value={f.batch} onChange={(e) => set({ batch: e.target.value })} aria-label="Batch"><option value="">All batches</option>{(data?.batches || []).map((b) => <option key={b} value={b}>Batch {b}</option>)}</select>
        <select value={f.section} onChange={(e) => set({ section: e.target.value })} aria-label="Section"><option value="">All sections</option>{(data?.sections || []).map((b) => <option key={b} value={b}>Section {b}</option>)}</select>
        <select value={f.status} onChange={(e) => set({ status: e.target.value })} aria-label="Status"><option value="">Any status</option>{STATUSES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
        <select value={f.sort} onChange={(e) => set({ sort: e.target.value })} aria-label="Sort by">{SORTS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
      </div>
      <div className="btabs" role="tablist" aria-label="Branch">
        <button role="tab" aria-selected={!f.branch} className={!f.branch ? 'on' : ''} onClick={() => set({ branch: '' })}>All branches <b>{data ? data.all_branches.toLocaleString('en-IN') : ''}</b></button>
        {(data?.branches || []).map((b) => (
          <button key={b.name} role="tab" aria-selected={f.branch === b.name} className={f.branch === b.name ? 'on' : ''} onClick={() => set({ branch: b.name })}>{b.name || 'No branch'} <b>{b.count.toLocaleString('en-IN')}</b></button>
        ))}
      </div>
      <ErrorNote text={error} />
      {!data ? <div className="pgrid">{[0, 1, 2, 3, 4, 5].map((k) => <div key={k} className="pcard skeleton" />)}</div>
        : data.total === 0 ? (
          <div className="card empty">
            {filtered ? <><b>No project matches</b>Try a different student number, name or batch.<div style={{ marginTop: 12 }}><button onClick={clear}>Clear search and filters</button></div></>
              : <><b>No project is locked yet</b>Team leaders lock their project while the assessment is open.</>}
          </div>
        ) : (
          <>
            <div className="pgrid">{data.rows.map((r) => <ProjectCard key={r.id} r={r} onOpen={onOpen} />)}</div>
            <div className="pfooter">
              <span className="hint">Showing {from.toLocaleString('en-IN')} to {(from + data.rows.length - 1).toLocaleString('en-IN')} of {data.total.toLocaleString('en-IN')}{filtered ? ' matching' : ''}</span>
              <Pager page={data.page} pages={data.pages} onPage={goto} />
              <label className="psize">Cards per page
                <select value={f.size} onChange={(e) => set({ size: Number(e.target.value) })}>{[12, 24, 48, 96].map((n) => <option key={n} value={n}>{n}</option>)}</select>
              </label>
            </div>
          </>
        )}
    </>
  )
}

const ICON = {
  dashboard: <svg viewBox="0 0 24 24"><path d="M4 13h6V4H4zM14 20h6v-9h-6zM4 20h6v-3H4zM14 7h6V4h-6z" /></svg>,
  projects: <svg viewBox="0 0 24 24"><path d="M4 6h16M4 12h16M4 18h10" /></svg>,
  teams: <svg viewBox="0 0 24 24"><circle cx="9" cy="8" r="3.2" /><path d="M3 19c0-3 2.7-5 6-5s6 2 6 5M16 5.5a3 3 0 0 1 0 5.6M18 14.5c1.8.6 3 2.200 3 4.500" /></svg>,
  tools: <svg viewBox="0 0 24 24"><path d="M14 6a4 4 0 0 0 5 5l-8.500 8.500a2.100 2.100 0 0 1-3-3L16 8M14 6l2-2 4 4-2 2" /></svg>,
  settings: <svg viewBox="0 0 24 24"><path d="M4 7h10M18 7h2M4 17h4M12 17h8" /><circle cx="16" cy="7" r="2" /><circle cx="10" cy="17" r="2" /></svg>,
}

export default function Admin({ user, onSignOut }) {
  const [tab, setTab] = useState('dashboard')
  const [overview, setOverview] = useState(null)
  const [windowId, setWindowId] = useState(null)
  const [stats, setStats] = useState(null)
  const [openId, setOpenId] = useState(null)

  const load = async () => {
    const next = await api('/admin/overview')
    setOverview(next)
    const id = windowId || next.windows[0]?.id || null
    if (id !== windowId) setWindowId(id)
    if (id) {
      setStats(await api(`/admin/analytics?window_id=${id}`))
    }
  }
  usePoll(load, 5000, [windowId])
  if (!overview) return null
  const win = overview.windows.find((w) => w.id === windowId)
  const go = (key) => { setTab(key); setOpenId(null) }
  const pickWindow = (id) => { setWindowId(id); setStats(null) }

  return (
    <div className="shell">
      <aside className="side">
        <Brand stacked />
        <nav aria-label="Admin sections">
          {[['dashboard', 'Dashboard'], ['projects', 'Projects'], ['teams', 'Batches and teams'], ['tools', 'Checking tools'], ['settings', 'Settings']].map(([key, label]) => (
            <button key={key} className={tab === key ? 'on' : ''} aria-current={tab === key ? 'page' : undefined} onClick={() => go(key)}>{ICON[key]}{label}</button>
          ))}
        </nav>
        <div className="foot">
          <div className="state"><span className={`led ${overview.ai.enabled ? 'on' : 'off'}`} />{overview.ai.enabled ? `AI on, ${overview.ai.model}` : 'AI off, no Gemini key'}</div>
          <div className="state"><span className="led on" />{overview.students} students, {overview.teams} teams</div>
          <div><b>{user.name}</b>{user.login_id}</div>
          <button onClick={onSignOut}>Sign out</button>
        </div>
      </aside>
      <div className="work">
        {openId ? <Submission id={openId} onBack={() => setOpenId(null)} /> : (
          <main className="page">
            {tab === 'dashboard' && <Dashboard win={win} overview={overview} stats={stats} reload={load} onOpen={setOpenId} pickWindow={pickWindow} />}
            {tab === 'projects' && <Projects win={win} onOpen={setOpenId} />}
            {tab === 'teams' && <Teams onOpen={setOpenId} />}
            {tab === 'tools' && <Tools />}
            {tab === 'settings' && <><div className="page-head"><div><h1>Settings</h1><p>The Gemini key, grade limits and prices.</p></div></div><div className="grid cols-2"><GeminiKey /><Settings /></div></>}
          </main>
        )}
      </div>
    </div>
  )
}
