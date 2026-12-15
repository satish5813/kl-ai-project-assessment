import { useEffect, useState } from 'react'
import { Grade, HBars, Icon, Meter, MiniFlow, Radar, Ring, Tabs } from './ui.jsx'

const n = (v) => (v === null || v === undefined ? '—' : Number(v).toLocaleString('en-IN'))
const SECURITY_TOOLS = ['Bandit', 'Semgrep', 'Secrets scan']
const SHORT = { requirements: 'Requirements', design: 'Design', implementation: 'Code', testing: 'Testing', documentation: 'Docs', originality: 'Originality', teamwork: 'Teamwork' }

/** Six tiles that say in one look how each check went. A tile opens its part of the report. */
function Glance({ report, quality, security, onOpen }) {
  const { review, tests, plagiarism, ai, run } = report
  const box = tests ? tests.sandbox : null
  const high = (list) => list.filter((f) => f.severity === 'high').length
  const tone = (bad, warn) => (bad ? 'bad' : warn ? 'warn' : 'good')
  const tiles = [
    { key: 'quality', icon: 'code', title: 'Code review',
      value: review ? n(quality.length) : '—', unit: 'findings',
      note: !review ? 'Not run' : high(quality) ? `${high(quality)} must fix` : quality.length ? 'Nothing serious' : 'Clean',
      tone: !review ? 'off' : tone(high(quality), quality.length > 20) },
    { key: 'security', icon: 'shield', title: 'Security',
      value: review ? n(security.length) : '—', unit: 'warnings',
      note: !review ? 'Not run' : high(security) ? `${high(security)} serious` : security.length ? 'Worth a look' : 'None found',
      tone: !review ? 'off' : tone(high(security), security.length) },
    { key: 'testing', icon: 'flask', title: 'Tests',
      value: box && box.executed ? `${box.pass_pct}%` : n(tests ? tests.test_functions : null), unit: box && box.executed ? 'passed' : 'written',
      note: box && box.executed ? `${box.passed} passed, ${box.failed} failed` : tests && tests.test_functions ? 'Could not be run' : 'No tests yet',
      tone: box && box.executed ? tone(box.failed && box.pass_pct < 50, box.failed) : tone(!(tests && tests.test_functions), true) },
    { key: 'running', icon: 'play', title: 'Running app',
      value: run && run.started ? 'Started' : run && run.attempted ? 'Failed' : '—', unit: '',
      note: run && run.started ? `${run.pages.filter((x) => x.file).length} screenshots` : run && run.note ? 'See why' : 'No web page',
      tone: run && run.started ? 'good' : run && run.attempted ? 'bad' : 'off' },
    { key: 'originality', icon: 'copy', title: 'Plagiarism',
      value: plagiarism && plagiarism.pct !== null && plagiarism.pct !== undefined ? `${plagiarism.pct}%` : '—', unit: 'match',
      note: !plagiarism || plagiarism.pct === null || plagiarism.pct === undefined ? 'Nothing to compare' : plagiarism.pct >= 40 ? 'High: needs a look' : plagiarism.pct >= 25 ? 'Some overlap' : 'Original',
      tone: !plagiarism || plagiarism.pct === null || plagiarism.pct === undefined ? 'off' : tone(plagiarism.pct >= 40, plagiarism.pct >= 25) },
    { key: 'originality', icon: 'robot', title: 'AI-written',
      value: ai ? `${ai.pct}%` : '—', unit: 'estimate',
      note: !ai ? 'Not checked' : ai.pct >= 70 ? 'Mostly AI' : ai.pct >= 40 ? 'Partly AI' : 'Mostly by hand',
      tone: !ai ? 'off' : tone(ai.pct >= 70, ai.pct >= 40) },
  ]
  return (
    <div className="glance" role="list" aria-label="Review at a glance">
      {tiles.map((t) => (
        <button key={t.title} role="listitem" className={`glance-tile ${t.tone}`} onClick={() => onOpen(t.key)}>
          <span className="glance-icon"><Icon name={t.icon} size={20} /></span>
          <span className="glance-title">{t.title}</span>
          <span className="glance-value">{t.value}{t.unit && <small> {t.unit}</small>}</span>
          <span className="glance-note">{t.note}</span>
        </button>
      ))}
    </div>
  )
}

/** Score ring, grade and the headline numbers, on the dark band. */
export function ScoreHero({ title, sub, total, grade, plagiarism, ai, type, label = 'Project score', children }) {
  return (
    <div className="hero" style={{ gridTemplateColumns: '1fr' }}>
      <div>
        <h1>{title}</h1>
        {sub && <p className="sub">{sub}</p>}
      </div>
      <div className="scorebar">
        <Ring value={total} caption={label} />
        <div className="kpis">
          <div className="kpi"><div className="label">Grade</div><div className="value">{grade || '—'}</div></div>
          <div className="kpi"><div className="label">Plagiarism, highest match</div><div className="value">{plagiarism === null || plagiarism === undefined ? 'Not measured' : `${plagiarism}%`}</div></div>
          <div className="kpi"><div className="label">AI-generated, estimate</div><div className="value">{ai === null || ai === undefined ? '—' : `${ai}%`}</div></div>
          {type && <div className="kpi"><div className="label">Project type</div><div className="value small">{type}</div></div>}
          {children}
        </div>
      </div>
    </div>
  )
}

function Quote({ f }) {
  return (
    <div className="finding">
      <span className={`pill ${f.kind === 'strength' ? 'good' : 'warn'}`}>{f.kind}</span>{' '}
      <code>{f.file}:{f.line_start}</code> {f.note}
      {f.quote && <div className="mono muted" style={{ marginTop: 3 }}>{f.quote}</div>}
      {f.agent && <div className="hint">{f.agent}</div>}
    </div>
  )
}

function Findings({ items, empty }) {
  const [sev, setSev] = useState('all')
  const [all, setAll] = useState(false)
  if (!items.length) return <p className="notice good">{empty}</p>
  const shown = items.filter((f) => sev === 'all' || f.severity === sev)
  return (
    <div>
      <div className="seg" style={{ marginBottom: 8 }}>
        {['all', 'high', 'medium', 'low'].map((s) => (
          <button key={s} className={sev === s ? 'on' : ''} onClick={() => setSev(s)}>
            {s === 'all' ? 'All' : s[0].toUpperCase() + s.slice(1)} {s === 'all' ? items.length : items.filter((f) => f.severity === s).length}
          </button>
        ))}
      </div>
      {(all ? shown : shown.slice(0, 15)).map((f, i) => (
        <div className="finding" key={i}>
          <span className={`pill sev ${f.severity === 'high' ? 'bad' : f.severity === 'medium' ? 'warn' : ''}`}>{f.severity}</span>{' '}
          <code>{f.file}:{f.line}</code> {f.message} <span className="hint">({f.tool} {f.rule})</span>
        </div>
      ))}
      {shown.length > 15 && <button className="link" style={{ marginTop: 8 }} onClick={() => setAll(!all)}>{all ? 'Show fewer' : `Show all ${shown.length}`}</button>}
    </div>
  )
}

