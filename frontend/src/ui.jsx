import { Fragment, useEffect, useRef, useState } from 'react'
import { duration, fmtClock } from './api.js'

/** Calls fn now and then every `ms`, never overlapping; stops when the component unmounts. */
export function usePoll(fn, ms, deps = []) {
  const saved = useRef(fn)
  saved.current = fn
  const wait = useRef(ms)
  wait.current = ms
  useEffect(() => {
    let alive = true
    let timer
    const tick = async () => {
      if (!document.hidden) {  // a tab nobody is looking at asks the server nothing
        try {
          await saved.current()
        } catch {
          /* the next tick retries */
        }
      }
      if (alive) timer = setTimeout(tick, typeof wait.current === 'function' ? wait.current() : wait.current)
    }
    tick()
    return () => {
      alive = false
      clearTimeout(timer)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)
}

export function useNow(ms = 1000) {
  const [now, setNow] = useState(Date.now())
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), ms)
    return () => clearInterval(id)
  }, [ms])
  return now
}

export function Grade({ value, small }) {
  if (!value) return <span className="muted">—</span>
  return <span className={`grade ${value} ${small ? 'sm' : ''}`}>{value}</span>
}

const STATUS = {
  locked: ['Submitted', ''],
  reopened: ['Open for changes', 'warn'],
  queued: ['In queue', 'warn'],
  processing: ['Processing', 'ai'],
  reviewed: ['Ready for approval', 'warn'],
  approved: ['Approved', 'good'],
  failed: ['Failed', 'bad'],
}
export function StatusPill({ status }) {
  const [label, tone] = STATUS[status] || [status, '']
  return <span className={`pill ${tone}`}>{label}</span>
}

export function Meter({ value, warnAt, badAt }) {
  if (value === null || value === undefined) return <span className="muted">Not measured</span>
  const tone = value >= badAt ? 'bad' : value >= warnAt ? 'warn' : ''
  return (
    <div className="meter">
      <div className={`bar ${tone}`}><i style={{ width: `${Math.min(100, value)}%` }} /></div>
      <b>{value}%</b>
    </div>
  )
}

// The review drawn as stations a project passes through, each one icon. Every stage belongs to one station.
const STATIONS = [
  { title: 'Locked', sub: 'Code snapshot', keys: ['snapshot', 'repo'], icon: 'lock' },
  { title: 'Understood', sub: 'Type and structure', keys: ['type', 'structure'], icon: 'map' },
  { title: 'Checked', sub: 'Code, security, copying', keys: ['plagiarism', 'review', 'sonar', 'ai'], icon: 'shield' },
  { title: 'Ran', sub: 'Tests and the app', keys: ['tests', 'run'], icon: 'play' },
  { title: 'AI review', sub: 'Reviewer agents', keys: null, icon: 'spark' },
  { title: 'Scored', sub: 'Rubric out of 100', keys: ['lead'], icon: 'gauge' },
  { title: 'Interview', sub: 'From your own code', keys: ['interview'], icon: 'chat' },
  { title: 'Report', sub: 'Sent for approval', keys: ['report'], icon: 'doc' },
]

