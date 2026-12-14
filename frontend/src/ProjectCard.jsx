// The project score card, shared by the admin's Projects page and the student dashboard.
import { StatusPill } from './ui.jsx'
import { techIcon } from './techIcons.js'

const rupees = (v) => `₹${Number(v || 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`

// Technology marks: the official logo when Devicon has one, otherwise a small tile in the technology's colour.
const TECH = {
  python: ['Py', '#3572a5', '#ffd94a'], typescript: ['TS', '#3178c6', '#fff'], javascript: ['JS', '#f1dc50', '#1c1c1c'],
  java: ['Jv', '#b0651d', '#fff'], kotlin: ['Kt', '#7f52ff', '#fff'], 'c++': ['C++', '#00599c', '#fff'], c: ['C', '#5c6bc0', '#fff'],
  'c#': ['C#', '#68217a', '#fff'], go: ['Go', '#00add8', '#fff'], rust: ['Rs', '#b7410e', '#fff'], swift: ['Sw', '#f05138', '#fff'],
  php: ['php', '#777bb4', '#fff'], ruby: ['Rb', '#cc342d', '#fff'], dart: ['Dt', '#0175c2', '#fff'], html: ['H5', '#e34f26', '#fff'],
  css: ['CSS', '#264de4', '#fff'], 'jupyter notebook': ['Nb', '#f37626', '#fff'], react: ['atom', '#20232a', '#61dafb'],
  'react native': ['atom', '#20232a', '#61dafb'], 'next.js': ['N', '#000', '#fff'], vue: ['V', '#41b883', '#213547'],
  angular: ['A', '#dd0031', '#fff'], svelte: ['S', '#ff3e00', '#fff'], vite: ['Vi', '#7c5cff', '#ffd62e'],
  'tailwind css': ['tw', '#0ea5e9', '#fff'], bootstrap: ['B', '#7952b3', '#fff'], express: ['ex', '#2b2b2b', '#fff'],
  'node.js': ['Nd', '#3c873a', '#fff'], django: ['dj', '#0c4b33', '#fff'], flask: ['Fl', '#30363d', '#fff'],
  fastapi: ['Fa', '#059669', '#fff'], 'spring boot': ['Sp', '#6db33f', '#fff'], flutter: ['Fl', '#02569b', '#5bd0fb'],
  mysql: ['My', '#00618a', '#f29111'], postgresql: ['Pg', '#336791', '#fff'], mongodb: ['Mg', '#13aa52', '#fff'],
  sqlite: ['Sq', '#0f80cc', '#fff'], firebase: ['Fb', '#ffa000', '#1c1c1c'], redis: ['Rd', '#d82c20', '#fff'],
  supabase: ['Su', '#1f8f5f', '#fff'], docker: ['Dk', '#2496ed', '#fff'], vercel: ['▲', '#000', '#fff'],
  'github actions': ['GA', '#24292f', '#fff'], tensorflow: ['TF', '#ff6f00', '#fff'], pytorch: ['Pt', '#ee4c2c', '#fff'],
  'scikit-learn': ['sk', '#f7931e', '#fff'], arduino: ['Ar', '#00979d', '#fff'],
}
function TechMark({ name, big }) {
  const logo = techIcon(name)
  if (logo) return <span className={`tmark logo ${big ? 'big' : ''}`} title={name}><img src={logo} alt={name} loading="lazy" /></span>
  const [mark, bg, fg] = TECH[name.toLowerCase()] || [name.replace(/[^A-Za-z0-9+#]/g, '').slice(0, 2) || '?', '#e3e9e7', '#0e2431']
  return (
    <span className={`tmark ${big ? 'big' : ''}`} style={{ background: bg, color: fg }} title={name} aria-label={name} role="img">
      {mark === 'atom'
        ? <svg viewBox="-12 -12 24 24" aria-hidden="true"><circle r="2" fill="currentColor" /><g fill="none" stroke="currentColor" strokeWidth="1.1"><ellipse rx="10" ry="3.900" /><ellipse rx="10" ry="3.900" transform="rotate(60)" /><ellipse rx="10" ry="3.900" transform="rotate(120)" /></g></svg>
        : mark}
    </span>
  )
}
function Stack({ stack }) {
  if (!stack || !stack.length) return null
  const main = stack[0]
  return (
    <div className="pstack">
      <TechMark name={main.name} big />
      <div className="pmain"><b>{main.name}</b><span>{main.pct ? `${main.pct}% of the code` : 'main technology'}</span></div>
      <div className="pmore">{stack.slice(1, 7).map((t) => <TechMark key={t.kind + t.name} name={t.name} />)}{stack.length > 7 && <span className="tmark none">+{stack.length - 7}</span>}</div>
    </div>
  )
}
const initials = (name) => name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join('').toUpperCase()

function Gauge({ label, value, warnAt, badAt, text }) {
  const none = value === null || value === undefined
  const tone = none ? '' : value >= badAt ? 'bad' : value >= warnAt ? 'warn' : 'ok'
  return (
    <div className={`pgauge ${tone}`}>
      <span>{label}</span>
      <b>{text ?? (none ? '—' : `${value}%`)}</b>
      <i><em style={{ width: `${none ? 0 : Math.max(3, Math.min(100, value))}%` }} /></i>
    </div>
  )
}

export function ProjectCard({ r, onOpen, note, pending = 'not scored' }) {
  const score = r.final_total ?? r.suggested_total
  const grade = r.final_grade ?? r.suggested_grade
  const hits = r.members.filter((m) => m.match)
  const leader = r.members.find((m) => m.is_leader)
  return (
    <article className={`pcard g-${grade || 'none'} ${onOpen ? '' : 'still'}`} {...(onOpen ? {
      role: 'button', tabIndex: 0, onClick: () => onOpen(r.id), 'aria-label': `${r.team}, ${r.project_title || r.repo}, open project`,
      onKeyDown: (e) => (e.key === 'Enter' || e.key === ' ') && (e.preventDefault(), onOpen(r.id)),
    } : {})}>
      <div className="prail">
        <div className="pscore">{score ?? '—'}</div>
        <div className="pof">{score === null || score === undefined ? pending : 'out of 100'}</div>
        {grade && <div className="pgrade">{grade}</div>}
      </div>
      <div className="pbody">
        <div className="ptop">
          <span className="pteam">{r.team}</span>
          <StatusPill status={r.status} />
        </div>
        <h3 className="ptitle">{r.project_title || r.repo.split('/')[1] || r.repo}</h3>
        <div className="prepo"><code>{r.repo}</code><span>{r.branch} at {r.commit}</span></div>
        <Stack stack={r.stack} />
        <div className="ptags">
          {r.branch_name && <span>{r.branch_name}</span>}
          {r.section && <span>Section {r.section}</span>}
          {r.batch && <span>Batch {r.batch}</span>}
          {r.project_type && <span className="soft">{r.project_type}</span>}
        </div>
        {r.status === 'processing' && <div className="pstage"><i style={{ width: `${r.stages_total ? 100 * r.stages_done / r.stages_total : 0}%` }} /><span>{r.stages_done} of {r.stages_total} steps{r.current_stage ? `, now: ${r.current_stage}` : ''}</span></div>}
        {r.status === 'failed' && r.error && <div className="perr">{r.error}</div>}
        <div className="pgauges">
          <Gauge label="Plagiarism" value={r.plagiarism_pct} warnAt={25} badAt={40} />
          <Gauge label="AI content" value={r.ai_content_pct} warnAt={60} badAt={80} />
          <Gauge label="Interview" value={r.interview_avg} warnAt={101} badAt={101} text={r.interview_text ?? (r.interviews_total ? `${r.interview_avg ?? '—'} (${r.interviews_done}/${r.interviews_total})` : '—')} />
        </div>
        {hits.length > 0 && <div className="phits">{hits.map((m) => <span key={m.roll}><b>{m.roll}</b> {m.name}</span>)}</div>}
        {note && <div className="pnote">{note}</div>}
        <div className="pfoot">
          <div className="pfaces">{r.members.slice(0, 5).map((m) => <span key={m.roll} className={m.is_leader ? 'lead' : ''} title={`${m.roll} ${m.name}${m.is_leader ? ' (leader)' : ''}`}>{initials(m.name)}</span>)}{r.members.length > 5 && <span className="more">+{r.members.length - 5}</span>}</div>
          <div className="plead">{leader ? <>Leader <b>{leader.name}</b></> : 'No leader set'}</div>
          {r.cost && <div className="pcost" title="AI cost of this review">{rupees(r.cost.inr)}</div>}
        </div>
      </div>
    </article>
  )
}