function Levels({ level, final }) {
  if (level === null || level === undefined) return <span className="hint">not recorded</span>
  return <span className={`lv ${final ? 'final' : ''}`} title={`Level ${level} of 4`}>{[1, 2, 3, 4].map((i) => <i key={i} className={i <= level ? 'on' : ''} />)}</span>
}

function Calculation({ report, rubric, total, grade }) {
  const byKey = Object.fromEntries((report.calc || []).map((c) => [c.key, c]))
  const rows = rubric.map((r) => {
    const c = byKey[r.key] || {}
    const level = c.final_level ?? r.level
    const computed = level === null || level === undefined ? null : (r.max * level) / 4
    return { ...r, tool: c.tool_level, agent: c.agent_level, level, computed, evidence_n: c.checked_evidence ?? (r.evidence || []).length }
  })
  const bands = report.grade_bands || { A: 80, B: 65, C: 50 }
  const parts = [['D', 0, bands.C, '#cf4a40'], ['C', bands.C, bands.B, '#e0a21b'], ['B', bands.B, bands.A, '#2f86a8'], ['A', bands.A, 100, '#2a9a68']]
  return (
    <>
      <div className="card">
        <div className="card-head"><h2>How each mark was calculated</h2><p>Every criterion gets a level from 0 to 4. Marks = full marks × level ÷ 4.</p></div>
        <MiniFlow steps={[
          { label: 'Tools measure', sub: 'Counts and facts from the code', kind: 'tool' },
          { label: 'AI agent proposes', sub: 'A level, with quoted code', kind: 'ai', off: !report.ai_mode },
          { label: 'Lead reviewer checks', sub: 'Drops quotes not found in the code' },
          { label: 'Level 0 to 4', sub: 'At most one level from the tools' },
          { label: 'Marks out of 100', sub: 'Then the grade band', kind: 'out' },
        ]} />
        <div className="table-wrap" style={{ marginTop: 16 }}>
          <table className="calc">
            <thead><tr><th>Criterion</th><th>Tools measured</th><th>AI agent proposed</th><th>Final level</th><th>Calculation</th><th className="num">Marks</th></tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.key || r.title}>
                  <td style={{ fontWeight: 600 }}>{r.title}<div className="hint">{r.evidence_n} checked evidence {r.evidence_n === 1 ? 'item' : 'items'}</div></td>
                  <td><Levels level={r.tool} /></td>
                  <td><Levels level={r.agent} /></td>
                  <td><Levels level={r.level} final /> <span className="hint">{r.level} of 4</span></td>
                  <td className="formula">{r.computed === null ? '—' : `${r.max} × ${r.level} ÷ 4 = ${r.computed}`}</td>
                  <td className="num"><b>{r.marks ?? '—'}</b> / {r.max}
                    {r.computed !== null && r.marks !== null && r.marks !== undefined && Math.abs(r.marks - r.computed) > 0.06 && <div className="hint">changed by the admin</div>}</td>
                </tr>
              ))}
              <tr><td colSpan="5" style={{ fontWeight: 650 }}>Total</td><td className="num"><b>{total ?? '—'}</b> / 100</td></tr>
            </tbody>
          </table>
        </div>
        <p className="hint" style={{ marginTop: 10 }}>
          The level starts from what the tools measured. An AI agent can move it by one level at most, and can raise it only when the code it quoted was found in the project.
          {report.dropped_findings > 0 && ` ${report.dropped_findings} AI findings were thrown out because the quoted code was not in the files.`}
          {!(report.calc || []).length && ' This review ran before the tool and agent levels were recorded; run it again to see them.'}
        </p>
      </div>
      <div className="card">
        <div className="card-head"><h2>From total to grade</h2><Grade value={grade} /></div>
        <div className="bands-wrap">
          {total !== null && total !== undefined && <div className="mark" style={{ left: `${Math.min(98, Math.max(2, total))}%` }}>{total}</div>}
          <div className="bands">
            {parts.map(([g, from, to, color]) => <div key={g} style={{ width: `${to - from}%`, background: color }}>{g}</div>)}
          </div>
        </div>
        <p className="hint">D below {bands.C}, C from {bands.C}, B from {bands.B}, A from {bands.A}. The admin sets these in Settings.</p>
      </div>
      <div className="card">
        <h2>Reason for each level</h2>
        {rows.map((r) => (
          <details key={r.key || r.title} style={{ padding: '9px 0', borderBottom: '1px solid var(--line)' }}>
            <summary>{r.title} <span className="hint" style={{ fontWeight: 400 }}>{r.marks ?? '—'} / {r.max}</span></summary>
            <p>{r.rationale}</p>
            {(r.evidence || []).map((f, i) => <Quote f={f} key={i} />)}
          </details>
        ))}
      </div>
    </>
  )
}

function Improve({ items }) {
  const [area, setArea] = useState('All')
  if (!items || !items.length) return <div className="card empty"><b>Nothing to fix was found</b>The tools and reviewers raised no points for this project.</div>
  const areas = ['All', ...new Set(items.map((i) => i.area))]
  const shown = items.filter((i) => area === 'All' || i.area === area)
  return (
    <div className="card">
      <div className="card-head">
        <h2>What to improve, most important first</h2>
        <div className="seg">{areas.map((a) => <button key={a} className={area === a ? 'on' : ''} onClick={() => setArea(a)}>{a}</button>)}</div>
      </div>
      {shown.map((i, k) => (
        <div className="todo" key={k}>
          <span className={`p ${i.priority}`} title={`${i.priority} priority`} />
          <div>
            <b>{i.title}</b> <span className="pill">{i.area}</span> <span className={`pill ${i.priority === 'high' ? 'bad' : i.priority === 'medium' ? 'warn' : ''}`}>{i.priority}</span>
            <div className="muted">{i.why}</div>
            <div className="how"><b style={{ fontSize: 14 }}>Do this:</b> {i.how}</div>
            {i.where.length > 0 && <div className="where">{i.where.map((w) => <code key={w}>{w}</code>)}</div>}
          </div>
        </div>
      ))}
    </div>
  )
}

const PALETTE = ['#1f4e9c', '#0f6e56', '#c98a12', '#8a3fa0', '#c0392b', '#3b8a3e', '#5b6b8c', '#d1638a']
const colorOf = (i) => PALETTE[i % PALETTE.length]

function Legend({ names }) {
  return (
    <div className="legend">
      {names.map((n, i) => <span key={n}><i style={{ background: n === 'Removed' ? '#c3c9d6' : colorOf(i) }} />{n}</span>)}
    </div>
  )
}