const GLYPH = {
  lock: <><rect x="5" y="11" width="14" height="9" rx="2" /><path d="M8 11V8a4 4 0 0 1 8 0v3" /></>,
  map: <><path d="M4 6.5l5-2 6 2 5-2v13l-5 2-6-2-5 2z" /><path d="M9 4.5v13M15 6.5v13" /></>,
  shield: <><path d="M12 3l7 3v5c0 5-3.5 8.5-7 10-3.5-1.5-7-5-7-10V6z" /><path d="M9 12l2 2 4-4" /></>,
  play: <><rect x="3" y="4" width="18" height="16" rx="2.5" /><path d="M10 8.5l5.5 3.5-5.5 3.5z" /></>,
  spark: <><path d="M11 3l1.9 5.1L18 10l-5.1 1.9L11 17l-1.9-5.1L4 10l5.1-1.9z" /><path d="M18.5 14.5l.8 2 2 .8-2 .8-.8 2-.8-2-2-.8 2-.8z" /></>,
  gauge: <><path d="M4 17a8 8 0 1 1 16 0" /><path d="M12 17l4-5.5" /><circle cx="12" cy="17" r="1.2" /></>,
  chat: <><path d="M4 5h16v11H9.5L5 20v-4H4z" /><path d="M8 9h8M8 12.5h5" /></>,
  doc: <><path d="M6.5 3h7.5l4 4v14h-11.5z" /><path d="M14 3v4h4M9.5 12h5M9.5 16h5" /></>,
  github: <><path d="M9 19c-4 1.3-4-2-6-2.5M15 21v-3.4a3 3 0 0 0-.8-2.3c2.7-.3 5.5-1.3 5.5-6a4.6 4.6 0 0 0-1.3-3.2 4.3 4.3 0 0 0-.1-3.2s-1-.3-3.4 1.3a11.6 11.6 0 0 0-6 0C6.5 2.6 5.5 2.9 5.5 2.9a4.3 4.3 0 0 0-.1 3.2A4.6 4.6 0 0 0 4.1 9.3c0 4.6 2.8 5.6 5.5 6a3 3 0 0 0-.8 2.3V21" /></>,
  cloud: <><path d="M7 18h10a4 4 0 0 0 .6-8 6 6 0 0 0-11.4 1.5A3.3 3.3 0 0 0 7 18z" /></>,
  upload: <><path d="M12 15V4M7.5 8.5L12 4l4.5 4.5" /><path d="M4 15v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4" /></>,
  folder: <><path d="M3 7a2 2 0 0 1 2-2h4l2 2.5h8a2 2 0 0 1 2 2V18a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" /></>,
  download: <><path d="M12 4v11M7.5 10.5L12 15l4.5-4.5" /><path d="M4 15v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4" /></>,
  code: <><path d="M8.5 7L3.5 12l5 5M15.5 7l5 5-5 5M13.5 4.5l-3 15" /></>,
  bug: <><rect x="7" y="8" width="10" height="12" rx="5" /><path d="M9 8a3 3 0 0 1 6 0M3.5 13h3.5M17 13h3.5M4.5 8.5l2.8 1.8M19.5 8.5l-2.8 1.8M4.5 18.5l2.8-1.6M19.5 18.5l-2.8-1.6M12 11v9" /></>,
  flask: <><path d="M9.5 3h5M10.5 3v6L5 18.5A1.7 1.7 0 0 0 6.5 21h11a1.7 1.7 0 0 0 1.5-2.5L13.5 9V3" /><path d="M7.5 15h9" /></>,
  copy: <><rect x="8.5" y="8.5" width="12" height="12" rx="2" /><path d="M15.5 8.5V5a1.5 1.5 0 0 0-1.5-1.5H5A1.5 1.5 0 0 0 3.5 5v9A1.5 1.5 0 0 0 5 15.5h3.5" /></>,
  robot: <><rect x="4.5" y="8" width="15" height="11" rx="3" /><path d="M12 4.5V8M9 13h.01M15 13h.01M9.5 16.5h5M2.5 12.5v3M21.5 12.5v3" /><circle cx="12" cy="3.5" r="1" /></>,
  home: <><path d="M4 11l8-6.5 8 6.5" /><path d="M6 9.5V20h12V9.5M10 20v-5.5h4V20" /></>,
  exit: <><path d="M14 4h4a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-4M9.5 16.5L5 12l4.5-4.5M5 12h10" /></>,
}

/** A small line icon from the set above, drawn in the text colour. */
export function Icon({ name, size = 18, className = '' }) {
  return (
    <svg className={`icon ${className}`} width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{GLYPH[name]}</svg>
  )
}

function stationState(items) {
  if (items.some((s) => s.status === 'running')) return 'running'
  if (items.some((s) => s.status === 'failed')) return 'failed'
  if (items.every((s) => s.status === 'queued')) return 'queued'
  if (items.every((s) => s.status === 'skipped')) return 'skipped'
  if (items.every((s) => s.status !== 'queued')) return 'done'
  return 'running'
}