function Monthly({ months }) {
  if (!months || !months.length) return null
  const members = [...new Set(months.flatMap((m) => Object.keys(m.by_member)))].sort((a, b) => (a === 'Others') - (b === 'Others') || a.localeCompare(b))
  const max = Math.max(...months.map((m) => Math.max(m.added, m.deleted)), 1)
  const label = (ym) => new Date(`${ym}-01`).toLocaleDateString('en-IN', { month: 'short', year: 'numeric' })
  return (
    <div className="card">
      <h2>Code change month by month</h2>
      <p className="muted" style={{ marginBottom: 10 }}>Lines of code added (coloured by who added them) and removed (grey) in each month, from Git history.</p>
      <Legend names={[...members, 'Removed']} />
      <div className="months">
        {months.map((m) => (
          <div className="month" key={m.month}>
            <span className="mlabel">{label(m.month)}</span>
            <div>
              <div className="stack" style={{ width: `${m.added ? Math.max(1, (m.added / max) * 100) : 0}%` }}>
                {members.map((name, i) => (m.by_member[name] ? (
                  <i key={name} title={`${name}: ${m.by_member[name]} lines`} style={{ flex: m.by_member[name], background: colorOf(i) }} />
                ) : null))}
              </div>
              <div className="stack removed" style={{ width: `${Math.max(m.deleted ? 1 : 0, (m.deleted / max) * 100)}%` }}><i style={{ flex: 1 }} /></div>
            </div>
            <span className="mnum">+{m.added.toLocaleString('en-IN')} / −{m.deleted.toLocaleString('en-IN')}<span className="hint"> · {m.commits} commits</span></span>
          </div>
        ))}
      </div>
    </div>
  )
}

const MAIN_LAYERS = ['frontend', 'backend', 'ml', 'database', 'external']