/** The pipeline as an animated row of icons: done stations fill in, the one at work spins, and a pulse travels
 *  along the line to it. `vertical` stacks them for narrow side panels. */
export function Flow({ stages, vertical = false }) {
  if (!stages.some((s) => s.key)) return null
  const known = new Set(STATIONS.flatMap((st) => st.keys || []))
  const stations = STATIONS.map((st) => ({
    ...st,
    items: stages.filter((s) => {
      const key = s.key || ''
      if (!st.keys) return key.startsWith('agent_')
      return st.keys.includes(key) || (st.icon === 'shield' && key && !known.has(key) && !key.startsWith('agent_'))
    }),
  })).filter((st) => st.items.length)
  const states = stations.map((st) => stationState(st.items))
  const running = stages.find((s) => s.status === 'running')
  return (
    <div className="rf-wrap">
      <ol className={`rf ${vertical ? 'vertical' : ''}`} style={{ '--n': stations.length }} aria-label="How the review goes, step by step">
        {stations.map((st, i) => {
          const finished = st.items.filter((s) => s.status !== 'queued' && s.status !== 'running').length
          const link = i === 0 ? null : states[i] === 'queued' ? 'off' : states[i - 1] !== 'queued' && states[i] === 'running' ? 'live' : 'on'
          return (
            <li key={st.title} className={`rf-st ${states[i]}`} title={st.items.map((s) => `${s.name}: ${s.status}`).join('\n')}>
              {link && <span className={`rf-link ${link}`} aria-hidden="true" />}
              <span className="rf-icon">
                <svg viewBox="0 0 24 24" aria-hidden="true">{GLYPH[st.icon]}</svg>
                {states[i] === 'done' && <span className="rf-badge" aria-hidden="true">✓</span>}
                {states[i] === 'failed' && <span className="rf-badge bad" aria-hidden="true">!</span>}
              </span>
              <span className="rf-text">
                <b>{st.title}</b>
                <span>{states[i] === 'running' && running && st.items.includes(running) ? running.name : st.sub}</span>
                <small>{states[i] === 'skipped' ? 'skipped' : `${finished}/${st.items.length}`}</small>
              </span>
            </li>
          )
        })}
      </ol>
      {running && <p className="rf-now"><span className="pulse-dot" />Now: <b>{running.name}</b> · {running.actor}</p>}
    </div>
  )
}

const KIND = { ai: 'AI agent', tool: 'Open-source tool', sys: 'System' }
const MARK = { done: '✓', failed: '!', skipped: '–' }

/** The live processing view: who is working, and the proof each finished step left. */
const STATUS_ICON = {
  done: <svg className="sicon done" viewBox="0 0 20 20" aria-hidden="true"><path d="M4 10.5l4 4 8-9" /></svg>,
  failed: <svg className="sicon failed" viewBox="0 0 20 20" aria-hidden="true"><path d="M5 5l10 10M15 5L5 15" /></svg>,
  skipped: <svg className="sicon skipped" viewBox="0 0 20 20" aria-hidden="true"><path d="M5 10h10" /></svg>,
  queued: <svg className="sicon queued" viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="7" /><path d="M10 6v4l2.5 2" /></svg>,
  running: <svg className="sicon running" viewBox="0 0 20 20" aria-hidden="true"><path d="M10 3a7 7 0 1 0 7 7" /></svg>,
}

/** The live processing screen: who is working now, and the proof each finished step left.
 *  When the run is over, Replay plays the recorded run again step by step. */