function Structure({ structure }) {
  if (!structure) return null
  const { languages, layers, tree } = structure
  const main = layers.filter((l) => MAIN_LAYERS.includes(l.key))
  const support = layers.filter((l) => !MAIN_LAYERS.includes(l.key))
  const maxLines = Math.max(...tree.map((n) => n.lines), 1)
  return (
    <>
      <div className="card">
        <h2>Programming languages and tools used</h2>
        {languages.length > 0 ? (
          <>
            <div className="stack tall">
              {languages.map((l, i) => <i key={l.name} title={`${l.name}: ${l.pct}%`} style={{ flex: Math.max(l.lines, 1), background: colorOf(i) }} />)}
            </div>
            <div className="legend" style={{ marginTop: 8 }}>
              {languages.map((l, i) => <span key={l.name}><i style={{ background: colorOf(i) }} />{l.name} {l.pct}% <span className="hint">({l.lines.toLocaleString('en-IN')} lines, {l.files} files)</span></span>)}
            </div>
          </>
        ) : <p className="muted">No source code files were found.</p>}
        {layers.length > 0 && (
          <div className="table-wrap" style={{ marginTop: 14 }}>
            <table>
              <thead><tr><th>Part of the system</th><th>Software and tools found</th></tr></thead>
              <tbody>
                {layers.map((l) => (
                  <tr key={l.key}><td style={{ fontWeight: 600, whiteSpace: 'nowrap' }}>{l.title}</td>
                    <td>{l.items.map((t) => <span className="pill" key={t} style={{ marginRight: 6 }}>{t}</span>)}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {structure.manifests.length > 0 && <p className="hint" style={{ marginTop: 8 }}>Read from: {structure.manifests.join(', ')} and import lines in the code.</p>}
      </div>

      <div className="grid cols-2">
        <div className="card">
          <h2>System diagram</h2>
          <p className="muted" style={{ marginBottom: 12 }}>Drawn from the tools found in the project. It shows the parts, not every connection.</p>
          <div className="arch">
            <div className="abox user">Users</div>
            {main.map((l) => (
              <div key={l.key} className="aflow">
                <div className="arrow">↓</div>
                <div className={`abox ${l.key}`}><b>{l.title}</b><span>{l.items.join(' · ')}</span></div>
              </div>
            ))}
            {main.length === 0 && (
              <div className="aflow"><div className="arrow">↓</div>
                <div className="abox backend"><b>Program</b><span>{languages.map((l) => l.name).join(' · ') || 'No code found'}</span></div></div>
            )}
          </div>
          {support.length > 0 && (
            <div className="support">
              {support.map((l) => <div key={l.key} className="abox side"><b>{l.title}</b><span>{l.items.join(' · ')}</span></div>)}
            </div>
          )}
        </div>
        <div className="card">
          <h2>Project structure</h2>
          <p className="muted" style={{ marginBottom: 8 }}>{structure.total_files} files in {structure.folders} folders. Bars show lines of code.</p>
          <div className="tree">
            {tree.map((n) => (
              <details key={n.name} open={n.kind === 'dir' && n.lines === maxLines}>
                <summary className={n.kind}>
                  <span className="tname">{n.kind === 'dir' ? '▸ ' : ''}{n.name}{n.kind === 'dir' ? '/' : ''}</span>
                  <span className="tbar"><i style={{ width: `${(n.lines / maxLines) * 100}%` }} /></span>
                  <span className="tnum">{n.kind === 'dir' ? `${n.files} files · ` : ''}{n.lines.toLocaleString('en-IN')} lines</span>
                </summary>
                {n.children.map((c) => (
                  <div className="tchild" key={c.name}>
                    <span className="tname">{c.name}{c.kind === 'dir' ? '/' : ''}</span>
                    <span className="tnum">{c.kind === 'dir' ? `${c.files} files · ` : ''}{c.lines.toLocaleString('en-IN')} lines</span>
                  </div>
                ))}
                {n.more > 0 && <div className="tchild hint">and {n.more} more</div>}
              </details>
            ))}
          </div>
        </div>
      </div>
    </>
  )
}

function Team({ repo }) {
  if (!repo) return null
  return (
    <>
      <div className="card">
        <div className="card-head"><h2>Who did the work</h2><p>Read from the Git history of every branch.</p></div>
        <MiniFlow steps={[
          { label: 'Git history', sub: `${n(repo.commits)} commits, ${repo.branch_count} branches`, kind: 'tool' },
          { label: 'Match authors', sub: 'To team members by name and GitHub account', kind: 'tool' },
          { label: 'Share per member', sub: 'Lines added and active days' },
          { label: 'Teamwork marks', sub: 'Balanced work scores higher', kind: 'out' },
        ]} />
        <div className="tiles" style={{ margin: '16px 0 12px' }}>
          <div className="tile"><div className="label">Commits</div><div className="value">{n(repo.commits)}</div></div>
          <div className="tile"><div className="label">Active days</div><div className="value">{n(repo.active_days)}</div></div>
          <div className={`tile ${repo.bulk_share_pct >= 50 ? 'warn' : ''}`}><div className="label">Code in very large commits</div><div className="value">{repo.bulk_share_pct}%</div></div>
          <div className={`tile ${repo.last_48h_share_pct >= 50 ? 'warn' : ''}`}><div className="label">Added in the last 48 hours</div><div className="value">{repo.last_48h_share_pct}%</div></div>
        </div>
        {repo.contributors.length > 0 && (
          <HBars suffix="%" rows={repo.contributors.map((c) => ({ label: c.name, value: c.share_pct, hint: `${c.commits} commits, ${n(c.added)} lines, ${c.active_days} days` }))} />
        )}
        {repo.members_without_commits.length > 0 && <p className="notice warn" style={{ marginTop: 12 }}>No commits found from: {repo.members_without_commits.join(', ')}</p>}
        {repo.unmapped_authors.length > 0 && (
          <p className="hint" style={{ marginTop: 8 }}>
            Commit authors not matched to a team member: {repo.unmapped_authors.slice(0, 12).map((u) => `${u.name} (${u.commits})`).join(', ')}
            {repo.unmapped_authors.length > 12 && ` and ${repo.unmapped_authors.length - 12} more`}
          </p>
        )}
        <p className="hint" style={{ marginTop: 8 }}>First commit {repo.first_commit || '—'}, last commit {repo.last_commit || '—'}. Branches: {repo.branches.join(', ') || 'none'}</p>
      </div>
      <Monthly months={repo.monthly} />
    </>
  )
}

/** The whole report as tabs. `before` and `after` let the admin screen add its own tabs. */
const STATUS = { ok: ['good', 'Met'], warn: ['warn', 'Partly'], bad: ['bad', 'Not met'], na: ['', 'Not measured'] }

function QualityChecklist({ quality }) {
  return (
    <div className="card">
      <div className="card-head">
        <h2>Code quality parameters</h2>
        <p>Every parameter that was measured, its target and the tool that measured it. This checklist explains the review; it does not change the marks.</p>
      </div>
      <div className="tiles">
        <div className="tile good"><div className="label">Met</div><div className="value">{quality.met}</div></div>
        <div className={`tile ${quality.partly ? 'warn' : ''}`}><div className="label">Partly met</div><div className="value">{quality.partly}</div></div>
        <div className={`tile ${quality.missed ? 'bad' : ''}`}><div className="label">Not met</div><div className="value">{quality.missed}</div></div>
        <div className="tile"><div className="label">Parameters checked</div><div className="value">{quality.checked}</div><div className="hint">{quality.not_measured} more could not be measured for this language</div></div>
      </div>
      <div className="gstack" style={{ height: 12, margin: '12px 0 4px' }}>
        {quality.met > 0 && <i className="gA" style={{ flex: quality.met }} />}{quality.partly > 0 && <i className="gC" style={{ flex: quality.partly }} />}{quality.missed > 0 && <i className="gD" style={{ flex: quality.missed }} />}
      </div>
      {quality.groups.map((g) => (
        <div key={g.title} className="qgroup">
          <h3>{g.title} <span className="muted">· {g.question} · {g.met} of {g.checked} met</span></h3>
          <table className="qtable">
            <thead><tr><th>Parameter</th><th>Measured</th><th>Target</th><th>Result</th><th>Measured by</th></tr></thead>
            <tbody>
              {g.items.map((item) => (
                <tr key={item.name}>
                  <td><b>{item.name}</b><div className="hint">{item.why}{item.where ? <> Where: <code>{item.where}</code></> : null}</div></td>
                  <td className="num">{item.measured ?? '—'}</td>
                  <td>{item.target}</td>
                  <td><span className={`pill ${STATUS[item.status][0]}`}>{STATUS[item.status][1]}</span></td>
                  <td className="muted">{item.tool}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}
    </div>
  )
}

function Completeness({ done }) {
  const missing = done.not_implemented || []
  const lines = done.lines || {}
  return (
    <div className="card">
      <div className="card-head">
        <h2>How much is implemented</h2>
        <p>Counted from the code itself. A function is "not yet implemented" when it was declared but its body is empty or only says the work is still to do. Features that were never started are not visible here; the requirements review covers those.</p>
      </div>
      <div className="tiles">
        <div className={`tile ${done.not_implemented_count ? 'warn' : 'good'}`}><div className="label">Logic implemented</div><div className="value">{done.implemented_pct == null ? '—' : `${done.implemented_pct}%`}</div><div className="hint">{n(done.implemented)} of {n(done.functions)} functions</div></div>
        <div className={`tile ${done.not_implemented_count ? 'bad' : 'good'}`}><div className="label">Not yet implemented</div><div className="value">{n(done.not_implemented_count)}</div><div className="hint">functions with an empty or placeholder body</div></div>
        <div className="tile"><div className="label">Lines that carry logic</div><div className="value">{n(lines.logic)}</div><div className="hint">of {n(lines.total)} lines; {n(lines.comments)} comments, {n(lines.blank)} blank</div></div>
        <div className={`tile ${(done.placeholders || []).length || done.todos > 3 ? 'warn' : ''}`}><div className="label">Unfinished markers</div><div className="value">{n((done.placeholders || []).length + (done.todos || 0))}</div><div className="hint">{n(done.todos)} TODO notes, {(done.placeholders || []).length} placeholder texts</div></div>
      </div>
      {done.functions > 0 && (
        <div className="gstack" style={{ height: 12, margin: '12px 0 4px' }}>
          {done.implemented > 0 && <i className="gA" style={{ flex: done.implemented }} />}{done.not_implemented_count > 0 && <i className="gD" style={{ flex: done.not_implemented_count }} />}
        </div>
      )}
      {missing.length > 0 && (
        <table className="qtable" style={{ marginTop: 12 }}>
          <thead><tr><th>Function not yet implemented</th><th>File</th><th>Line</th></tr></thead>
          <tbody>{missing.map((m) => <tr key={`${m.file}:${m.line}`}><td><b>{m.name}</b></td><td><code>{m.file}</code></td><td className="num">{m.line}</td></tr>)}</tbody>
        </table>
      )}
      {(done.placeholders || []).length > 0 && (
        <details style={{ marginTop: 12 }}><summary>Placeholder text found</summary>
          <table className="qtable"><tbody>{done.placeholders.map((x) => <tr key={`${x.file}:${x.line}`}><td><code>{x.file}:{x.line}</code></td><td>{x.text}</td></tr>)}</tbody></table>
        </details>
      )}
    </div>
  )
}

function RunningApp({ run, shotBase }) {
  if (!run) return <div className="card empty"><b>The project was not started</b>Run the review again to start the project in the sandbox and take screenshots.</div>
  const pages = run.pages || []
  const shots = pages.filter((p) => p.file)
  const home = pages[0] || {}
  const phone = pages.find((p) => p.view === 'Phone') || {}
  const sum = (key) => pages.reduce((total, p) => total + (p[key] || 0), 0)
  const checks = run.started && pages.length ? [
    ['The first page loads', home.status ? `HTTP ${home.status}` : home.error || 'No answer', home.status && home.status < 400 ? 'ok' : 'bad'],
    ['The page shows content', `${home.text_chars ?? 0} characters of text, ${home.elements ?? 0} elements`, (home.text_chars || 0) > 40 ? 'ok' : (home.elements || 0) > 10 ? 'warn' : 'bad'],
    ['Errors in the browser console', sum('console_errors'), sum('console_errors') === 0 ? 'ok' : sum('console_errors') <= 3 ? 'warn' : 'bad'],
    ["Requests to the project's own server that failed", sum('failed_requests'), sum('failed_requests') === 0 ? 'ok' : 'warn'],
    ['Time to load the first page', home.load_ms != null ? `${(home.load_ms / 1000).toFixed(1)} s` : '—', home.load_ms == null ? 'na' : home.load_ms <= 3000 ? 'ok' : home.load_ms <= 8000 ? 'warn' : 'bad'],
    ['Fits a phone screen without sideways scrolling', phone.overflows_sideways == null ? '—' : phone.overflows_sideways ? 'No' : 'Yes', phone.overflows_sideways == null ? 'na' : phone.overflows_sideways ? 'bad' : 'ok'],
    ['Set up for phones (viewport tag)', home.viewport_meta ? 'Yes' : 'No', home.viewport_meta ? 'ok' : 'warn'],
    ['Page title', home.title || 'Missing', home.title ? 'ok' : 'warn'],
    ['Main heading (h1)', home.has_h1 ? 'Yes' : 'No', home.has_h1 ? 'ok' : 'warn'],
    ['Images without a text description', `${sum('images_without_alt')} of ${sum('images')}`, sum('images_without_alt') === 0 ? 'ok' : 'warn'],
    ['Images that do not load', sum('broken_images'), sum('broken_images') === 0 ? 'ok' : 'bad'],
    ['Form fields without a label', `${sum('fields_without_label')} of ${sum('form_fields')}`, sum('fields_without_label') === 0 ? 'ok' : 'warn'],
  ] : []
  return (
    <>
      <div className="card">
        <div className="card-head"><h2>Running the project</h2><p>The project is started in a locked-down container with no open internet, and a headless browser photographs it. One process is started, with an empty throwaway database when the code uses MySQL, PostgreSQL or MongoDB.</p></div>
        <MiniFlow steps={[
          { label: 'Find how to start it', sub: run.kind || 'No web page found', kind: 'tool', off: !run.attempted },
          { label: 'Install and build', sub: run.how || '—', kind: 'tool', off: !run.attempted },
          { label: 'Start in sandbox', sub: run.started ? `Up in ${run.start_seconds} s on port ${run.port}` : 'Did not start', kind: 'tool', off: !run.started },
          { label: 'Headless browser', sub: `${shots.length} screenshots`, kind: 'tool', off: !shots.length },
          { label: 'Page checks', sub: 'Errors, speed, phone layout', kind: 'out', off: !checks.length },
        ]} />
        {!run.started && <p className={`notice ${run.attempted ? 'warn' : ''}`} style={{ marginTop: 14 }}>{run.attempted ? 'Could not be started: ' : ''}{run.note}</p>}
        {run.started && run.note && <p className="notice warn" style={{ marginTop: 14 }}>{run.note}</p>}
        {run.started && (
          <div className="tiles" style={{ marginTop: 16 }}>
            <div className="tile good"><div className="label">Started as</div><div className="value small">{run.kind}</div><div className="hint">Folder: {run.folder === '.' ? 'project root' : run.folder}</div></div>
            <div className="tile"><div className="label">Time to start</div><div className="value">{run.start_seconds} s</div></div>
            <div className="tile"><div className="label">Pages opened</div><div className="value">{pages.filter((p) => p.view === 'Desktop').length}</div></div>
            <div className={`tile ${sum('console_errors') ? 'warn' : 'good'}`}><div className="label">Browser errors</div><div className="value">{sum('console_errors')}</div></div>
          </div>
        )}
        {run.database && (
          <p className={`notice ${run.database.started ? '' : 'warn'}`} style={{ marginTop: 14 }}>
            {run.database.started
              ? <>Database provided: <b>{run.database.kind}</b>, database name <code>{run.database.name}</code>{run.database.loaded.length ? <>, loaded from {run.database.loaded.map((f) => <code key={f}>{f}</code>).reduce((a, b) => [a, ', ', b])}</> : ', empty (no .sql file in the repository)'}. It is deleted after the screenshots.</>
              : <>Database: {run.database.note}</>}
          </p>
        )}
        {!run.started && run.log_tail && <details style={{ marginTop: 12 }}><summary>Last lines the project printed</summary><pre className="logtail">{run.log_tail}</pre></details>}
      </div>
      {shots.length > 0 && shotBase && (
        <div className="card">
          <div className="card-head"><h2>Screenshots</h2><p>Taken automatically from the running project. Select a picture to open it full size.</p></div>
          <div className="shots">
            {shots.map((p) => (
              <figure key={p.file} className={`shot ${p.view === 'Phone' ? 'phone' : ''}`}>
                <a href={`${shotBase}/${p.file}`} target="_blank" rel="noreferrer"><img src={`${shotBase}/${p.file}`} alt={`${p.view} screenshot of ${p.url}`} loading="lazy" /></a>
                <figcaption><b>{p.view === 'Phone' ? 'Phone view' : p.url === '/' ? 'First page' : p.url}</b><span>{p.title || 'No title'}{p.status ? ` · HTTP ${p.status}` : ''}{p.load_ms != null ? ` · ${(p.load_ms / 1000).toFixed(1)} s` : ''}</span></figcaption>
              </figure>
            ))}
          </div>
        </div>
      )}
      {checks.length > 0 && (
        <div className="card">
          <div className="card-head"><h2>What the browser found</h2><p>Measured on the pages above. Whether the project starts and its first page loads feeds the Implementation marks; the other checks are for the admin's judgement.</p></div>
          <table className="qtable">
            <thead><tr><th>Check</th><th>Measured</th><th>Result</th></tr></thead>
            <tbody>{checks.map(([name, measured, status]) => (
              <tr key={name}><td><b>{name}</b></td><td>{measured}</td><td><span className={`pill ${STATUS[status][0]}`}>{STATUS[status][1]}</span></td></tr>
            ))}</tbody>
          </table>
          {pages.some((p) => (p.messages || []).length) && (
            <details style={{ marginTop: 12 }}><summary>Browser error messages</summary><pre className="logtail">{pages.flatMap((p) => (p.messages || []).map((m) => `${p.url}  ${m}`)).join('\n')}</pre></details>
          )}
        </div>
      )}
    </>
  )
}

export function FullReport({ report, rubric, total, grade, showTeams, before = [], after = [], start, shotBase }) {
  const [tab, setTab] = useState(start || (before[0] ? before[0].key : 'summary'))
  const [all, setAll] = useState(false)
  useEffect(() => {
    if (!all) return undefined
    const done = () => setAll(false)
    window.addEventListener('afterprint', done)
    const id = setTimeout(() => window.print(), 350)
    return () => { window.removeEventListener('afterprint', done); clearTimeout(id) }
  }, [all])
  const show = (key) => all || tab === key
  if (!report) {
    const only = [...before, ...after]
    const current = only.find((t) => t.key === tab) || only[0]
    return current ? <><Tabs tabs={only} value={current.key} onChange={setTab} /><div className="tab-body" key={current.key}>{current.node}</div></> : null
  }
  const { repo, plagiarism, ai, review, tests, structure, sonar } = report
  const findings = review ? review.findings || [] : []
  const security = findings.filter((f) => SECURITY_TOOLS.includes(f.tool))
  const quality = findings.filter((f) => !SECURITY_TOOLS.includes(f.tool))
  const count = (list, key) => Object.entries(list.reduce((m, f) => ({ ...m, [f[key]]: (m[f[key]] || 0) + 1 }), {})).sort((a, b) => b[1] - a[1])
  const byTool = review && review.by_tool ? Object.entries(review.by_tool).sort((a, b) => b[1] - a[1]) : count(findings, 'tool')
  const hot = review && review.hot_files ? review.hot_files.map((h) => [h.file, h.findings]) : count(findings, 'file').slice(0, 8)
  const box = tests ? tests.sandbox : null
  const improvements = report.improvements || []
  const radar = rubric.map((r) => ({ label: r.title, short: SHORT[r.key] || r.title, value: r.marks, max: r.max, pct: r.max ? (100 * (r.marks || 0)) / r.max : 0 }))
  const weakest = [...radar].sort((a, b) => a.pct - b.pct)[0]
  const strongest = [...radar].sort((a, b) => b.pct - a.pct)[0]

  const tabs = [
    ...before,
    { key: 'summary', label: 'Summary' },
    { key: 'calc', label: 'How marks were calculated' },
    { key: 'quality', label: 'Code quality', count: review ? quality.length : null },
    { key: 'security', label: 'Security', count: review ? security.length : null, bad: security.some((f) => f.severity === 'high') },
    { key: 'testing', label: 'Testing' },
    { key: 'running', label: 'Running app', count: report.run && report.run.started ? report.run.pages.filter((p) => p.file).length : null },
    { key: 'originality', label: 'Plagiarism and AI' },
    { key: 'team', label: 'Team and history' },
    { key: 'structure', label: 'Structure and tools' },
    { key: 'improve', label: 'What to improve', count: improvements.length },
    ...after,
  ]
  const extra = [...before, ...after].find((t) => t.key === tab)

  return (
    <>
      <div className="row between no-print">
        <span className="hint">Report made {report.generated_at ? new Date(report.generated_at).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' }) : ''}</span>
        <button onClick={() => setAll(true)}>Download the full report (PDF)</button>
      </div>
      <Tabs tabs={tabs} value={tab} onChange={setTab} />
      <div className={`tab-body ${all ? 'printing' : ''}`} key={all ? 'all' : tab}>
        {!all && extra && extra.node}

        {show('summary') && (
          <>
            <Glance report={report} quality={quality} security={security} onOpen={setTab} />
            <div className="grid split">
              <div className="card">
                <div className="card-head"><h2>Marks by criterion</h2><p>Each spoke is one rubric criterion. Further out is better.</p></div>
                <Radar items={radar} />
                {strongest && weakest && strongest !== weakest && (
                  <p className="muted" style={{ textAlign: 'center' }}>Strongest: <b>{strongest.label}</b> ({strongest.value}/{strongest.max}). Weakest: <b>{weakest.label}</b> ({weakest.value}/{weakest.max}).</p>
                )}
              </div>
              <div className="card">
                <h2>Fix these first</h2>
                {improvements.slice(0, 5).map((i, k) => (
                  <div className="todo" key={k}><span className={`p ${i.priority}`} /><div><b style={{ fontSize: 14.5 }}>{i.title}</b><div className="hint">{i.area}{i.where[0] ? `, ${i.where[0]}` : ''}</div></div></div>
                ))}
                {improvements.length === 0 && <p className="muted">Nothing was raised for this project.</p>}
                {improvements.length > 5 && <button className="link" onClick={() => setTab('improve')}>See all {improvements.length} with the steps to fix them</button>}
              </div>
            </div>
            <div className="card">
              <div className="card-head"><h2>How this project was checked</h2><p>{report.ai_mode ? `Tools plus ${report.model} review agents.` : 'Tools only. No Gemini key was set for this run.'}</p></div>
              <MiniFlow steps={[
                { label: 'Locked commit', sub: 'Exactly what the team locked' },
                { label: 'Checking tools', sub: (review ? review.tools : []).concat(sonar && sonar.ran ? ['SonarQube'] : []).join(', ') || 'None ran', kind: 'tool' },
                { label: 'AI review agents', sub: 'Requirements, code, design, tests', kind: 'ai', off: !report.ai_mode },
                { label: 'Lead reviewer', sub: 'Checks every quote, sets levels' },
                { label: 'Admin approval', sub: 'Marks are released only after this', kind: 'out' },
              ]} />
            </div>
            <div className="grid cols-2">
              <div className="card"><h2>What the reviewers liked</h2>{(report.strengths || []).slice(0, 6).map((f, i) => <Quote f={f} key={i} />)}{!(report.strengths || []).length && <p className="muted">No checked strengths were recorded.</p>}</div>
              <div className="card"><h2>What the reviewers questioned</h2>{(report.weaknesses || []).slice(0, 6).map((f, i) => <Quote f={f} key={i} />)}{!(report.weaknesses || []).length && <p className="muted">No checked weaknesses were recorded.</p>}</div>
            </div>
          </>
        )}

        {show('calc') && <Calculation report={report} rubric={rubric} total={total} grade={grade} />}

        {show('quality') && review && (
          <>
            {report.quality && report.quality.completeness && <Completeness done={report.quality.completeness} />}
            {report.quality && <QualityChecklist quality={report.quality} />}
            <div className="card">
              <div className="card-head"><h2>Code quality</h2><p>{n(review.code_lines)} lines in {n(review.code_files)} code files.</p></div>
              <MiniFlow steps={[
                { label: 'Source files', sub: `${n(review.code_files)} files read` },
                { label: 'Ruff', sub: 'Likely bugs and unused code', kind: 'tool', off: !review.tools.includes('Ruff') },
                { label: 'Radon', sub: 'How complex each function is', kind: 'tool', off: !review.tools.includes('Radon') },
                { label: 'SonarQube', sub: 'Bugs, smells, repeated code', kind: 'tool', off: !(sonar && sonar.ran) },
                { label: 'Code quality agent', sub: 'Reads the largest files', kind: 'ai', off: !report.ai_mode },
                { label: 'Implementation marks', sub: 'Level 0 to 4', kind: 'out' },
              ]} />
              <div className="tiles" style={{ marginTop: 16 }}>
                <div className="tile"><div className="label">Findings per 1,000 lines</div><div className="value">{review.per_kloc}</div></div>
                <div className={`tile ${review.avg_complexity > 10 ? 'bad' : review.avg_complexity > 6 ? 'warn' : 'good'}`}><div className="label">Average function complexity</div><div className="value">{review.avg_complexity ?? '—'}</div></div>
                <div className={`tile ${review.max_complexity > 20 ? 'bad' : review.max_complexity > 10 ? 'warn' : ''}`}><div className="label">Most complex function</div><div className="value">{review.max_complexity ?? '—'}</div></div>
                <div className={`tile ${plagiarism && plagiarism.internal_duplication_pct >= 15 ? 'warn' : ''}`}><div className="label">Repeated code blocks</div><div className="value">{plagiarism ? `${plagiarism.internal_duplication_pct}%` : '—'}</div></div>
                {review.largest_file && <div className="tile"><div className="label">Largest file</div><div className="value small mono">{review.largest_file.path}</div><div className="hint">{n(review.largest_file.lines)} lines, {review.largest_file.share_pct}% of the code</div></div>}
              </div>
              <p className="hint" style={{ marginTop: 8 }}>Complexity counts the paths through a function. Up to 10 is easy to test; above 20 is risky.</p>
            </div>
            {sonar && sonar.ran && (
              <div className="card">
                <div className="card-head"><h2>SonarQube scan</h2><p>For the admin's judgement. It does not change the marks.</p></div>
                <div className="tiles">
                  <div className={`tile ${sonar.bugs ? 'bad' : 'good'}`}><div className="label">Bugs</div><div className="value">{sonar.bugs}</div></div>
                  <div className="tile"><div className="label">Code smells</div><div className="value">{sonar.code_smells}</div></div>
                  <div className="tile"><div className="label">Duplicated lines</div><div className="value">{sonar.duplication_pct}%</div></div>
                  <div className="tile"><div className="label">Reliability rating</div><div className="value">{sonar.reliability}</div></div>
                  <div className="tile"><div className="label">Maintainability rating</div><div className="value">{sonar.maintainability}</div></div>
                </div>
                {showTeams && <p className="hint" style={{ marginTop: 8 }}><a href={sonar.url} target="_blank" rel="noreferrer">Open the full scan in SonarQube</a> (sign-in is in backend\data\sonarqube.json).</p>}
              </div>
            )}
            <div className="grid cols-2">
              <div className="card"><h2>Findings by tool</h2><HBars max={Math.max(...byTool.map((t) => t[1]), 1)} rows={byTool.map(([label, value]) => ({ label, value }))} /></div>
              <div className="card"><h2>Files with the most findings</h2>
                <HBars max={Math.max(...hot.map((t) => t[1]), 1)} tone={() => 'warn'} rows={hot.map(([label, value]) => ({ label, value }))} /></div>
            </div>
            <div className="card">
              <div className="card-head"><h2>Code quality findings, with file and line</h2><p>{review.findings_total} found in total across all tools; the most serious are listed.</p></div>
              <Findings items={quality} empty="The tools found no code quality problems." />
            </div>
          </>
        )}

        {show('security') && review && (
          <>
            <div className="card">
              <div className="card-head"><h2>Security vulnerabilities</h2><p>The code is read, not attacked or run.</p></div>
              <MiniFlow steps={[
                { label: 'Source files', sub: 'Every file in the locked commit' },
                { label: 'Secrets scan', sub: 'Passwords and keys in code', kind: 'tool' },
                { label: 'Bandit', sub: 'Unsafe Python calls', kind: 'tool', off: !review.tools.includes('Bandit') },
                { label: 'Semgrep', sub: 'Known vulnerable patterns', kind: 'tool', off: !review.semgrep_ran },
                { label: 'SonarQube', sub: 'Vulnerabilities and hotspots', kind: 'tool', off: !(sonar && sonar.ran) },
                { label: 'Design and security marks', sub: 'High findings lower the level', kind: 'out' },
              ]} />
              <div className="tiles" style={{ marginTop: 16 }}>
                <div className={`tile ${review.security_high ? 'bad' : 'good'}`}><div className="label">High severity, in code files</div><div className="value">{review.security_high}</div></div>
                <div className={`tile ${review.secrets ? 'bad' : 'good'}`}><div className="label">Secrets committed</div><div className="value">{review.secrets}</div></div>
                <div className="tile"><div className="label">Medium severity</div><div className="value">{security.filter((f) => f.severity === 'medium').length}</div></div>
                {sonar && sonar.ran && <div className={`tile ${sonar.vulnerabilities ? 'bad' : 'good'}`}><div className="label">SonarQube vulnerabilities</div><div className="value">{sonar.vulnerabilities}</div></div>}
                {sonar && sonar.ran && <div className="tile"><div className="label">Security hotspots to review</div><div className="value">{sonar.security_hotspots}</div></div>}
                {sonar && sonar.ran && <div className="tile"><div className="label">Security rating</div><div className="value">{sonar.security}</div></div>}
              </div>
            </div>
            {ai && ai.injection_flags.length > 0 && (
              <div className="notice warn">Text that tries to instruct the AI reviewer was found at: {ai.injection_flags.join(', ')}. AI agents were not allowed to raise any level for this project.</div>
            )}
            <div className="card">
              <h2>Security findings, with file and line</h2>
              <Findings items={security} empty="No security problems were found by the secrets scan, Bandit or Semgrep." />
            </div>
          </>
        )}

        {show('testing') && tests && (
          <>
            <div className="card">
              <div className="card-head"><h2>Testing</h2><p>Python, JavaScript, TypeScript, Java, Kotlin, PHP and C# tests are run in locked-down containers, never on this server directly.</p></div>
              <MiniFlow steps={[
                { label: 'Find tests', sub: `${n(tests.test_functions)} test cases in ${n(tests.test_files)} files`, kind: 'tool' },
                { label: 'Docker sandbox', sub: 'Python, JS, Java, PHP · no open internet', kind: 'tool', off: !box },
                { label: 'Pass rate', sub: box && box.executed ? `${box.pass_pct}% passed` : 'Not available' },
                { label: 'Testing agent', sub: 'Which requirements are untested', kind: 'ai', off: !report.ai_mode },
                { label: 'Testing marks', sub: 'Failing tests cap the level', kind: 'out' },
              ]} />
              <div className="tiles" style={{ marginTop: 16 }}>
                <div className={`tile ${tests.test_functions ? '' : 'bad'}`}><div className="label">Test cases written</div><div className="value">{n(tests.test_functions)}</div></div>
                <div className="tile"><div className="label">Test files</div><div className="value">{n(tests.test_files)}</div></div>
                <div className="tile"><div className="label">Test code per line of code</div><div className="value">{tests.ratio ?? '—'}</div></div>
                <div className={`tile ${tests.ci_configured ? 'good' : 'warn'}`}><div className="label">Runs automatically on push</div><div className="value small">{tests.ci_configured ? 'Yes, CI is set up' : 'No CI found'}</div></div>
              </div>
            </div>
            <div className="card">
              <h2>Result of running the tests</h2>
              {!box && <p className="muted">The sandbox was not available for this run, so tests were counted but not run.</p>}
              {box && !box.executed && !(box.runs || []).length && <p className="notice warn">Not run: {box.note}</p>}
              {box && !box.executed && (box.runs || []).length > 0 && <p className="notice warn">The tests could not be run. The reason for each language is below.</p>}
              {box && box.executed && (
                <>
                  <div className="tiles">
                    <div className="tile good"><div className="label">Passed</div><div className="value">{box.passed}</div></div>
                    <div className={`tile ${box.failed ? 'bad' : ''}`}><div className="label">Failed</div><div className="value">{box.failed}</div></div>
                    <div className={`tile ${box.errors ? 'warn' : ''}`}><div className="label">Could not run</div><div className="value">{box.errors}</div></div>
                    <div className="tile"><div className="label">Pass rate</div><div className="value">{box.pass_pct}%</div></div>
                  </div>
                  <div className="gstack" style={{ height: 14, marginTop: 12 }}>
                    {box.passed > 0 && <i className="gA" style={{ flex: box.passed }} />}{box.errors > 0 && <i className="gC" style={{ flex: box.errors }} />}{box.failed > 0 && <i className="gD" style={{ flex: box.failed }} />}
                  </div>
                  {box.partial && <p className="notice warn" style={{ marginTop: 10 }}>The tests were stopped at the time limit, so the pass rate covers only the tests that ran before then.</p>}
                  {box.note && !(box.runs || []).length && <p className="hint" style={{ marginTop: 8 }}>{box.note}</p>}
                </>
              )}
              {box && (box.runs || []).length > 0 && (
                <table style={{ marginTop: 14 }}>
                  <thead><tr><th>Language</th><th>Folder</th><th>Passed</th><th>Failed</th><th>Result</th></tr></thead>
                  <tbody>
                    {box.runs.map((r, i) => (
                      <tr key={i}>
                        <td><b>{r.language}</b></td>
                        <td><code>{r.folder === '.' ? 'project root' : r.folder}</code></td>
                        <td>{r.executed ? r.passed : '—'}</td>
                        <td>{r.executed ? r.failed : '—'}</td>
                        <td>{r.executed ? <span className={`pill ${r.failed ? 'bad' : 'good'}`}>{r.pass_pct}% passed</span> : <span className="muted">Not run: {r.note}</span>}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
              {(tests.files || []).length > 0 && (
                <details style={{ marginTop: 12 }}><summary>Test files found</summary><div className="where" style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>{tests.files.map((f) => <code key={f}>{f}</code>)}</div></details>
              )}
            </div>
          </>
        )}

        {show('running') && <RunningApp run={report.run} shotBase={shotBase} />}

        {show('originality') && (
          <div className="grid cols-2">
            {plagiarism && (
              <div className="card grid">
                <div className="card-head" style={{ marginBottom: 0 }}><h2>Plagiarism</h2><p>Compared with {plagiarism.compared_with} other projects.</p></div>
                <MiniFlow steps={[
                  { label: 'Fingerprints', sub: 'Names and spacing ignored', kind: 'tool' },
                  { label: 'JPlag', sub: 'Compares code structure', kind: 'tool', off: !(plagiarism.jplag && plagiarism.jplag.ran) },
                  { label: 'Highest match', sub: 'With any other team', kind: 'out' },
                ]} />
                <Meter value={plagiarism.pct ?? null} warnAt={25} badAt={40} />
                {plagiarism.note && <p className="muted">{plagiarism.note}</p>}
                <div>
                  {(plagiarism.matches || []).map((m, i) => (
                    <div className="finding" key={i}>
                      <b>{m.pct}%</b> of this project's code matches {showTeams && m.team ? <>{m.team} (<code>{m.repo}</code>)</> : 'another project'}
                      {m.tool && <span className="hint"> found by {m.tool}</span>}
                    </div>
                  ))}
                </div>
                {plagiarism.jplag && <p className="hint">JPlag: {plagiarism.jplag.ran ? `${plagiarism.jplag.pct}% highest structural match (${plagiarism.jplag.language}, ${plagiarism.jplag.compared_with} projects compared)` : (plagiarism.jplag.note || 'not installed')}</p>}
                <p className="hint">Only projects in this assessment are compared. Code copied from the internet is not detected by this check.</p>
              </div>
            )}
            {ai && (
              <div className="card grid">
                <div className="card-head" style={{ marginBottom: 0 }}><h2>AI-generated content</h2><p>An estimate, not proof.</p></div>
                <MiniFlow steps={[
                  { label: 'Commit patterns', sub: 'Size and timing of commits', kind: 'tool' },
                  { label: 'Gemini reading', sub: 'Of the largest files', kind: 'ai', off: !report.ai_mode },
                  { label: 'Estimate', sub: ai.basis, kind: 'out' },
                ]} />
                <Meter value={ai.pct} warnAt={40} badAt={70} />
                <div>
                  {ai.signals.map((s, i) => <div className="finding" key={i}><b>{s.kind}</b><div className="muted">{s.evidence.join(' ')}</div></div>)}
                  {ai.signals.length === 0 && <p className="hint">No signals found.</p>}
                </div>
                <p className="hint">The interview is what checks whether each student understands the code.</p>
              </div>
            )}
          </div>
        )}

        {show('team') && <Team repo={repo} />}
        {show('structure') && (structure ? <Structure structure={structure} /> : <div className="card empty"><b>No structure map</b>Run the review again to build it.</div>)}
        {show('improve') && <Improve items={improvements} />}
      </div>
    </>
  )
}