export function Steps({ stages, showLog = true, title, subtitle }) {
  const now = useNow(1000)
  const [replay, setReplay] = useState(null)
  const total = stages ? stages.length : 0
  useEffect(() => {
    if (replay === null) return undefined
    if (replay >= total) {
      const end = setTimeout(() => setReplay(null), 1500)
      return () => clearTimeout(end)
    }
    const next = setTimeout(() => setReplay((i) => i + 1), 1100)
    return () => clearTimeout(next)
  }, [replay, total])
  if (!stages || !stages.length) return <p className="muted">Processing has not started yet.</p>

  const allDone = stages.every((s) => s.status !== 'queued' && s.status !== 'running')
  const view = replay === null ? stages : stages.map((s, i) => (
    i < replay ? s : { ...s, status: i === replay ? 'running' : 'queued', tokens: 'tokens' in s ? 0 : undefined }
  ))
  const finished = view.filter((s) => s.status !== 'queued' && s.status !== 'running').length
  const running = view.find((s) => s.status === 'running')
  const pct = Math.round((finished / view.length) * 100)
  const spent = (s) => (s.started_at && s.finished_at ? new Date(s.finished_at) - new Date(s.started_at) : 0)
  const started = stages.map((s) => s.started_at).filter(Boolean).sort()[0]
  const ended = allDone ? stages.map((s) => s.finished_at).filter(Boolean).sort().pop() : null
  const elapsed = replay !== null ? view.slice(0, replay).reduce((sum, s) => sum + spent(s), 0)
    : started ? (ended ? new Date(ended) : now) - new Date(started) : 0
  const tokens = view.reduce((sum, s) => sum + (s.tokens || 0), 0)
  const log = view.filter((s) => s.status !== 'queued' && s.status !== 'running' && s.proof)
  return (
    <div className="live">
      <div className="live-head">
        <div>
          <div className="live-title">{title || 'Live processing'}</div>
          {subtitle && <div className="live-sub">{subtitle}</div>}
        </div>
        <div className="row">
          {!allDone && <span className="pill ai"><span className="pulse-dot" />Live</span>}
          {allDone && (
            <button onClick={() => setReplay(replay === null ? 0 : null)}>
              {replay === null ? '↻ Replay' : 'Stop replay'}
            </button>
          )}
        </div>
      </div>
      <div className="tiles">
        <div className="tile"><div className="label">Progress</div><div className="value">{pct}%</div></div>
        <div className="tile">
          <div className="label">Working now</div>
          <div className="value small one-line">{running ? running.actor : finished === view.length ? 'Finished' : 'Waiting'}</div>
        </div>
        <div className="tile"><div className="label">Elapsed</div><div className="value">{duration(elapsed)}</div></div>
        {stages.some((s) => 'tokens' in s) && (
          <div className="tile"><div className="label">AI tokens used</div><div className="value">{tokens.toLocaleString('en-IN')}</div></div>
        )}
      </div>
      <div className="bar"><i style={{ width: `${pct}%` }} /></div>
      <Flow stages={view} />
      <details className="steps-more">
        <summary>All {view.length} steps, who did each, and what they found</summary>
      <div className="steps">
        {view.map((s) => (
          <div key={s.name} className={`step ${s.status}`}>
            <span>{STATUS_ICON[s.status]}</span>
            <div style={{ minWidth: 0 }}>
              <div className="name">{s.name}</div>
              <div className="proof" title={s.status === 'done' ? s.proof || '' : ''}>
                {s.status === 'running' ? 'Working…' : s.status === 'queued' ? 'Queued'
                  : s.proof || (s.status === 'done' ? 'Done · result is released after approval' : '')}
              </div>
            </div>
            <span className={`badge ${s.kind}`} title={KIND[s.kind]}>{s.actor}</span>
          </div>
        ))}
      </div>
      </details>
      <div className="row">
        <span className="badge sys">System</span><span className="badge tool">Open-source tool</span><span className="badge ai">Gemini Flash-Lite agent</span>
      </div>
      {showLog && (
        <div>
          <div className="live-title" style={{ fontSize: 13, margin: '6px 0 8px' }}>Proof log</div>
          <div className="log mono">
            {log.length === 0 && <div>Waiting for the first step</div>}
            {log.slice(replay === null ? 0 : -6).map((s) => (
              <div key={s.name}><span className="t">{fmtClock(s.finished_at)}</span>{'  '}{s.actor} — {s.proof}</div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

export function ErrorNote({ error }) {
  return error ? <div className="error" role="alert">{error}</div> : null
}

/* ---------- Charts and diagrams (drawn here, no chart library) ---------- */

/** Counts up to the value once, when it first appears. */
export function CountUp({ value, decimals = 0, prefix = '', suffix = '' }) {
  const [shown, setShown] = useState(0)
  const target = Number(value) || 0
  useEffect(() => {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) { setShown(target); return undefined }
    let frame
    const start = performance.now()
    const tick = (t) => {
      const k = Math.min(1, (t - start) / 900)
      setShown(target * (1 - (1 - k) ** 3))
      if (k < 1) frame = requestAnimationFrame(tick)
    }
    frame = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(frame)
  }, [target])
  if (value === null || value === undefined) return '—'
  return `${prefix}${shown.toLocaleString('en-IN', { minimumFractionDigits: decimals, maximumFractionDigits: decimals })}${suffix}`
}

export function Ring({ value, max = 100, caption, light }) {
  const [on, setOn] = useState(false)
  useEffect(() => { const id = requestAnimationFrame(() => setOn(true)); return () => cancelAnimationFrame(id) }, [])
  const r = 62
  const c = 2 * Math.PI * r
  const share = value === null || value === undefined ? 0 : Math.min(1, value / max)
  return (
    <div className={`ring ${light ? 'light' : ''}`} role="img" aria-label={`${value ?? 'No'} out of ${max}`}>
      <svg viewBox="0 0 148 148">
        <circle className="track" cx="74" cy="74" r={r} />
        <circle className="arc" cx="74" cy="74" r={r} strokeDasharray={c} strokeDashoffset={on ? c * (1 - share) : c} />
      </svg>
      <div className="mid"><b><CountUp value={value} decimals={value % 1 ? 1 : 0} /></b><span>{caption || `out of ${max}`}</span></div>
    </div>
  )
}

/** Spider chart: one spoke per rubric criterion, 0 to 100% of its marks. */
export function Radar({ items }) {
  if (!items || items.length < 3) return null
  const cx = 180, cy = 160, R = 108
  const at = (i, k) => {
    const a = (Math.PI * 2 * i) / items.length - Math.PI / 2
    return [cx + Math.cos(a) * R * k, cy + Math.sin(a) * R * k]
  }
  const ring = (k) => items.map((_, i) => at(i, k).join(',')).join(' ')
  return (
    <svg className="radar" viewBox="-40 -6 440 332" role="img" aria-label={`Marks by criterion: ${items.map((i) => `${i.label} ${Math.round(i.pct)}%`).join(', ')}`}>
      {[0.25, 0.5, 0.75, 1].map((k) => <polygon key={k} className="web" points={ring(k)} />)}
      {items.map((_, i) => { const [x, y] = at(i, 1); return <line key={i} className="spoke" x1={cx} y1={cy} x2={x} y2={y} /> })}
      <polygon className="shape" points={items.map((it, i) => at(i, Math.max(0.04, it.pct / 100)).join(',')).join(' ')} />
      {items.map((it, i) => {
        const [x, y] = at(i, 1.17)
        const [px, py] = at(i, Math.max(0.04, it.pct / 100))
        return (
          <g key={it.label}>
            <circle className="pt" cx={px} cy={py} r="3" />
            <text x={x} y={y} textAnchor={Math.abs(x - cx) < 12 ? 'middle' : x > cx ? 'start' : 'end'} dominantBaseline="middle">
              {it.short || it.label} {it.value !== undefined ? `${it.value}/${it.max}` : `${Math.round(it.pct)}%`}
            </text>
          </g>
        )
      })}
    </svg>
  )
}

export function HBars({ rows, max = 100, suffix = '', tone }) {
  return (
    <div className="hbars">
      {rows.map((r, i) => (
        <div className="hbar" key={r.label}>
          <div className="name" title={r.label}>{r.label}{r.hint && <small>{r.hint}</small>}</div>
          <div>
            <div className="track"><i className={tone ? tone(r.value) : ''} style={{ width: `${r.value === null || r.value === undefined ? 0 : Math.min(100, (r.value / max) * 100)}%`, animationDelay: `${i * 60}ms` }} /></div>
            {r.grades && (
              <div className="gstack" title={`A ${r.grades.A} · B ${r.grades.B} · C ${r.grades.C} · D ${r.grades.D}`}>
                {['A', 'B', 'C', 'D'].map((g) => (r.grades[g] ? <i key={g} className={`g${g}`} style={{ flex: r.grades[g] }} /> : null))}
              </div>
            )}
          </div>
          <div className="val">{r.value === null || r.value === undefined ? '—' : `${r.value}${suffix}`}</div>
        </div>
      ))}
    </div>
  )
}

export function Histogram({ bins }) {
  const top = Math.max(...bins.map((b) => b.count), 1)
  return (
    <div className="histo" role="img" aria-label={`Scores: ${bins.map((b) => `${b.range}: ${b.count}`).join(', ')}`}>
      {bins.map((b, i) => (
        <div className="col" key={b.range}>
          <div className={`b ${b.count ? '' : 'zero'}`} style={{ height: `${b.count ? Math.max(6, (b.count / top) * 100) : 0}%`, animationDelay: `${i * 45}ms` }}>
            {b.count > 0 && <em>{b.count}</em>}
          </div>
          <span>{b.range}</span>
        </div>
      ))}
    </div>
  )
}

export function Donut({ parts }) {
  const [on, setOn] = useState(false)
  useEffect(() => { const id = requestAnimationFrame(() => setOn(true)); return () => cancelAnimationFrame(id) }, [])
  const total = parts.reduce((s, p) => s + p.value, 0)
  const r = 58
  const c = 2 * Math.PI * r
  let used = 0
  return (
    <div className="donut">
      <svg viewBox="0 0 150 150" role="img" aria-label={parts.map((p) => `${p.label}: ${p.value}`).join(', ')}>
        <circle cx="75" cy="75" r={r} stroke="var(--page)" />
        {total > 0 && parts.map((p) => {
          const len = (p.value / total) * c
          const node = <circle key={p.label} cx="75" cy="75" r={r} stroke={p.color} strokeDasharray={`${on ? len : 0} ${c}`} strokeDashoffset={-used} />
          used += len
          return node
        })}
      </svg>
      <div className="key">
        {parts.map((p) => <span key={p.label}><i style={{ background: p.color }} />{p.label} <b>{p.value}</b>{total > 0 && <span className="hint">{Math.round((p.value / total) * 100)}%</span>}</span>)}
      </div>
    </div>
  )
}

/** A small left-to-right diagram of how one part of the report was produced. */
export function MiniFlow({ steps }) {
  return (
    <div className="mflow" role="img" aria-label={`How this was checked: ${steps.map((s) => s.label).join(', then ')}`}>
      {steps.map((s, i) => (
        <Fragment key={s.label}>
          {i > 0 && <span className="a" aria-hidden="true">→</span>}
          <div className={`n ${s.kind || ''} ${s.off ? 'off' : ''}`}><b>{s.label}</b><span>{s.sub}</span></div>
        </Fragment>
      ))}
    </div>
  )
}

export function Tabs({ tabs, value, onChange }) {
  return (
    <div className="tabs" role="tablist">
      {tabs.map((t) => (
        <button key={t.key} role="tab" aria-selected={value === t.key} className={value === t.key ? 'on' : ''} onClick={() => onChange(t.key)}>
          {t.label}{t.count !== undefined && t.count !== null && <span className={`count ${t.bad ? 'bad' : ''}`}>{t.count}</span>}
        </button>
      ))}
    </div>
  )
}

import klLogo from './assets/kl-logo.webp'
// The university logo on a white plate (its lettering is black) with the product name beside or under it.
export function Brand({ stacked }) {
  return (
    <div className={`kbrand ${stacked ? 'stacked' : ''}`}>
      <span className="klogo"><img src={klLogo} alt="KL Deemed to be University" /></span>
      <span className="brand-name">KL AI Project Assessment</span>
    </div>
  )
}
